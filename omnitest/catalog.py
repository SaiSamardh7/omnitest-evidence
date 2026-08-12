from __future__ import annotations

import shutil


INTEGRATIONS = [
    {
        "name": "Agentic QE", "project": "https://github.com/proffesor-for-testing/agentic-qe",
        "role": "AI test generation, coverage gaps and flake analysis", "executables": ["aqe"],
        "mode": "generation-provider", "status": "contract-ready",
        "limitation": "Requires an MCP/coding-agent session; generated patches must be quarantined and verified.",
    },
    {
        "name": "SPECTRA", "project": "https://github.com/AutomateThePlanet/Spectra",
        "role": "Requirements-derived, grounded test generation", "executables": ["spectra"],
        "mode": "generation-provider", "status": "contract-ready",
        "limitation": "Requires product documentation and explicit output/side-effect policy.",
    },
    {
        "name": "MegaLinter", "project": "https://github.com/oxsecurity/megalinter",
        "role": "Broad language-aware lint and quality checks", "executables": ["mega-linter-runner"],
        "mode": "custom-adapter", "status": "configurable",
        "limitation": "First-class normalization is pending; use .omnitest.json today.",
    },
    {
        "name": "TestSpark", "project": "https://github.com/JetBrains-Research/TestSpark",
        "role": "Java/Kotlin test generation", "executables": [],
        "mode": "reference", "status": "reference-only",
        "limitation": "IDE/research workflow rather than a general headless CLI.",
    },
    {
        "name": "EvoMaster", "project": "https://github.com/WebFuzzing/evomaster",
        "role": "Stateful REST/GraphQL/RPC test generation", "executables": ["evomaster"],
        "mode": "api-provider", "status": "conditional",
        "limitation": "Needs a running service, base URL and lifecycle policy.",
    },
    {
        "name": "Schemathesis", "project": "https://github.com/schemathesis/schemathesis",
        "role": "OpenAPI/GraphQL property testing", "executables": ["schemathesis"],
        "mode": "first-class", "status": "conditional",
        "limitation": "Execution needs a schema plus a configured live service/base URL.",
    },
    {
        "name": "Playwright", "project": "https://github.com/microsoft/playwright",
        "role": "Cross-browser end-to-end tests", "executables": ["npx"],
        "mode": "first-class", "status": "implemented",
        "limitation": "The target must define tests and deterministic application startup.",
    },
    {
        "name": "Testcontainers", "project": "https://github.com/testcontainers",
        "role": "Real disposable dependencies for integration tests", "executables": ["docker"],
        "mode": "library", "status": "project-owned",
        "limitation": "A library used by target tests, not a standalone repository test runner.",
    },
    {
        "name": "Trivy", "project": "https://github.com/aquasecurity/trivy",
        "role": "Vulnerabilities, secrets and infrastructure scanning", "executables": ["trivy"],
        "mode": "first-class", "status": "implemented",
        "limitation": "Scanner databases must be available under the selected network policy.",
    },
    {
        "name": "Semgrep", "project": "https://github.com/semgrep/semgrep",
        "role": "Multi-language semantic static analysis", "executables": ["semgrep"],
        "mode": "first-class", "status": "implemented",
        "limitation": "Rules and engine tier determine coverage and false-positive behavior.",
    },
]


def integration_status() -> list[dict]:
    rows = []
    for integration in INTEGRATIONS:
        row = dict(integration)
        row["available_executables"] = {
            executable: shutil.which(executable) is not None for executable in integration["executables"]
        }
        row["available_locally"] = bool(integration["executables"]) and all(row["available_executables"].values())
        rows.append(row)
    return rows

