from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from .models import Finding


def normalize_artifacts(paths: list[Path]) -> tuple[list[Finding], list[str], float | None]:
    findings: list[Finding] = []
    evidence: list[str] = []
    coverage: float | None = None
    for path in paths:
        suffix = path.suffix.lower()
        if suffix in {".sarif", ".json"}:
            new_findings, new_evidence = _sarif(path)
            findings.extend(new_findings)
            evidence.extend(new_evidence)
        elif suffix == ".xml":
            new_findings, new_evidence, new_coverage = _xml(path)
            findings.extend(new_findings)
            evidence.extend(new_evidence)
            if new_coverage is not None:
                coverage = new_coverage
    return findings, evidence, coverage


def _sarif(path: Path) -> tuple[list[Finding], list[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], [f"Unreadable SARIF artifact: {path.name}"]
    if not isinstance(data, dict) or "runs" not in data:
        # A .json glob match is not automatically SARIF; claiming "0 findings"
        # for an unrelated file would be fabricated evidence.
        return [], [f"Ignored non-SARIF JSON artifact: {path.name}"]
    findings: list[Finding] = []
    total = 0
    for run in data.get("runs", []):
        for result in run.get("results", []):
            total += 1
            location = ((result.get("locations") or [{}])[0].get("physicalLocation") or {})
            artifact = (location.get("artifactLocation") or {}).get("uri")
            line = (location.get("region") or {}).get("startLine")
            findings.append(Finding(
                rule_id=str(result.get("ruleId", "unknown")),
                severity=str(result.get("level", "warning")),
                message=str((result.get("message") or {}).get("text", "Scanner finding")),
                path=artifact, line=line, evidence_source=path.name,
            ))
    return findings, [f"SARIF {path.name}: {total} finding(s)"]


def _xml(path: Path) -> tuple[list[Finding], list[str], float | None]:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return [], [f"Unreadable XML artifact: {path.name}"], None
    if root.tag.endswith("coverage") or "line-rate" in root.attrib:
        try:
            rate = float(root.attrib.get("line-rate", 0.0)) * 100
        except ValueError:
            rate = 0.0
        return [], [f"Coverage {path.name}: {rate:.1f}% line coverage"], rate
    suites = [root] if root.tag.endswith("testsuite") else list(root.iter("testsuite"))
    if not suites:
        return [], [f"Ignored unrecognised XML artifact: {path.name}"], None
    tests = failures = errors = skipped = 0
    findings: list[Finding] = []
    for suite in suites:
        tests += int(suite.attrib.get("tests", 0) or 0)
        failures += int(suite.attrib.get("failures", 0) or 0)
        errors += int(suite.attrib.get("errors", 0) or 0)
        skipped += int(suite.attrib.get("skipped", 0) or 0)
        for case in suite.findall(".//testcase"):
            problem = case.find("failure")
            if problem is None:
                problem = case.find("error")
            if problem is not None:
                findings.append(Finding(
                    rule_id="test-failure", severity="error",
                    message=problem.attrib.get("message") or (problem.text or "Test failed")[:500],
                    path=case.attrib.get("file"), line=_as_int(case.attrib.get("line")), evidence_source=path.name,
                ))
    if tests == 0:
        # A green exit code from a suite that ran nothing is the same false
        # comfort as a missing tool reported as a pass.
        findings.append(Finding(
            rule_id="no-tests-executed", severity="error",
            message="The suite reported zero executed tests, so it is not evidence that anything works.",
            evidence_source=path.name,
        ))
    return findings, [f"JUnit {path.name}: {tests} tests, {failures} failures, {errors} errors, {skipped} skipped"], None


def _as_int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None
