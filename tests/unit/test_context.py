import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tracker.context import collect_context

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text("1")
    git(tmp_path, "add", "a.txt")
    git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


@needs_git
def test_clean_repository(repo):
    context = collect_context(repo)

    assert len(context["git_commit"]) == 40
    assert context["git_branch"]
    assert context["git_dirty"] is False
    assert context["git_staged_files"] == []


@needs_git
def test_staged_and_dirty_state(repo):
    (repo / "b.txt").write_text("2")
    git(repo, "add", "b.txt")

    context = collect_context(repo)

    assert context["git_dirty"] is True
    assert context["git_staged_files"] == ["b.txt"]


@needs_git
def test_directory_outside_git(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    context = collect_context(tmp_path)

    assert context["git_commit"] is None
    assert context["git_staged_files"] == []


def test_missing_git_binary_is_not_an_error(monkeypatch):
    def no_git(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", no_git)

    context = collect_context()

    assert context["git_commit"] is None
    assert context["argv"] == sys.argv
    assert context["python_version"].count(".") == 2
