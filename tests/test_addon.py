"""An add-on is held to the same gates, wherever its own files differ."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from ha_integration_standards import cli, runner, sync
from ha_integration_standards.checks import coverage, release_config
from ha_integration_standards.discovery import (
    Addon,
    NoProjectError,
    SeveralProjectsError,
    find_project,
)


def _dockerfile(addon: Path, text: str) -> None:
    (addon / "acme_kettle" / "Dockerfile").write_text(text)


# --- finding it ---------------------------------------------------------------


def test_the_addon_is_found_from_anywhere_inside_it(addon: Path) -> None:
    it = find_project(addon / "acme_kettle" / "app" / "acme_kettle")

    assert isinstance(it, Addon)
    assert it.root == addon
    assert it.identifier == "acme_kettle"
    assert it.title == "Acme Kettle"
    assert it.version == "0.1.0"
    assert it.version_file == "acme_kettle/config.yaml"
    assert it.arch == ("aarch64", "amd64")


def test_its_code_is_app_when_there_is_one(addon: Path) -> None:
    assert find_project(addon).code == addon / "acme_kettle" / "app"


def test_without_app_its_code_is_the_addon_directory(addon: Path) -> None:
    for path in sorted((addon / "acme_kettle" / "app").rglob("*"), reverse=True):
        path.unlink() if path.is_file() else path.rmdir()
    (addon / "acme_kettle" / "app").rmdir()

    assert find_project(addon).code == addon / "acme_kettle"


def test_the_python_is_read_from_the_last_stage_and_its_arg(addon: Path) -> None:
    """The frontend stage is node; what users run is the final FROM."""
    it = find_project(addon)

    assert it.base_image == "ghcr.io/home-assistant/base-python:3.14-alpine3.22"
    assert it.python == "3.14"


def test_a_plain_from_line_names_the_python_too(addon: Path) -> None:
    _dockerfile(addon, "FROM python:3.13-slim\n")

    assert find_project(addon).python == "3.13"


def test_a_deprecated_build_yaml_is_still_read(addon: Path) -> None:
    """The Supervisor reads it, with a warning, so it still decides."""
    (addon / "acme_kettle" / "Dockerfile").unlink()
    (addon / "acme_kettle" / "build.yaml").write_text(
        "build_from:\n"
        "  amd64: ghcr.io/home-assistant/amd64-base-python:3.14-alpine3.22\n"
    )

    assert find_project(addon).python == "3.14"


def test_a_base_image_without_python_in_it_names_none(addon: Path) -> None:
    _dockerfile(addon, "FROM ghcr.io/home-assistant/base:3.24\n")

    assert find_project(addon).python is None


def test_two_addons_in_one_repository_are_refused(addon: Path) -> None:
    second = addon / "acme_toaster"
    second.mkdir()
    (second / "config.yaml").write_text("slug: acme_toaster\n")

    with pytest.raises(SeveralProjectsError, match="more than one add-on"):
        find_project(addon)


def test_a_repository_file_without_an_addon_is_no_project(tmp_path: Path) -> None:
    (tmp_path / "repository.yaml").write_text("name: Empty\n")

    with pytest.raises(NoProjectError):
        find_project(tmp_path)


# --- the managed files --------------------------------------------------------


def test_sync_writes_and_check_agrees(addon: Path) -> None:
    assert cli.main(["sync", str(addon)]) == 0
    assert cli.main(["check", str(addon)]) == 0


def test_an_addon_gets_no_integration_only_file(addon: Path) -> None:
    """The requirements reader serves Home Assistant components; an add-on has none."""
    cli.main(["sync", str(addon)])

    assert not (addon / "scripts" / "ha_test_requirements.py").exists()
    assert (addon / "Dockerfile.test").exists()


def test_the_document_holds_only_what_applies_to_an_addon(addon: Path) -> None:
    cli.main(["sync", str(addon)])
    document = (addon / "docs" / "ha-integration-standards.md").read_text()

    assert document.startswith("# Home Assistant add-on standards\n")
    assert "{{" not in document
    assert "quality_scale.yaml" not in document
    assert "Probatio" not in document
    assert "acme_kettle/Dockerfile" in document
    assert "**3.14**" in document


def test_every_managed_file_is_free_of_markers_and_placeholders(addon: Path) -> None:
    files = sync.rendered(find_project(addon))
    for name in sync.managed_files(find_project(addon)):
        assert "{{" not in files[name], name


def test_the_test_image_runs_the_addons_python_and_requirements(addon: Path) -> None:
    cli.main(["sync", str(addon)])
    dockerfile = (addon / "Dockerfile.test").read_text()

    assert "FROM python:3.14\n" in dockerfile
    assert "COPY acme_kettle/requirements.txt" in dockerfile
    assert "custom_components" not in dockerfile


def test_an_addon_without_requirements_copies_none(addon: Path) -> None:
    """A COPY of a file that is not there would fail the build."""
    (addon / "acme_kettle" / "requirements.txt").unlink()
    cli.main(["sync", str(addon)])

    assert "requirements.txt" not in (addon / "Dockerfile.test").read_text().replace(
        "requirements-test.txt", ""
    )
    workflow = (addon / ".github" / "workflows" / "quality.yml").read_text()
    assert "acme_kettle/requirements.txt" not in workflow


def test_the_workflow_builds_and_lints_the_addon(addon: Path) -> None:
    cli.main(["sync", str(addon)])
    workflow = (addon / ".github" / "workflows" / "quality.yml").read_text()

    assert "run.py build" in workflow
    assert 'path: "./acme_kettle"' in workflow
    assert "mypy --config-file mypy.ini acme_kettle/app" in workflow
    assert "hassfest" not in workflow
    assert "quality-scale" not in workflow


def test_an_unknown_python_stops_sync_and_names_the_setting(
    addon: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _dockerfile(addon, "FROM ghcr.io/home-assistant/base:3.24\n")

    with pytest.raises(SystemExit):
        cli.main(["sync", str(addon)])

    assert 'python = "3.14"' in capsys.readouterr().err
    assert not (addon / "Dockerfile.test").exists()


def test_the_setting_names_the_python_a_base_image_does_not(addon: Path) -> None:
    _dockerfile(addon, "FROM ghcr.io/home-assistant/base:3.24\n")
    (addon / "pyproject.toml").write_text('[tool.ha_standards]\npython = "3.13"\n')

    cli.main(["sync", str(addon)])

    assert "FROM python:3.13\n" in (addon / "Dockerfile.test").read_text()


# --- adopting it --------------------------------------------------------------


def test_adopt_wires_the_addon_gates_only(addon: Path) -> None:
    assert cli.main(["adopt", str(addon)]) == 0
    hooks = (addon / ".pre-commit-config.yaml").read_text()

    for gate in ("ha-verify", "ha-release-config", "ha-types", "ha-tests"):
        assert f"id: {gate}" in hooks
    assert "ha-coverage" in hooks
    assert "ha-settings" in hooks
    assert "quality-scale" not in hooks
    assert "pre-push" in hooks


def test_adopt_leaves_the_addon_alone(addon: Path) -> None:
    before = {
        path: path.read_bytes()
        for path in (addon / "acme_kettle").rglob("*")
        if path.is_file()
    }
    cli.main(["adopt", str(addon)])
    after = {
        path: path.read_bytes()
        for path in (addon / "acme_kettle").rglob("*")
        if path.is_file()
    }

    assert before == after


def test_adopt_speaks_of_an_addon(addon: Path) -> None:
    cli.main(["adopt", str(addon)])

    claude = (addon / "CLAUDE.md").read_text()
    assert "About this add-on" in claude
    assert "@docs/ha-integration-standards.md" in claude
    assert "config_flow" not in (addon / "pyproject.toml").read_text()


def test_adopt_is_idempotent(addon: Path) -> None:
    cli.main(["adopt", str(addon)])
    config = (addon / ".pre-commit-config.yaml").read_text()
    cli.main(["adopt", str(addon)])

    assert (addon / ".pre-commit-config.yaml").read_text() == config


def test_adopt_changes_nothing_when_the_python_is_unknown(addon: Path) -> None:
    _dockerfile(addon, "FROM ghcr.io/home-assistant/base:3.24\n")

    with pytest.raises(SystemExit):
        cli.main(["adopt", str(addon)])

    assert not (addon / ".pre-commit-config.yaml").exists()
    assert not (addon / "CLAUDE.md").exists()


# --- the gates ----------------------------------------------------------------


def test_release_config_reads_the_version_from_config_yaml(addon: Path) -> None:
    (addon / "release-please-config.json").write_text(
        json.dumps(
            {"initial-version": "0.1.0", "packages": {".": {"release-type": "simple"}}}
        )
    )

    [problem] = release_config.problems(find_project(addon))

    assert "bump-minor-pre-major" in problem
    assert "0.1.0" in problem


def test_release_config_passes_an_honest_addon(addon: Path) -> None:
    (addon / "release-please-config.json").write_text(
        json.dumps(
            {
                "bump-minor-pre-major": True,
                "initial-version": "0.1.0",
                "packages": {".": {}},
            }
        )
    )

    assert release_config.main([str(addon)]) == 0


def _report(addon: Path, files: dict[str, float], total: float) -> None:
    report = addon / ".artefakte" / "coverage.json"
    report.parent.mkdir()
    report.write_text(
        json.dumps(
            {
                "files": {
                    name: {"summary": {"percent_covered": pct}, "missing_lines": []}
                    for name, pct in files.items()
                },
                "totals": {"percent_covered": total},
            }
        )
    )


def test_coverage_needs_no_config_flow_from_an_addon(
    addon: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _report(addon, {"acme_kettle/app/acme_kettle/__init__.py": 100.0}, 100.0)

    assert coverage.main([str(addon)]) == 0
    assert "config_flow" not in capsys.readouterr().out


def test_coverage_holds_an_addon_to_the_overall_floor(addon: Path) -> None:
    _report(addon, {"acme_kettle/app/acme_kettle/__init__.py": 80.0}, 80.0)

    assert coverage.main([str(addon)]) == 1


def test_a_floor_names_a_module_from_the_repository_root(addon: Path) -> None:
    (addon / "pyproject.toml").write_text(
        "[tool.ha_standards.coverage]\n"
        '"acme_kettle/app/acme_kettle/__init__.py" = 100\n'
    )
    _report(addon, {"acme_kettle/app/acme_kettle/__init__.py": 90.0}, 96.0)

    assert coverage.main([str(addon)]) == 1


# --- the container and the image ----------------------------------------------


def test_tests_measure_the_addons_code(
    addon: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands: list[list[str]] = []
    monkeypatch.chdir(addon)
    monkeypatch.setattr(runner, "_ensure_image", lambda it: "acme-kettle-test")
    monkeypatch.setattr(
        runner, "_run", lambda it, image, command, **k: commands.append(command) or 0
    )

    assert runner.tests([]) == 0
    assert "--cov=acme_kettle/app" in commands[0]


def test_types_check_the_addons_code(
    addon: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands: list[list[str]] = []
    monkeypatch.chdir(addon)
    monkeypatch.setattr(runner, "_ensure_image", lambda it: "acme-kettle-test")
    monkeypatch.setattr(
        runner, "_run", lambda it, image, command, **k: commands.append(command) or 0
    )

    assert runner.types([]) == 0
    assert commands[0][-1].endswith("acme_kettle/app")


def test_the_image_is_built_for_every_architecture(
    addon: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No BUILD_FROM is passed: the Supervisor no longer passes one either."""
    builds: list[list[str]] = []
    monkeypatch.chdir(addon)
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda cmd, **k: (
            builds.append(cmd) or subprocess.CompletedProcess(args=cmd, returncode=0)
        ),
    )

    assert runner.build([]) == 0
    assert [cmd[cmd.index("--platform") + 1] for cmd in builds] == [
        "linux/arm64",
        "linux/amd64",
    ]
    assert not any("BUILD_FROM" in " ".join(cmd) for cmd in builds)


