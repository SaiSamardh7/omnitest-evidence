from __future__ import annotations

import re
from pathlib import Path

from .discovery import scan_files
from .models import Inventory, TestCandidate

SOURCE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".kt", ".cs", ".rb", ".php"}
SKIP_PARTS = {"test", "tests", "spec", "specs", "node_modules", "vendor", "target", "dist", "build", ".git"}
HIGH_RISK = re.compile(r"auth|login|permission|payment|billing|crypto|secret|token|session|migration|delete", re.I)
MEDIUM_RISK = re.compile(r"api|controller|route|service|repository|database|worker|queue|parser|validator", re.I)


def propose_test_candidates(
    root: Path, inventory: Inventory, limit: int = 50, files: list[Path] | None = None,
) -> list[TestCandidate]:
    """Propose, but never write, tests when a source-to-test gap is observable."""
    root = root.resolve()
    if files is None:
        files, _ = scan_files(root)
    tested_tokens = {_token(Path(path).stem) for path in inventory.test_files}
    candidates: list[TestCandidate] = []
    for path in files:
        if path.suffix.lower() not in SOURCE_SUFFIXES:
            continue
        rel = path.relative_to(root)
        if any(part.lower() in SKIP_PARTS for part in rel.parts) or _looks_test(path.name):
            continue
        stem = _token(path.stem)
        if not stem or stem in {"init", "index", "main", "mod", "lib"}:
            continue
        if stem in tested_tokens:
            continue
        priority = "high" if HIGH_RISK.search(rel.as_posix()) else "medium" if MEDIUM_RISK.search(rel.as_posix()) else "low"
        confidence = 0.9 if priority == "high" else 0.8 if priority == "medium" else 0.7
        candidates.append(TestCandidate(
            source=rel.as_posix(), suggested_test=_suggested_path(rel), kind=_kind(rel),
            priority=priority, confidence=confidence,
            evidence=["Source file detected.", "No conventional test filename with the same normalized stem was found."],
            compatible_generators=["Agentic QE", "SPECTRA (when requirements exist)", "TestSpark (Java/Kotlin IDE workflow)"],
        ))
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(candidates, key=lambda item: (order[item.priority], item.source))[:limit]


def _token(stem: str) -> str:
    value = re.sub(r"(^test[_-]?|[_-]?(test|tests|spec)$)", "", stem, flags=re.I)
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _looks_test(name: str) -> bool:
    return bool(re.search(r"(^test[_-]|[._-](test|spec)\.)", name, re.I))


def _suggested_path(path: Path) -> str:
    suffix = path.suffix
    if suffix == ".py":
        return (Path("tests") / path.parent / f"test_{path.stem}.py").as_posix()
    if suffix in {".js", ".jsx", ".ts", ".tsx"}:
        return path.with_name(f"{path.stem}.test{suffix}").as_posix()
    if suffix == ".go":
        return path.with_name(f"{path.stem}_test.go").as_posix()
    if suffix == ".rs":
        return (Path("tests") / f"{path.stem}_test.rs").as_posix()
    return (Path("tests") / path.parent / f"{path.stem}Test{suffix}").as_posix()


def _kind(path: Path) -> str:
    text = path.as_posix()
    if HIGH_RISK.search(text):
        return "unit + negative/security"
    if MEDIUM_RISK.search(text):
        return "unit + integration"
    return "unit"

