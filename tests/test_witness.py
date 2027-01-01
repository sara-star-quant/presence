"""Witnessed audit head: publish the audit chain head to a Rekor v1 log and verify it back.

Every network test talks to the in-process fake log below (RFC 6962 tree, ECDSA log key, signed checkpoint and
signed entry timestamp). Nothing here may reach a real log: a socket guard fails any non-loopback connect.
"""
from __future__ import annotations

import base64
import hashlib
import importlib
import json
import os
import socket
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

cryptography = pytest.importorskip("cryptography")
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "rekor"
DASH = chr(0x2014)


@pytest.fixture(autouse=True)
def _loopback_only(monkeypatch):
    real = socket.socket.connect

    def guarded(self, addr, *a, **kw):
        host = addr[0] if isinstance(addr, tuple) else ""
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"test tried to reach {host}: only the fake log may be used")
        return real(self, addr, *a, **kw)

    monkeypatch.setattr(socket.socket, "connect", guarded)


# --- the fake log -------------------------------------------------------------------------------------------

def _h(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()


def _mth(leaves: list[bytes]) -> bytes:
    n = len(leaves)
    if n == 0:
        return _h(b"")
    if n == 1:
        return leaves[0]
    k = 1 << ((n - 1).bit_length() - 1)
    return _h(b"\x01" + _mth(leaves[:k]) + _mth(leaves[k:]))


def _path(m: int, leaves: list[bytes]) -> list[bytes]:
    n = len(leaves)
    if n <= 1:
        return []
    k = 1 << ((n - 1).bit_length() - 1)
    if m < k:
        return _path(m, leaves[:k]) + [_mth(leaves[k:])]
    return _path(m - k, leaves[k:]) + [_mth(leaves[:k])]


class FakeLog:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.pem = self.key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        der = self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.log_id = hashlib.sha256(der).hexdigest()
        self.hint = hashlib.sha256(der).digest()[:4]
        self.leaves: list[bytes] = []
        self.entries: dict[str, dict] = {}
        self.posts: list[dict] = []
        self.queries: list[dict] = []
        self.by_key: dict[str, list[str]] = {}
        self.mode = "ok"  # ok | error | gone
        self.srv = HTTPServer(("127.0.0.1", 0), self._handler())
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    def _sign(self, data: bytes) -> bytes:
        return self.key.sign(data, ec.ECDSA(hashes.SHA256()))

    def _render(self, uuid: str) -> dict:
        e = self.entries[uuid]
        size = len(self.leaves)
        root = _mth(self.leaves)
        text = f"fake-log - 1\n{size}\n{base64.b64encode(root).decode()}\n"
        sig = base64.b64encode(self.hint + self._sign(text.encode())).decode()
        sct = {"body": e["body"], "integratedTime": e["integratedTime"], "logID": self.log_id, "logIndex": e["logIndex"]}
        set_sig = self._sign(json.dumps(sct, sort_keys=True, separators=(",", ":")).encode())
        return {uuid: {
            **sct,
            "verification": {
                "inclusionProof": {
                    "checkpoint": f"{text}\n{DASH} fake-log {sig}\n",
                    "hashes": [x.hex() for x in _path(e["logIndex"], self.leaves)],
                    "logIndex": e["logIndex"], "rootHash": root.hex(), "treeSize": size,
                },
                "signedEntryTimestamp": base64.b64encode(set_sig).decode(),
            },
        }}

    def add(self, request: dict) -> str:
        pc = request["spec"]["proposedContent"]
        env = json.loads(pc["envelope"])
        payload = base64.b64decode(env["payload"])
        pae = b"DSSEv1 %d %s %d %s" % (len(env["payloadType"]), env["payloadType"].encode(), len(payload), payload)
        pub = serialization.load_pem_public_key(base64.b64decode(pc["verifiers"][0]))
        assert isinstance(pub, Ed25519PublicKey)
        pub.verify(base64.b64decode(env["signatures"][0]["sig"]), pae)  # raises when our signature is wrong
        body = json.dumps({
            "apiVersion": "0.0.1", "kind": "dsse",
            "spec": {
                "envelopeHash": {"algorithm": "sha256", "value": hashlib.sha256(pc["envelope"].encode()).hexdigest()},
                "payloadHash": {"algorithm": "sha256", "value": hashlib.sha256(payload).hexdigest()},
                "signatures": [{"signature": env["signatures"][0]["sig"], "verifier": pc["verifiers"][0]}],
            },
        }, sort_keys=True, separators=(",", ":")).encode()
        leaf = _h(b"\x00" + body)
        uuid = "0123456789abcdef" + leaf.hex()
        self.entries[uuid] = {"body": base64.b64encode(body).decode(), "integratedTime": int(time.time()),
                              "logIndex": len(self.leaves)}
        self.leaves.append(leaf)
        self.by_key.setdefault(hashlib.sha256(base64.b64decode(pc["verifiers"][0])).hexdigest(), []).append(uuid)
        return uuid

    def _handler(self):
        log = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj=None, raw=None):
                data = raw if raw is not None else json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/v1/index/retrieve":
                    log.queries.append(req)
                    self._send(200, log.by_key.get(str(req.get("hash", "")).removeprefix("sha256:"), []))
                    return
                log.posts.append(req)
                if log.mode == "error":
                    self._send(500, {"message": "boom"})
                elif req.get("kind") != "dsse" or req.get("apiVersion") != "0.0.1" or self.path != "/api/v1/log/entries":
                    self._send(400, {"message": "bad request"})
                else:
                    self._send(201, log._render(log.add(req)))

            def do_GET(self):
                uuid = self.path.rsplit("/", 1)[1]
                if self.path == "/api/v1/log/publicKey":
                    # the public instance answers a JSON Accept header with the PEM as a JSON string
                    if "json" in (self.headers.get("Accept") or ""):
                        self._send(200, raw=json.dumps(log.pem.decode("ascii")).encode("ascii"))
                    else:
                        self._send(200, raw=log.pem)
                elif self.path.startswith("/api/v1/log/entries/") and log.mode != "gone" and uuid in log.entries:
                    self._send(200, log._render(uuid))
                else:
                    self._send(404, {"message": "not found"})

        return H


