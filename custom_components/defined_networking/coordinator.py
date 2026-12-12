"""Data update coordinator for the Defined Networking integration."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import random
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import DefinedApiError, DefinedAuthError, DefinedClient, DefinedRateLimitError
from .const import (
    CONF_NETWORKS,
    CONF_STALE_MINUTES,
    DEFAULT_STALE_MINUTES,
    DOMAIN,
    SCAN_INTERVAL,
)
from .models import Host, Network, Organization, Snapshot

if TYPE_CHECKING:
    from . import DefinedConfigEntry

_LOGGER = logging.getLogger(__name__)

# Adaptive backoff on HTTP 429: double (or honour Retry-After) up to the cap, and
# halve again after RECOVERY_SUCCESSES good refreshes in a row.
MAX_INTERVAL = timedelta(minutes=15)
RECOVERY_SUCCESSES = 3
JITTER = 0.1
# A scheduled refresh can fire a moment before the planned time; it still counts.
SCHEDULE_GRACE = timedelta(seconds=5)


class DefinedCoordinator(DataUpdateCoordinator[Snapshot]):
    """Poll the Defined Networking API for the organization, networks and hosts."""

    config_entry: DefinedConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: DefinedConfigEntry, client: DefinedClient
    ) -> None:
        """Set up polling every SCAN_INTERVAL."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self._warned_selection_gone = False
        self.last_success: datetime | None = None
        # The organization is read once per load (and again after an auth error),
        # so a refresh costs two requests: networks and hosts.
        self._org: Organization | None = None
        # poll_interval is the backoff interval; update_interval adds jitter to it.
        self.poll_interval = SCAN_INTERVAL
        self.rate_limited = False
        self._successes = 0
        self._random = random.Random()
        # The last Retry-After (capped), a floor for the jittered interval, and the
        # earliest time the API may be asked again while backing off.
        self._retry_floor: timedelta | None = None
        self._next_allowed: datetime | None = None
        # Why the last real attempt failed (not a rate limit), or None if it worked.
        self._last_failure: str | None = None

    async def _async_update_data(self) -> Snapshot:
        """Fetch a fresh snapshot, mapping API errors to coordinator errors.

        A rate limit backs off and, once there is data, keeps the last snapshot
        (flagged by rate_limited) instead of failing the refresh. While backing
        off, a refresh asked for before the next allowed time (manual or
        requested) keeps the current data without calling the API.
        """
        if (
            self.data is not None
            and self._next_allowed is not None
            and dt_util.utcnow() < self._next_allowed - SCHEDULE_GRACE
        ):
            # Keep the planned poll: Home Assistant schedules the next refresh
            # update_interval after this one, so aim it at _next_allowed.
            self.update_interval = max(
                self._next_allowed - dt_util.utcnow(), timedelta(seconds=1)
            )
            if self._last_failure is not None:
                # Do not turn a failed state into success without asking the API.
                raise UpdateFailed(self._last_failure)
            return self.data
        try:
            return await self._fetch()
        except DefinedAuthError as err:
            self._org = None
            self._successes = 0
            self._last_failure = str(err)
            raise ConfigEntryAuthFailed(str(err)) from err
        except DefinedRateLimitError as err:
            self._last_failure = None
            self._back_off(err.retry_after)
            if self.data is None:
                raise UpdateFailed(str(err), retry_after=err.retry_after) from err
            self.rate_limited = True
            return self.data
        except DefinedApiError as err:
            self._successes = 0
            self._last_failure = str(err)
            raise UpdateFailed(str(err)) from err
        finally:
            self._schedule()

    def _schedule(self) -> None:
        """Set the next interval: jittered, within 60 s to 15 min, after Retry-After."""
        interval = self.poll_interval * self._random.uniform(1 - JITTER, 1 + JITTER)
        if self._retry_floor is not None:
            interval = max(interval, self._retry_floor)
        self.update_interval = min(max(interval, SCAN_INTERVAL), MAX_INTERVAL)
        backing_off = self.poll_interval > SCAN_INTERVAL or self._retry_floor
        self._next_allowed = (
            dt_util.utcnow() + self.update_interval if backing_off else None
        )

    async def _fetch(self) -> Snapshot:
        """Read networks and hosts, and the organization if not known yet."""
        if self._org is None:
            self._org = await self.client.whoami()
        snapshot = Snapshot(
            org=self._org,
            networks=await self.client.networks(),
            hosts=await self.client.hosts(),
        )
        self.last_success = dt_util.utcnow()
        self.rate_limited = False
        self._last_failure = None
        self._retry_floor = None
        self._successes += 1
        if self._successes >= RECOVERY_SUCCESSES and self.poll_interval > SCAN_INTERVAL:
            self.poll_interval = max(SCAN_INTERVAL, self.poll_interval / 2)
            self._successes = 0
        return snapshot

    def _back_off(self, retry_after: float | None) -> None:
        """Lengthen poll_interval after a rate limit and log the new interval."""
        self._successes = 0
        self._retry_floor = (
            min(timedelta(seconds=retry_after), MAX_INTERVAL)
            if retry_after is not None
            else None
        )
        wanted = max(self.poll_interval * 2, timedelta(seconds=retry_after or 0))
        self.poll_interval = min(max(wanted, SCAN_INTERVAL), MAX_INTERVAL)
        _LOGGER.warning(
            "Defined Networking API rate limit reached; polling every %d seconds",
            self.poll_interval.total_seconds(),
        )

    @property
    def stale_after(self) -> timedelta:
        """Return how long a host counts as connected after its last check-in."""
        return timedelta(
            minutes=self.config_entry.options.get(
                CONF_STALE_MINUTES, DEFAULT_STALE_MINUTES
            )
        )

    def is_connected(self, host: Host) -> bool:
        """Return whether a host is unblocked and checked in within stale_minutes.

        The check-in is judged against when the data was fetched, so data kept
        while rate-limited does not age hosts into offline. A lastSeenAt ahead of
        that time (clock skew) is tolerated within the same window.
        """
        if host.is_blocked or host.last_seen is None:
            return False
        reference = self.last_success or dt_util.utcnow()
        return abs(reference - host.last_seen) <= self.stale_after

    def _selected_network_ids(self) -> set[str] | None:
        """Return the selected networks that still exist, or None for all.

        A selection none of whose networks exists any more selects nothing; that
        is logged once until the selection matches a network again.
        """
        configured = self.config_entry.options.get(CONF_NETWORKS) or ()
        if not configured:
            return None
        selected = {nid for nid in configured if nid in self.data.networks}
        if selected:
            self._warned_selection_gone = False
        elif not self._warned_selection_gone:
            self._warned_selection_gone = True
            _LOGGER.warning(
                "None of the selected networks (%s) exists any more; no networks "
                "or hosts are shown. Choose networks again in the options",
                ", ".join(configured),
            )
        return selected

    def visible_networks(self) -> list[Network]:
        """Return the selected networks, or all if none selected."""
        selected = self._selected_network_ids()
        return [
            network
            for network in self.data.networks.values()
            if selected is None or network.id in selected
        ]

    def visible_hosts(self) -> list[Host]:
        """Return the hosts in the visible networks."""
        selected = self._selected_network_ids()
        return [
            host
            for host in self.data.hosts.values()
            if selected is None or host.network_id in selected
        ]
