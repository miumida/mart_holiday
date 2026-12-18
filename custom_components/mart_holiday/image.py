"""Image platform for Mart Holiday (GS THE FRESH e-leaflet cover)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.image import ImageEntity, ImageEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import generate_entity_id
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import (
    _MART_KIND,
    ATTR_ID,
    ATTR_LEAFLET_AVAILABLE,
    ATTR_LEAFLET_COVER_URL,
    ATTR_LEAFLET_PAGE_COUNT,
    ATTR_LEAFLET_PAGE_URLS,
    ATTR_LEAFLET_PDF_URL,
    ATTR_LEAFLET_TITLE,
    ATTR_LEAFLET_URL,
    ATTR_NAME,
    CONF_MART_KIND,
    DOMAIN,
    MANUFACT,
    MART_KIND_GS,
    MODEL,
    SW_VERSION,
)
from .coordinator import GsTheFreshCoordinator, MartHolidayConfigEntry

LEAFLET_IMAGE_DESCRIPTION = ImageEntityDescription(
    key="leaflet",
    translation_key="leaflet",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MartHolidayConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up GS THE FRESH leaflet image entity from a config entry."""
    if entry.data.get(CONF_MART_KIND) != MART_KIND_GS:
        return
    coordinator = entry.runtime_data.gs_coordinator
    if coordinator is None:
        return

    shop_code = coordinator.shop_code
    unique_id = f"{DOMAIN}_{MART_KIND_GS}_{shop_code}_{LEAFLET_IMAGE_DESCRIPTION.key}"
    target_entity_id = f"image.mart_{MART_KIND_GS}_{shop_code}_{LEAFLET_IMAGE_DESCRIPTION.key}"
    ent_reg = er.async_get(hass)
    existing_entity_id = ent_reg.async_get_entity_id("image", DOMAIN, unique_id)
    if (
        existing_entity_id
        and existing_entity_id != target_entity_id
        and ent_reg.async_get(target_entity_id) is None
        and any(
            token in existing_entity_id
            for token in ("daehyeongmateu", "gssyupeomaket", "jeondan", "leaflet", shop_code.lower())
        )
    ):
        ent_reg.async_update_entity(existing_entity_id, new_entity_id=target_entity_id)

    async_add_entities([GsLeafletImageEntity(coordinator, LEAFLET_IMAGE_DESCRIPTION)])


class GsLeafletImageEntity(CoordinatorEntity[GsTheFreshCoordinator], ImageEntity):
    """GS THE FRESH e-leaflet cover image entity."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: GsTheFreshCoordinator,
        description: ImageEntityDescription,
    ) -> None:
        CoordinatorEntity.__init__(self, coordinator)
        ImageEntity.__init__(self, coordinator.hass)
        self.entity_description = description
        shop_code = coordinator.shop_code
        self.entity_id = generate_entity_id(
            "image.mart_{}",
            f"{MART_KIND_GS}_{shop_code}_{description.key}",
            hass=coordinator.hass,
        )
        self._attr_unique_id = f"{DOMAIN}_{MART_KIND_GS}_{shop_code}_{description.key}"
        self._attr_translation_placeholders = {"store_name": coordinator.store_name}
        self._attr_device_info = DeviceInfo(
            connections={(MART_KIND_GS, shop_code)},
            identifiers={(DOMAIN, MART_KIND_GS, shop_code)},
            manufacturer=MANUFACT,
            model=MODEL,
            name=f"대형마트 휴무일({_MART_KIND[MART_KIND_GS]})",
            sw_version=SW_VERSION,
        )
        self._last_cover_signature: tuple[str | None, str | None] | None = None
        self._sync_from_coordinator()

    @callback
    def _sync_from_coordinator(self) -> None:
        leaflet = self.coordinator.data.leaflet
        if not leaflet.cover_url:
            self._last_cover_signature = None
            self._attr_image_last_updated = None
            return
        sig = (leaflet.cover_url, leaflet.title)
        if sig != self._last_cover_signature:
            self._last_cover_signature = sig
            self._attr_image_last_updated = dt_util.utcnow()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._sync_from_coordinator()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        """Return bytes of the leaflet cover image."""
        leaflet = self.coordinator.data.leaflet
        if not leaflet.cover_url:
            return None
        fetched = await self.coordinator.client.async_fetch_image(
            leaflet.cover_url, leaflet.fallback_cover_url
        )
        if fetched is None:
            return None
        body, content_type = fetched
        self._attr_content_type = content_type
        return body

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        store = self.coordinator.data.store
        leaflet = self.coordinator.data.leaflet
        return {
            ATTR_ID: store.shop_code,
            ATTR_NAME: store.name,
            ATTR_LEAFLET_AVAILABLE: leaflet.available,
            ATTR_LEAFLET_TITLE: leaflet.title,
            ATTR_LEAFLET_URL: leaflet.viewer_url,
            ATTR_LEAFLET_PDF_URL: leaflet.pdf_url,
            ATTR_LEAFLET_COVER_URL: leaflet.cover_url,
            ATTR_LEAFLET_PAGE_COUNT: len(leaflet.page_urls),
            ATTR_LEAFLET_PAGE_URLS: list(leaflet.page_urls),
        }
