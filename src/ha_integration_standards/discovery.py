"""Find the project in whatever repository we were pointed at.

A project is a custom integration or an add-on; the gates that apply to both
ask either one the same questions - where its code is, which version it ships
- and never where the answer is written down.

Nothing here may be configured if it can be read instead. A domain, the
platforms in use, the packages in lib/, the Python an add-on runs on - the
repository already states all of it, and a second statement in a config file
is one that can go stale.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import ClassVar

# Everything Home Assistant currently offers as a platform. Used to tell a
# platform module apart from a helper module of the same shape.
PLATFORM_NAMES = frozenset(
    {
        "air_quality",
        "alarm_control_panel",
        "binary_sensor",
        "button",
        "calendar",
        "camera",
        "climate",
        "conversation",
        "cover",
        "date",
        "datetime",
        "device_tracker",
        "event",
        "fan",
        "humidifier",
        "image",
        "image_processing",
        "lawn_mower",
        "light",
        "lock",
        "media_player",
        "notify",
        "number",
        "remote",
        "scene",
        "select",
        "sensor",
        "siren",
        "stt",
        "switch",
        "text",
        "time",
        "todo",
        "tts",
        "update",
        "vacuum",
        "valve",
        "wake_word",
        "water_heater",
        "weather",
    }
)

DISCOVERY_KEYS = ("bluetooth", "dhcp", "ssdp", "zeroconf", "usb", "homekit", "mqtt")


class NoProjectError(RuntimeError):
    """Raised when a repository holds neither an integration nor an add-on."""


class NoIntegrationError(NoProjectError):
    """Raised when a repository holds no custom integration."""


class NoAddonError(NoProjectError):
    """Raised when a repository holds no add-on."""


class SeveralProjectsError(NoProjectError):
    """Raised when a repository holds more than one, which the gates refuse.

    Not a reason to look for the other kind: the repository is one of ours,
    it just holds too much.
    """


@dataclass(frozen=True)
class Integration:
    """One integration inside one repository."""

    root: Path
    """Repository root - the directory that holds custom_components/."""

    path: Path
    """The integration package, custom_components/<domain>/."""

    _cache: dict[str, object] = field(default_factory=dict, compare=False, repr=False)

    kind: ClassVar[str] = "integration"
    noun: ClassVar[str] = "integration"
    # Home Assistant needs Python 3.14.2 from 2026.3 onwards; an integration
    # runs on whatever Home Assistant runs on.
    python: ClassVar[str | None] = "3.14"
    # Home Assistant loads an integration; there is no image of its own, and
    # so no architecture to build it for.
    has_image: ClassVar[bool] = False
    arch: ClassVar[tuple[str, ...]] = ()
    # What the test image holds that goes stale while its tag stays the same.
    test_image_holds: ClassVar[str] = "the Home Assistant release"
    # What an integration needs is in its manifest, not in a file of its own.
    requirements: ClassVar[Path | None] = None
    # The Bronze rule asks for a fully tested config flow.
    default_coverage: ClassVar[dict[str, float]] = {"config_flow.py": 100.0}

    # --- what every project answers -------------------------------------

    @property
    def identifier(self) -> str:
        """The name Home Assistant knows it by: the domain."""
        return self.domain

    @property
    def title(self) -> str:
        """The name a user reads."""
        return str(self.manifest.get("name", self.domain))

    @property
    def version(self) -> str | None:
        """The version release-please raises, as the manifest states it."""
        raw = self.manifest.get("version")
        return raw if isinstance(raw, str) else None

    @property
    def version_file(self) -> str:
        """Where that version is written, relative to the repository."""
        return (self.path / "manifest.json").relative_to(self.root).as_posix()

    @property
    def url(self) -> str:
        """Where the project says it lives."""
        return str(self.manifest.get("documentation", ""))

    @property
    def code(self) -> Path:
        """The Python this project ships: the integration package itself."""
        return self.path

    # --- basics ---------------------------------------------------------

    @property
    def domain(self) -> str:
        """The domain, taken from the directory name."""
        return self.path.name

    @cached_property
    def manifest(self) -> dict:
        """manifest.json, or an empty dict when it is missing."""
        return self.json("manifest.json")

    @cached_property
    def quality_scale(self) -> dict:
        """quality_scale.yaml as it stands, or an empty dict."""
        import yaml

        path = self.path / "quality_scale.yaml"
        if not path.exists():
            return {}
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    @cached_property
    def claimed_rules(self) -> set[str]:
        """The rules quality_scale.yaml marks as done, in slug form."""
        claimed = set()
        for name, value in (self.quality_scale.get("rules") or {}).items():
            status = value if isinstance(value, str) else (value or {}).get("status")
            if status == "done":
                claimed.add(name.replace("_", "-"))
        return claimed

    @cached_property
    def rule_status(self) -> dict[str, str]:
        """Every rule with its status, in slug form."""
        statuses = {}
        for name, value in (self.quality_scale.get("rules") or {}).items():
            status = value if isinstance(value, str) else (value or {}).get("status")
            statuses[name.replace("_", "-")] = status or "unknown"
        return statuses

    # --- source ---------------------------------------------------------

    def source(self, module: str) -> str:
        """Return the text of one module, or "" when it does not exist."""
        path = self.path / f"{module}.py"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def json(self, relative: str) -> dict:
        """One JSON file inside the integration, or an empty dict."""
        path = self.path / relative
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    @cached_property
    def platforms(self) -> tuple[str, ...]:
        """The platforms this integration ships.

        Read from the PLATFORMS list in __init__.py, because that is what
        Home Assistant acts on. Falls back to the platform modules present,
        so an integration that builds the list some other way still works.
        """
        from_init = self._platforms_from_init()
        if from_init:
            return from_init
        return tuple(
            sorted(
                path.stem
                for path in self.path.glob("*.py")
                if path.stem in PLATFORM_NAMES
            )
        )

    def _platforms_from_init(self) -> tuple[str, ...]:
        text = self.source("__init__")
        if not text:
            return ()
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return ()
        found: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.AnnAssign | ast.Assign):
                continue
            targets = [node.target] if isinstance(node, ast.AnnAssign) else node.targets
            if not any(
                isinstance(t, ast.Name) and t.id == "PLATFORMS" for t in targets
            ):
                continue
            for element in ast.walk(node.value) if node.value else []:
                # Platform.SENSOR
                if (
                    isinstance(element, ast.Attribute)
                    and isinstance(element.value, ast.Name)
                    and element.value.id == "Platform"
                ):
                    found.append(element.attr.lower())
                # "sensor"
                elif isinstance(element, ast.Constant) and isinstance(
                    element.value, str
                ):
                    found.append(element.value)
        return tuple(sorted({name for name in found if name in PLATFORM_NAMES}))

    @cached_property
    def discovery_keys(self) -> tuple[str, ...]:
        """The discovery mechanisms the manifest declares."""
        return tuple(key for key in DISCOVERY_KEYS if self.manifest.get(key))

    @cached_property
    def translation_keys(self) -> dict[str, set[str]]:
        """Per platform, the translation keys its entities ask for."""
        keys: dict[str, set[str]] = {platform: set() for platform in self.platforms}
        for platform in self.platforms:
            path = self.path / f"{platform}.py"
            if not path.exists():
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.keyword)
                    and node.arg == "translation_key"
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    keys[platform].add(node.value.value)
        return keys

    # --- packages shipped alongside -------------------------------------

    @cached_property
    def local_packages(self) -> dict[str, tuple[Path, str | None]]:
        """Python packages under lib/, by distribution name.

        These are the protocol libraries an integration publishes separately
        and then pins. The value is the pyproject path and the version in it.
        """
        packages: dict[str, tuple[Path, str | None]] = {}
        for pyproject in (self.root / "lib").glob("*/pyproject.toml"):
            text = pyproject.read_text(encoding="utf-8")
            name = re.search(r'^name\s*=\s*"([^"]+)"', text, re.M)
            version = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
            if name:
                packages[name.group(1)] = (
                    pyproject,
                    version.group(1) if version else None,
                )
        return packages


# The files an add-on directory is recognised by, in the order the Supervisor
# reads them.
ADDON_CONFIGS = ("config.yaml", "config.yml", "config.json")
ADDON_REPOSITORIES = ("repository.yaml", "repository.yml", "repository.json")

# The base images Home Assistant publishes for Python add-ons carry the
# interpreter in their tag, and so does the official python image:
# ghcr.io/home-assistant/base-python:3.14-alpine3.22, python:3.14-slim.
PYTHON_IN_IMAGE = re.compile(r"python:(\d+\.\d+)")


@dataclass(frozen=True)
class Addon:
    """One add-on inside one add-on repository."""

    root: Path
    """Repository root - the directory that holds repository.yaml."""

    path: Path
    """The add-on directory, the one its config.yaml is in."""

    kind: ClassVar[str] = "addon"
    noun: ClassVar[str] = "add-on"
    # The Supervisor builds the add-on's image on the user's machine.
    has_image: ClassVar[bool] = True
    test_image_holds: ClassVar[str] = "the Python image"
    # No module every add-on has, so no floor every add-on starts from.
    default_coverage: ClassVar[dict[str, float]] = {}

    # --- what every project answers -------------------------------------

    @property
    def identifier(self) -> str:
        """The name the Supervisor knows it by: the slug."""
        return str(self.config.get("slug") or self.path.name)

    @property
    def title(self) -> str:
        """The name a user reads in the add-on store."""
        return str(self.config.get("name", self.identifier))

    @property
    def version(self) -> str | None:
        """The version release-please raises, as config.yaml states it."""
        raw = self.config.get("version")
        return raw if isinstance(raw, str) else None

    @property
    def version_file(self) -> str:
        """Where that version is written, relative to the repository."""
        return self.config_file.relative_to(self.root).as_posix()

    @property
    def url(self) -> str:
        """Where the project says it lives."""
        return str(self.config.get("url", ""))

    @property
    def code(self) -> Path:
        """The Python this add-on ships.

        app/ when there is one, so that the add-on's own files - Dockerfile,
        run.sh, translations - stay outside what is type checked and measured.
        """
        app = self.path / "app"
        return app if app.is_dir() else self.path

    # --- the add-on itself ----------------------------------------------

    @cached_property
    def config_file(self) -> Path:
        """The add-on's configuration file, whichever spelling it uses."""
        for name in ADDON_CONFIGS:
            if (self.path / name).exists():
                return self.path / name
        return self.path / ADDON_CONFIGS[0]

    @cached_property
    def config(self) -> dict:
        """The add-on's configuration, or an empty dict when it is missing."""
        if not self.config_file.exists():
            return {}
        text = self.config_file.read_text(encoding="utf-8")
        if self.config_file.suffix == ".json":
            return json.loads(text)
        import yaml

        return yaml.safe_load(text) or {}

    @cached_property
    def requirements(self) -> Path | None:
        """The one list of what the add-on installs, when it has one."""
        path = self.path / "requirements.txt"
        return path if path.exists() else None

    @cached_property
    def arch(self) -> tuple[str, ...]:
        """The architectures the add-on is offered for."""
        return tuple(str(name) for name in self.config.get("arch") or ())

    @cached_property
    def base_image(self) -> str | None:
        """The image the add-on is built on.

        The Dockerfile states it: since Supervisor 2026.04 no BUILD_FROM is
        passed in, so the last FROM, with the default of any ARG it names, is
        what is actually built. build.yaml is deprecated but still read by the
        Supervisor, so it is the fallback.
        """
        dockerfile = self.path / "Dockerfile"
        if dockerfile.exists():
            image = _final_image(dockerfile.read_text(encoding="utf-8"))
            if image:
                return image
        for name in ("build.yaml", "build.yml", "build.json"):
            path = self.path / name
            if not path.exists():
                continue
            import yaml

            build = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            images = build.get("build_from") or {}
            if isinstance(images, str):
                return images
            for image in images.values():
                return str(image)
        return None

    @cached_property
    def python(self) -> str | None:
        """The Python version the add-on runs on, when its base image says."""
        match = PYTHON_IN_IMAGE.search(self.base_image or "")
        return match.group(1) if match else None


