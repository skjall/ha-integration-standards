"""Write, and check, the files this package manages in a project.

The point of a managed file is that a project never maintains it. Taking a
newer release of this package and running `ha-standards sync` is the whole
update procedure; `ha-standards check` (the `ha-sync` hook) fails when one of
them has been edited by hand or has fallen behind.

Nothing outside MANAGED is ever touched. The project's own code, its tests,
its README and its quality_scale.yaml are the project's business.

A managed file is one template for every kind of project. What only one kind
needs sits between `{{#integration}}` ... `{{/integration}}` (or `addon`)
marker lines, which may carry the comment characters of the file they are in.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from . import __version__, config, vendor
from .discovery import Addon, Integration, Project

BOTH = frozenset({Integration.kind, Addon.kind})

# Every managed file, by its path inside managed/ - which is also its path in
# the project - with the kinds of project that get it. The test requirements
# reader exists for the Home Assistant components an integration depends on;
# an add-on depends on none.
MANAGED: dict[str, frozenset[str]] = {
    "docs/ha-integration-standards.md": BOTH,
    "Dockerfile.test": BOTH,
    "mypy.ini": BOTH,
    "scripts/ha_test_requirements.py": frozenset({Integration.kind}),
    ".github/workflows/quality.yml": BOTH,
}


def managed_files(it: Project) -> list[str]:
    """Return the managed files a project of this kind gets."""
    return [name for name, kinds in MANAGED.items() if it.kind in kinds]


# What CLAUDE.md needs so the standards reach the assistant working here.
CLAUDE_IMPORT = "@docs/ha-integration-standards.md"

# The hooks, pointing at the vendored copy. They are local on purpose: a hook
# that cloned this package would put a second server between a commit and its
# verdict, for checks the checkout already carries.
PRECOMMIT_HEADER = """  - repo: local
    hooks:
      # Written by ha-integration-standards {version}; `ha-standards sync`
      # updates them. Run `python3 {vendor}/run.py --help` to see the gates.
"""


@dataclass(frozen=True)
class Hook:
    """One gate, run by pre-commit."""

    gate: str
    name: str
    kinds: frozenset[str] = BOTH
    stage: str = "pre-commit"
    args: str = ""
    comment: str = ""

    def render(self) -> str:
        """Return the hook's entry in .pre-commit-config.yaml."""
        lines = [f"      # {line}" for line in self.comment.splitlines()]
        lines += [
            f"      - id: ha-{self.gate}",
            f"        name: {self.name}",
            f"        entry: python3 {{vendor}}/run.py {self.gate}{self.args}",
            "        language: system",
        ]
        if self.stage != "pre-commit":
            lines.append(f"        stages: [{self.stage}]")
        # The commit message gate is handed the message file; the others look
        # at the whole repository.
        if self.stage != "commit-msg":
            lines += ["        pass_filenames: false", "        always_run: true"]
        return "\n".join(lines) + "\n"


# Every gate a hook runs, with the kinds of project it applies to. Which gates
# run is this package's call, so the block is rewritten whole, never merged.
HOOKS: tuple[Hook, ...] = (
    Hook("verify", "Gates - the vendored copy is the one that was synced"),
    Hook(
        "quality-scale",
        "Quality scale - the code holds what quality_scale.yaml claims",
        kinds=frozenset({Integration.kind}),
    ),
    Hook(
        "release-config", "Release config - the next version can only be the honest one"
    ),
    Hook("types", "Types - mypy --strict, in the test container"),
    Hook("tests", "Tests - in Docker, on the Python the project targets", args=" -q"),
    Hook("coverage", "Coverage - the floors, per module and overall"),
    Hook(
        "commit-message",
        "Commit message - Conventional Commits, in English",
        stage="commit-msg",
    ),
    Hook(
        "settings",
        "Settings - GitHub takes no direct push to the default branch",
        stage="pre-push",
        comment=(
            "Nothing else makes sure 'ha-standards protect' ever ran. Where GitHub\n"
            "cannot be asked - no remote yet, no gh, no rights - it passes."
        ),
    ),
)


def precommit_block(it: Project, version: str = __version__) -> str:
    """Return the hooks a project of this kind runs, as one local repo."""
    hooks = "\n".join(hook.render() for hook in HOOKS if it.kind in hook.kinds)
    return (PRECOMMIT_HEADER + hooks).format(version=version, vendor=vendor.VENDOR)


