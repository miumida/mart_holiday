"""Mart Holiday Sensor for Home Assistant."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers import issue_registry as ir

from .client import GsStoreNotFoundError, GsTheFreshClient
from .const import (
    CONF_GUNGU,
    CONF_MART_KIND,
    CONF_SIDO,
    DOMAIN,
    ISSUE_GS_RECONFIGURE,
    MART_KIND_GS,
    PLATFORM,
)
from .coordinator import (
    GsTheFreshCoordinator,
    MartHolidayConfigEntry,
    MartHolidayRuntimeData,
)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _issue_id(entry: ConfigEntry) -> str:
    return f"{ISSUE_GS_RECONFIGURE}_{entry.entry_id}"


def _has_cause(err: BaseException, target: type[BaseException]) -> bool:
    """Walk __cause__ chain with cycle guard."""
    visited: set[int] = set()
    cur: BaseException | None = err
    while cur is not None and id(cur) not in visited:
        if isinstance(cur, target):
            return True
        visited.add(id(cur))
        cur = cur.__cause__
    return False


async def async_setup_entry(hass: HomeAssistant, entry: MartHolidayConfigEntry) -> bool:
    """Set up Mart Holiday from a config entry."""
    if entry.data.get(CONF_MART_KIND) == MART_KIND_GS:
        if not entry.data.get(CONF_SIDO) or not entry.data.get(CONF_GUNGU):
            # Legacy GS entry (old API): user must reconfigure sido/gungu/store.
            ir.async_create_issue(
                hass,
                DOMAIN,
                _issue_id(entry),
                is_fixable=False,
                is_persistent=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_GS_RECONFIGURE,
                translation_placeholders={"title": entry.title},
            )
            raise ConfigEntryError(
                translation_domain=DOMAIN,
                translation_key=ISSUE_GS_RECONFIGURE,
                translation_placeholders={"title": entry.title},
            )
        ir.async_delete_issue(hass, DOMAIN, _issue_id(entry))
        client = GsTheFreshClient(async_get_clientsession(hass))
        coordinator = GsTheFreshCoordinator(hass, entry, client)
        try:
            await coordinator.async_config_entry_first_refresh()
        except ConfigEntryNotReady as err:
            if _has_cause(err, GsStoreNotFoundError):
                raise ConfigEntryError(
                    translation_domain=DOMAIN,
                    translation_key=ISSUE_GS_RECONFIGURE,
                    translation_placeholders={"title": entry.title},
                ) from err
            raise
        entry.runtime_data = MartHolidayRuntimeData(gs_coordinator=coordinator)
    else:
        entry.runtime_data = MartHolidayRuntimeData()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORM)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORM)
    if unload_ok:
        domain_data: dict = hass.data.get(DOMAIN, {})
        domain_data.pop(entry.entry_id, None)
        if not domain_data:
            hass.data.pop(DOMAIN, None)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove leftover repair issue when the entry is deleted."""
    ir.async_delete_issue(hass, DOMAIN, _issue_id(entry))
