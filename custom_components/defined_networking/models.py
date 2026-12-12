"""Data models for the Defined Networking API."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Organization:
    """The organization the API key belongs to."""

    id: str
    name: str


@dataclass(frozen=True)
class Network:
    """A managed Nebula network."""

    id: str
    name: str
    cidrs: tuple[str, ...]


@dataclass(frozen=True)
class Host:
    """A host enrolled in a network."""

    id: str
    name: str
    network_id: str
    ip_addresses: tuple[str, ...]
    is_lighthouse: bool
    is_relay: bool
    is_blocked: bool
    last_seen: datetime | None
    version: str | None
    platform: str | None
    os: str | None
    update_available: bool


@dataclass(frozen=True)
class Snapshot:
    """Everything read from the API in one refresh."""

    org: Organization
    networks: dict[str, Network]
    hosts: dict[str, Host]
