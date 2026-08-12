from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .models import BlindSpot, CheckResult, CheckSpec, Inventory, Report, RiskSummary, TestCandidate, to_dict


def build_report(
    target: str,
    inventory: Inventory,
    plan: list[CheckSpec],
    results: list[CheckResult],
    blind_spots: list[BlindSpot],
    candidates: list[TestCandidate],
    execution_policy: dict,
) -> Report:
    risk = calculate_risk(plan, results, blind_spots)
    return Report(
        schema_version="1.0", generated_at=datetime.now(timezone.utc).isoformat(), target=target,
        inventory=inventory, plan=plan, results=results, blind_spots=blind_spots,
        test_generation_candidates=candidates,
        risk=risk, execution_policy=execution_policy,
    )


def calculate_risk(plan: list[CheckSpec], results: list[CheckResult], spots: list[BlindSpot]) -> RiskSummary:
    weights = {check.id: check.risk_weight for check in plan}
    failed = 0.0
    evidenced_weight = 0.0
    confidence_weight = 0.0
    # passed-unverified sits between a pass and an unavailable check: the command
    # ran, so it is evidence, but nothing corroborates the exit code.
    factor = {
        "failed": 1.0, "error": 0.9, "unavailable": 0.65, "passed-unverified": 0.6,
        "not-run": 0.5, "passed": 0.0,
    }
    for result in results:
        weight = weights.get(result.check_id, 5)
        failed += weight * factor.get(result.status, 0.75)
        if result.status in {"passed", "passed-unverified", "failed"}:
            evidenced_weight += weight
            confidence_weight += weight * result.confidence
    blind = sum(spot.risk_weight for spot in spots)
    denominator = max(1.0, sum(weights.values()) + blind)
    score = min(100, round((failed + blind) / denominator * 100))
    trust = round(confidence_weight / evidenced_weight * 100) if evidenced_weight else 0
    level = "low" if score < 25 else "moderate" if score < 50 else "high" if score < 75 else "critical"
    return RiskSummary(
        score=score, level=level, trust_score=trust, failed_weight=round(failed), blind_spot_weight=blind,
        explanation="Risk combines failed/unavailable checks with applicable areas that produced no evidence; trust scores only executed evidence.",
    )


def write_json(report: Report, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_dict(report), indent=2) + "\n", encoding="utf-8")


def markdown(report: Report) -> str:
    lines = [
        "# OmniTest evidence report", "",
        f"- Target: `{report.target}`",
        f"- Risk: **{report.risk.score}/100 ({report.risk.level})**",
        f"- Evidence trust: **{report.risk.trust_score}/100**",
        f"- Generated: {report.generated_at}", "",
        "## What passed", "",
    ]
    passed = [result for result in report.results if result.status == "passed"]
    lines.extend([f"- {r.summary} Evidence: {', '.join(r.evidence) or 'process exit status'}" for r in passed] or ["- Nothing was executed successfully."])
    lines.extend(["", "## What passed without verifiable evidence", ""])
    unverified = [result for result in report.results if result.status == "passed-unverified"]
    lines.extend(
        [f"- **{r.check_id}**: {r.summary} {r.root_cause_hint}" for r in unverified]
        or ["- Every executed check that promised a report produced one."]
    )
    lines.extend(["", "## What failed", ""])
    failed = [result for result in report.results if result.status in {"failed", "error"}]
    lines.extend([f"- **{r.check_id}**: {r.summary}" for r in failed] or ["- No executed check failed."])
    lines.extend(["", "## What was never tested", ""])
    lines.extend([f"- **{s.category}** ({s.risk_weight}/10): {s.reason} {s.recommendation}" for s in report.blind_spots] or ["- No applicable blind spots were identified."])
    lines.extend(["", "## What could not be tested", ""])
    unavailable = [result for result in report.results if result.status in {"unavailable", "not-run"}]
    lines.extend([f"- **{r.check_id}**: {r.summary}" for r in unavailable] or ["- Every planned check was executable."])
    lines.extend(["", "## Why to trust each conclusion", ""])
    for result in report.results:
        evidence = "; ".join(result.evidence) or "No structured artifact; conclusion is based on process behavior."
        lines.append(f"- **{result.check_id}** [{result.status}, confidence {result.confidence:.0%}]: {evidence}")
    lines.extend(["", "## Evidence-supported test generation candidates", ""])
    lines.extend([
        f"- **{item.priority}**: `{item.source}` → `{item.suggested_test}` ({item.kind}, confidence {item.confidence:.0%})"
        for item in report.test_generation_candidates[:20]
    ] or ["- No source-to-test filename gaps were identified."])
    lines.extend(["", "## Repository inventory", ""])
    lines.append(f"- Languages: {', '.join(f'{k} ({v})' for k, v in report.inventory.languages.items()) or 'none detected'}")
    lines.append(f"- Frameworks: {', '.join(report.inventory.frameworks) or 'none detected'}")
    lines.append(f"- Existing test files: {len(report.inventory.test_files)}")
    lines.append(f"- Infrastructure: {', '.join(report.inventory.infrastructure) or 'none detected'}")
    return "\n".join(lines) + "\n"
