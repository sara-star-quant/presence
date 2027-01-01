"""Witnessed audit head: anchor the audit chain head in a Rekor v1 transparency log.

The audit chain is tamper-evident against corruption and outsiders. An agent running as the same user can rewrite the
log and its head file together. A published head cannot be rewritten after the fact: the log timestamps it and the agent
cannot delete the entry. So "history before a published head was rewritten" becomes detectable. Lines appended after the
last publication are not witnessed until the next one.

Off by default and off under zerotrust (network.egress_allowed: false). Settings, as dotted overrides:

    witness.enabled          true to opt in (the boolean, nothing else counts)
    witness.url              log base URL, default https://rekor.sigstore.dev (https, or http to this machine)
    witness.interval_seconds minimum seconds between publishes, default 3600, floor 900
    witness.log_id           sha256 of the log's public key (DER, hex); needed for any url other than the default

An entry carries three values: the chain head hash, the line count and a timestamp. It is a DSSE envelope signed with an
Ed25519 key generated once per install (state_dir/witness.key, mode 0600) and used for nothing else. Rekor v1 is the
public-good default; v2 has no get-by-index API and a rotating host, so this client speaks v1 only.

Verification pins the log by its id: the public key fetched from the log must hash to the pinned id. It then checks the
Merkle inclusion proof, the signed checkpoint and the signed entry timestamp, and that the entry commits to the payload
and key recorded locally. Without every one of those, the answer is "unwitnessed", never "ok".

Publishing runs in a detached child so a slow or dead log never delays the Stop hook.
"""
from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import json
import random
import re
import signal
import sys
import time

from _common import _flock, append_jsonl, atomic_write, now_ts, settings, state_dir

DEFAULT_URL = "https://rekor.sigstore.dev"
PUBLIC_LOG_ID = "c0d23d6ad406973f9559f3ba2d1ca01f84147d8ffc5b8445c224f98b9591801d"
PAYLOAD_TYPE = "application/vnd.presence.audit-head.v1+json"
DEFAULT_INTERVAL = 3600
MIN_INTERVAL = 900
VERIFY_LIMIT = 50  # newest publications checked against the log per run
VERIFY_BUDGET = 120.0  # seconds one verify run may spend asking the log
SAMPLE_OLDER = 10  # older publications checked each run besides the newest window: the first one and random others
FETCH_CAP = 200  # listed entries one verify run may fetch, whoever signed them
INDEX_LIMIT = 10000  # entries the log may list for one key before verify stops asking; 84 bytes each, under _MAX_BODY
PENDING_KEEP = 20  # payload hashes of publishes whose answer never reached us
_UUID = re.compile(r"[0-9a-f]{64,80}")
FRESH = 900  # seconds during which a missing entry may be the log catching up, not tampering
_TIMEOUT = 10.0
_TOTAL = 30.0  # wall-clock cap per request: a log that drips bytes cannot hold the lock for days
_MAX_BODY = 1_000_000


_NO_COMMIT = "the entry does not commit to the recorded payload"
_OTHER_KEY = "the entry was signed by another key"


class _Unreachable(Exception):
    pass


class _Failed(Exception):
    pass


def _have_crypto() -> bool:
    try:
        import cryptography  # noqa: F401
    except ImportError:
        return False
    return True


# --- configuration ----------------------------------------------------------------------------------------

def _view() -> dict:
    """Settings as written, with the zerotrust egress block applied but not the opt-in."""
    from notify import _allowed_url

    cfg = settings()
    w = cfg.get("witness")
    w = w if isinstance(w, dict) else {}
    url = w.get("url") or DEFAULT_URL
    log_id = w.get("log_id")
    if not (isinstance(log_id, str) and len(log_id) == 64):
        log_id = PUBLIC_LOG_ID if str(url).rstrip("/") == DEFAULT_URL else ""
    interval = w.get("interval_seconds")
    if not isinstance(interval, int) or isinstance(interval, bool):
        interval = DEFAULT_INTERVAL
    return {
        "enabled": w.get("enabled") is True,
        "url": str(url).rstrip("/"),
        "url_ok": _allowed_url(url),
        "log_id": log_id.lower(),
        "interval": max(MIN_INTERVAL, interval),
        "egress": (cfg.get("network") or {}).get("egress_allowed", True) is not False,
    }


