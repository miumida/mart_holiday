"""Sensor platform for Mart Holiday."""

from __future__ import annotations

import calendar
from datetime import datetime, timedelta
import logging

import aiohttp
from bs4 import BeautifulSoup

from homeassistant.components.sensor import SensorEntity
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity, generate_entity_id
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .client import (
    EmartClient,
    EmartStoreNotFoundError,
    LotteMartClient,
    LotteStoreNotFoundError,
    MartHolidayConnectionError,
    next_holiday as gs_next_holiday,
    parse_lotte_holidays,
)
from .const import (
    _COSTCO_STORES,
    _MART_KIND,
    _MART_NAME,
    ATTR_ADDR,
    ATTR_BUSSINESS_HOURS,
    ATTR_DAYOFF,
    ATTR_HOLIDATE,
    ATTR_HOLIDAY,
    ATTR_HOLIDAY_1,
    ATTR_HOLIDAY_2,
    ATTR_HOLIDAY_3,
    ATTR_ID,
    ATTR_LEAFLET_AVAILABLE,
    ATTR_LEAFLET_COVER_URL,
    ATTR_LEAFLET_PAGE_COUNT,
    ATTR_LEAFLET_PAGE_URLS,
    ATTR_LEAFLET_PDF_URL,
    ATTR_LEAFLET_TITLE,
    ATTR_LEAFLET_URL,
    ATTR_NAME,
    ATTR_OPERTIME,
    ATTR_TEL,
    CONF_GUNGU,
    CONF_MART_CODE,
    CONF_MART_KIND,
    CONF_NAME,
    CONF_SIDO,
    DEFAULT_MART_ALPHA_ICON,
    DOMAIN,
    HOMEPLUS_DETAIL_URL,
    MANUFACT,
    MART_KIND_COSTCO,
    MART_KIND_EMART,
    MART_KIND_GS,
    MART_KIND_HOMEPLUS,
    MART_KIND_LOTTE,
    MODEL,
    SW_VERSION,
)
from .coordinator import GsTheFreshCoordinator

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(seconds=14400)

async def async_setup_entry(hass, config_entry, async_add_entities):
    """Add a entity from a config_entry."""
    mart_kind = config_entry.data[CONF_MART_KIND]
    if mart_kind == MART_KIND_GS:
        coordinator = config_entry.runtime_data.gs_coordinator
        if coordinator is None:
            return
        async_add_entities([GsMartHolidaySensor(coordinator)])
        return

    hass.data.setdefault(DOMAIN, {})
    if config_entry.entry_id not in hass.data[DOMAIN]:
        hass.data[DOMAIN][config_entry.entry_id] = []
    
    mart_code = config_entry.data[CONF_MART_CODE]

    sensors = []

    try:
        api = martAPI(hass, config_entry)

        await api.update()

        mart = martSensor(api)

        sensors.append(mart)
    except MartHolidayConnectionError as ex:
        raise ConfigEntryNotReady(f'[{DOMAIN}] Mart connection failed: {ex}') from ex
    except LotteStoreNotFoundError as ex:
        _LOGGER.error('[%s] Lotte Mart store \'%s\' not found: %s', DOMAIN, mart_code, ex)
        return
    except EmartStoreNotFoundError as ex:
        _LOGGER.error('[%s] E-mart branch \'%s\' not found: %s', DOMAIN, mart_code, ex)
        return
    except Exception as ex:
        _LOGGER.error(f'[{DOMAIN}] Failed to update mart API status Error: %s', ex)

    async_add_entities(sensors, True)

    hass.data[DOMAIN][config_entry.entry_id].extend(sensors)

    if mart_kind == MART_KIND_COSTCO:
        @callback
        def _handle_every_full_hour(now: datetime) -> None:
            for sensor in hass.data[DOMAIN][config_entry.entry_id]:
                if sensor._mart_kind == MART_KIND_COSTCO:
                    sensor.async_schedule_update_ha_state(True)

        # 매 시간 0분 0초에 실행 (언로드 시 자동 해제)
        unsub = async_track_time_change(
            hass,
            _handle_every_full_hour,
            minute=[0],
            second=0,
        )
        config_entry.async_on_unload(unsub)


