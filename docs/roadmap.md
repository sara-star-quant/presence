# Roadmap

Things `presence` is **not** doing today, but where we have a written decision and a target shape. Each item below has (or will have) a tracking GitHub issue with the same title; comments and design discussion live there.

The bar to add an item here is: someone asked, the maintainer thought about it, decided "not now," and wrote down both the reason and the realistic shape of the eventual work. Items disappear from this list when they ship or when we conclude they will not ship.

## Road to v1.0

**Status**: far from it. 0.x continues (now at 0.21, then a release candidate) until the gaps in [v1-readiness.md](v1-readiness.md) are closed or explicitly accepted. 1.0 is a stability promise, not a milestone counter.

The code-level pieces are in place: the contract is frozen and enforced by `tests/test_contract.py` ([contract.md](contract.md)), the Zero-Trust gates fail closed, coverage gates at 80%, and each threat names a pinning test. What is missing is mostly outside the code: real-world validation, a host compatibility matrix, platform and artifact coverage, upgrade-path tests, an external security look, and a second maintainer. See [v1-readiness.md](v1-readiness.md) for the evidence and exit criteria per gap.

## Evidence that outlives the session

**Status**: first steps shipped in 0.12: opt-in signed receipts, CI-attested test runs, and the gate replay ([receipts.md](receipts.md), experimental). 0.13 added exact verification by tree. The rest is sequenced below; none of it is promised for a version.

**The gap**: presence's evidence lives in a directory the agent itself can write, and it is only visible while presence is installed. That is enough to nudge an agent, not enough to hand to a reviewer, a CI job or an auditor.

**In order of dependency**:

1. **Signed receipts (shipped, opt-in).** SSH-signed, verified against signers the verifier pins. A CI job now re-runs the required checks and attests the result for the tree, checked with `verify-evidence`; what is left is a CI step that reruns only the tests a receipt names.
2. **A witnessed audit head (shipped in 0.20, key pin and lookup in 0.21, opt-in).** The chain head goes to a Rekor v1 transparency log, where the agent cannot rewrite it (`witness enable`, `witness verify`; see [security.md](security.md)). Network is off under zerotrust, so it stays off there. Open: Rekor v2 support (start when Rekor v1 gets a sunset date or the public v2 instance takes an entry type we can use), key rotation past 10,000 entries per key, a signed-checkpoint check for self-hosted logs without a pinned id, and terms for the public instance.
3. **A written format and test vectors.** The receipt and audit line formats as a spec with language-neutral vectors, checked by Python and Rust the way key storage already is. A standalone verifier crate comes after this and only if someone wants to embed it; a hash chain alone has many equivalents, a chain with a witness does not. Formal checking (a model checker or Kani on a small verifier) fits here and nowhere else in the product.
4. **Receipt consumers.** A CI step and a pull request check that run `verify-receipt`. This is what makes the format useful to someone who does not run presence.
5. **Test evidence from runner output (shipped).** When a pipe or `||` hides the exit code, the runner's own summary line decides (pytest, cargo, go, jest, vitest). More runners and a build-output reader are open.
6. **Link edits to tests (superseded).** A pass is now evidence for a tree, and a receipt names the exact tree it covered, so most of what this meant is done. Which tests ran against which files stays open and is low priority.
7. **Wider observation (shipped).** The gate and receipts look at the working copy's tree, so edits through a shell, MCP tools, subagents and checkouts count. Open: ignored files, and repositories too big to hash within the budget.
8. **Measured gate accuracy (tool shipped, no rate yet).** `bench/gate_replay.py` replays session transcripts with pre-set definitions. On one maintainer's history there are too few resolved code turns to report a false "done" rate, so none is claimed. A local ledger keeps turns past transcript cleanup and a blind labelling flow checks the outcome proxy against a human; the labelled sample is the next input. presence collects nothing: each developer runs the replay on their own history and publishes what they choose.
9. **The live host in CI.** Each Claude Code version is tested only when someone re-runs the live suite; only 2.1.325 and 2.1.327 (payloads) and 2.1.329 (live suite) are covered.

