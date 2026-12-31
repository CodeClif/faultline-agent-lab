# AgentSwarm integration reconnaissance (2026-12-31 UTC)

Read-only checkout of https://github.com/kubedoll-heavy-industries/agentswarm:
- main at `7d393fd54e93f587cb8fa5bb84b89a8997b142fa` (2026-08-05).
- feature/q4-roadmap-closeout at `b11259b646a7071b300b4d619cdfd6cf9cce60b0` (2026-06-01).

The public roadmap describes local orchestration across independent coding tools and explicitly acknowledges incomplete network and harness interoperability. It is not appropriate to claim its whole roadmap is shipped.

## Avoid duplicate work
The feature branch already includes harness conformance, timeouts, multi-agent waits, artifact collection, termination, event replay, Codex adapter lifecycle, and basic MCP stdio smoke tests:
- [PR #20](https://github.com/kubedoll-heavy-industries/agentswarm/pull/20): event/policy conformance scaffolding.
- [Issue #28](https://github.com/kubedoll-heavy-industries/agentswarm/issues/28): cross-process durable execution, including reported independent runtime checks.
- [Issue #29](https://github.com/kubedoll-heavy-industries/agentswarm/issues/29): retry identity and deduplication.
- [Issue #30](https://github.com/kubedoll-heavy-industries/agentswarm/issues/30): execution-attributed evidence across restart and rebinding.

At M0 no defect was confirmed; M1 subsequently built the pinned public main and measured controlled protocol behavior. See [the M1 probe](agentswarm-probe.md). The maintainer's issue updates report additional work not identifiable on the inspected public branch tips, so do not mistake a missing public implementation for a bug or an available ticket.

## Recommended next step
Pin the newest reviewable public commit with the relevant implementation. Build and run the existing suite first. Reuse the project's existing fake harness or implement an isolated protocol-compatible fake. Map one single-task scenario across the actual MCP process boundary and record independent side-effect count, immutable execution identity and completion confidence. Check the upstream test/PR overlap again. Keep any new black-box testing capability separable from changes to AgentSwarm itself. Do not open an upstream PR until there is a reproducible improvement that their existing tests don't cover.

Comparative prior art: [Shopify Toxiproxy](https://github.com/Shopify/toxiproxy) simulates network faults; [Temporal durable execution](https://docs.temporal.io/durable-execution) demonstrates mature recovery/replay patterns. Neither needs to be reimplemented simply to build an agent-specific test adapter.
