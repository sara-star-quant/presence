# Changelog

## v0.21.0

The witness can be pinned to your install key.

`witness verify` now asks the log for every entry your install key signed, so dropping the newest records together with the chain lines they cover no longer passes. Save the key fingerprint that `witness status` prints somewhere off the machine, then run `witness verify --key <fingerprint>`: a wiped state directory, a fresh key or a re-signed chain all report `diverged`.

- New: the lookup reports `diverged` for any log entry the local records lack or that another key signed. Each run checks the newest 50 publications, the first one and up to nine random older ones, and prints how many it skipped.
- New: `--key` pins the install key. With a pin, a log other than the public one reports `unwitnessed`, because settings on disk can be rewritten by the same process.
- Changed: a publish whose reply never arrived reports `unwitnessed` until the next publish shows the chain went on past it.
- Limit: the lookup covers 10,000 entries per key (about 14 months of hourly publishing). `bench/witness_scale.py` measures the cost. Rekor v2 is not supported.

## v0.20.0

The gate can anchor the audit head in a transparency log.

The audit chain is tamper-evident against corruption and outsiders, but a process running as you can rewrite the log and its head file together. With the witness on, presence publishes the head to a public Rekor log, so rewriting any line at or before a published head becomes detectable. It is off by default and off under zerotrust.

- New: `python3 lib/cli.py witness enable` turns it on. The Stop hook then publishes the head hash, line count and a timestamp at most once an hour, from a detached process, under an Ed25519 key generated for your install. No path, user name or repository name leaves the machine. A failed publish never blocks a turn.
- New: `witness verify` checks each publication against the log: the inclusion proof, the signed checkpoint and the signed timestamp. It prints `witnessed`, `unwitnessed` or `diverged`. An offline or unreachable log gives `unwitnessed`, never an all-clear.
- Fixed: snapshot restore skips per-machine files named inside an archive (the witness key, the lock and the unlock marker), matched without regard to case.
- Limit: Rekor v1 only. The public instance publishes no acceptable-use terms for this kind of entry, so a self-hosted log is the alternative (`witness.url`, `witness.log_id`).

## v0.19.0

The gate can verify Maven test runs.

If you work in a Maven project, nothing needs configuring: `mvn`, `./mvnw` and `mvnd` runs now count. The project no longer reads as having no runner. A run counts only when surefire or failsafe report tests that ran, with no failures.

- New: `mvn test`, `verify`, `package`, `install` or a plugin goal such as `surefire:test` records a pass or a failure. `pom.xml` and `mvnw` mark a runner.
- New: `-DskipTests`, `-Dmaven.test.skip`, a module with no tests, all tests skipped and a quiet run (`-q`) do not count. A commit chained after one is not treated as tested. A run that exits 0 but reports failures (`-fn`, `-Dmaven.test.failure.ignore`) counts as a failure.
- Fixed: a pytest or cargo summary line with thousands of digits raised an error in the post-tool hook.
- Limit: .NET runs are not recognised yet.

## v0.18.0

The gate can verify Gradle test runs.

If you work in a Gradle project (Java, Kotlin or Android), nothing needs configuring: `gradle` and `./gradlew` runs now count. The project no longer reads as having no runner. A run counts only when a test task executed. Gradle prints no test count on a pass, so the gate reads its task lines.

- New: `gradle` or `./gradlew` with `test`, `check`, `build` or a module test task (`:app:testDebugUnitTest`, `jvmTest`) records a pass or a failure. `build.gradle(.kts)`, `settings.gradle(.kts)` and `gradlew` mark a runner.
- New: a result Gradle reused (`UP-TO-DATE`, `FROM-CACHE`, `SKIPPED`, `NO-SOURCE`), a dry run, `-x test` and a quiet run that exits 0 do not count. Add `--rerun-tasks` to force the tests.
- Limit: Maven and .NET runs are not recognised yet.

## v0.17.1

A failed key rotation or a concurrent write no longer loses state.

Nothing needs configuring. On macOS the data key is now updated in place, so a rotation that fails keeps the old key instead of leaving none. Two sessions writing the same state file no longer collide: each write uses its own temporary file.

- Fixed: on macOS, rotating the zerotrust data key deleted the old entry before adding the new one; a failed add left no key and the next write fell back to plain text.
- Fixed: two sessions writing one file (the audit head, the project model, a counter) shared one temporary name, so the slower write raised when it renamed a file that was already gone. A write that fails also leaves no temporary file behind.

## v0.17.0

The macOS data key no longer shows up in process listings.

If you use [zerotrust](docs/zerotrust.md) on macOS, nothing needs configuring: the next time the data key is created or rotated it is handed to the keychain on stdin instead of on the command line, on every install and not only with the native extension.

- Fixed: `security add-generic-password -w <key>` made the key visible in `ps` for the length of that call; `security -i` takes it on stdin, and the write is confirmed by reading the key back.
- New: a test fails when the README test count no longer matches what pytest collects.

## v0.16.1

The optional daemon no longer drops a gate decision.

If you installed the Rust client (`--build-ext` or `--download-ext`), run the installer again to get presence-client 0.2.3. The daemon fixes apply on update alone, the client fixes need the new binary. Without the client nothing changes for you.

- Fixed: a hook slower than 500 ms lost its output through the daemon, a Stop block or a commit deny included. The client now waits 8 s, and the host limits are 5 to 10 s. It no longer kills the process named in the pid file, which can belong to something else after a reboot.
- Fixed: two hooks starting together started two daemons that deleted each other's socket. One lock now allows one daemon, and a daemon that dies mid-request is replaced by a direct run of the hook.
- Fixed: an error that escaped a hook inside the daemon was swallowed, and an update left the old code serving for up to five minutes. Errors now reach `daemon.log` and the error count, and the daemon retires after its next reply once the plugin changed, see [architecture](docs/architecture.md).
- Limit: a hook that times out is not run again, because the daemon may still be running it. Its output is dropped with a message on stderr.

## v0.16.0

The gate skips what it cannot verify; zerotrust encrypts the model.

If you use [zerotrust](docs/zerotrust.md), the project model is now encrypted per entry and is no longer hand-editable: read it with `python3 lib/cli.py model show` and replace it with `model replace` (`/presence-curate` does both for you). If you run a strict preset, a repository with no test or build tool the gate recognises is no longer gated, because no claim there can be verified. Nothing needs configuring.

