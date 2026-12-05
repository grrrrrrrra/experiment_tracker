"""Сбор контекста запуска: git, версия Python, аргументы командной строки."""

from __future__ import annotations

import platform
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

_GIT_TIMEOUT = 5.0


def _git(args: list[str], cwd: Path | None) -> str | None:
    """Выполняет git-команду. Возвращает None, если git недоступен или команда не удалась."""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def collect_context(cwd: Path | None = None) -> dict[str, Any]:
    """Собирает контекст окружения. Отсутствие git — не ошибка: git-поля будут None."""
    context: dict[str, Any] = {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "hostname": socket.gethostname(),
        "argv": list(sys.argv),
        "cwd": str(cwd or Path.cwd()),
        "git_commit": _git(["rev-parse", "HEAD"], cwd),
        "git_branch": None,
        "git_dirty": None,
        "git_staged_files": [],
    }
    if context["git_commit"] is None:
        return context

    context["git_branch"] = _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd)
    status = _git(["status", "--porcelain"], cwd)
    context["git_dirty"] = None if status is None else bool(status)
    staged = _git(["diff", "--cached", "--name-only"], cwd)
    context["git_staged_files"] = staged.splitlines() if staged else []
    return context
