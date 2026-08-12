from __future__ import annotations

import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def looks_remote(target: str) -> bool:
    return target.startswith(("https://", "http://", "git@", "ssh://")) or target.endswith(".git")


@contextmanager
def resolve_target(target: str) -> Iterator[Path]:
    if not looks_remote(target):
        path = Path(target).expanduser().resolve()
        if not path.is_dir():
            raise ValueError(f"Target is not a directory: {target}")
        yield path
        return
    if shutil.which("git") is None:
        raise ValueError("git is required to inspect a remote repository")
    with tempfile.TemporaryDirectory(prefix="omnitest-clone-") as temp:
        destination = Path(temp) / "repository"
        try:
            process = subprocess.run(
                ["git", "clone", "--depth", "1", "--", target, str(destination)],
                capture_output=True, text=True, timeout=300, check=False,
            )
        except subprocess.TimeoutExpired:
            raise ValueError(f"Timed out after 300s cloning {target}") from None
        if process.returncode != 0:
            raise ValueError(f"Unable to clone target: {process.stderr.strip()}")
        yield destination

