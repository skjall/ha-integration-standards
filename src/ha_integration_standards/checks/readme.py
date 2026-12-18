"""The README describes what the project does today, for the people using it.

A README is the first thing someone sees, on GitHub and in HACS. One that says
"not built yet" about a released add-on, or points to an internal design note
instead of saying what the thing does, turns people away from working code.
"""

from __future__ import annotations

import re
from pathlib import Path

# Words that only make sense before something exists, or while it is half done.
PLACEHOLDERS = re.compile(
    r"not built yet|not implemented yet|coming soon|work in progress|"
    r"\bwip\b|\btodo\b|\btbd\b|\bfixme\b|lorem ipsum|^\s*status\s*:",
    re.IGNORECASE | re.MULTILINE,
)
# Design notes and plans are for whoever builds it, not for whoever uses it.
INTERNAL_DOCS = re.compile(
    r"\]\((?:\./)?docs/(?:abstract|plan|design|notes)[^)]*\)", re.I
)
INSTALLATION = re.compile(r"^#{2,4}\s*install", re.IGNORECASE | re.MULTILINE)
# Below this, the text under the title cannot say what the project does.
MIN_INTRO_WORDS = 15


def problems(root: Path, *, addon_docs: Path | None = None) -> list[str]:
    """Return what is wrong with the README in root; empty when nothing is.

    addon_docs is the add-on's DOCS.md, which the README has to point to: the
    add-on store shows that one, GitHub shows the README.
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
    if not INSTALLATION.search(text):
        found.append("README.md has no section on installing it")
    if addon_docs is not None:
        relative = addon_docs.relative_to(root).as_posix()
        if relative not in text:
            found.append(f"README.md does not point to {relative}")
    return found
