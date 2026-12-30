# What stands between presence and 1.0

An honest gap analysis. 1.0 is a promise to people who depend on presence that the surface in [contract.md](contract.md) will not break within 1.x. This page lists what has to be true before making that promise, with the evidence for where we are today. It is not a schedule, and several items need decisions only the maintainer can make.

## Where we are

Facts as of v0.18.0 (2026-12-27):

| Signal | Value |
|---|---|
| Age | first commit 2026-04-26, about seven months |
| Releases | 43 tags; v0.9.0, v0.9.1, v0.9.2 and v0.10.0 all shipped on the same day |
| Contributors | one author (219 commits on main), one contributor on GitHub, bus factor 1 |
| Outside signal | 9 stars, 0 forks, three open issues (#9 native Windows, #123 directory listing, #223 Maven and .NET runners), no user-filed bugs |
| Tests | over 1,600 passing, 85% statement coverage (gate: 80%) |
| Platforms in CI | Linux (x86_64 and arm64, Python 3.12 to 3.14) and macOS (Python 3.13); no Windows |

What the numbers say: the code is well tested against itself, and almost nothing has tested it against anyone else. A frozen contract is only worth freezing once real use has shown where it is wrong. Today every design decision has been validated by the one person who made it.

## What is already in place

- The contract is written down ([contract.md](contract.md)) and enforced: `tests/test_contract.py` fails if a preset key, hook event, or CLI subcommand is removed or narrowed.
- Zero-Trust integrity is complete in design: manifest gate and audit-chain gate fail closed, tail truncation is detected, sealed snapshots move encrypted state between machines.
- Each threat in [security.md](security.md) names the test that pins it.
- Coverage gate at 80%, signed tags, reproducible release workflow, perf bench gate.

These are necessary for 1.0. They are not sufficient, and having them is why the list below is about the outside world rather than the code.

## Gaps

Each gap lists the evidence, why it blocks, and an exit criterion. Thresholds marked "proposed" are mine to start the conversation, not decisions.

### 1. No real-world validation

- **Evidence**: no external bug reports, no forks, one contributor. The new fail-closed audit gate and sealed snapshot format are days old.
- **Why it blocks**: fail-closed behavior makes hooks go inert on a false positive. Only real machines (odd filesystems, restored backups, clock skew, crashed sessions mid-append) find those. We found one such bug ourselves (an out-of-date `audit.head` after restore) only because we were reading the code.
- **Exit criterion (proposed)**: at least 8 weeks since the last change to the contract surface, at least a handful of installs the maintainer does not control, and every issue they file triaged. Without a feedback channel there is nothing to wait for, so add one: an issue template for "it went inert" reports and a documented way to ask for help.

### 2. Host compatibility (fixtures in place; live host not in CI)

- **Done**: `tests/fixtures/host/<claude-code-version>/` holds payloads captured from the real host with `tests/fixtures/capture_host_payloads.py`, and `tests/test_host_payloads.py` runs the real hooks against them. The README carries a tested-versions table. The first capture found that a successful Bash command carries no `exit_code` and that failures arrive as `PostToolUseFailure`, so commit claims and test verification had never been recorded on the real host. Fixed in the same change.
- **Policy**: a payload missing what a hook needs leaves the hook quiet and logs a warning (`bash_exit_unknown` for the Bash case) that `/presence-doctor` surfaces. It never guesses.
- **Live harness**: `tests/live/` runs a real Claude Code session against the checkout (opt-in, `PRESENCE_LIVE_HOST=1`) and checks the output side: context delivery, the commit-gate deny, the Stop-gate block. It found that the Stop gate ignored the message the host sends and could re-block without end.
- **Still open**: no CI job runs the live host (it needs credentials), so a new Claude Code version is untested until someone re-captures and re-runs the live suite. Do both on each Claude Code release that touches hooks.

### 3. Platform coverage (mostly addressed in 0.11.0)

- **Done**: the README carries a support matrix, and releases now ship a Linux arm64 binary alongside Linux x86_64 and macOS x86_64 and arm64. CI tests Linux arm64.
- **Still open**: native Windows is unsupported (WSL2 only, issue #9) and stays post-1.0 unless a real user asks. Nobody measures how much slower the Python fallback is than the Rust client.

### 4. Supply chain of the release artifacts (addressed in 0.11.0)

- **Done**: each release publishes `SHA256SUMS`, a CycloneDX SBOM, and a GitHub build provenance attestation for the binaries. Third-party Actions are pinned by commit SHA. The runner image stays `ubuntu-latest` because the repo ruleset requires check names that end in it. `install.sh --download-ext` verifies the checksum and, when `gh` is present, the attestation. See [SECURITY.md](../SECURITY.md).
- **Still open**: nothing blocking. Revisit if the attestation or SBOM format changes.

### 5. Upgrade and migration paths (fixtures in place; one gap left)

- **Done**: `tests/fixtures/state/` holds a state directory generated by each release from v0.7.1 on (one per release, added after its tag), using that release's own hooks. `tests/test_state_upgrade.py` runs the current SessionStart hook and doctor against each, checks the model loads, doctor reports no errors or warnings, the audit chain verifies without an `audit.head` anchor, and no old record is rewritten. Mutating the verifier to distrust headless chains fails 7 of those tests, so they bite.
- **Format marker, decided**: no marker yet. Every line is a self-describing JSON object, readers ignore unknown keys, and every minor since v0.7 opens cleanly without one. If a change ever has to be non-additive, add a `state_version` file at that point and read its absence as version 1, so adding it later is not breaking.
- **Still open**: the fixtures only cover the default preset. Zero-Trust state needs a keychain, so an encrypted-state fixture has to be built in the test with a fixed key rather than generated by an old release. Add one fixture per release from now on.

### 6. Security assurance rests on one reviewer

- **Evidence**: the threat model, the implementation, and the tests were all written by the same author. The new parsers (sealed snapshot, tar restore) have example-based tests only. No fuzzing, no external review.
- **Why it blocks**: the Zero-Trust preset sells a security posture. Claims of "tamper-evident" and "fail closed" deserve a second pair of eyes, and parsers of untrusted input deserve fuzzing.
- **Done**: Hypothesis property tests (`tests/test_fuzz.py`) run on every PR, and Atheris harnesses in `fuzz/` run under ClusterFuzzLite on code-change PRs and a daily batch. They found two real bugs on first contact. Still open: the written self-audit, external review, and a persisted corpus.
- **Exit criterion**: property or fuzz tests for the sealed-snapshot parser, the tar restore path, the redaction engine, and the audit verifier; a written self-audit against the threat table; and ideally one external review (even a paid single-engineer review of `lib/crypto.py`, `lib/audit.py`, `lib/snapshot.py`).

### 7. Python and Rust key storage must agree (guarded since 0.11.x)

- **Evidence**: the Rust extension (`ext/src/crypto.rs`) only reads and writes the data key in the OS keychain. The AES-GCM line format lives in Python alone, so there is no second cipher to diverge. What can diverge is the keychain entry: service, account, attribute names and hex encoding.
- **Why it matters**: if the two backends disagree, a key written with the extension installed becomes invisible without it, and Zero-Trust state turns unreadable.
- **Guard**: `tests/test_crypto_backend_parity.py` reads the Rust source and fails on any change to those four values, and fails if line encryption ever appears in Rust. A live keychain round trip across both backends stays manual, because CI runners have no keychain.

### 8. Governance and bus factor

- **Evidence**: single maintainer. Every merge needs an admin override because branch protection requires a review nobody else can give. The GPG signing key, PyPI account, and repository admin sit with one person. [GOVERNANCE.md](../GOVERNANCE.md) documents the continuity plan.
- **Why it blocks**: 1.0 implies someone will still answer security reports and ship fixes next year. That is a people question more than a code one.
- **Exit criterion**: a second maintainer with merge and release rights, or an explicit statement in the 1.0 notes that this is a single-maintainer project and what that means for response times. OpenSSF Silver also needs this, but Silver itself is not a 1.0 requirement.

### 9. Operational limits are tuned, not characterised

- **Done**: measured and documented in [zerotrust.md](zerotrust.md#size-limits). Verify and append are linear in the audit log (0.5 s and 90 MB at 100k lines, 2.5 s and 450 MB at 500k), project count has no measurable effect on SessionStart, and the event queue is already capped at 2 MB. Only operator events enter the audit log, so the ceiling is out of reach for honest use; a test pins 100k lines.
- **Still open**: a slow or networked home directory is unmeasured. Incremental audit verification stays unbuilt because the numbers do not call for it.
- **Why it blocks**: fail-closed plus unbounded growth is the combination that turns a slow day into an inert plugin.
- **Exit criterion**: documented limits with tests at the edge (log of 100k lines, 500 projects, an event queue at the emergency cap), and the incremental audit verification we deferred, if the numbers say it is needed.

## What 1.0 does not need

- ACP, universal install, and native Windows are post-1.0 and stay trigger-gated in the [roadmap](roadmap.md). 1.0 can say plainly that they are not supported.
- The OpenSSF Silver badge.
- A larger user base for its own sake. Evidence of use is the need, not the count.

## Suggested order

1. **0.11: trust the artifacts (shipped).** Checksums, attestations, SBOM, SHA-pinned Actions, Linux arm64 build, support matrix.
2. **0.12 (shipped): prove the boundaries, make the evidence checkable.** Real-host payload fixtures and a live harness, old-state fixtures, signed receipts and CI-attested test runs, a gate that reads runner output and ignores docs edits, network paths pinned. The Python/Rust key-storage guard is in.
3. **0.13 (shipped): exact evidence.** The gate and receipts verify by the working copy's tree, with a per-turn baseline, work that arrives by pull or merge told apart from the agent's, and a recorded fallback reason; the snapshot is hardened against repository config and runaway git calls.
4. **0.14: harden.** Written self-audit against the threat table, external review request, more runners for the gate, and a hand-labelled sample to check its accuracy. Fuzzing and operational-limit tests are already in.
5. **Soak, then a release candidate.** Run 1.0-rc for several weeks with the feedback channel open; fix what comes in as rc.N.
6. **1.0** when the gaps above are closed or explicitly accepted in the release notes.

None of this is fast. Weeks to months of calendar time is realistic, mostly in the soak and the outside review, not in the code.

## What would change this assessment

Real users reporting real problems would move gap 1 in either direction. A second maintainer closes gap 8 immediately. A change in how Claude Code versions or documents its hook contract would reorder gap 2 to the top.
