from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path

from .models import Inventory, Signal, relative

SKIP_DIRS = {
    ".git", ".hg", ".svn", ".idea", ".next", ".nuxt", ".tox", ".venv",
    "build", "coverage", "dist", "node_modules", "target", "vendor",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
}
LANGUAGES = {
    ".py": "Python", ".pyi": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".go": "Go", ".rs": "Rust",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".cs": "C#",
    ".rb": "Ruby", ".php": "PHP", ".swift": "Swift", ".dart": "Dart",
    ".c": "C", ".h": "C/C++", ".cc": "C/C++", ".cpp": "C/C++",
    ".sh": "Shell", ".tf": "Terraform", ".sql": "SQL",
}
MANIFESTS = {
    "package.json", "pyproject.toml", "requirements.txt", "poetry.lock", "uv.lock",
    "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts",
    "gradlew", "Gemfile", "composer.json", "Package.swift", "pubspec.yaml",
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml",
    "compose.yaml", "Makefile", "justfile", ".gitlab-ci.yml",
}
TEST_PATTERNS = (
    re.compile(r"(^|/)(tests?|specs?)(/|$)", re.I),
    re.compile(r"(^|/)(test_|.*[._-](test|spec)\.)", re.I),
)


def is_skipped(path: Path, root: Path) -> bool:
    """Skip decisions must consider the path *below* the root only.

    Testing ``path.parts`` includes the directories above the repository, so a
    repository stored under any directory named ``build``/``dist``/``target``
    would otherwise be skipped in its entirety.
    """
    try:
        relative_parts = path.relative_to(root).parts
    except ValueError:
        return True
    return any(part in SKIP_DIRS for part in relative_parts)


def scan_files(root: Path, max_files: int = 50_000) -> tuple[list[Path], bool]:
    """Walk the repository once, pruning ignored directories as we descend.

    ``rglob`` cannot prune: it descends into ``node_modules`` and ``.git`` in
    full and only then discards the results, which dominates the runtime on
    real repositories. Callers share the single result rather than re-walking.

    Returns the files found and whether the walk hit ``max_files``.
    """
    files: list[Path] = []
    for directory, subdirectories, filenames in os.walk(root):
        subdirectories[:] = sorted(d for d in subdirectories if d not in SKIP_DIRS)
        base = Path(directory)
        for name in sorted(filenames):
            if len(files) >= max_files:
                return files, True
            files.append(base / name)
    return files, False


