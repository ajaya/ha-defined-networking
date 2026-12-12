"""Tests for the Defined Networking API client."""

import copy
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


def _hosts_body(*items: dict[str, Any]) -> dict[str, Any]:
    return {
        "data": list(items),
        "metadata": {
            "hasNextPage": False,
            "hasPrevPage": False,
            "nextCursor": None,
            "prevCursor": None,
        },
    }


async def test_update_available_null_is_false(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, api_hosts: dict[str, Any]
) -> None:
    """A null updateAvailable reads as False."""
    item = copy.deepcopy(api_hosts["data"][0])
    item["metadata"]["updateAvailable"] = None
    aioclient_mock.get(HOSTS_URL, json=_hosts_body(item))

    host = (await _client(hass).hosts())[item["id"]]

    assert host.update_available is False


async def test_metadata_null_host(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, api_hosts: dict[str, Any]
) -> None:
    """A host whose metadata is null parses with empty metadata."""
    item = copy.deepcopy(api_hosts["data"][0])
    item["metadata"] = None
    aioclient_mock.get(HOSTS_URL, json=_hosts_body(item))

    host = (await _client(hass).hosts())[item["id"]]

    assert (host.last_seen, host.version, host.platform, host.os) == (
        None,
        None,
        None,
        None,
    )
    assert host.update_available is False


def _missing_id(item: dict[str, Any]) -> None:
    del item["id"]


def _bad_timestamp(item: dict[str, Any]) -> None:
    item["metadata"]["lastSeenAt"] = "not-a-time"


@pytest.mark.parametrize("corrupt", [_missing_id, _bad_timestamp])
async def test_malformed_response_raises_api_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    api_hosts: dict[str, Any],
    corrupt: Any,
) -> None:
    """A host body that cannot be parsed raises DefinedApiError."""
    item = copy.deepcopy(api_hosts["data"][0])
    corrupt(item)
    aioclient_mock.get(HOSTS_URL, json=_hosts_body(item))

    with pytest.raises(DefinedApiError, match="Unexpected API response"):
        await _client(hass).hosts()


@pytest.mark.parametrize(
    ("body", "url"),
    [
        ("not json", WHOAMI_URL),
        ('{"data": {}}', WHOAMI_URL),
        (
            '{"data": [{"id": "net-a"}], "metadata": {"hasNextPage": false}}',
            NETWORKS_URL,
        ),
    ],
)
async def test_malformed_body_raises_api_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, body: str, url: str
) -> None:
    """Non-JSON or incomplete whoami/networks bodies raise DefinedApiError."""
    aioclient_mock.get(url, text=body)
    client = _client(hass)
    call = client.whoami if url == WHOAMI_URL else client.networks

    with pytest.raises(DefinedApiError, match="Unexpected API response"):
        await call()


@pytest.mark.parametrize("next_cursor", [None, "", "cur-1"])
async def test_pagination_cursor_loop_guard(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    api_hosts: dict[str, Any],
    next_cursor: str | None,
) -> None:
    """A missing or repeated nextCursor raises instead of looping."""
    looping = {
        "data": api_hosts["data"][:1],
        "metadata": {
            "hasNextPage": True,
            "hasPrevPage": False,
            "nextCursor": next_cursor,
            "prevCursor": None,
        },
    }
    aioclient_mock.get(HOSTS_URL, json=looping)

    with pytest.raises(DefinedApiError, match="bad page cursor"):
        await _client(hass).hosts()

    assert aioclient_mock.call_count == (2 if next_cursor else 1)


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

    with pytest.raises(DefinedRateLimitError) as err:
        await _client(hass).hosts()

    assert err.value.retry_after is None


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("120", 120.0),
        ("0", 0.0),
        ("-5", None),
        ("soon", None),
        ("Sat, 12 Dec 2026 20:32:00 GMT", 120.0),
        ("Sat, 12 Dec 2026 20:29:00 GMT", 0.0),
        ("Sat, 12 Dec 2026 20:31:00 -0000", 60.0),
    ],
)
@pytest.mark.freeze_time("2026-12-12T20:30:00Z")
async def test_rate_limited_retry_after(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    header: str,
    expected: float | None,
) -> None:
    """429 carries the Retry-After wait in seconds (delta or HTTP date)."""
    aioclient_mock.get(
        HOSTS_URL, status=429, json={"errors": []}, headers={"Retry-After": header}
    )

    with pytest.raises(DefinedRateLimitError) as err:
        await _client(hass).hosts()

    assert err.value.retry_after == expected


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


