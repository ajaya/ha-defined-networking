"""Data update coordinator for the Defined Networking integration."""

from __future__ import annotations

from datetime import timedelta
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

    async def _async_update_data(self) -> Snapshot:
        """Fetch a fresh snapshot, mapping API errors to coordinator errors."""
        try:
            return await self.client.snapshot()
        except DefinedAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except DefinedRateLimitError as err:
            raise UpdateFailed(str(err), retry_after=err.retry_after) from err
        except DefinedApiError as err:
            raise UpdateFailed(str(err)) from err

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

        A lastSeenAt ahead of now (clock skew) counts as connected.
        """
        if host.is_blocked or host.last_seen is None:
            return False
        return dt_util.utcnow() - host.last_seen <= self.stale_after

    def _selected_network_ids(self) -> set[str]:
        """Return the selected networks that still exist (empty means all)."""
        return {
            network_id
            for network_id in self.config_entry.options.get(CONF_NETWORKS) or ()
            if network_id in self.data.networks
        }

    def visible_networks(self) -> list[Network]:
        """Return the selected networks, or all if none selected.

        A selection none of whose networks exists any more also means all.
        """
        selected = self._selected_network_ids()
        return [
            network
            for network in self.data.networks.values()
            if not selected or network.id in selected
        ]

    def visible_hosts(self) -> list[Host]:
        """Return the hosts in the visible networks."""
        selected = self._selected_network_ids()
        return [
            host
            for host in self.data.hosts.values()
            if not selected or host.network_id in selected
        ]
