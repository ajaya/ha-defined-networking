"""Data update coordinator for the Defined Networking integration."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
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
from .models import Host, Network, Snapshot

if TYPE_CHECKING:
    from . import DefinedConfigEntry

_LOGGER = logging.getLogger(__name__)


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

    async def _async_update_data(self) -> Snapshot:
        """Fetch a fresh snapshot, mapping API errors to coordinator errors."""
        try:
            snapshot = await self.client.snapshot()
        except DefinedAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except DefinedRateLimitError as err:
            raise UpdateFailed(str(err), retry_after=err.retry_after) from err
        except DefinedApiError as err:
            raise UpdateFailed(str(err)) from err
        self.last_success = dt_util.utcnow()
        return snapshot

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

        A lastSeenAt ahead of now (clock skew) is tolerated within the same window.
        """
        if host.is_blocked or host.last_seen is None:
            return False
        return abs(dt_util.utcnow() - host.last_seen) <= self.stale_after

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
