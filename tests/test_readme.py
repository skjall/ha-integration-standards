"""The README describes what is released, for whoever uses it."""

from __future__ import annotations

from pathlib import Path

from ha_integration_standards.checks import readme

GOOD = """# Door Bell

Rings every speaker in the house when someone presses the door bell, and
shows who was there on a page in the sidebar, with the time and a picture.

## Installation

Add the repository to HACS and install it.
"""


def write(root: Path, text: str) -> Path:
    (root / "README.md").write_text(text, encoding="utf-8")
    return root


def test_a_finished_readme_passes(tmp_path: Path) -> None:
    assert readme.problems(write(tmp_path, GOOD)) == []


def test_a_status_line_fails(tmp_path: Path) -> None:
    text = GOOD.replace("## Installation", "Status: not built yet.\n\n## Installation")
    found = readme.problems(write(tmp_path, text))
    assert any("unfinished" in f for f in found)


def test_a_link_to_an_internal_note_fails(tmp_path: Path) -> None:
    text = GOOD + "\nSee [the abstract](docs/abstract.md).\n"
    assert any("internal note" in f for f in readme.problems(write(tmp_path, text)))


def test_a_title_with_nothing_under_it_fails(tmp_path: Path) -> None:
    text = "# Door Bell\n\nRings.\n\n## Installation\n\nHACS.\n"
    assert any(
        "what the project does" in f for f in readme.problems(write(tmp_path, text))
    )


def test_no_installation_section_fails(tmp_path: Path) -> None:
    text = GOOD.split("## Installation")[0]
    assert any(
        "section 'Installation'" in f for f in readme.problems(write(tmp_path, text))
    )


def test_an_addon_readme_points_to_its_docs(tmp_path: Path) -> None:
    docs = tmp_path / "door_bell" / "DOCS.md"
    docs.parent.mkdir()
    docs.write_text("x")
    root = write(tmp_path, GOOD)
    assert any("DOCS.md" in f for f in readme.problems(root, addon_docs=docs))
    write(
        tmp_path,
        GOOD + "\nEverything in detail: [door_bell/DOCS.md](door_bell/DOCS.md).\n",
    )
    assert readme.problems(root, addon_docs=docs) == []


def test_a_real_todo_platform_is_not_a_placeholder(tmp_path: Path) -> None:
    text = GOOD + "\nEach list becomes a todo entity.\n\nStatus: running.\n"
    assert readme.problems(write(tmp_path, text)) == []


def test_a_renamed_installation_heading_is_honoured(tmp_path: Path) -> None:
    text = GOOD.replace("## Installation", "## Getting it")
    assert readme.problems(write(tmp_path, text), installation="Getting it") == []


def test_the_quality_scale_finds_a_readme_section(tmp_path: Path) -> None:
    """The docs-* rules and the README check share one heading rule."""
    from ha_integration_standards import config
    from ha_integration_standards.checks import quality_scale

    report = quality_scale.Report()
    check = quality_scale.readme_section("docs-installation-instructions")
    check(
        type("It", (), {"root": write(tmp_path, GOOD)})(),
        config.Settings(),
        report,
    )
    assert not report.failures
