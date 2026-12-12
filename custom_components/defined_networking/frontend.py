"""Serve the network-map card and add it to the Lovelace resources."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.loader import async_get_integration

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

CARD_FILENAME = "defined-networking-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"
CARD_PATH = Path(__file__).parent / "frontend" / CARD_FILENAME
_REGISTERED = f"{DOMAIN}_frontend_registered"


async def async_setup_frontend(hass: HomeAssistant) -> None:
    """Serve the card once per Home Assistant run and keep its resource current."""
    if hass.data.get(_REGISTERED):
        return
    hass.data[_REGISTERED] = True

    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(CARD_PATH), cache_headers=False)]
    )

    version = (await async_get_integration(hass, DOMAIN)).version
    try:
        await _async_ensure_resource(hass, f"{CARD_URL}?v={version}")
    except HomeAssistantError as err:
        _LOGGER.warning("Could not add the card to the Lovelace resources: %s", err)


async def _async_ensure_resource(hass: HomeAssistant, url: str) -> None:
    """Add the card to storage-mode Lovelace resources, or update its version.

    YAML-mode resources belong to the owner, so they are left alone.
    """
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    from homeassistant.components.lovelace.resources import (
        ResourceStorageCollection,
    )

    if (lovelace := hass.data.get(LOVELACE_DATA)) is None:
        return
    resources = lovelace.resources
    if not isinstance(resources, ResourceStorageCollection):
        return

    await resources.async_get_info()  # loads the collection from storage
    for item in resources.async_items():
        if item["url"].split("?")[0] != CARD_URL:
            continue
        if item["url"] != url:
            await resources.async_update_item(item["id"], {"url": url})
        return
    await resources.async_create_item({"res_type": "module", "url": url})
