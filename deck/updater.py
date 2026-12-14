"""Selbst-Update über Git (für Installationen per `git clone` + `pip install -e`)."""

from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class GitStatus:
    ok: bool
    message: str = ""
    branch: str = ""
    commit: str = ""
    behind: int = 0


async def _run(*args: str, cwd: Path = REPO_ROOT, timeout: float = 60) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return 1, "Zeitüberschreitung"
    return proc.returncode or 0, out.decode(errors="replace").strip()


def is_git_install() -> bool:
    return (REPO_ROOT / ".git").exists()


async def local_status() -> GitStatus:
    if not is_git_install():
        return GitStatus(False, "Keine Git-Installation – Update nur per Neuinstallation")
    _, branch = await _run("git", "rev-parse", "--abbrev-ref", "HEAD")
    _, commit = await _run("git", "log", "-1", "--format=%h %cd", "--date=format:%d.%m.%Y %H:%M")
    return GitStatus(True, branch=branch, commit=commit)


async def check() -> GitStatus:
    """Holt den Remote-Stand und zählt, wie viele Commits fehlen."""
    status = await local_status()
    if not status.ok:
        return status
    code, out = await _run("git", "fetch", "--quiet")
    if code:
        return GitStatus(False, f"git fetch fehlgeschlagen: {out}", status.branch, status.commit)
    code, out = await _run("git", "rev-list", "--count", "HEAD..@{u}")
    if code:
        return GitStatus(False, f"Kein Upstream-Branch: {out}", status.branch, status.commit)
    status.behind = int(out or 0)
    status.message = "Aktuell" if status.behind == 0 else f"{status.behind} neue Commits verfügbar"
    return status


async def update() -> tuple[bool, str]:
    """git pull --ff-only; installiert Abhängigkeiten neu, wenn pyproject.toml sich ändert."""
    if not is_git_install():
        return False, "Keine Git-Installation"
    _, before = await _run("git", "rev-parse", "HEAD")
    code, out = await _run("git", "pull", "--ff-only")
    if code:
        return False, f"git pull fehlgeschlagen:\n{out}"
    _, after = await _run("git", "rev-parse", "HEAD")
    if before == after:
        return True, "Bereits aktuell"

    _, changed = await _run("git", "diff", "--name-only", before, after)
    if "pyproject.toml" in changed.splitlines():
        code, out = await _run(
            sys.executable, "-m", "pip", "install", "--quiet", "-e", str(REPO_ROOT), timeout=600
        )
        if code:
            return False, f"Code aktualisiert, aber pip install schlug fehl:\n{out[-500:]}"
    _, log = await _run("git", "log", "--oneline", f"{before}..{after}")
    return True, log