def _final_image(dockerfile: str) -> str | None:
    """Return the image the last stage of a Dockerfile is built from."""
    defaults: dict[str, str] = {}
    image: str | None = None
    for raw in dockerfile.splitlines():
        line = raw.strip()
        if match := re.match(r"ARG\s+(\w+)=(\S+)", line, re.I):
            defaults[match.group(1)] = match.group(2).strip("\"'")
        elif match := re.match(r"FROM\s+(?:--\S+\s+)*(\S+)", line, re.I):
            image = match.group(1)
    if image is None:
        return None
    if variable := re.fullmatch(r"\$\{?(\w+)\}?", image):
        return defaults.get(variable.group(1))
    return image


type Project = Integration | Addon


def image_name(it: Project) -> str:
    """Return the base name of every image built for a project."""
    return it.identifier.replace("_", "-")


def find_project(start: Path | None = None) -> Project:
    """Locate the integration or add-on at or above the given directory."""
    try:
        return find_integration(start)
    except NoIntegrationError:
        pass
    try:
        return find_addon(start)
    except NoAddonError:
        pass
    here = (start or Path.cwd()).resolve()
    raise NoProjectError(
        "no custom_components/<domain>/manifest.json and no add-on "
        f"(repository.yaml next to <slug>/config.yaml) at or above {here}"
    )