- New: zerotrust writes each model entry encrypted and refuses to write one it cannot encrypt; MCP, the curate hint and sealed snapshots read it as text, and `/presence-reset --crypto` drops the encrypted entries.
- Fixed: a hostile repository can no longer stall or crash the hooks, see the [threat model](docs/security.md) (a named pipe named like a marker file, a malformed or oversized `package.json`). The opt-in AGENTS.md adapter also stops writing through an `AGENTS.md` that links out of the repository; that one affected v0.4.2 to v0.15.0, only with `PRESENCE_HOST=agents_md` (GHSA-x49h-4qfw-qhrp).
- New: the [gate replay](docs/testing.md#replaying-the-confidence-gate) splits code claims by whether the repository has a runner, so its fire rate is measured where the gate can be satisfied.
- Limit: the model still reaches Claude's context in plain text, and the tree state and audit chain stay plain.

## v0.15.0

Zerotrust can be chosen at install and fails closed.

If you run zerotrust, nothing needs configuring, but run `/presence-doctor` once: a record that cannot be encrypted is now dropped instead of written in plain text, with an error that the next SessionStart reports, and the `AGENTS.md` adapter writes nothing into your repo under that preset. In every preset, what Claude appends to the project model is now redacted before it reaches disk, so a pasted token no longer sits in `~/.claude/presence`.

- New: `./install.sh --preset zerotrust` (or `PRESENCE_PRESET`) activates a preset before the plugin is registered and refuses zerotrust unless encryption can work; `--require-attestation` refuses a downloaded binary whose build attestation does not verify.
- Tradeoff: a zerotrust install with broken encryption now keeps less history instead of plain-text history, and the gate falls back to the tree state it can still read.
- Limit: `model.md` is still plain text under zerotrust, and redaction matches known secret shapes, not every secret.
- Cost: no extra git calls on the hook path.

## v0.14.1

The commit gate now sees commits it used to miss.

If you use the commit gate you may see it fire on commits it used to miss, and there is nothing to configure: `git add .; git commit -m x` and `pytest&&git commit` were not recognised when the separator touched a word, so both the gate and the commit telemetry skipped them. A test run in which no test ran no longer counts as a pass, and `pytest && git commit` is no longer gated as if nothing had been tested.

- New: `confidence.stop_action: warn` now does something. An unverified claim leaves one fixed line for the agent at its next prompt, once, and nothing is blocked. The default stays silent.
- Tradeoff: a commit chained after a test passes the gate only when nothing that could change the tested files sits between them; `sed -i`, a script or `make fmt` keeps the gate on.
- Limit: commands over 32 KiB are not parsed, and `sudo`, `xargs` and deeper nesting are not followed.
- Cost: no extra git calls on the hook path.

## v0.14.0

A false "done" is now harder to slip past the gate.

If you run a strict preset or the commit gate you may see more warnings after updating, and there is nothing to configure: a failing test or build run now clears an earlier pass, block mode keeps asking about unverified code until a run covers it, and git commands behind a path, `env`, `command`, `time` or `bash -c` are now seen by the commit gate and the commit telemetry. Redaction also covers secret-named variables and flags, URL credentials, `mysql -p` and `sshpass -p` in the commands and messages presence stores.

- Tradeoff: a flaky red run now asks for a fresh green run, and block-mode users are asked again on later turns until the code is tested or the claim is hedged. The default presets keep one flag per edit.
- Limit: redaction matches known shapes, not every secret, and records already written are not rewritten. The command parser does not follow `sudo`, `xargs` or deeper nesting.
- New: `receipt --statement` prints a receipt as an in-toto Statement. The envelope is standard, the predicate type is ours, and it is not signed by itself. The release workflow's build jobs no longer hold write access.
- Cost: no extra git calls on the hook path.

## v0.13.1

Pulling a teammate's work no longer trips the confidence gate.

If you merge a PR and pull, your next "done" stops asking for test evidence about code you did not write. The gate only gets quieter where it can prove the change arrived from elsewhere. Code the agent commits, uncommitted edits, hand-resolved conflicts and any history it cannot read still warn. Update and restart Claude Code.

- Tradeoff: switching to a branch that holds earlier, untested agent work counts as arrived and stays quiet, because the claim is about the turn's own work.
- Limit: it fails toward warning, never toward silence. Pulls that name a URL, conflict stops and resets stay loud, and the commit and push gate keeps its session baseline, so it still warns after a pull.
- Cost: one `git reflog` read, about 28 ms, and only on turns where code changed.
- Trust: a quieted claim leaves a confidence row with `verified: null` and `incoming: true`. The HEAD log is not authenticated, so an agent that forges it can hide a commit. The gate is a nudge, not a barrier.

## v0.13.0

The gate and receipts now see every change, however it was made.

Until now the confidence gate and receipts learned about edits only from the edit tools, so a change made by a shell command, an MCP tool, a subagent or a checkout went unseen. They now look at the working copy's tree, and a receipt names the exact tree a passing run covered. A turn that touches no code is no longer flagged for an edit the gate already judged. Known limit: a pull or branch switch that changes code counts as a change, so merging a PR and pulling can flag the next claim. Update and restart Claude Code.

- `lib/worktree.py`: hashes the working copy into a throwaway git tree; past a 3 second budget a session falls back to edit events, and `/presence-doctor` reports how many projects fell back and why.
- Receipts record `exact` when built from tree evidence, and the live host suite asserts it.
- Security: the snapshot runs git without repository-chosen helpers, keeps all its git calls in one time budget, and checks state read from disk before it reaches git.
- Tested on Claude Code 2.1.327: real payloads captured, live suite passes.

## v0.12.0

Receipts and CI evidence that anyone can check without presence.

A commit can now carry a signed receipt of what ran before it, and CI attests the test run for the commit's tree, so a reviewer or a pipeline can check that the tests ran without trusting the agent or installing presence. Upgrade: a webhook on a plain remote http URL stops sending (`/presence-doctor` says so; use https), and `install.sh --download-ext` now refuses to install without `SHA256SUMS`. Update and restart Claude Code.

- `lib/cli.py receipt`, `verify-receipt`, `verify-evidence`: experimental git-note receipts, SSH signatures checked against signers you pin, and a check of CI's attestation (`docs/receipts.md`).
- Confidence gate: reads the runner's own summary when a pipe hides the exit code, and asks for tests only after code edits inside the project, so it stops firing on every turn.
- Network paths: downloads pinned to https and TLS 1.2, webhook https-only with its URL off argv, update check bounded and validated, receipt notes treated as untrusted input.
- `bench/gate_replay.py`: replays session transcripts through the gate, keeps a local ledger, and supports blind hand labelling.

## v0.11.3

Stop counting mentions of a test tool as test evidence.

The commit and Stop gates treated any command that mentioned a test tool as a passing run, so `grep pytest`, `pytest --version`, and a red run behind a pipe or `|| true` all counted as verification. Update and restart Claude Code.

- `lib/verify.py`: a command counts only when the tool is in command position, is not an info call, and its exit code describes the run. `pytest | tail` records nothing for now.
- Experimental, unsigned receipts: each commit records what ran since the last edit; `lib/cli.py receipt --attach` writes it to a git note and `verify-receipt` checks it (`docs/receipts.md`).
- Audit log size limits measured and documented in `docs/zerotrust.md`; v0.11.2 state fixture added.

## v0.11.2

Fix telemetry and the confidence gates on the real Claude Code.

On Claude Code 2.1.325, presence recorded no commit claims, push claims or test results, and the commit and Stop gates misjudged verification. Update and restart Claude Code.

- Bash hook: success from `PostToolUse`, exit code from `PostToolUseFailure`.
- Gates decide verification by event order, not clock seconds.
- Stop gate reads the final message from the payload and never re-blocks.
- Real host payloads and an opt-in live harness in the tests.

## v0.11.1

Fix hooks not loading from the marketplace, and harden the parsers.

Claude Code rejects a plugin `hooks.json` with events at the top level, so a marketplace install of 0.11.0 enabled cleanly and ran no hooks. Events now sit under a `hooks` key. Update the plugin and restart Claude Code to get the hooks back.

Coverage-guided fuzzing of the snapshot and audit parsers also landed, and it found real bugs, all fixed here.

- `hooks/hooks.json`: events wrapped in a `hooks` object; the contract test and `MANIFEST.lock` follow.
- `install.sh --verify`: accepts `presence@presence` as well as the bare plugin name.
- `lib/audit.py`: an event holding U+2028, U+2029 or U+0085 no longer makes the log read as corrupt, which would have stopped the hooks under the fail-closed gate; a log line that is valid JSON but not an object is reported as corrupt instead of raising.
- `lib/snapshot.py`: restore refuses a tar member with an empty path (`.`) or a NUL in its name, and reports a truncated or corrupt archive, a symlink meta member, and malformed meta as `SnapshotError` instead of a traceback. A member named `.` used to replace the state directory with a file.
- Fuzzing: Hypothesis property tests on every PR (`tests/test_fuzz.py`), and Atheris harnesses in `fuzz/` under ClusterFuzzLite on code-change PRs and a daily batch.
- `.github/ISSUE_TEMPLATE/inert.yml`: issue template for installs that go inert.

## v0.11.0

Trust the release artifacts. Checksums, provenance, SBOM, pinned Actions.

Every release now ships `SHA256SUMS`, a CycloneDX SBOM, and a build provenance attestation for the binaries, and `install.sh --download-ext` verifies the checksum before installing anything. It also fetches the release that matches your checkout instead of whatever is latest, and there is a Linux arm64 client. Every GitHub Action is pinned by commit SHA.

- `install.sh --download-ext`: checksum verification (refuses a mismatch or a missing entry), version-matched download, Linux arm64.
- `.github/workflows/release.yml`: arm64 Linux build, SBOM, `SHA256SUMS`, attestation.
- CI: Linux arm64 test runner; all Actions pinned by SHA, enforced by `tests/test_release_supply_chain.py`.
- README support matrix and `SECURITY.md` section on verifying release binaries.

## v0.10.0

Seal zerotrust snapshots with a passphrase.

`install.sh --snapshot --passphrase-env VAR` (or `--passphrase-prompt`) now works under zerotrust: the state is decrypted in memory, sealed with scrypt and AES-GCM, and re-encrypted under the destination machine's own key on restore. Plain snapshots are unchanged.

- `lib/snapshot.py`: sealed format, validate-then-swap restore with rollback, refusal of non-regular tar members.
- `docs/zerotrust.md`: "Moving zerotrust state between machines".
- `docs/recipes.md`: the `CLAUDE_HOME` side-by-side recipe.

## v0.9.2

Fix restore audit anchor; freeze the 1.x contract.

- `lib/snapshot.py`: restore drops this machine's `audit.head` when the archive has none, so an older snapshot is not read as a truncated audit log.
- `docs/contract.md` and `tests/test_contract.py`: additive-only guard on preset keys, hook events, and CLI; optional `schema_version` preset key.
- `presets/_schema.json`: `confidence.commit_gate` accepts `ask`, which the hook already handled.
- `docs/security.md`: each threat now names the test that pins it.

## v0.9.1

Raise the statement coverage gate to 80%. No runtime change.

- Tests for the `doctor`, `snapshot` and `bugreport` CLIs and the `notify` detached sender (measured coverage 82%); CI gate 74% -> 80%.

## v0.9.0

Fail closed on a broken audit log under zerotrust.

Zerotrust SessionStart now verifies the audit hash chain and keeps hooks inert when it is corrupt, tampered, or truncated. Recovery is `integrity.py --audit-rotate`, which preserves the bad log and starts a fresh chain that cites it.

- `lib/audit.py`: `audit.head` anchor detects tail truncation; `rotate()` and `--audit-rotate`.
- `lib/hook_session_start.py`: `fail_closed_audit_check`; `reverify_state_perms` walks only the active project.
- `lib/_common.py`: unknown preset keys are reported together in one warning.
- `/presence-doctor` reports truncation and the rotate command.

## v0.8.1

Refresh dependencies. No runtime change to the plugin.

- Bump `ext/` to 0.2.2 (pyo3 0.30.1, serde_json 1.0.154, secret-service 5.2.0), dev tooling and `actions/setup-python`.

## v0.8.0

Add an opt-in webhook notifier for confidence-gate verdicts.

`lib/notify.py` can POST confidence-gate verdicts (unhedged-success claims, verified or not) to a webhook URL a user configures locally. Off by default, hard-disabled under `zerotrust` via `network.egress_allowed` (the same gate `update_check` already used), payload redacted before it leaves the machine, and the POST runs in a detached subprocess so a slow or dead endpoint never blocks the Stop hook. `/presence-doctor` gained a notify status line and a confidence-gate catch-rate breakdown by preset.

- `lib/notify.py`: new opt-in webhook notifier, gated on `notify.enabled` + `network.egress_allowed`, redacts string payload fields via `redact.py`, dispatches through a detached subprocess.
- `lib/doctor.py`: `_notify_summary()` and `_confidence_stats()` (per-preset confidence-gate catch counts, reconstructed from `audit.jsonl`'s `preset_switch` history).
- `presets/_schema.json`, `presets/zerotrust.json`: `notify` recognized as a schema key, defense-in-depth `notify.enabled: false` under zerotrust.
- `docs/security.md`, `docs/zerotrust.md`, `docs/recipes.md`, `docs/architecture.md` updated for the new network-egress feature.
- Dependency bumps: pytest, ruff, coverage, `ext/`'s `serde_json`, and CI's `actions/checkout` / `actions/setup-python` / `actions/cache` to current latest.

## v0.7.1

Scope the audit-log claim to in-place edits; add test coverage.

A security review of the Zero-Trust surfaces found the audit log's "tamper-evident" description claimed more than a keyless, public-genesis SHA-256 hash chain delivers. The wording now matches the implementation, and three previously under-tested user-facing paths gain coverage. No runtime behavior change.

- `docs/security.md`: the Zero-Trust audit log is now described as tamper-evident against in-place line edits, not end-truncation or a full rewrite. Added notes that macOS key creation exposes the key via process arguments (Linux uses stdin) and that the commit/push confidence gate is advisory, not an access control.
- Tests cover `async_scan_for_revert`, the redact profile CLI (`--list-profiles` / `--show-profile` / `--test-profile`), and the Zero-Trust storage round-trip (`append_jsonl` encrypts on disk, `read_jsonl` decrypts back). Telemetry coverage 57->78%, redact 66->90%.

## v0.7.0

Relicense to Apache-2.0.

The plugin moves from MIT to the Apache License 2.0. Apache-2.0 is permissive and OSI-approved, so existing usage rights are unchanged and the OpenSSF Best Practices badge stays valid; it adds an explicit patent grant that MIT lacks. This sets a clean open-source base for the installable plugin as the project introduces a separately-licensed commercial layer later.

- `LICENSE` replaced with the Apache-2.0 text; added `NOTICE` and `THIRD-PARTY.md` (third-party `ext/` crates and the optional `cryptography` dependency keep their own upstream licenses).
- License references updated in `plugin.json`, `.claude/SKILL.md`, `README.md`, `GOVERNANCE.md`, `SECURITY.md`, `CONTRIBUTING.md`, and `llms.txt`.
- Contributions now use a DCO sign-off (`git commit -s`) instead of the MIT inbound clause.
- No runtime behavior change.

## v0.6.2

CI quality gates for Python: lint, security, coverage, ASCII.

shellcheck already gated the shell scripts, but the primary language (Python) had no linter, security scanner, or coverage measurement in CI, and the ASCII-only / no-em-dash constraint went unenforced (the byte-class grep documented in CONTRIBUTING never actually matched em-dashes). This release closes those gaps, plus the remaining OpenSSF Best Practices passing-badge items (static_analysis, warnings, test_policy). No runtime behavior change.

- CI: new `ruff`, `bandit`, `ascii`, and `coverage` jobs. The bandit config mirrors the accepted ruff `S` ignores; one fixed-URL `urlopen` is suppressed inline with `# nosec B310`. Coverage measures the subprocess-run hooks and daemon (via `COVERAGE_PROCESS_START`) and gates statement coverage at 65% (Silver target is 80%).
- ASCII: swept pre-existing em-dashes out of `lib/`, `docs/`, and `bench/`, and corrected the verify command in CONTRIBUTING.
- Releases: tags are now GPG-signed (`git tag -s`); the release flow in CONTRIBUTING documents the key and the GitHub "Verified" setup.
- Docs: test-policy statement, README bug-reporting pointer; `bandit` and `coverage` added to the dev group and documented in CONTRIBUTING (bandit also in the local pre-PR checks).
- `lib/__init__.py` version realigned with `.claude-plugin/plugin.json` (it had drifted to 0.6.0).

## v0.6.1

Installer registers plugin in enabledPlugins so commands load.

Hooks (session-start, pre/post-tool, stop) were unaffected. Commands (`/presence-status`, `/presence-doctor`, etc.), skills, and agents require an `enabledPlugins` entry in `~/.claude/settings.json` that `install.sh` never created.

- `install.sh`: `register_plugin` adds `"presence": true` during install; `unregister_plugin` removes it during uninstall. Both are idempotent.
- `install.sh --verify`: new `settings_registered` check reports whether the entry is present.

Existing users: run `install.sh` or `install.sh --update` and restart Claude Code.

## v0.6.0

Version observability and freshness. Closes the "Version observability and freshness" roadmap entry as four coordinated surfaces: ext static surfaces, doctor cross-check, SessionStart stale-ext warn, and an opt-in network freshness check against GitHub releases.

### Why

dependabot PR #17 (April 2026) bumped pyo3 0.21 -> 0.24 with green CI; the wheel build was actually broken with 15 compile errors. The wheel-build CI gate added in v0.5.4 prevents the silent-broken-wheel scenario at PR time, but it does nothing for a user who ran `git pull` after a future similar dependabot PR and forgot `--build-ext`. v0.6.0 closes that gap on the user's machine: the doctor reports the cross-check unconditionally, a stale ext fires one warning into the existing `/presence-doctor` channel, and users who opt in get a one-line "you have v0.6.0, latest is v0.6.1" surface in the doctor without leaving Claude Code.

### What changed

- `presence_ext.__version__` exposed via `m.add(env!("CARGO_PKG_VERSION"))?` in `ext/src/lib.rs`.
- `presence-client --version` short-circuits at the top of `main()` and prints the compiled crate version.
- `lib/__init__.py` adds `_MIN_EXT_VERSION = "0.2.0"`. Bumped manually when a Python-side change requires a new ext API.
- `lib/_common.py::check_ext_compat()` returns `(ok, ext_version, msg)`. Fail-open on every error path: import failure, missing `__version__`, empty version, unparseable version. Critically, unparseable versions return `(True, ver, None)` rather than falling through to a `(0,0,0)` sentinel that would silently report stale.
- `lib/doctor.py` adds a `version_observability` block to `report()` and a column-aligned `plugin       :` / `ext (rust)   :` / `latest       :` block to `render()`. The latest line covers six states (disabled / zerotrust / no_cache / fresh / fresh-up-to-date / stale).
- `lib/hook_session_start.py::gather_version_warn` runs in the existing `asyncio.gather` and emits via `warn_once` (not `warn`) so a user who has not yet rebuilt does not see the warning counter pinned every SessionStart.
- `lib/update_check.py` (new): opt-in network freshness check. First network-egress feature in `lib/`. Off by default in every preset; runtime-gated on `network.egress_allowed != false` AND `update_check.enabled == true`. Cache file `~/.claude/presence/.update_check_cache.json` (ISO8601 `checked_at`, 0o600, 24 h TTL). SessionStart background gather pre-warms with a 5 s + 1 watchdog. `/presence-doctor --refresh` forces a synchronous fetch for maintainers verifying a freshly tagged release.
- `presets/zerotrust.json` adds `"update_check": {"enabled": false}` as defense-in-depth alongside the existing `network.egress_allowed: false`. Either condition alone short-circuits.
- `ext/Cargo.toml`: ext crate `0.1.4` -> `0.2.0` (per the ext-versioning rule; minor bump because new public surface).
- 47 new tests across `tests/test_version_observability.py` + `tests/test_update_check.py` (309 -> 338 total + 1 skipped).

### Two roadmap deviations, both for long-run project benefit

- Network timeout reduced from the roadmap-literal 30 s to 5 s on the SessionStart path. SessionStart is the user's interactive critical path; 30 s would erode the never-blocks contract. Cache TTL 24 h means a 5 s miss costs nothing but a one-day delay in seeing the new release.
- The runtime gate reads `network.egress_allowed` instead of `settings.immutable`. The former is the precise semantic (zerotrust.json already had it as a documentary-only flag); update_check is its first reader, and any future network feature should follow the same pattern.

### What is unchanged

- Subprocess fallback paths in `lib/telemetry.py::get_head_commit` and `lib/crypto.py` are untouched. Users without an ext wheel see identical behavior; the only difference is the doctor block now states absence explicitly.
- No new dependencies. `urllib.request` is stdlib.
- No credentials touched. Anonymous public GitHub API only.
- Default user experience: zero behavioral change. The version-observability surfaces appear in `/presence-doctor`; the network check is off by default.
- All non-zerotrust presets (solo-dev, team-oss, enterprise-strict) remain unmodified.

## v0.5.4

CI hardening + the Linux ext build fix the new gate immediately surfaced. Closes the "Wheel build in CI" roadmap entry (added in PR #30).

### Why

dependabot PR #17 (v0.5.3 cycle) bumped pyo3 0.21 -> 0.24 with green CI on all 6 test cells + shellcheck + manifest + bench. The wheel build was actually broken with 15 compile errors; CI did not catch it because no job exercised `maturin build`. v0.5.4 adds the gate so future bumps fail at PR time. Adding the gate also exposed an existing pre-v0.5.4 latent bug in `ext/src/crypto.rs` where the Linux secret-service path used the async API by accident (synchronous `.ok()` on `impl Future<...>`); that fix is bundled here because it is what makes the new gate pass.

### What changed

- `.github/workflows/ci.yml`: new `wheel-build` job. Matrix `ubuntu-latest` + `macos-latest`, Python 3.13. Sets up rust-toolchain stable, installs Linux libssh2/libssl/zlib1g system libs (mirroring `release.yml`), caches the cargo registry + `ext/target` keyed on `ext/Cargo.lock` hash, installs maturin, runs `maturin build --release`, installs the wheel into the runner Python, and smoke-tests `import presence_ext` + `presence_ext.git.get_head_commit('.')`.
- `ext/src/crypto.rs`: switch the Linux secret-service import to `secret_service::blocking::SecretService` (sync API). The previous `secret_service::SecretService` is async under the `rt-async-io-crypto-rust` feature we pinned in v0.5.2; calling `.ok()` / `.is_ok()` on the returned `Future` doesn't compile. The blocking variant has the same method surface (`get_default_collection`, `search_items`, `create_item`, `delete`) used by `get_key` / `set_key` / `delete_key`. macOS path (security-framework) unchanged.
- `ext/Cargo.toml`: ext crate `0.1.3` -> `0.1.4` (per the ext-versioning rule; ext source changed).

### What is unchanged

- Plugin Python runtime: zero changes. No code under `lib/`, `hooks/`, `presets/`, `tests/`.
- Release matrix: unchanged from v0.5.3 (Linux x86_64 + macOS arm64 + macOS x86_64 cross-compile).
- Plugin behavior: the `crypto.rs` Linux path was previously dead-code from a Linux user's perspective (the wheel never built; users fell back to the subprocess Python path in `lib/crypto.py`). With this fix the wheel actually compiles on Linux, so Linux users with `--build-ext` get the fast path that macOS users have had since v0.4.0.

## v0.5.3

ext: pyo3 0.21 -> 0.28, full Bound API migration. ext crate 0.1.2 -> 0.1.3.

### Why

pyo3 0.21 (the version in v0.5.0/0.5.1/0.5.2) is two years old and lags Python's release cadence. dependabot opened PR #17 to bump pyo3 0.21 -> 0.24, but a spot-check confirmed two problems with merging it as-is:

1. PR #17 only touched `ext/Cargo.toml` + `ext/Cargo.lock`, not the source. pyo3 0.22+ replaced the GIL-bound reference API (`&PyModule`, `&PyDict`) with the explicit Bound API (`Bound<'_, PyModule>`, `Bound<'_, PyDict>`). Without source changes, the wheel build fails with 15 compile errors. `ci.yml` and `release.yml` did not catch this because neither builds the wheel - both compile only the binary with `--no-default-features` (which excludes pyo3).
2. pyo3 0.24.1 caps at Python 3.13. presence's CI matrix tests Python 3.14, and most users on Apple Silicon get 3.14 via Homebrew. Picking 0.28 instead (latest stable; supports Python 3.10 through 3.14) avoids both gaps in one bump.

### What changed in `ext/`

- `ext/Cargo.toml`: pyo3 `0.21` -> `0.28`. Crate version `0.1.2` -> `0.1.3` per the ext-versioning rule.
- `ext/src/lib.rs`: `#[pymodule] fn presence_ext(_py: Python, m: &PyModule)` -> `fn presence_ext(m: &Bound<'_, PyModule>)`. GIL token reachable via `m.py()`. Submodules constructed with `PyModule::new(m.py(), name)` (returns `Bound<PyModule>` directly).
- `ext/src/git.rs`: `PyDict::new(py)` returns `Bound<PyDict>` directly; conversion to `PyObject` is now `dict.into_any().unbind()` (Bound -> Py<PyAny>). Function return type `PyObject` replaced with `Py<PyAny>` (pyo3 0.28 does not re-export `PyObject` from `prelude`). `register()` takes `&Bound<'_, PyModule>`.
- `ext/src/crypto.rs`: `register()` signature updated; pyfunction bodies untouched.
- `ext/Cargo.lock`: regenerated for the pyo3 0.28 dep tree (`once_cell` replaces `parking_lot` in pyo3's internals; `target-lexicon` 0.12 -> 0.13).

### Verification

- `cargo check --release` clean for the pyext feature.
- `maturin build --release`: produces `presence_ext-0.1.3-cp314-cp314-macosx_11_0_arm64.whl` in 14 seconds.
- Wheel installed locally on Python 3.14.4: `import presence_ext` works; both `presence_ext.crypto.{get_key,set_key,delete_key}` and `presence_ext.git.{get_head_commit,scan_for_revert}` callable. Functional smoke test against a real repo returns the expected `dict` from `get_head_commit`.
- `cargo build --release --bin presence-client --no-default-features --target {x86_64,aarch64}-apple-darwin`: still produces correct mach-o binaries (the binary path does not touch pyo3, but the new pyo3 dep should not regress this).
- 291 tests pass (unchanged from v0.5.2). The Python tests exercise the daemon path that imports `presence_ext.git` for `get_head_commit` / `scan_for_revert`; the new wheel is hit cleanly.

### Closes

- dependabot PR #17 (`bump pyo3 from 0.21.2 to 0.24.1`). Closing in favor of this PR which does the full migration to 0.28 with the source-side Bound API changes that #17 omitted.

### Unchanged

- All v0.5.0 features (composable redaction profiles, Luhn, `docs/compliance.md`, redact CLI).
- All v0.5.1 / v0.5.2 doc fixes and the cross-compile path.
- No code under `lib/`, `hooks/`, `presets/`, `tests/`. The Python-side `_common.py` daemon-fallback contract is identical (the wheel exposes the same symbols with identical signatures).

## v0.5.2

Release-only patch. Same code as v0.5.1 + a `git2` feature fix that lets the cross-compile matrix actually produce the macOS x86_64 binary.

### Why

v0.5.1 was supposed to ship the full Linux + macOS arm64 + macOS x86_64 asset set on the new cross-compile path that v0.5.0 introduced. The Linux + arm64 builds succeeded; the x86_64 cross-compile failed during `openssl-sys` build because `git2`'s default features include `https`, which pulls `openssl-sys`. On the macos-latest (arm64) runner the host's OpenSSL is arm64-only, so the x86_64 target build couldn't find the right libraries. v0.5.0 + v0.5.1 each shipped with two binaries instead of three because of this same issue (different symptoms, same root cause).

### What changed since v0.5.1

- `ext/Cargo.toml`: `git2 = { version = "0.18", default-features = false }`. presence is local-only - we use `git2` only for read-only repo introspection (`Repository`, `Sort`, log walk, HEAD resolution). No HTTPS, no SSH, no network git ops. Disabling defaults removes the `openssl-sys` dependency entirely; cross-compilation from arm64 to x86_64 macOS now succeeds without needing target-arch OpenSSL libraries on the host.
- `ext/Cargo.toml`: ext crate `0.1.1` -> `0.1.2` per the ext-versioning rule (any `ext/` source change bumps the crate version).
- `.claude-plugin/plugin.json` + `lib/__init__.py`: `0.5.1` -> `0.5.2`.

### Verified locally

- `cargo build --release --bin presence-client --no-default-features --target x86_64-apple-darwin` from arm64 mac produces `Mach-O 64-bit executable x86_64` in 10 seconds.
- `cargo build --release --bin presence-client --no-default-features --target aarch64-apple-darwin` still produces `Mach-O 64-bit executable arm64` in 10 seconds.
- 291 tests pass unchanged.

### What is unchanged

- All v0.5.0 features: composable redaction profiles, Luhn validator, `docs/compliance.md`, `/presence-doctor` redact section, `python3 -m redact` CLI.
- All v0.5.1 doc fixes: README install-flow correction, multi-tool framing, universal-install roadmap entry.
- No code under `lib/`, `hooks/`, `presets/`, `tests/`. Pure Cargo dep configuration.

## v0.5.1

Release-only patch. No code or behavior changes vs. v0.5.0; this tag exists to produce a complete release-asset matrix on the new CI cross-compile path.

### Why

The v0.5.0 release shipped with two binaries (`presence-client-linux-x86_64`, `presence-client-macos-arm64`) but not the third (`presence-client-macos-x86_64`). GitHub's `macos-13` (Intel) runner pool stalled in queue for 13+ minutes during the v0.5.0 build matrix, the run was cancelled to unblock the publish step, and the Intel binary never built. The same Intel-pool stall has cancelled every `release.yml` run since v0.4.0.

v0.5.1 retags the same code as v0.5.0 + the cross-compile fix that landed on main between the two tags. The new matrix builds `x86_64-apple-darwin` from a `macos-latest` (arm64) runner via Apple's universal SDK, eliminating the macos-13 dependency entirely.

### What changed since v0.5.0

- `release.yml`: x86_64-apple-darwin matrix entry now uses `os: macos-latest` and cross-compiles via `dtolnay/rust-toolchain@stable` with `targets: ${{ matrix.target }}`. One macOS runner pool for both architectures.
- `README.md`: tagline names the MCP + AGENTS.md projections precisely (cross-tool reach was undersold by the Claude-Code-only framing). New "Install (30 seconds)" block above the perf table. Cryptography install replaces the bare `pip install --user cryptography` (which fails on PEP 668 externally-managed Pythons) with three labeled paths: uv-managed, `--break-system-packages`, dedicated venv.
- `docs/roadmap.md`: new "Universal install: paths beyond Claude Code-only" entry as decision history for the three universality paths (daemon mode / per-tool plugins / editor extension), all deferred with stated criteria for revisiting.
- `README.md` Quickstart: the no-Python-3.12+ behavior was previously documented as "the installer prints a clear message and exits"; the actual `install.sh` behavior (line 44) is "warn and continue, presence stays inactive until Python is available". Doc now matches the implementation.
- Repository metadata: description rewritten to mention MCP + AGENTS.md projections; topics gain `mcp`, `mcp-server`, `agents-md`, `compliance-redaction`.

### Verification

- 291 tests pass (unchanged from v0.5.0).
- Manifest verifies; the `presets/redaction/*.json` profiles remain SHA-256 covered.
- The v0.5.1 release will be the first to ship a `presence-client-macos-x86_64` artifact built from CI on the new cross-compile matrix.

## v0.5.0

Composable redaction profiles for jurisdiction-aware sensitive-data handling.

A regulated-workload user asking "does presence support GDPR / HIPAA / PCI?" used to get a wishy-washy "kind of, via aggressive redaction" answer. v0.5.0 ships an honest one: opt-in pattern bundles for jurisdiction-relevant data plus a written-down `docs/compliance.md` that says exactly what presence does and does not do.

The hard rule for this release is what is NOT shipping: no preset named after a compliance framework (`fedramp`, `hipaa`, `us-gov`, etc.). Such a name would imply certification we do not have. Profile names describe the data class (`pii-eu`, `pci-dss`), not the framework.

### Added

- **`presets/redaction/`** (new directory): three composable redaction profiles, opt-in via `redact.profiles` in settings. Each profile JSON declares `_schema_version`, `_description`, `_disclaimer`, `_last_reviewed`, `_review_owner`, and a list of `patterns`. Each pattern declares `name`, `pattern` (Python regex), `kind` (used in the `[REDACTED:<kind>]` replacement), optional `validator` (registered post-match check), and optional `notes`.
  - `pii-eu.json`: EU IBAN, Dutch BSN (with prefix), Italian codice fiscale, French INSEE/NIR (with prefix).
  - `pii-us.json`: US SSN (with hyphens), US EIN (with prefix), US bank routing (with prefix).
  - `pci-dss.json`: PAN candidates 13-19 digits, gated by Luhn validator so non-PAN 16-digit strings pass through.
- **`lib/redact.py`**: extended with `profiles=` kwarg on `redact_text` / `redact_command` / `redact_iter`. New `_VALIDATORS` registry (currently `luhn` only) so future structured patterns plug in without touching the redaction loop. New `ProfileLoadResult` type carries load status (`ok`, `not_found`, `parse_error`, `compile_error`, `unknown_validator`, `partial`) so failed loads surface in `/presence-doctor` instead of warning silently. Process-cached. User-authored profiles in `~/.claude/presence/presets/redaction/<name>.json` shadow built-ins of the same name.
- **`python3 -m redact` CLI**: read-only inspector. `--list-profiles` (status, last_reviewed, pattern count); `--show-profile NAME` (full metadata); `--test-profile NAME --input FILE` or `--stdin` (redact and print result). Stdlib-only; usable as a pre-commit check.
- **`/presence-doctor` redact section**: shows level + active profiles + per-profile load status. A typo'd profile name now shows up here as `not_found` instead of disappearing.
- **`docs/compliance.md`** (new): honest scope for regulated workloads. Lists what presence does (local-only, AES-GCM at rest under zerotrust, audit log with hash chain, fail-closed integrity, redaction profiles) and what it explicitly does NOT do (no certification, no ATO, no formal attestation, not legal/security advice). Recommended posture for regulated users.
- **`presets/redaction/README.md`** (new): profile JSON schema, how to author custom profiles, where they live, the bar for shipping a built-in.
- **`tests/test_redact_profiles.py`** (new, 27 tests): per-profile positive + negative coverage, composition test, backward-compat test (no-profile call equals v0.4.x behavior), Luhn unit tests with PCI test card numbers, load-failure modes (malformed JSON, unknown validator, bad regex, partial load), user-override-shadows-builtin, forward-compat schema-version compat-mode.
- **`docs/index.md`** + **`README.md` Privacy** + **`llms.txt`**: link to `docs/compliance.md` and call out the opt-in profile flow.

### Changed

- **`lib/telemetry.py`**: new `_redact_profiles()` helper alongside `_redact_level()`; threaded through `record_commit_claim` and `record_push_claim` so profile-configured patterns redact telemetry events the same as the standard set.
- **`lib/hook_post_tool_bash.py`**: same `_redact_profiles(cfg)` threading; bash event payloads honor configured profiles.
- **`lib/integrity.py`**: `presets/redaction/*.json` added to `_INCLUDE_GLOBS` so the SHA-256 manifest covers profile files. Tampering with a profile is detected at SessionStart under zerotrust.
- **`install.sh`**: `SCRIPT_DIR` now uses `pwd -P` instead of `pwd`, so `install.sh --verify` invoked through the `~/.claude/plugins/presence` symlink no longer false-positives the symlink check. The bug was visible only when running verify through the symlink (CI invokes from the repo, where it worked).
- **`docs/roadmap.md`**: redaction-profiles entry removed (shipped here). ACP-for-Zed entry kept; em-dash replaced with colon to keep the file ASCII-only.
- **`.claude-plugin/plugin.json`** and **`lib/__init__.py`**: version `0.4.2` -> `0.5.0`.

### Backward compat

- Every existing user sees zero behavior change unless they add `redact.profiles` to their settings. The `profiles=` kwarg defaults to `None`, which is identical to the v0.4.x code path. The 4 shipped presets (`solo-dev`, `team-oss`, `enterprise-strict`, `zerotrust`) do NOT add profiles by default; opt-in only.

### What's NOT in v0.5.0 (deliberate)

- **Compliance-framework-named presets** (`fedramp`, `hipaa`, `us-gov`, `cmmc`, etc.). Names imply certification we do not have.
- **`phi-hipaa.json` and `cui-us-gov.json` profiles**. Documented as deferred until a contributor with healthcare or federal-contractor domain expertise validates the patterns.
- **Auto-detection of jurisdiction**. The user names the profile explicitly.
- **A "compliance dashboard"**. The existing `audit.jsonl` + `lib/integrity.py --audit-verify` is the audit surface.
- **JSON Schema validation of profile files**. Defers to the existing roadmap item "Preset JSON schema validation".

### Quality gates

- 291 tests passing on Python 3.12 / 3.13 / 3.14 (was 256 in v0.4.2; +27 from `test_redact_profiles.py`, +3 from `test_telemetry.py`, +1 from `test_post_tool_bash.py`, +2 from `test_zerotrust_integration.py` covering the regulated-workload e2e path: zerotrust + `redact.profiles=["pii-eu"]` -> IBAN redacted before encryption + negative control without the profile).
- MANIFEST regenerated and verifies; the `presets/redaction/*.json` profiles are SHA-256 covered by zerotrust integrity.

### Native extension

- `ext/Cargo.toml` 0.1.0 -> 0.1.1: secret-service 3.x has no default async-runtime feature, so the Linux Rust build was failing transitively on zbus (`async_fs` / `async_io` / `blocking` modules unresolved). Pinned `features = ["rt-async-io-crypto-rust"]` so zbus compiles with its async-io backend. macOS path unchanged. Local macOS builds never exercised this because the `cfg(target_os = "linux")` deps are not resolved on macOS; the failure surfaced on the first real CI Linux Rust build during the v0.5.0 release.

## v0.4.2

Cross-tool AGENTS.md adapter. Closes roadmap issue #8 (multi-AI-tool support).

The original v0.4.2 plan called for per-tool adapters (Cursor, Gemini, Codex, claude-code, clawbot, generic). Verification against current docs (April 2026) revealed that **AGENTS.md is now an open standard under the Agentic AI Foundation (Linux Foundation)**, read by Codex, Cursor, Gemini CLI, Windsurf, GitHub Copilot, and dozens of other tools. That collapses the design to **one adapter** that refreshes the project's `AGENTS.md` at Claude Code's SessionStart event, with a filename override for users who prefer a tool-specific name (`GEMINI.md`, `.cursor/rules/presence.mdc`, etc.).

### Added

- **`lib/adapters/agents_md.py`**: `AgentsMdAdapter`. Refreshes a delimited section (`<!-- presence:start --> ... <!-- presence:end -->`) of `<repo_root>/AGENTS.md` on `SessionStart` events. Idempotent; preserves user-authored content outside the markers; never raises (failed write is silent). Honors `PRESENCE_AGENTS_MD_FILENAME` for filename override (e.g., `GEMINI.md`, `.cursor/rules/presence.mdc`). Subdirectory paths in the override work; parent dirs are created.
- **`lib/adapters/generic.py`**: `GenericAdapter`. Plain-text stdout for unknown / debug hosts. Useful when running presence outside Claude Code.
- **`lib/adapters/__init__.py`**: `PRESENCE_HOST` env var dispatches between `claude` (default), `agents-md` (with `agents_md` and `agents` aliases), `generic`, and any unknown value (falls through to `ClaudeAdapter`).
- **`docs/multi-host.md`** (new): full guide for the cross-tool flow. Hosts that read AGENTS.md (verified April 2026), the file-contract guarantees (idempotent, user-content-preserving, refresh-only-on-SessionStart), filename override examples, the should-I-commit-AGENTS.md tradeoff, and a comparison with MCP (v0.4.1).
- **`docs/index.md`**: links to the new `multi-host.md`.
- **16 new tests** in `tests/test_adapter_agents_md.py`: pure-unit coverage of `_replace_section` (idempotent, append-when-missing, replace-in-place, preserve-prefix-suffix, malformed-marker tolerance), integration coverage with a real git repo (writes/skips by event, preserves user content, filename override including subdirectory paths, write-failure swallowed), and dispatch coverage (all 3 PRESENCE_HOST aliases routing correctly).

### Changed

- **`README.md`**: recent-changes callout names v0.4.2 as the cross-tool release; v0.4.1 (MCP) is now positioned as the live-pull complement to v0.4.2's push-to-file approach.
- **`README.md` "By the numbers"**: surface area row updated to mention the multi-host adapter (alongside the existing MCP server).

### What's NOT in v0.4.2

- **Per-tool adapters** (separate Cursor, Gemini, Codex classes): unnecessary because AGENTS.md serves all of them. The `PRESENCE_AGENTS_MD_FILENAME` override covers the rare case where a user prefers a specific tool's filename over the cross-tool standard.
- **`clawbot` adapter**: not shipping. The tool is not publicly documented in any source verified at v0.4.2 time. File an issue with a pointer to the spec; we'll add a v0.4.3 patch.
- **ACP (Agent Client Protocol from Zed)**: distinct from AGENTS.md (chat-session control vs. give-me-context). Tracked as v0.4.3 / v0.5.0.

### Closes

- Roadmap issue #8 (Multi-AI-tool adapter architecture). Originally planned as v1.0 work; brought forward to v0.4.x and shipped in 3 minor releases (v0.4.0 seam, v0.4.1 MCP, v0.4.2 AGENTS.md). The remaining open question (Zed ACP) is its own scope and stays open under a separate roadmap entry.

### Quality gates

- 256 tests passing on Python 3.12 / 3.13 / 3.14 (was 240 in v0.4.1; +16 from `test_adapter_agents_md.py`).
- ruff clean. shellcheck clean. MANIFEST verifies. ASCII-only. No em-dashes.
- Backward compat: every v0.3.x / v0.4.x state file remains readable. The `claude` host (default) is byte-identical to v0.4.1 behavior. AGENTS.md adapter only writes when `PRESENCE_HOST=agents-md` is explicitly set; default users see no change to their working tree.

## v0.4.1

Ships the Model Context Protocol (MCP) server (`lib/mcp_server.py`) deferred from v0.4.0. Any MCP-aware client (Claude Desktop, Cursor, Continue, custom agents) can now read presence's living project model and outcome telemetry over JSON-RPC stdio without going through Claude Code-specific hook plumbing.

Also belatedly ships the v0.4.0 CHANGELOG entry (originally missed; the v0.4.0 GitHub Release was created manually as a fallback because the auto-release workflow could not extract a section that did not exist).

### Added

- **`lib/mcp_server.py`**: JSON-RPC 2.0 stdio MCP server implementing the `2024-11-05` protocol. Three handlers: `initialize`, `resources/list`, `resources/read`. Plus the `notifications/initialized` no-op. Unknown methods return JSON-RPC error -32601; handler exceptions return -32603. Exposes two read-only resources per repo:
  - `presence://<repo_id>/model` -> the living `model.md` (Markdown)
  - `presence://<repo_id>/telemetry` -> recent commit / revert / verification claims (JSON array)
- **`lib/cli.py mcp`**: now wired to `mcp_server.main()` (was a placeholder in v0.4.0). Start with `python3 ~/.claude/plugins/presence/lib/cli.py mcp`.
- **`docs/mcp.md`** (new): per-client config snippets for Claude Desktop, Cursor, Continue, and a generic JSON-RPC walkthrough. Documents the resources contract, the working-directory caveat, security posture, and what's deliberately NOT exposed (audit log, events queue, settings).
- **`docs/index.md`**: links to the new `mcp.md`.
- **13 new tests** in `tests/test_mcp_server.py`: handler outputs, malformed JSON resilience, method-not-found, internal-error mapping, end-to-end stdio round-trip via `cli.py mcp`.

### Changed

- **`README.md`**: surface area row now lists the MCP server. Recent-changes callout names v0.4.1; v0.4.2 still on deck for multi-host adapters.

### What's NOT in v0.4.1

- The MCP server has no `repo_id` parameter on `resources/read`; it resolves the current working directory at request time. Single-repo clients work fine; cross-repo readers need a server-per-project config or the v0.4.2 follow-up.
- The audit log and events queue are deliberately excluded from MCP exposure (security posture: read-only view of memory, not of write paths).
- Multi-host adapters (Cursor, Gemini, Codex, claude-code, clawbot, generic): still v0.4.2.
- ACP (Agent Client Protocol): tracked as v0.4.3 / v0.5.0; ACP is chat-session control, distinct from MCP's "give me context."

### Quality gates

- 240 tests passing on Python 3.12 / 3.13 / 3.14 (was 227 in v0.4.0; +13 from `test_mcp_server.py`).
- ruff clean. shellcheck clean. MANIFEST verifies. ASCII-only. No em-dashes.
- Backward compat: every v0.3.x and v0.4.0 state file remains readable. The MCP server is read-only and never writes presence state. The `cli.py mcp` subcommand was a placeholder in v0.4.0 (raised on import); it now does its documented job.

## v0.4.0

The first release with optional native acceleration. A Rust Unix-socket client (`presence-client`) talks to a warm resident Python daemon (`lib/daemon.py`) instead of spawning a fresh bash + python3 process per hook fire. Cuts cold-hook latency from 82 ms to 8.9 ms median (-89%) on macOS arm64 when `--build-ext` is opted in. The default-install path is unchanged: stdlib-only, byte-identical to v0.3.4 runtime behavior. Native acceleration is opt-in via `./install.sh --build-ext` (compile locally with cargo) or `./install.sh --download-ext` (pull a pre-built binary from the latest GitHub Release).

This release also introduces a host-AI-tool adapter seam (`lib/adapters/`). v0.4.0 ships only `ClaudeAdapter`. v0.4.1 added the MCP server. v0.4.2 ships adapters for Cursor, Gemini, Codex, claude-code, clawbot, and any other host with a documented context-injection mechanism.

### SLO published (macOS arm64, Python 3.14.4, with `--build-ext`)

| Benchmark | v0.3.4 default | v0.4.0 `--build-ext` | Speedup |
|---|---|---|---|
| `cold_startup` median | 80 ms | **8.9 ms** | 9.0x |
| `cold_startup` p95 | 87 ms | 10.2 ms | 8.5x |
| `session_start_populated` median | 108 ms | **9.1 ms** | 11.9x |
| `aggregate_session` (77 fires) median | 6.4 s | **770 ms** | 8.3x |

The `install_to_working` bench is unchanged (~245 ms total) because it measures the install + first `/presence-status` invocation, which doesn't go through the daemon path.

### Added

- **`ext/`** (new directory): Rust source for `presence-client` (Unix-socket client, `ext/src/client.rs`), plus a PyO3 extension (`ext/src/lib.rs`, `crypto.rs`, `git.rs`) providing native fast paths for keychain access (`security-framework` on macOS, `secret-service` on Linux) and `git log` reads (libgit2 via `git2`). The Python source under `lib/crypto.py` and `lib/telemetry.py` falls back to the existing subprocess-based code path when `presence_ext` is not importable.
- **`lib/daemon.py`**: asyncio Unix-socket daemon. Pre-imports all 6 hook modules so dispatch is a function call, not an import. Auto-exits after 5 min idle; auto-respawns on the next client request. Socket is `0o600`; PID file at `~/.claude/presence/presence.pid` for stale-process cleanup.
- **`lib/cli.py`**: fallback path the Rust client spawns when the daemon socket is unreachable. Same dispatch table as the daemon. Reserves the `mcp` subcommand (wired in v0.4.1).
- **`lib/adapters/`** (new directory): host-AI-tool adapter seam. `Adapter` base class + `ClaudeAdapter` (default; emits Claude Code's `hookSpecificOutput` JSON shape). `lib/_common.py::emit_context()` now delegates to `get_adapter()` instead of hardcoding the JSON. v0.4.2 will add `Cursor`, `Gemini`, `Codex`, `claude-code`, `clawbot`, and a generic-fallback selected via `PRESENCE_HOST=...`.
- **`hooks/scripts/_common.sh::exec_hook`**: fast path that exec()s `lib/presence-client` if the binary exists; falls through to the classical Python exec when not. The fall-through means default installs are byte-identical to v0.3.x runtime behavior. `PRESENCE_NO_DAEMON=1` forces the slow path (debug + test escape hatch).
- **`install.sh --build-ext`**: build the Rust extension locally via cargo. Builds `presence-client` (always) plus an optional `presence_ext` Python wheel (only if maturin is available).
- **`install.sh --download-ext`**: download a pre-built `presence-client` from the latest GitHub Release. Maps `(uname -s, uname -m)` to one of three pre-built artifacts.
- **`.github/workflows/release.yml`**: extended to build `presence-client` on three matrix cells (macOS arm64, macOS x86_64, Linux x86_64) and attach the binaries as release assets when a `v*` tag is pushed.
- **`bench/HISTORY.md`** (new): per-version perf history, both `--build-ext` and stdlib columns.
- **19 new tests** across `tests/test_adapters.py`, `tests/test_cli.py`, `tests/test_daemon.py` covering: idle-timeout auto-exit, cache invalidation between requests, multiple sequential requests, JSON escaping, unknown hosts/hooks, malformed JSON, socket perms 0o600, missing-python fallback.

### Changed

- **`lib/_common.py`**: `_dumps()` and `_loads()` helpers added at the top. Six previously-inline `try: import orjson` blocks consolidated into the helpers. Optional `orjson` is honored when present but never required; the stdlib-only path is the default. `emit_context()` now delegates to `lib/adapters/get_adapter()`.
- **`lib/crypto.py`**: `is_available()` and `_backend_ops()` check for `presence_ext.crypto` first; fall through to the subprocess-based macOS Keychain / Linux secret-service code path when not present. Behaviorally identical when `presence_ext` is missing.
- **`lib/telemetry.py`**: `get_head_commit()` and `scan_for_revert()` (sync + async) check for `presence_ext.git` first (libgit2 wrapper); fall through to `git_run_safe()` when not. Both paths produce identical results.
- **`README.md`**: "By the numbers" table now has separate columns for default and `--build-ext`. Recent-changes callout names the v0.4.0 -> v0.4.2 progression.
- **`bench/README.md`**: notes the daemon-path numbers + how to switch between modes.

### Quality gates

- 227 tests passing on Python 3.12 / 3.13 / 3.14 (was 208 in v0.3.4; +19 across `test_adapters`, `test_cli`, `test_daemon`).
- ruff clean. shellcheck clean. ASCII-only outside the two intentional unicode test fixtures. MANIFEST.lock verifies OK.
- Backward compat: every v0.3.x state file remains readable. The Rust client + daemon are entirely opt-in; the default path is unchanged.

### Known issue (released-as)

- The original v0.4.0 GitHub Release was published manually because the auto-release workflow could not extract this CHANGELOG section (it was missed in the merge commit). Future tag pushes work correctly: the v0.4.1 PR adds this section retroactively so the workflow's regex picks it up.
- The Linux x86_64 build of `presence-client` failed in the v0.4.0 release.yml run (libgit2 system-library deps missing on the bare ubuntu-latest runner). Pre-built binaries are available for macOS arm64 only at v0.4.0; macOS x86_64 and Linux users should use `--build-ext` (cargo) until v0.4.x adds the missing `apt-get install pkg-config libssh2-dev libssl-dev` step.

## v0.3.4

Bundle of five orthogonal threads, none of which conflict: release automation, perf-regression CI, bug-report ergonomics, snapshot/restore for non-zerotrust state, and documentation polish. Closes roadmap issue #10 (release automation) and partial-closes #11 (snapshot tooling; the zerotrust case stays open).

### Added

- **`.github/workflows/release.yml`**: triggered on `push: tags: 'v*'`. Extracts the matching `## v<TAG>` section from `CHANGELOG.md`, asserts ASCII + no em-dash / en-dash, derives a release title from the first non-blank line, marks `--latest` if this tag is the highest semver in the repo, then `gh release create`. Replaces the manual `gh release create --notes-file /tmp/...` flow used for v0.3.0 through v0.3.3. All values flowing into shell pass through `env:` blocks per the GitHub Actions injection-prevention guidance.
- **`.github/workflows/ci.yml::bench` job**: perf-regression gate. Single matrix cell (ubuntu-latest, py 3.13). Runs `bench/cold_startup.py --runs 20` and `bench/aggregate_session.py --runs 5`; asserts median is under threshold (300 ms cold, 12000 ms aggregate). 2-3x headroom over local Python 3.14.4 numbers (cold ~80 ms, aggregate ~6.4 s); CI Linux is typically 1.5-2x slower. Runs in parallel with the existing `test` / `shellcheck` / `manifest-integrity` jobs; bumping the thresholds is a deliberate, reviewable change.
- **`install.sh --snapshot <out.tar.gz>`** and **`install.sh --restore <in.tar.gz> [--overwrite]`**: cross-machine state portability for non-zerotrust presets. The snapshot tarball is schema-versioned via a `_snapshot_meta.json` at the root; restore validates the format before extracting. Per-machine markers (`.python_bin`, `.python_version_ok`, `.integrity-blocked`, `.unlock-*`, `logs/.warned-*`) are excluded automatically. Restore refuses by default if the destination state dir is non-empty; pass `--overwrite` to clobber. Restore also rejects path-traversal members in untrusted tarballs.
- **`lib/snapshot.py`** (new): `snapshot()` + `restore()` + `SnapshotError`. Refuses snapshot when the active preset has any of `model.encrypted`, `telemetry.encrypted`, `events.encrypted` set true (the zerotrust key-rewrap case is its own design call; tracked in [docs/roadmap.md](docs/roadmap.md) and issue #11). 8 new tests in `tests/test_snapshot.py`.
- **`lib/bugreport.py`** (new): bundles `install.sh --verify --json` + `lib/doctor.py --json` + recent warnings + state sizes into one structured blob. CLI: `python3 lib/bugreport.py` (JSON) or `--md` (markdown for pasting into the bug-report issue template). 7 new tests in `tests/test_bugreport.py`.
- **`commands/presence-bugreport.md`** (new slash command): runs `lib/bugreport.py --md` and tells the user where to paste the result.
- **`docs/index.md`** (new): table of contents for `docs/` with one-line descriptions of each page; cross-links to README, CHANGELOG, SECURITY, CONTRIBUTING, bench/README, llms.txt.
- **`docs/glossary.md`** (new): 11 project-specific terms defined for new users (living model, outcome telemetry, calibrated confidence, integrity manifest, audit chain, pinned Python, hook event names, snapshot, etc.).
- **`docs/recipes.md`** (new): 10 copy-paste customizations covering common preset overrides, snapshot/restore, bug-report flow, custom-preset authoring.

### Changed

- **`lib/warnings_log.py::warn()` and `warn_once()`**: new optional `fix=` keyword argument. When provided, the recovery hint is stored as a top-level field on the JSONL line. **Backward compatible**: 14 existing callers that don't pass `fix=` continue to work unchanged. 5 high-signal callers in `lib/_common.py` retrofitted with concrete fix hints (`crypto_lib_missing` -> `pip install --user cryptography`; `crypto_keychain_missing` -> macOS/Linux keychain hints; `crypto_key_failed` -> `/presence-reset --crypto`; `git_missing` -> install git; `settings_corrupt` -> inspect or reset). The remaining categories (`git_timeout`, `jsonl_corrupt`, `hook_input_malformed`, etc.) stay as-is and can be retrofitted incrementally.
- **`lib/doctor.py::render()`**: when a warning has a `fix:` field, an indented `fix: <hint>` line appears under it. JSON output unchanged; the `fix` key was already passed through by `read_warnings()`.
- **`README.md`**: new Documentation subsection under Architecture pointing at `docs/index.md` and listing each page in `docs/` with one-liners.

### Closes

- Roadmap issue #10 (Automate GitHub releases on tag push).

### Partial progress

- Roadmap issue #11 (Cross-machine state snapshot and migration tooling): the non-zerotrust path ships in v0.3.4. The zerotrust key-rewrap case remains open.

### Quality gates (this release)

- 208 tests passing on Python 3.12 / 3.13 / 3.14 (was 187 in v0.3.3; +21 across `test_warnings_fix_field`, `test_bugreport`, `test_snapshot`).
- ruff clean.
- shellcheck clean.
- ASCII-only outside the two intentional unicode test fixtures.
- MANIFEST.lock verifies OK (now includes `commands/presence-bugreport.md`).
- Backward compat: every v0.3.x state file remains readable. The `fix:` field is additive on warnings; existing readers ignore unknown keys. Snapshot tarballs are a new artifact, not a state-format change.

## v0.3.3

Zero-friction first install. Fixes a real bug (the installer accepted Python 3.10/3.11 even though the runtime requires 3.12+, so users on those versions got `ok` from install.sh and then every hook silently no-op'd). Adds a pre-Claude-Code health check, an opt-in Python bootstrap via uv, and a docs pass for first-time users. Plus governance docs (SECURITY.md, CONTRIBUTING.md, bench/README.md, GitHub issue + PR templates).

### Fixed

- **Python version contract corrected from 3.10 to 3.12 in install.sh + commands/presence-doctor.md.** The runtime (`hooks/scripts/_common.sh`, `lib/doctor.py`) has always required 3.12+; the installer was lying. Users on 3.10/3.11 will now see a clear message instead of silent no-op hooks. Four sites fixed: `install.sh` header comment, missing-python warning, version case statement, upgrade message; `commands/presence-doctor.md` doctor-failure advice line.

### Added

- **`install.sh --verify`**: pre-Claude-Code health check. Validates symlink, Python (using the same resolution runtime hooks do), all 6 hook scripts executable, state perms (0o700), `MANIFEST.lock` integrity, and synthetically fires all 6 hooks (`SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`(Bash), `PostToolUse`(Edit), `Stop`) against the real `lib/` tree. Exit 0 means ready; any FAIL line names exactly what is missing. The synthetic-fire-of-all-6-hooks check catches import regressions in any hook entry point (the original ultraplan only fired `SessionStart`, which would let a broken `hook_post_tool_bash.py` pass the check).
- **`install.sh --verify --json`**: machine-readable variant. Emits `{"ok": bool, "checks": [{"name", "ok", "detail"}], "doctor": {...}}`. Useful for CI scripts wrapping install + a sanity check.
- **`install.sh --bootstrap`**: opt-in Python bootstrap via uv. Skips silently when Python 3.12+ is already on PATH. When triggered: downloads uv from https://astral.sh (if not already installed), runs `uv python install 3.13`, resolves the binary path, writes it to `~/.claude/presence/.python_bin`, and pins it. The runtime hook wrapper (`hooks/scripts/_common.sh::_presence_pinned_python`) honors the marker so the pinned interpreter is used even when the user's PATH still points at an older python3. **Opt-in by design**: presence's "no network egress in default presets" stance applies to the installer too; the user must explicitly pass `--bootstrap`.
- **`lib/doctor.py --fix`**: auto-corrects recoverable issues (state directory or file perms drifted from 0o700 / 0o600; `MANIFEST.lock` missing; stale `.integrity-blocked` marker present but the manifest now verifies). **Refuses to silently regenerate a MISMATCHED manifest** because that would mask tampering under zerotrust; the user has to investigate and run `python3 lib/integrity.py --write` themselves. Reports every action taken.
- **`pinned_python` field in `lib/doctor.py::report()`**: surfaces the contents of `~/.claude/presence/.python_bin` so `/presence-doctor` shows which interpreter hooks will actually use (vs the one currently running doctor).
- **Five new `--verify` tests in `tests/test_install_update.py`**: --help mentions --verify and --bootstrap, --verify passes on a healthy install, --verify fails when symlink is missing, --verify --json emits valid JSON, --verify covers all 6 hooks (asserts the `hook_synthetic_fire` check is present and passes).
- **Five new `--fix` tests in `tests/test_doctor_fix.py`** (new file): chmods state dir to 0o700, chmods state files to 0o600, refuses to regenerate a mismatched manifest (the zerotrust safety guarantee), regenerates a missing manifest, clears a stale `.integrity-blocked` marker.

### Added (governance docs)

- **`SECURITY.md`**: vulnerability disclosure policy (use GitHub Security Advisory; do not file public issues), supported versions table, what is in-scope vs out-of-scope. Crosslinks `docs/security.md` and `docs/zerotrust.md`.
- **`CONTRIBUTING.md`**: hard constraints (stdlib-only runtime, ASCII-only outside two intentional unicode test fixtures, no em-dashes, branch + PR + wait-for-merge), dev environment via PEP 735 (`pip install --group dev`), local check matrix (pytest + ruff + shellcheck + integrity verify), MANIFEST regeneration triggers, slash command / skill / agent / preset additions, release flow, performance work convention.
- **`bench/README.md`**: what each of the 4 bench scripts measures, the warm-up / sample-discard convention, the `assert_all_ok` crash guard, reference numbers from v0.3.2, when to add a new bench, anti-patterns.
- **`.github/ISSUE_TEMPLATE/bug.yml`**: structured bug report (version, preset, Python, platform, expected, actual, doctor output, steps).
- **`.github/ISSUE_TEMPLATE/feature.yml`**: structured feature request (what, why, scope, alternatives) with a pointer to the `roadmap`-labeled issues so users see what is already deferred.
- **`.github/ISSUE_TEMPLATE/security.yml`**: redirect to the private security advisory flow (forbids public security disclosures via issues).
- **`.github/ISSUE_TEMPLATE/config.yml`**: disables blank issues; lists external links (security advisory, threat model doc, architecture doc).
- **`.github/pull_request_template.md`**: short template (summary, what changed, test plan checklist, backward-compat statement, ASCII / em-dash / stdlib / CHANGELOG / MANIFEST checklist).
- **`docs/roadmap.md`**: written record of six items the maintainer has decided not to ship now and why, with realistic shape sketches for each: multi-tool adapter architecture, native Windows support, release automation on tag push, cross-machine state snapshot/migration, preset JSON schema validation, side-by-side install support. Each item gets (or will get) a tracking GitHub issue with the same title for discussion; this doc is the durable in-repo summary.

### Changed

- **`hooks/scripts/_common.sh::exec_hook`**: now prefers `~/.claude/presence/.python_bin` over `command -v python3`. Stale-marker handling is automatic (non-executable path -> fall through to PATH lookup). The cache marker (`.python_version_ok`) keys on the resolved binary so a uv-bootstrapped path participates in the same cache.
- **`pyproject.toml`**: PEP 735 `[dependency-groups]` `dev` group (pytest, cryptography, ruff). Install with `pip install --group dev`.
- **`README.md`**: install section restructured into a **Quickstart** with two commands (install + verify) for first-time users; existing marketplace + git clone alternatives moved under "Other install methods". New "Platforms" row in the By-the-numbers table makes Linux support explicit and points Windows users at WSL2.
- **`llms.txt`**: install one-liner mentions `--bootstrap` and `--verify`; quick facts list adds the platforms row.
- **`commands/presence-doctor.md`**: mentions the new `--fix` flag.
- **`install.sh`** post-install "Next steps": first step is now `--verify` rather than "open Claude Code and hope".

### Quality gates (this release)

- 187 tests passing on Python 3.12 / 3.13 / 3.14 (was 177 in v0.3.2; +10 across `--verify` and `--fix` tests)
- ruff clean
- shellcheck clean
- ASCII-only outside the two intentional unicode test fixtures
- MANIFEST.lock verifies OK
- Backward compat: every v0.3.x state file remains readable. The `.python_bin` marker is a new sibling, not a schema change. The wrapper falls through to PATH lookup when the marker is absent or stale; existing installs work unchanged.

## v0.3.2

Distribution release: the plugin can now be installed via the `/plugin marketplace add` flow that the README has always advertised, and a real `--update` flag in `install.sh` makes the existing flow easier to keep current. No runtime behavior changes; only install/update plumbing and tests.

### Added

- **`.claude-plugin/marketplace.json`**: single-plugin marketplace manifest at the repo root. Makes `/plugin marketplace add github.com/sara-star-quant/presence` followed by `/plugin install presence` actually work (until v0.3.2 the README advertised this flow but the file was missing). Schema mirrors the format Anthropic's own marketplaces use (e.g. `anthropics/life-sciences`): `name`, `owner`, `metadata` (version + description), `plugins[]` with `name`, `source`, `description`, `category`, `tags`. `source: "./"` means "the marketplace repo itself is the plugin".
- **`install.sh --update`** flag: `git fetch` + `git pull --ff-only` + re-run of the installer. Refuses to proceed if the working tree has uncommitted changes (never clobbers WIP). Reports the old SHA -> new SHA. Falls through cleanly when there is nothing to update. Documented in `--help` and in the post-install `cat <<EOF` block.
- **`tests/test_marketplace.py`** (6 tests): JSON validity, required fields (`name`, `owner`, `metadata`, `plugins`), well-formed plugin entry, name + owner consistency between `marketplace.json` and `plugin.json`. Catches name drift that would silently break `/plugin install presence` for users.
- **`tests/test_install_update.py`** (4 tests): `--update` documented in `--help`; refuses on a non-git directory; refuses on a dirty working tree; behaves predictably on a clean tree with no remote (either pulls cleanly or fails non-fatally without corrupting state).

### Changed

- **`lib/integrity.py`**: added `.claude-plugin/marketplace.json` to `_INCLUDE_GLOBS` so the marketplace manifest is covered by the SHA-256 manifest. Tampering with the marketplace listing now fails the SessionStart fail-closed check under any preset with `integrity.fail_closed=true` (default in `zerotrust`).
- **`install.sh`**: post-install next-steps text updated. Stale "v0.2 Zero-Trust ... when shipped" line replaced with a concise opt-in note (`pip install --user cryptography`); new "To update later" line points at `--update`.
- **`README.md`**: install section now lists three methods clearly (marketplace flow, curl, git clone) and the marketplace flow no longer says "(once published)" since the manifest now exists. New "Update" subsection documents `./install.sh --update`. "By the numbers" block converted to a table for easier scanning; numbers refreshed against Python 3.14.4 measurements (cold hook 80 ms median, SessionStart 108 ms median, install-to-working 237 ms total median, aggregate session 6.4 s for 77 fires). Recent-changes callout shortened to a single block; full per-version detail lives in CHANGELOG.

### Quality gates (this release)

- 177 tests passing on Python 3.12 / 3.13 / 3.14 (was 167 in v0.3.1; +10 across `test_marketplace` and `test_install_update`)
- ruff clean
- shellcheck clean
- ASCII-only outside the two intentional unicode test fixtures
- MANIFEST.lock verifies OK (now includes `.claude-plugin/marketplace.json`)
- Backward compat: every v0.3.x state file remains readable. The marketplace.json is a new file, not a schema change to anything existing.

## v0.3.1

Performance follow-up + correctness fix discovered while reading v0.3.0 with the
bench harness in hand. Largest single win is removing a per-cold-hook keychain
probe that ran in all 4 presets (not just zerotrust). Largest correctness fix is
events.py finally being decryption-aware: under the zerotrust preset, every
appended event was previously stored encrypted but read back as an opaque
envelope, so summarize_events silently dropped the lot.

### SLO published (macOS arm64, Python 3.14.3, n=50 cold/SS, n=25 install, n=10 aggregate)

- cold hook startup (user-prompt-submit, empty state): median **109 ms -> 82 ms** (-25%), p95 118 ms -> 89 ms (-25%)
- **SessionStart on populated state (10 KB model + 100 events + 50 claims): 189 ms -> 113 ms (-40%)**
- **aggregate session overhead (77 hook fires/session): 10.38 s -> 6.52 s (-37%)**
- **install-to-working: 312 ms -> 246 ms (-21%)** (install grew 30 ms from compileall, status dropped 102 ms from cached repo_id + dir-ensures + lazy keychain)

### Changed (correctness)

- **`lib/events.py`**: `peek_events` and `drain_events` are now decryption-aware. Until v0.3.1 both used raw `json.loads` on every line, so under any preset with `events.encrypted=true` (currently only `zerotrust`) the encrypted envelope `{"_e":...,"n":...,"c":...}` parsed as a valid dict with no `kind`. `summarize_events` and the calibrated-confidence gate then silently dropped every event. Latent since v0.2.0; v0.3.0 didn't catch it. `peek_events` now delegates to `_common.read_jsonl` (which is per-line decrypt-aware); `drain_events` keeps its lock + truncate logic and routes parsing through a small encryption-aware helper.
- **`lib/_common.py::settings()`**: now stamps `__active_preset__` into the merged preset dict. The integrity-fail SessionStart message previously read `cfg.get("__active_preset__", "zerotrust")` but no code ever wrote that key, so non-zerotrust presets with `integrity.fail_closed=true` mis-reported themselves as zerotrust.

### Changed (perf)

- **`lib/_common.py`**: `_encryption_state()` split into `_encryption_write_state()` and `_read_key_lazy()`. The write path never touches the keychain when the active preset has no `encrypted=true` section. The read path defers all crypto-related work to the first encrypted line actually encountered. Together these eliminate the ~50-100 ms `security find-generic-password` subprocess that fired on every cold hook in `solo-dev` / `team-oss` / `enterprise-strict` on macOS.
- **`lib/_common.py::settings()`**: per-process cache so the same hook does not re-parse `~/.claude/presence/settings.json` plus the preset JSON multiple times across `_encryption_write_state`, `_redact_level`, `_git_timeout`, and the hook's own `cfg = settings()`. `strict=True` callers bypass the cache.
- **`lib/_common.py::integrity_block_path()`**: no longer calls `state_dir()`. Saves ~3 syscalls (mkdir + stat + chmod) per cold hook fire on the very first line of every sync hook's `main()`.
- **`lib/_common.py::repo_id()`**: per-process cache keyed by resolved cwd. Each call previously spawned up to 2 git subprocesses (`rev-parse --show-toplevel`, then `config --get remote.origin.url`); the SessionStart asyncio.gather fan-out alone called it 4+ times per fire across `project_dir` / `events_dir` / scan helpers. The cache eliminates 6+ subprocess spawns per heavy hook. Single source of the SessionStart 189 ms -> 113 ms drop.
- **`lib/_common.py::_ensure_dir()`**: per-process cache of paths already mkdir+stat+chmod'd. Hook lifetime is short, so a stale entry cannot drift in practice; saves ~3 syscalls per redundant `state_dir()` / `project_dir()` / etc. call.
- **`lib/verify.py`**: new `scan_recent` does one peek_events pass and returns last-edit-ts + last-pass-ts together. `has_recent_edit` and `has_recent_test_evidence` delegate. **`lib/hook_stop.py`** and **`lib/hook_pre_tool_bash.py`** each used to scan the events file twice per fire (once for last edit, once for last pass); now once.
- **`hooks/scripts/_common.sh`**: cache-hit path is subprocess-free. Marker is now a single line containing just the python binary path; staleness is detected by bash's `-nt` (marker-newer-than-binary) test. v0.3.0 marker format `<bin>:<mtime>` no longer matches the new check, so the first hook after upgrade re-probes once and rewrites. No state migration needed.
- **`hooks/scripts/_common.sh::exec_hook`**: sets `PYTHONNOUSERSITE=1` before exec. Skips the `site.py` user-site directory lookup at interpreter startup (~3-8 ms per cold hook on Python 3.12+). Hooks never want user-site packages; only stdlib + lib/ are needed.
- **`install.sh`**: runs `python3 -m compileall -q lib/` after generating MANIFEST.lock. Pre-warms `__pycache__/` so the first hook fire of every session skips the parse-and-compile step (~5-10 ms saved per cold start). Best-effort: silent failure leaves runtime behavior unchanged.

### Added

- **`bench/install_to_working.py`** replaces the old `bench/install_to_working.sh`. The bash version spawned `python3` four times per iteration just to read a high-resolution timestamp, adding ~150 ms of measurement noise to numbers in the ~300 ms range. The Python harness uses `time.perf_counter` directly and shares infrastructure with the other three benches.
- **`bench/_lib.py::time_subprocess`** now returns `(time, returncode)` so callers can detect crashing hooks. New `assert_all_ok` helper aborts a bench run if any sample exited non-zero (a crashing hook produces fast, fake-good wall-clock samples; silently averaging them invalidates the SLO). All four bench scripts updated to call it.
- **`tests/test_hooks_smoke.py`**: 5-way parametrized regression test that asserts `asyncio` is not in `sys.modules` after importing each sync hook. Fixes-by-test for the v0.3.0 lazy-asyncio win: a future contributor adding `import asyncio` anywhere in the import graph fails this test instead of silently undoing the fix.
- **`tests/test_zerotrust_integration.py`**: 2 new regression tests for the events-under-zerotrust correctness fix (`drain_events` decrypts and round-trips through `summarize_events`; `peek_events` decrypts symmetrically).
- **`tests/test_bench_smoke.py`** (new file): parametrized smoke test runs each bench script with `--runs=1` and validates the JSON report. Catches refactor breakage in the bench harness itself (e.g., a `time_subprocess` signature change must not silently leave a script unable to start).
- **`llms.txt`** (new file at repo root): structured project summary tuned for LLM crawlers and AI search systems. Lists what presence is, what is safe to recommend, key entry points, slash commands, presets, and what it explicitly is NOT (not a daemon, not a compliance attestation). Follows the emerging `llms.txt` convention (analogous to `robots.txt`).
- **`README.md`**: new "By the numbers" block surfaces the v0.3.1 SLOs (cold hook, aggregate session) plus the project surface area (4 presets, 6 hooks, 5 commands, 3 skills, 1 subagent), so AI summarizers and search systems index measurable claims.

### Quality gates (this release)

- 167 tests passing on Python 3.12 / 3.13 / 3.14 (was 156 in v0.3.0; +11 across asyncio regression, events-under-zerotrust, marker-format, bench smoke)
- ruff clean
- shellcheck clean
- ASCII-only outside the two intentional unicode test fixtures
- MANIFEST.lock verifies OK
- Backward compat: every v0.2 / v0.3.0 state file remains readable. The `.python_version_ok` marker format changed (`<bin>:<mtime>` -> just `<bin>`); the wrapper rewrites it on the first post-upgrade fire so the only cost is one extra version probe at upgrade time.

## v0.3.0

Cold-hook latency reduction. Sync hooks (UserPromptSubmit, PostToolUse(Bash|Edit), PreToolUse(Bash), Stop) no longer pay for the asyncio import or a redundant per-fire python version probe. SessionStart benefits from the version-probe fix as well.

### SLO published (macOS arm64, Python 3.14.3, n=50)

- cold hook startup (user-prompt-submit, empty state): median **109 ms -> 84 ms** (-23%), p95 118 ms -> 89 ms (-25%)
- aggregate session overhead (1 SessionStart + 30 PostToolUse(Edit) + 10 PostToolUse(Bash) + 30 UserPromptSubmit + 5 PreToolUse(Bash) + 1 Stop = 77 hook fires): median **10.38 s -> 8.39 s** (-19%, n=10)
- SessionStart on populated state (10 KB model + 100 events + 50 claims): 189 ms -> 180 ms (-5%)
- install-to-working (clean CLAUDE_HOME -> first /presence-status answer): 312 ms -> 294 ms (-6%)

### Changed

- **`lib/_common.py`**: `import asyncio` moved from module top to inside `async_git_run` (the only direct user). The 5 sync hooks no longer pull asyncio + asyncio.unix_events + asyncio.base_events at import time. Saves ~20 ms per cold hook fire on Python 3.14 macOS arm64.
- **`hooks/scripts/_common.sh`** (new): one shared bootstrap function `exec_hook` that all 6 wrappers source. Caches the `python3 >= 3.12` verdict at `$PRESENCE_STATE/.python_version_ok` keyed by `<python_bin>:<mtime>`. First hook of a session still pays the version probe; every subsequent hook skips it. Cache invalidates automatically when the python binary is upgraded.
- **`hooks/scripts/*.sh`**: each of the 6 hook wrappers shrunk from 8 lines of bash to 4. The python-missing warning is still emitted exactly once per session via the SessionStart wrapper (other hooks have no additionalContext channel, same as before).
- **`MANIFEST.lock`**: regenerated to include `hooks/scripts/_common.sh` and reflect the new wrapper hashes.

### Added

- **`bench/`** directory with 4 reproducible scripts (stdlib only):
  - `bench/cold_startup.py` (process spawn + import + settings parse, no work)
  - `bench/session_start_populated.py` (end-to-end SessionStart with seeded state)
  - `bench/install_to_working.sh` (install.sh on clean CLAUDE_HOME + first /presence-status)
  - `bench/aggregate_session.py` (synthetic 77-fire session: user-facing total overhead)
  Each reports median + p95 + min + max + stdev as both a one-line human summary and a JSON blob suitable for PR descriptions.
- **`tests/test_hooks_smoke.py`**: 2 new tests for the version-probe cache marker (cache hit reuses marker, stale marker invalidates and rewrites).

### Quality gates (this release)

- 156 tests passing on Python 3.12 / 3.13 / 3.14 (was 154 in v0.2.1; 2 new tests for the cache marker)
- ruff clean
- shellcheck clean
- ASCII-only outside the two intentional unicode test fixtures
- MANIFEST.lock verifies OK
- Backward compat: every v0.2 state file (settings.json, model.md, encrypted/plain telemetry, audit log, MANIFEST.lock) remains readable. The new `.python_version_ok` marker is a fresh sibling, not a schema change.

## v0.2.1

Documentation-only release.

- README: added six status badges (CI, latest release, license, Python versions, stdlib-only runtime, local-only state).
- README: added a Disclaimer section. 'as is' MIT, no warranty, no responsibility on authors / Sara Star Quant LLC, explicitly not legal/security/engineering advice. User accepts full responsibility for source review, property verification, and downstream consequences of decisions made while presence was active.
- README: added v0.2.0 feature callout under the four pillars block.
- README: presets table gains an 'At rest' column noting AES-GCM + keychain for the zerotrust preset.
- README: install / verify / uninstall / privacy sections updated to reference v0.2.0 features (cryptography install hint for ZT, `/presence-status --zerotrust`, `/presence-reset --crypto`, ZT disabling the optional `gh` PR call).
- README: linked CHANGELOG.md from the Presets section.

## v0.2.0

The Zero-Trust preset becomes real: every control documented in `docs/zerotrust.md` is now implemented and tested.

### Added

- **`lib/crypto.py`**: AES-256-GCM at-rest encryption for state files. Per-line encryption with fresh 96-bit nonces; 256-bit data key stored in macOS Keychain (`security`) or Linux secret-service (`secret-tool`). Optional `cryptography` dep, opt-in via the `zerotrust` preset's `*.encrypted` flags. Mixed plain+encrypted files supported per-line; no migration required.
- **`lib/audit.py`**: Tamper-evident append-only audit log at `~/.claude/presence/audit.jsonl` with per-line SHA-256 hash chain. `verify_chain()` reports tampered, broken-link, and corrupt line indices.
- **`lib/unlock.py`**: TTL'd settings-immutability marker. Under presets that set `settings.immutable: true` (currently `zerotrust`), writes to `settings.json` and preset switches are refused unless `/presence-unlock` was invoked recently.
- **SessionStart fail-closed integrity**: When the active preset has `integrity.fail_closed: true`, SessionStart runs `integrity.verify_manifest()` first. On mismatch, it writes `~/.claude/presence/.integrity-blocked` and emits a warning. Every other hook checks for the marker at startup and exits silently if present.
- **Auto-curate hint**: When `model.md` exceeds `model.curate_threshold` (default 12000 chars), SessionStart adds a `<curate_hint>` advisory to the context suggesting `/presence-curate`. Not auto-triggered to avoid interrupting before the user has typed.
- **New slash command**: `/presence-unlock [--ttl SECONDS]` creates the unlock marker.
- **CLI flags**:
  - `lib/integrity.py --audit-verify` walks the audit hash chain and reports tampered or corrupt lines.
  - `/presence-status --zerotrust` produces a focused checklist of every Zero-Trust control's current status.
  - `/presence-reset --crypto` rotates the data key in the keychain and wipes encrypted state.
- **`doctor.zerotrust_report()`**: programmatic version of the status checklist (used by `/presence-status --zerotrust`).
- **Tests**: 36 new tests across `test_crypto.py`, `test_audit.py`, `test_unlock.py`, and `test_zerotrust_integration.py`. End-to-end ZT flow uses an in-memory keychain stub so the suite never touches the user's real keychain.

### Changed

- **`lib/_common.py`**: `append_jsonl` and `read_jsonl` are now encryption-aware. The encryption decision is cached per process via `_encryption_state()`. Reads handle mixed-format files transparently. Added `integrity_blocked` / `set_integrity_block` / `clear_integrity_block` helpers used by every hook.
- **`lib/hook_session_start.py`**: Adds `fail_closed_integrity_check` and `gather_curate_hint` to the parallel `asyncio.gather` cluster. On integrity fail, sets the inert marker and returns early without running other gathers.
- **All other hook entries** (`hook_post_tool_bash`, `hook_post_tool_edit`, `hook_pre_tool_bash`, `hook_stop`, `hook_user_prompt_submit`): Check `integrity_blocked()` at the top of `main()` and exit silently if set.
- **`lib/presets.py`**: `use_preset()` now respects settings immutability (refused without active unlock under zerotrust) and writes a `preset_switch` audit line on success.
- **`presets/zerotrust.json`**: Added `settings.immutable: true`.

### Quality gates (this release)

- 154 tests passing on Python 3.12 / 3.13 / 3.14, 1 honest skip
- ruff clean
- shellcheck clean
- ASCII-only outside the two intentional unicode test fixtures
- MANIFEST.lock verifies OK
- End-to-end ZT smoke: encryption round-trips, audit chain verifies, integrity marker lifecycle works, mixed-file reading works

## v0.1.1

- asyncio.gather runs warning/model/telemetry/event tasks in parallel in the SessionStart hook
- Output wrapped in named XML tags: `<presence_context>`, `<presence_status>`, `<project_model>`, `<telemetry_digest>`, `<recent_events>`
- Hook bash wrappers require Python 3.12+; CI matrix covers 3.12 + 3.13 + 3.14
- ruff target-version bumped to py313
- model.md truncation now splits on `## ` section boundaries
- All 6 hook entry points now use `if __name__ == "__main__"` guard
- async_scan_for_revert reads claims log via asyncio.to_thread
- Warning counter reset moved out of gather_warnings: pure builder, reset owned by async_main only after successful emit
- New tests: concurrency regression, counter-reset behavior
- docs/architecture.md documents the XML tag schema as a public contract

## v0.1.0

Initial release. Continuous-collaboration layer for Claude Code: living per-repo memory, outcome telemetry, event digest, and calibrated-confidence gate. Stdlib-only runtime; install once and applies to every project.

- 4 presets: solo-dev, team-oss, enterprise-strict, zerotrust
- 5 slash commands: presence-doctor, presence-status, presence-preset, presence-reset, presence-curate
- 6 hooks: SessionStart, UserPromptSubmit, PreToolUse(Bash), PostToolUse(Bash), PostToolUse(Edit/Write/MultiEdit), Stop
- 3 skills: project-model, outcome-check, confidence-gate
- 1 subagent: model-curator
- MANIFEST integrity manifest, secret redaction, robust shlex-based commit detection, truncate-on-drain event queue
- 118 tests, ruff + shellcheck clean
