"""ha-standards: adopt, sync, check, protect, and start a new project."""

from __future__ import annotations

import argparse
import contextlib
import shutil
import sys
from collections.abc import Callable
from importlib import resources
from pathlib import Path

from . import __version__, config, protect, sync
from .checks import readme
from .discovery import Addon, Integration, NoProjectError, Project, find_project


def _project(where: str | None) -> Project:
    try:
        return find_project(Path(where) if where else Path.cwd())
    except NoProjectError as err:
        print(f"  {err}", file=sys.stderr)
        raise SystemExit(1) from err


def _rendering[T](step: str, action: Callable[[], T]) -> T:
    """Run a step that renders the managed files, and say why it cannot."""
    try:
        return action()
    except sync.UnknownPythonError as err:
        print(f"  {step}: {err}", file=sys.stderr)
        raise SystemExit(1) from err


def cmd_sync(args: argparse.Namespace) -> int:
    """Write the managed files as this release ships them."""
    it = _project(args.path)
    changed = _rendering("sync", lambda: sync.write(it))
    if sync.ensure_claude_ignored(it.root):
        changed.append(".gitignore")
    if changed:
        for path in changed:
            print(f"  updated  {path}")
    else:
        print("  managed files already match this release.")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    """Fail when a managed file, or the repository itself, has drifted."""
    failed = False

    # A repository without a project has no managed files and still has
    # workflows and a default branch. This package checks itself that way.
    project = None
    try:
        it = find_project(Path(args.path) if args.path else Path.cwd())
    except NoProjectError:
        root = _repository_root(args.path)
        print("Managed files: none, this repository holds no integration or add-on.")
    else:
        project = it
        root = it.root
        problems = _rendering("check", lambda: sync.drift(it))
        if problems:
            failed = True
            print("Managed files have drifted from ha-integration-standards\n")
            for path, reason in sorted(problems.items()):
                print(f"  FAIL  {path}: {reason}")
            print("\nRun 'ha-standards sync' to bring them back.\n")
        else:
            print(
                f"Managed files: in step with ha-integration-standards {__version__}."
            )

    # Every repository, this one included: the README is what strangers read.
    addon_docs = None
    installation = "Installation"
    if project is not None:
        if project.kind == "addon":
            addon_docs = project.path / "DOCS.md"
        heading = config.load(project).section_for("docs-installation-instructions")
        installation = heading or installation
    readme_problems = readme.problems(
        root, installation=installation, addon_docs=addon_docs
    )
    if readme_problems:
        failed = True
        print("\nREADME.md is not ready for strangers to read\n")
        for reason in readme_problems:
            print(f"  FAIL  {reason}")
    else:
        print(
            f"README.md: an introduction, a section '{installation}', "
            "no placeholders, no internal notes."
        )

    if sync.claude_tracked(root):
        failed = True
        print(
            "\n  FAIL  CLAUDE.md is in the repository. It stays local: "
            "'git rm --cached CLAUDE.md', 'ha-standards sync' for .gitignore,\n"
            "        and take it out of the history before the repository is "
            "published.\n"
        )
    else:
        print("CLAUDE.md: not in the repository.")

    settings = protect.audit(root, args.repo)
    if settings is None:
        # Nobody is told their commit broke a setting they cannot see.
        print("Repository settings: not checked, GitHub could not be asked.")
    elif settings:
        failed = True
        print("\nRepository settings have drifted\n")
        for reason in settings:
            print(f"  FAIL  {reason}")
    else:
        print(
            "Repository settings: pull requests only, and the ruleset requires "
            "what the workflows report."
        )

    return 1 if failed else 0


def _repository_root(where: str | None) -> Path:
    """Return the repository to protect.

    Not a project: what is required here is read out of the workflows, and a
    repository that holds no integration or add-on has those too. This
    package protects itself with the same command.
    """
    start = Path(where) if where else Path.cwd()
    with contextlib.suppress(NoProjectError):
        return find_project(start).root
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return start


