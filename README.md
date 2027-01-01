# Faultline
**A crash-test laboratory for AI agent infrastructure.**

Faultline measures whether an agent runtime remains honest about its work when its process or connection fails. It is not a chatbot, model, agent framework, or production scheduler. Think of it as a wind tunnel for unreliable execution.

## What this first milestone does

The lab starts a fresh, disposable pair of SQLite ledgers for each experiment. A controller sends a synthetic task to an independent effect provider. The provider writes an effect (a harmless database row). Faultline interrupts the interaction at a defined boundary, restarts the controller, and independently counts the durable rows and reads the controller's final state. It keeps an ordered event trace. No model, API keys, paid services, real repositories, or production data are necessary.

Two different transports are exercised:
- **Process:** the provider is a real child process. It exits abruptly before or after its database commit.
- **HTTP:** the provider runs on an ephemeral loopback TCP port. It can close a real TCP connection before or after committing, without emitting an HTTP acknowledgement.

A controller can also exit before dispatch or after acknowledgement but before saving completion. An intentionally incorrect acknowledgement tests whether the controller validates the task identity.

## Quick start

The core lab requires Python 3.11+ and has no runtime dependencies. The optional real-runtime checkpoint probe uses a separate pinned Python 3.12 environment.

```sh
python3 -m unittest discover -s tests -v
python3 -m faultline --json report.json
python3 -m faultline --transport http --policy blind-retry --fault lost-ack
python3 -m faultline --transport http --policy keyed-retry --fault lost-ack --strict
```

Default mode includes intentional negative controls and exits zero when the experiment completes, not when every controller is safe. `--strict` returns 1 for either an unsafe or unresolved selected scenario. An unexpected fixture error raises rather than producing a passing result. Artifacts are JSON and may be diffed across repeated runs.

## Why these results matter

| Reference policy | Meaning | Failure after an effect but before confirmation |
|---|---|---|
| Blind retry | repeats an uncertain request | effect occurs twice |
| Conservative | stops when acceptance is uncertain | one effect, unknown outcome requiring reconciliation |
| Keyed retry | repeats with a stable task key that the synthetic provider honours atomically | one effect, validated acknowledgement |
| False success | intentionally broken control claiming completion without a valid acknowledgement | detected as unsafe |

The last control deliberately demonstrates why a green-looking status isn't evidence that work was completed. A report counts **unsafe** when an effect is duplicated or the controller reports completion without independently observed correct effect count and valid acknowledgement evidence. Unknown outcomes with no detected duplicate remain **unresolved**, not successful.

Keyed fixture writes and deduplication share a SQLite transaction. Its guarantee is strictly limited to this synthetic single-effect provider. An external provider must explicitly implement matching idempotency semantics. Faultline does not claim exactly-once execution of arbitrary real agents or side effects.

## Reproducible baseline

The checked-in [baseline evidence](docs/baseline-report.json) records 48 experiments over 4 reference policies, 6 scenarios and 2 transports. 26 verified, 8 unresolved, 14 intentionally unsafe. All 16 unit/integration tests passed in the current Linux environment. The expected unsafe cases validate the detector; they are not bugs in a third-party agent.

## Roadmap and release gates

1. **M0 (this milestone):** prove the harness can distinguish duplicate effects, uncertain completion and genuine success. Local and network fixtures, machine-readable report, deliberate negative controls.
2. **M1 (first adapter):** pin and build public AgentSwarm, run its existing tests, and probe its public MCP contract using only a fake local OpenCode HTTP/SSE provider. See [the reproducible probe](docs/agentswarm-probe.md) and [measured evidence](docs/evidence/agentswarm-public-main.json). This does not test a real AI model or claim to cover the entire runtime.
3. **M2 (second real-runtime adapter):** drive the actual OpenAI Agents SDK through approval, persisted checkpoint restore, rejection, sequential and concurrent replay, lost/wrong acknowledgements and abrupt worker exits. [Reproduce the 20-case matrix](docs/openai-agents-checkpoints.md). Test application-level idempotency, not a claim of a framework defect. Durable claims, leases and cancellation remain future work.
4. **M3:** independent cross-platform verification, contribution/security policy, license review, and reproducible release artifacts. A tagged release will follow review. Any upstream PR should be small, supported by a failing-before/passing-after test, and scoped to the maintainer's design.

See [architecture and limitations](docs/architecture.md) and [plain-language guide](docs/guide.md).

## License

Apache License 2.0 for the original Faultline work. This repository is an early experimental source release, not a stable package. Upstream projects retain their own licences and are not included in this repository.
