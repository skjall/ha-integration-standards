"""The one place that talks to the device.

Everything else - setup, the config flow, every refresh and every command -
goes through connect(), so swapping the placeholder below for the
{{lib_package}} client is the whole job, and the tests replace exactly this.
"""

from __future__ import annotations

from typing import Any, Protocol


class {{class}}Client(Protocol):
    """What the integration needs from the device."""

    async def read(self) -> dict[str, Any]:
        """Return every reading the device offers, by key."""

    async def send(self, command: str) -> None:
        """Act on the device."""


async def connect(host: str) -> {{class}}Client:
    """Open a connection to the device at host.

    Raise TimeoutError when it does not answer: setup turns that into a
    retry with a reason, the config flow into a form error.
    """
    raise NotImplementedError("connect to the device here")
