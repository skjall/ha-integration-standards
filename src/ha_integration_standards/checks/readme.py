"""The README describes what the project does today, for the people using it.

A README is the first thing someone sees, on GitHub and in HACS. One that says
"not built yet" about a released add-on, or points to an internal design note
instead of saying what the thing does, turns people away from working code.
"""

from __future__ import annotations

import re
from pathlib import Path

# Words that only make sense before something exists, or while it is half done.
# Only phrases that mean nothing else: "todo" alone is also a Home Assistant
# platform, and a line starting "Status:" can describe a real state.
PLACEHOLDERS = re.compile(
    r"(?i:not built yet|not implemented yet|coming soon|work in progress|"
    r"lorem ipsum|^\s*status\s*:\s*(?:not|planned|draft|wip)\b)|"
    r"\b(?:TODO|TBD|FIXME|WIP)\b",
    re.MULTILINE,
)
# Design notes and plans are for whoever builds it, not for whoever uses it.
INTERNAL_DOCS = re.compile(
    r"\]\((?:\./)?docs/(?:abstract|plan|design|notes)[^)]*\)", re.I
)
# Below this, the text under the title cannot say what the project does.
MIN_INTRO_WORDS = 15


def has_heading(text: str, heading: str) -> bool:
    """Return whether the README has a section with exactly this heading."""
    pattern = rf"^#{{1,4}}\s*{re.escape(heading)}\s*$"
    return re.search(pattern, text, re.MULTILINE | re.IGNORECASE) is not None


def problems(
    root: Path,
    *,
    installation: str = "Installation",
    addon_docs: Path | None = None,
) -> list[str]:
    """Return what is wrong with the README in root; empty when nothing is.

    installation is the heading of the installation section, as the project's
    settings name it. addon_docs is the add-on's DOCS.md, which the README has
    to point to: the add-on store shows that one, GitHub shows the README.
    """
    path = root / "README.md"
    if not path.exists():
        return ["README.md is missing"]
    # Comments are notes to whoever writes the README; nobody reading it sees
    # them, so they neither count as a description nor as a placeholder.
    text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    found: list[str] = []
    title = re.search(r"^#\s+\S.*$", text, re.MULTILINE)
    if title is None:
        found.append("README.md has no title")
    else:
        intro = text[title.end() :].split("\n#", 1)[0]
        if len(intro.split()) < MIN_INTRO_WORDS:
            found.append(
                "README.md does not say under its title what the project does "
                "for the person using it"
            )
    for match in PLACEHOLDERS.finditer(text):
        found.append(f"README.md reads as unfinished: '{match.group(0).strip()}'")
    for match in INTERNAL_DOCS.finditer(text):
        found.append(
            f"README.md points to an internal note instead of describing: "
            f"{match.group(0)}"
        )
    if not has_heading(text, installation):
        found.append(f"README.md has no section '{installation}'")
    if addon_docs is not None:
        relative = addon_docs.relative_to(root).as_posix()
        if relative not in text:
            found.append(f"README.md does not point to {relative}")
    return found
