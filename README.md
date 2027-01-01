# presence

[![CI](https://github.com/sara-star-quant/presence/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sara-star-quant/presence/actions/workflows/ci.yml)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/13085/badge)](https://www.bestpractices.dev/projects/13085)
[![Latest release](https://img.shields.io/github/v/release/sara-star-quant/presence?sort=semver&cacheSeconds=60)](https://github.com/sara-star-quant/presence/releases)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%20%7C%203.13%20%7C%203.14-blue)](.github/workflows/ci.yml)
[![Fuzzing](https://img.shields.io/badge/fuzzing-hypothesis%20%2B%20ClusterFuzzLite-success)](fuzz)

**When Claude Code says "done", presence checks that a test or build actually ran on that code.**

presence is a Claude Code plugin. It compares an agent's success claims ("fixed", "works", "done") with test and build evidence tied to the exact state of your git working tree. The check is deterministic and local: no model judges the claim, nothing leaves your machine by default and presence stores no file content.

![presence repo architecture](diagrams/presence-repo.svg)

## Quick start

```bash
curl -fsSL https://raw.githubusercontent.com/sara-star-quant/presence/main/install.sh | bash
~/.claude/plugins/presence/install.sh --verify
```

Restart Claude Code and run `/presence-status`. There is no per-project setup. Prefer the plugin marketplace, a git clone, or a stricter preset from the first run? See [Install options](#install-options).

## What you get

1. **Calibrated confidence.** When the agent claims success, the Stop hook checks for a passing test or build since the last change to the code. It judges the working tree, so edits made by a shell command or a checkout count. An optional gate does the same for `git commit` and `git push` and a commit can carry a receipt of what ran before it ([receipts](docs/receipts.md)).
2. **Outcome memory.** presence tracks what Claude committed and watches for reverts, amends and closed PRs. Later sessions see "your last 3 changes here were reverted within 24h". The log is local and off the network.
3. **Event digest.** File changes, test failures and build results between turns surface at your next prompt.
4. **Living project model.** Claude keeps short notes about each repository it touches instead of re-deriving the architecture every session.

### What you see on day one

The gate only judges a repository where a test or build could ever satisfy it. In a folder with no recognised runner it stays quiet. The default preset (`solo-dev`) records an unverified claim and shows no warning, so a fresh install is silent until you pick a stricter level below.

## Pick a strictness level

Switch any time with `/presence-preset use <name>`.

| Preset | Model | Outcome log (local) | Commit gate | Stop gate | At rest |
|---|---|---|---|---|---|
| `solo-dev` (default) | on, terse | on, no PR check | off (advisory only via Stop) | silent (logged, surfaced next session) | plain |
| `team-oss` | on, verbose | on, PR check | warn (advisory text injected) | silent | plain |
| `enterprise-strict` | on, verbose, audit | on, PR check, audit log | block (refuses commit) | block (re-prompts on unverified success) | plain |
| `zerotrust` | on, terse, encrypted, audit | on, encrypted, audit, no PR check | block | block | AES-GCM + keychain |

- `solo-dev` suits a personal project: it learns, it does not nag.
- `team-oss` warns at `git commit` and checks PR outcomes through `gh`.
- `enterprise-strict` blocks a commit or a stop on an unverified success claim and keeps an audit log.
- `zerotrust` adds encryption at rest, fail-closed integrity checks and no network ([docs/zerotrust.md](docs/zerotrust.md)).

Custom presets: drop `<name>.json` in `~/.claude/presence/presets/`. Common tweaks are in [docs/recipes.md](docs/recipes.md).

## Privacy and security at a glance

- **Local only.** No analytics, no remote telemetry. The default preset makes no outbound calls. Every opt-in network feature (PR status through `gh`, release check, webhook notifier, the witness below) is off unless you enable it and `zerotrust` forces all of them off.
- **presence redacts secrets before it writes anything.** Composable profiles cover EU PII, US PII and PCI-DSS ([docs/compliance.md](docs/compliance.md) says what that does and does not cover).
- **State is private to your user.** Directory `0700`, files `0600`, re-tightened at every session start.
- **Not defended:** a compromised Claude Code binary or a compromised local account. The commit gate is an advisory nudge, not an access control.

Full threat model (T1 to T21, each pinned by a named test): [docs/security.md](docs/security.md). Report vulnerabilities privately through [SECURITY.md](SECURITY.md).

## Works with your other tools

- **MCP server (read-only).** Claude Desktop, Cursor, Continue and other MCP clients can read the project model and outcome log ([docs/mcp.md](docs/mcp.md)).
- **AGENTS.md adapter (read-only).** One environment variable lets Codex, Gemini CLI, Windsurf, Copilot and other AGENTS.md-aware tools read the same context ([docs/multi-host.md](docs/multi-host.md)).

## Install options

**Plugin marketplace**

```
/plugin marketplace add github.com/sara-star-quant/presence
/plugin install presence
```

**Git clone**

```bash
git clone https://github.com/sara-star-quant/presence ~/code/presence
~/code/presence/install.sh
```

**Start under a stricter preset.** `./install.sh --preset zerotrust` (or `curl ... | bash -s -- --preset zerotrust`) chooses it before any hook runs. The installer refuses `zerotrust` unless encryption can work and the flag never changes an install that is already locked.

The installer is idempotent and makes no outbound calls beyond fetching itself. It checks for Python 3.12+, symlinks the plugin into `~/.claude/plugins/presence`, creates `~/.claude/presence/` with `0700` perms, writes `MANIFEST.lock` and pre-compiles `lib/`. Without Python 3.12+ it warns and continues and presence stays inactive until one is on `PATH`. Add `-s -- --bootstrap` to install Python 3.13 through [uv](https://github.com/astral-sh/uv) (one call to astral.sh, opt-in).

`--verify` checks the symlink, plugin registration, perms, Python, the manifest and all 6 hooks against the real `lib/` tree. Exit 0 means ready. `--verify --json` is machine-readable. Inside Claude Code, `/presence-status` shows the active preset and store sizes and `/presence-doctor` runs the full diagnostic (`--fix` repairs permissions, a missing manifest or a leftover `.integrity-blocked` marker).

<details>
<summary>Zero-Trust needs the cryptography library: which Python to install it into</summary>

The Zero-Trust preset's at-rest encryption needs the `cryptography` library in the Python presence uses and the installer refuses `--preset zerotrust` without it. Homebrew and most distros mark the system Python as PEP 668 externally managed, so pick the path that matches how you got Python:

```bash
# A. You used --bootstrap (presence has its own uv-managed Python).
"$(cat ~/.claude/presence/.python_bin)" -m pip install cryptography

# B. Homebrew or system Python, overriding PEP 668 (user site, not system).
python3 -m pip install --user --break-system-packages cryptography

# C. Isolated: a venv that presence is pinned to.
python3 -m venv ~/.claude/presence-venv
~/.claude/presence-venv/bin/pip install cryptography
echo "$HOME/.claude/presence-venv/bin/python3" > ~/.claude/presence/.python_bin
```

If unsure which Python presence uses, `/presence-doctor` prints it on the `pinned python` and `python` lines. Every other preset and the rest of the Zero-Trust controls are stdlib-only.

</details>

**Update.** `~/.claude/plugins/presence/install.sh --update` runs `git fetch`, `git pull --ff-only` and the installer again and refuses on a dirty tree. Installs from the `/plugin` flow update through Claude Code. To see the latest release in `/presence-doctor`, set `{ "update_check": { "enabled": true } }` in `~/.claude/presence/settings.json` (one anonymous GET to `api.github.com` per 24 h, off by default, forced off under `zerotrust`).

**Uninstall.** `/plugin uninstall presence`, or `~/.claude/plugins/presence/install.sh --uninstall` for a local install. State in `~/.claude/presence/` stays unless you pass `--purge`. Under Zero-Trust, also run `/presence-reset --crypto` to rotate the keychain key and wipe encrypted state.

## Status

Pre-1.0 (0.21.x). Read this before depending on it.

- **Contract.** Preset keys, hook events and the `hook` and `mcp` CLI commands are additive-only within 0.x, enforced by `tests/test_contract.py` ([docs/contract.md](docs/contract.md)). Older state keeps opening: CI runs the current hooks against state from earlier releases, back to v0.7.1. The receipt and witness commands are experimental.
- **Host compatibility.** presence depends on Claude Code's hook payloads. CI replays payloads captured from the real host. Nothing runs the live host in CI, so a newer Claude Code stays unverified until someone re-captures payloads. When a payload lacks what a hook needs, the hook stays quiet and logs a warning that `/presence-doctor` shows.

  | Claude Code | Status |
  |---|---|
  | 2.1.325 | tested, real payloads captured 2026-11-14 |
  | 2.1.327 | tested, real payloads captured and live suite passed 2026-11-18 |
  | 2.1.329 | live suite passed 2026-11-26; payloads not yet captured |
- **Testing.** Over 1,700 tests on Linux (x86_64, arm64, Python 3.12 to 3.14) and macOS (Python 3.13). Hypothesis fuzzes the snapshot, audit and redaction parsers on every PR. Atheris does the same under ClusterFuzzLite nightly.
- **Maintenance.** Single maintainer. [GOVERNANCE.md](GOVERNANCE.md) has the continuity plan. How far this is from 1.0: [docs/v1-readiness.md](docs/v1-readiness.md).

## For nerds: how the gate decides

- **Evidence belongs to one tree.** A test or build run counts for the git tree it ran against. Any later edit, through the editor, a shell command or a checkout, makes the evidence not apply and the gate sees it because it hashes the working tree rather than replaying event order.
- **Runner recognition.** The gate reads the runner's own summary, so a pipe or `||` that hides the exit code does not hide the result. It understands pytest, cargo, go, jest, vitest, Gradle and Maven. Zero-test and skipped runs do not count. .NET is open ([#223](https://github.com/sara-star-quant/presence/issues/223)).
- **Hash-chained audit log.** Each audit line commits to the one before. The chain detects corruption and truncation and the fail-closed integrity gate keeps hooks inert rather than running on state they cannot trust.
- **Witnessed audit head (opt-in, 0.20).** A process running as you can rewrite the whole chain. `python3 lib/cli.py witness enable` publishes the chain head (hash, line count, timestamp, nothing else) to a Rekor transparency log at most once an hour, under a per-install Ed25519 key. `witness verify` checks each entry's inclusion proof, signed checkpoint and signed timestamp and prints `witnessed`, `unwitnessed` or `diverged`. Offline is never all-clear. Since 0.21, `witness verify --key <fingerprint>` pins your install key, so a wiped state or a re-signed chain reports `diverged`. [docs/security.md](docs/security.md) states the limits.
- **Evidence that outlives the session.** A commit can carry an SSH-signed receipt in a git note. CI can attest the test run for a tree and `python3 lib/cli.py verify-evidence <sha> --repo <owner/name>` checks the attestation without presence installed ([docs/receipts.md](docs/receipts.md), experimental).
- **Optional Rust client.** `./install.sh --build-ext` compiles it locally, `--download-ext` fetches a checksum-verified binary (add `--require-attestation` to refuse it unless `gh` also verifies its build attestation). Without it, hooks run on the stdlib-only path. Runtime dependencies: none, except `cryptography` for Zero-Trust encryption and the witness.

| Metric | Default (stdlib) | With the Rust client | Method |
|---|---|---|---|
| Cold hook startup | 82 ms median | **8.9 ms median** | n=50 / n=30, `bench/cold_startup.py` |
| SessionStart populated | 112 ms median | **9.1 ms median** | 10 KB model + 100 events + 50 claims |
| Aggregate session (77 fires) | 6.4 s | **770 ms** | n=10 / n=5, `bench/aggregate_session.py` |
| Install + first /presence-status | 245 ms total | 245 ms total | n=25, `bench/install_to_working.py` |

All measurements: macOS arm64, Python 3.14.4. Reproduce with `python3 bench/<name>.py --runs N` ([bench/README.md](bench/README.md), history in [bench/HISTORY.md](bench/HISTORY.md)).

Surface: 4 presets, 6 hooks, 7 slash commands, 3 skills, 1 subagent, 1 MCP server, 1 cross-tool adapter, 3 redaction profiles.

| Platform | Python hooks | Pre-built Rust client | Tests in CI |
|---|---|---|---|
| macOS arm64 | supported | yes | yes |
| macOS x86_64 | supported | yes (cross-built) | no, no runner |
| Linux x86_64 | supported | yes | yes |
| Linux arm64 | supported | yes | yes |
| Windows via WSL2 | supported (it is Linux) | follows the WSL distro | no |
| Windows native | unsupported ([#9](https://github.com/sara-star-quant/presence/issues/9)) | no | no |

## For AI development and experiments

presence treats the gate as something you can measure, not something you trust.

- **Replay your own history.** `python3 bench/gate_replay.py ~/.claude/projects` runs past Claude Code transcripts through the gate and reports claims, firings and outcomes as counts and rates. It is local and prints no message text, paths or commands. The definitions were set before any result and no rate shows for a group under 30 resolved turns. `--ledger FILE` keeps the per-turn booleans so history outlives transcript cleanup ([docs/testing.md](docs/testing.md)).
- **Nobody collects your data.** Each developer runs the replay on their own history and publishes what they choose. There is no shared dataset and no false "done" rate claimed yet: the hand-labelled sample that would back one is still open.
- **Test against the real host.** `tests/fixtures/capture_host_payloads.py` records real hook payloads. `PRESENCE_LIVE_HOST=1 python -m pytest tests/live` drives a logged-in Claude Code against this checkout (costs a few cents, run before releases and when Claude Code updates).
- **Feed other agents.** The MCP server and the AGENTS.md adapter expose the project model and outcome log read-only, so a second agent or tool starts from what the first one learned.
- **Build on it.** [docs/architecture.md](docs/architecture.md) documents hooks, presets and the state layout. Contribution rules and the hard constraints are in [CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation

Start at [docs/index.md](docs/index.md). Highlights: [architecture](docs/architecture.md), [security](docs/security.md), [zerotrust](docs/zerotrust.md), [receipts](docs/receipts.md), [compliance](docs/compliance.md), [contract](docs/contract.md), [roadmap](docs/roadmap.md), [recipes](docs/recipes.md), [glossary](docs/glossary.md), [CHANGELOG](CHANGELOG.md), [llms.txt](llms.txt).

## Reporting bugs

Open a GitHub issue using the bug template. If presence stays silent after install (no hooks firing, or an unexpected integrity or audit block), use the [it went inert](https://github.com/sara-star-quant/presence/issues/new?template=inert.yml) template and paste the output of `/presence-bugreport`. For security findings, do **not** file a public issue: follow the private disclosure process in [SECURITY.md](SECURITY.md).

## Disclaimer

`presence` is provided **as is** under the [Apache License 2.0](LICENSE), without warranty of any kind, express or implied. The authors and copyright holders (Sara Star Quant LLC) and any contributors are **not responsible** for any damage, data loss, security incident, regression, lost productivity, or other adverse outcome arising from the installation or use of this plugin.

This project is **not advice** of any kind:

- **Not legal advice.** The security model documented in [`docs/security.md`](docs/security.md) and [`docs/zerotrust.md`](docs/zerotrust.md) is informational. It is not a compliance attestation, certification, or guarantee under any regulatory framework (GDPR, HIPAA, SOC 2, ISO 27001, etc.). If you operate in a regulated environment, consult qualified counsel before relying on this plugin's properties.
- **Not security advice.** The Zero-Trust preset reduces attack surface and adds layered controls (encryption at rest, audit log, fail-closed integrity, hard commit gates) but is **not** a substitute for proper threat modeling, penetration testing, or operational security review in your specific environment.
- **Not engineering advice.** The calibrated-confidence gate and the living project model are useful nudges, **not** proofs of correctness. They reduce one common failure mode (asserting completion without verification); they do not replace tests, code review, or your own judgment.

By installing or using `presence`, you accept full responsibility for:

- Reviewing the source before running it on your system or in any session that touches sensitive data.
- Verifying that the documented properties (no network egress, local-only state, redaction patterns, encryption format, etc.) actually match what your environment requires.
- Any downstream consequences of decisions made or claims accepted while presence was active in your sessions, including but not limited to: code committed, code reverted, settings changed, and inferences drawn from the project model or the outcome log digest.

The full legal terms are in [LICENSE](LICENSE). This README's Disclaimer section is an informational summary of the spirit of those terms; in any conflict, the LICENSE controls.

## License

Apache-2.0, see [LICENSE](LICENSE).
