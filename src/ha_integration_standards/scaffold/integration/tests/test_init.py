"""Setup, the readings, and what the user sees when the device is away."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.{{domain}}.const import CONF_INTERVAL
from custom_components.{{domain}}.diagnostics import (
    async_get_config_entry_diagnostics,
)

TEMPERATURE = "sensor.192_0_2_10_temperature"


async def test_a_reachable_device_is_set_up_and_read(
    hass: HomeAssistant, setup_entry: MockConfigEntry
) -> None:
    assert setup_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(TEMPERATURE).state == "21.5"


async def test_an_unreachable_device_is_retried_with_a_reason(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    with patch(
        "custom_components.{{domain}}.device.connect", side_effect=TimeoutError
    ):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_a_device_that_stops_answering_makes_its_entities_unavailable(
    hass: HomeAssistant, setup_entry: MockConfigEntry, mock_device: AsyncMock
) -> None:
    mock_device.read.side_effect = TimeoutError
    await setup_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(TEMPERATURE).state == STATE_UNAVAILABLE


async def test_a_missing_reading_is_unavailable_not_stale(
    hass: HomeAssistant, setup_entry: MockConfigEntry, mock_device: AsyncMock
) -> None:
    mock_device.read.return_value = {"model": "Kettle", "firmware": "1.0"}
    await setup_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(TEMPERATURE).state == STATE_UNAVAILABLE


async def test_a_command_reaches_the_device(
    setup_entry: MockConfigEntry, mock_device: AsyncMock
) -> None:
    await setup_entry.runtime_data.async_send_command("boil")

    mock_device.send.assert_awaited_once_with("boil")


async def test_a_refused_command_says_so_in_the_users_language(
    setup_entry: MockConfigEntry, mock_device: AsyncMock
) -> None:
    mock_device.send.side_effect = TimeoutError

    with pytest.raises(HomeAssistantError) as raised:
        await setup_entry.runtime_data.async_send_command("boil")

    assert raised.value.translation_key == "command_failed"


async def test_changed_options_reload_the_entry(
    hass: HomeAssistant, setup_entry: MockConfigEntry
) -> None:
    hass.config_entries.async_update_entry(setup_entry, options={CONF_INTERVAL: 30})
    await hass.async_block_till_done()

    assert setup_entry.state is ConfigEntryState.LOADED
    assert setup_entry.runtime_data.update_interval.total_seconds() == 30


async def test_the_entry_unloads(
    hass: HomeAssistant, setup_entry: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_unload(setup_entry.entry_id)

    assert setup_entry.state is ConfigEntryState.NOT_LOADED


async def test_diagnostics_never_carry_the_address(
    hass: HomeAssistant, setup_entry: MockConfigEntry
) -> None:
    """A diagnostics file ends up in public issue trackers."""
    diagnostics = await async_get_config_entry_diagnostics(hass, setup_entry)

    assert "192.0.2.10" not in str(diagnostics)
    assert diagnostics["data"]["temperature"] == 21.5
