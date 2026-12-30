# presence: Zero-Trust profile

The `zerotrust` preset is for environments where you want `presence` to behave as if the plugin, the local user account, and the workspace are all potentially compromised.

It is **opt-in**. Everything below is off by default. The safest way to start is to choose it at install time, so that no hook ever runs under the default preset and nothing is written in plain text first:

```
./install.sh --preset zerotrust
# or, with the one-liner: curl -fsSL .../install.sh | bash -s -- --preset zerotrust
```

The installer refuses `zerotrust` unless the `cryptography` library and an OS keychain tool (macOS `security`, Linux `secret-tool`) are present, because without them state would silently stay in plain text; install `cryptography` (`pip install --user cryptography`) and rerun. It also refuses to change a locked zerotrust install, and it tells you if earlier plain state exists (`/presence-reset --crypto` starts clean). To switch an existing install instead:

```
/presence-preset use zerotrust
```

Switching later leaves anything already written in plain text where it is.

## What it adds

Each control below is shipped in v0.2.

> **v0.3.1 correctness fix (relevant to existing zerotrust users)**: until v0.3.1, `lib/events.py` (`peek_events` and `drain_events`) used raw `json.loads` on every line. Under `events.encrypted=true` (this preset), every appended event was stored encrypted on disk but read back as the opaque envelope `{"_e":...,"n":...,"c":...}` with no `kind`, so `summarize_events` and the calibrated-confidence gate silently dropped every event. v0.3.1 routes both paths through the per-line decryption logic. No data migration needed; the encrypted-on-disk format is unchanged. Existing `pending.jsonl` files become readable again immediately on upgrade.

