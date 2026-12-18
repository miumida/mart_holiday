"""DataUpdateCoordinator and runtime data for Mart Holiday."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import (
    GsLeafletMeta,
    GsStore,
    GsStoreNotFoundError,
    GsTheFreshClient,
    MartHolidayConnectionError,
)
from .const import (
    CONF_GUNGU,
    CONF_MART_CODE,
    CONF_SIDO,
    DOMAIN,
    ISSUE_GS_RECONFIGURE,
)

_LOGGER = logging.getLogger(__name__)

GS_UPDATE_INTERVAL = timedelta(hours=4)


@dataclass(frozen=True, slots=True)
class GsStoreData:
    """Combined GS THE FRESH store and leaflet data."""

    store: GsStore
    leaflet: GsLeafletMeta


@dataclass(slots=True)
class MartHolidayRuntimeData:
    """Runtime data stored on ConfigEntry."""

    gs_coordinator: GsTheFreshCoordinator | None = None


type MartHolidayConfigEntry = ConfigEntry[MartHolidayRuntimeData]


class GsTheFreshCoordinator(DataUpdateCoordinator[GsStoreData]):
    """Coordinator sharing GS THE FRESH store and leaflet updates."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: GsTheFreshClient,
    ) -> None:
        self.client = client
        self.entry = entry
        self.sido: str = entry.data[CONF_SIDO]
        self.gungu: str = entry.data[CONF_GUNGU]
        self.shop_code: str = entry.data[CONF_MART_CODE]
        self.store_name: str = entry.data[CONF_NAME]
        # Set config_entry before super().__init__ for HA 2023.x and 2024.x+ compatibility.
        self.config_entry = entry
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_gs_{self.shop_code}",
            update_interval=GS_UPDATE_INTERVAL,
        )

    async def _async_update_data(self) -> GsStoreData:
        try:
            store = await self.client.async_get_store(
                self.sido, self.gungu, self.shop_code
            )
        except GsStoreNotFoundError as err:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                f"{ISSUE_GS_RECONFIGURE}_{self.entry.entry_id}",
                is_fixable=False,
                is_persistent=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_GS_RECONFIGURE,
                translation_placeholders={"title": self.entry.title},
            )
            raise UpdateFailed(str(err)) from err
        except MartHolidayConnectionError as err:
            raise UpdateFailed(f"GS THE FRESH update failed: {err}") from err

        leaflet = await self.client.async_get_leaflet_meta(store)
        return GsStoreData(store=store, leaflet=leaflet)
