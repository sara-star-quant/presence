"""Witness scale bench: what verification costs as a year of hourly publications piles up.

Measures, without touching any real log:
  local    witness.verify(online=False): records parse, chain walk, head comparison
  sweep    the install-key lookup against a loopback stand-in for the log (index reply of N entries)
  entry    the cryptographic check of one log entry (checkpoint, entry timestamp, Merkle proof)

N is the number of publications. The audit chain holds ten lines per publication.
Needs the cryptography package. Usage: python3 bench/witness_scale.py [--runs 5] [--sizes 1000,8800,30000]
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import statistics
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import REPO_ROOT, env_info  # noqa: E402

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
except ImportError as exc:
    raise SystemExit("bench/witness_scale.py needs the cryptography package") from exc

LOG_ID = "ab" * 32
LINES_PER_PUBLICATION = 10


def _seed(state: Path, n: int) -> str:
    """Write a valid audit chain and n publication records straight to disk. Returns the key fingerprint."""
    sys.path.insert(0, str(REPO_ROOT / "lib"))
    from audit import GENESIS_HASH, _canonical, _write_head

    pem = b"-----BEGIN PUBLIC KEY-----\nbench\n-----END PUBLIC KEY-----\n"
    verifier = base64.b64encode(pem).decode()
    prev = GENESIS_HASH
    hashes = []
    with open(state / "audit.jsonl", "w", encoding="utf-8") as f:
        for i in range(n * LINES_PER_PUBLICATION):
            rec = {"ts": 1700000000 + i, "event": "bench", "preset": "balanced", "details": {"i": i}, "prev_hash": prev}
            prev = hashlib.sha256(prev.encode("ascii") + _canonical(rec)).hexdigest()
            rec["hash"] = prev
            hashes.append(prev)
            f.write(json.dumps(rec, separators=(",", ":")) + "\n")
    _write_head(len(hashes), prev)
    with open(state / "witness.jsonl", "w", encoding="utf-8") as f:
        for k in range(1, n + 1):
            c = k * LINES_PER_PUBLICATION
            rec = {"uuid": "0123456789abcdef" + f"{k:064x}", "log_index": k, "integrated_time": 1700000000 + c,
                   "log_id": LOG_ID, "head": hashes[c - 1], "counter": c, "ts": 1700000000 + c,
                   "verifier": verifier, "url": "http://127.0.0.1"}
            f.write(json.dumps(rec, separators=(",", ":")) + "\n")
    return hashlib.sha256(pem).hexdigest()


def _stub(ids: list[str]):
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    index = json.dumps(ids).encode()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, data):
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self._send(200, index)

        def do_GET(self):
            self._send(200, pem) if self.path.endswith("publicKey") else self._send(404, b"{}")

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, pem


def _ms(fn, runs: int) -> float:
    out = []
    for _ in range(runs):
        t = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(out), 1)


def bench(n: int, runs: int) -> dict:
    with tempfile.TemporaryDirectory() as d:
        state = Path(d)
        os.environ["PRESENCE_STATE"] = d
        fp = _seed(state, n)
        ids = ["0123456789abcdef" + f"{k:064x}" for k in range(1, n + 1)]
        srv, pem = _stub(ids)
        (state / "settings.json").write_text(json.dumps({"overrides": {
            "witness.enabled": True, "witness.url": f"http://127.0.0.1:{srv.server_address[1]}",
            "witness.log_id": LOG_ID}}), encoding="utf-8")
        for m in ("_common", "audit", "witness"):
            sys.modules.pop(m, None)
        import witness

        row = {"publications": n, "audit_lines": n * LINES_PER_PUBLICATION,
               "records_bytes": (state / "witness.jsonl").stat().st_size,
               "audit_bytes": (state / "audit.jsonl").stat().st_size,
               "index_reply_bytes": len(json.dumps(ids))}
        from audit import _tail, audit_path

        row["audit_scan_ms"] = _ms(witness._audited_uuids, runs)
        row["local_verify_ms"] = _ms(lambda: witness.verify(online=False), runs)
        row["publish_chain_read_ms"] = _ms(lambda: _tail(audit_path()), runs)
        recs = witness.records()
        v = witness._view()

        def sweep():
            rep = {"reasons": [], "checked": 0}
            witness._sweep(v, pem, fp, {r["uuid"] for r in recs}, rep, diverged=[], began=time.monotonic())
            return rep

        if n <= witness.INDEX_LIMIT:
            row["sweep_ms"] = _ms(sweep, runs)
        else:
            row["sweep_ms"] = None
            row["sweep_note"] = f"over INDEX_LIMIT ({witness.INDEX_LIMIT}): verify stops with 'too many entries'"
        srv.shutdown()
        return row


def entry_ms(runs: int) -> float:
    sys.path.insert(0, str(REPO_ROOT / "lib"))
    import witness

    fx = REPO_ROOT / "tests" / "fixtures" / "rekor"
    entry = next(iter(json.loads((fx / "public-entry-dsse.json").read_text(encoding="utf-8")).values()))
    key = (fx / "public-log-key.pem").read_bytes()
    if witness.verify_entry(entry, key, witness.PUBLIC_LOG_ID) is not None:
        raise SystemExit("the captured public entry no longer verifies")
    return _ms(lambda: witness.verify_entry(entry, key, witness.PUBLIC_LOG_ID), max(runs, 20))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--sizes", default="1000,4000,8800,10000,30000")
    a = ap.parse_args()
    rows = [bench(int(s), a.runs) for s in a.sizes.split(",")]
    print(json.dumps({"bench": "witness_scale", "env": env_info(), "entry_check_ms": entry_ms(a.runs), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
