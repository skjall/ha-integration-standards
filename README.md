# ha-integration-standards

Shared quality gates for custom Home Assistant integrations and add-ons.

An integration's quality tier is easy to claim and easy to lose: a rename, a
new platform, one `icon="mdi:…"` too many, and `quality_scale.yaml` says
something the code no longer does. These gates check the claim on every commit
— and because they are written by one tool rather than copied into each
repository, improving a check once improves it everywhere.

The checks know nothing about any particular integration. They find it in the
repository they run against, read what it declares in `manifest.json`,
`quality_scale.yaml`, `strings.json` and `icons.json`, and hold it to that.

An add-on is held to every gate that is not about the quality scale: types,
tests and coverage on the Python its base image carries, an honest release
config, the protected default branch - and an image that builds for every
architecture its `config.yaml` lists. It is recognised by a `repository.yaml`
next to one `<slug>/config.yaml`; its version, its Python and its code
(`<slug>/app/` when there is one) are read from there and from its
`Dockerfile`, never configured.

## Why the gates are vendored

`ha-standards sync` writes the checks *into* the project, under
`scripts/_ha_standards/`, together with the release they came from and a
SHA-256 of each file. Fetching them instead would buy nothing and cost three
things:

- **A green build would depend on a second server.** A checkout already has
  everything; an install step has a network, an index and a version resolver
  between the commit and its verdict.
- **Editing a check to make a commit pass would be invisible.** Vendored, it
  fails `run.py verify`, which hashes every gate and runs before them.
- **The gates that ran would not be written down.** In the project, the
  release they came from is part of its history, so an old commit can still be
  read against the rules it was actually held to.

A fork's pull request runs exactly the same gates, with no token and no access
to anything.

## Installation

```bash
pip install git+https://github.com/skjall/ha-integration-standards
```

## Use it in an existing integration or add-on

```bash
ha-standards adopt
```

`adopt` writes the gates, adds the hooks to `.pre-commit-config.yaml`, leaves
a commented `[tool.ha_standards]` block in `pyproject.toml`, makes `CLAUDE.md`
import the standards document, keeps `CLAUDE.md` out of git through
`.gitignore`, and writes the managed CI workflow. It touches nothing else —
your integration's code, tests, README and `quality_scale.yaml` stay yours.

`ha-standards check` also looks at what a stranger sees first:

- **The README** has to say under its title what the project does for the
  person using it, and how to install it. A status line, a placeholder or a
  link to an internal design note in place of a description fails. An add-on's
  README points to its `DOCS.md`.
- **`CLAUDE.md`** must not be tracked. It guides the assistant on your
  machine and is not part of what you publish.

## Take a newer version

```bash
git -C ~/Code/ha-integration-standards pull
ha-standards sync
git diff      # the rules that changed, before they are in force
git commit -am "chore: take ha-integration-standards 0.2.0"
```

Updating is deliberate: you see the diff of the rules before they gate your
next commit. `ha-standards check` reports a managed file that has drifted,
and a repository setting that was never made or no longer matches the
workflows.

## Start a new integration or add-on

```bash
ha-standards new ~/Code/home-assistant-acme-kettle \
  --domain acme_kettle --owner yourname --name "Acme Kettle"
```

A scaffold that already holds the tier: typed config entry, coordinator, base
entity, a platform, diagnostics, translations, tests, CI, release automation.

```bash
ha-standards new ~/Code/home-assistant-acme-kettle \
  --slug acme_kettle --owner yourname --name "Acme Kettle"
```

`--slug` instead of `--domain` starts an add-on: `repository.yaml`, the
add-on with its `config.yaml` and a multi-architecture `Dockerfile`, its code
under `app/`, tests, CI, release automation and a test deploy.

Create the repository on GitHub with the first push, and protect it straight
away - a new repository has no protection at all until then:

```bash
gh repo create yourname/home-assistant-acme-kettle --public --source . --push
ha-standards protect
```

From then on every change reaches `main` through a pull request.

`protect` comes right after the first push, not before it, because that push
is the one that creates `main`. Whether GitHub lets a push create a branch
that a ruleset already reserves for pull requests is not documented, and the
order of a new repository should not hang on it. Nothing is lost by it: the
push gate lets the first push through because `main` does not exist on
GitHub yet, and refuses every push after it until `protect` has run.

