# Architecture / decision record 001

## Trust boundary
The experiment runner creates a new temporary directory for every case. Controller and effect ledger are separate databases. The synthetic provider accepts one fixed harmless task and cannot contact outside services. Process and HTTP dispatch are bounded by timeouts. There is no general shell execution, arbitrary remote URL, model connection, credential handling, or external fault injection. Reference controllers are purposefully minimal models, not recommended production software.

```
experiment runner
    | start / restart / inspect
    v
controller ── process or loopback HTTP ──> effect provider
    |                                       |
controller.db (claim / state / trace)      provider.db (durable rows)
    └──────────── read-only oracle ──────────┘
                       |
                 JSON evidence
```

The controller durably marks submission before I/O. It cannot know whether a failure occurred before or after the provider committed. The conservative controller retains uncertainty; the keyed controller is safe only under the fixture's transaction contract. Recovery of an unknown state is an explicit policy choice, never silently labelled success.

## Test contract
Every case starts from no database. It launches two actual controller processes, including a second invocation after the first exit, with expected return codes. The process provider exits using `os._exit` at specific barriers. The HTTP provider closes its actual TCP socket without a response. The effects table is read by an independent runner, not trusted from the controller's printed status. The ordered event table supplements the observation. Failure to start a worker or unexpected exit aborts the experiment.

The trace has monotonically increasing per-case sequence numbers and deliberately excludes wall-clock time and temporary file names so it can be diffed deterministically. It is not a tamper-proof audit trail; the synthetic fixtures are trusted, not adversarial. The report is a JSON object with a versioned schema identifier, scope, list of case rows, and a summary. Results are categorical, not a throughput benchmark.

## Limitations of the M0 reference-controller baseline
- The M0 matrix exercises synthetic controllers; it does not test a live LLM, external API, distributed network, or production credentials. The optional [AgentSwarm](agentswarm-probe.md) and [Agents SDK](openai-agents-checkpoints.md) probes separately exercise real runtimes using synthetic providers.
- One synthetic task at a time per scenario; provider is intentionally serial; no concurrent races, persistent third-party idempotency claims, or scheduling fairness yet.
- Abrupt child exit is not a whole-machine power failure, and TCP close is not bandwidth/latency simulation. SQLite settings cannot establish power-loss guarantees on all hardware.
- Crash hooks are fixture-controlled. A real target adapter needs externally observable barriers or supported failure injection and independent evidence.
- Separate state observations are valid here because all workers have stopped, not a general atomic snapshot across arbitrary live services.
- Repeated test runs presently compare categorical traces; recovery duration, memory, CPU and byte budgets will be measured only once a real target is integrated.
- Dry-run/fixture policy explicitly forbids replacing production services. Test only local disposable services with no real side effects.
