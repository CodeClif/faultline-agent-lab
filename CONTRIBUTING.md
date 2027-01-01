# Contributing

Faultline welcomes small, reproducible improvements to agent-runtime reliability research. Open an issue describing the hypothesis, exact runtime revision, synthetic fixture, expected observable behaviour and result. Discuss a new adapter or schema before expanding the contract.

1. Create a feature branch; keep each change reviewable and preserve existing evidence.
2. Add a failing-before regression or deliberate negative control. Fixture setup failures must not be counted as a pass.
3. Run the core and distribution checks in docs/release.md. Run only relevant optional runtime probes using trusted binaries and separate pinned environments.
4. Describe tested platforms, command, commit, observed evidence, known limitations and any changed expectations in the pull request.

Use isolated synthetic fixtures only. Never use real credentials, real external actions or unapproved third-party services. New code is contributed under Apache-2.0; identify external material and applicable licences before incorporating it. Do not publish a sensitive vulnerability in a public issue; see SECURITY.md.
