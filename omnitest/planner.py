from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
from functools import partial
from pathlib import Path

from .models import BlindSpot, CheckSpec, Inventory

RISK_WEIGHTS = {
    "existing-tests": 7, "static": 4, "security": 10, "api": 8,
    "e2e": 7, "accessibility": 6, "integration": 7, "mutation": 6,
    "performance": 5, "generated-tests": 5,
}


def _missing_executables(required: list[str], image: str | None, isolation: str) -> list[str]:
    """Availability depends on where the check will run, not on the host alone.

    Under docker isolation the runtime image supplies the executable, so probing
    the host PATH invents blind spots and inflates the reported risk score.
    """
    if isolation == "docker" and image:
        return []
    return [item for item in required if shutil.which(item) is None]


def _spec(
    check_id: str,
    category: str,
    title: str,
    adapter: str,
    command: list[str],
    reason: str,
    required: list[str],
    artifacts: list[str] | None = None,
    image: str | None = None,
    working_directory: str = ".",
    container_command: list[str] | None = None,
    isolation: str = "copy",
) -> CheckSpec:
    missing = _missing_executables(required, image, isolation)
    return CheckSpec(
        id=check_id,
        category=category,
        title=title,
        adapter=adapter,
        command=command,
        reason=reason,
        risk_weight=RISK_WEIGHTS[category],
        required_executables=required,
        artifact_globs=artifacts or [],
        runtime_image=image,
        container_command=container_command,
        enabled=not missing,
        disabled_reason=f"Required executable(s) not installed: {', '.join(missing)}" if missing else None,
        working_directory=working_directory,
    )


