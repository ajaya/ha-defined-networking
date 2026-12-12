"""Tests for the Defined Networking devices."""

import copy

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.defined_networking.const import (
    CONF_NETWORKS,
    CONF_STALE_MINUTES,
    DOMAIN,
)

from .conftest import entity_id_for, mock_api, setup_entry


def _device(hass: HomeAssistant, ident: str) -> dr.DeviceEntry | None:
    """Return this integration's device with the given identifier, if any."""
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    return dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, ident), entry.entry_id
    )


@pytest.mark.usefixtures("api", "frozen_now")
async def test_host_and_network_devices(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Hosts hang off a network service device with the published details."""
    await setup_entry(hass, config_entry)

    network = _device(hass, "net-a")
    assert network.name == "Network A"
    assert network.model == "Network"
    assert network.entry_type is dr.DeviceEntryType.SERVICE
    assert network.configuration_url == "https://admin.defined.net/networks/net-a"

    host = _device(hass, "host-alpha-a")
    assert host.name == "alpha"
    assert host.manufacturer == "Defined Networking"
    assert host.model == "darwin (macOS 27.2)"
    assert host.sw_version == "1.1.0"
    assert host.via_device_id == network.id
    assert host.configuration_url == "https://admin.defined.net/hosts/host-alpha-a"

    never = _device(hass, "host-never")
    assert never.model == "Not enrolled"
    assert never.sw_version is None


@pytest.mark.usefixtures("api", "frozen_now")
async def test_duplicate_names_distinct_devices(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Two hosts named alpha in different networks stay separate."""
    await setup_entry(hass, config_entry)

    alpha_a = _device(hass, "host-alpha-a")
    alpha_b = _device(hass, "host-alpha-b")
    assert alpha_a.id != alpha_b.id
    assert alpha_a.name == alpha_b.name == "alpha"
    assert alpha_a.via_device_id == _device(hass, "net-a").id
    assert alpha_b.via_device_id == _device(hass, "net-b").id
    assert alpha_a.via_device_id != alpha_b.via_device_id

    a = entity_id_for(hass, "sensor", "host-alpha-a_last_connected")
    b = entity_id_for(hass, "sensor", "host-alpha-b_last_connected")
    assert a != b
    assert {a, b} == {"sensor.alpha_last_connected", "sensor.alpha_last_connected_2"}
    assert (
        entity_id_for(hass, "sensor", "net-a_hosts_total") == "sensor.network_a_hosts"
    )
    assert (
        entity_id_for(hass, "binary_sensor", "host-old_update_available")
        == "binary_sensor.old_update_available"
    )


@pytest.mark.usefixtures("frozen_now")
async def test_stale_device_removed(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    api_whoami,
    api_networks,
    api_hosts,
) -> None:
    """A host deleted in Defined Networking loses its device on the next refresh."""
    mock_api(aioclient_mock, api_whoami, api_networks, api_hosts)
    coordinator = await setup_entry(hass, config_entry)
    assert _device(hass, "host-old") is not None

    fewer = copy.deepcopy(api_hosts)
    fewer["data"] = [h for h in fewer["data"] if h["id"] != "host-old"]
    aioclient_mock.clear_requests()
    mock_api(aioclient_mock, api_whoami, api_networks, fewer)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert _device(hass, "host-old") is None
    assert _device(hass, "host-alpha-a") is not None
    assert hass.states.get("sensor.old_last_connected") is None


@pytest.mark.usefixtures("api", "frozen_now")
async def test_unselected_network_has_no_device(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Networks left out of the networks option get no device or hosts."""
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_STALE_MINUTES: 5, CONF_NETWORKS: ["net-a"]}
    )
    await setup_entry(hass, config_entry)

    assert _device(hass, "net-a") is not None
    assert _device(hass, "net-b") is None
    assert _device(hass, "host-alpha-b") is None
    assert _device(hass, "host-lighthouse-b") is None


@pytest.mark.usefixtures("api", "frozen_now")
async def test_network_deselected_removes_devices(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Narrowing the networks option removes the devices of the other networks."""
    await setup_entry(hass, config_entry)
    assert _device(hass, "host-alpha-b") is not None

    hass.config_entries.async_update_entry(
        config_entry, options={CONF_STALE_MINUTES: 5, CONF_NETWORKS: ["net-a"]}
    )
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert _device(hass, "net-b") is None
    assert _device(hass, "host-alpha-b") is None
    assert _device(hass, "host-alpha-a") is not None


@pytest.mark.usefixtures("frozen_now")
async def test_remove_config_entry_device(
    hass: HomeAssistant,
    hass_ws_client,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    api_whoami,
    api_networks,
    api_hosts,
) -> None:
    """Only devices no longer in Defined Networking can be deleted by hand."""
    assert await async_setup_component(hass, "config", {})
    mock_api(aioclient_mock, api_whoami, api_networks, api_hosts)
    await setup_entry(hass, config_entry)
    registry = dr.async_get(hass)
    client = await hass_ws_client(hass)

    async def remove(device: dr.DeviceEntry) -> bool:
        await client.send_json_auto_id(
            {
                "type": "config/device_registry/remove_config_entry",
                "config_entry_id": config_entry.entry_id,
                "device_id": device.id,
            }
        )
        return (await client.receive_json())["success"]

    assert await remove(_device(hass, "host-alpha-a")) is False
    assert await remove(_device(hass, "net-a")) is False

    orphan = registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "host-deleted")},
        name="deleted",
    )
    assert await remove(orphan) is True
    assert _device(hass, "host-deleted") is None