@pytest.fixture
def log():
    lg = FakeLog()
    yield lg
    lg.close()


@pytest.fixture
def wit(isolated_state, monkeypatch):
    """Reload the modules against this test's state dir and return (witness, audit, configure)."""
    import _common
    importlib.reload(_common)
    import audit
    import witness
    importlib.reload(audit)
    importlib.reload(witness)

    def configure(url=None, **extra):
        ov = {"witness.enabled": True}
        if url:
            ov["witness.url"] = url
        ov.update(extra)
        (isolated_state / "settings.json").write_text(json.dumps({"overrides": ov}), encoding="utf-8")
        importlib.reload(_common)
        importlib.reload(audit)
        importlib.reload(witness)
        return witness

    return witness, audit, configure, isolated_state


def _seed(audit, n=3):
    for i in range(n):
        audit.append("test_event", {"i": i})


# --- real public log data (captured from rekor.sigstore.dev, read only) ---------------------------------------

def _public_entry():
    d = json.loads((FIXTURES / "public-entry-dsse.json").read_text(encoding="utf-8"))
    return next(iter(d.values()))


def test_inclusion_proof_of_a_real_public_entry_verifies(wit):
    witness = wit[0]
    e = _public_entry()
    ip = e["verification"]["inclusionProof"]
    leaf = hashlib.sha256(b"\x00" + base64.b64decode(e["body"])).digest()
    proof = [bytes.fromhex(x) for x in ip["hashes"]]
    root = bytes.fromhex(ip["rootHash"])
    assert witness.inclusion_ok(leaf, ip["logIndex"], ip["treeSize"], proof, root)
    assert not witness.inclusion_ok(leaf, ip["logIndex"] + 1, ip["treeSize"], proof, root)
    assert not witness.inclusion_ok(leaf, ip["logIndex"], ip["treeSize"], proof[:-1], root)
    assert not witness.inclusion_ok(hashlib.sha256(b"x").digest(), ip["logIndex"], ip["treeSize"], proof, root)


def test_a_real_public_entry_passes_every_log_check_under_the_pinned_log_id(wit):
    witness = wit[0]
    pem = (FIXTURES / "public-log-key.pem").read_bytes()
    assert witness.verify_entry(_public_entry(), pem, witness.PUBLIC_LOG_ID) is None


def test_a_real_public_entry_fails_under_another_log_id(wit):
    witness = wit[0]
    pem = (FIXTURES / "public-log-key.pem").read_bytes()
    assert witness.verify_entry(_public_entry(), pem, "0" * 64) is not None


@pytest.mark.parametrize("field", ["body", "integratedTime", "logIndex"])
def test_a_changed_entry_field_breaks_the_log_signature(wit, field):
    witness = wit[0]
    pem = (FIXTURES / "public-log-key.pem").read_bytes()
    e = _public_entry()
    e[field] = e[field] + 1 if isinstance(e[field], int) else e[field][:-4] + "AAAA"
    assert witness.verify_entry(e, pem, witness.PUBLIC_LOG_ID) is not None


def test_a_forged_checkpoint_root_is_rejected(wit):
    witness = wit[0]
    pem = (FIXTURES / "public-log-key.pem").read_bytes()
    e = _public_entry()
    e["verification"]["inclusionProof"]["rootHash"] = "00" * 32
    assert witness.verify_entry(e, pem, witness.PUBLIC_LOG_ID) is not None


# --- gating -----------------------------------------------------------------------------------------------

def test_off_by_default_never_dispatches_or_connects(wit, monkeypatch):
    witness, audit, configure, state = wit
    _seed(audit)
    calls = []
    monkeypatch.setattr(witness, "_dispatch", lambda: calls.append(1))
    witness.maybe_publish()
    assert calls == []
    assert witness.publish()["status"] == "off"


def test_zerotrust_egress_block_wins_over_enabled(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"network.egress_allowed": False})
    _seed(audit)
    calls = []
    monkeypatch.setattr(witness, "_dispatch", lambda: calls.append(1))
    witness.maybe_publish()
    assert calls == []
    assert witness.publish()["status"] == "off"
    assert log.posts == []


