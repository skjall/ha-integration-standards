"""Shared fixtures."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.{{domain}}.const import DOMAIN
from custom_components.{{domain}}.device import {{class}}Unreachable

HOST = "192.0.2.10"
NEW_HOST = "192.0.2.20"
READING: dict[str, Any] = {"temperature": 21.5, "model": "Kettle", "firmware": "1.0"}

# The one seam the tests replace: every device access goes through it.
CONNECT = "custom_components.{{domain}}.device.connect"


def unreachable() -> Any:
    """Make the device not answer, for as long as the block runs."""
    return patch(CONNECT, side_effect={{class}}Unreachable)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Make the custom integration loadable in every test."""


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """A device that is already set up."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=HOST,
        unique_id=HOST,
        data={CONF_HOST: HOST},
    )


@pytest.fixture
def mock_device() -> Generator[AsyncMock]:
    """A device that answers every read with plausible values."""
    client = AsyncMock()
    client.read.return_value = dict(READING)
    with patch(CONNECT, return_value=client):
        yield client


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Skip the actual setup while testing the flow."""
    with patch(
        "custom_components.{{domain}}.async_setup_entry", return_value=True
    ) as mocked:
        yield mocked


@pytest.fixture
async def setup_entry(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_device: AsyncMock
) -> MockConfigEntry:
    """A device that is set up and has been read once."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    return mock_config_entry