def cmd_protect(args: argparse.Namespace) -> int:
    """Require exactly the checks a pull request here reports."""
    root = _repository_root(args.path)
    found = protect.contexts(root)
    if args.dry_run:
        print(f"Checks a pull request reports in {root.name}:\n")
        for name in found:
            print(f"  {name}")
        return 0 if found else 1
    try:
        done = protect.apply(root, args.repo)
    except protect.NoGhError as err:
        print(f"  {err}", file=sys.stderr)
        return 1
    print(f"{done.repo}: {done.branch} now requires\n")
    for name in done.contexts:
        print(f"  {name}{'  (new)' if name in done.added else ''}")
    if done.dropped:
        print("\nNo longer required, because nothing reports them:\n")
        for name in done.dropped:
            print(f"  {name}")
    if done.before is None:
        print("\nThe branch was unprotected until now.")
    print(f"\nRuleset '{done.branch}' {done.ruleset}: pull requests only,")
    print("  no force-push, no deletion, the same checks. Administrators may")
    print("  merge a pull request past a check, but cannot push, force-push")
    print(f"  or delete {done.branch} directly.")
    if done.legacy_removed:
        print("Branch protection removed: it required the same checks a second")
        print("  time, which GitHub lists twice and lets drift apart.")
    print("Workflows may open pull requests (release-please needs that).")
    if done.publishers:
        print(f"Environment 'pypi' limited to {done.branch} and tags v*.")
    for publisher in done.publishers:
        _report_publisher(publisher)
    return 0


def _report_publisher(publisher: protect.Publisher) -> None:
    """Say whether pypi.org still has to be told to trust the workflow."""
    if publisher.on_pypi:
        print(f"Package '{publisher.project}' is on PyPI.")
        return
    if publisher.on_pypi is None:
        print(f"\nPyPI could not be asked about '{publisher.project}'.")
        print("If it is not published yet, the step below is still open.")
    else:
        print(f"\nPackage '{publisher.project}' is not on PyPI yet.")
    print("Every release publishes nothing until the owner of the PyPI account")
    print(f"adds a pending publisher at {protect.PYPI_PUBLISHING}")
    print("(GitHub tab):\n")
    print(f"  PyPI Project Name  {publisher.project}")
    print(f"  Owner              {publisher.owner}")
    print(f"  Repository name    {publisher.repository}")
    print(
        f"  Workflow name      {publisher.workflow or '(no workflow uploads to PyPI)'}"
    )
    print(f"  Environment name   {publisher.environment}")
    print("\nA release that already failed to publish: re-run its workflow")
    print("afterwards. Nothing here can do this step.")


def cmd_adopt(args: argparse.Namespace) -> int:
    """Wire an existing integration or add-on up to this package."""
    it = _project(args.path)
    # Written first: every file is rendered before any is written, so a
    # project the managed files cannot be made for is left exactly as it was,
    # hooks included.
    changed = _rendering("adopt", lambda: sync.write(it))
    print(f"Adopting {it.identifier} in {it.root}\n")
    for label, result in (
        (".pre-commit-config.yaml", sync.ensure_precommit(it)),
        ("pyproject.toml", sync.ensure_settings(it)),
        ("CLAUDE.md", sync.ensure_claude_import(it)),
        (".gitignore", sync.ensure_claude_ignored(it.root)),
    ):
        print(f"  {label}: {result or 'already in place'}")
    for path in changed:
        print(f"  updated  {path}")
    print(
        "\nNothing else was touched. Run 'pre-commit install' again, so the\n"
        f"push gate is installed too, and the gates once to see where the "
        f"{it.noun} stands:\n"
        f"  {' && '.join(sync.first_run(it))}"
    )
    return 0


