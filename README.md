# Faultline
**A crash-test laboratory for AI agent infrastructure.**

Faultline measures whether an agent runtime remains honest about its work when its process or connection fails. It is not a chatbot, model, agent framework, or production scheduler. Think of it as a wind tunnel for unreliable execution.

## What the reference lab does

The lab starts a fresh, disposable pair of SQLite ledgers for each experiment. A controller sends a synthetic task to an independent effect provider. The provider writes an effect (a harmless database row). Faultline interrupts the interaction at a defined boundary, restarts the controller, and independently counts the durable rows and reads the controller's final state. It keeps an ordered event trace. No model, API keys, paid services, real repositories, or production data are necessary.

Two different transports are exercised:
- **Process:** the provider is a real child process. It exits abruptly before or after its database commit.
- **HTTP:** the provider runs on an ephemeral loopback TCP port. It can close a real TCP connection before or after committing, without emitting an HTTP acknowledgement.

A controller can also exit before dispatch or after acknowledgement but before saving completion. An intentionally incorrect acknowledgement tests whether the controller validates the task identity.

## Quick start

Python 3.11+; no runtime dependencies, API keys or paid services. The following instructions use a trusted checkout of this repository (the package is not published on PyPI).

```sh
python -m venv .venv
# POSIX: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-build.txt
python -m pip install --no-build-isolation .
faultline --help
faultline run --transport http --policy blind-retry --fault lost-ack --json report.json
faultline render report.json --output report.md
faultline run --policy keyed-retry --strict
```

The first experiment demonstrates a duplicated synthetic action. The strict keyed control demonstrates the provider's deduplication contract. The JSON is the complete evidence, including ordered events. Markdown contains the scope, counts, observations, findings and the JSON SHA-256; it does not rerun or authenticate the experiment.

Default mode includes intentional negative controls and exits zero when the experiment completes, not when every controller is safe. `--strict` returns 1 for either an unsafe or unresolved selected scenario. An unexpected fixture error raises rather than producing a passing result. Malformed reports and existing output files are rejected by the renderer. Legacy `python -m faultline --policy ...` invocations remain supported.

### Actual runtime probes

- `faultline agentswarm --help`: [trusted local binary and pinned public source](docs/agentswarm-probe.md).
- `faultline sdk --help`: [optional pinned OpenAI Agents SDK environment](docs/openai-agents-checkpoints.md), with a scripted model and synthetic provider.
- `faultline render docs/evidence/agentswarm-public-main.json`: inspect previously recorded protocol evidence without executing a binary.
- `faultline render docs/evidence/openai-agents-checkpoints.json`: inspect recorded SDK replay evidence without installing the SDK.

Core and renderer support Python 3.11+; CI uses Python 3.12. Real AgentSwarm execution was verified on Linux only. The SDK probe runs on Linux in CI; neither is claimed to be end-to-end tested on Windows or macOS. See [release verification](docs/release.md).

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

The checked-in [baseline evidence](docs/baseline-report.json) records 48 experiments over 4 reference policies, 6 scenarios and 2 transports. 26 verified, 8 unresolved, 14 intentionally unsafe. The original 16 reference tests verified these outcomes; the release verification suite also covers the adapters, renderer and installed package. The expected unsafe cases validate the detector; they are not bugs in a third-party agent.

## Roadmap and release gates

1. **M0 (this milestone):** prove the harness can distinguish duplicate effects, uncertain completion and genuine success. Local and network fixtures, machine-readable report, deliberate negative controls.
2. **M1 (first adapter):** pin and build public AgentSwarm, run its existing tests, and probe its public MCP contract using only a fake local OpenCode HTTP/SSE provider. See [the reproducible probe](docs/agentswarm-probe.md) and [measured evidence](docs/evidence/agentswarm-public-main.json). This does not test a real AI model or claim to cover the entire runtime.
3. **M2 (second real-runtime adapter):** drive the actual OpenAI Agents SDK through approval, persisted checkpoint restore, rejection, sequential and concurrent replay, lost/wrong acknowledgements and abrupt worker exits. [Reproduce the 20-case matrix](docs/openai-agents-checkpoints.md). Test application-level idempotency, not a claim of a framework defect. Durable claims, leases and cancellation remain future work.
4. **M3 (release candidate):** installable CLI, three-schema evidence rendering, cross-platform core verification, pinned build tooling, contribution/security policy and reproducible wheel. A tagged release will follow review. Any upstream PR should be small, supported by a failing-before/passing-after test, and scoped to the maintainer's design.

See [architecture and limitations](docs/architecture.md) and [plain-language guide](docs/guide.md).

## License

Apache License 2.0 for the original Faultline work. This repository is an experimental release candidate, not a stable package. Upstream projects retain their own licences and are not included in this repository.
