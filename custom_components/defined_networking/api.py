"""Read-only client for the Defined Networking API (GET requests only)."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

import aiohttp

from .const import API_BASE
from .models import Host, Network, Organization, Snapshot

PAGE_SIZE = 500
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)


class DefinedApiError(Exception):
    """The API could not be reached or answered with an error."""


class DefinedAuthError(DefinedApiError):
    """The API key was rejected (HTTP 401 or 403)."""


class DefinedRateLimitError(DefinedApiError):
    """The API rate limit was hit (HTTP 429)."""


class DefinedClient:
    """Client for the Defined Networking v2 API."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        """Store the shared session and the API key."""
        self._session = session
        self._headers = {"Authorization": f"Bearer {api_key}"}

    async def whoami(self) -> Organization:
        """Return the organization the API key belongs to."""
        with _parsing():
            org = (await self._get("/v2/whoami"))["data"]["organization"]
            return Organization(id=org["id"], name=org["name"])

    async def networks(self) -> dict[str, Network]:
        """Return all networks keyed by id."""
        with _parsing():
            return {
                item["id"]: Network(
                    id=item["id"], name=item["name"], cidrs=tuple(item["cidrs"])
                )
                for item in await self._get_all("/v2/networks")
            }

    async def hosts(self) -> dict[str, Host]:
        """Return all hosts keyed by id."""
        with _parsing():
            return {
                item["id"]: _host(item) for item in await self._get_all("/v2/hosts")
            }

    async def snapshot(self) -> Snapshot:
        """Return the organization, its networks and its hosts."""
        return Snapshot(
            org=await self.whoami(),
            networks=await self.networks(),
            hosts=await self.hosts(),
        )

    async def _get_all(self, path: str) -> list[dict[str, Any]]:
        """Return every item of a paginated list, following nextCursor."""
        items: list[dict[str, Any]] = []
        params: dict[str, Any] = {"pageSize": PAGE_SIZE}
        seen: set[str] = set()
        while True:
            body = await self._get(path, params)
            items.extend(body["data"])
            metadata = body["metadata"]
            if not metadata["hasNextPage"]:
                return items
            cursor = metadata["nextCursor"]
            if not cursor or cursor in seen:
                raise DefinedApiError(f"GET {path} returned a bad page cursor")
            seen.add(cursor)
            params = {"pageSize": PAGE_SIZE, "cursor": cursor}

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """GET a path and return the decoded JSON body."""
        try:
            async with self._session.get(
                f"{API_BASE}{path}",
                params=params,
                headers=self._headers,
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                if resp.status in (401, 403):
                    raise DefinedAuthError(f"API key rejected (HTTP {resp.status})")
                if resp.status == 429:
                    raise DefinedRateLimitError("Rate limited (HTTP 429)")
                if resp.status >= 400:
                    raise DefinedApiError(f"GET {path} failed (HTTP {resp.status})")
                return await resp.json()
        except TimeoutError as err:
            raise DefinedApiError(f"GET {path} timed out") from err
        except aiohttp.ClientError as err:
            raise DefinedApiError(f"GET {path} failed: {err}") from err


@contextmanager
def _parsing() -> Iterator[None]:
    """Turn a malformed response body into DefinedApiError."""
    try:
        yield
    except (KeyError, TypeError, ValueError) as err:
        raise DefinedApiError("Unexpected API response") from err


def _host(item: dict[str, Any]) -> Host:
    """Build a Host from an API host object; every metadata field is nullable."""
    meta = item.get("metadata") or {}
    last_seen = meta.get("lastSeenAt")
    return Host(
        id=item["id"],
        name=item["name"],
        network_id=item["networkID"],
        ip_addresses=tuple(item["ipAddresses"]),
        is_lighthouse=item["isLighthouse"],
        is_relay=item["isRelay"],
        is_blocked=item["isBlocked"],
        last_seen=datetime.fromisoformat(last_seen) if last_seen else None,
        version=meta.get("version"),
        platform=meta.get("platform"),
        os=meta.get("os"),
        update_available=bool(meta.get("updateAvailable")),
    )
