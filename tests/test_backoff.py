"""Tests for the adaptive backoff when the Defined Networking API rate-limits us."""

from collections.abc import Iterator
from datetime import timedelta
import random
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.defined_networking.coordinator import DefinedCoordinator

from .conftest import (
    API_KEY,
    HOSTS_URL,
    NETWORKS_URL,
    WHOAMI_URL,
    entity_id_for,
    mock_api,
    setup_entry,
)

BASE = timedelta(seconds=60)
CAP = timedelta(minutes=15)


class _NoJitter:
    """A random source whose uniform(a, b) is the midpoint, i.e. no jitter."""

    def uniform(self, low: float, high: float) -> float:
        return (low + high) / 2


class _Jitter:
    """A random source whose uniform(a, b) always returns one fixed factor."""

    def __init__(self, factor: float) -> None:
        self.factor = factor

    def uniform(self, low: float, high: float) -> float:
        assert low <= self.factor <= high
        return self.factor


def _with_jitter(factor: float):
    return patch(
        "custom_components.defined_networking.coordinator.random.Random",
        return_value=_Jitter(factor),
    )


async def _refresh(
    coordinator: DefinedCoordinator, freezer: FrozenDateTimeFactory
) -> None:
    """Refresh once the scheduled interval has passed, as the timer would."""
    freezer.tick(coordinator.update_interval + timedelta(seconds=1))
    await coordinator.async_refresh()


@pytest.fixture
def no_jitter() -> Iterator[None]:
    """Schedule exactly the backoff interval, without random jitter."""
    with patch(
        "custom_components.defined_networking.coordinator.random.Random",
        return_value=_NoJitter(),
    ):
        yield


@pytest.fixture
def fixtures(api_whoami, api_networks, api_hosts) -> tuple[Any, Any, Any]:
    """Return the three API fixture bodies."""
    return api_whoami, api_networks, api_hosts


def _serve(aioclient_mock: AiohttpClientMocker, fixtures) -> None:
    aioclient_mock.clear_requests()
    mock_api(aioclient_mock, *fixtures)


def _rate_limit(
    aioclient_mock: AiohttpClientMocker, retry_after: str | None = None
) -> None:
    aioclient_mock.clear_requests()
    headers = {"Retry-After": retry_after} if retry_after else None
    aioclient_mock.get(NETWORKS_URL, status=429, headers=headers)
    aioclient_mock.get(HOSTS_URL, status=429, headers=headers)
    aioclient_mock.get(WHOAMI_URL, status=429, headers=headers)


async def _start(hass, config_entry, aioclient_mock, fixtures) -> DefinedCoordinator:
    mock_api(aioclient_mock, *fixtures)
    coordinator = await setup_entry(hass, config_entry)
    assert coordinator.poll_interval == BASE
    return coordinator


