"""Tests for the Defined Networking sensors."""

from datetime import datetime

from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import entity_id_for, setup_entry

pytestmark = pytest.mark.usefixtures("api", "frozen_now")


async def test_last_connected_and_version(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """The host's last check-in is a timestamp and its client version a string."""
    await setup_entry(hass, config_entry)

    last = hass.states.get(entity_id_for(hass, "sensor", "host-alpha-a_last_connected"))
    assert last.state == "2026-12-12T20:29:00+00:00"
    assert datetime.fromisoformat(last.state) == datetime.fromisoformat(
        "2026-12-12T20:29:00Z"
    )
    assert last.attributes["device_class"] == "timestamp"

    version = hass.states.get(
        entity_id_for(hass, "sensor", "host-alpha-a_client_version")
    )
    assert version.state == "1.1.0"

    registry = er.async_get(hass)
    for key in ("last_connected", "client_version"):
        entry = registry.async_get(entity_id_for(hass, "sensor", f"host-alpha-a_{key}"))
        assert entry.entity_category is None
        assert entry.disabled_by is None
        assert entry.translation_key == key
        assert entry.has_entity_name is True


async def test_never_seen_entities(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """A host that never checked in has unknown sensors and is disconnected."""
    await setup_entry(hass, config_entry)

    for key in ("last_connected", "client_version"):
        state = hass.states.get(entity_id_for(hass, "sensor", f"host-never_{key}"))
        assert state.state == STATE_UNKNOWN
    connected = hass.states.get(
        entity_id_for(hass, "binary_sensor", "host-never_connected")
    )
    assert connected.state == "off"


async def test_network_counts(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Network sensors count only the hosts in that network."""
    await setup_entry(hass, config_entry)

    def value(network: str, key: str) -> str:
        return hass.states.get(entity_id_for(hass, "sensor", f"{network}_{key}")).state

    # net-a: lighthouse-a, alpha, never, old, blocked.
    assert value("net-a", "hosts_total") == "5"
    assert value("net-a", "hosts_connected") == "2"
    assert value("net-a", "updates_available") == "1"
    # net-b: lighthouse-b, alpha.
    assert value("net-b", "hosts_total") == "2"
    assert value("net-b", "hosts_connected") == "2"
    assert value("net-b", "updates_available") == "0"


async def test_ip_disabled_by_default(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """The IP address sensor is a diagnostic entity, disabled by default."""
    await setup_entry(hass, config_entry)

    entity_id = entity_id_for(hass, "sensor", "host-alpha-a_ip_address")
    entry = er.async_get(hass).async_get(entity_id)
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert entry.entity_category == "diagnostic"
    assert hass.states.get(entity_id) is None


async def test_ip_address_first_ipv4(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Once enabled, the IP address sensor shows the host's first IPv4 address."""
    await setup_entry(hass, config_entry)
    entity_id = entity_id_for(hass, "sensor", "host-alpha-a_ip_address")
    er.async_get(hass).async_update_entity(entity_id, disabled_by=None)
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == "100.100.0.10"
