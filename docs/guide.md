# Explain Faultline to anyone

Imagine an AI assistant is asked to place an order or commit a code change. The service does the work, but the internet cuts out before the assistant receives confirmation. It may try again and perform the action twice, or announce success even though nothing happened.

Faultline simulates that kind of failure safely. It runs an isolated fake service, causes exact failures and checks what actually happened instead of relying on the assistant's word.

**One sentence:** Faultline is an open-source crash-testing tool for AI agents that checks whether they lose, duplicate or falsely report tasks when things go wrong.

**Why it matters:** Agents are moving beyond conversations into actions. Reliability is no longer only about giving correct answers; it includes recovering from failure without duplicating or hiding side effects.

**What we built so far:** A working local test runner, reference agents and verifiable evidence from 48 scenarios. These are synthetic agents, not a test of Claude, Codex or AgentSwarm itself.

**What next:** Connect a real open-source agent runtime to the harness after checking its current code, reproduce a previously untested failure, and contribute a precise fix or test. The first public source milestone is intentionally experimental; a stable release requires real-runtime validation.
