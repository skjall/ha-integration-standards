"""The one place that talks to the device.

Everything else - setup, the config flow, every refresh and every command -
goes through connect() and the client it returns, so swapping the
placeholder below for the {{lib_package}} client is the whole job, and the
tests replace exactly this.
"""

from __future__ import annotations

from typing import Any, Protocol


class {{class}}Unreachable(Exception):
    """The device did not answer.

    The only failure the rest of the integration knows. The client turns
    whatever its library raises for a device that is away into this.
    """


class {{class}}Client(Protocol):
    """What the integration needs from the device.

    Every call raises {{class}}Unreachable when the device does not answer.
    """

    async def read(self) -> dict[str, Any]:
        """Return every reading the device offers, by key."""

    async def send(self, command: str) -> None:
        """Act on the device."""

    async def close(self) -> None:
        """Let go of the device; the client is not used afterwards."""


async def connect(host: str) -> {{class}}Client:
    """Open a connection to the device at host."""
    raise NotImplementedError("connect to the device here")
