"""The Defined Networking integration (unofficial, read-only)."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DefinedClient
from .coordinator import DefinedCoordinator

PLATFORMS: list[Platform] = []

type DefinedConfigEntry = ConfigEntry[DefinedRuntimeData]


@dataclass
class DefinedRuntimeData:
    """Objects shared by the platforms of one config entry."""

    client: DefinedClient
    coordinator: DefinedCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: DefinedConfigEntry) -> bool:
    """Set up Defined Networking from a config entry."""
    client = DefinedClient(async_get_clientsession(hass), entry.data[CONF_API_KEY])
    coordinator = DefinedCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = DefinedRuntimeData(client=client, coordinator=coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DefinedConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
