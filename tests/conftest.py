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


def load_fixture_json(name: str) -> dict[str, Any]:
    """Return a JSON fixture from tests/fixtures."""
    return json.loads((FIXTURES / name).read_text())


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
