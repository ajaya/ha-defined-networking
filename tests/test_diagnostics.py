"""Tests for the Defined Networking diagnostics."""

import json

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from .conftest import API_KEY, setup_entry


@pytest.mark.usefixtures("api")
async def test_diagnostics_redacted(
    hass: HomeAssistant, hass_client, config_entry: MockConfigEntry
) -> None:
    """Diagnostics carry counts and options but no key, IPs, names or org id."""
    await setup_entry(hass, config_entry)

    result = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)
    text = json.dumps(result)

    assert API_KEY not in text
    assert "org-test" not in text
    assert "Test Org" not in text
    for ip in ("100.100.0.1", "100.100.0.10", "100.101.0.10"):
        assert ip not in text
    for cidr in ("100.100.0.0/22", "100.101.0.0/24"):
        assert cidr not in text
    for name in ("alpha", "lighthouse-a", "never", "blocked", "Network A"):
        assert f'"{name}"' not in text

    assert result["options"] == dict(config_entry.options)
    assert result["hosts_per_network"] == {"net-a": 5, "net-b": 2}
    assert len(result["organization_id_hash"]) == 12
    assert 54 <= result["update_interval_seconds"] <= 66
    assert result["rate_limited"] is False
    assert result["poll_interval_seconds"] == 60
    hosts = result["snapshot"]["hosts"]
    assert hosts["host-alpha-a"]["name"] == "**REDACTED**"
    assert hosts["host-alpha-a"]["ip_addresses"] == "**REDACTED**"
    assert hosts["host-alpha-a"]["version"] == "1.1.0"
    assert result["snapshot"]["networks"]["net-a"]["cidrs"] == "**REDACTED**"
    assert result["snapshot"]["org"]["name"] == "**REDACTED**"
