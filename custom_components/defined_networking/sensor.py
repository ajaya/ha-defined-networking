"""Sensors for Defined Networking hosts and networks."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import ipaddress

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DefinedConfigEntry
from .coordinator import DefinedCoordinator
from .entity import DefinedHostEntity, DefinedNetworkEntity, async_add_entities_as_found
from .models import Host

PARALLEL_UPDATES = 0

type SensorValue = str | int | datetime | None


def _first_ipv4(host: Host) -> str | None:
    """Return the host's first IPv4 address."""
    for address in host.ip_addresses:
        try:
            if ipaddress.ip_address(address).version == 4:
                return address
        except ValueError:
            continue
    return None


@dataclass(frozen=True, kw_only=True)
class HostSensorDescription(SensorEntityDescription):
    """A host sensor and how to read its value."""

    value_fn: Callable[[Host], SensorValue]


@dataclass(frozen=True, kw_only=True)
class NetworkSensorDescription(SensorEntityDescription):
    """A network sensor and how to read its value from the network's hosts."""

    value_fn: Callable[[DefinedCoordinator, list[Host]], SensorValue]


HOST_SENSORS: tuple[HostSensorDescription, ...] = (
    HostSensorDescription(
        key="last_connected",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda host: host.last_seen,
    ),
    HostSensorDescription(
        key="client_version",
        value_fn=lambda host: host.version,
    ),
    HostSensorDescription(
        key="ip_address",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=_first_ipv4,
    ),
)

NETWORK_SENSORS: tuple[NetworkSensorDescription, ...] = (
    NetworkSensorDescription(
        key="hosts_total",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda _coordinator, hosts: len(hosts),
    ),
    NetworkSensorDescription(
        key="hosts_connected",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda coordinator, hosts: sum(
            coordinator.is_connected(host) for host in hosts
        ),
    ),
    NetworkSensorDescription(
        key="updates_available",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda _coordinator, hosts: sum(
            host.update_available for host in hosts
        ),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DefinedConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add host and network sensors as hosts and networks appear."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities_as_found(
        entry,
        async_add_entities,
        lambda host_id: (
            DefinedHostSensor(coordinator, host_id, description)
            for description in HOST_SENSORS
        ),
        lambda network_id: (
            DefinedNetworkSensor(coordinator, network_id, description)
            for description in NETWORK_SENSORS
        ),
    )


class DefinedHostSensor(DefinedHostEntity, SensorEntity):
    """A sensor of one host."""

    entity_description: HostSensorDescription

    @property
    def native_value(self) -> SensorValue:
        """Return the value read from the host."""
        if (host := self.host) is None:
            return None
        return self.entity_description.value_fn(host)


class DefinedNetworkSensor(DefinedNetworkEntity, SensorEntity):
    """A host count of one network."""

    entity_description: NetworkSensorDescription

    @property
    def native_value(self) -> SensorValue:
        """Return the count over the network's hosts."""
        return self.entity_description.value_fn(self.coordinator, self.network_hosts)
