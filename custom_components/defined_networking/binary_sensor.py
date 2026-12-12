"""Binary sensors for Defined Networking hosts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DefinedConfigEntry
from .coordinator import DefinedCoordinator
from .entity import DefinedHostEntity, async_add_entities_as_found
from .models import Host

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class HostBinarySensorDescription(BinarySensorEntityDescription):
    """A host binary sensor and how to read it."""

    is_on_fn: Callable[[DefinedCoordinator, Host], bool]
    attributes_fn: Callable[[Host], dict[str, Any]] | None = None


HOST_BINARY_SENSORS: tuple[HostBinarySensorDescription, ...] = (
    HostBinarySensorDescription(
        key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        is_on_fn=lambda coordinator, host: coordinator.is_connected(host),
        attributes_fn=lambda host: {
            "is_lighthouse": host.is_lighthouse,
            "is_relay": host.is_relay,
        },
    ),
    HostBinarySensorDescription(
        key="update_available",
        device_class=BinarySensorDeviceClass.UPDATE,
        is_on_fn=lambda _coordinator, host: host.update_available,
    ),
    HostBinarySensorDescription(
        key="blocked",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda _coordinator, host: host.is_blocked,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DefinedConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add host binary sensors as hosts appear."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities_as_found(
        entry,
        async_add_entities,
        lambda host_id: (
            DefinedHostBinarySensor(coordinator, host_id, description)
            for description in HOST_BINARY_SENSORS
        ),
        lambda _network_id: (),
    )


class DefinedHostBinarySensor(DefinedHostEntity, BinarySensorEntity):
    """A binary sensor of one host."""

    entity_description: HostBinarySensorDescription

    @property
    def is_on(self) -> bool | None:
        """Return the state read from the host."""
        if (host := self.host) is None:
            return None
        return self.entity_description.is_on_fn(self.coordinator, host)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the lighthouse and relay flags on the connected sensor."""
        if (host := self.host) is None or self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(host)
