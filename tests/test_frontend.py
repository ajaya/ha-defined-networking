"""Tests for the network-map card, its Lovelace resource and the dashboard strategy."""

from http import HTTPStatus
import os
from pathlib import Path
import re
import shutil
import subprocess

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.defined_networking.const import DOMAIN

from .conftest import API_KEY, INTEGRATION_DIR, setup_entry

CARD_URL = "/defined_networking/defined-networking-card.js"
RESOURCE_URL = f"{CARD_URL}?v=0.1.0"
CARD_SOURCE = INTEGRATION_DIR / "frontend" / "defined-networking-card.js"
HARNESS = Path(__file__).parent / "js" / "card_harness.mjs"


def _resources(hass: HomeAssistant) -> list[dict]:
    """Return the Lovelace resources that point at our card."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA

    return [
        item
        for item in hass.data[LOVELACE_DATA].resources.async_items()
        if item["url"].split("?")[0] == CARD_URL
    ]


@pytest.mark.usefixtures("api")
async def test_card_served(
    hass: HomeAssistant, hass_client, config_entry: MockConfigEntry
) -> None:
    """The card module is served from the integration's static path."""
    await setup_entry(hass, config_entry)
    client = await hass_client()

    response = await client.get(CARD_URL)

    assert response.status == HTTPStatus.OK
    assert response.content_type in ("application/javascript", "text/javascript")
    body = await response.text()
    assert 'customElements.define("defined-networking-card"' in body


@pytest.mark.usefixtures("api")
async def test_strategy_registered(
    hass: HomeAssistant, hass_client, config_entry: MockConfigEntry
) -> None:
    """The served module also registers the dashboard strategy."""
    await setup_entry(hass, config_entry)
    client = await hass_client()

    body = await (await client.get(CARD_URL)).text()

    assert "customElements.define(STRATEGY_ELEMENT" in body
    assert 'STRATEGY_ELEMENT = "ll-strategy-dashboard-defined-networking"' in body
    assert "static noEditor = true;" in body
    assert "static async generate(config, hass)" in body
    registration = re.search(
        r"window\.customStrategies\.push\(\{(?P<body>.*?)\}\);", body, re.DOTALL
    )
    assert registration is not None
    assert re.search(r'\btype:\s*"defined-networking"', registration["body"])
    assert re.search(r'\bstrategyType:\s*"dashboard"', registration["body"])
    assert (
        'DOCUMENTATION_URL = "https://github.com/ajaya/ha-defined-networking"' in body
    )
    assert "window.customCards.push(" in body


def test_card_never_parses_markup() -> None:
    """Host and network names are user-controlled, so the card builds DOM nodes."""
    source = CARD_SOURCE.read_text()
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert sink not in source, sink
    assert not re.search(r"^\s*import\s", source, re.MULTILINE)
    assert "import(" not in source


def test_card_harness() -> None:
    """The card and strategy behave in a stub DOM (map fit, focus, filters)."""
    node = shutil.which("node")
    if node is None:
        if os.environ.get("CI"):
            pytest.fail("node is required in CI")
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, str(HARNESS), str(CARD_SOURCE)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "card harness: ok" in result.stdout


@pytest.mark.usefixtures("api")
async def test_resource_registered_once(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Two config entries add a single storage-mode Lovelace resource."""
    assert await async_setup_component(hass, "lovelace", {})
    other = MockConfigEntry(
        domain=DOMAIN,
        title="Other Org",
        unique_id="org-other",
        data={CONF_API_KEY: API_KEY},
    )
    other.add_to_hass(hass)

    await setup_entry(hass, config_entry)  # sets up every entry of the domain
    assert other.state is ConfigEntryState.LOADED

    resources = _resources(hass)
    assert len(resources) == 1
    assert resources[0]["url"] == RESOURCE_URL
    assert resources[0]["type"] == "module"


@pytest.mark.usefixtures("api")
async def test_resource_version_updated(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """An older resource of ours is updated in place to the manifest version."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA

    assert await async_setup_component(hass, "lovelace", {})
    collection = hass.data[LOVELACE_DATA].resources
    await collection.async_get_info()
    old = await collection.async_create_item(
        {"res_type": "module", "url": f"{CARD_URL}?v=0.0.1"}
    )

    await setup_entry(hass, config_entry)

    resources = _resources(hass)
    assert len(resources) == 1
    assert resources[0]["id"] == old["id"]
    assert resources[0]["url"] == RESOURCE_URL


@pytest.mark.usefixtures("api")
async def test_resource_skipped_in_yaml_mode(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """YAML-mode resources are the owner's to edit, so nothing is added."""
    assert await async_setup_component(
        hass, "lovelace", {"lovelace": {"resource_mode": "yaml"}}
    )

    await setup_entry(hass, config_entry)

    assert _resources(hass) == []


@pytest.mark.usefixtures("api")
async def test_setup_without_lovelace(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Without Lovelace loaded the entry still sets up."""
    await setup_entry(hass, config_entry)
