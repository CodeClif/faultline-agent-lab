# Explain Faultline to anyone

Imagine an AI assistant is asked to place an order or commit a code change. The service does the work, but the internet cuts out before the assistant receives confirmation. It may try again and perform the action twice, or announce success even though nothing happened.

Faultline simulates that kind of failure safely. It runs an isolated fake service, causes exact failures and checks what actually happened instead of relying on the assistant's word.

**One sentence:** Faultline is an open-source crash-testing tool for AI agents that checks whether they lose, duplicate or falsely report tasks when things go wrong.

**Why it matters:** Agents are moving beyond conversations into actions. Reliability is no longer only about giving correct answers; it includes recovering from failure without duplicating or hiding side effects.

**What we built:** A working local test runner and reference agents (48 scenarios), a real AgentSwarm interface probe (six streaming scenarios), and a real OpenAI Agents SDK approval-checkpoint probe (20 scenarios). The models and effect providers are synthetic; the latter two runtimes are genuine.

**A new example:** You approve an agent's action once. It saves its place, does the action, then crashes before remembering that it finished. Two workers might later start from the same approved checkpoint. Faultline verifies whether that produces one durable effect or two. Our experiment shows why approval alone does not prevent duplicates: the external action needs a stable identity with an atomic deduplication contract.

**What next:** Test ownership of saved work, cancellation and lease expiry, rather than adding a dashboard that merely makes unverified outcomes look convincing. The source remains experimental; a stable release requires broader verification.