**Decision criterion**: build 4 only when someone outside the project asks for receipts they can check; until then 1 to 3 are the work, because they decide whether the claim holds at all.

**What we will not do**: ship a receipt format that looks authoritative while unsigned, or call anything "tamper-proof" while the agent can write the log.

## Native Windows support without WSL2

**Status**: WSL2 is the supported Windows path; native deferred until demand.

**What works today**: WSL2 path is supported; the bash wrappers run unchanged inside WSL2 Ubuntu. README and llms.txt document this.

**What is blocked native on Windows**:
- `hooks/scripts/*.sh` are bash; cmd/PowerShell cannot run them.
- `fcntl.flock` (in `lib/_common.py:_flock`) does not exist on Windows.
- POSIX `0o700` / `0o600` perms do not translate; `_ensure_dir` in `lib/_common.py` would need a Windows code path.
- Claude Code's hook contract on Windows is its own set of unknowns.

**Three options, in increasing scope**:

1. **WSL2-only support** (~1 day, already shipped in v0.3.3 docs). Zero code change. Probably what 80% of Windows devs already use for Claude Code.
2. **Pure-Python wrappers** (~2 weeks). Rewrite `hooks/scripts/*.sh` as Python entry points with shebang `#!/usr/bin/env python3`. Replace bash version-probe with cached Python. Replace `fcntl.flock` with `portalocker` (one optional dep) or msvcrt-aware abstraction. Cross-platform out of the box. Loses the cheap-bash startup shortcut from v0.3.0 but eliminates the bash dependency entirely.
3. **PowerShell parallel** (~1 week). Keep bash for nix, add `.ps1` siblings. Splits the codebase. Least appealing.

**Recommended decision**: stay on option 1 until a real Windows user files an issue requesting native. Then revisit, prefer option 2 (pure-Python) over option 3 (split codebase).

## Agent Client Protocol (ACP) for Zed and other ACP-aware tools

**Status**: distinct from MCP; tracked separately for a future minor once a real Zed-side use case shows up.

**Today**: v0.4.1 ships an MCP server (any MCP client can read presence's living model + telemetry). v0.4.2 ships the AGENTS.md adapter (cross-tool file refresh). Both are "give me context" mechanisms. ACP (Zed's protocol) is "control the agent's chat session": distinct mechanism, distinct verbs.

**Proposal**: `lib/acp_server.py` implementing the Agent Client Protocol so Zed's chat panel can be driven by presence (e.g., proactive nudges from the calibrated-confidence Stop hook delivered as Zed chat messages). Probably routes through the same `lib/cli.py` pattern as the MCP server.

**Why deferred**: ACP is Zed-specific in practice. Building support without a Zed user testing the round-trip is guess-work. The MCP server (v0.4.1) already serves Zed's reading needs since Zed has MCP support; ACP is the writing/control side, which is a different project.

**Decision criterion**: ship when (a) we have a documented Zed user who wants the chat-control flow specifically, or (b) a second tool adopts ACP and the multi-host story changes shape.

## Universal install: paths beyond Claude Code-only

**Status**: deferred; presence is a Claude Code plugin with read-only projections. No path to native install in another tool is scheduled.

**Today**: presence's active behavior (outcome telemetry on commit, revert detection at Stop, calibrated-confidence gate, event digest, integrity check) fires on Claude Code lifecycle hooks (`SessionStart`, `UserPromptSubmit`, `PostToolUse`, `Stop`, `PreToolUse`, `SessionEnd`). The cross-tool surfaces shipped in v0.4.1 + v0.4.2 are read-only: the MCP server lets clients pull presence's living model + telemetry over JSON-RPC stdio; the AGENTS.md adapter pushes the SessionStart context into a file other tools read. Neither lets presence observe a non-Claude-Code session and react to its events.

**Why this is hard**: no other AI coding tool currently exposes a hook contract comparable to Claude Code's. Cursor has `.cursorrules` (file-based rules) but no lifecycle hooks. Codex CLI has commands but not session events. Gemini CLI has extensions but not the granular pre/post tool-use surface. Continue and Claude Desktop are MCP clients only. GitHub Copilot has Chat Participants in VS Code (closer to a hook) but not bidirectional session control. So "make presence work in Cursor" is not a packaging problem; it is a "what events fire" problem.