def cmd_new(args: argparse.Namespace) -> int:
    """Copy the scaffold into a new directory and fill in the names."""
    target = Path(args.path).resolve()
    if target.exists() and any(target.iterdir()):
        print(f"  {target} is not empty", file=sys.stderr)
        return 1

    # The identifier's name says the kind: a domain is an integration's, a
    # slug an add-on's.
    kind = Addon.kind if args.slug else Integration.kind
    identifier = args.slug or args.domain
    values = {
        "domain": identifier,
        "slug": identifier,
        "name": args.name or identifier.replace("_", " ").title(),
        "owner": args.owner,
        "repo": args.repo or f"home-assistant-{identifier.replace('_', '-')}",
        "class": "".join(part.title() for part in identifier.split("_")),
        "manufacturer": args.manufacturer or "",
        "lib_package": args.lib or f"{identifier.replace('_', '-')}-protocol",
        "lib_module": (args.lib or f"{identifier}_protocol").replace("-", "_"),
    }
    template = sync.Placeholders(kind=kind, values=values)

    scaffold = resources.files(__package__) / "scaffold"
    for part in ("common", kind):
        with resources.as_file(scaffold / part) as source:
            shutil.copytree(source, target, dirs_exist_ok=True)

    # Contents first, then the paths, so a renamed directory is not walked twice.
    for path in sorted(target.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if path.is_file():
            # Binary files carry no placeholders.
            with contextlib.suppress(UnicodeDecodeError):
                text = path.read_text(encoding="utf-8")
                path.write_text(template.render(text), encoding="utf-8")
        filled = template.render(path.name)
        if filled != path.name:
            path.rename(path.with_name(filled))

    it = find_project(target)
    sync.write(it)
    sync.ensure_precommit(it)
    sync.ensure_settings(it)
    sync.ensure_claude_import(it)
    sync.ensure_claude_ignored(it.root)
    print(f"Created {target}\n")
    slug = f"{values['owner']}/{values['repo']}"
    print("Next:")
    print("  git init -b main && git add -A")
    print("  python3 -m venv .venv && .venv/bin/pip install pre-commit")
    print("  .venv/bin/pre-commit install")
    print(f'  git commit -m "feat: start the {it.noun}"')
    print("Create the repository with the first push, and protect it straight away:")
    print(f"  gh repo create {slug} --public --source . --push")
    print("  ha-standards protect      # the push gate refuses every later push")
    print("                            # until this has run")
    print("From then on every change reaches main through a pull request.")
    print("With a package under lib/, protect also prints what to register on")
    print("pypi.org before the first release - only the account owner can.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Dispatch a subcommand."""
    parser = argparse.ArgumentParser(
        prog="ha-standards",
        description=(
            "Shared quality gates for custom Home Assistant integrations and "
            "add-ons. The rules live here; the project keeps its own code."
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    adopt = sub.add_parser("adopt", help="wire an existing integration or add-on up")
    adopt.add_argument("path", nargs="?", help="project directory (default: here)")
    adopt.set_defaults(func=cmd_adopt)

    do_sync = sub.add_parser("sync", help="rewrite the managed files")
    do_sync.add_argument("path", nargs="?")
    do_sync.set_defaults(func=cmd_sync)

    check = sub.add_parser(
        "check", help="fail when a managed file or a repository setting has drifted"
    )
    check.add_argument("path", nargs="?")
    check.add_argument("--repo", help="owner/name (default: the checkout's remote)")
    check.set_defaults(func=cmd_check)

    guard = sub.add_parser(
        "protect", help="require exactly the checks this repository reports"
    )
    guard.add_argument("path", nargs="?")
    guard.add_argument("--repo", help="owner/name (default: the checkout's remote)")
    guard.add_argument(
        "--dry-run", action="store_true", help="print the checks, change nothing"
    )
    guard.set_defaults(func=cmd_protect)

    new = sub.add_parser(
        "new", help="start a new integration or add-on from the scaffold"
    )
    new.add_argument("path", help="directory to create")
    identifier = new.add_mutually_exclusive_group(required=True)
    identifier.add_argument(
        "--domain", help="start an integration with this domain, e.g. acme_kettle"
    )
    identifier.add_argument(
        "--slug", help="start an add-on with this slug, e.g. acme_kettle"
    )
    new.add_argument("--owner", required=True, help="GitHub user or organisation")
    new.add_argument("--name", help='e.g. "Acme Kettle"')
    new.add_argument("--repo", help="repository name")
    new.add_argument("--manufacturer", help="shown on the device page")
    new.add_argument("--lib", help="name of the protocol package, if any")
    new.set_defaults(func=cmd_new)

    args = parser.parse_args(argv)
    return int(args.func(args))


def main_check(argv: list[str] | None = None) -> int:
    """Entry point for the ha-sync hook: check, never write."""
    return main(["check", *(argv or [])])


if __name__ == "__main__":
    raise SystemExit(main())
