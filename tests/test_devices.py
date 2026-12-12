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

from custom_components.defined_networking import async_remove_config_entry_device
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
                "type": "config/device_registry/remove",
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


async def test_remove_device_without_runtime_data(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """An entry that never set up allows its devices to be removed."""
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "host-alpha-a")},
        name="alpha",
    )

    assert await async_remove_config_entry_device(hass, config_entry, device) is True


async def _refresh_with(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    coordinator,
    whoami,
    networks,
    hosts,
) -> None:
    aioclient_mock.clear_requests()
    mock_api(aioclient_mock, whoami, networks, hosts)
    await coordinator.async_refresh()
    await hass.async_block_till_done()


def _has_entity(hass: HomeAssistant, platform: str, unique_id: str) -> bool:
    from homeassistant.helpers import entity_registry as er

    return (
        er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id) is not None
    )


@pytest.mark.usefixtures("frozen_now")
async def test_host_added_after_setup_gets_entities(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    api_whoami,
    api_networks,
    api_hosts,
) -> None:
    """A host enrolled after setup gets a device and entities on the next refresh."""
    mock_api(aioclient_mock, api_whoami, api_networks, api_hosts)
    coordinator = await setup_entry(hass, config_entry)
    assert not _has_entity(hass, "sensor", "host-new_last_connected")

    more = copy.deepcopy(api_hosts)
    new = copy.deepcopy(next(h for h in more["data"] if h["id"] == "host-alpha-a"))
    new.update(id="host-new", name="newbie", ipAddresses=["100.100.0.20"])
    more["data"].append(new)
    await _refresh_with(
        hass, aioclient_mock, coordinator, api_whoami, api_networks, more
    )

    new_device = _device(hass, "host-new")
    assert new_device is not None
    assert new_device.via_device_id == _device(hass, "net-a").id
    state = hass.states.get(entity_id_for(hass, "sensor", "host-new_last_connected"))
    assert state.state == "2026-12-12T20:29:00+00:00"
    connected = entity_id_for(hass, "binary_sensor", "host-new_connected")
    assert hass.states.get(connected).state == "on"
    assert (
        hass.states.get(entity_id_for(hass, "sensor", "net-a_hosts_total")).state == "6"
    )


@pytest.mark.usefixtures("frozen_now")
async def test_removed_host_returns_gets_entities(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    api_whoami,
    api_networks,
    api_hosts,
) -> None:
    """A host that disappears and comes back gets its device and entities again."""
    mock_api(aioclient_mock, api_whoami, api_networks, api_hosts)
    coordinator = await setup_entry(hass, config_entry)

    fewer = copy.deepcopy(api_hosts)
    fewer["data"] = [h for h in fewer["data"] if h["id"] != "host-old"]
    await _refresh_with(
        hass, aioclient_mock, coordinator, api_whoami, api_networks, fewer
    )
    assert _device(hass, "host-old") is None
    assert not _has_entity(hass, "sensor", "host-old_client_version")

    await _refresh_with(
        hass, aioclient_mock, coordinator, api_whoami, api_networks, api_hosts
    )
    assert _device(hass, "host-old") is not None
    version = entity_id_for(hass, "sensor", "host-old_client_version")
    assert hass.states.get(version).state == "0.9.0"
    update = entity_id_for(hass, "binary_sensor", "host-old_update_available")
    assert hass.states.get(update).state == "on"
