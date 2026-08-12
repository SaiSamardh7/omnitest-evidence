# OmniTest Evidence

**Test the repository. Measure the evidence. Expose the unknowns.**

OmniTest Evidence is an open-source, evidence-driven test orchestrator for unfamiliar Git repositories. It detects languages, frameworks, services, infrastructure, and existing tests; selects suitable testing and security tools; executes approved checks in isolation; normalizes results from JUnit, SARIF, and coverage reports; identifies untested areas; and produces risk-weighted reports explaining what passed, what failed, what could not be tested, and how trustworthy each conclusion is.

Most testing tools report their findings. OmniTest also reports the limits of the testing itself.

The integration boundary is intentional: mature tools remain independent, and OmniTest consumes their commands and standard artifacts rather than reimplementing them.

## Project status

OmniTest Evidence is currently a working MVP and architectural foundation. It supports repository discovery, deterministic test planning, explicit execution approval, isolated execution, JUnit and SARIF normalization, test-gap detection, risk scoring, evidence-confidence scoring, JSON reports, Markdown reports, custom adapters, and integrations or integration plans for established testing tools.

It does not claim to prove that a repository is completely correct or fully tested. Its purpose is to collect available evidence, identify failures, and clearly expose missing evidence.

## What works now

- Local directories and shallow-cloned HTTP/SSH Git targets
- Python, Node.js, Go, Rust, Maven and Gradle test discovery, including nested projects
- Framework, OpenAPI, Docker, Compose, Kubernetes and Terraform signals
- Optional Semgrep, Trivy, Schemathesis and Playwright planning
- Owner-defined adapters through `.omnitest.json`
- Copy, in-place and constrained Docker execution modes, with every runtime image pinned by digest
- JUnit XML and SARIF normalization
- Risk score, evidence-confidence score and explicit blind spots
- A GitHub Action that publishes the report to the job summary and can gate on risk
- Evidence-supported test-generation candidates without silently modifying source
- JSON reports for machines and Markdown reports for people

## Install

```bash
pipx install omnitest-evidence
```

`pip install omnitest-evidence` works equally well. Python 3.11+ is the only
requirement — the package declares no dependencies of its own, because a tool
that inspects untrusted repositories should not enlarge the environment it runs
in.

## Quick start

```bash
omnitest inspect /path/to/repository
omnitest plan /path/to/repository
omnitest gaps /path/to/repository
omnitest integrations
omnitest scan /path/to/repository
```

`scan` is non-executing by default. After reviewing `plan`, explicitly authorize commands:

```bash
omnitest scan /path/to/repository \
  --execute --isolation copy \
  --output reports/result.json \
  --markdown reports/result.md
```

For a remote repository:

```bash
omnitest scan https://github.com/OWNER/REPOSITORY.git
```

Remote code is never executed unless `--execute` is supplied. When it is,
isolation defaults to `docker` for remote targets and `copy` for local ones —
`copy` protects the target's files but is not a process or network boundary, and
a cloned URL is unfamiliar code. Pass `--isolation` to override.

Running from a checkout without installing still works: `python3 -m omnitest …`.

## Use it in CI

```yaml
- uses: SaiSamardh7/omnitest-evidence@v0
  with:
    execute: "true"
    fail-on-risk: "60"
```

The action writes the Markdown report to the job summary and exposes
`risk-score` and `trust-score` as step outputs. With `execute` left at its
default it plans only, which runs nothing from the repository under test.

## Execution policies

| Mode | Filesystem behavior | Network/process boundary | Intended use |
|---|---|---|---|
| `copy` | Executes in a temporary copy | Host network and processes | Trusted projects; useful default for development |
| `docker` | Read-only source; writable ephemeral work tree | 2 CPUs, 2 GiB, 256 PIDs, network off by default | Unfamiliar repositories |
| `in-place` | May modify the target | Host network and processes | Trusted CI workspaces only |

Docker mode uses `--network none` unless `--network bridge` is explicitly selected. Images must already be present when networking is disabled. Dependency installation is not performed automatically.

Every runtime image is pinned by manifest digest in [`omnitest/images.py`](omnitest/images.py), so a run executes the same bytes today and next month and a tag owner cannot change what runs inside the sandbox. Two limits are worth stating plainly: pinning fixes the scanner *binary*, not its rule or vulnerability database — under `--network none`, Semgrep and Trivy scan with whatever shipped in the image, so bump those pins on a schedule or use `--network bridge` when currency matters more than isolation. And images supplied by a target's own `.omnitest.json` are outside this project's control; the report lists any that floated under `execution_policy.unpinned_images` rather than refusing to run them.