def first_run(it: Project) -> list[str]:
    """Return the gates to run once, by hand, to see where a project stands.

    What the commit hooks run, and the image build, which no hook runs
    because it takes minutes.
    """
    gates = [
        hook.gate
        for hook in HOOKS
        if it.kind in hook.kinds and hook.stage == "pre-commit"
    ]
    if it.has_image:
        gates.append("build")
    return [f"python3 {vendor.VENDOR}/run.py {gate}" for gate in gates]


# The hook types the gates need installed: the settings gate runs on a push,
# and a hook whose type is not installed never runs at all - silently.
HOOK_TYPES = ("pre-commit", "commit-msg", "pre-push")


# What the image build needs when the project builds its own package. The
# requirements reader installs such a package from `lib/` rather than from
# PyPI, so `lib/` has to be in the build context - and a project without one
# must not end up with a COPY of a directory that is not there, which fails the
# build for that project alone. Hence a whole block rather than a path: it is
# either present or it is nothing at all.
LOCAL_PACKAGES = """

# The package this repository builds itself, so it is installed from here
# rather than from PyPI: the published version is the one before the change
# under test, and during a release it does not exist yet at all.
COPY lib/ /tmp/setup/lib/"""


# What the test image and the workflow install when the add-on lists what it
# needs. Present or nothing at all, like LOCAL_PACKAGES: a COPY of a file that
# is not there fails the build.
REQUIREMENTS_COPY = """
# What the add-on installs, from the very list its own Dockerfile uses.
COPY {path} /tmp/setup/requirements.txt
RUN pip install --no-cache-dir -r /tmp/setup/requirements.txt \\
 && rm /tmp/setup/requirements.txt
"""

# One kind's block, marker lines included. A marker line may carry the comment
# characters of its file (`# {{#addon}}`, `<!-- {{#addon}} -->`).
BLOCK = re.compile(
    r"^[^\n]*\{\{#(\w+)\}\}[^\n]*\n(.*?)^[^\n]*\{\{/\1\}\}[^\n]*\n",
    re.M | re.S,
)


class UnknownPythonError(RuntimeError):
    """Raised when nothing says which Python an add-on runs on."""


@dataclass(frozen=True)
class Placeholders:
    """The few values a managed file may mention about its project."""

    kind: str
    values: dict[str, str]

    def render(self, text: str) -> str:
        """Keep this kind's blocks, drop the others, fill the placeholders."""
        text = BLOCK.sub(
            lambda match: match.group(2) if match.group(1) == self.kind else "",
            text,
        )
        for key, value in self.values.items():
            text = text.replace("{{" + key + "}}", value)
        return text


def placeholders_for(it: Project) -> Placeholders:
    """Read everything a managed file may need out of the project itself."""
    owner, repo = _origin(it.root)
    if match := re.search(r"github\.com/([^/]+)/([^/#?]+)", it.url):
        owner, repo = owner or match.group(1), repo or match.group(2)
    path = it.path.relative_to(it.root).as_posix()
    requirements = (
        it.requirements.relative_to(it.root).as_posix() if it.requirements else ""
    )
    return Placeholders(
        kind=it.kind,
        values={
            "domain": it.identifier,
            "name": it.title,
            "noun": it.noun,
            "owner": owner or "OWNER",
            "repo": repo or it.root.name,
            "path": path,
            "code": it.code.relative_to(it.root).as_posix(),
            "version_file": Path(it.version_file).name,
            "version_file_path": it.version_file,
            "python": _python(it),
            "overall_coverage": f"{config.DEFAULT_OVERALL:g}",
            "local_packages": (
                LOCAL_PACKAGES if _builds_its_own_package(it.root) else ""
            ),
            "requirements_copy": (
                REQUIREMENTS_COPY.format(path=requirements) if requirements else ""
            ),
            "requirements_args": f" -r {requirements}" if requirements else "",
        },
    )


