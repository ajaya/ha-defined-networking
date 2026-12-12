"""Tests for the Defined Networking integration scaffold."""

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
INTEGRATION = ROOT / "custom_components" / "defined_networking"


def test_manifest_and_hacs() -> None:
    """The manifest and hacs.json carry the published metadata."""
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())
    assert manifest == {
        "domain": "defined_networking",
        "name": "Defined Networking",
        "after_dependencies": ["lovelace"],
        "codeowners": ["@ajaya"],
        "config_flow": True,
        "dependencies": ["http", "websocket_api"],
        "documentation": "https://github.com/ajaya/ha-defined-networking",
        "integration_type": "hub",
        "iot_class": "cloud_polling",
        "issue_tracker": "https://github.com/ajaya/ha-defined-networking/issues",
        "loggers": ["custom_components.defined_networking"],
        "requirements": [],
        "version": "0.1.0",
    }
    assert list(manifest)[:2] == ["domain", "name"]

    hacs = json.loads((ROOT / "hacs.json").read_text())
    assert hacs == {
        "name": "Defined Networking",
        "homeassistant": "2026.3.0",
        "render_readme": True,
    }


async def test_custom_integration_is_discoverable(hass) -> None:
    """The autouse fixture lets Home Assistant find the custom integration."""
    from homeassistant.loader import async_get_integration

    integration = await async_get_integration(hass, "defined_networking")
    assert integration.name == "Defined Networking"
    assert integration.version == "0.1.0"


def test_api_fixtures_match_contract(api_whoami, api_networks, api_hosts) -> None:
    """The sanitized fixtures hold the cases later tasks rely on."""
    assert api_whoami["data"]["organization"]["id"] == "org-test"
    assert api_whoami["data"]["actorType"] == "apiKey"

    pagination = {"hasNextPage", "hasPrevPage", "nextCursor", "prevCursor"}
    assert set(api_networks["metadata"]) == pagination
    assert set(api_hosts["metadata"]) == pagination
    assert {n["id"]: n["cidrs"] for n in api_networks["data"]} == {
        "net-a": ["100.100.0.0/22"],
        "net-b": ["100.101.0.0/24"],
    }

    hosts = {h["id"]: h for h in api_hosts["data"]}
    lighthouses = {h["networkID"] for h in hosts.values() if h["isLighthouse"]}
    assert lighthouses == {"net-a", "net-b"}
    alphas = {h["networkID"] for h in hosts.values() if h["name"] == "alpha"}
    assert alphas == {"net-a", "net-b"}
    assert hosts["host-never"]["metadata"] == {
        "lastSeenAt": None,
        "version": None,
        "platform": None,
        "os": None,
        "updateAvailable": False,
    }
    assert hosts["host-old"]["metadata"]["updateAvailable"] is True
    assert hosts["host-old"]["metadata"]["version"] == "0.9.0"
    assert hosts["host-blocked"]["isBlocked"] is True


def test_constants() -> None:
    """const.py exposes the names and defaults later modules use."""
    from custom_components.defined_networking import PLATFORMS, const

    assert PLATFORMS == []
    assert const.DOMAIN == "defined_networking"
    assert const.API_BASE == "https://api.defined.net"
    assert const.SCAN_INTERVAL.total_seconds() == 60
    assert (const.CONF_STALE_MINUTES, const.DEFAULT_STALE_MINUTES) == (
        "stale_minutes",
        5,
    )
    assert (const.MIN_STALE_MINUTES, const.MAX_STALE_MINUTES) == (2, 60)
    assert (const.CONF_PROBE, const.DEFAULT_PROBE) == ("probe", True)
    assert (const.CONF_PROBE_INTERVAL, const.DEFAULT_PROBE_INTERVAL) == (
        "probe_interval",
        60,
    )
    assert (const.MIN_PROBE_INTERVAL, const.MAX_PROBE_INTERVAL) == (15, 600)
    assert const.CONF_NETWORKS == "networks"