def build_plan(
    inventory: Inventory, root: Path, include_optional: bool = True, isolation: str = "copy",
) -> list[CheckSpec]:
    spec = partial(_spec, isolation=isolation)
    plan: list[CheckSpec] = []
    frameworks = set(inventory.frameworks)
    languages = set(inventory.languages)
    manifests = {Path(item).name for item in inventory.manifests}

    manifest_paths = [Path(item) for item in inventory.manifests]
    if "Python" in languages and inventory.test_files:
        python_projects = [p.parent for p in manifest_paths if p.name == "pyproject.toml"] or [Path(".")]
        for project in _unique_paths(python_projects):
            suffix = _id_suffix(project)
            pytest_args = ["-m", "pytest", "--junitxml=.omnitest/artifacts/pytest.xml"]
            interpreter = _project_interpreter(root / project)
            plan.append(spec(
                f"python-tests{suffix}", "existing-tests", f"Run Python tests ({project})", "pytest",
                [interpreter, *pytest_args],
                "Python source and test files were detected.", [interpreter],
                [".omnitest/artifacts/pytest.xml"], "python:3.12-slim", str(project),
                container_command=["python", *pytest_args],
            ))
    if {"JavaScript", "TypeScript"} & languages:
        for manifest in [p for p in manifest_paths if p.name == "package.json"]:
            project = manifest.parent
            if not _has_node_test_script(root / manifest):
                continue
            manager = "pnpm" if (root / project / "pnpm-lock.yaml").exists() else "yarn" if (root / project / "yarn.lock").exists() else "npm"
            suffix = _id_suffix(project)
            plan.append(spec(
                f"node-tests{suffix}", "existing-tests", f"Run Node.js tests ({project})", "node-package-script",
                [manager, "test"], "A JavaScript package with a test script was detected.", [manager],
                [], "node:22-bookworm-slim", str(project),
            ))
    for manifest in [p for p in manifest_paths if p.name == "go.mod"]:
        project = manifest.parent
        plan.append(spec(f"go-tests{_id_suffix(project)}", "existing-tests", f"Run Go tests ({project})", "go", ["go", "test", "./..."],
                          "A Go module was detected.", ["go"], [], "golang:1.24", str(project)))
    for manifest in [p for p in manifest_paths if p.name == "Cargo.toml"]:
        project = manifest.parent
        plan.append(spec(f"rust-tests{_id_suffix(project)}", "existing-tests", f"Run Rust tests ({project})", "cargo", ["cargo", "test", "--all-targets"],
                          "A Cargo project was detected.", ["cargo"], [], "rust:1.85", str(project)))
    for manifest in [p for p in manifest_paths if p.name == "pom.xml"]:
        project = manifest.parent
        plan.append(spec(f"maven-tests{_id_suffix(project)}", "existing-tests", f"Run Maven tests ({project})", "maven", ["mvn", "test", "-B"],
                          "A Maven project was detected.", ["mvn"], ["**/surefire-reports/*.xml"], "maven:3.9-eclipse-temurin-21", str(project)))
    gradle_projects = [p.parent for p in manifest_paths if p.name in {"build.gradle", "build.gradle.kts"}]
    for project in _unique_paths(gradle_projects):
        executable = "./gradlew" if (root / project / "gradlew").exists() else "gradle"
        required = [] if executable.startswith("./") else [executable]
        plan.append(spec(f"gradle-tests{_id_suffix(project)}", "existing-tests", f"Run Gradle tests ({project})", "gradle", [executable, "test"],
                          "A Gradle project was detected.", required, ["**/test-results/**/*.xml"], "gradle:8-jdk21", str(project)))

    if include_optional:
        if inventory.languages:
            plan.append(spec(
                "semgrep", "static", "Run semantic static analysis", "semgrep",
                ["semgrep", "scan", "--config", "auto", "--sarif", "--output", ".omnitest/artifacts/semgrep.sarif", "."],
                "Source files supported by Semgrep were detected.", ["semgrep"],
                [".omnitest/artifacts/semgrep.sarif"], "semgrep/semgrep:latest",
            ))
        if inventory.manifests or inventory.infrastructure:
            plan.append(spec(
                "trivy", "security", "Scan dependencies, secrets and infrastructure", "trivy",
                ["trivy", "fs", "--scanners", "vuln,secret,misconfig", "--format", "sarif", "--output", ".omnitest/artifacts/trivy.sarif", "."],
                "Dependency or infrastructure manifests were detected.", ["trivy"],
                [".omnitest/artifacts/trivy.sarif"], "aquasec/trivy:latest",
            ))
        if inventory.api_specs:
            spec_path = inventory.api_specs[0]
            plan.append(CheckSpec(
                id="schemathesis", category="api", title="Generate API property tests",
                adapter="schemathesis", command=["schemathesis", "run", spec_path],
                reason="An OpenAPI schema was detected; a base URL is still required for execution.",
                risk_weight=RISK_WEIGHTS["api"], required_executables=["schemathesis"],
                enabled=False, disabled_reason="Configure the API base URL and service startup command.",
                runtime_image="schemathesis/schemathesis:stable",
            ))
        if "Playwright" in frameworks:
            plan.append(spec(
                "playwright", "e2e", "Run browser end-to-end tests", "playwright",
                ["npx", "playwright", "test", "--reporter=junit"],
                "Playwright is declared by the project.", ["npx"],
                [".omnitest/artifacts/playwright.xml"], "mcr.microsoft.com/playwright:latest",
            ))
    return _merge_configured_checks(plan, root, isolation)


def _merge_configured_checks(plan: list[CheckSpec], root: Path, isolation: str = "copy") -> list[CheckSpec]:
    config = root / ".omnitest.json"
    if not config.exists():
        return plan
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return plan
    disabled = set(data.get("disable", []))
    plan = [check for check in plan if check.id not in disabled]
    for raw in data.get("checks", []):
        if not isinstance(raw, dict) or not raw.get("id") or not raw.get("command"):
            continue
        command = raw["command"] if isinstance(raw["command"], list) else shlex.split(raw["command"])
        category = raw.get("category", "existing-tests")
        plan.append(CheckSpec(
            id=raw["id"], category=category, title=raw.get("title", raw["id"]),
            adapter="custom", command=command, reason=raw.get("reason", "Configured by repository owner."),
            risk_weight=int(raw.get("risk_weight", RISK_WEIGHTS.get(category, 5))),
            required_executables=[command[0]], artifact_globs=list(raw.get("artifact_globs", [])),
            runtime_image=raw.get("runtime_image"),
            enabled=not _missing_executables([command[0]], raw.get("runtime_image"), isolation),
            disabled_reason=(
                None if not _missing_executables([command[0]], raw.get("runtime_image"), isolation)
                else f"Required executable not installed: {command[0]}"
            ),
            source=".omnitest.json",
            working_directory=str(raw.get("working_directory", ".")),
        ))
    return plan