def config() -> dict | None:
    """The settings when publishing is allowed, else None."""
    v = _view()
    return v if v["enabled"] and v["egress"] and v["url_ok"] else None


# --- files ------------------------------------------------------------------------------------------------

def _records_path():
    return state_dir() / "witness.jsonl"


def _state_path():
    return state_dir() / "witness.state.json"


def _key_path():
    return state_dir() / "witness.key"


def records() -> list[dict]:
    try:
        raw = _records_path().read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in raw.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and isinstance(r.get("counter"), int) and isinstance(r.get("head"), str):
            out.append(r)
    return out


def _state() -> dict:
    try:
        s = json.loads(_state_path().read_text(encoding="utf-8"))
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def _chain_hashes() -> list[str | None]:
    from audit import audit_path

    try:
        raw = audit_path().read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return []
    out: list[str | None] = []
    for line in raw:
        if not line.strip():
            continue
        try:
            h = json.loads(line).get("hash")
        except (ValueError, AttributeError):
            h = None
        out.append(h if isinstance(h, str) else None)
    return out


def _fp_b64(verifier_b64) -> str | None:
    """sha256 of the public key PEM, the form the log indexes a dsse entry's signer under."""
    try:
        return hashlib.sha256(base64.b64decode(verifier_b64, validate=True)).hexdigest()
    except (ValueError, TypeError, binascii.Error):
        return None


def _key_fp() -> str | None:
    if not (_key_path().exists() and _have_crypto()):
        return None
    try:
        return hashlib.sha256(_public_pem(_private_key())).hexdigest()
    except (_Failed, OSError, ValueError):
        return None


def fingerprint() -> str | None:
    """This install's key as the log indexes it. None before the first publish."""
    fp = _key_fp()
    if fp:
        return fp
    for r in reversed(records()):
        fp = _fp_b64(r.get("verifier"))
        if fp:
            return fp
    return None


def parse_pin(text: str) -> str | None:
    t = str(text).strip().lower().removeprefix("sha256:")
    return t if re.fullmatch(r"[0-9a-f]{64}", t) else None


# --- crypto -----------------------------------------------------------------------------------------------

def _private_key():
    import os

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    p = _key_path()
    try:
        return serialization.load_pem_private_key(p.read_bytes(), None)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        raise _Failed("the witness key is unreadable") from exc
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(pem)
        os.link(tmp, p)  # fails when another process won the race: the key is never half written
    except FileExistsError:
        return _private_key()
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
    return key