def _page(data: Any, metadata: Any) -> dict[str, Any]:
    return {"data": data, "metadata": metadata}


@pytest.mark.parametrize(
    "body",
    [
        _page({"id": "x"}, {"hasNextPage": False}),
        _page(None, {"hasNextPage": False}),
        _page([], {"hasNextPage": "false"}),
        _page([], {"hasNextPage": 1}),
        _page([], {"hasNextPage": True, "nextCursor": 5}),
        _page([], ["hasNextPage"]),
        _page([], "metadata"),
    ],
    ids=[
        "data-dict",
        "data-null",
        "has-next-str",
        "has-next-int",
        "cursor-int",
        "metadata-list",
        "metadata-str",
    ],
)
async def test_malformed_page_raises_api_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, body: dict[str, Any]
) -> None:
    """A page whose data or metadata has the wrong shape raises DefinedApiError."""
    aioclient_mock.get(HOSTS_URL, json=body)

    with pytest.raises(DefinedApiError):
        await _client(hass).hosts()


async def test_page_without_metadata_is_last_page(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, api_hosts: dict[str, Any]
) -> None:
    """A null metadata object means there is no further page."""
    aioclient_mock.get(HOSTS_URL, json=_page(api_hosts["data"][:1], None))

    hosts = await _client(hass).hosts()

    assert list(hosts) == [api_hosts["data"][0]["id"]]


async def test_timestamp_normalized_to_utc(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, api_hosts: dict[str, Any]
) -> None:
    """A lastSeenAt with a non-UTC offset is converted to UTC."""
    item = copy.deepcopy(api_hosts["data"][0])
    item["metadata"]["lastSeenAt"] = "2026-12-12T21:29:00+01:00"
    aioclient_mock.get(HOSTS_URL, json=_hosts_body(item))

    host = (await _client(hass).hosts())[item["id"]]

    assert host.last_seen == datetime(2026, 12, 12, 20, 29, tzinfo=UTC)
    assert host.last_seen.tzinfo is UTC


def _set_meta(key: str, value: Any) -> Any:
    def corrupt(item: dict[str, Any]) -> None:
        item["metadata"][key] = value

    corrupt.__name__ = f"meta_{key}_{value!r}"
    return corrupt


def _set(key: str, value: Any) -> Any:
    def corrupt(item: dict[str, Any]) -> None:
        item[key] = value

    corrupt.__name__ = f"{key}_{value!r}"
    return corrupt


@pytest.mark.parametrize(
    "corrupt",
    [
        _set_meta("lastSeenAt", "2026-12-12T20:29:00"),
        _set_meta("lastSeenAt", 1765571340),
        _set_meta("updateAvailable", "false"),
        _set_meta("updateAvailable", 1),
        _set("metadata", "none"),
        _set("isLighthouse", "true"),
        _set("isLighthouse", None),
        _set("isRelay", 0),
        _set("isBlocked", "no"),
        _set("ipAddresses", "100.100.0.10"),
        _set("ipAddresses", [1]),
        _set("ipAddresses", None),
    ],
    ids=lambda corrupt: corrupt.__name__,
)
async def test_wrong_host_field_types_raise_api_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    api_hosts: dict[str, Any],
    corrupt: Any,
) -> None:
    """Host fields of the wrong type raise DefinedApiError instead of coercing."""
    item = copy.deepcopy(api_hosts["data"][0])
    corrupt(item)
    aioclient_mock.get(HOSTS_URL, json=_hosts_body(item))

    with pytest.raises(DefinedApiError, match="Unexpected API response"):
        await _client(hass).hosts()


@pytest.mark.parametrize("cidrs", ["100.100.0.0/22", [22], None])
async def test_wrong_network_cidrs_raise_api_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, cidrs: Any
) -> None:
    """Network cidrs must be a list of strings."""
    body = _page(
        [{"id": "net-a", "name": "Network A", "cidrs": cidrs}], {"hasNextPage": False}
    )
    aioclient_mock.get(NETWORKS_URL, json=body)

    with pytest.raises(DefinedApiError, match="Unexpected API response"):
        await _client(hass).networks()