## The gates

All of them run through one entry point in the project, so the same command
works in a hook, in CI and by hand:

```bash
python3 scripts/_ha_standards/run.py --help
```

| Gate | What it holds |
|---|---|
| `verify` | the vendored copy is the one that was synced |
| `quality-scale` | the code still does what `quality_scale.yaml` claims (integration) |
| `coverage` | the coverage floors, per module and overall |
| `release-config` | a `BREAKING CHANGE` footer cannot claim 1.0.0 by itself |
| `commit-message` | Conventional Commits, written in English |
| `types` | `mypy --strict`, against the targeted Home Assistant or the add-on's Python |
| `tests` | the suite, in Docker, on the interpreter the release needs |
| `build` | the add-on image builds for every architecture it lists (add-on, CI and by hand) |
| `settings` | GitHub takes no direct push to the default branch (on `git push`) |

`ha-standards sync` also writes `.github/workflows/quality.yml`, which runs
the same gates in CI using nothing but the checkout.

A green check only stops a merge if the branch protection asks for it by
name, and a required check *is* a name — drop the workflow that reported it
and the protection waits for ever on a job that no longer exists. So the
names are not kept in two places:

```bash
ha-standards protect           # --dry-run prints them, changes nothing
```

It reads every job of every workflow that runs on a pull request and requires
exactly those on the default branch. Run it after `adopt`, and again whenever
a job is added or renamed.

The same run holds the rest of the protection a new repository lacks until
someone remembers: a ruleset on the default branch (pull requests only, no
force-push, no deletion, the same checks), workflow permissions that let
release-please open its pull request, and - where `lib/` builds a package -
the `pypi` environment, limited to the default branch and `v*` tags. No
approval is required. Administrators may bypass the ruleset for pull requests
only: they can merge one past a check, but cannot push, force-push or delete
the default branch directly - and neither can any automation running under
their login. For a new integration it is the step straight after the first
push, which creates `main`.

Nobody has to remember it. The `ha-settings` hook runs on every `git push`
and refuses the push while the default branch can be changed other than
through a pull request - no ruleset, a ruleset that is not enforced, a rule
missing, or a bypass that is always on. Where GitHub cannot be asked (no
remote yet, no `gh`, no login, a repository you cannot push to) it passes,
and so does the first push, which creates the default branch.

One step it cannot take: pypi.org has to be told to trust the publishing
workflow, by the owner of the PyPI account. While the package is not on PyPI,
`protect` prints the values for the pending publisher form at
<https://pypi.org/manage/account/publishing/> - project name, owner,
repository, workflow file and environment. Until that is done every release
publishes nothing, and the integration pins a package nobody can install.

## Configuration

Everything has a default that works. A project writes a key down only when it
genuinely differs:

```toml
[tool.ha_standards]
overall_coverage = 95
# Rules this project cannot prove mechanically, with a reason in the commit.
unenforceable = ["discovery"]
# Keys the base entity derives itself rather than passing as a keyword.
derived_translation_keys = ["binary_sensor:valve_open"]

[tool.ha_standards.coverage]
"config_flow.py" = 100
"coordinator.py" = 95
```

## What the gates actually check

Bronze through Platinum, as far as a machine can: `runtime-data` (typed entry,
no `hass.data[DOMAIN]`), `common-modules`, `config-flow`,
`test-before-configure`, `test-before-setup`, `config-entry-unloading`,
`has-entity-name`, `entity-unique-id`, `parallel-updates`,
`entity-unavailable`, `action-exceptions`, `reauthentication-flow`,
`reconfiguration-flow`, `entity-translations` (including every shipped
language), `icon-translations` (including a hardcoded `mdi:` icon),
`exception-translations`, `devices`, `diagnostics`, `discovery`,
`entity-disabled-by-default`, `strict-typing`, `dependency-transparency`
(including a pin that has drifted from the package in `lib/`), `brands`,
`integration-owner`, and every `docs-*` rule against the README.

Rules whose verdict needs a human are named in `NOT_CHECKABLE` and reported as
claimed-but-unproven rather than silently passing.
