from __future__ import annotations

import glob
import os
import shlex
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .discovery import SKIP_DIRS
from .models import CheckResult, CheckSpec
from .normalizers import normalize_artifacts

# Directories that are never worth copying into a per-check workspace. Build
# caches and vendored dependencies dominate copy time on real repositories.
COPY_IGNORE = shutil.ignore_patterns(".omnitest", *sorted(SKIP_DIRS))

TAIL_LIMIT = 8_000

# Discovered commands are repository-controlled code. Handing them the whole
# host environment hands them every credential it holds, so only variables the
# common toolchains genuinely need are forwarded by default.
ENV_ALLOWLIST = frozenset({
    "PATH", "HOME", "LANG", "TERM", "TMPDIR", "TEMP", "TMP", "USER", "LOGNAME",
    "SHELL", "SYSTEMROOT", "COMSPEC", "PATHEXT",
    "JAVA_HOME", "GOPATH", "GOROOT", "GOCACHE", "GOMODCACHE",
    "CARGO_HOME", "RUSTUP_HOME", "VIRTUAL_ENV", "PYENV_ROOT", "CONDA_PREFIX",
    "NODE_PATH", "NVM_DIR", "PNPM_HOME", "GRADLE_USER_HOME", "M2_HOME", "MAVEN_OPTS",
})
ENV_ALLOWED_PREFIXES = ("LC_", "npm_config_")


def _build_env(inherit_environment: bool) -> dict[str, str]:
    if inherit_environment:
        env = os.environ.copy()
    else:
        env = {
            key: value for key, value in os.environ.items()
            if key.upper() in ENV_ALLOWLIST or key.startswith(ENV_ALLOWED_PREFIXES)
        }
    env.update({
        "CI": "true",
        "NO_COLOR": "1",
        "PLAYWRIGHT_JUNIT_OUTPUT_NAME": ".omnitest/artifacts/playwright.xml",
    })
    return env


def execute_plan(
    root: Path,
    plan: list[CheckSpec],
    *,
    allow_execution: bool,
    isolation: str = "copy",
    network: str = "none",
    timeout: int = 600,
    inherit_environment: bool = False,
    jobs: int = 4,
) -> list[CheckResult]:
    if not allow_execution:
        return [_not_executed(check) for check in plan]

    results: list[CheckResult | None] = [None] * len(plan)
    runnable: list[tuple[int, CheckSpec]] = []
    for index, check in enumerate(plan):
        if not check.enabled and not (isolation == "docker" and check.runtime_image):
            results[index] = _disabled(check)
        else:
            runnable.append((index, check))

    def run(item: tuple[int, CheckSpec]) -> tuple[int, CheckResult]:
        index, check = item
        return index, _execute(
            root, check, isolation=isolation, network=network, timeout=timeout,
            inherit_environment=inherit_environment,
        )

    # in-place checks share one working tree, so they must not overlap.
    workers = 1 if isolation == "in-place" else max(1, min(jobs, len(runnable)))
    if workers == 1:
        for item in runnable:
            index, result = run(item)
            results[index] = result
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for index, result in pool.map(run, runnable):
                results[index] = result
    return [result for result in results if result is not None]


def _execute(
    root: Path, check: CheckSpec, *, isolation: str, network: str, timeout: int,
    inherit_environment: bool = False,
) -> CheckResult:
    started = time.monotonic()
    temp: tempfile.TemporaryDirectory[str] | None = None
    work = root
    artifact_search_root: Path | None = None
    try:
        if isolation == "copy":
            temp = tempfile.TemporaryDirectory(prefix="omnitest-")
            work = Path(temp.name) / "repo"
            shutil.copytree(root, work, ignore=COPY_IGNORE)
            _link_dependencies(root, work)
            command = check.command
        elif isolation == "docker":
            if not check.runtime_image:
                return _error(check, "No runtime image is registered for this adapter.", "Use copy isolation or configure runtime_image.")
            if shutil.which("docker") is None:
                return _error(check, "Docker is not installed or not on PATH.", "Install Docker or use --isolation copy.")
            temp = tempfile.TemporaryDirectory(prefix="omnitest-docker-")
            artifact_search_root = Path(temp.name) / "results"
            artifact_search_root.mkdir(parents=True)
            command = _docker_command(root, check, network, artifact_search_root)
            work = root
        elif isolation == "in-place":
            command = check.command
        else:
            return _error(check, f"Unknown isolation mode: {isolation}", "Use copy, docker, or in-place.")

        check_work = work / check.working_directory
        if not check_work.is_dir():
            return _error(check, f"Working directory does not exist: {check.working_directory}", "Correct working_directory in .omnitest.json.")
        if isolation != "docker":
            (check_work / ".omnitest" / "artifacts").mkdir(parents=True, exist_ok=True)
        env = _build_env(inherit_environment)
        run_started = time.time()
        process = subprocess.run(command, cwd=check_work, env=env, capture_output=True, text=True, timeout=timeout, check=False)
        search_root = artifact_search_root or check_work
        artifact_paths = _find_artifacts(search_root, check.artifact_globs, run_started)
        findings, evidence, coverage = normalize_artifacts(artifact_paths)
        clean = process.returncode == 0 and not any(f.severity == "error" for f in findings)
        # A check that declared artifacts and produced none did not run the way
        # the plan described: a swallowed collection error and a green suite both
        # exit 0, and only the missing report distinguishes them. Reporting that
        # as "passed" is the failure this project exists to stop.
        unverified = clean and bool(check.artifact_globs) and not artifact_paths
        status = "passed-unverified" if unverified else "passed" if clean else "failed"
        if unverified:
            summary = (
                f"{check.title} exited 0 but produced none of its expected artifacts "
                f"({', '.join(check.artifact_globs)}); the result is unverified."
            )
        elif clean:
            summary = f"{check.title} passed."
        else:
            summary = f"{check.title} found failures or exited non-zero."
        if coverage is not None:
            summary += f" Line coverage: {coverage:.1f}%."
        return CheckResult(
            check_id=check.id, category=check.category, status=status, summary=summary,
            duration_seconds=round(time.monotonic() - started, 3), exit_code=process.returncode,
            findings=findings, evidence=evidence or [f"Process exit code: {process.returncode}"],
            artifacts=[str(path.relative_to(search_root)) for path in artifact_paths],
            stdout_tail=process.stdout[-TAIL_LIMIT:], stderr_tail=process.stderr[-TAIL_LIMIT:],
            root_cause_hint=_hint(status),
            next_actions=[] if status == "passed" else [f"Reproduce with: {shlex.join(check.command)}"],
            # An exit code alone is weaker evidence than a parsed report, and a
            # missing expected report is weaker still.
            confidence=0.3 if unverified else 0.95 if evidence else 0.75,
        )
    except subprocess.TimeoutExpired as exc:
        return CheckResult(
            check_id=check.id, category=check.category, status="error",
            summary=f"{check.title} exceeded the {timeout}s timeout.",
            duration_seconds=round(time.monotonic() - started, 3),
            stdout_tail=(exc.stdout or "")[-TAIL_LIMIT:] if isinstance(exc.stdout, str) else "",
            stderr_tail=(exc.stderr or "")[-TAIL_LIMIT:] if isinstance(exc.stderr, str) else "",
            root_cause_hint="The test may be hanging, waiting for input, or starting a persistent service.",
            next_actions=["Run the reproduction command with a larger timeout and inspect open handles."], confidence=0.9,
        )
    except OSError as exc:
        return _error(check, str(exc), "Verify the executable and filesystem permissions.")
    finally:
        if temp is not None:
            temp.cleanup()