`copy` mode symlinks `node_modules` into the workspace rather than copying it, and Python checks use the project's own `.venv` interpreter when one exists, so checks run against the dependency set the repository declares. The trade-off is that a check writing inside `node_modules` writes into the real repository; use `--isolation docker`, which mounts the source read-only, when that matters.

Independent checks run concurrently (`--jobs`, default 4). Each `copy`/`docker` check still gets its own workspace, so concurrency cannot cross-contaminate evidence; `in-place` shares one tree and is always run serially regardless of `--jobs`.

Executed commands receive an allowlisted environment (`PATH`, `HOME`, locale, and the common toolchain variables such as `JAVA_HOME`, `CARGO_HOME` and `GOPATH`) in every mode, so host credentials held in environment variables are not handed to repository-controlled code. Pass `--inherit-env` to forward the full host environment when a check genuinely needs it.

No general-purpose sandbox makes hostile builds perfectly safe. Use a disposable VM for adversarial repositories.

## Repository configuration

Add `.omnitest.json` to disable discovered checks or register commands whose outputs are JUnit XML, SARIF or coverage XML:

```json
{
  "disable": ["semgrep"],
  "checks": [
    {
      "id": "contract-tests",
      "title": "Run checkout contract tests",
      "category": "integration",
      "command": ["./scripts/test-contracts"],
      "working_directory": "services/checkout",
      "artifact_globs": ["artifacts/junit/*.xml"],
      "runtime_image": "company/test-runtime@sha256:PINNED_DIGEST",
      "risk_weight": 8,
      "reason": "Checkout is a revenue-critical boundary."
    }
  ]
}
```

The supported categories are `existing-tests`, `static`, `security`, `api`, `e2e`, `accessibility`, `integration`, `mutation`, `performance`, and `generated-tests`.

## Specialist-tool strategy

OmniTest does not copy these projects into one unmaintainable codebase. It delegates to them through adapters and consumes evidence:

| Project | OmniTest role | Current status |
|---|---|---|
| [Agentic QE](https://github.com/proffesor-for-testing/agentic-qe) | Generate tests for ranked candidates | Candidate contract ready; MCP adapter is next |
| [SPECTRA](https://github.com/AutomateThePlanet/Spectra) | Derive tests from requirements and verify grounding | Candidate/requirements contract ready; CLI adapter is next |
| [MegaLinter](https://github.com/oxsecurity/megalinter) | Broad language-aware quality checks | Custom adapter supported; first-class output parser is next |
| [TestSpark](https://github.com/JetBrains-Research/TestSpark) | Java/Kotlin IDE test generation | Recommendation-only because it is IDE/research oriented |
| [EvoMaster](https://github.com/WebFuzzing/evomaster) | Stateful API/RPC generation | Conditional adapter planned; service lifecycle is required |
| [Schemathesis](https://github.com/schemathesis/schemathesis) | OpenAPI/GraphQL property testing | Auto-detected; execution waits for a base URL/startup policy |
| [Playwright](https://github.com/microsoft/playwright) | Browser E2E tests | Auto-detected and executable when installed |
| [Testcontainers](https://github.com/testcontainers) | Real integration dependencies | Detected indirectly from project tests; not itself a runner |
| [Trivy](https://github.com/aquasecurity/trivy) | Vulnerability, secret and IaC scanning | First-class SARIF adapter |
| [Semgrep](https://github.com/semgrep/semgrep) | Static/security analysis | First-class SARIF adapter |
| Mutation tools | Test-strength validation | Reported as a blind spot; stack-specific adapters are next |

The next adapter protocol will allow tool plugins to declare applicability, prerequisites, command construction, artifacts, recovery guidance and generation side effects.

## Evidence and risk model

Every check returns:

```text
status, summary, exit code, duration,
normalized findings, evidence, artifacts,
root-cause hint, next actions, confidence
```

Risk is not code coverage. It combines:

- failed checks, weighted by category;
- unavailable or unexecuted checks;
- applicable dimensions that produced no evidence.

The trust score covers executed evidence only. A clean report with low trust therefore cannot masquerade as proof of correctness.

A check that exits 0 without producing the report it promised is recorded as
`passed-unverified`, not `passed`. A suite whose reporter flag quietly broke and
a suite that genuinely passed produce the same exit code, and only the missing
artifact tells them apart. Checks that never promised an artifact — `go test
./...`, `npm test` — still pass on their exit code, at lower confidence.

## Development

```bash
python3 -m unittest discover -s tests -v
python3 -m pytest -q
python3 -m omnitest scan tests/fixtures/python_sample --execute --core-only
```

See [docs/architecture.md](docs/architecture.md) for the system boundaries and roadmap.