| Control | Standard presets | Zero-Trust preset |
|---|---|---|
| Plugin file integrity | not checked | SHA-256 manifest verified at SessionStart; on mismatch, all hooks remain inert for the rest of the session |
| State at rest | plain JSONL/MD | the JSONL state files (events, claims, outcomes, confidence, receipts) are AES-GCM encrypted per line (12-byte nonce + tag), data key wrapped in OS keychain (macOS `security`, Linux `secret-tool`); mixed plain+encrypted files supported per-line. If encryption cannot work (library, keychain or key missing) a record is not written at all, never written in plain text, and SessionStart reports a hook error. The project model `model.md` is encrypted per entry the same way (the header stays plain), so it is no longer hand-editable: `python3 lib/cli.py model show` prints it and `model replace` swaps it from stdin, which is what `/presence-curate` uses. It still reaches the model's context in plain text, and an MCP client reads it as text. The hash-only tree state is not encrypted |
| Logged commands | standard redaction | aggressive redaction (32+ hex blob, 40+ b64 blob, any uppercase env-style assignment) |
| Network egress | optional `gh` PR check, release-freshness check, webhook notifier available | all disabled -- release-freshness check and webhook notifier via `network.egress_allowed: false` (wins regardless of the feature's own toggle); `gh` PR check via its own `telemetry.gh_pr_check` flag |
| Commit/push gate | warn or off | hard block until verified test/build evidence exists, in a repository with a runner the gate recognises (without one no evidence is possible, so it does not block) |
| Stop-hook gate | silent (logged to `confidence.jsonl`) | hard block (re-prompts the model on unhedged success without evidence) |
| Audit log | not produced | hash-chained append-only log at `~/.claude/presence/audit.jsonl`: edits, deletions and reordering by anyone who cannot also rewrite the log are detectable (a process running as you can still recompute it) |
| Transcript reads | up to 256 KiB | 256 KiB cap + path must be under `~/.claude/projects/` |
| Settings immutability | direct edit | `presence-unlock` flow required (TTL'd marker) before any settings.json or preset write |
| State permissions | `0o700` / `0o600` | enforced and verified every session |

## What it requires you to install

`presence` is stdlib-only at runtime by default. The Zero-Trust profile needs the `cryptography` library for AES-GCM:

```bash
pip install --user cryptography
```

If `cryptography` is missing or the OS keychain backend is unavailable, presence writes nothing (records and model entries alike) instead of writing plain text, and reports it once an hour in `~/.claude/presence/logs/errors.log`. `/presence-doctor` and `/presence-status --zerotrust` surface the degradation.

## Threat model

Zero-Trust mode assumes:

1. **The plugin may have been tampered with** between install and use. Mitigation: SessionStart fail-closed integrity check.
2. **Other local processes may try to read presence state.** Mitigation: AES-GCM at rest with key wrapped in the OS keychain + `0o600` file permissions.
3. **The workspace contains hostile content** (e.g. a malicious commit message designed to inject context). Mitigation: aggressive redaction + hard gates.
4. **Network egress is monitored.** Mitigation: no calls leave the machine.
5. **Audit trail is required for compliance review.** Mitigation: tamper-evident append-only log with per-line hash chain.
6. **Settings should not change without an explicit conscious step.** Mitigation: settings.json and preset writes refused unless `/presence-unlock` was invoked in the last 60 seconds.

It does **not** defend against:
- A compromised Claude Code binary.
- A compromised OS-level user account (an attacker with shell access can read the keychain entry as you).
- Hardware-level attacks.

## How to verify it's actually working

```
/presence-status --zerotrust
```

Reports the current status of each control:

- Active preset (must be `zerotrust` for ZT controls to actually fire)
- Plugin integrity (`OK` / `FAILED: N missing, M mismatched`)
- Crypto availability (`OK (cryptography lib + macos keychain)` or `FAIL`)
- Audit chain (`OK (N lines verified)` or `FAIL (...)`) 
- Settings immutability (`ON (locked)` / `ON (currently UNLOCKED)` / `OFF`)
- Network egress
- State directory permissions (`0o700` enforced)

## Manifest integrity

The integrity manifest (`MANIFEST.lock`) is regenerated by CI on every release and shipped with the plugin. To verify manually:

```bash
PYTHONPATH="${CLAUDE_PLUGIN_ROOT}/lib" python3 "${CLAUDE_PLUGIN_ROOT}/lib/integrity.py" --verify
```

Under the zerotrust preset, SessionStart auto-runs this check. A missing, modified, or **extra** (undeclared) file under the tracked globs counts as a mismatch: an added `lib/*.py` would shadow a real import via `PYTHONPATH`, so addition is treated as tampering too. On mismatch, every hook in the session exits silently after writing `~/.claude/presence/.integrity-blocked`, and the failure is recorded in the audit log. The next clean SessionStart removes the marker.

Because the plugin directory is integrity-checked, do not drop custom presets into the plugin's `presets/` directory under zerotrust; that would fail the gate. Custom presets belong in `~/.claude/presence/presets/<name>.json`, which `_load_preset` reads first and which sits outside the manifest scope.

## Moving zerotrust state between machines

Zerotrust state is encrypted with a data key that lives in one machine's OS keychain, so a plain snapshot would be unreadable anywhere else. A sealed snapshot solves that:

```bash
# on the old machine
export SNAP_PW='a passphrase of at least 8 characters'
~/.claude/plugins/presence/install.sh --snapshot ~/presence.snap --passphrase-env SNAP_PW

# on the new machine (same flag opens it)
~/.claude/plugins/presence/install.sh --restore ~/presence.snap --overwrite --passphrase-env SNAP_PW
```

`--passphrase-prompt` asks for the passphrase instead (and asks twice when sealing). The passphrase is never accepted on the command line, so it stays out of `ps` and shell history.

How it works: the old machine decrypts the encrypted `*.jsonl` records in memory, seals the whole archive with a key derived from your passphrase (scrypt, then AES-256-GCM), and writes it. The new machine opens it, then re-encrypts the same files under its own keychain key before putting anything on disk. Nothing is written to the state directory until the whole archive has been read and checked, and the final swap rolls back if it fails halfway.

What can go wrong, and what happens:

| Situation | Result |
|---|---|
| Wrong passphrase, or any flipped byte in the archive | Restore refuses; state untouched |
| The old machine's key is gone, so some lines cannot be decrypted | The snapshot aborts and names the file; no archive is written |
| The new machine has no usable keychain key | Restore refuses before touching state |
| An archive asks for an unreasonable scrypt cost | Refused before any key is derived |
| Passphrase shorter than 8 characters | Refused when sealing |

Limits: a lost passphrase is unrecoverable, and the archive is only as strong as the passphrase. A sealed snapshot also decrypts your state on the source machine for the moment it is being sealed, so run it on a machine you trust.

## Audit log

Path: `~/.claude/presence/audit.jsonl`

Each line:

```json
{"ts": 1714074000, "event": "preset_switch", "preset": "zerotrust",
 "details": {...}, "prev_hash": "<hex64>", "hash": "<hex64>"}
```

`hash = sha256(prev_hash || canonical_json(line_without_hash))`. Tampering with any past line invalidates every subsequent line's hash check.

Verify the chain:

```bash
PYTHONPATH="${CLAUDE_PLUGIN_ROOT}/lib" python3 "${CLAUDE_PLUGIN_ROOT}/lib/integrity.py" --audit-verify
```

Returns line counts plus indices of any tampered, broken-link, or corrupt entries, and flags a log that is shorter than its recorded head (`audit.head` next to the log, updated on every append).

Under the zerotrust preset, SessionStart also runs this check and fails closed: on a broken chain every hook is inert for the session (same `.integrity-blocked` marker as the manifest gate). To recover, inspect the log, then:

```bash
PYTHONPATH="${CLAUDE_PLUGIN_ROOT}/lib" python3 "${CLAUDE_PLUGIN_ROOT}/lib/integrity.py" --audit-rotate
```

This moves the bad log to `audit.jsonl.broken-<ts>` and starts a fresh chain whose first line (`audit_rotated`) records the old log's last hash and line count. The check is local tamper-evidence, not attestation: anyone who can edit both `audit.jsonl` and `audit.head` can still rewrite history. The opt-in [witnessed audit head](security.md#witnessed-audit-head-opt-in) anchors the head outside the machine. Zerotrust keeps it off.

### Size limits

Only operator-level events enter the log: preset switches, sealed snapshot export and restore, log rotation, and `integrity_fail`. Ordinary tool use never does, so a healthy install adds a handful of lines a year. The one automatic growth path is `integrity_fail`, which adds a line per session while an install stays broken.

Verification and append are both linear in log size, and SessionStart verifies the whole log under `fail_closed`. Measured on an Apple M1 Pro, Python 3.15, 280-byte lines (memory is the growth over a bare interpreter):

| Lines | Verify | Append | Verify memory |
|---|---|---|---|
| 1,000 | 6 ms | 0.8 ms | +0.7 MB |
| 10,000 | 52 ms | 2.4 ms | +9 MB |
| 100,000 | 0.5 s | 19 ms | +90 MB |
| 500,000 | 2.5 s | 90 ms | +452 MB |

`tests/test_audit.py::test_chain_at_the_documented_limit` pins 100,000 lines. A full SessionStart on that log took 0.7 s against 0.2 s on an empty one, and the number of project directories (tested at 500) made no measurable difference. Past roughly a million lines the walk costs seconds and about a gigabyte per session. If a log ever gets there, rotate it with `--audit-rotate`. Incremental verification from the last checkpoint is the fix if real logs ever approach the limit; the data says they will not, so it is not built.

## Encryption-at-rest specifics

- Algorithm: AES-256-GCM (96-bit nonce, 128-bit tag).
- Format per line: `{"_e":"aes-gcm-v1","n":"<base64 nonce>","c":"<base64 ciphertext+tag>"}`.
- Data key: 256-bit, generated by `secrets.token_bytes(32)` on first use, stored in macOS Keychain (`security add-generic-password`) or Linux secret-service (`secret-tool`).
- Per-line encryption with a fresh random nonce. Nonces are not reused across lines.
- Files can be **mixed**: a line that already exists from a prior plain session decrypts as plain; new lines append encrypted.
- Reader auto-detects per line via the `_e` field. No file rename or migration required.
- Key rotation: `/presence-reset --crypto` rotates the keychain entry and wipes encrypted state files (history beyond the rotation point becomes unreadable).

## Settings immutability and unlock

```
/presence-unlock           # 60s default TTL
/presence-unlock --ttl 30  # custom TTL
```

While the unlock marker is active (and not expired), `/presence-preset use ...` and direct `settings.json` writes are permitted. Otherwise they're refused with an explanatory error. The unlock marker is a normal file at `~/.claude/presence/.unlocked` containing the expiry unix timestamp; a user with shell access can always rm it directly. This is a tamper-resistance signal, not a security barrier.

## What you give up

- **Convenience.** Hard commit gates can interrupt flow when you're confident but didn't run tests.
- **Speed.** SessionStart's integrity check adds ~10-50 ms; encryption adds ~2 ms per appended event.
- **The optional outcome check** (PR merge/close) is unavailable.
- **Any `cryptography` dep.** Default presets stay stdlib-only. Only zerotrust pulls it in.

If those costs are unacceptable for day-to-day work, use `enterprise-strict` instead. It keeps the hard commit gate and stop-action block but drops encryption + integrity-fail-closed.

## Disabling

```
/presence-unlock           # required if currently locked
/presence-preset use solo-dev
```

Switching back leaves any encrypted state on disk. New writes go plain. Old encrypted lines stay readable as long as the keychain key is still present. To wipe: `/presence-reset --crypto` rotates the key and removes the encrypted state directories and the encrypted entries of every project model (plain entries stay).