**Three paths to actual universality, in increasing scope**:

1. **Daemon mode** (~6-8 weeks, large rewrite). Run a long-lived background process that watches git activity (poll or fsnotify on `.git/HEAD`), the working tree (file changes), and project state (`model.md`, `audit.jsonl`). Replace the current hook-fired Python entry points with daemon-side observers. Works everywhere a daemon can run; tool-agnostic.
   - **Loss**: precision. The current architecture knows "Claude wrote this commit" because PostToolUse fires after Bash. A daemon sees the commit but cannot tell whether the human, the AI, or another tool authored it; the outcome telemetry's value drops sharply.
   - **Loss**: the calibrated-confidence gate. That gate fires on Claude Code's `Stop` event (end of an AI turn). A daemon has no analogue; a polled "did tests pass since the last commit" check is a strict downgrade.
   - **Cost**: separate process to manage (start/stop, crash recovery, log rotation, pid-file conventions). New attack surface under zerotrust (the daemon would need its own integrity story).

2. **Per-tool plugins** (~2-4 weeks per tool, N codebases to maintain). Author native plugins for each tool that exposes a plugin / extension surface. Cursor: no public plugin API as of verified docs (April 2026); `.cursorrules` is the closest, file-based. Codex CLI: no plugin system. Gemini CLI: extensions framework, but lifecycle granularity is coarser than Claude Code's. VS Code Copilot Chat: Chat Participants are closer to a hook but per-participant, not session-wide.
   - **Loss**: every tool has a different event model. "Outcome telemetry" means something different in each. The shared vocabulary the current presence assumes (session start, user prompt, tool use, stop) maps cleanly to Claude Code only.
   - **Cost**: linear with the number of tools. Each plugin is its own bug surface, its own release cadence, its own integrity story.

3. **Editor-level extension** (VS Code / JetBrains, ~3-4 weeks for one editor). Ship as a VS Code extension that observes editor events: `vscode.workspace.onDidChangeTextDocument`, `vscode.tasks.onDidEndTask`, `chat.participants.*` for AI-assistant chat events. Tool-agnostic at the editor level: any AI assistant running in the same editor would be observable.
   - **Loss**: the editor sees all edits the same way. A file change might come from the human typing, an AI assistant, or a formatter. The current architecture's value comes from knowing which is which; the editor cannot reliably distinguish them. `chat.participants.*` is per-participant and only covers AIs that register as a chat participant (Copilot Chat does; others may not).
   - **Cost**: editor-specific. JetBrains and VS Code have different APIs; each needs its own port. Doesn't help anyone running an AI tool outside an editor (Codex CLI, Gemini CLI standalone).

**Why all three are deferred**: none of the three give back what we have today. Daemon mode loses the AI/human distinction. Per-tool plugins fragment the codebase across dissimilar event models. Editor extensions cannot see the AI/human boundary either. The cross-tool projection surfaces (MCP + AGENTS.md) deliver 80% of the cross-tool value at near-zero cost while keeping the precise behavioral layer that runs only inside Claude Code.

**Decision criterion**: ship one of these three paths when (a) a non-Claude-Code AI tool ships a public hook contract with comparable lifecycle granularity (then a per-tool plugin is the right path), OR (b) a documented user with a real cross-tool need quantifies the value of partial coverage (then daemon mode becomes worth the rewrite), OR (c) the cross-tool projection surfaces (MCP, AGENTS.md, eventually ACP) prove insufficient for a specific user workflow and that workflow is described in writing.

**What we will NOT do as a workaround**:
- "Auto-detect Cursor" or any other heuristic that pretends to be a hook layer. Either the host fires events presence subscribes to, or it does not.
- Ship a half-rewrite that runs daemon-side telemetry without the calibrated-confidence gate. The four pillars (living model, telemetry, event digest, calibrated confidence) are co-designed; degraded versions get returned by users as "but X doesn't work" issues.
- Frame any of the existing read-only projections as "install presence on Cursor". A Cursor user does not install presence; a Claude Code user installs presence and a Cursor user reads its projection.

