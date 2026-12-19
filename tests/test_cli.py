"""The command line, where a repository is not always an integration."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import README

from ha_integration_standards import cli, protect


def write_readme(root: Path) -> None:
    (root / "README.md").write_text(README, encoding="utf-8")


def test_check_works_in_a_repository_without_an_integration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """This package holds no custom_components and still has settings to check."""
    (tmp_path / ".git").mkdir()
    write_readme(tmp_path)
    monkeypatch.chdir(tmp_path)

    assert cli.main(["check"]) == 0

    out = capsys.readouterr().out
    assert "no integration" in out


def test_check_fails_on_a_repository_setting_that_drifted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A branch nothing protects is a failure, not a remark."""
    (tmp_path / ".git").mkdir()
    write_readme(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(protect, "audit", lambda *a, **k: ("no ruleset on main",))

    assert cli.main(["check"]) == 1
    assert "no ruleset on main" in capsys.readouterr().out


def test_check_passes_where_github_cannot_be_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A fork's contributor has no credentials, and no fault either."""
    (tmp_path / ".git").mkdir()
    write_readme(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(protect, "audit", lambda *a, **k: None)

    assert cli.main(["check"]) == 0
    assert "GitHub could not be asked" in capsys.readouterr().out


def _git(root: Path, *args: str) -> None:
    import subprocess

    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def test_check_fails_while_git_tracks_claude_md(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLAUDE.md guides the assistant locally; a repository must not carry it."""
    _git(tmp_path, "init", "-q")
    write_readme(tmp_path)
    (tmp_path / "CLAUDE.md").write_text("# local\n")
    _git(tmp_path, "add", "CLAUDE.md")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(protect, "audit", lambda *a, **k: None)

    assert cli.main(["check"]) == 1
    assert "CLAUDE.md is in the repository" in capsys.readouterr().out


def test_an_untracked_claude_md_is_fine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(tmp_path, "init", "-q")
    write_readme(tmp_path)
    (tmp_path / "CLAUDE.md").write_text("# local\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(protect, "audit", lambda *a, **k: None)

    assert cli.main(["check"]) == 0
    assert "CLAUDE.md: not in the repository." in capsys.readouterr().out
