# How presence is tested

What runs, what each layer is meant to catch, and what is not covered. Run `pytest` for the current count; CI shows it on every PR.

## Layers

| Layer | Where | Catches |
|---|---|---|
| Unit and integration tests | `tests/`, run by `pytest` | Behavior of hooks, presets, state, redaction, audit, snapshots, the MCP server |
| Contract test | `tests/test_contract.py`, `tests/contract_snapshot.json` | Any removal or rename of a preset key, hook event, or CLI command ([contract.md](contract.md)); a threat in [security.md](security.md) whose pinning test no longer exists |
| Host payloads | `tests/test_host_payloads.py`, `tests/fixtures/host/<version>/` | The real hooks disagreeing with what Claude Code actually sends |
| Live host | `tests/live/` (opt-in) | What the real Claude Code does with what presence prints back: injected context reaching the model, a PreToolUse deny stopping a commit, a Stop block forcing one more turn and no more |
| Upgrade fixtures | `tests/test_state_upgrade.py`, `tests/fixtures/state/<tag>/` | State written by an earlier release that the current code can no longer open |
| Property tests | `tests/test_fuzz.py` (Hypothesis) | Parsers raising or misbehaving on arbitrary input |
| Coverage-guided fuzzing | `fuzz/` (Atheris under ClusterFuzzLite) | The same, reaching branches that random input does not |
| Backend parity | `tests/test_crypto_backend_parity.py` | The Python and Rust backends disagreeing on the keychain entry |
| Supply chain | `tests/test_release_supply_chain.py` | A GitHub Action referenced by tag instead of commit SHA |
| Gate replay | `bench/gate_replay.py`, `tests/test_gate_replay.py` | Not a regression test: replays your own session transcripts through the confidence gate and reports how often it fires, on what kind of edit, and what happened next. Local only, counts and rates, no message text |
| Performance gate | `bench/`, CI `bench` job | Hook latency regressions (cold start median 300 ms, aggregate session 12000 ms, both CI-runner thresholds) |

## Contract and upgrade tests

The compatibility promise is a test, not a paragraph. `contract_snapshot.json` records the frozen surface; `test_contract.py` fails if anything in it disappears. Additions pass.

Upgrade fixtures are state directories produced by each past release's own hooks, generated with `tests/fixtures/make_state_fixture.py <tag>` and committed. They are never regenerated from newer code, because that would test the new code against itself. The suite runs the current SessionStart hook and doctor against each one and checks that the model loads, doctor reports nothing, the audit chain verifies, and no old record is rewritten. There is one fixture per release from v0.7.1 on; a new one is added at each release.

## Fuzzing

Two tools cover the parsers that read bytes someone else could have written: the sealed and plain snapshot restore path, the audit-chain verifier, and the redaction engine.

- **Hypothesis** (`tests/test_fuzz.py`) runs on every PR with the normal suite. It asserts failure contracts: restore raises only `SnapshotError`, never writes outside the state dir, and never leaves it a non-directory; the verifier reports damage instead of raising; the redactor never raises. A bug the fuzzers found stays as an explicit `@example`, so it is replayed every run.
- **Atheris** (`fuzz/fuzz_snapshot.py`, `fuzz_audit.py`, `fuzz_redact.py`) runs under [ClusterFuzzLite](../.clusterfuzzlite/): 3 minutes on PRs that touch `lib/`, `fuzz/`, or the fuzz config, and a 30-minute batch nightly with the corpus kept between runs as workflow artifacts. The harnesses are structure-aware: they build well-formed tars, sealed archives, and audit chains, then damage them one way at a time, because raw bytes rarely get past a gzip header or an AES-GCM tag. The audit harness also checks the reverse property, that every damage it applies is reported. The redaction harness plants a known secret between separators and asserts it does not survive.

Atheris needs a Linux libFuzzer toolchain and does not build on macOS. To run it, trigger the `ClusterFuzzLite batch fuzzing` workflow from the Actions tab, or open a PR.

The first runs found real bugs, all fixed in v0.11.1 ([changelog](../CHANGELOG.md)): a snapshot member named `.` replaced the state directory with a file, an audit line holding U+2028 made the log read as corrupt, and several malformed-archive cases escaped as raw exceptions.

## CI

Every PR and every push to main runs:

- the test suite on Python 3.12, 3.13, and 3.14 on Linux x86_64 and Linux arm64, and on Python 3.13 on macOS arm64 (one Python there keeps the macOS queue exposure small)
- `ruff`, `bandit`, `shellcheck`, and an ASCII check that rejects non-ASCII outside the intentional test fixtures
- statement coverage with an 80% gate
- a check that `MANIFEST.lock` matches a fresh regeneration
- the two latency gates above, and a wheel build for the Rust client
- CodeQL and ClusterFuzzLite

A pull request that changes only documentation (README, `docs/`, the changelog, `llms.txt`, diagrams) runs the docs checks and nothing else: the ASCII check and the tests marked `docs_facts`, about a minute. Everything else, and every push to main, runs the full set. `.github/scripts/ci_gate.py` decides, fails toward the full run, and its `CI result` job is the one check the ruleset requires: it fails if a code change skipped any job.

GitHub cancels a job that waits too long for a macOS runner, which turns the run red and skips the CI attestation. `.github/workflows/rerun-cancelled.yml` re-runs the run once when that is the only problem; a failing job, a job someone cancelled while it ran, and a second attempt are never retried.

## Not covered