class martAPI:
    """mart API."""
    def __init__(self, hass, config_entry):
        self._hass  = hass

        self._mart_kind = config_entry.data[CONF_MART_KIND]
        self._mart_code = config_entry.data[CONF_MART_CODE]
        self._mart_name = config_entry.data[CONF_NAME]

        self._session   = async_get_clientsession(self._hass)
        self._lotte_client = LotteMartClient(self._session) if self._mart_kind == MART_KIND_LOTTE else None
        self._emart_client = EmartClient(self._session) if self._mart_kind == MART_KIND_EMART else None

        self._entity_id = generate_entity_id('sensor.mart_{}', '{}_{}'.format(self._mart_kind, self._mart_code), hass= hass)

        self.result = {}

    async def _get(self, url: str) -> str:
        async with self._session.get(
            url, timeout=aiohttp.ClientTimeout(total=30)
        ) as response:
            response.raise_for_status()
            return await response.text(errors="replace")

    async def update(self):
        if self._mart_kind == MART_KIND_EMART:
            await self.updateEmart()
            return
        if self._mart_kind == MART_KIND_LOTTE:
            await self.updateLotte()
            return

        if self._mart_kind == MART_KIND_HOMEPLUS:
            self.parseHomeplus(await self._get(HOMEPLUS_DETAIL_URL.format(self._mart_code)))
        elif self._mart_kind == MART_KIND_COSTCO:
            self.calcCostco()

            if self.result[self._mart_code].get(ATTR_HOLIDATE) is None:
                self.calcCostco(None, None, True)

    async def updateEmart(self):
        """E-mart / Traders / Everyday / No Brand via EmartClient."""
        today = dt_util.now().date()
        detail = await self._emart_client.async_get_branch_detail(
            self._mart_code, today=today
        )
        nxt = gs_next_holiday(detail.holidays, today)
        info = {
            ATTR_ID: self._mart_code,
            ATTR_NAME: self._mart_name or detail.name,
            ATTR_TEL: detail.tel,
            ATTR_ADDR: detail.address,
            ATTR_BUSSINESS_HOURS: detail.business_hours,
            ATTR_DAYOFF: detail.day_off_raw,
            ATTR_HOLIDATE: nxt.isoformat() if nxt else None,
        }
        for idx, day in enumerate(detail.holidays, start=1):
            info[f"holiday_{idx}"] = day.isoformat()
        self.result = {self._mart_code: info}

    async def updateLotte(self):
        """Lotte Mart / MAXX / sub-brands via LotteMartClient."""
        today = dt_util.now().date()
        store = await self._lotte_client.async_find_store(self._mart_code, today=today)
        nxt = gs_next_holiday(store.holidays, today)
        info = {
            ATTR_ID: self._mart_code,
            ATTR_NAME: store.name,
            ATTR_TEL: store.tel,
            ATTR_ADDR: store.address,
            ATTR_BUSSINESS_HOURS: store.business_hours,
            ATTR_DAYOFF: store.day_off_raw,
            ATTR_HOLIDATE: nxt.isoformat() if nxt else None,
        }
        for idx, day in enumerate(store.holidays, start=1):
            info[f"holiday_{idx}"] = day.isoformat()
        self.result = {self._mart_code: info}


    def parseHomeplus(self, html: str) -> None:
        soup = BeautifulSoup(html, 'html.parser')
        store_detail = soup.find("dl", {"class": "shop_detail_01"})
        dds = store_detail.find_all("dd")

        opertime = dds[0].get_text().strip()
        holiday = dds[1].get_text().strip()
        tel = dds[2].get_text().strip()
        addr = dds[4].get_text().strip().replace("길 찾기", "")

        today = dt_util.now().date()
        holidays = parse_lotte_holidays(holiday, today)
        nxt = gs_next_holiday(holidays, today)

        info = {
            ATTR_ID: self._mart_code,
            ATTR_NAME: self._mart_name,
            ATTR_TEL: tel,
            ATTR_ADDR: addr,
            ATTR_DAYOFF: holiday,
            ATTR_HOLIDAY: nxt.isoformat() if nxt else holiday,
            ATTR_OPERTIME: opertime,
            ATTR_HOLIDATE: nxt.isoformat() if nxt else None,
        }
        for idx, day in enumerate(holidays, start=1):
            info[f"holiday_{idx}"] = day.isoformat()

        self.result = {self._mart_code: info}


    def calcCostco(self, year=None, month=None, next=False):
        """Update function for updating api information."""
        try:
            arr_holi = []
            
            dt = datetime.now()

            pYear  = dt.strftime("%Y") if year is None else year
            pMonth = dt.strftime("%m") if month is None else month

            if next:
                if int(pMonth) == 12:
                    pMonth = "01"
                    pYear  = str(int(pYear) + 1)
                else:
                    pMonth = str(int(pMonth) + 1)

            monthInfo = calendar.monthrange(int(pYear), int(pMonth))

            data_1st = datetime(year=int(pYear), month=int(pMonth), day=1)
            
            # 1월은 1/1일을 무조건 휴무일로 처리
            if ( int(pMonth) == 1 ):
                arr_holi.append(data_1st)

            costco_1st_holiday = _COSTCO_STORES[self._mart_code][1]
            costco_2nd_holiday = _COSTCO_STORES[self._mart_code][2]

            #둘째주
            addCnt_1st = 0
            addCnt_2nd = 0

            if monthInfo[0] != costco_1st_holiday:
                for i in range(1,7):
                    data_accu = data_1st + timedelta(days=i)
                    if costco_1st_holiday == data_accu.weekday():
                        diff =  data_accu - data_1st
                        addCnt_1st = diff.days

            if monthInfo[0] != costco_2nd_holiday:
                if costco_1st_holiday == costco_2nd_holiday:
                    addCnt_2nd = addCnt_1st
                else:
                    for i in range(1,7):
                        data_accu = data_1st + timedelta(days=i)
                        if costco_2nd_holiday == data_accu.weekday():
                            diff =  data_accu - data_1st
                            addCnt_2nd = diff.days

            month_tmp_1 = []
            i = addCnt_1st
            while i < monthInfo[1]:
                month_tmp_1.append(data_1st + timedelta(days=i))
                i += 7

            #넷째주
            month_tmp_2 = []
            i = addCnt_2nd
            while i < monthInfo[1]:
                month_tmp_2.append(data_1st + timedelta(days=i))
                i += 7

            arr_holi.append(month_tmp_1[1])
            arr_holi.append(month_tmp_2[3])

            #가까운 휴무일 지정
            holidate = self.get_next_holiday(arr_holi, True)

            mart_dict = {}
            mart_dict[self._mart_code] = {
                ATTR_ID       : self._mart_code,
                ATTR_NAME     : self._mart_name,

                ATTR_HOLIDATE   : holidate,
                ATTR_HOLIDAY_1  : self.d2s(arr_holi[0]),
                ATTR_HOLIDAY_2  : self.d2s(arr_holi[1]),
                ATTR_HOLIDAY_3  : (self.d2s(arr_holi[2]) if len(arr_holi) > 2 else '-'),
            }

            self.result = mart_dict

        except Exception as ex:
            _LOGGER.error('Failed to update Costco API status Error: %s', ex)
            raise
        
    def d2s(self, val):
        if val is None:
            return None
        
        if isinstance(val, str):
            val = datetime.strptime(val, "%Y-%m-%d")
        elif isinstance(val, datetime):
            pass
        else:
            return None
        
        return val.strftime("%Y-%m-%d")

    def get_next_holiday(self, arr, text=False):
        #현재 날짜 가져오기
        curr = datetime.today()
        
        next_dates = [date for date in sorted(arr) if (date + timedelta(days=1)) >= curr ]
        
        #결과가 없으면 None을 반환
        if not next_dates:
            return None

        #결과가 있으면 첫 번째 날짜를 반환
        return self.d2s(next_dates[0]) if text else next_dates[0]