def _python(it: Project) -> str:
    """Return the Python the project is tested on.

    The project's files say it - Home Assistant's requirement for an
    integration, the base image for an add-on - so that is what is read.
    `python` in [tool.ha_standards] is only for an add-on whose base image
    does not tell, a plain Alpine base that installs python3 with apk, say;
    where the image does tell, a different number there is a contradiction.
    """
    stated = config.load(it).python
    if it.python and stated and stated != it.python:
        raise UnknownPythonError(
            f"pyproject.toml says python = {stated!r}, but the {it.noun} runs on "
            f"{it.python}. Remove the setting: what the project builds decides."
        )
    if it.python or stated:
        return str(it.python or stated)
    raise UnknownPythonError(
        f"{it.path.name}/Dockerfile does not say which Python the add-on runs on "
        f"(its base image is {it.base_image or 'not readable'}). Name it in "
        'pyproject.toml: [tool.ha_standards] python = "3.14"'
    )


def _builds_its_own_package(root: Path) -> bool:
    """Whether this project publishes a package of its own from `lib/`."""
    return any((root / "lib").glob("*/pyproject.toml"))


def _origin(root: Path) -> tuple[str, str]:
    """Return the owner and repository from the git remote, if there is one."""
    try:
        url = subprocess.run(
            ["git", "-C", str(root), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "", ""
    if match := re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?$", url):
        return match.group(1), match.group(2)
    return "", ""


def _template(name: str) -> str:
    """One managed file as this release ships it."""
    root = resources.files(__package__) / "managed"
    return (root / name).read_text(encoding="utf-8")


def rendered(it: Project) -> dict[str, str]:
    """Every managed file, as it should look in this project."""
    values = placeholders_for(it)
    files = {name: values.render(_template(name)) for name in managed_files(it)}
    # The gates themselves travel with the project rather than being fetched.
    files.update(vendor.contents())
    return files


def write(it: Project) -> list[str]:
    """Write every managed file. Returns the paths that changed."""
    changed: list[str] = []
    for destination, content in rendered(it).items():
        path = it.root / destination
        if path.exists() and path.read_text(encoding="utf-8") == content:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        if destination.endswith(".py") or destination.endswith(".sh"):
            path.chmod(0o755)
        changed.append(destination)
    return changed


def drift(it: Project) -> dict[str, str]:
    """Return the managed files that are missing or changed by hand."""
    problems: dict[str, str] = {}
    for destination, content in rendered(it).items():
        path = it.root / destination
        if not path.exists():
            problems[destination] = "missing"
        elif path.read_text(encoding="utf-8") != content:
            problems[destination] = "edited by hand, or from an older release"
    return problems


# --- wiring a project up ----------------------------------------------------


MARKER = f"{vendor.VENDOR}/run.py"


def ensure_precommit(it: Project, version: str = __version__) -> str | None:
    """Put the gates into .pre-commit-config.yaml, or refresh them.

    Everything else in the file is left exactly as it is: other hooks, other
    repos, the project's own ordering. The one exception is the list of hook
    types to install, which gains any the gates need and it lacks.
    """
    path = it.root / ".pre-commit-config.yaml"
    block = precommit_block(it, version)

    if not path.exists():
        path.write_text(
            f"default_install_hook_types: [{', '.join(HOOK_TYPES)}]\n"
            "default_stages: [pre-commit]\n\nrepos:\n" + block,
            encoding="utf-8",
        )
        return "created"

    original = path.read_text(encoding="utf-8")
    text = _with_hook_types(original)
    if MARKER in text:
        # Replace the whole block: which gates exist is this package's call,
        # not the project's, and a stale list would silently drop one.
        start = text.index("  - repo: local\n")
        while (
            start > 0
            and MARKER not in text[start : text.find("  - repo: ", start + 10)]
        ):
            start = text.find("  - repo: local\n", start + 1)
            if start == -1:
                return "could not find the block to replace"
        end = text.find("  - repo: ", start + 10)
        end = len(text) if end == -1 else end
        updated = text[:start] + block + text[end:]
        if updated == original:
            return None
        path.write_text(updated, encoding="utf-8")
        return f"gates refreshed for {version}"

    if "repos:" not in text:
        return "no 'repos:' key - add the hooks by hand"
    text = text.replace("repos:\n", "repos:\n" + block, 1)
    path.write_text(text, encoding="utf-8")
    return "hooks added"


def _with_hook_types(text: str) -> str:
    """Make `pre-commit install` install every hook type the gates use.

    The one line outside the block this package touches, because without it
    the push gate is written down and never runs: pre-commit installs only
    the types listed here. A type the project listed itself stays.
    """
    match = re.search(r"^default_install_hook_types:[ \t]*\[([^\]\n]*)\]", text, re.M)
    if match is None:
        if re.search(r"^default_install_hook_types:", text, re.M):
            # A block-style list: rewriting it would mean parsing it.
            return text
        return f"default_install_hook_types: [{', '.join(HOOK_TYPES)}]\n" + text
    listed = [item.strip() for item in match.group(1).split(",") if item.strip()]
    wanted = listed + [kind for kind in HOOK_TYPES if kind not in listed]
    if wanted == listed:
        return text
    line = f"default_install_hook_types: [{', '.join(wanted)}]"
    return text[: match.start()] + line + text[match.end() :]


CLAUDE_FILE = "CLAUDE.md"


def ensure_claude_ignored(root: Path) -> str | None:
    """Keep CLAUDE.md out of git.

    It guides the assistant working on this machine; it is not part of the
    project, and a public repository should not publish it.
    """
    path = root / ".gitignore"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    entries = {line.strip() for line in text.splitlines()}
    if CLAUDE_FILE in entries or f"/{CLAUDE_FILE}" in entries:
        return None
    if text and not text.endswith("\n"):
        text += "\n"
    separator = "\n" if text else ""
    path.write_text(
        f"{text}{separator}# Guidance for the assistant stays local.\n{CLAUDE_FILE}\n",
        encoding="utf-8",
    )
    return "added to .gitignore"


def claude_tracked(root: Path) -> bool:
    """Return whether git tracks CLAUDE.md in this repository."""
    result = subprocess.run(
        ["git", "ls-files", "--error-unmatch", CLAUDE_FILE],
        cwd=root,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def ensure_claude_import(it: Project) -> str | None:
    """Make sure CLAUDE.md pulls in the managed standards document."""
    path = it.root / "CLAUDE.md"
    noun = it.noun
    if not path.exists():
        path.write_text(
            f"# CLAUDE.md\n\nGuidance for Claude Code in this repository.\n\n"
            f"The development ground rules are shared across {noun}s and "
            f"are kept up to date by ha-integration-standards:\n\n"
            f"{CLAUDE_IMPORT}\n\n"
            f"## About this {noun}\n\n"
            f"<!-- What is specific to {it.identifier}: what it does, what it "
            f"talks to, the decisions only this repository has to make. -->\n",
            encoding="utf-8",
        )
        return "created"
    text = path.read_text(encoding="utf-8")
    if CLAUDE_IMPORT in text:
        return None
    path.write_text(
        text.rstrip() + "\n\n## Development standards\n\n" + f"{CLAUDE_IMPORT}\n",
        encoding="utf-8",
    )
    return "import added"


def _settings_keys(it: Project) -> str:
    """Return the keys a project of this kind may write down, commented out."""
    keys = f"# overall_coverage = {config.DEFAULT_OVERALL:g}\n"
    if it.kind == Integration.kind:
        keys += "# unenforceable = []\n# derived_translation_keys = []\n"
    keys += "\n[tool.ha_standards.coverage]\n"
    # The example is a floor the kind starts with, or a real module of this
    # project, written the way the coverage gate reads it.
    example = next(iter(it.default_coverage), "")
    if not example:
        modules = sorted(p for p in it.code.rglob("*.py") if p.name != "__init__.py")
        module = modules[0] if modules else it.code / "module.py"
        example = module.relative_to(it.root).as_posix()
    return keys + f'# "{example}" = 100\n'


def ensure_settings(it: Project) -> str | None:
    """Leave a commented [tool.ha_standards] block if there is none."""
    path = it.root / "pyproject.toml"
    block = (
        "\n[tool.ha_standards]\n"
        "# Defaults apply when a key is absent; write one down only when this\n"
        "# project genuinely differs. See the standards document for what each\n"
        "# key means.\n" + _settings_keys(it)
    )
    if not path.exists():
        path.write_text(block.lstrip(), encoding="utf-8")
        return "created"
    text = path.read_text(encoding="utf-8")
    if "[tool.ha_standards" in text:
        return None
    path.write_text(text.rstrip() + "\n" + block, encoding="utf-8")
    return "settings block added"