def _docker_command(root: Path, check: CheckSpec, network: str, results: Path) -> list[str]:
    # check.command may reference host-only absolute paths (such as the running
    # interpreter), which do not exist inside runtime_image.
    shell_command = shlex.join(check.container_command or check.command)
    wrapped = (
        "tar -C /source --exclude=.git --exclude=.omnitest --exclude=node_modules --exclude=target --exclude=.venv -cf - . "
        "| tar -C /work -xf - && "
        f"cd {shlex.quote('/work/' + check.working_directory)} && "
        f"{shell_command}; code=$?; mkdir -p /results/.omnitest/artifacts; "
        "cp -a .omnitest/artifacts/. /results/.omnitest/artifacts/ 2>/dev/null || true; exit $code"
    )
    return [
        "docker", "run", "--rm", "--network", network, "--cpus", "2", "--memory", "2g",
        "--pids-limit", "256", "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=256m",
        "--tmpfs", "/work:rw,nosuid,size=2g", "-v", f"{root.resolve()}:/source:ro",
        "-v", f"{results.resolve()}:/results:rw", "--entrypoint", "sh", "-w", "/work",
        check.runtime_image or "", "-lc", wrapped,
    ]


def _hint(status: str) -> str | None:
    if status == "passed":
        return None
    if status == "passed-unverified":
        return (
            "The command reported success without writing its report. Confirm the reporter "
            "flag is still correct and that nothing upstream exited early."
        )
    return "Inspect the command output and normalized findings."


def _find_artifacts(root: Path, patterns: list[str], newer_than: float) -> list[Path]:
    """Only artifacts this run produced are evidence about this run.

    in-place isolation reuses the repository's own .omnitest/artifacts, so a
    previous run's report would otherwise be read back as a fresh result.
    """
    found: list[Path] = []
    for pattern in patterns:
        for item in glob.glob(str(root / pattern), recursive=True):
            path = Path(item)
            if path.is_file() and path.stat().st_mtime >= newer_than:
                found.append(path)
    return sorted(set(found))


def _link_dependencies(source: Path, work: Path) -> None:
    """Give the copy the dependencies its tests import.

    Without this, `npm test` in the copy fails with "jest: not found" and the
    result is reported as failing tests rather than a missing dependency tree.

    ponytail: linked, not copied — copying node_modules dominates scan time.
    Ceiling: a check that writes inside node_modules writes into the real
    repository. Upgrade path: --isolation docker, which mounts source read-only.
    """
    for directory, subdirectories, _ in os.walk(source):
        if "node_modules" in subdirectories:
            relative = Path(directory).relative_to(source) / "node_modules"
            link = work / relative
            if not link.exists():
                link.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(source / relative, link, target_is_directory=True)
        subdirectories[:] = [d for d in subdirectories if d not in SKIP_DIRS]


def _not_executed(check: CheckSpec) -> CheckResult:
    return CheckResult(
        check_id=check.id, category=check.category, status="not-run",
        summary="Planned but not executed; explicit execution consent was not supplied.",
        evidence=[check.reason], root_cause_hint="Execution is disabled by policy.",
        next_actions=["Re-run with --execute after reviewing the plan."], confidence=1.0,
    )


def _disabled(check: CheckSpec) -> CheckResult:
    return CheckResult(
        check_id=check.id, category=check.category, status="unavailable",
        summary=check.disabled_reason or "Adapter is unavailable.", evidence=[check.reason],
        root_cause_hint=check.disabled_reason, next_actions=["Install or configure the required adapter."], confidence=1.0,
    )


def _error(check: CheckSpec, message: str, action: str) -> CheckResult:
    return CheckResult(
        check_id=check.id, category=check.category, status="error", summary=message,
        root_cause_hint=message, next_actions=[action], confidence=0.9,
    )