- **The live Claude Code host in CI.** `tests/live/` drives a real Claude Code session against this checkout, but it needs a logged-in `claude` and costs a few cents, so CI does not run it: `PRESENCE_LIVE_HOST=1 .venv/bin/python -m pytest tests/live`. Run it before a release and when Claude Code updates. The captured-payload tests cover the input side and replay in CI; a new Claude Code version stays unverified until someone re-captures with `tests/fixtures/capture_host_payloads.py`. The README lists the tested versions.
- **A live keychain.** CI runners have none, so a round trip across the Python and Rust backends is manual.
- **macOS x86_64 and native Windows.** No runner for the first; unsupported on the second ([#9](https://github.com/sara-star-quant/presence/issues/9)).
- **Independent review.** The threat model, the code, and the tests have one author. No external security review has been done.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install --group dev
.venv/bin/python -m pytest -q
```

[CONTRIBUTING.md](../CONTRIBUTING.md) has the full development setup.

## What counts as a passing run

A command counts when a known test or build tool is in command position, the shell reports its exit status, and a test actually ran. A run that exits 0 without running one is ignored, neither a pass nor a failure: `go test` with no test files, `cargo test` with zero tests or `--no-run`, `jest --passWithNoTests`, an empty rspec or mocha run, a list-only run. A count of tests that did run always wins over words in the log, and output that cannot be read leaves the exit status as the evidence.

## Repositories with no runner

The gate can only be satisfied by a test or build tool it recognises (pytest, jest, vitest, `go test`, `cargo test`, rspec, mocha, phpunit, `mix test`, `rake test`, `gradle` or `./gradlew` with `test`, `check`, `build` or a module test task such as `:app:testDebugUnitTest`, `mvn`, `./mvnw` or `mvnd` with `test`, `verify`, `package` or `install`, `npm`, `yarn` or `pnpm` `test`, and the common build commands). In a repository with no marker of one of them (a pytest config or `tests/` folder, a `package.json` with a test or build script, `go.mod`, `Cargo.toml`, `build.gradle(.kts)`, `settings.gradle(.kts)`, `gradlew`, `pom.xml` or `mvnw`, a `Makefile` with a `build:` target and so on, looked for in the repository root, the working directory and one level below) no claim can ever be verified, so the gate does not judge it: the Stop hook records the claim with `verified: null` and `reason: no_runner`, and the commit gate lets the commit through instead of blocking every commit for good. The cost is that a strict preset does not gate such a repository; the check reads marker files only and never runs anything.

A Gradle run counts only when a test task executed. Gradle prints no test count on a pass, so the gate reads the task lines: `> Task :test` with no suffix ran tests, while `UP-TO-DATE`, `FROM-CACHE`, `SKIPPED` and `NO-SOURCE` did not, and a build that exits 0 with only those is not evidence. Add `--rerun-tasks` (or run `cleanTest`) to force the tests when Gradle reuses an earlier result. A dry run (`-m`), a quiet run (`-q`, `-w`) that exits 0 and `-x test` never count; a failing quiet run still counts as a failure.

A Maven run counts only when surefire or failsafe reported tests that ran: the gate sums the `Tests run: N, Failures: F, Errors: E, Skipped: S` line of each module and needs `N - S` above zero with no failure or error. `-DskipTests`, `-Dmaven.test.skip=true`, a module with no tests, a run in which every test is skipped and a quiet run (`-q`, which prints nothing on a pass) never count. A run that exits 0 but reports failures or a failed build (`-Dmaven.test.failure.ignore=true`, `--fail-never`) counts as a failure, and a log longer than 4 MB never counts as a pass. `-Dtest=Foo` is a subset run and counts like `pytest -k`. Output from an older surefire that prints a different summary is not recognised and leaves the run unclassified.

## Replaying the confidence gate

`python3 bench/gate_replay.py ~/.claude/projects` runs the gate's own functions over your past sessions. Definitions are in the script header and fixed in advance: an outcome is the first test or build run after a claim and before any later edit, and no rate prints for a group with fewer than 30 resolved turns.

The replay reads transcripts, which hold no working copy, so it models the event-order fallback and not the tree check the live gate prefers; the `basis` field on `confidence.jsonl` rows says which logic decided a live turn. Two limits shape how to read it. Agents mostly test after a claim when they are unsure, so resolved turns are not a random sample. And a later failure can be unrelated to the claim: in one maintainer's history, about one in six docs-only claims was followed by a failing test run, which no docs edit can cause. Treat a "false done" count as an upper bound with that noise in it.

The report also splits code claims by whether the session's repository has a runner the gate recognises ([above](#repositories-with-no-runner)); the live gate leaves runner-less repositories alone, so the `runner` rows are the ones that estimate what a user sees. The state is read from the filesystem as it is now, and a session whose directory is gone counts as `unknown`.

What the first replay found changed the gate: strict exit-status rules had dropped nearly every real test run (four in five were piped through `tail`), and more than four in five of the edits it asked tests to verify were notes or docs. The gate now reads the runner's own summary line when a pipe hides the exit code, and only edits to code inside the project make work unverified.

`--ledger FILE` keeps every turn the replay has seen (booleans and classes only, no text), so history outlives transcript cleanup and a report covers all of it. `--show ID` prints one turn's final message and your next reply without the gate's verdict or the outcome, `--label ID true_done|false_done|unclear` records your judgement, and `--labels FILE` adds a table of how often the later-failure proxy agrees with you.

