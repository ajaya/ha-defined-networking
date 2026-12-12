"""Diagnostics for the Defined Networking integration."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, replace
import hashlib
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant

from . import DefinedConfigEntry

TO_REDACT = {CONF_API_KEY, "ip_addresses", "name", "organization"}


def _hash(value: str) -> str:
    """Return a short, stable, non-reversible tag for an identifier."""
    return hashlib.sha256(value.encode()).hexdigest()[:12]


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: DefinedConfigEntry
) -> dict[str, Any]:
    """Return the options, host counts and a redacted snapshot."""
    snapshot = entry.runtime_data.coordinator.data
    org_hash = _hash(snapshot.org.id)
    redacted = asdict(replace(snapshot, org=replace(snapshot.org, id=org_hash)))
    return {
        "options": dict(entry.options),
        "organization_id_hash": org_hash,
        "hosts_per_network": dict(
            Counter(host.network_id for host in snapshot.hosts.values())
        ),
        "snapshot": async_redact_data(redacted, TO_REDACT),
    }
