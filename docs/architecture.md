# Architecture

## Pipeline

```text
target resolver
  -> repository inventory
  -> applicability/risk planner
  -> policy gate
  -> adapter executors
  -> JUnit/SARIF/coverage normalizers
  -> evidence graph
  -> risk + blind-spot report
```

The planner is deterministic. AI may propose or generate tests only after a concrete gap is observed, and generated tests must be executed by a deterministic runner before they count as evidence.

## Trust boundaries

1. Cloning and inspecting a repository does not grant permission to execute it.
2. `--execute` grants command execution only for the displayed plan.
3. Copy isolation protects the target tree but is not a process or network sandbox.
4. Docker isolation mounts source read-only, limits resources and disables networking by default.
5. Generated code is untrusted until it compiles, executes and produces a normalized artifact.
6. Runtime images are pinned by digest, so the contents of the sandbox are fixed
   at review time rather than at run time.

## Adapter lifecycle

An adapter should eventually implement five operations:

```text
detect(inventory) -> applicability evidence
plan(policy) -> command + prerequisites + expected artifacts
execute(sandbox) -> raw observation
normalize(artifacts) -> findings + evidence
recover(error) -> safe retry or explicit stop condition
```

Adapters must never translate “tool unavailable” into “passed.”

## Roadmap

1. JSON Schema for report and adapter manifests
2. Service lifecycle controller for Compose/Testcontainers
3. Schemathesis and EvoMaster base-URL adapters
4. Agentic QE and SPECTRA generation adapters with patch quarantine
5. MegaLinter, coverage and mutation parsers
6. Change-impact graph and baseline comparison
7. Image signature verification (cosign) and an adapter conformance suite —
   digest pinning landed in `omnitest/images.py`; signatures have not
8. Benchmark corpus containing passing, failing, flaky, unsafe and partially testable repositories