class martSensor(Entity):
    def __init__(self, api):
        self._api       = api

        self._mart_kind = api._mart_kind
        self._mart_name = api._mart_name
        self._mart_code = api._mart_code

        self.entity_id  = api._entity_id

        self._holidate  = None
        self.marts      = {}

    @property
    def unique_id(self):
        """Return the entity ID."""
        return 'sensor.mart_holiday_{}_{}'.format(self._mart_kind, self._mart_code)

    @property
    def name(self):
        """Return the name of the sensor, if any."""
        return _MART_NAME[self._mart_kind].format(self._mart_name)

    @property
    def icon(self):
        """Icon to use in the frontend, if any."""
        return DEFAULT_MART_ALPHA_ICON.format(self._mart_kind)

    @property
    def state(self):
        """Return the state of the sensor."""
        return self._holidate

    async def async_update(self):
        """Get the latest state of the sensor."""
        if self._api is None:
            return

        await self._api.update()
        marts_dict = self._api.result

        self._holidate = marts_dict[self._mart_code].get(ATTR_HOLIDATE, '-')

        marts_dict[self._mart_code]['syncdate'] = dt_util.now()

        self.marts = marts_dict

    @property
    def extra_state_attributes(self):
        """Attributes."""
        return self.marts.get(self._mart_code, {})

    @property
    def device_info(self):
        """Return device registry information for this entity."""
        return {
            "connections": {(self._mart_kind, self._mart_code)},
            "identifiers": {
                (
                    DOMAIN,
                    self._mart_kind,
                    self._mart_code,
                )
            },
            "manufacturer": MANUFACT,
            "model": MODEL,
            "name": "대형마트 휴무일({})".format(_MART_KIND[self._mart_kind]),
            "sw_version": SW_VERSION,
        }


