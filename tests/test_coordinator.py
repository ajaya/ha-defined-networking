"""Tests for setup, unload and the Defined Networking coordinator."""

from dataclasses import replace
from datetime import timedelta

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.defined_networking import DefinedRuntimeData
from custom_components.defined_networking.api import DefinedClient
from custom_components.defined_networking.const import (
    CONF_NETWORKS,
    CONF_STALE_MINUTES,
    DOMAIN,
)
from custom_components.defined_networking.coordinator import DefinedCoordinator

from .conftest import HOSTS_URL, NETWORKS_URL, WHOAMI_URL, mock_api


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> DefinedCoordinator:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry.runtime_data.coordinator


def _reauth_flows(hass: HomeAssistant) -> list:
    return [
        flow
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        if flow["context"]["source"] == SOURCE_REAUTH
    ]


@pytest.mark.usefixtures("api")
async def test_setup_and_unload(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """The entry loads with a client and a refreshed coordinator, then unloads."""
    coordinator = await _setup(hass, config_entry)

    assert isinstance(config_entry.runtime_data, DefinedRuntimeData)
    assert isinstance(config_entry.runtime_data.client, DefinedClient)
    assert coordinator.config_entry is config_entry
    assert coordinator.poll_interval == timedelta(seconds=60)
    assert 54 <= coordinator.update_interval.total_seconds() <= 66
    assert coordinator.data.org.id == "org-test"
    assert set(coordinator.data.networks) == {"net-a", "net-b"}
    assert len(coordinator.data.hosts) == 7

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_retries_when_api_down(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """An unreachable API on first refresh puts the entry in setup retry."""
    aioclient_mock.get(WHOAMI_URL, status=500)

    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert _reauth_flows(hass) == []


async def test_setup_auth_failure_starts_reauth(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A rejected key at setup fails setup and asks for a new key."""
    aioclient_mock.get(WHOAMI_URL, status=401)

    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert len(_reauth_flows(hass)) == 1


async def test_auth_failure_starts_reauth(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    api_whoami,
    api_networks,
    api_hosts,
) -> None:
    """A key revoked after setup fails the refresh and starts a reauth flow."""
    mock_api(aioclient_mock, api_whoami, api_networks, api_hosts)
    coordinator = await _setup(hass, config_entry)

    aioclient_mock.clear_requests()
    # whoami is cached after setup, so the revoked key shows on networks.
    aioclient_mock.get(NETWORKS_URL, status=403)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is False
    flows = _reauth_flows(hass)
    assert len(flows) == 1
    assert flows[0]["context"]["entry_id"] == config_entry.entry_id


async def test_rate_limited_keeps_data(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    api_whoami,
    api_networks,
    api_hosts,
) -> None:
    """A 429 keeps the last data as a successful refresh and asks for no key."""
    mock_api(aioclient_mock, api_whoami, api_networks, api_hosts)
    coordinator = await _setup(hass, config_entry)
    before = coordinator.data
    assert coordinator.rate_limited is False

    aioclient_mock.clear_requests()
    aioclient_mock.get(NETWORKS_URL, status=429, headers={"Retry-After": "30"})
    aioclient_mock.get(HOSTS_URL, params={"pageSize": "500"}, json=api_hosts)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is True
    assert coordinator.rate_limited is True
    assert coordinator.data is before
    assert _reauth_flows(hass) == []
    assert config_entry.state is ConfigEntryState.LOADED


@pytest.mark.usefixtures("api", "frozen_now")
async def test_is_connected(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Connected means not blocked and seen within stale_minutes."""
    coordinator = await _setup(hass, config_entry)
    hosts = coordinator.data.hosts

    assert coordinator.is_connected(hosts["host-alpha-a"]) is True
    assert coordinator.is_connected(hosts["host-lighthouse-a"]) is True
    assert coordinator.is_connected(hosts["host-old"]) is False
    assert coordinator.is_connected(hosts["host-never"]) is False
    assert coordinator.is_connected(hosts["host-blocked"]) is False

    now = dt_util.utcnow()
    six_min = replace(hosts["host-alpha-a"], last_seen=now - timedelta(minutes=6))
    five_min = replace(hosts["host-alpha-a"], last_seen=now - timedelta(minutes=5))
    assert coordinator.is_connected(six_min) is False
    assert coordinator.is_connected(five_min) is True


@pytest.mark.usefixtures("api", "frozen_now")
async def test_is_connected_uses_stale_minutes_option(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """A longer stale_minutes option keeps an older host connected."""
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_STALE_MINUTES: 10, CONF_NETWORKS: []}
    )
    coordinator = await _setup(hass, config_entry)
    alpha = coordinator.data.hosts["host-alpha-a"]
    now = dt_util.utcnow()

    assert coordinator.is_connected(
        replace(alpha, last_seen=now - timedelta(minutes=6))
    )
    assert not coordinator.is_connected(
        replace(alpha, last_seen=now - timedelta(minutes=11))
    )


@pytest.mark.usefixtures("api", "frozen_now")
@pytest.mark.parametrize(
    ("ahead", "connected"),
    [
        (timedelta(minutes=1), True),
        (timedelta(minutes=5), True),
        (timedelta(minutes=6), False),
        (timedelta(hours=2), False),
    ],
)
async def test_future_last_seen_within_window(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    ahead: timedelta,
    connected: bool,
) -> None:
    """A lastSeenAt ahead of now counts as connected only within stale_minutes."""
    coordinator = await _setup(hass, config_entry)
    alpha = coordinator.data.hosts["host-alpha-a"]
    future = replace(alpha, last_seen=dt_util.utcnow() + ahead)

    assert coordinator.is_connected(future) is connected


@pytest.mark.usefixtures("api")
async def test_visible_hosts_all_networks_by_default(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """With no network selection every host is visible."""
    coordinator = await _setup(hass, config_entry)

    assert len(coordinator.visible_hosts()) == 7


@pytest.mark.usefixtures("api")
async def test_visible_hosts_filtered_by_networks(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """The networks option limits the visible hosts to those networks."""
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_STALE_MINUTES: 5, CONF_NETWORKS: ["net-a"]}
    )
    coordinator = await _setup(hass, config_entry)

    visible = coordinator.visible_hosts()
    assert {h.network_id for h in visible} == {"net-a"}
    assert {h.id for h in visible} == {
        "host-lighthouse-a",
        "host-alpha-a",
        "host-never",
        "host-old",
        "host-blocked",
    }


@pytest.mark.usefixtures("api")
async def test_selected_networks_all_gone_shows_none(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """If no selected network exists any more, no network or host is shown."""
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_STALE_MINUTES: 5, CONF_NETWORKS: ["net-gone"]}
    )
    coordinator = await _setup(hass, config_entry)

    assert coordinator.visible_hosts() == []
    assert coordinator.visible_networks() == []
    assert hass.states.async_all("sensor") == []
    assert hass.states.async_all("binary_sensor") == []


@pytest.mark.usefixtures("api")
async def test_selected_networks_all_gone_warns_once(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The gone-selection warning is logged once, not on every lookup."""
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_STALE_MINUTES: 5, CONF_NETWORKS: ["net-gone"]}
    )
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data.coordinator
    coordinator.visible_hosts()
    coordinator.visible_networks()
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    warnings = [
        record
        for record in caplog.records
        if record.levelname == "WARNING" and "net-gone" in record.getMessage()
    ]
    assert len(warnings) == 1


@pytest.mark.usefixtures("api")
async def test_visible_networks_ignores_missing_selection(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """A selection mixing a gone and a live network keeps only the live one."""
    hass.config_entries.async_update_entry(
        config_entry,
        options={CONF_STALE_MINUTES: 5, CONF_NETWORKS: ["net-gone", "net-b"]},
    )
    coordinator = await _setup(hass, config_entry)

    assert {n.id for n in coordinator.visible_networks()} == {"net-b"}
    assert {h.network_id for h in coordinator.visible_hosts()} == {"net-b"}
