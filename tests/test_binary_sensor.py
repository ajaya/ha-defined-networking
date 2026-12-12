"""Tests for the Defined Networking binary sensors."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import entity_id_for, setup_entry

pytestmark = pytest.mark.usefixtures("api", "frozen_now")


def _state(hass: HomeAssistant, unique_id: str):
    return hass.states.get(entity_id_for(hass, "binary_sensor", unique_id))


async def test_connected_states(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Connected follows the coordinator: recent and unblocked."""
    await setup_entry(hass, config_entry)

    expected = {
        "host-lighthouse-a": "on",
        "host-alpha-a": "on",
        "host-alpha-b": "on",
        "host-lighthouse-b": "on",
        "host-never": "off",
        "host-old": "off",
        "host-blocked": "off",
    }
    for host_id, state in expected.items():
        assert _state(hass, f"{host_id}_connected").state == state, host_id

    lighthouse = _state(hass, "host-lighthouse-a_connected")
    assert lighthouse.attributes["device_class"] == "connectivity"
    assert lighthouse.attributes["is_lighthouse"] is True
    assert lighthouse.attributes["is_relay"] is True
    alpha = _state(hass, "host-alpha-a_connected")
    assert alpha.attributes["is_lighthouse"] is False
    assert alpha.attributes["is_relay"] is False


async def test_update_available(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """The update flag mirrors the API's updateAvailable."""
    await setup_entry(hass, config_entry)

    old = _state(hass, "host-old_update_available")
    assert old.state == "on"
    assert old.attributes["device_class"] == "update"
    assert _state(hass, "host-alpha-a_update_available").state == "off"
    assert "is_lighthouse" not in old.attributes


async def test_blocked(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Blocked is a diagnostic problem sensor."""
    await setup_entry(hass, config_entry)

    blocked = _state(hass, "host-blocked_blocked")
    assert blocked.state == "on"
    assert blocked.attributes["device_class"] == "problem"
    assert _state(hass, "host-alpha-a_blocked").state == "off"
    entry = er.async_get(hass).async_get(blocked.entity_id)
    assert entry.entity_category == "diagnostic"
