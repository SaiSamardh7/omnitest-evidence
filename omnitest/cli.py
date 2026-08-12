from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .discovery import inspect_repository, scan_files
from .executor import execute_plan
from .generation import propose_test_candidates
from .catalog import integration_status
from .models import to_dict
from .images import unpinned
from .planner import build_plan, identify_blind_spots
from .reporting import build_report, markdown, write_json
from .targets import looks_remote, resolve_target

ISOLATION_MODES = ("copy", "docker", "in-place")
ISOLATION_HELP = (
    "Execution isolation; defaults to docker for remote targets and copy for local ones, "
    "because copy is not a process or network boundary and a remote repository is unfamiliar code"
)


def default_isolation(target: str) -> str:
    """Match the default to how much the target is trusted.

    The documented policy has always been "docker for unfamiliar repositories".
    Defaulting a cloned URL to copy left the strongest guarantee behind a flag
    nobody passes, on exactly the targets that need it.
    """
    return "docker" if looks_remote(target) else "copy"


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="omnitest", description="Evidence-driven testing for unfamiliar repositories")
    sub = root.add_subparsers(dest="command", required=True)
    sub.add_parser("integrations", help="Show specialist integration and local availability status")
    for name in ("inspect", "plan", "gaps"):
        command = sub.add_parser(name)
        command.add_argument("target", help="Local directory or Git URL")
        if name == "plan":
            # Availability depends on the isolation mode, so the plan must be
            # asked the same question scan would ask.
            command.add_argument("--isolation", choices=ISOLATION_MODES, default=None, help=ISOLATION_HELP)
    scan = sub.add_parser("scan")
    scan.add_argument("target", help="Local directory or Git URL")
    scan.add_argument("--execute", action="store_true", help="Consent to execute discovered repository commands")
    scan.add_argument("--isolation", choices=ISOLATION_MODES, default=None, help=ISOLATION_HELP)
    scan.add_argument("--network", choices=("none", "bridge"), default="none", help="Docker network policy")
    scan.add_argument("--timeout", type=int, default=600, help="Per-check timeout in seconds")
    scan.add_argument("--output", type=Path, default=Path("omnitest-report.json"))
    scan.add_argument("--markdown", type=Path, default=Path("omnitest-report.md"))
    scan.add_argument("--core-only", action="store_true", help="Do not plan optional specialist tools")
    scan.add_argument(
        "--jobs", type=int, default=4,
        help="Checks to run concurrently; forced to 1 for --isolation in-place, which shares one tree",
    )
    scan.add_argument(
        "--inherit-env", action="store_true",
        help="Forward the full host environment to executed commands, including any credentials it holds",
    )
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "integrations":
        print(json.dumps(integration_status(), indent=2))
        return 0
    isolation = getattr(args, "isolation", None) or default_isolation(args.target)
    try:
        with resolve_target(args.target) as target:
            # One pruned walk serves discovery and candidate generation alike.
            files, _ = scan_files(target.resolve())
            inventory = inspect_repository(target, files=files)
            if args.command == "inspect":
                print(json.dumps(to_dict(inventory), indent=2))
                return 0
            plan = build_plan(
                inventory, target, include_optional=not getattr(args, "core_only", False),
                isolation=isolation,
            )
            spots = identify_blind_spots(inventory, plan)
            candidates = propose_test_candidates(target, inventory, files=files)
            if args.command == "gaps":
                print(json.dumps(to_dict(candidates), indent=2))
                return 0
            if args.command == "plan":
                print(json.dumps({"checks": to_dict(plan), "blind_spots": to_dict(spots)}, indent=2))
                return 0
            results = execute_plan(
                target, plan, allow_execution=args.execute, isolation=isolation,
                network=args.network, timeout=args.timeout, inherit_environment=args.inherit_env,
                jobs=args.jobs,
            )
            report = build_report(
                args.target, inventory, plan, results, spots, candidates,
                {
                    "execution_allowed": args.execute, "isolation": isolation,
                    "network": args.network, "timeout": args.timeout,
                    "environment": "host-inherited" if args.inherit_env else "allowlisted",
                    # Whether this run can be reproduced is part of its evidence.
                    "unpinned_images": unpinned([check.runtime_image for check in plan]),
                },
            )
            write_json(report, args.output)
            args.markdown.parent.mkdir(parents=True, exist_ok=True)
            args.markdown.write_text(markdown(report), encoding="utf-8")
            print(f"Report: {args.output}")
            print(f"Readable report: {args.markdown}")
            print(f"Risk: {report.risk.score}/100 ({report.risk.level}); evidence trust: {report.risk.trust_score}/100")
            return 1 if any(result.status in {"failed", "error"} for result in results) else 0
    except (ValueError, OSError) as exc:
        print(f"omnitest: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