def _read_text(path: Path, limit: int = 250_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def inspect_repository(root: Path, max_files: int = 50_000, files: list[Path] | None = None) -> Inventory:
    root = root.resolve()
    inventory = Inventory(root=str(root))
    language_counts: Counter[str] = Counter()
    if files is None:
        files, truncated = scan_files(root, max_files)
    else:
        truncated = len(files) >= max_files
    inventory.files_examined = len(files)
    inventory.truncated = truncated

    for path in files:
        rel = relative(path, root)
        if path.suffix.lower() in LANGUAGES:
            language_counts[LANGUAGES[path.suffix.lower()]] += 1
        if path.name in MANIFESTS or path.name.startswith("Dockerfile."):
            inventory.manifests.append(rel)
        if path.suffix.lower() in LANGUAGES and any(pattern.search(rel) for pattern in TEST_PATTERNS):
            inventory.test_files.append(rel)
        lowered = path.name.lower()
        if lowered in {"openapi.json", "openapi.yaml", "openapi.yml", "swagger.json", "swagger.yaml", "swagger.yml"}:
            inventory.api_specs.append(rel)
        if path.suffix in {".yaml", ".yml"}:
            text = _read_text(path, 50_000)
            if re.search(r"(?m)^\s*openapi:\s*[23]", text):
                inventory.api_specs.append(rel)
            if re.search(r"(?m)^\s*kind:\s*(Deployment|StatefulSet|DaemonSet|Service)\s*$", text):
                inventory.infrastructure.append("Kubernetes")

    inventory.languages = dict(language_counts.most_common())
    names = {Path(item).name for item in inventory.manifests}
    if any(name.startswith("Dockerfile") for name in names):
        inventory.infrastructure.append("Docker")
    if names & {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}:
        inventory.infrastructure.append("Docker Compose")
        _inspect_compose(root, inventory, files)
    if language_counts.get("Terraform"):
        inventory.infrastructure.append("Terraform")

    _inspect_package_json(root, inventory, files)
    _inspect_python(root, inventory)
    _inspect_other_frameworks(root, inventory, names)
    inventory.frameworks = sorted(set(inventory.frameworks))
    inventory.infrastructure = sorted(set(inventory.infrastructure))
    inventory.api_specs = sorted(set(inventory.api_specs))
    inventory.test_files.sort()
    inventory.manifests.sort()
    return inventory


def _inspect_package_json(root: Path, inventory: Inventory, files: list[Path]) -> None:
    for manifest in files:
        if manifest.name != "package.json":
            continue
        try:
            data = json.loads(_read_text(manifest))
        except (json.JSONDecodeError, OSError):
            continue
        deps = set(data.get("dependencies", {})) | set(data.get("devDependencies", {}))
        mapping = {
            "react": "React", "next": "Next.js", "vue": "Vue", "@angular/core": "Angular",
            "express": "Express", "fastify": "Fastify", "nestjs": "NestJS",
            "jest": "Jest", "vitest": "Vitest", "@playwright/test": "Playwright",
            "cypress": "Cypress", "mocha": "Mocha", "axe-core": "axe-core",
        }
        for dep, framework in mapping.items():
            if dep in deps:
                inventory.frameworks.append(framework)
                inventory.signals.append(Signal("framework", framework, relative(manifest, root)))
        scripts = data.get("scripts", {})
        if isinstance(scripts, dict) and "test" in scripts:
            inventory.signals.append(Signal("test-command", str(scripts["test"]), relative(manifest, root)))


def _inspect_python(root: Path, inventory: Inventory) -> None:
    manifests = [root / "pyproject.toml", root / "requirements.txt"]
    text = "\n".join(_read_text(path) for path in manifests if path.exists()).lower()
    mapping = {
        "pytest": "pytest", "django": "Django", "fastapi": "FastAPI",
        "flask": "Flask", "hypothesis": "Hypothesis", "tox": "tox",
    }
    for marker, framework in mapping.items():
        if marker in text:
            inventory.frameworks.append(framework)
            source = next((relative(p, root) for p in manifests if p.exists()), "source scan")
            inventory.signals.append(Signal("framework", framework, source, 0.9))


def _inspect_other_frameworks(root: Path, inventory: Inventory, names: set[str]) -> None:
    mapping = {
        "go.mod": "Go modules", "Cargo.toml": "Cargo", "pom.xml": "Maven",
        "build.gradle": "Gradle", "build.gradle.kts": "Gradle", "Gemfile": "Bundler",
        "composer.json": "Composer", "Package.swift": "SwiftPM", "pubspec.yaml": "Flutter/Dart",
    }
    for filename, framework in mapping.items():
        if filename in names:
            inventory.frameworks.append(framework)
            inventory.signals.append(Signal("build-system", framework, filename))


def _inspect_compose(root: Path, inventory: Inventory, files: list[Path]) -> None:
    """Extract top-level Compose service names without requiring a YAML dependency."""
    compose_names = {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}
    for path in files:
        if path.name not in compose_names:
            continue
        in_services = False
        service_indent = 0
        for line in _read_text(path).splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            indent = len(line) - len(line.lstrip())
            if re.match(r"^services:\s*(#.*)?$", line):
                in_services = True
                service_indent = indent
                continue
            if in_services and indent <= service_indent:
                in_services = False
            match = re.match(r"^\s+([A-Za-z0-9_.-]+):\s*(#.*)?$", line) if in_services else None
            if match and indent > service_indent:
                inventory.services.append(match.group(1))
        inventory.signals.append(Signal("service-definition", "Docker Compose", relative(path, root)))
    inventory.services = sorted(set(inventory.services))
