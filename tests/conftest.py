"""Shared fixtures for the Defined Networking tests."""

import json
from pathlib import Path
from typing import Any

import pytest

# Import our custom_components package before the hass fixture mounts the
# pytest-homeassistant-custom-component testing_config, whose own
# custom_components package would otherwise shadow this one.
import custom_components  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"
INTEGRATION_DIR = (
    Path(__file__).parent.parent / "custom_components" / "defined_networking"
)


def load_fixture_json(name: str) -> dict[str, Any]:
    """Return a JSON fixture from tests/fixtures."""
    return json.loads((FIXTURES / name).read_text())


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Ignore the NotAppKeyWarning Home Assistant's own http component raises.

    The integration depends on http, whose aiohttp app stores plain string keys.
    A test mark is needed because it outranks a command-line ``-W error``.
    """
    for item in items:
        item.add_marker(
            pytest.mark.filterwarnings(
                "ignore::aiohttp.web_exceptions.NotAppKeyWarning"
            )
        )


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load custom_components in every test."""


@pytest.fixture
def api_whoami() -> dict[str, Any]:
    """Return the GET /v2/whoami response body."""
    return load_fixture_json("whoami.json")


@pytest.fixture
def api_networks() -> dict[str, Any]:
    """Return the GET /v2/networks response body."""
    return load_fixture_json("networks.json")


@pytest.fixture
def api_hosts() -> dict[str, Any]:
    """Return the GET /v2/hosts response body."""
    return load_fixture_json("hosts.json")


API_KEY = "dnkey-test-secret"
WHOAMI_URL = "https://api.defined.net/v2/whoami"
HOSTS_URL = "https://api.defined.net/v2/hosts"
NETWORKS_URL = "https://api.defined.net/v2/networks"


def mock_api(
    aioclient_mock,
    whoami: dict[str, Any],
    networks: dict[str, Any],
    hosts: dict[str, Any],
) -> None:
    """Register the three API endpoints on the aiohttp client mock."""
    aioclient_mock.get(WHOAMI_URL, json=whoami)
    aioclient_mock.get(NETWORKS_URL, params={"pageSize": "500"}, json=networks)
    aioclient_mock.get(HOSTS_URL, params={"pageSize": "500"}, json=hosts)


@pytest.fixture
def api(aioclient_mock, api_whoami, api_networks, api_hosts):
    """Serve the fixture responses for every API endpoint."""
    mock_api(aioclient_mock, api_whoami, api_networks, api_hosts)
    return aioclient_mock


@pytest.fixture
def config_entry(hass):
    """Return a config entry for the fixture organization, added to hass."""
    from homeassistant.const import CONF_API_KEY
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.defined_networking.const import DOMAIN

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Org",
        unique_id="org-test",
        data={CONF_API_KEY: API_KEY},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def frozen_now(freezer):
    """Freeze time at the instant the host fixtures were captured."""
    freezer.move_to("2026-12-12T20:30:00Z")
    return freezer


async def setup_entry(hass, entry):
    """Set up a config entry and wait for its platforms."""
    from homeassistant.config_entries import ConfigEntryState

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry.runtime_data.coordinator


def entity_id_for(hass, platform: str, unique_id: str) -> str:
    """Return the entity_id registered for a unique_id of this integration."""
    from homeassistant.helpers import entity_registry as er

    from custom_components.defined_networking.const import DOMAIN

    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id is not None, unique_id
    return entity_id
