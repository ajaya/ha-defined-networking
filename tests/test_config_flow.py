"""Tests for the Defined Networking config, reauth, reconfigure and options flows."""

from collections.abc import Iterator
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.defined_networking.api import (
    DefinedApiError,
    DefinedAuthError,
)
from custom_components.defined_networking.const import (
    CONF_NETWORKS,
    CONF_STALE_MINUTES,
    DOMAIN,
)
from custom_components.defined_networking.models import Organization

from .conftest import API_KEY

NEW_KEY = "dnkey-new-secret"
TEST_ORG = Organization(id="org-test", name="Test Org")
OTHER_ORG = Organization(id="org-other", name="Other Org")


@pytest.fixture
def whoami() -> Iterator[AsyncMock]:
    """Patch DefinedClient.whoami as the config flow uses it."""
    with patch(
        "custom_components.defined_networking.config_flow.DefinedClient.whoami",
        return_value=TEST_ORG,
    ) as mock:
        yield mock


@pytest.fixture
def no_setup() -> Iterator[AsyncMock]:
    """Stop the created entry from being set up."""
    with patch(
        "custom_components.defined_networking.async_setup_entry", return_value=True
    ) as mock:
        yield mock


async def _start_user(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def test_user_flow_success(
    hass: HomeAssistant, whoami: AsyncMock, no_setup: AsyncMock
) -> None:
    """A valid key creates an entry named and keyed after the organization."""
    result = await _start_user(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Test Org"
    assert result["data"] == {CONF_API_KEY: API_KEY}
    assert result["result"].unique_id == "org-test"
    assert len(no_setup.mock_calls) == 1


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (DefinedAuthError("401"), "invalid_auth"),
        (DefinedApiError("timeout"), "cannot_connect"),
        (RuntimeError("boom"), "unknown"),
    ],
)
async def test_user_flow_errors_recover(
    hass: HomeAssistant,
    whoami: AsyncMock,
    no_setup: AsyncMock,
    error: Exception,
    reason: str,
) -> None:
    """Each failure shows its error, and a retry with a good key succeeds."""
    result = await _start_user(hass)
    whoami.side_effect = error
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": reason}

    whoami.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_invalid_auth(hass: HomeAssistant, whoami: AsyncMock) -> None:
    """A rejected key shows invalid_auth."""
    whoami.side_effect = DefinedAuthError("401")
    result = await _start_user(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass: HomeAssistant, whoami: AsyncMock) -> None:
    """An unreachable API shows cannot_connect."""
    whoami.side_effect = DefinedApiError("timeout")
    result = await _start_user(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_already_configured(
    hass: HomeAssistant, whoami: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """A second key for the same organization aborts."""
    result = await _start_user(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: NEW_KEY}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data[CONF_API_KEY] == API_KEY


async def test_reauth_success(
    hass: HomeAssistant,
    whoami: AsyncMock,
    no_setup: AsyncMock,
    config_entry: MockConfigEntry,
) -> None:
    """A new key for the same organization replaces the stored key."""
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: NEW_KEY}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data == {CONF_API_KEY: NEW_KEY}


async def test_reauth_invalid_auth(
    hass: HomeAssistant, whoami: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """A rejected key during reauth shows the form again with invalid_auth."""
    whoami.side_effect = DefinedAuthError("401")
    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: NEW_KEY}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert config_entry.data[CONF_API_KEY] == API_KEY


async def test_reauth_wrong_account(
    hass: HomeAssistant, whoami: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """A key for another organization aborts and keeps the old key."""
    whoami.return_value = OTHER_ORG
    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: NEW_KEY}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
    assert config_entry.data[CONF_API_KEY] == API_KEY


async def test_reconfigure_success(
    hass: HomeAssistant,
    whoami: AsyncMock,
    no_setup: AsyncMock,
    config_entry: MockConfigEntry,
) -> None:
    """Reconfigure swaps the key for the same organization."""
    result = await config_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: NEW_KEY}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data == {CONF_API_KEY: NEW_KEY}


async def test_reconfigure_wrong_account(
    hass: HomeAssistant, whoami: AsyncMock, config_entry: MockConfigEntry
) -> None:
    """Reconfigure refuses a key for another organization."""
    whoami.return_value = OTHER_ORG
    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: NEW_KEY}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
    assert config_entry.data[CONF_API_KEY] == API_KEY


@pytest.mark.usefixtures("api")
async def test_options_flow(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Options offer the organization's networks and reload the entry on save."""
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    first_coordinator = config_entry.runtime_data.coordinator

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    schema = result["data_schema"].schema
    networks_selector = next(v for k, v in schema.items() if k == CONF_NETWORKS)
    assert networks_selector.config["options"] == [
        {"value": "net-a", "label": "Network A"},
        {"value": "net-b", "label": "Network B"},
    ]
    assert networks_selector.config["multiple"] is True

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_STALE_MINUTES: 10.0, CONF_NETWORKS: ["net-b"]}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {CONF_STALE_MINUTES: 10, CONF_NETWORKS: ["net-b"]}
    assert type(config_entry.options[CONF_STALE_MINUTES]) is int
    assert config_entry.state is ConfigEntryState.LOADED
    coordinator = config_entry.runtime_data.coordinator
    assert coordinator is not first_coordinator
    assert {h.network_id for h in coordinator.visible_hosts()} == {"net-b"}


@pytest.mark.usefixtures("api")
async def test_options_flow_drops_gone_networks_from_default(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """A saved network that is gone is not pre-selected and cannot block saving."""
    hass.config_entries.async_update_entry(
        config_entry,
        options={CONF_STALE_MINUTES: 5, CONF_NETWORKS: ["net-gone", "net-a"]},
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    key = next(k for k in result["data_schema"].schema if k == CONF_NETWORKS)
    assert key.default() == ["net-a"]

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_STALE_MINUTES: 5}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options[CONF_NETWORKS] == ["net-a"]


async def test_options_flow_rejects_out_of_range(
    hass: HomeAssistant, config_entry: MockConfigEntry, api
) -> None:
    """stale_minutes outside 2 to 60 is refused."""
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(config_entry.entry_id)

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_STALE_MINUTES: 61, CONF_NETWORKS: []}
        )


def test_translations_match_strings() -> None:
    """translations/en.json has the same keys as strings.json, with no references."""
    root = Path(__file__).parent.parent / "custom_components" / DOMAIN
    strings = json.loads((root / "strings.json").read_text())
    english = json.loads((root / "translations" / "en.json").read_text())

    def keys(node: Any, prefix: str = "") -> set[str]:
        if not isinstance(node, dict):
            return {prefix}
        return set().union(*(keys(v, f"{prefix}/{k}") for k, v in node.items()))

    assert keys(english) == keys(strings)
    assert "[%key:" not in json.dumps(english)
    assert {"user", "reauth_confirm", "reconfigure"} <= set(strings["config"]["step"])
    assert {"reauth_successful", "reconfigure_successful", "wrong_account"} <= set(
        strings["config"]["abort"]
    )
    assert set(strings["options"]["step"]["init"]["data"]) == {
        CONF_STALE_MINUTES,
        CONF_NETWORKS,
    }