class GsMartHolidaySensor(CoordinatorEntity[GsTheFreshCoordinator], SensorEntity):
    """GS THE FRESH holiday sensor backed by shared GsTheFreshCoordinator."""

    def __init__(self, coordinator: GsTheFreshCoordinator) -> None:
        super().__init__(coordinator)
        shop_code = coordinator.shop_code
        store_name = coordinator.store_name
        self.entity_id = generate_entity_id(
            "sensor.mart_{}",
            f"{MART_KIND_GS}_{shop_code}",
            hass=coordinator.hass,
        )
        self._attr_unique_id = f"sensor.mart_holiday_{MART_KIND_GS}_{shop_code}"
        self._attr_name = _MART_NAME[MART_KIND_GS].format(store_name)
        self._attr_icon = DEFAULT_MART_ALPHA_ICON.format(MART_KIND_GS)
        self._attr_device_info = DeviceInfo(
            connections={(MART_KIND_GS, shop_code)},
            identifiers={(DOMAIN, MART_KIND_GS, shop_code)},
            manufacturer=MANUFACT,
            model=MODEL,
            name=f"대형마트 휴무일({_MART_KIND[MART_KIND_GS]})",
            sw_version=SW_VERSION,
        )

    @property
    def native_value(self) -> str | None:
        nxt = gs_next_holiday(
            self.coordinator.data.store.holidays, dt_util.now().date()
        )
        return nxt.isoformat() if nxt else None

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        store = self.coordinator.data.store
        leaflet = self.coordinator.data.leaflet
        attrs: dict[str, object] = {
            ATTR_ID: store.shop_code,
            ATTR_NAME: store.name,
            ATTR_ADDR: store.address,
            ATTR_HOLIDATE: self.native_value,
            ATTR_DAYOFF: store.day_off_raw,
            ATTR_BUSSINESS_HOURS: (
                f"{store.begin_time}~{store.end_time}"
                if store.begin_time and store.end_time
                else None
            ),
            CONF_SIDO: self.coordinator.sido,
            CONF_GUNGU: self.coordinator.gungu,
            ATTR_LEAFLET_AVAILABLE: leaflet.available,
            ATTR_LEAFLET_TITLE: leaflet.title,
            ATTR_LEAFLET_URL: leaflet.viewer_url,
            ATTR_LEAFLET_PDF_URL: leaflet.pdf_url,
            ATTR_LEAFLET_COVER_URL: leaflet.cover_url,
            ATTR_LEAFLET_PAGE_COUNT: len(leaflet.page_urls),
            ATTR_LEAFLET_PAGE_URLS: list(leaflet.page_urls),
            "syncdate": dt_util.now(),
        }
        for idx, day in enumerate(store.holidays, start=1):
            attrs[f"holiday_{idx}"] = day.isoformat()
        return attrs

