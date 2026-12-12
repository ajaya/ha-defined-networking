"""Tests for the Defined Networking topology websocket command."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.defined_networking.const import DOMAIN

from .conftest import NETWORKS_URL, WHOAMI_URL, setup_entry


@pytest.mark.usefixtures("api", "frozen_now")
async def test_topology_payload(
    hass: HomeAssistant, hass_ws_client, config_entry: MockConfigEntry
) -> None:
    """The topology lists every visible network and host with its status."""
    await setup_entry(hass, config_entry)
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": "defined_networking/topology"})
    msg = await client.receive_json()

    assert msg["success"], msg
    result = msg["result"]
    assert result["generated_at"] == "2026-12-12T20:30:00+00:00"
    assert result["stale"] is False
    assert result["rate_limited"] is False
    assert result["last_success"] == "2026-12-12T20:30:00+00:00"

    registry = dr.async_get(hass)
    net_a = registry.async_get_device_by_identifier(
        (DOMAIN, "net-a"), config_entry.entry_id
    )
    assert result["networks"] == [
        {
            "id": "net-a",
            "name": "Network A",
            "cidrs": ["100.100.0.0/22"],
            "device_id": net_a.id,
        },
        {
            "id": "net-b",
            "name": "Network B",
            "cidrs": ["100.101.0.0/24"],
            "device_id": registry.async_get_device_by_identifier(
                (DOMAIN, "net-b"), config_entry.entry_id
            ).id,
        },
    ]

    hosts = {host["id"]: host for host in result["hosts"]}
    assert len(hosts) == 7
    alpha = hosts["host-alpha-a"]
    assert alpha == {
        "id": "host-alpha-a",
        "name": "alpha",
        "network_id": "net-a",
        "ip_addresses": ["100.100.0.10"],
        "is_lighthouse": False,
        "is_relay": False,
        "is_blocked": False,
        "connected": True,
        "last_seen": "2026-12-12T20:29:00+00:00",
        "version": "1.1.0",
        "platform": "darwin",
        "os": "macOS 27.2",
        "update_available": False,
        "device_id": registry.async_get_device_by_identifier(
            (DOMAIN, "host-alpha-a"), config_entry.entry_id
        ).id,
    }

    never = hosts["host-never"]
    assert never["last_seen"] is None
    assert never["connected"] is False
    assert never["version"] is None
    assert hosts["host-blocked"]["connected"] is False
    assert hosts["host-blocked"]["is_blocked"] is True
    assert hosts["host-old"]["connected"] is False
    assert hosts["host-old"]["update_available"] is True
    assert hosts["host-lighthouse-a"]["is_lighthouse"] is True


@pytest.mark.usefixtures("api", "frozen_now")
async def test_topology_for_one_entry(
    hass: HomeAssistant, hass_ws_client, config_entry: MockConfigEntry
) -> None:
    """An entry_id limits the topology to that entry."""
    await setup_entry(hass, config_entry)
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {"type": "defined_networking/topology", "entry_id": config_entry.entry_id}
    )
    msg = await client.receive_json()

    assert msg["success"], msg
    assert {network["id"] for network in msg["result"]["networks"]} == {
        "net-a",
        "net-b",
    }


@pytest.mark.usefixtures("api", "frozen_now")
async def test_topology_unknown_entry(
    hass: HomeAssistant, hass_ws_client, config_entry: MockConfigEntry
) -> None:
    """An entry_id that is not a loaded Defined Networking entry is not found."""
    await setup_entry(hass, config_entry)
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {"type": "defined_networking/topology", "entry_id": "missing"}
    )
    msg = await client.receive_json()

    assert not msg["success"]
    assert msg["error"]["code"] == "not_found"


async def test_topology_without_entries(hass: HomeAssistant, hass_ws_client) -> None:
    """Without a loaded entry the topology is empty, not an error."""
    from homeassistant.setup import async_setup_component

    from custom_components.defined_networking.websocket import async_setup_websocket

    assert await async_setup_component(hass, "websocket_api", {})
    async_setup_websocket(hass)
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": "defined_networking/topology"})
    msg = await client.receive_json()

    assert msg["success"], msg
    assert msg["result"]["networks"] == []
    assert msg["result"]["hosts"] == []


@pytest.mark.usefixtures("api", "frozen_now")
async def test_topology_on_core_without_lookup_by_identifier(
    hass: HomeAssistant,
    hass_ws_client,
    config_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Older cores without async_get_device_by_identifier use async_get_device."""
    await setup_entry(hass, config_entry)
    registry = dr.async_get(hass)
    expected = registry.async_get_device_by_identifier(
        (DOMAIN, "host-alpha-a"), config_entry.entry_id
    ).id

    # Emulate the older core: no per-entry lookup, and no deprecation report.
    monkeypatch.delattr(dr.DeviceRegistry, "async_get_device_by_identifier")
    monkeypatch.setattr(dr, "report_usage", lambda *args, **kwargs: None)
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": "defined_networking/topology"})
    msg = await client.receive_json()

    assert msg["success"], msg
    hosts = {host["id"]: host for host in msg["result"]["hosts"]}
    assert hosts["host-alpha-a"]["device_id"] == expected
    assert all(network["device_id"] for network in msg["result"]["networks"])


@pytest.mark.usefixtures("api", "frozen_now")
async def test_topology_requires_admin(
    hass: HomeAssistant,
    hass_ws_client,
    hass_read_only_access_token: str,
    config_entry: MockConfigEntry,
) -> None:
    """A non-admin user cannot read the topology."""
    await setup_entry(hass, config_entry)
    client = await hass_ws_client(hass, hass_read_only_access_token)

    await client.send_json_auto_id({"type": "defined_networking/topology"})
    msg = await client.receive_json()

    assert not msg["success"]
    assert msg["error"]["code"] == "unauthorized"


@pytest.mark.usefixtures("frozen_now")
async def test_topology_stale_after_failed_refresh(
    hass: HomeAssistant,
    hass_ws_client,
    config_entry: MockConfigEntry,
    api,
) -> None:
    """After a failed refresh the topology is marked stale with the last success."""
    coordinator = await setup_entry(hass, config_entry)
    aioclient_mock = api
    aioclient_mock.clear_requests()
    aioclient_mock.get(WHOAMI_URL, status=500)
    await coordinator.async_refresh()
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": "defined_networking/topology"})
    msg = await client.receive_json()

    assert msg["success"], msg
    assert msg["result"]["stale"] is True
    assert msg["result"]["rate_limited"] is False
    assert msg["result"]["last_success"] == "2026-12-12T20:30:00+00:00"
    assert len(msg["result"]["hosts"]) == 7


@pytest.mark.usefixtures("frozen_now")
async def test_topology_stale_while_rate_limited(
    hass: HomeAssistant,
    hass_ws_client,
    config_entry: MockConfigEntry,
    api,
) -> None:
    """While the API rate-limits us the kept data is reported as stale."""
    coordinator = await setup_entry(hass, config_entry)
    api.clear_requests()
    api.get(NETWORKS_URL, status=429)
    await coordinator.async_refresh()
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": "defined_networking/topology"})
    msg = await client.receive_json()

    assert msg["success"], msg
    assert coordinator.last_update_success is True
    assert msg["result"]["stale"] is True
    assert msg["result"]["rate_limited"] is True
    assert msg["result"]["last_success"] == "2026-12-12T20:30:00+00:00"
