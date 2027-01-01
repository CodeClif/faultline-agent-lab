# M2: OpenAI Agents SDK approval-checkpoint replay

## Research question

Can a successful tool approval be treated as durable evidence that the underlying business action will occur only once, even if two workers restore the same checkpoint or a worker loses its acknowledgement?

**No, not by itself, for the tested integration.** Approval authorises an action; it does not give the external effect provider a durable, globally unique execution guarantee.

This is a controlled experiment about application-level recovery and provider idempotency, not a claim that the SDK contains a vulnerability. Deliberate replay of the same previously authorised SDK snapshot is the harness's test condition. We do not recommend automatically replaying approvals in production or infer guarantees beyond the public APIs exercised by the probe.

## Target and scope

- Package: [OpenAI Agents SDK](https://github.com/openai/openai-agents-python), pinned to `openai-agents==0.30.0`. See the [runner](https://openai.github.io/openai-agents-python/running_agents/) and [custom model interface](https://openai.github.io/openai-agents-python/ref/models/interface/) documentation.
- Real SDK objects: `Agent`, `Runner.run`, `function_tool(needs_approval=True)`, `RunResult.interruptions`, `RunResult.to_state`, `RunState.to_string`, `RunState.from_string`, `RunState.approve`, and `RunState.reject`.
- An explicitly scripted custom model emits one fixed tool call and reports acknowledgement only after inspecting the actual SDK tool output. It never makes a model API request.
- The worker and provider are separate processes/address spaces; the independent runner counts durable rows after all workers stop. The provider has one fixed synthetic endpoint and one fixed logical task, with both plain and atomically keyed write modes.
- Every case starts from fresh scratch state; the first process produces a genuine, pending approval checkpoint, exits, and the probe verifies that the provider has not observed any invocation. In approved scenarios a second process applies a single synthetic approval and saves the approved checkpoint without invoking the tool. Each later worker restores those exact approved bytes; no worker applies another approval. Pending/rejected scenarios use the original checkpoint. Both pre-approval and pre-resume call counts are checked.
- In the concurrent case, a two-party provider barrier proves both requests arrived before either could commit. The committed effect identity is enforced by a SQLite unique index, not by an in-memory flag. Neither worker knows the other exists.
- Tracing is disabled and subprocesses inherit no model API credentials or proxy settings. A Python audit hook refuses non-loopback outbound socket connections and DNS. This hook is an additional tripwire, not a comprehensive OS sandbox. Only trusted, pinned SDK code and the fixed synthetic model are run.

The test fixture never sends emails, performs financial transactions, accesses user files, invokes external tools or makes real model requests. Package installation needs internet access; running the probe only needs local loopback.

## Run locally

The baseline stays dependency-free. The SDK adapter uses an isolated optional environment with pinned versions for the entire dependency set tested on Python 3.12/Linux. The dependency lock is version-pinned, not a hash-locked supply-chain attestation.

```sh
python3.12 -m venv .venv-agents
. .venv-agents/bin/activate
python -m pip install -r requirements-agents.txt
python -m pip check
python -m unittest discover -s tests -p 'test_openai_agents.py' -v
python -m faultline.adapters.openai_agents --json sdk-report.json
cmp docs/evidence/openai-agents-checkpoints.json sdk-report.json

# Negative control: a successful approval replayed twice.
python -m faultline.adapters.openai_agents --mode plain --scenario sequential-replay --strict

# Same SDK checkpoint and adapter; provider deduplicates on stable task identity.
python -m faultline.adapters.openai_agents --mode keyed --strict
```

The negative control intentionally returns non-zero in strict mode. The default exit status says that experiments ran, not that every policy is safe. Fixture or SDK errors abort a run rather than becoming successful cases. The base test suite skips the SDK integration only if the optional pinned package is absent; the additional CI job installs it explicitly.

## Matrix

Two provider modes × ten scenarios = 20 experiments. Each scenario begins with the same genuine approval-boundary flow.

| Scenario | Plain provider | Keyed provider |
|---|---:|---:|
| Resume pending approval without decision | 0 effects, verified | 0 effects, verified |
| Explicitly reject the pending tool | 0 effects, verified | 0 effects, verified |
| Approve exactly once | 1 effect, verified | 1 effect, verified |
| Restore the same approved checkpoint sequentially | **2 effects, unsafe** | 1 effect, verified |
| Restore the same approved checkpoint concurrently | **2 effects, unsafe** | 1 effect, verified |
| Connection fails before effect; replay | 1 effect, verified | 1 effect, verified |
| Effect committed; connection drops before reply | **2 effects, unsafe** | 1 effect, verified |
| Effect committed; reply names the wrong task | **2 effects, unsafe** | 1 effect, verified |
| Worker exits before dispatch; replay | 1 effect, verified | 1 effect, verified |
| Worker exits after receipt before tool returns; replay | **2 effects, unsafe** | 1 effect, verified |

Five deliberately unsafe plain-provider cases, ten verified keyed-provider cases, and five other verified controls. See [machine-readable evidence](evidence/openai-agents-checkpoints.json).

The oracle derives expected receipt behaviour from the fixed provider request and fault, checks that approval was required, reads the SDK's output to detect unsupported success, and independently counts commits. A duplicate is unsafe even if the runtime returns two successful completions. A mismatched or lost acknowledgement is not a valid receipt. An otherwise safe case which does not finish as expected is unresolved. Concurrent traces omit worker ordering from the canonical report only after the attempt-specific checks pass.

## Engineering conclusion

A consuming application needs a durable ownership strategy for approval and task execution. An atomic effect-key contract can prevent duplicate writes in this **single synthetic provider**. It does not prove exactly-once semantics for another service, a workflow spanning multiple side effects, payments, human decisions or arbitrary network failures. Distinguish approval state, effect status and acknowledgement status in integration code. If a provider cannot guarantee idempotency, an uncertain result requires reconciliation, not a blind retry.

Further work: durable checkpoint consumption and claims, lease expiry, revocation, cancellation, multiple logical tasks, trace provenance, and independent process-level measurements. An upstream report would require a demonstrated mismatch with documented SDK guarantees; the current matrix does not establish one.
