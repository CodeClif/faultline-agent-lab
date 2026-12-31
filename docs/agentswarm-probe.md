# External runtime probe: AgentSwarm/OpenCode

This optional executable probe is separate from Faultline's deterministic M0 reference fixtures. It uses AgentSwarm's **actual** MCP stdio entry point, with a synthetic local OpenCode HTTP/SSE service. No OpenCode instance or model is started, and no paid service, credentials, repository content, or production data is involved. Each scenario gets its own disposable state directory and a loopback TCP service.

## Reproduce

Use a trusted locally built AgentSwarm executable. The declared commit must match the checkout used for compilation; the report also records the executable's SHA-256 for provenance. The first supported baseline is the public main revision 7d393fd54e93f587cb8fa5bb84b89a8997b142fa. Read the upstream dependency manifest and use Rust 1.94.0 or its compatible later toolchain.

```sh
git clone https://github.com/kubedoll-heavy-industries/agentswarm.git
cd agentswarm
git checkout --detach 7d393fd54e93f587cb8fa5bb84b89a8997b142fa
cargo test --locked --workspace --no-fail-fast
cargo build --locked -p agentswarm
# In the Faultline repository:
python3 -m faultline.adapters.agentswarm --binary /absolute/path/to/agentswarm/target/debug/agentswarm --revision 7d393fd54e93f587cb8fa5bb84b89a8997b142fa --json probe.json
```

Pass `--strict` to make a finding or failure to complete a valid control produce exit status 1. The default reports observations and does not hide known failures. A fixture handshake failure raises an error instead of categorising it as a target defect.

## What the six scenarios isolate

- Complete: correct assistant text followed by a terminal idle notification for the matching synthetic worker.
- Partial EOF: text present, no terminal notification.
- Empty EOF: no assistant text or terminal notification.
- Unrelated idle: partial text and an idle notification belonging to a different synthetic session.
- Unicode complete: valid Ghanaian text (ɛ ɔ) and terminal notification in one HTTP chunk.
- Unicode split chunk: the identical valid UTF-8 byte stream, divided between bytes of ɛ using HTTP chunked transfer framing.

The split is deterministic at the HTTP transfer boundary (not a guarantee about how every TCP stack chooses its segment boundaries). The fixture writes valid UTF-8 overall. The probe compares the actual text and status from AgentSwarm to events emitted by the controlled provider. A reported completion without a matching terminal signal, rejection of a valid terminal stream, or corruption of terminal text is recorded separately. These are protocol test observations, not evidence of actual external task execution.

The fixture verifies that exactly one synthetic prompt was delivered, the expected two sessions were created, and the handshake completed. The tests do not exercise the provider's real model, promise durable execution guarantees, or establish how a newer unpublished revision behaves.

Related public issues: [#24](https://github.com/kubedoll-heavy-industries/agentswarm/issues/24) (completion evidence) and [#26](https://github.com/kubedoll-heavy-industries/agentswarm/issues/26) (wait/terminal outcome). The probe is independent evidence for these known reliability themes, not a claim to have invented the broader work. The UTF-8 stream case is a separate parser boundary and should be reviewed for overlap before any contribution.

## Scope limits and follow-up

This adapter is not a general OpenCode emulator; it supports the exact routes needed for this controlled test. The executable receives a minimal environment and a temporary HOME. It is configured not to auto-start OpenCode. Do not pass an untrusted executable, connect a production endpoint, or include real prompts. Network port binding is loopback only; the executable itself is not sandboxed by Faultline.

The proposed upstream route is to share a narrow parser reproduction and fix only after confirming it against the exact public revision and checking for existing work. We will not treat these results as a security report or as proof that the maintainer's current private work is defective.

## Measured evidence (public main, 2026-12-31 UTC)

On Linux x86-64 with Rust/Cargo 1.94.0, the pinned public main workspace passed 203 existing tests, with two ignored and zero failures. The executable successfully built with the committed lockfile. Those results are scoped to that checkout, not to the maintainer's evolving branch or a live deployment.

Faultline executed all six new scenarios against the built binary. The [machine-readable report](evidence/agentswarm-public-main.json) records two acknowledged controls, one honest not-confirmed response and three findings: partial EOF and unrelated-session terminal input led to a human-readable completion message despite a false structured completion flag; a completely valid Unicode stream split inside one character returned an incomplete-UTF-8 decoding error, whereas the unfragmented Unicode control preserved the exact text. The first two observations are close to existing completion-evidence work. We treat the Unicode case as an independent parser regression candidate, scoped to the public revision and requiring upstream review.

The automated Faultline workflow tests the fixture and classification logic; this recorded real-runtime integration was run locally, not inside that workflow.
