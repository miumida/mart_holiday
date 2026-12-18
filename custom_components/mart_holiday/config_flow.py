"""Config flow for Mart Holiday."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .client import (
    EmartBranchSummary,
    EmartClient,
    GsStore,
    GsTheFreshClient,
    LotteMartClient,
    LotteStore,
    MartHolidayConnectionError,
)
from .const import (
    _COSTCO_STORES,
    _MART_KIND,
    CONF_AREA,
    CONF_EMART_TYPE,
    CONF_GUNGU,
    CONF_MART_CODE,
    CONF_MART_KIND,
    CONF_NAME,
    CONF_SIDO,
    DOMAIN,
    EMART_AREAS,
    EMART_STORE_TYPES,
    LOTTE_AREAS,
    MART_KIND_COSTCO,
    MART_KIND_EMART,
    MART_KIND_GS,
    MART_KIND_HOMEPLUS,
    MART_KIND_LOTTE,
)

_LOGGER = logging.getLogger(__name__)


# mart_kind -> first type-specific step (GS uses gs_sido -> gs_gungu -> gs_store)
MART_KIND_STEPS: dict[str, str] = {
    MART_KIND_EMART: "emart",
    MART_KIND_LOTTE: "lotte",
    MART_KIND_HOMEPLUS: "homeplus",
    MART_KIND_COSTCO: "costco",
    MART_KIND_GS: "gs_sido",
}


def _unique_id(kind: str, code: str) -> str:
    return f"mart-holiday-{kind}-{code}"


def _dropdown(options: list[SelectOptionDict]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
    )


class MartHolidayConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Mart Holiday."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize flow."""
        self._mart_kind: str | None = None
        self._sido: str | None = None
        self._gungu: str | None = None
        self._stores: dict[str, GsStore] = {}
        self._client: GsTheFreshClient | None = None
        self._lotte_area: str | None = None
        self._lotte_stores: dict[str, LotteStore] = {}
        self._lotte_client: LotteMartClient | None = None
        self._emart_type: str | None = None
        self._emart_area: str | None = None
        self._emart_branches: dict[str, EmartBranchSummary] = {}
        self._emart_client: EmartClient | None = None

    @property
    def _gs(self) -> GsTheFreshClient:
        if self._client is None:
            self._client = GsTheFreshClient(async_get_clientsession(self.hass))
        return self._client

    @property
    def _lotte(self) -> LotteMartClient:
        if self._lotte_client is None:
            self._lotte_client = LotteMartClient(async_get_clientsession(self.hass))
        return self._lotte_client

    @property
    def _emart(self) -> EmartClient:
        if self._emart_client is None:
            self._emart_client = EmartClient(async_get_clientsession(self.hass))
        return self._emart_client

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select mart kind."""
        if user_input is not None:
            self._mart_kind = user_input[CONF_MART_KIND]
            return await getattr(self, f"async_step_{MART_KIND_STEPS[self._mart_kind]}")()

        schema = vol.Schema(
            {
                vol.Required(CONF_MART_KIND): _dropdown(
                    [SelectOptionDict(value=k, label=v) for k, v in _MART_KIND.items()]
                )
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def _async_create_simple_entry(
        self, kind: str, code: str, name: str | None
    ) -> ConfigFlowResult:
        """Create entry for marts identified by a single store code."""
        code = str(code).strip()
        name = (str(name).strip() if name else "") or code
        await self.async_set_unique_id(_unique_id(kind, code))
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=f"{_MART_KIND[kind]}({name})",
            data={CONF_MART_KIND: kind, CONF_MART_CODE: code, CONF_NAME: name},
        )

    async def _async_code_name_step(
        self, step_id: str, kind: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Shared form: store code + display name."""
        errors: dict[str, str] = {}
        if user_input is not None:
            code = str(user_input[CONF_MART_CODE]).strip()
            name = str(user_input[CONF_NAME]).strip()
            if not code:
                errors[CONF_MART_CODE] = "invalid_code"
            elif not name:
                errors[CONF_NAME] = "invalid_name"
            else:
                return await self._async_create_simple_entry(kind, code, name)

        schema = vol.Schema(
            {vol.Required(CONF_MART_CODE): str, vol.Required(CONF_NAME): str}
        )
        if user_input is not None:
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)

    async def async_step_emart(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """E-mart: select store type."""
        if user_input is not None:
            self._emart_type = user_input[CONF_EMART_TYPE]
            return await self.async_step_emart_area()

        schema = vol.Schema(
            {
                vol.Required(CONF_EMART_TYPE): _dropdown(
                    [SelectOptionDict(value=code, label=label) for code, label in EMART_STORE_TYPES]
                )
            }
        )
        return self.async_show_form(step_id="emart", data_schema=schema)

    async def async_step_emart_area(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """E-mart: select province/city."""
        assert self._emart_type is not None
        if user_input is not None:
            self._emart_area = user_input[CONF_AREA]
            return await self.async_step_emart_store()

        try:
            branches = await self._emart.async_get_branches(self._emart_type)
        except MartHolidayConnectionError as err:
            _LOGGER.debug("E-mart branch lookup failed: %s", err)
            return self.async_abort(reason="emart_cannot_connect")

        counts: dict[str, int] = {}
        for b in branches:
            counts[b.area_code] = counts.get(b.area_code, 0) + 1

        options = [
            SelectOptionDict(value=code, label=f"{label} ({counts[code]})")
            for code, label in EMART_AREAS
            if counts.get(code, 0) > 0
        ]
        if not options:
            return self.async_abort(reason="no_emart_store")

        schema = vol.Schema({vol.Required(CONF_AREA): _dropdown(options)})
        return self.async_show_form(step_id="emart_area", data_schema=schema)

    async def async_step_emart_store(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """E-mart: select branch."""
        assert self._emart_type is not None and self._emart_area is not None
        if user_input is not None:
            branch = self._emart_branches[user_input[CONF_MART_CODE]]
            display_name = branch.name.removeprefix("이마트 ").strip() or branch.name
            return await self._async_create_simple_entry(
                MART_KIND_EMART, branch.branch_id, display_name
            )

        try:
            branches = await self._emart.async_get_branches(
                self._emart_type, self._emart_area
            )
        except MartHolidayConnectionError as err:
            _LOGGER.debug("E-mart area branch lookup failed: %s", err)
            return self.async_abort(reason="emart_cannot_connect")
        if not branches:
            return self.async_abort(reason="no_emart_store")

        self._emart_branches = {b.branch_id: b for b in branches}
        options = [
            SelectOptionDict(
                value=b.branch_id,
                label=f"{b.name} - {b.address}" if b.address else b.name,
            )
            for b in branches
        ]
        schema = vol.Schema({vol.Required(CONF_MART_CODE): _dropdown(options)})
        return self.async_show_form(step_id="emart_store", data_schema=schema)

    async def async_step_lotte(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Lotte Mart: select region (area)."""
        if user_input is not None:
            self._lotte_area = user_input[CONF_AREA]
            return await self.async_step_lotte_store()

        schema = vol.Schema(
            {
                vol.Required(CONF_AREA): _dropdown(
                    [SelectOptionDict(value=code, label=label) for code, label in LOTTE_AREAS]
                )
            }
        )
        return self.async_show_form(step_id="lotte", data_schema=schema)

    async def async_step_lotte_store(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Lotte Mart: select store in the chosen region."""
        assert self._lotte_area is not None
        if user_input is not None:
            store = self._lotte_stores[user_input[CONF_MART_CODE]]
            return await self._async_create_simple_entry(
                MART_KIND_LOTTE, store.name, store.name
            )

        try:
            stores = await self._lotte.async_get_stores_by_area(self._lotte_area)
        except MartHolidayConnectionError as err:
            _LOGGER.debug("Lotte Mart store lookup failed: %s", err)
            return self.async_abort(reason="lotte_cannot_connect")
        if not stores:
            return self.async_abort(reason="no_lotte_store")

        self._lotte_stores = {s.name: s for s in stores}
        options: list[SelectOptionDict] = []
        for s in stores:
            prefix = f"[{s.brand}] " if s.brand and s.brand != "롯데마트" else ""
            label = f"{prefix}{s.name} - {s.address}" if s.address else f"{prefix}{s.name}"
            options.append(SelectOptionDict(value=s.name, label=label))

        schema = vol.Schema({vol.Required(CONF_MART_CODE): _dropdown(options)})
        return self.async_show_form(step_id="lotte_store", data_schema=schema)

    async def async_step_homeplus(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Homeplus: storId."""
        return await self._async_code_name_step("homeplus", MART_KIND_HOMEPLUS, user_input)

    async def async_step_costco(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Costco: pick from the built-in store table (no network)."""
        if user_input is not None:
            code = user_input[CONF_MART_CODE]
            return await self._async_create_simple_entry(MART_KIND_COSTCO, code, _COSTCO_STORES[code][0])

        schema = vol.Schema(
            {
                vol.Required(CONF_MART_CODE): _dropdown(
                    [
                        SelectOptionDict(value=code, label=info[0])
                        for code, info in _COSTCO_STORES.items()
                    ]
                )
            }
        )
        return self.async_show_form(step_id="costco", data_schema=schema)

    async def async_step_gs_sido(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select sido (GS THE FRESH)."""
        if user_input is not None and CONF_SIDO in user_input:
            self._sido = user_input[CONF_SIDO]
            return await self.async_step_gs_gungu()

        try:
            regions = await self._gs.async_get_sido()
        except MartHolidayConnectionError as err:
            _LOGGER.debug("GS sido lookup failed: %s", err)
            return self.async_abort(reason="cannot_connect")
        if not regions:
            return self.async_abort(reason="cannot_connect")

        schema = vol.Schema(
            {
                vol.Required(CONF_SIDO): _dropdown(
                    [SelectOptionDict(value=r.code, label=r.name) for r in regions]
                )
            }
        )
        return self.async_show_form(step_id="gs_sido", data_schema=schema)

    async def async_step_gs_gungu(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select gungu (GS THE FRESH)."""
        if user_input is not None:
            self._gungu = user_input[CONF_GUNGU]
            return await self.async_step_gs_store()

        assert self._sido is not None
        try:
            regions = await self._gs.async_get_gungu(self._sido)
        except MartHolidayConnectionError as err:
            _LOGGER.debug("GS gungu lookup failed: %s", err)
            return self.async_abort(reason="cannot_connect")
        if not regions:
            return self.async_abort(reason="no_gungu")

        schema = vol.Schema(
            {
                vol.Required(CONF_GUNGU): _dropdown(
                    [
                        SelectOptionDict(value=r.code, label=f"{r.name} ({r.code})")
                        for r in regions
                    ]
                )
            }
        )
        return self.async_show_form(step_id="gs_gungu", data_schema=schema)

    async def async_step_gs_store(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select store (GS THE FRESH)."""
        assert self._sido is not None and self._gungu is not None
        if user_input is not None:
            store = self._stores[user_input[CONF_MART_CODE]]
            data = {
                CONF_MART_KIND: MART_KIND_GS,
                CONF_MART_CODE: store.shop_code,
                CONF_NAME: store.name,
                CONF_SIDO: self._sido,
                CONF_GUNGU: self._gungu,
            }
            await self.async_set_unique_id(_unique_id(MART_KIND_GS, store.shop_code))
            title = f"{_MART_KIND[MART_KIND_GS]}({store.name})"
            if self.source == SOURCE_RECONFIGURE:
                self._abort_if_unique_id_mismatch(reason="store_mismatch")
                return self.async_update_reload_and_abort(
                    self._get_reconfigure_entry(), title=title, data=data
                )
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=title, data=data)

        try:
            stores = await self._gs.async_get_stores(self._sido, self._gungu)
        except MartHolidayConnectionError as err:
            _LOGGER.debug("GS store lookup failed: %s", err)
            return self.async_abort(reason="cannot_connect")
        if not stores:
            return self.async_abort(reason="no_store")

        self._stores = {s.shop_code: s for s in stores}
        options = [
            SelectOptionDict(
                value=s.shop_code,
                label=f"{s.name} - {s.address}" if s.address else s.name,
            )
            for s in sorted(stores, key=lambda s: s.name)
        ]
        schema = vol.Schema({vol.Required(CONF_MART_CODE): _dropdown(options)})
        return self.async_show_form(step_id="gs_store", data_schema=schema)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure GS THE FRESH store region (required for legacy GS entries)."""
        entry = self._get_reconfigure_entry()
        if entry.data.get(CONF_MART_KIND) != MART_KIND_GS:
            return self.async_abort(reason="reconfigure_not_supported")
        self._mart_kind = MART_KIND_GS
        return await self.async_step_gs_sido()
