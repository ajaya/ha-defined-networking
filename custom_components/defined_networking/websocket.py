"""Websocket command that feeds the network-map card and the dashboard strategy."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import DOMAIN

if TYPE_CHECKING:
    from . import DefinedConfigEntry


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    """Register the websocket commands."""
    websocket_api.async_register_command(hass, ws_topology)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/topology",
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_topology(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return the visible networks and hosts of one or every loaded entry.

    Admin only: the payload carries network CIDRs and host details.
    """
    entries: list[DefinedConfigEntry]
    if (entry_id := msg.get("entry_id")) is not None:
        entry = hass.config_entries.async_get_entry(entry_id)
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            connection.send_error(
                msg["id"], websocket_api.ERR_NOT_FOUND, "Config entry not found"
            )
            return
        entries = [entry]
    else:
        entries = hass.config_entries.async_loaded_entries(DOMAIN)

    connection.send_result(msg["id"], _topology(hass, entries))


def _topology(hass: HomeAssistant, entries: list[DefinedConfigEntry]) -> dict:
    """Build the topology payload of the given loaded entries."""
    registry = dr.async_get(hass)

    # Cores before identifiers became per-entry lack async_get_device_by_identifier;
    # newer ones deprecate async_get_device.
    by_identifier = getattr(registry, "async_get_device_by_identifier", None)

    def device_id(entry: DefinedConfigEntry, object_id: str) -> str | None:
        if by_identifier is not None:
            device = by_identifier((DOMAIN, object_id), entry.entry_id)
        else:
            device = registry.async_get_device(identifiers={(DOMAIN, object_id)})
        return device.id if device else None

    networks: dict[str, dict[str, Any]] = {}
    hosts: dict[str, dict[str, Any]] = {}
    stale = False
    rate_limited = False
    successes: list[datetime] = []
    for entry in entries:
        coordinator = entry.runtime_data.coordinator
        rate_limited = rate_limited or coordinator.rate_limited
        stale = stale or not coordinator.last_update_success or coordinator.rate_limited
        if coordinator.last_success is not None:
            successes.append(coordinator.last_success)
        for network in coordinator.visible_networks():
            networks.setdefault(
                network.id,
                {
                    "id": network.id,
                    "name": network.name,
                    "cidrs": list(network.cidrs),
                    "device_id": device_id(entry, network.id),
                },
            )
        for host in coordinator.visible_hosts():
            hosts.setdefault(
                host.id,
                {
                    "id": host.id,
                    "name": host.name,
                    "network_id": host.network_id,
                    "ip_addresses": list(host.ip_addresses),
                    "is_lighthouse": host.is_lighthouse,
                    "is_relay": host.is_relay,
                    "is_blocked": host.is_blocked,
                    "connected": coordinator.is_connected(host),
                    "last_seen": host.last_seen.isoformat() if host.last_seen else None,
                    "version": host.version,
                    "platform": host.platform,
                    "os": host.os,
                    "update_available": host.update_available,
                    "device_id": device_id(entry, host.id),
                },
            )

    return {
        "networks": list(networks.values()),
        "hosts": list(hosts.values()),
        "generated_at": dt_util.utcnow().isoformat(),
        # stale: the last refresh of some entry failed or was rate-limited, so this
        # is older data;
        # last_success is the oldest of the entries' last successful refreshes.
        "stale": stale,
        "rate_limited": rate_limited,
        "last_success": min(successes).isoformat() if successes else None,
    }