def _project_interpreter(project: Path) -> str:
    """Prefer the project's own virtualenv over whichever interpreter runs OmniTest.

    Otherwise the tests import the host's site-packages, so the run reports on a
    dependency set the repository never declared.
    """
    for relative in (Path(".venv") / "bin" / "python", Path(".venv") / "Scripts" / "python.exe"):
        candidate = project / relative
        if candidate.exists():
            return str(candidate)
    return sys.executable


def _unique_paths(paths: list[Path]) -> list[Path]:
    return list(dict.fromkeys(paths))


def _id_suffix(path: Path) -> str:
    if str(path) in {"", "."}:
        return ""
    cleaned = "-".join(part.lower().replace("_", "-") for part in path.parts)
    return f"-{cleaned}"


def _has_node_test_script(path: Path) -> bool:
    try:
        script = json.loads(path.read_text(encoding="utf-8")).get("scripts", {}).get("test", "")
    except (OSError, json.JSONDecodeError, AttributeError):
        return False
    return bool(script and "no test specified" not in str(script).lower())


def identify_blind_spots(inventory: Inventory, plan: list[CheckSpec]) -> list[BlindSpot]:
    categories = {check.category for check in plan if check.enabled}
    frameworks = set(inventory.frameworks)
    spots: list[BlindSpot] = []

    def add(category: str, reason: str, recommendation: str, evidence: list[str] | None = None):
        spots.append(BlindSpot(category, reason, RISK_WEIGHTS[category], recommendation, evidence or []))

    if not inventory.test_files:
        add("existing-tests", "No conventional test files were discovered.",
            "Add unit tests or configure the repository's non-standard test paths in .omnitest.json.")
    if "security" not in categories:
        add("security", "No executable security adapter is available.", "Install Trivy or configure an equivalent SARIF-producing scanner.")
    if inventory.api_specs and "api" not in categories:
        add("api", "An API schema exists, but no executable API test target is configured.",
            "Set a service startup command and base URL for Schemathesis or EvoMaster.", inventory.api_specs)
    if ({"React", "Next.js", "Vue", "Angular"} & frameworks) and "e2e" not in categories:
        add("e2e", "A web UI was detected without an executable browser suite.", "Add Playwright tests and a deterministic application startup command.")
    if ({"React", "Next.js", "Vue", "Angular"} & frameworks) and "axe-core" not in frameworks:
        add("accessibility", "A web UI was detected without accessibility-test evidence.", "Add axe-core checks to Playwright or run a WCAG scanner.")
    if inventory.services and "integration" not in categories:
        add("integration", "Services were detected without integration-test evidence.", "Use Testcontainers or an isolated Compose environment for dependency-backed tests.")
    if inventory.languages and "mutation" not in categories:
        add("mutation", "Passing tests have not been challenged with mutation testing.", "Configure Stryker, mutmut, PIT, or cargo-mutants for the detected stack.")
    if inventory.languages and "performance" not in categories:
        add("performance", "No performance budget or benchmark evidence was discovered.", "Configure k6, Hyperfine, JMH, pytest-benchmark, or a stack-specific benchmark.")
    if not inventory.api_specs and any(name in frameworks for name in {"FastAPI", "Flask", "Django", "Express", "Fastify", "NestJS"}):
        add("api", "A likely API framework was detected but no OpenAPI contract was found.", "Export an OpenAPI schema or configure explicit API contract tests.")
    return spots