@pytest.mark.usefixtures("no_jitter")
async def test_backoff_doubles_on_rate_limit(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Each rate-limited refresh doubles the poll interval and logs one warning."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    caplog.clear()

    _rate_limit(aioclient_mock)
    await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == 2 * BASE
    assert coordinator.update_interval == 2 * BASE

    await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == 4 * BASE
    assert coordinator.update_interval == 4 * BASE

    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 2
    assert all(API_KEY not in r.getMessage() for r in warnings)


@pytest.mark.usefixtures("no_jitter")
async def test_backoff_honors_retry_after(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """A Retry-After longer than double the interval wins."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)

    _rate_limit(aioclient_mock, retry_after="300")
    await _refresh(coordinator, freezer)

    assert coordinator.poll_interval == timedelta(seconds=300)


@pytest.mark.usefixtures("no_jitter")
async def test_backoff_capped_at_15_minutes(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """Neither doubling nor a huge Retry-After goes past 15 minutes."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)

    _rate_limit(aioclient_mock)
    for _ in range(6):
        await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == CAP

    _rate_limit(aioclient_mock, retry_after="86400")
    await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == CAP


@pytest.mark.usefixtures("no_jitter")
async def test_backoff_recovers_after_three_successes(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """Three good refreshes in a row halve the interval, down to the base."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    _rate_limit(aioclient_mock)
    for _ in range(3):
        await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == 8 * BASE

    _serve(aioclient_mock, fixtures)
    for _ in range(2):
        await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == 8 * BASE
    await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == 4 * BASE

    # A failure in between resets the count of good refreshes.
    await _refresh(coordinator, freezer)
    await _refresh(coordinator, freezer)
    aioclient_mock.clear_requests()
    aioclient_mock.get(NETWORKS_URL, status=500)
    await _refresh(coordinator, freezer)
    _serve(aioclient_mock, fixtures)
    for _ in range(2):
        await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == 4 * BASE
    await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == 2 * BASE

    for _ in range(6):
        await _refresh(coordinator, freezer)
    assert coordinator.poll_interval == BASE
    assert coordinator.update_interval == BASE


@pytest.mark.usefixtures("no_jitter", "frozen_now")
async def test_rate_limited_keeps_entities_available(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """While rate-limited the last data stays on screen and entities stay available."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    before = coordinator.data
    connected = entity_id_for(hass, "binary_sensor", "host-alpha-a_connected")

    _rate_limit(aioclient_mock)
    await _refresh(coordinator, freezer)
    await hass.async_block_till_done()

    assert coordinator.data is before
    assert coordinator.rate_limited is True
    assert coordinator.last_update_success is True
    assert hass.states.get(connected).state not in (STATE_UNAVAILABLE, None)
    assert config_entry.state is ConfigEntryState.LOADED

    _serve(aioclient_mock, fixtures)
    await _refresh(coordinator, freezer)
    assert coordinator.rate_limited is False


async def test_rate_limited_first_refresh_fails(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """With no data yet a rate limit fails setup, to be retried."""
    _rate_limit(aioclient_mock, retry_after="30")

    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.usefixtures("no_jitter")
async def test_whoami_cached_two_requests_per_refresh(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """The organization is read once per load; refreshes read networks and hosts."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    assert aioclient_mock.call_count == 3

    _serve(aioclient_mock, fixtures)
    await _refresh(coordinator, freezer)

    urls = {str(call[1]).split("?")[0] for call in aioclient_mock.mock_calls}
    assert aioclient_mock.call_count == 2
    assert urls == {NETWORKS_URL, HOSTS_URL}
    assert coordinator.data.org.id == "org-test"

    # After an auth error the organization is read again.
    aioclient_mock.clear_requests()
    aioclient_mock.get(NETWORKS_URL, status=401)
    await _refresh(coordinator, freezer)
    _serve(aioclient_mock, fixtures)
    await _refresh(coordinator, freezer)
    assert aioclient_mock.call_count == 3


async def test_jitter_within_ten_percent(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """Every scheduled interval is the backoff interval within plus or minus 10%."""
    with patch(
        "custom_components.defined_networking.coordinator.random.Random",
        return_value=random.Random(1234),
    ):
        coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)

    seen = set()
    _serve(aioclient_mock, fixtures)
    for _ in range(5):
        await _refresh(coordinator, freezer)
        ratio = coordinator.update_interval / coordinator.poll_interval
        assert 0.9 <= ratio <= 1.1
        seen.add(coordinator.update_interval)
    _rate_limit(aioclient_mock)
    await _refresh(coordinator, freezer)
    ratio = coordinator.update_interval / coordinator.poll_interval
    assert coordinator.poll_interval == 2 * BASE
    assert 0.9 <= ratio <= 1.1
    assert len(seen) > 1


@pytest.mark.usefixtures("no_jitter", "frozen_now")
async def test_connected_judged_at_snapshot_time(
    hass: HomeAssistant,
    hass_ws_client,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """Kept data is judged at its fetch time, so hosts do not age into offline."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    connected = entity_id_for(hass, "binary_sensor", "host-alpha-a_connected")
    count = entity_id_for(hass, "sensor", "net-a_hosts_connected")
    count_before = hass.states.get(count).state
    assert hass.states.get(connected).state == "on"

    _rate_limit(aioclient_mock)
    await coordinator.async_refresh()
    freezer.tick(timedelta(minutes=10))
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert aioclient_mock.call_count == 2  # both rate-limited refreshes asked
    assert hass.states.get(connected).state == "on"
    assert hass.states.get(count).state == count_before
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "defined_networking/topology"})
    hosts = {h["id"]: h for h in (await client.receive_json())["result"]["hosts"]}
    assert hosts["host-alpha-a"]["connected"] is True


@pytest.mark.usefixtures("frozen_now")
async def test_jitter_never_before_retry_after(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """Jitter below 1 never schedules the next request before Retry-After."""
    with _with_jitter(0.9):
        coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)

    _rate_limit(aioclient_mock, retry_after="300")
    await coordinator.async_refresh()

    assert coordinator.poll_interval == timedelta(seconds=300)
    assert coordinator.update_interval == timedelta(seconds=300)


@pytest.mark.parametrize(
    ("factor", "rate_limits", "expected"),
    [(0.9, 0, BASE), (1.1, 5, CAP)],
    ids=["floor", "cap"],
)
@pytest.mark.usefixtures("frozen_now")
async def test_jittered_interval_stays_in_range(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
    factor: float,
    rate_limits: int,
    expected: timedelta,
) -> None:
    """Jitter never takes the schedule below 60 seconds or above 15 minutes."""
    with _with_jitter(factor):
        coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    _rate_limit(aioclient_mock)
    for _ in range(rate_limits):
        await _refresh(coordinator, freezer)
    if not rate_limits:
        _serve(aioclient_mock, fixtures)
        await _refresh(coordinator, freezer)

    assert coordinator.update_interval == expected


@pytest.mark.usefixtures("no_jitter", "frozen_now")
async def test_manual_refresh_skipped_during_backoff(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """A requested refresh inside the backoff window does not call the API."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    before = coordinator.data
    _rate_limit(aioclient_mock)
    await coordinator.async_refresh()
    assert aioclient_mock.call_count == 1

    _serve(aioclient_mock, fixtures)
    freezer.tick(timedelta(seconds=60))
    await coordinator.async_refresh()
    await coordinator.async_request_refresh()
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 0
    assert coordinator.data is before
    assert coordinator.rate_limited is True

    freezer.tick(timedelta(seconds=61))
    await coordinator.async_refresh()
    assert aioclient_mock.call_count == 2
    assert coordinator.rate_limited is False


@pytest.mark.usefixtures("no_jitter", "frozen_now")
async def test_scheduled_refresh_follows_backoff(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """The timer waits the backed-off interval: nothing at 0.85x, a refresh by 1.15x."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    _rate_limit(aioclient_mock)
    await coordinator.async_refresh()
    interval = coordinator.update_interval
    assert interval == 2 * BASE

    _serve(aioclient_mock, fixtures)
    freezer.tick(interval * 0.85)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 0

    freezer.tick(interval * 0.30)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 2
    assert coordinator.rate_limited is False


@pytest.mark.usefixtures("no_jitter", "frozen_now")
async def test_skipped_refresh_keeps_poll_schedule(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
) -> None:
    """A manual refresh skipped in the backoff window does not push the poll back."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    _rate_limit(aioclient_mock)
    await coordinator.async_refresh()
    assert coordinator.update_interval == 2 * BASE

    _serve(aioclient_mock, fixtures)
    freezer.tick(timedelta(seconds=60))
    await coordinator.async_refresh()  # skipped: 60 s before the next poll
    assert aioclient_mock.call_count == 0
    assert coordinator.update_interval == timedelta(seconds=60)

    freezer.tick(timedelta(seconds=65))  # about 125 s after the 429
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 2
    assert coordinator.rate_limited is False


@pytest.mark.usefixtures("no_jitter", "frozen_now")
async def test_skipped_refresh_after_failure_stays_failed(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    fixtures,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A skipped refresh after a failed attempt keeps reporting the failure."""
    coordinator = await _start(hass, config_entry, aioclient_mock, fixtures)
    before = coordinator.data
    _rate_limit(aioclient_mock)
    await coordinator.async_refresh()
    aioclient_mock.clear_requests()
    aioclient_mock.get(NETWORKS_URL, status=500)
    await _refresh(coordinator, freezer)
    assert coordinator.last_update_success is False
    caplog.clear()

    freezer.tick(timedelta(seconds=10))
    await coordinator.async_refresh()  # skipped inside the backoff window

    assert aioclient_mock.call_count == 1  # only the 500
    assert coordinator.last_update_success is False
    assert coordinator.data is before
    assert "recovered" not in caplog.text.lower()