def test_a_failed_architecture_fails_the_build(
    addon: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """And says what a missing emulation looks like, which reads like a bug."""
    monkeypatch.chdir(addon)
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda cmd, **k: subprocess.CompletedProcess(args=cmd, returncode=1),
    )

    assert runner.build([]) == 1
    out = capsys.readouterr().out
    assert "does not build for aarch64" in out
    assert "exec format error" in out


def test_an_integration_has_no_image_to_build(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(project)

    assert runner.build([]) == 1


def test_an_integration_document_holds_no_addon_text(project: Path) -> None:
    cli.main(["sync", str(project)])
    document = (project / "docs" / "ha-integration-standards.md").read_text()

    assert document.startswith("# Home Assistant integration standards\n")
    assert "add-on" not in document
    assert "config.yaml" not in document


# --- starting one -------------------------------------------------------------


def test_new_starts_an_addon_that_holds_its_own_gates(tmp_path: Path) -> None:
    target = tmp_path / "acme"

    assert cli.main(["new", str(target), "--slug", "acme_kettle", "--owner", "x"]) == 0

    it = find_project(target)
    assert isinstance(it, Addon)
    assert it.python == "3.14"
    assert (target / "acme_kettle" / "app" / "acme_kettle" / "__main__.py").exists()
    assert not (target / "custom_components").exists()
    assert release_config.main([str(target)]) == 0
    # Not ready to publish until it says what it does.
    assert cli.main(["check", str(target)]) == 1
    readme = target / "README.md"
    readme.write_text(
        readme.read_text(encoding="utf-8").replace(
            "A Home Assistant add-on.",
            "Boils water from Home Assistant at the times you set, and tells you "
            "when the kettle is empty before it would run dry.",
        ),
        encoding="utf-8",
    )
    assert cli.main(["check", str(target)]) == 0


def test_new_fills_every_placeholder_and_block(tmp_path: Path) -> None:
    target = tmp_path / "acme"
    cli.main(["new", str(target), "--slug", "acme_kettle", "--owner", "x"])

    for path in target.rglob("*"):
        assert "{{" not in path.name, path
        if path.is_file() and "_ha_standards" not in path.parts:
            text = path.read_text(encoding="utf-8")
            # Docker's and GitHub's own template syntax stays.
            for marker in ("{{.Names}}", "${{"):
                text = text.replace(marker, "")
            assert "{{" not in text, path


def test_new_needs_a_domain_or_a_slug(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        cli.main(["new", str(tmp_path / "acme"), "--owner", "x"])


def test_a_stated_python_that_contradicts_the_image_stops_sync(
    addon: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The image is what is built; a second number can only go stale."""
    (addon / "pyproject.toml").write_text('[tool.ha_standards]\npython = "3.13"\n')

    with pytest.raises(SystemExit):
        cli.main(["sync", str(addon)])

    assert "Remove the setting" in capsys.readouterr().err
    assert not (addon / "Dockerfile.test").exists()


def test_the_first_run_is_what_the_hooks_run_and_the_build(addon: Path) -> None:
    commands = sync.first_run(find_project(addon))

    assert [command.rsplit(" ", 1)[-1] for command in commands] == [
        "verify",
        "release-config",
        "types",
        "tests",
        "coverage",
        "build",
    ]