def test_plain_http_to_another_host_is_refused(wit, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure("http://example.invalid")
    _seed(audit)
    assert witness.publish()["status"] == "off"


def test_enabled_must_be_the_boolean_true(wit):
    witness, audit, configure, state = wit
    (state / "settings.json").write_text(json.dumps({"overrides": {"witness.enabled": "yes"}}), encoding="utf-8")
    import _common
    importlib.reload(_common)
    importlib.reload(witness)
    assert witness.publish()["status"] == "off"


# --- publishing -------------------------------------------------------------------------------------------

def test_publish_sends_only_head_counter_and_timestamp(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    res = witness.publish()
    assert res["status"] == "published"
    req = log.posts[0]
    env = json.loads(req["spec"]["proposedContent"]["envelope"])
    payload = json.loads(base64.b64decode(env["payload"]))
    assert set(payload) == {"counter", "head", "ts"}
    head, lines = audit._tail(audit.audit_path())
    assert payload["counter"] == lines or payload["counter"] == lines - 1  # the witness line may already be appended
    assert len(payload["head"]) == 64
    wire = json.dumps(req)
    for private in (str(state), str(Path.home()), os.environ.get("USER", "nobody-x"), os.getcwd(), "presence-state"):
        assert private not in wire


def test_the_published_head_is_the_chain_head_at_that_counter(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 4)
    witness.publish()
    env = json.loads(log.posts[0]["spec"]["proposedContent"]["envelope"])
    payload = json.loads(base64.b64decode(env["payload"]))
    hashes_ = [json.loads(x)["hash"] for x in audit.audit_path().read_text(encoding="utf-8").splitlines() if x.strip()]
    assert hashes_[payload["counter"] - 1] == payload["head"]
    assert payload["counter"] == 4


def test_the_key_is_per_install_private_and_reused_across_publishes(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    _seed(audit, 1)
    witness.publish()
    keys = {p["spec"]["proposedContent"]["verifiers"][0] for p in log.posts}
    assert len(keys) == 1
    kp = state / "witness.key"
    assert stat.S_IMODE(kp.stat().st_mode) == 0o600
    # a second install gets its own key
    pem_one = base64.b64decode(next(iter(keys)))
    kp.unlink()
    witness.publish()
    pem_two = base64.b64decode(log.posts[-1]["spec"]["proposedContent"]["verifiers"][0])
    assert pem_one != pem_two


def test_publish_records_the_log_reference_locally_and_in_the_audit_chain(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    rec = witness.records()
    assert len(rec) == 1 and rec[0]["log_index"] == 0 and rec[0]["counter"] == 3
    chain = audit.audit_path().read_text(encoding="utf-8")
    assert "witness_published" in chain
    assert audit.verify_chain()["ok"]


def test_nothing_to_publish_without_an_audit_log(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    assert witness.publish()["status"] == "nothing"
    assert log.posts == []


def test_a_failing_log_never_raises_and_leaves_state_intact(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    log.mode = "error"
    res = witness.publish()
    assert res["status"] == "failed"
    assert witness.records() == []
    assert audit.verify_chain()["ok"]


def test_a_dead_log_never_raises(wit):
    witness, audit, configure, state = wit
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    witness = configure(f"http://127.0.0.1:{port}")
    _seed(audit)
    assert witness.publish()["status"] == "failed"


def test_without_the_cryptography_package_publish_reports_unavailable(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    monkeypatch.setattr(witness, "_have_crypto", lambda: False)
    assert witness.publish()["status"] == "unavailable"
    assert log.posts == []


def test_a_response_that_does_not_commit_to_our_payload_is_not_recorded(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    real = log.add

    def lying(request):
        pc = request["spec"]["proposedContent"]
        env = json.loads(pc["envelope"])
        env["payload"] = base64.b64encode(b'{"counter":1,"head":"' + b"0" * 64 + b'","ts":1}').decode()
        return real({**request, "spec": {"proposedContent": {**pc, "envelope": json.dumps(env)}}})

    monkeypatch.setattr(log, "add", lying)
    assert witness.publish()["status"] == "failed"
    assert witness.records() == []


# --- the Stop hook path -----------------------------------------------------------------------------------

def test_maybe_publish_dispatches_once_per_interval_and_only_with_new_lines(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    calls = []
    monkeypatch.setattr(witness, "_dispatch", lambda: calls.append(1))
    witness.maybe_publish()
    witness.maybe_publish()  # same interval: no second dispatch
    assert len(calls) == 1


def test_idle_install_does_not_republish(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    st = json.loads((state / "witness.state.json").read_text(encoding="utf-8"))
    st["last_attempt"] = 0  # interval long past
    (state / "witness.state.json").write_text(json.dumps(st), encoding="utf-8")
    calls = []
    witness._dispatch = lambda: calls.append(1)
    witness.maybe_publish()
    assert calls == []  # only the witness's own audit line is new


def test_interval_has_a_floor(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.interval_seconds": 1})
    assert witness.config()["interval"] >= 900


def test_maybe_publish_swallows_everything(wit, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure("http://127.0.0.1:9")
    _seed(audit)
    monkeypatch.setattr(witness, "_dispatch", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    witness.maybe_publish()  # must not raise


def test_the_detached_child_publishes_to_the_log(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.maybe_publish()
    deadline = time.time() + 20
    while time.time() < deadline and not log.posts:
        time.sleep(0.1)
    assert len(log.posts) == 1


def test_the_stop_hook_returns_fast_with_a_dead_log(hook_runner, monkeypatch, capsys):
    run, state, repo = hook_runner
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    import audit
    importlib.reload(audit)
    audit.append("x", {})
    t0 = time.time()
    run("hook_stop", {"cwd": str(repo)},
        settings={"overrides": {"witness.enabled": True, "witness.url": f"http://127.0.0.1:{port}"}})
    assert time.time() - t0 < 5


# --- verification -----------------------------------------------------------------------------------------

def test_verify_is_witnessed_only_when_the_log_confirms_every_record(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    rep = witness.verify()
    assert rep["status"] == "witnessed", rep
    assert rep["checked"] == 1


def test_verify_offline_says_unwitnessed_never_ok(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    rep = witness.verify(online=False)
    assert rep["status"] == "unwitnessed"
    log.close()
    assert witness.verify()["status"] == "unwitnessed"  # log unreachable


def test_verify_with_no_publications_is_unwitnessed(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    assert witness.verify()["status"] == "unwitnessed"


def test_verify_under_zerotrust_stays_offline(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    witness = configure(log.url, **{"witness.log_id": log.log_id, "network.egress_allowed": False})
    assert witness.verify()["status"] == "unwitnessed"


def test_a_rewritten_history_is_diverged(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 4)
    witness.publish()
    # The agent rewrites line 2 and re-chains everything after it, so the chain itself still verifies.
    path = audit.audit_path()
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    lines[1]["details"] = {"i": "rewritten"}
    prev = lines[0]["hash"]
    for rec in lines[1:]:
        rec["prev_hash"] = prev
        body = {k: v for k, v in rec.items() if k != "hash"}
        rec["hash"] = hashlib.sha256(prev.encode() + audit._canonical(body)).hexdigest()
        prev = rec["hash"]
    path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in lines), encoding="utf-8")
    audit._write_head(len(lines), prev)
    assert audit.verify_chain()["ok"]  # the local chain alone cannot tell
    rep = witness.verify()
    assert rep["status"] == "diverged"


def test_a_deleted_publication_record_is_diverged(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    (state / "witness.jsonl").unlink()
    assert witness.verify()["status"] == "diverged"


def test_an_entry_the_log_never_saw_is_diverged(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    _age_records(state)
    log.mode = "gone"
    assert witness.verify()["status"] == "diverged"


def _age_records(state, seconds=7200):
    path = state / "witness.jsonl"
    rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines()]
    for r in rows:
        r["integrated_time"] -= seconds
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_a_fresh_entry_the_log_does_not_show_yet_is_not_a_tamper_alarm(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    log.mode = "gone"
    rep = witness.verify()
    assert rep["status"] == "unwitnessed"
    assert any("yet" in r for r in rep["reasons"])


def test_verify_stops_at_its_time_budget(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    monkeypatch.setattr(witness, "VERIFY_BUDGET", -1.0)
    rep = witness.verify()
    assert rep["status"] == "unwitnessed"
    assert rep["checked"] == 0
    assert any("time limit" in r for r in rep["reasons"])


def test_a_log_with_another_id_is_not_trusted(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    witness = configure(log.url, **{"witness.log_id": "ab" * 32})
    assert witness.verify()["status"] == "unwitnessed"


def test_a_custom_url_without_a_pinned_log_id_cannot_be_witnessed(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url)
    _seed(audit)
    witness.publish()
    assert witness.verify()["status"] == "unwitnessed"


def test_verify_reports_how_many_lines_came_after_the_last_publication(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 3)
    witness.publish()
    _seed(audit, 5)
    assert witness.verify()["lines_after_last_publish"] == 6  # the witness line plus five


# --- surface ---------------------------------------------------------------------------------------------

def test_the_schema_knows_the_witness_keys():
    schema = json.loads((Path(__file__).parent.parent / "presets" / "_schema.json").read_text(encoding="utf-8"))
    assert set(schema["witness"]) == {"enabled", "url", "interval_seconds", "log_id"}


def test_no_bundled_preset_turns_the_witness_on():
    for p in (Path(__file__).parent.parent / "presets").glob("*.json"):
        if p.name == "_schema.json":
            continue
        assert not (json.loads(p.read_text(encoding="utf-8")).get("witness") or {}).get("enabled"), p.name


def test_cli_witness_verify_prints_the_status_first(wit, log, capsys):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    import cli
    importlib.reload(cli)
    assert cli.run_witness("verify") == 0
    assert capsys.readouterr().out.startswith("witnessed")
    log.close()
    assert cli.run_witness("verify") == 1
    assert capsys.readouterr().out.startswith("unwitnessed")


def test_cli_witness_publish_respects_the_opt_in(wit, log, capsys):
    witness, audit, configure, state = wit
    _seed(audit)
    import cli
    importlib.reload(cli)
    assert cli.run_witness("publish") == 1
    assert log.posts == []


# --- review findings, reproduced red first ---------------------------------------------------------------

def _rewrite_chain_from(audit, index, details):
    path = audit.audit_path()
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    lines[index]["details"] = details
    prev = lines[index - 1]["hash"] if index else audit.GENESIS_HASH
    for rec in lines[index:]:
        rec["prev_hash"] = prev
        body = {k: v for k, v in rec.items() if k != "hash"}
        rec["hash"] = hashlib.sha256(prev.encode() + audit._canonical(body)).hexdigest()
        prev = rec["hash"]
    path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in lines), encoding="utf-8")
    audit._write_head(len(lines), prev)
    return [r["hash"] for r in lines]


def test_editing_the_recorded_head_to_match_a_rewritten_chain_is_diverged(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 4)
    witness.publish()
    new_hashes = _rewrite_chain_from(audit, 1, {"i": "rewritten"})
    recs = witness.records()
    recs[0]["head"] = new_hashes[recs[0]["counter"] - 1]  # the agent also fixes up its own record
    (state / "witness.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    assert audit.verify_chain()["ok"]
    assert witness.verify()["status"] == "diverged"


def test_a_record_missing_its_timestamp_or_key_is_never_witnessed(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    recs = witness.records()
    del recs[0]["ts"]
    (state / "witness.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    assert witness.verify()["status"] != "witnessed"


def test_verify_says_when_witnessing_began(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 3)
    witness.publish()
    _seed(audit, 2)
    witness.publish()
    rep = witness.verify()
    assert rep["status"] == "witnessed"
    assert rep["since"]["counter"] == 3
    assert isinstance(rep["since"]["integrated_time"], int)


def test_dropping_the_older_publications_shows_up_as_a_later_start(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 3)
    witness.publish()
    _seed(audit, 2)
    witness.publish()
    rest = witness.records()[1:]
    (state / "witness.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rest), encoding="utf-8")
    rep = witness.verify()
    assert rep["status"] == "diverged"  # the audit chain still names the dropped publication


def test_snapshots_never_carry_the_witness_key(wit, log, tmp_path):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    witness.publish()
    assert (state / "witness.key").exists()
    import tarfile

    import snapshot
    importlib.reload(snapshot)
    out = tmp_path / "snap.tar.gz"
    snapshot.snapshot(out)
    with tarfile.open(out) as tf:
        names = {m.name for m in tf.getmembers()}
    assert "witness.key" not in names
    assert "witness.lock" not in names
    assert "witness.state.json" not in names
    assert "witness.jsonl" in names  # the publication records may travel; the key may not


def test_a_log_that_drips_bytes_cannot_hold_a_request_past_the_deadline(wit, monkeypatch):
    witness, audit, configure, state = wit

    class Drip(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            for _ in range(1000):
                try:
                    self.wfile.write(b"x")
                    self.wfile.flush()
                except OSError:
                    return
                time.sleep(0.3)

    srv = HTTPServer(("127.0.0.1", 0), Drip)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(witness, "_TIMEOUT", 1.0)
        monkeypatch.setattr(witness, "_TOTAL", 2.0)
        t0 = time.time()
        with pytest.raises(witness._Unreachable):
            witness._http("GET", f"http://127.0.0.1:{srv.server_address[1]}/x")
        assert time.time() - t0 < 6
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_second_publisher_does_not_queue_behind_the_first(wit, log):
    import fcntl

    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit)
    with open(state / "witness.lock", "a+", encoding="utf-8") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        t0 = time.time()
        assert witness.publish()["status"] == "busy"
        assert time.time() - t0 < 3
    assert log.posts == []


def test_a_non_object_witness_setting_does_not_crash_the_cli(wit, capsys):
    witness, audit, configure, state = wit
    (state / "settings.json").write_text(json.dumps({"overrides": {"witness": "on"}}), encoding="utf-8")
    import _common
    importlib.reload(_common)
    importlib.reload(witness)
    import cli
    importlib.reload(cli)
    assert cli.run_witness("status") == 0
    assert cli.run_witness("verify") == 1
    assert "unwitnessed" in capsys.readouterr().out


def test_verify_also_names_the_newest_checked_publication(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 3)
    witness.publish()
    _seed(audit, 2)
    witness.publish()
    rep = witness.verify()
    assert rep["latest"]["counter"] == 6
    assert rep["since"]["counter"] == 3


def test_a_replaced_shorter_chain_is_published_not_ignored(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 3)
    (state / "witness.state.json").write_text(json.dumps({"last_attempt": 0, "last_lines": 50}), encoding="utf-8")
    calls = []
    monkeypatch.setattr(witness, "_dispatch", lambda: calls.append(1))
    witness.maybe_publish()
    assert calls == [1]


# --- enable and disable --------------------------------------------------------------------------------------

def _settings(state):
    return json.loads((state / "settings.json").read_text(encoding="utf-8"))


def test_cli_witness_enable_writes_the_override_and_keeps_the_rest(wit, capsys):
    w, audit, configure, state = wit
    (state / "settings.json").write_text(json.dumps({"preset": "team-oss", "overrides": {"x.y": 1}}), encoding="utf-8")
    import cli

    assert cli.run_witness("enable") == 0
    s = _settings(state)
    assert s["preset"] == "team-oss"
    assert s["overrides"] == {"x.y": 1, "witness.enabled": True}
    assert capsys.readouterr().out.startswith("enabled")
    assert cli.run_witness("disable") == 0
    assert _settings(state)["overrides"]["witness.enabled"] is False
    assert capsys.readouterr().out.startswith("disabled")


def test_cli_witness_enable_works_without_a_settings_file(wit):
    w, audit, configure, state = wit
    import cli

    assert cli.run_witness("enable") == 0
    assert _settings(state)["overrides"] == {"witness.enabled": True}


def test_cli_witness_enable_refuses_without_the_crypto_package(wit, monkeypatch, capsys):
    w, audit, configure, state = wit
    import cli

    monkeypatch.setattr(w, "_have_crypto", lambda: False)
    assert cli.run_witness("enable") == 1
    assert not (state / "settings.json").exists()
    assert "pip install --user cryptography" in capsys.readouterr().out


def test_cli_witness_enable_refuses_when_egress_is_blocked(wit, capsys):
    w, audit, configure, state = wit
    (state / "settings.json").write_text(json.dumps({"overrides": {"network.egress_allowed": False}}), encoding="utf-8")
    import cli

    assert cli.run_witness("enable") == 1
    assert "witness.enabled" not in _settings(state)["overrides"]
    assert "egress" in capsys.readouterr().out


def test_cli_witness_enable_refuses_on_immutable_settings(wit, capsys):
    w, audit, configure, state = wit
    (state / "settings.json").write_text(json.dumps({"preset": "zerotrust"}), encoding="utf-8")
    import cli

    assert cli.run_witness("enable") == 1
    assert _settings(state) == {"preset": "zerotrust"}
    assert "unlock" in capsys.readouterr().out


def test_cli_witness_enable_never_overwrites_a_corrupt_settings_file(wit, capsys):
    w, audit, configure, state = wit
    (state / "settings.json").write_text("{not json", encoding="utf-8")
    import cli

    assert cli.run_witness("enable") == 1
    assert (state / "settings.json").read_text(encoding="utf-8") == "{not json"


def test_a_crash_while_writing_the_key_leaves_no_partial_key(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 2)

    def boom(fd, mode):
        raise OSError("disk full")

    import os

    with monkeypatch.context() as m:
        m.setattr(os, "fdopen", boom)
        assert witness.publish()["status"] == "failed"
    assert not list(state.glob("witness.key*"))
    assert witness.publish()["status"] == "published"


def test_verify_survives_a_record_missing_its_uuid_or_verifier(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 2)
    assert witness.publish()["status"] == "published"
    path = state / "witness.jsonl"
    rec = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    for drop in ("uuid", "verifier"):
        cut = {k: v for k, v in rec.items() if k != drop}
        path.write_text(json.dumps(cut) + "\n", encoding="utf-8")
        rep = witness.verify()
        assert rep["status"] != "witnessed"


def test_importing_the_module_does_not_load_the_network_stack():
    """The Stop hook imports witness on every turn, so the off path must cost no network imports."""
    import subprocess
    import sys

    lib = str(Path(__file__).resolve().parent.parent / "lib")
    code = (f"import sys; sys.path.insert(0, {lib!r}); import witness, hook_stop; "
            "bad = [m for m in ('urllib.request', 'http.client', 'ssl') if m in sys.modules]; print(bad)")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "[]", out


def test_a_line_another_process_appends_during_publish_is_not_marked_published(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _seed(audit, 2)
    real = audit.append

    def racing(event, data=None, *a, **k):
        real(event, data, *a, **k)
        if event == "witness_published":
            real("other_process_line", {})

    monkeypatch.setattr(audit, "append", racing)
    assert witness.publish()["status"] == "published"
    last = json.loads((state / "witness.state.json").read_text(encoding="utf-8"))["last_lines"]
    assert last < audit._tail(audit.audit_path())[1]


# --- lookup of the log's entries by install key --------------------------------------------------------------

def _truncate_to(audit, state, keep_lines, keep_records):
    """What an agent does to hide the newest work: cut the chain tail and the publication records together."""
    lines = audit.audit_path().read_text(encoding="utf-8").splitlines()[:keep_lines]
    audit.audit_path().write_text("".join(x + "\n" for x in lines), encoding="utf-8")
    audit._write_head(len(lines), json.loads(lines[-1])["hash"])
    recs = (state / "witness.jsonl").read_text(encoding="utf-8").splitlines()[:keep_records]
    (state / "witness.jsonl").write_text("".join(x + "\n" for x in recs), encoding="utf-8")


def _two_publications(witness, audit):
    _seed(audit, 3)
    witness.publish()
    first = len(audit.audit_path().read_text(encoding="utf-8").splitlines())
    _seed(audit, 2)
    witness.publish()
    return first


def test_dropping_the_newest_records_with_the_chain_tail_is_diverged(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    first = _two_publications(witness, audit)
    _truncate_to(audit, state, first, 1)
    assert audit.verify_chain()["ok"]
    rep = witness.verify()
    assert rep["status"] == "diverged"
    assert any("lack" in r for r in rep["reasons"])


def test_an_untouched_install_still_verifies_as_witnessed_with_the_lookup(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    assert witness.verify()["status"] == "witnessed"


def test_the_lookup_sends_only_the_hash_of_the_public_key(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    witness.verify()
    pem = base64.b64decode(witness.records()[0]["verifier"])
    assert log.queries == [{"hash": "sha256:" + hashlib.sha256(pem).hexdigest()}]
    assert witness.fingerprint() == hashlib.sha256(pem).hexdigest()


def test_a_wiped_install_is_diverged_against_a_pinned_key(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    pin = witness.fingerprint()
    for name in ("witness.jsonl", "witness.key", "witness.state.json"):
        (state / name).unlink()
    audit.audit_path().unlink()
    assert witness.verify()["status"] == "unwitnessed"  # a fresh install looks new without the pin
    rep = witness.verify(pin=pin)
    assert rep["status"] == "diverged"


def test_a_fresh_key_is_diverged_against_the_pin(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    pin = witness.fingerprint()
    (state / "witness.key").unlink()
    (state / "witness.jsonl").unlink()
    _seed(audit, 1)
    witness.publish()  # republished under a fresh key
    rep = witness.verify(pin=pin)
    assert rep["status"] == "diverged"
    assert any("pinned" in r for r in rep["reasons"])


def test_the_pin_must_be_a_sha256_hex_digest(wit):
    witness = wit[0]
    good = "ab" * 32
    assert witness.parse_pin(good) == good
    assert witness.parse_pin("sha256:" + good.upper()) == good
    for bad in ("", "abc", "zz" * 32, good + "00"):
        assert witness.parse_pin(bad) is None


def test_a_publish_whose_reply_was_lost_is_not_a_tamper_alarm(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    _seed(audit, 1)
    real = witness._single

    def lost(raw):
        raise witness._Failed("reply lost")
    monkeypatch.setattr(witness, "_single", lost)
    assert witness.publish()["status"] == "failed"  # the log took the entry, we never saw the answer
    monkeypatch.setattr(witness, "_single", real)
    assert len(log.entries) == 3
    assert witness.verify()["status"] == "unwitnessed"  # nothing later confirms the chain went on past it
    _seed(audit, 1)
    assert witness.publish()["status"] == "published"
    assert witness.verify()["status"] == "witnessed"


def _foreign_entry(log):
    """An entry in the log signed by a key that is not ours."""
    key = Ed25519PrivateKey.generate()
    pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    payload = b'{"counter":1,"head":"x","ts":1}'
    t = b"application/vnd.presence.audit-head.v1+json"
    sig = key.sign(b"DSSEv1 %d %s %d %s" % (len(t), t, len(payload), payload))
    env = json.dumps({"payloadType": t.decode(), "payload": base64.b64encode(payload).decode(),
                      "signatures": [{"sig": base64.b64encode(sig).decode()}]})
    return log.add({"spec": {"proposedContent": {"envelope": env, "verifiers": [base64.b64encode(pem).decode()]}}})


def test_a_listing_with_another_keys_entry_is_skipped(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    fp = witness.fingerprint()
    log.by_key[fp] = log.by_key[fp] + [_foreign_entry(log)]
    assert witness.verify()["status"] == "witnessed"


def test_foreign_entries_cannot_crowd_out_a_dropped_one(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    monkeypatch.setattr(witness, "VERIFY_LIMIT", 2)
    first = _two_publications(witness, audit)
    fp = witness.fingerprint()
    dropped = log.by_key[fp][-1]
    _truncate_to(audit, state, first, 1)
    log.by_key[fp] = log.by_key[fp] + [_foreign_entry(log) for _ in range(5)]  # newest in the listing
    assert dropped in log.by_key[fp]
    assert witness.verify()["status"] == "diverged"


def test_a_listing_with_an_entry_the_log_does_not_have_is_not_a_tamper_alarm(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    fp = witness.fingerprint()
    log.by_key[fp] = log.by_key[fp] + ["0123456789abcdef" + "00" * 32]
    assert witness.verify()["status"] == "unwitnessed"


def test_an_oversized_listing_is_unwitnessed_not_trusted(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    monkeypatch.setattr(witness, "INDEX_LIMIT", 1)
    rep = witness.verify()
    assert rep["status"] == "unwitnessed"
    assert any("too many" in r for r in rep["reasons"])


def test_cli_status_shows_the_key_fingerprint_and_verify_takes_a_pin(wit, log, capsys, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    monkeypatch.setattr(witness, "DEFAULT_URL", log.url)  # stand in for the public log
    monkeypatch.setattr(witness, "PUBLIC_LOG_ID", log.log_id)
    _two_publications(witness, audit)
    import cli
    importlib.reload(cli)
    capsys.readouterr()
    assert cli.run_witness("status") == 0
    out = capsys.readouterr().out
    fp = witness.fingerprint()
    assert f"key: sha256:{fp}" in out
    assert cli.run_witness("verify", key=fp) == 0
    assert cli.run_witness("verify", key="nonsense") == 2


def test_the_lookup_cap_fits_under_the_response_size_limit(wit):
    witness = wit[0]
    assert witness.INDEX_LIMIT * 84 < witness._MAX_BODY  # an 80 hex uuid, two quotes and a comma


def test_status_warns_before_the_lookup_cap(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    assert not any("lookup stops" in x for x in witness.status_lines())
    monkeypatch.setattr(witness, "INDEX_LIMIT", 2)
    assert any("lookup stops" in x for x in witness.status_lines())


def test_planting_a_pending_hash_cannot_hide_dropped_records(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    first = _two_publications(witness, audit)
    dropped = list(log.entries.values())[-1]
    spec = json.loads(base64.b64decode(dropped["body"]))["spec"]
    _truncate_to(audit, state, first, 1)
    st = json.loads((state / "witness.state.json").read_text(encoding="utf-8"))
    st["pending"] = [spec["payloadHash"]["value"]]  # the hash is public in the log
    (state / "witness.state.json").write_text(json.dumps(st), encoding="utf-8")
    assert witness.verify()["status"] == "diverged"


def _plant(state, intent):
    st = json.loads((state / "witness.state.json").read_text(encoding="utf-8"))
    st["pending"] = [intent]
    (state / "witness.state.json").write_text(json.dumps(st), encoding="utf-8")


def test_a_planted_intent_with_the_wrong_head_excuses_nothing(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    first = _two_publications(witness, audit)
    rec = json.loads((state / "witness.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    _truncate_to(audit, state, first, 1)
    _plant(state, {"counter": first, "head": rec["head"], "ts": rec["ts"]})
    assert witness.verify()["status"] == "diverged"


def test_a_planted_intent_with_an_extra_key_excuses_nothing(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    rec = json.loads((state / "witness.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    _truncate_to(audit, state, rec["counter"], 1)
    _plant(state, {"counter": rec["counter"], "head": rec["head"], "ts": rec["ts"], "x": 1})
    assert witness.verify()["status"] == "diverged"


def test_a_planted_intent_for_the_newest_publication_is_not_witnessed(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    rec = json.loads((state / "witness.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    _truncate_to(audit, state, rec["counter"], 1)  # the chain ends at the witnessed head, without its publication line
    _plant(state, {"counter": rec["counter"], "head": rec["head"], "ts": rec["ts"]})  # all public in the log entry
    assert witness.verify()["status"] != "witnessed"


def test_an_excused_interrupted_publish_is_reported(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    _seed(audit, 1)
    monkeypatch.setattr(witness, "_single", lambda raw: (_ for _ in ()).throw(witness._Failed("reply lost")))
    witness.publish()
    monkeypatch.undo()
    _seed(audit, 1)
    witness.publish()
    rep = witness.verify()
    assert rep["status"] == "witnessed"
    assert rep["interrupted"] == 1


def test_planting_an_old_looking_record_cannot_hide_a_dropped_entry(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    monkeypatch.setattr(witness, "VERIFY_LIMIT", 1)  # only the newest record is checked against the log
    _seed(audit, 3)
    witness.publish()
    _seed(audit, 2)
    witness.publish()
    cut = len(audit.audit_path().read_text(encoding="utf-8").splitlines())
    _seed(audit, 2)
    witness.publish()
    dropped = witness.records()[-1]
    _truncate_to(audit, state, cut, 2)
    recs = witness.records()
    hashes = witness._chain_hashes()
    fake = {**recs[0], "uuid": dropped["uuid"], "counter": 2, "head": hashes[1]}  # an old line, the dropped entry's uuid
    lines = [json.dumps(x, separators=(",", ":")) for x in (recs[0], fake, recs[1])]
    (state / "witness.jsonl").write_text("".join(x + "\n" for x in lines), encoding="utf-8")
    assert witness.verify()["status"] == "diverged"


def test_verify_names_the_log_it_used_and_a_pin_does_not_vouch_for_another_log(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    rep = witness.verify(pin=witness.fingerprint())
    assert rep["log"] == {"url": log.url, "id": log.log_id}
    assert rep["status"] == "unwitnessed"
    assert any("other than the public one" in r for r in rep["reasons"])


def test_a_forged_audit_line_cannot_excuse_a_dropped_entry(wit, log, monkeypatch):
    """Claimed bypass: name the dropped uuid in an audit line below the newest confirmed head."""
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    monkeypatch.setattr(witness, "VERIFY_LIMIT", 1)
    _seed(audit, 3)
    witness.publish()
    _seed(audit, 2)
    witness.publish()
    cut = len(audit.audit_path().read_text(encoding="utf-8").splitlines())
    _seed(audit, 2)
    witness.publish()
    dropped = witness.records()[-1]["uuid"]
    _truncate_to(audit, state, cut, 2)
    path = audit.audit_path()
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    lines[1]["event"] = "witness_published"
    lines[1]["details"] = {"uuid": dropped, "log_index": 9, "counter": 2}
    prev = lines[0]["hash"]
    for rec in lines[1:]:
        rec["prev_hash"] = prev
        body = {k: v for k, v in rec.items() if k != "hash"}
        rec["hash"] = hashlib.sha256(prev.encode() + audit._canonical(body)).hexdigest()
        prev = rec["hash"]
    path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in lines), encoding="utf-8")
    audit._write_head(len(lines), prev)
    assert witness.verify()["status"] == "diverged"


def test_a_local_key_that_differs_from_the_records_is_diverged_without_a_pin(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    (state / "witness.key").unlink()
    witness._private_key()  # a fresh key; the records still name the old one
    rep = witness.verify()
    assert rep["status"] == "diverged"
    assert any("key" in r for r in rep["reasons"])


def test_an_index_that_omits_an_entry_we_just_confirmed_is_unwitnessed(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    monkeypatch.setattr(witness, "FRESH", 0)  # the fake log's entries are new; treat them as old enough to be indexed
    fp = witness.fingerprint()
    log.by_key[fp] = log.by_key[fp][:-1]
    rep = witness.verify()
    assert rep["status"] == "unwitnessed"
    assert any("incomplete" in r for r in rep["reasons"])


def test_a_mirror_claiming_the_public_log_id_is_not_trusted(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    monkeypatch.setattr(witness, "PUBLIC_LOG_ID", log.log_id)  # the fake stands in for the public log's key
    _two_publications(witness, audit)
    rep = witness.verify()
    assert rep["status"] == "unwitnessed"
    assert any("another address" in r for r in rep["reasons"])


def _rewrite_everything(audit, state, witness):
    """Re-chain every audit line from the first, and point each old record at its new head."""
    path = audit.audit_path()
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    lines[0]["details"] = {"rewritten": True}
    prev = "0" * 64 if lines[0]["prev_hash"] == "0" * 64 else lines[0]["prev_hash"]
    for rec in lines:
        rec["prev_hash"] = prev
        body = {k: v for k, v in rec.items() if k != "hash"}
        rec["hash"] = hashlib.sha256(prev.encode() + audit._canonical(body)).hexdigest()
        prev = rec["hash"]
    path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in lines), encoding="utf-8")
    audit._write_head(len(lines), prev)
    recs = witness.records()
    for r in recs:
        r["head"] = lines[r["counter"] - 1]["hash"]
    (state / "witness.jsonl").write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in recs), encoding="utf-8")


def test_a_full_rewrite_hidden_behind_many_new_publications_is_diverged(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    monkeypatch.setattr(witness, "VERIFY_LIMIT", 2)
    for _ in range(4):
        _seed(audit, 2)
        witness.publish()
    _rewrite_everything(audit, state, witness)
    for _ in range(3):  # more new publications than one run checks, all under the same key
        _seed(audit, 1)
        witness.publish()
    assert audit.verify_chain()["ok"]
    assert witness.verify()["status"] == "diverged"


def test_a_repeated_publication_record_is_diverged(wit, log):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    _two_publications(witness, audit)
    first = (state / "witness.jsonl").read_text(encoding="utf-8").splitlines()[0]
    with open(state / "witness.jsonl", "a", encoding="utf-8") as f:
        f.write(first + "\n")  # a copy would dilute the sample of older records
    rep = witness.verify()
    assert rep["status"] == "diverged"
    assert any("repeated" in r for r in rep["reasons"])


def test_the_older_sample_always_holds_the_first_record_and_counts_the_rest(wit):
    witness = wit[0]
    limit, take = witness.VERIFY_LIMIT, witness.SAMPLE_OLDER
    for older_n, want in ((0, 0), (1, 1), (take, take), (take + 20, take)):
        recs = list(range(older_n + limit))
        picks, unchecked = witness._older_sample(recs)
        assert len(picks) == want
        assert len(set(picks)) == want
        assert all(p < older_n for p in picks)
        assert older_n == 0 or picks[0] == 0
        assert unchecked == older_n - want


def test_more_unrecorded_entries_than_one_run_checks_is_reported(wit, log, monkeypatch):
    witness, audit, configure, state = wit
    witness = configure(log.url, **{"witness.log_id": log.log_id})
    first = _two_publications(witness, audit)
    _seed(audit, 1)
    witness.publish()
    _truncate_to(audit, state, first, 1)
    monkeypatch.setattr(witness, "VERIFY_LIMIT", 1)
    rep = witness.verify()
    assert rep["status"] == "diverged"
    assert any("more unrecorded entries" in r for r in rep["reasons"])


def test_a_pin_is_refused_outside_verify(wit, capsys):
    import cli
    assert cli.run_witness("status", "a" * 64) == 2
    assert cli.run_witness("publish", "a" * 64) == 2
    assert "witness verify` only" in capsys.readouterr().err
