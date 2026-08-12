from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class Signal:
    kind: str
    value: str
    source: str
    confidence: float = 1.0


@dataclass(slots=True)
class Inventory:
    root: str
    languages: dict[str, int] = field(default_factory=dict)
    frameworks: list[str] = field(default_factory=list)
    manifests: list[str] = field(default_factory=list)
    test_files: list[str] = field(default_factory=list)
    services: list[str] = field(default_factory=list)
    infrastructure: list[str] = field(default_factory=list)
    api_specs: list[str] = field(default_factory=list)
    signals: list[Signal] = field(default_factory=list)
    files_examined: int = 0
    truncated: bool = False


@dataclass(slots=True)
class CheckSpec:
    id: str
    category: str
    title: str
    adapter: str
    command: list[str]
    reason: str
    risk_weight: int
    required_executables: list[str] = field(default_factory=list)
    artifact_globs: list[str] = field(default_factory=list)
    runtime_image: str | None = None
    # Commands may embed host-specific absolute paths (for example the current
    # interpreter). When the check runs inside runtime_image, this portable
    # variant is used instead.
    container_command: list[str] | None = None
    enabled: bool = True
    disabled_reason: str | None = None
    source: str = "discovered"
    working_directory: str = "."


@dataclass(slots=True)
class Finding:
    rule_id: str
    severity: str
    message: str
    path: str | None = None
    line: int | None = None
    evidence_source: str | None = None


@dataclass(slots=True)
class CheckResult:
    check_id: str
    category: str
    status: str
    summary: str
    duration_seconds: float = 0.0
    exit_code: int | None = None
    findings: list[Finding] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    stdout_tail: str = ""
    stderr_tail: str = ""
    root_cause_hint: str | None = None
    next_actions: list[str] = field(default_factory=list)
    confidence: float = 0.0


@dataclass(slots=True)
class BlindSpot:
    category: str
    reason: str
    risk_weight: int
    recommendation: str
    evidence: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TestCandidate:
    source: str
    suggested_test: str
    kind: str
    priority: str
    confidence: float
    evidence: list[str]
    compatible_generators: list[str] = field(default_factory=list)


@dataclass(slots=True)
class RiskSummary:
    score: int
    level: str
    trust_score: int
    failed_weight: int
    blind_spot_weight: int
    explanation: str


@dataclass(slots=True)
class Report:
    schema_version: str
    generated_at: str
    target: str
    inventory: Inventory
    plan: list[CheckSpec]
    results: list[CheckResult]
    blind_spots: list[BlindSpot]
    test_generation_candidates: list[TestCandidate]
    risk: RiskSummary
    execution_policy: dict[str, Any]


def to_dict(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, list):
        return [to_dict(item) for item in value]
    if isinstance(value, dict):
        return {key: to_dict(item) for key, item in value.items()}
    return value


def relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()