def _public_pem(key) -> bytes:
    from cryptography.hazmat.primitives import serialization

    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def _pae(payload_type: str, payload: bytes) -> bytes:
    t = payload_type.encode("ascii")
    return b"DSSEv1 %d %s %d %s" % (len(t), t, len(payload), payload)


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _canonical(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


# --- log verification -------------------------------------------------------------------------------------

def inclusion_ok(leaf: bytes, index: int, size: int, proof: list[bytes], root: bytes) -> bool:
    """RFC 9162 section 2.1.3.2: does the audit path take this leaf to this root?"""
    if not (isinstance(index, int) and isinstance(size, int)) or index < 0 or index >= size:
        return False
    fn, sn, r = index, size - 1, leaf
    for p in proof:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            r = hashlib.sha256(b"\x01" + p + r).digest()
            if not fn & 1:
                while not fn & 1 and fn != 0:
                    fn >>= 1
                    sn >>= 1
        else:
            r = hashlib.sha256(b"\x01" + r + p).digest()
        fn >>= 1
        sn >>= 1
    return sn == 0 and r == root


def verify_entry(entry: dict, log_key_pem: bytes, log_id: str, payload_hash: str | None = None,
                 verifier_b64: str | None = None) -> str | None:
    """None when the entry is genuinely in the pinned log, else a short reason."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    try:
        key = serialization.load_pem_public_key(log_key_pem)
        if not isinstance(key, ec.EllipticCurvePublicKey):
            return "the log key is not an EC key"
        der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        if hashlib.sha256(der).hexdigest() != log_id:
            return "the log key does not match the pinned log id"
        if entry.get("logID") != log_id:
            return "the entry names another log"
        body = base64.b64decode(entry["body"], validate=True)
        ver = entry["verification"]
        ip = ver["inclusionProof"]
        root = bytes.fromhex(ip["rootHash"])
        leaf = hashlib.sha256(b"\x00" + body).digest()
        if not inclusion_ok(leaf, ip["logIndex"], ip["treeSize"], [bytes.fromhex(x) for x in ip["hashes"]], root):
            return "the inclusion proof does not reach the log root"
        text, sep, sigs = ip["checkpoint"].partition("\n\n")
        text += "\n"
        lines = text.split("\n")
        if not sep or int(lines[1]) != ip["treeSize"] or lines[2] != _b64(root):
            return "the checkpoint does not match the proof"
        sig_line = next(ln for ln in sigs.split("\n") if ln.startswith(chr(0x2014) + " "))
        raw = base64.b64decode(sig_line.split(" ", 2)[2], validate=True)
        if raw[:4] != hashlib.sha256(der).digest()[:4]:
            return "the checkpoint is signed by another key"
        key.verify(raw[4:], text.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        stamp = {"body": entry["body"], "integratedTime": entry["integratedTime"], "logID": entry["logID"],
                 "logIndex": entry["logIndex"]}
        key.verify(base64.b64decode(ver["signedEntryTimestamp"], validate=True), _canonical(stamp),
                   ec.ECDSA(hashes.SHA256()))
        if payload_hash is not None or verifier_b64 is not None:
            spec = json.loads(body)["spec"]
            if payload_hash is not None and spec["payloadHash"]["value"] != payload_hash:
                return _NO_COMMIT
            if verifier_b64 is not None and spec["signatures"][0]["verifier"] != verifier_b64:
                return _OTHER_KEY
    except InvalidSignature:
        return "a log signature does not verify"
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, StopIteration, binascii.Error):
        return "the log response is malformed"
    return None


# --- http -------------------------------------------------------------------------------------------------

_OPENER = None


def _opener():
    """Built on first use: the Stop hook imports this module on every turn and must not pay for the network stack."""
    global _OPENER
    if _OPENER is None:
        import urllib.request

        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None

        _OPENER = urllib.request.build_opener(_NoRedirect)
    return _OPENER


@contextlib.contextmanager
def _deadline(seconds: float):
    """Raise TimeoutError after `seconds` of wall clock. Uses SIGALRM, so it only arms in the main thread of a
    process that has it; the detached child and the CLI both qualify, and elsewhere the per-read timeout still applies."""
    try:
        def _fire(signum, frame):
            raise TimeoutError("deadline")

        old = signal.signal(signal.SIGALRM, _fire)
    except (AttributeError, ValueError):
        yield
        return
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def _http(method: str, url: str, body: bytes | None = None) -> tuple[int, bytes]:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, data=body, method=method,  # noqa: S310  # nosec B310 scheme checked in _view
                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with _deadline(_TOTAL):
            try:
                with _opener().open(req, timeout=_TIMEOUT) as r:
                    status, raw = r.status, r.read(_MAX_BODY + 1)
            except urllib.error.HTTPError as exc:
                with contextlib.closing(exc):
                    status, raw = exc.code, exc.read(_MAX_BODY + 1)
    except (urllib.error.URLError, OSError, ValueError, TimeoutError) as exc:
        raise _Unreachable(type(exc).__name__) from exc
    if len(raw) > _MAX_BODY:
        raise _Failed("the log response is too large")
    return status, raw


def _pem(raw: bytes) -> bytes:
    """The log key as PEM bytes. The public instance wraps it in a JSON string when asked for JSON."""
    if raw.lstrip().startswith(b'"'):
        try:
            text = json.loads(raw)
        except ValueError:
            return raw
        if isinstance(text, str):
            return text.encode("utf-8")
    return raw


def _single(raw: bytes) -> tuple[str, dict]:
    try:
        obj = json.loads(raw)
        (uuid, entry), = obj.items()
        if isinstance(uuid, str) and isinstance(entry, dict):
            return uuid, entry
    except (ValueError, AttributeError):
        pass
    raise _Failed("the log answered with an unexpected shape")


# --- publish ----------------------------------------------------------------------------------------------

def publish() -> dict:
    cfg = config()
    if cfg is None:
        return {"status": "off"}
    if not _have_crypto():
        _warn("witness_unavailable", "witnessing needs the cryptography package", "pip install cryptography")
        return {"status": "unavailable"}
    from audit import _tail, append, audit_path

    try:
        with open(state_dir() / "witness.lock", "a+", encoding="utf-8") as lock:
            unlock = _flock(lock.fileno(), block=False)
            if unlock is None:
                return {"status": "busy"}
            try:
                head, lines = _tail(audit_path())
                if lines == 0:
                    return {"status": "nothing"}
                key = _private_key()
                pem_b64 = _b64(_public_pem(key))
                ts = now_ts()
                payload = _canonical({"counter": lines, "head": head, "ts": ts})
                intent = {"counter": lines, "head": head, "ts": ts}
                pend = [p for p in _state().get("pending", []) if isinstance(p, dict) and p != intent]
                atomic_write(_state_path(), json.dumps({**_state(), "pending": (pend + [intent])[-PENDING_KEEP:]}))  # an answer lost in transit leaves a known entry behind
                sig = key.sign(_pae(PAYLOAD_TYPE, payload))
                envelope = json.dumps({"payloadType": PAYLOAD_TYPE, "payload": _b64(payload),
                                       "signatures": [{"sig": _b64(sig)}]}, separators=(",", ":"))
                req = {"apiVersion": "0.0.1", "kind": "dsse",
                       "spec": {"proposedContent": {"envelope": envelope, "verifiers": [pem_b64]}}}
                status, raw = _http("POST", cfg["url"] + "/api/v1/log/entries", json.dumps(req).encode("utf-8"))
                if status != 201:
                    raise _Failed(f"the log answered {status}")
                uuid, entry = _single(raw)
                spec = json.loads(base64.b64decode(entry["body"]))["spec"]
                if spec["payloadHash"]["value"] != hashlib.sha256(payload).hexdigest() \
                        or spec["signatures"][0]["verifier"] != pem_b64:
                    raise _Failed("the log entry does not commit to what was sent")
                rec = {"uuid": uuid, "log_index": entry["logIndex"], "integrated_time": entry["integratedTime"],
                       "log_id": entry.get("logID"), "head": head, "counter": lines, "ts": ts,
                       "verifier": pem_b64, "url": cfg["url"]}
                append_jsonl(_records_path(), rec)
                append("witness_published", {"log_index": entry["logIndex"], "uuid": uuid, "counter": lines})
                atomic_write(_state_path(), json.dumps({"last_attempt": now_ts(), "last_lines": lines + 1, "pending": pend}))  # our own audit line; a racing line stays unpublished
                return {"status": "published", "log_index": entry["logIndex"], "uuid": uuid, "counter": lines}
            finally:
                unlock()
    except _Unreachable as exc:
        _warn("witness_publish_failed", f"the log could not be reached ({exc})", "check witness.url and the network")
        return {"status": "failed", "reason": "unreachable"}
    except _Failed as exc:
        _warn("witness_publish_failed", str(exc), "check witness.url")
        return {"status": "failed", "reason": str(exc)}
    except (OSError, ValueError, KeyError, TypeError, binascii.Error) as exc:
        _warn("witness_publish_failed", f"publishing failed ({type(exc).__name__})", None)
        return {"status": "failed", "reason": type(exc).__name__}


def _warn(category: str, message: str, fix: str | None) -> None:
    try:
        from warnings_log import warn_once

        warn_once(category, message, fix=fix)
    except Exception:  # noqa: BLE001, S110  # a warning must never break the caller
        pass


# --- the Stop hook path -----------------------------------------------------------------------------------

def maybe_publish() -> None:
    """Called from the Stop hook. Cheap when idle, never raises, never waits on the network."""
    try:
        w = settings().get("witness")
        if not (isinstance(w, dict) and w.get("enabled") is True):
            return  # the default: no import, no file read
        cfg = config()
        if cfg is None:
            return
        st = _state()
        if now_ts() - int(st.get("last_attempt", 0)) < cfg["interval"]:
            return
        from audit import _read_head

        head = _read_head()  # a count that differs either way is new content: a restore can shorten the chain
        if head is None or head["lines"] == int(st.get("last_lines", 0)):
            return
        atomic_write(_state_path(), json.dumps({**st, "last_attempt": now_ts()}))
        _dispatch()
    except Exception:  # noqa: BLE001, S110  # the gate must never wait on, or fail because of, the witness
        pass


def _dispatch() -> None:
    import subprocess
    import threading

    try:
        proc = subprocess.Popen(
            [sys.executable, __file__, "--publish"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        threading.Thread(target=proc.wait, daemon=True).start()
    except OSError:
        pass


# --- verify -----------------------------------------------------------------------------------------------

def _key_checks(v: dict, recs: list[dict], pin: str | None, rep: dict, diverged: list[str]) -> None:
    kf = _key_fp()
    if kf and any(_fp_b64(r.get("verifier")) != kf for r in recs):
        diverged.append("a local record was signed by another key than the local witness key")
    if v["log_id"] == PUBLIC_LOG_ID and v["url"] != DEFAULT_URL:
        rep["reasons"].append("the settings reach the public log through another address; only the public address is trusted")
    if pin:
        if kf not in (None, pin):
            diverged.append("the local witness key is not the pinned key")
        if v["url"] != DEFAULT_URL or v["log_id"] != PUBLIC_LOG_ID:
            rep["reasons"].append("the settings name a log other than the public one; the pin cannot vouch for it")
        if any(_fp_b64(r.get("verifier")) != pin for r in recs):
            diverged.append("a local record was signed by another key than the pinned one")


def verify(online: bool = True, pin: str | None = None) -> dict:
    """status: witnessed | unwitnessed | diverged. Only a log that confirms every checked record is "witnessed".

    pin is the key fingerprint kept off this machine. It makes a wiped or re-keyed install show up: the log still
    lists what the pinned key published."""
    v = _view()
    recs = records()
    rep: dict = {"status": "unwitnessed", "records": len(recs), "checked": 0, "reasons": [],
                 "lines_after_last_publish": None, "since": None, "latest": None, "interrupted": 0, "unchecked": 0,
                 "log": {"url": v["url"], "id": v["log_id"]}}
    hashes = _chain_hashes()
    diverged: list[str] = []
    audited = _audited_uuids()
    if set(audited) - {r.get("uuid") for r in recs}:
        diverged.append("a publication recorded in the audit chain is missing from the local records")
    if len({r.get("uuid") for r in recs}) != len(recs):
        diverged.append("a publication record is repeated")
    if not recs:
        rep["reasons"].append("nothing has been published")
    for r in recs:
        c = r["counter"]
        if c < 1 or c > len(hashes) or hashes[c - 1] != r["head"]:
            diverged.append(f"line {c} no longer matches the head published as log entry {r.get('log_index')}")
    fp = pin or fingerprint()
    _key_checks(v, recs, pin, rep, diverged)
    if recs:
        rep["lines_after_last_publish"] = max(0, len(hashes) - max(r["counter"] for r in recs))
    try:
        from audit import verify_chain

        if not verify_chain()["ok"]:
            rep["reasons"].append("the audit chain fails its own check")
    except Exception:  # noqa: BLE001
        rep["reasons"].append("the audit chain could not be read")

    confirmed = 0
    if (recs or fp) and not diverged:
        if not online or not v["egress"]:
            rep["reasons"].append("not checked against the log (offline or egress blocked)")
        elif not v["url_ok"] or not v["log_id"]:
            rep["reasons"].append("no pinned log id for this url; set witness.log_id")
        elif not _have_crypto():
            rep["reasons"].append("checking the log needs the cryptography package")
        else:
            confirmed = _check_log(v, recs, rep, diverged, fp)
    if diverged:
        rep["status"] = "diverged"
        rep["reasons"] = diverged + rep["reasons"]
    elif recs and confirmed == rep["checked"] and rep["checked"] > 0 and not rep["reasons"]:
        rep["status"] = "witnessed"
    return rep


def _audited_uuids() -> dict[str, int]:
    """uuid -> 1-based line number of the audit line that names it."""
    from audit import audit_path

    out: dict[str, int] = {}
    try:
        n = 0
        for line in audit_path().read_text(encoding="utf-8", errors="replace").split("\n"):
            if not line.strip():
                continue
            n += 1
            if '"witness_published"' in line:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("event") == "witness_published" and isinstance((rec.get("details") or {}).get("uuid"), str):
                    out.setdefault(rec["details"]["uuid"], n)
    except OSError:
        pass
    return out


def _payload_hash(r: dict) -> str | None:
    """The payload hash the record claims, rebuilt from its own fields so editing any one of them breaks it."""
    if not (isinstance(r.get("ts"), int) and isinstance(r.get("verifier"), str)):
        return None
    return hashlib.sha256(_canonical({"counter": r["counter"], "head": r["head"], "ts": r["ts"]})).hexdigest()


def _live_intents() -> dict[str, int]:
    """Payload hash to counter for each interrupted publish whose head is still in the chain: dropped or rewritten lines lose it."""
    intents = [p for p in _state().get("pending", []) if isinstance(p, dict)]
    chain = _chain_hashes() if intents else []  # the chain is parsed only when a publish was interrupted
    return {hashlib.sha256(_canonical(p)).hexdigest(): p["counter"] for p in intents
            if isinstance(p.get("counter"), int) and isinstance(p.get("ts"), int)
            and 1 <= p["counter"] <= len(chain) and chain[p["counter"] - 1] == p.get("head")
            and set(p) == {"counter", "head", "ts"}}


def _sweep(v: dict, pem: bytes, fp: str, known: set, rep: dict, *, diverged: list[str], began: float,
           expect: frozenset = frozenset()) -> None:
    """Ask the log for every entry this key signed. One the local records lack means records were dropped."""
    status, raw = _http("POST", v["url"] + "/api/v1/index/retrieve", json.dumps({"hash": "sha256:" + fp}).encode())
    if status != 200:
        rep["reasons"].append("the log did not list the entries for this key")
        return
    try:
        ids = json.loads(raw)
    except ValueError:
        ids = None
    if not (isinstance(ids, list) and all(isinstance(i, str) and _UUID.fullmatch(i) for i in ids)):
        rep["reasons"].append("the log's list of entries for this key is malformed")
        return
    if len(ids) > INDEX_LIMIT:
        rep["reasons"].append("the log lists too many entries for this key to check")
        return
    if expect - set(ids):
        rep["reasons"].append("the log's list of entries for this key is incomplete")
        return
    pending = _live_intents()
    newest = rep["latest"]["counter"] if rep["latest"] else 0
    unknown = [i for i in ids if i not in known]
    relevant = fetched = 0
    for uuid in reversed(unknown):  # newest first; entries that only list our key do not use up the window
        if relevant >= VERIFY_LIMIT or fetched >= FETCH_CAP:
            rep["reasons"].append("more unrecorded entries than one run checks")
            break
        if time.monotonic() - began > VERIFY_BUDGET:
            rep["reasons"].append("verification stopped at the time limit")
            return
        fetched += 1
        status, raw = _http("GET", f"{v['url']}/api/v1/log/entries/{uuid}")
        if status != 200:
            rep["reasons"].append("the log did not return a listed entry")
            continue
        got, entry = _single(raw)
        why = verify_entry(entry, pem, v["log_id"]) if got == uuid else "the log returned another entry than asked"
        try:
            spec = json.loads(base64.b64decode(entry["body"]))["spec"]
            signers = {_fp_b64(x["verifier"]) for x in spec["signatures"]}
            phash = spec["payloadHash"]["value"]
        except (ValueError, KeyError, IndexError, TypeError, binascii.Error):
            why = why or "a listed entry is malformed"
        if why:
            rep["reasons"].append(why)
            relevant += 1
        elif fp not in signers:
            continue  # signed by someone else: it only names our key, and says nothing about our records
        else:
            relevant += 1
            if phash in pending and pending[phash] < newest:
                rep["interrupted"] += 1  # a later confirmed publication proves the chain went on past it
            elif phash in pending:
                rep["reasons"].append("the newest entry has no local record: publish again to confirm it")
            else:
                diverged.append(f"the log holds entry {entry['logIndex']} from this install that the local records lack")


def _older_sample(recs: list[dict]) -> tuple[list[dict], int]:
    """The first publication and a few random older ones, so a rewrite hidden behind new publications still shows."""
    older = recs[:-VERIFY_LIMIT]
    picks = older[:1] + random.SystemRandom().sample(older[1:], min(SAMPLE_OLDER - 1, max(0, len(older) - 1)))
    return picks, max(0, len(older) - len(picks))


def _check_log(v: dict, recs: list[dict], rep: dict, diverged: list[str], fp: str | None = None) -> int:
    try:
        status, pem = _http("GET", v["url"] + "/api/v1/log/publicKey")
        if status != 200:
            rep["reasons"].append("the log did not give its public key")
            return 0
        pem = _pem(pem)
        confirmed = 0
        seen: list[str] = []
        listed: set[str] = set()
        began = time.monotonic()
        picks, rep["unchecked"] = _older_sample(recs)
        for r in picks + recs[-VERIFY_LIMIT:]:
            if time.monotonic() - began > VERIFY_BUDGET:
                rep["reasons"].append("verification stopped at the time limit")
                break
            status, raw = _http("GET", f"{v['url']}/api/v1/log/entries/{r['uuid']}")
            if status == 404:
                if now_ts() - int(r.get("integrated_time") or 0) < FRESH:
                    rep["reasons"].append(f"the log does not show entry {r.get('log_index')} yet")
                else:
                    diverged.append(f"the log has no entry {r.get('log_index')}")
                continue
            if status != 200:
                rep["reasons"].append("the log did not return an entry")
                continue
            rep["checked"] += 1
            _, entry = _single(raw)
            ph = _payload_hash(r)
            why = "a publication record is incomplete" if ph is None else verify_entry(
                entry, pem, v["log_id"], ph, r["verifier"])
            if why in (_NO_COMMIT, _OTHER_KEY):
                diverged.append(f"{why} (log entry {r.get('log_index')})")
            elif why:
                rep["reasons"].append(why)
            else:
                confirmed += 1
                seen.append(r["uuid"])
                if now_ts() - int(entry["integratedTime"]) >= FRESH:
                    listed.add(r["uuid"])  # old enough that the log's index must show it
                at = {"counter": r["counter"], "integrated_time": entry["integratedTime"]}
                if rep["since"] is None or at["counter"] < rep["since"]["counter"]:
                    rep["since"] = at
                if rep["latest"] is None or at["counter"] > rep["latest"]["counter"]:
                    rep["latest"] = at
        if fp and confirmed == rep["checked"]:
            # Known means checked against the log just now, or named by an audit line at or before the newest
            # confirmed head: history a published head already protects. A record file alone proves nothing.
            newest = rep["latest"]["counter"] if rep["latest"] else 0
            known = set(seen) | {u for u, n in _audited_uuids().items() if n <= newest}
            _sweep(v, pem, fp, known, rep, diverged=diverged, began=began, expect=frozenset(listed))
        return confirmed
    except _Unreachable:
        rep["reasons"].append("the log could not be reached")
    except _Failed as exc:
        rep["reasons"].append(str(exc))
    return 0


def set_enabled(on: bool) -> tuple[bool, str]:
    """Write the witness.enabled override. Refuses where publishing could not work or settings are locked."""
    from unlock import can_write_settings

    from presets import settings_path

    if not can_write_settings():
        return False, "settings are immutable under the active preset (zerotrust). Run /presence-unlock, then retry within 60s."
    if on:
        if not _have_crypto():
            return False, "needs the cryptography package. Fix: pip install --user cryptography"
        if not _view()["egress"]:
            return False, "network.egress_allowed is false, so nothing can be published."
    path = settings_path()
    s: dict = {}
    if path.exists():
        try:
            s = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return False, f"settings.json is unreadable ({exc}); fix it first, nothing was changed."
        if not isinstance(s, dict):
            return False, "settings.json is not a JSON object; fix it first, nothing was changed."
    ov = s.get("overrides")
    ov = ov if isinstance(ov, dict) else {}
    ov["witness.enabled"] = on
    s["overrides"] = ov
    atomic_write(path, json.dumps(s, indent=2) + "\n")
    if on:
        return True, (f"enabled: the audit head goes to {_view()['url']} at most once per interval "
                      "(head hash, line count, timestamp). Check it with: python3 lib/cli.py witness verify")
    return True, "disabled: nothing more is published. Earlier entries stay in the log."


def doctor_line() -> str:
    v = _view()
    if not v["enabled"]:
        return "audit witness       : off (opt-in; see docs/security.md)"
    if not v["egress"]:
        return "audit witness       : BLOCKED by zerotrust network.egress_allowed=false"
    return f"audit witness       : on ({len(records())} published; `python3 lib/cli.py witness verify` checks them)"


def status_lines() -> list[str]:
    v = _view()
    recs = records()
    state = "on" if v["enabled"] else "off"
    if v["enabled"] and not v["egress"]:
        state = "blocked by zerotrust network.egress_allowed=false"
    out = [f"witness: {state}", f"published: {len(recs)}"]
    if v["enabled"] and not _have_crypto():
        out.append("needs the cryptography package. Fix: pip install --user cryptography")
    fp = fingerprint()
    if fp:
        out.append(f"key: sha256:{fp} (keep a copy off this machine, then: witness verify --key {fp})")
    if len(recs) >= INDEX_LIMIT * 0.8:
        out.append(f"{len(recs)} publications: the install-key lookup stops at {INDEX_LIMIT}. Raise witness.interval_seconds before then.")
    if recs:
        out.append(f"last: counter {recs[-1]['counter']}, log entry {recs[-1].get('log_index')}")
    return out


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--publish":
        try:
            publish()
        except Exception:  # noqa: BLE001, S110  # detached child: nobody is waiting
            pass
