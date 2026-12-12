"""Base entities and device details for the Defined Networking integration."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DefinedCoordinator
from .models import Host, Network

if TYPE_CHECKING:
    from . import DefinedConfigEntry

MANUFACTURER = "Defined Networking"
ADMIN_URL = "https://admin.defined.net"


def network_device_details(network: Network) -> dict[str, Any]:
    """Return the device registry fields of a network's service device."""
    return {
        "identifiers": {(DOMAIN, network.id)},
        "entry_type": DeviceEntryType.SERVICE,
        "manufacturer": MANUFACTURER,
        "model": "Network",
        "name": network.name,
        "configuration_url": f"{ADMIN_URL}/networks/{network.id}",
    }


def host_device_details(host: Host) -> dict[str, Any]:
    """Return the device registry fields of a host's device (without via device)."""
    if host.platform and host.os:
        model = f"{host.platform} ({host.os})"
    else:
        model = host.platform or "Not enrolled"
    return {
        "identifiers": {(DOMAIN, host.id)},
        "manufacturer": MANUFACTURER,
        "model": model,
        "name": host.name,
        "sw_version": host.version,
        "configuration_url": f"{ADMIN_URL}/hosts/{host.id}",
    }


class DefinedEntity(CoordinatorEntity[DefinedCoordinator]):
    """An entity of a host or network device.

    The devices themselves are registered by the integration after each refresh
    (networks first, so hosts can point at them), so entities only link to them.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DefinedCoordinator,
        object_id: str,
        description: EntityDescription,
    ) -> None:
        """Link the entity to the device with the given host or network id."""
        super().__init__(coordinator)
        self.entity_description = description
        self._object_id = object_id
        self._attr_unique_id = f"{object_id}_{description.key}"
        self._attr_translation_key = description.key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, object_id)})


class DefinedHostEntity(DefinedEntity):
    """An entity describing one host."""

    @property
    def host(self) -> Host | None:
        """Return the host, or None if it is gone from the snapshot."""
        return self.coordinator.data.hosts.get(self._object_id)

    @property
    def available(self) -> bool:
        """Return whether the last refresh worked and still lists the host."""
        return super().available and self.host is not None


class DefinedNetworkEntity(DefinedEntity):
    """An entity describing one network."""

    @property
    def network_hosts(self) -> list[Host]:
        """Return the hosts in this network."""
        return [
            host
            for host in self.coordinator.data.hosts.values()
            if host.network_id == self._object_id
        ]

    @property
    def available(self) -> bool:
        """Return whether the last refresh worked and still lists the network."""
        return super().available and self._object_id in self.coordinator.data.networks


def async_add_entities_as_found(
    entry: DefinedConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    host_entities: Callable[[str], Iterable[Entity]],
    network_entities: Callable[[str], Iterable[Entity]],
) -> None:
    """Add entities for the visible hosts and networks now and after each refresh.

    Ids that disappear are forgotten, so a host that comes back gets entities again
    (its old device and entities are removed when it disappears).
    """
    coordinator = entry.runtime_data.coordinator
    known_hosts: set[str] = set()
    known_networks: set[str] = set()

    @callback
    def _add_new() -> None:
        hosts = {host.id for host in coordinator.visible_hosts()}
        networks = {network.id for network in coordinator.visible_networks()}
        new: list[Entity] = []
        for network_id in networks - known_networks:
            new.extend(network_entities(network_id))
        for host_id in hosts - known_hosts:
            new.extend(host_entities(host_id))
        known_hosts.clear()
        known_hosts.update(hosts)
        known_networks.clear()
        known_networks.update(networks)
        if new:
            async_add_entities(new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))
