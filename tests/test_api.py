"""Tests for the Defined Networking API client."""

from datetime import UTC, datetime
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.defined_networking.api import (
    DefinedApiError,
    DefinedAuthError,
    DefinedClient,
    DefinedRateLimitError,
)
from custom_components.defined_networking.models import Network, Organization

API_KEY = "dnkey-test-secret"
WHOAMI_URL = "https://api.defined.net/v2/whoami"
HOSTS_URL = "https://api.defined.net/v2/hosts"
NETWORKS_URL = "https://api.defined.net/v2/networks"


def _client(hass: HomeAssistant) -> DefinedClient:
    return DefinedClient(async_get_clientsession(hass), API_KEY)


async def test_hosts_parsed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, api_hosts: dict[str, Any]
) -> None:
    """Hosts are parsed into Host models keyed by id."""
    aioclient_mock.get(HOSTS_URL, params={"pageSize": "500"}, json=api_hosts)

    hosts = await _client(hass).hosts()

    assert len(hosts) == 7
    alpha = hosts["host-alpha-a"]
    assert alpha.name == "alpha"
    assert alpha.network_id == "net-a"
    assert alpha.ip_addresses == ("100.100.0.10",)
    assert alpha.last_seen == datetime(2026, 12, 12, 20, 29, tzinfo=UTC)
    assert alpha.last_seen.utcoffset().total_seconds() == 0
    assert alpha.version == "1.1.0"
    assert (alpha.platform, alpha.os) == ("darwin", "macOS 27.2")
    assert (alpha.is_lighthouse, alpha.is_relay, alpha.is_blocked) == (
        False,
        False,
        False,
    )
    assert hosts["host-lighthouse-a"].is_lighthouse is True
    assert hosts["host-blocked"].is_blocked is True
    assert hosts["host-old"].update_available is True

    _, url, _, headers = aioclient_mock.mock_calls[0]
    assert url.query["pageSize"] == "500"
    assert headers["Authorization"] == f"Bearer {API_KEY}"


async def test_never_seen_host(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, api_hosts: dict[str, Any]
) -> None:
    """A host that never checked in has null metadata."""
    aioclient_mock.get(HOSTS_URL, json=api_hosts)

    never = (await _client(hass).hosts())["host-never"]

    assert never.last_seen is None
    assert never.version is None
    assert never.platform is None
    assert never.os is None
    assert never.update_available is False


async def test_pagination_follows_cursor(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, api_hosts: dict[str, Any]
) -> None:
    """The client follows nextCursor while hasNextPage is true."""
    first = {
        "data": api_hosts["data"][:4],
        "metadata": {
            "hasNextPage": True,
            "hasPrevPage": False,
            "nextCursor": "cur-2",
            "prevCursor": None,
        },
    }
    second = {
        "data": api_hosts["data"][4:],
        "metadata": {
            "hasNextPage": False,
            "hasPrevPage": True,
            "nextCursor": None,
            "prevCursor": "cur-1",
        },
    }
    # The mocker answers with the first match, so the cursor mock goes first.
    aioclient_mock.get(HOSTS_URL, params={"cursor": "cur-2"}, json=second)
    aioclient_mock.get(HOSTS_URL, json=first)

    hosts = await _client(hass).hosts()

    assert len(hosts) == 7
    assert aioclient_mock.call_count == 2
    first_url = aioclient_mock.mock_calls[0][1]
    second_url = aioclient_mock.mock_calls[1][1]
    assert "cursor" not in first_url.query
    assert second_url.query["cursor"] == "cur-2"
    assert second_url.query["pageSize"] == "500"


@pytest.mark.parametrize("status", [401, 403])
async def test_auth_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int
) -> None:
    """401 and 403 raise DefinedAuthError without leaking the key."""
    aioclient_mock.get(WHOAMI_URL, status=status, json={"errors": []})

    with pytest.raises(DefinedAuthError) as err:
        await _client(hass).whoami()

    assert API_KEY not in str(err.value)


async def test_rate_limited(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """429 raises DefinedRateLimitError."""
    aioclient_mock.get(HOSTS_URL, status=429, json={"errors": []})

    with pytest.raises(DefinedRateLimitError):
        await _client(hass).hosts()


async def test_server_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Any other error status raises DefinedApiError."""
    aioclient_mock.get(NETWORKS_URL, status=500, text="boom")

    with pytest.raises(DefinedApiError) as err:
        await _client(hass).networks()

    assert not isinstance(err.value, DefinedAuthError | DefinedRateLimitError)


@pytest.mark.parametrize(
    "exc", [TimeoutError(), aiohttp.ClientConnectionError("connection reset")]
)
async def test_timeout_update_failed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, exc: Exception
) -> None:
    """A timeout or connection failure raises DefinedApiError."""
    aioclient_mock.get(HOSTS_URL, exc=exc)

    with pytest.raises(DefinedApiError):
        await _client(hass).hosts()


async def test_only_get_requests(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    api_whoami: dict[str, Any],
    api_networks: dict[str, Any],
    api_hosts: dict[str, Any],
) -> None:
    """snapshot() reads whoami, networks and hosts using only GET."""
    aioclient_mock.get(WHOAMI_URL, json=api_whoami)
    aioclient_mock.get(NETWORKS_URL, json=api_networks)
    aioclient_mock.get(HOSTS_URL, json=api_hosts)

    snapshot = await _client(hass).snapshot()

    assert snapshot.org == Organization(id="org-test", name="Test Org")
    assert snapshot.networks == {
        "net-a": Network(id="net-a", name="Network A", cidrs=("100.100.0.0/22",)),
        "net-b": Network(id="net-b", name="Network B", cidrs=("100.101.0.0/24",)),
    }
    assert len(snapshot.hosts) == 7
    assert aioclient_mock.call_count == 3
    assert {method.lower() for method, *_ in aioclient_mock.mock_calls} == {"get"}
