# Release candidate verification

**Candidate:** 0.2.0rc1. Publication, tags and main-branch integration require maintainer approval. The M1 and M2 branches are dependencies of this candidate; review them in order before release. No package-index upload or production service is needed.

## Reproduce locally

Use a clean Python 3.12 virtual environment and install pinned build tools from requirements-build.txt. Core execution has zero third-party runtime dependencies.

```sh
python -m pip install -r requirements-build.txt
python -m unittest discover -s tests -v
python scripts/verify_distribution.py
```

The verifier builds two wheels in separate source directories with the same tools and SOURCE_DATE_EPOCH. It checks byte equality, verifies wheel and source archive contents, creates a fresh virtual environment, installs the wheel offline and exercises the installed console script outside the source checkout. It checks a strict success and deliberate failure, all three existing report schemas and the legacy module entry point. Outputs are placed in ignored dist/ with SHA256SUMS. The **wheel** is checked for byte reproducibility under the same environment; the sdist is checked for contents and hashed, not claimed to be byte-identical across builds or platforms.

GitHub Actions tests the core and installed package on Linux, macOS and Windows, plus the actual SDK probe on Linux in a separate dependency environment. Results must be inspected for the exact candidate commit. Platform labels describe the runner, not a claim about every supported OS or hardware. The AgentSwarm executable probe is still a locally tested, pinned Linux experiment.

## Release gate

- Review M1 then M2 then M3; all proposed changes remain separate from main until approval.
- Exact-head tests and distribution checks on all platforms must pass. Failure to start a job is not a test pass.
- Confirm source distribution includes licences, contributor/security guidance, test fixtures and evidence; no secrets, local databases, virtual environments or third-party binaries.
- Re-run the pinned SDK probe in its separate environment. Record its actual controls and caveats.
- Verify checksums and repeat install in a clean environment before creating a tag or publishing a release.
- Do not claim live provider safety, arbitrary exactly-once execution, real model testing or unsupported platform compatibility.

## Licensing and third-party boundaries

Original Faultline code and evidence are Apache-2.0; packaged licence is included. No upstream AgentSwarm binary or source and no Agents SDK dependency code are distributed in the core wheel or source archive. The optional SDK environment is installed separately under the respective upstream dependency licences. The pinned build tools are not runtime dependencies. A future release bundling external executables or dependencies must assess their licence and notice obligations separately. No upstream affiliation or endorsement is implied.

## Reporting

Open an issue for a reproducible, non-sensitive bug; use private vulnerability reporting if enabled for security findings. See CONTRIBUTING.md and SECURITY.md at repository root.