def find_addon(start: Path | None = None) -> Addon:
    """Locate the add-on at or above the given directory."""
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if not any((candidate / name).exists() for name in ADDON_REPOSITORIES):
            continue
        addons = [
            path
            for path in sorted(candidate.iterdir())
            if path.is_dir()
            and not path.name.startswith(".")
            and any((path / name).exists() for name in ADDON_CONFIGS)
        ]
        if len(addons) == 1:
            return Addon(root=candidate, path=addons[0])
        if len(addons) > 1:
            names = ", ".join(path.name for path in addons)
            raise SeveralProjectsError(
                f"{candidate} holds more than one add-on ({names}); "
                "these checks expect one per repository"
            )
        raise NoAddonError(f"{candidate} has a repository file but no add-on")
    raise NoAddonError(f"no repository.yaml with an add-on at or above {here}")


def find_integration(start: Path | None = None) -> Integration:
    """Locate the integration at or above the given directory."""
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        components = candidate / "custom_components"
        if not components.is_dir():
            continue
        packages = [
            path
            for path in sorted(components.iterdir())
            if path.is_dir() and (path / "manifest.json").exists()
        ]
        if len(packages) == 1:
            return Integration(root=candidate, path=packages[0])
        if len(packages) > 1:
            names = ", ".join(path.name for path in packages)
            raise SeveralProjectsError(
                f"{components} holds more than one integration ({names}); "
                "these checks expect one per repository"
            )
    raise NoIntegrationError(
        f"no custom_components/<domain>/manifest.json at or above {here}"
    )
