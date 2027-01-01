# Security

Faultline is an experimental local test lab, not an agent isolation boundary or production security product. Do not point it at production endpoints or real accounts. Never use secrets, sensitive data, or real side effects as fixtures.

For a potential security vulnerability, use the repository's private vulnerability reporting facility if enabled. If unavailable, do not disclose exploitable details in a public issue; request a private maintainer contact without including technical details. Include the tested revision, impact and a minimal synthetic reproduction.

## Scope and environments

The core runner owns a temporary local data directory and loopback fixture. The optional AgentSwarm adapter executes a caller-supplied binary: only use a verified local build, as the runner is not an operating-system sandbox. The SDK probe uses a scripted model and process-local network guard, not a production security boundary. Treat externally supplied JSON reports as untrusted evidence; the renderer validates the structure and count consistency and never executes a command from a report.

This is an experimental project with no production support or response-time guarantee. Keep dependency and runtime provenance in bug reports, and do not include access tokens, actual user prompts or personal data.
