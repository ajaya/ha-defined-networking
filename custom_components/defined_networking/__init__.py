"""The Defined Networking integration (unofficial, read-only)."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import DefinedClient
from .const import DOMAIN
from .coordinator import DefinedCoordinator
from .entity import host_device_details, network_device_details
from .frontend import async_setup_frontend
from .websocket import async_setup_websocket

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type DefinedConfigEntry = ConfigEntry[DefinedRuntimeData]


@dataclass
class DefinedRuntimeData:
    """Objects shared by the platforms of one config entry."""

    client: DefinedClient
    coordinator: DefinedCoordinator


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the topology websocket command and serve the network-map card."""
    async_setup_websocket(hass)
    await async_setup_frontend(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DefinedConfigEntry) -> bool:
    """Set up Defined Networking from a config entry."""
    client = DefinedClient(async_get_clientsession(hass), entry.data[CONF_API_KEY])
    coordinator = DefinedCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = DefinedRuntimeData(client=client, coordinator=coordinator)

    # Devices are synced before the platforms add entities, and this listener is
    # registered before theirs, so entities always find their device.
    @callback
    def _sync() -> None:
        _async_sync_devices(hass, entry)

    _sync()
    entry.async_on_unload(coordinator.async_add_listener(_sync))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DefinedConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: DefinedConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow deleting a device only once its host or network is gone.

    Without runtime data (setup failed or is retrying) nothing is known to be
    present, so removal is allowed.
    """
    if getattr(entry, "runtime_data", None) is None:
        return True
    present = _visible_ids(entry)
    return not any(
        domain == DOMAIN and object_id in present
        for domain, object_id in device_entry.identifiers
    )


def _visible_ids(entry: DefinedConfigEntry) -> set[str]:
    """Return the ids of the hosts and networks that should have a device."""
    coordinator = entry.runtime_data.coordinator
    return {network.id for network in coordinator.visible_networks()} | {
        host.id for host in coordinator.visible_hosts()
    }


@callback
def _async_sync_devices(hass: HomeAssistant, entry: DefinedConfigEntry) -> None:
    """Create or update the visible devices and remove the rest of this entry's."""
    coordinator = entry.runtime_data.coordinator
    registry = dr.async_get(hass)

    network_device_ids: dict[str, str] = {}
    for network in coordinator.visible_networks():
        device = registry.async_get_or_create(
            config_entry_id=entry.entry_id, **network_device_details(network)
        )
        network_device_ids[network.id] = device.id
    for host in coordinator.visible_hosts():
        registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            via_device_id=network_device_ids.get(host.network_id),
            **host_device_details(host),
        )

    present = _visible_ids(entry)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if not any(
            domain == DOMAIN and object_id in present
            for domain, object_id in device.identifiers
        ):
            registry.async_update_device(
                device.id, remove_config_entry_id=entry.entry_id
            )
