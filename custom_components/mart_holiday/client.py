"""External mart store/holiday API clients (Home Assistant independent)."""

from __future__ import annotations

import asyncio
import calendar
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser
import json
import logging
import re
import time
from typing import Any
from urllib.parse import urljoin

import aiohttp
from bs4 import BeautifulSoup

_LOGGER = logging.getLogger(__name__)

GS_BASE_URL = "https://www.gsretail.com"
GS_SIDO_URL = f"{GS_BASE_URL}/api/homepage/common/common/selectCommCdByGrpId"
GS_GUNGU_URL = f"{GS_BASE_URL}/api/gsapi/gis/searchGungu"
GS_STORE_URL = f"{GS_BASE_URL}/api/homepage/brand/storeSearch/selectGtfStores"
GS_SIDO_GROUP_CODE = "GS25_BRFS_REGN_DV_CD"
# Without this header the API answers in YAML.
GS_HEADERS = {"Accept": "application/json"}

DEFAULT_TIMEOUT = 15
IMAGE_TIMEOUT = 25
REGION_CACHE_TTL = 24 * 3600
STORE_CACHE_TTL = 10 * 60
LEAFLET_CACHE_TTL = 30 * 60
MAX_IMAGE_CACHE_ENTRIES = 2
NO_LEAFLET_MARKER = "전단이 없습니다"
_BOOKCODE_RE = re.compile(r"\bbookcode\s*=\s*['\"]([A-Za-z0-9_-]+)['\"]")
_BOOKCODE_INPUT_RE = re.compile(
    r'name=["\']bookcode["\'][^>]*value=["\']([A-Za-z0-9_-]+)["\']',
    re.IGNORECASE,
)

LOTTE_BASE_URL = "https://company.lottemart.com"
LOTTE_SEARCH_URL = f"{LOTTE_BASE_URL}/shop/shop_search.asp"
LOTTE_SEARCH_TYPE_URL = f"{LOTTE_BASE_URL}/shop/shop_search_type.asp"
LOTTE_PRIMARY_BRANDS = frozenset({"롯데마트", "MAXX", "빅마켓", "롯데슈퍼"})
_LOTTE_PREFIXES = ("맥스 ", "그랑그로서리 ", "제타플렉스 ", "토이저러스 ", "보틀벙커 ")
_MMDD_RE = re.compile(r"(\d{1,2})\s*/\s*(\d{1,2})")
_NTH_WEEKDAY_RE = re.compile(r"(\d(?:\s*,\s*\d)*)\s*번째\s*([월화수목금토일])요일")
_KOR_WEEKDAY = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}

EMART_SEARCH_LIST_URL = "https://store.emart.com/branch/searchList.do"
EMART_BRANCH_VIEW_URL = "https://emartapp.emart.com/branch/view.do"


class MartHolidayError(Exception):
    """Base error for this integration."""


class MartHolidayConnectionError(MartHolidayError):
    """Network, HTTP or payload format error."""


class GsStoreNotFoundError(MartHolidayError):
    """Configured store does not exist in the selected region."""


class LotteStoreNotFoundError(MartHolidayError):
    """Configured Lotte Mart store was not found."""


class EmartStoreNotFoundError(MartHolidayError):
    """Configured E-mart branch ID was not found."""


@dataclass(frozen=True, slots=True)
class EmartBranchSummary:
    """E-mart / Traders / Everyday / No Brand directory entry."""

    branch_id: str
    name: str
    category: str
    area_code: str
    address: str | None
    tel: str | None


@dataclass(frozen=True, slots=True)
class EmartBranchDetail:
    """E-mart branch holiday and operating details."""

    branch_id: str
    name: str | None
    address: str | None
    business_hours: str | None
    tel: str | None
    day_off_raw: str | None
    holidays: list[date] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class LotteStore:
    """Lotte Mart / MAXX / sub-brand store."""

    brand: str
    name: str
    address: str | None
    business_hours: str | None
    tel: str | None
    day_off_raw: str | None
    holidays: list[date] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class GsRegion:
    """Sido or gungu."""

    code: str
    name: str


@dataclass(frozen=True, slots=True)
class GsLeafletMeta:
    """GS THE FRESH e-leaflet metadata."""

    viewer_url: str | None = None
    pdf_url: str | None = None
    title: str | None = None
    cover_url: str | None = None
    fallback_cover_url: str | None = None
    page_urls: tuple[str, ...] = ()
    available: bool = False


@dataclass(frozen=True, slots=True)
class GsStore:
    """GS THE FRESH store."""

    shop_code: str
    name: str
    address: str | None
    begin_time: str | None
    end_time: str | None
    holidays: list[date] = field(default_factory=list)
    day_off_raw: str | None = None
    leaflet_url: str | None = None
    leaflet_pdf_url: str | None = None


def parse_day_off(raw: str | None) -> list[date]:
    """Parse '20261213,20261227' into sorted unique dates; invalid parts are ignored."""
    if not raw:
        return []
    result: set[date] = set()
    for part in str(raw).split(","):
        token = part.strip()
        if len(token) != 8 or not token.isdigit():
            continue
        try:
            result.add(datetime.strptime(token, "%Y%m%d").date())
        except ValueError:
            continue
    return sorted(result)


def next_holiday(days: list[date], today: date) -> date | None:
    """Return the first holiday on or after today."""
    return next((d for d in sorted(days) if d >= today), None)


def format_hhmm(value: Any) -> str | None:
    """1000 -> '10:00'; 0, None or invalid -> None."""
    try:
        num = int(value)
    except (TypeError, ValueError):
        return None
    if num <= 0:
        return None
    hours, minutes = divmod(num, 100)
    if hours > 24 or minutes > 59:
        return None
    return f"{hours:02d}:{minutes:02d}"


def is_no_leaflet_viewer(url: str | None, title: str | None = None) -> bool:
    """Return True if the viewer URL or title indicates no active leaflet."""
    if not url:
        return True
    if url.rstrip("/").endswith("/gsp0"):
        return True
    return title is not None and NO_LEAFLET_MARKER in title


def parse_http_url(raw: Any) -> str | None:
    """Return stripped http/https URL or None."""
    if not isinstance(raw, str):
        return None
    url = raw.strip()
    return url if url.startswith(("http://", "https://")) else None


def parse_leaflet_pdf_url(raw: Any, viewer_url: str | None = None) -> str | None:
    """Extract working PDF URL from hmpgLefltMobileUrl."""
    if not isinstance(raw, str) or is_no_leaflet_viewer(viewer_url):
        return None
    urls = [
        part.strip()
        for part in raw.split(",")
        if part.strip().startswith(("http://", "https://"))
    ]
    if not urls:
        return None
    for url in urls:
        if "file.gsretail.me" in url:
            return url
    return urls[-1]


def normalize_cover_url(raw_url: str | None, viewer_url: str) -> str | None:
    """Resolve og:image or page src against viewer_url and upgrade GS hosts to HTTPS."""
    if not raw_url:
        return None
    resolved = urljoin(viewer_url, raw_url.strip())
    for host in ("http://web.gsretail.me/", "http://webcontents.gsretail.me/"):
        if resolved.startswith(host):
            resolved = "https://" + resolved[len("http://") :]
            break
    return resolved if resolved.startswith(("http://", "https://")) else None


class _OgMetaParser(HTMLParser):
    """Minimal HTML parser extracting og:title and og:image meta tags."""

    def __init__(self) -> None:
        super().__init__()
        self.og_title: str | None = None
        self.og_image: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "meta":
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs if k}
        prop = attr_map.get("property", "").strip().lower()
        if prop == "og:title":
            self.og_title = attr_map.get("content", "").strip() or None
        elif prop == "og:image":
            self.og_image = attr_map.get("content", "").strip() or None


def extract_bookcode(html: str) -> str | None:
    """Extract viewer bookcode from JS variable or hidden form input."""
    if match := _BOOKCODE_RE.search(html):
        return match.group(1)
    if match := _BOOKCODE_INPUT_RE.search(html):
        return match.group(1)
    return None


def parse_book_pages(
    payload: Any, viewer_url: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Parse getBookXML JSON into (scale2_urls, scale1_urls)."""
    if not isinstance(payload, list):
        return ((), ())
    hires_urls: list[str] = []
    std_urls: list[str] = []
    for item in payload:
        if not isinstance(item, dict) or not item.get("src"):
            continue
        std_url = normalize_cover_url(str(item["src"]), viewer_url)
        if not std_url:
            continue
        std_urls.append(std_url)
        hires_urls.append(std_url.replace("/images/scale1/", "/images/scale2/"))
    return (tuple(hires_urls), tuple(std_urls))


def apply_book_pages(meta: GsLeafletMeta, payload: Any) -> GsLeafletMeta:
    """Upgrade GsLeafletMeta with high-res page URLs from getBookXML."""
    if not meta.viewer_url:
        return meta
    hires_urls, std_urls = parse_book_pages(payload, meta.viewer_url)
    if not hires_urls:
        return meta
    primary = hires_urls[0]
    fallback = std_urls[0] if std_urls and std_urls[0] != primary else meta.cover_url
    return GsLeafletMeta(
        viewer_url=meta.viewer_url,
        pdf_url=meta.pdf_url,
        title=meta.title,
        cover_url=primary,
        fallback_cover_url=fallback,
        page_urls=hires_urls,
        available=meta.available,
    )


def parse_leaflet_html(
    html: str, viewer_url: str, pdf_url: str | None = None
) -> GsLeafletMeta:
    """Parse og:title and og:image from GS leaflet viewer HTML."""
    parser = _OgMetaParser()
    parser.feed(html)
    parser.close()
    cover_url = normalize_cover_url(parser.og_image, viewer_url)
    no_leaflet = is_no_leaflet_viewer(viewer_url, parser.og_title)
    available = bool(viewer_url) and not no_leaflet
    effective_pdf = None if no_leaflet else pdf_url
    return GsLeafletMeta(
        viewer_url=viewer_url,
        pdf_url=effective_pdf,
        title=parser.og_title,
        cover_url=cover_url,
        available=available,
    )


def parse_sido(payload: Any) -> list[GsRegion]:
    """Parse selectCommCdByGrpId response."""
    if not isinstance(payload, list):
        raise MartHolidayConnectionError("Unexpected sido payload")
    items = [
        i for i in payload
        if isinstance(i, dict) and i.get("commCd") and i.get("useYn", "Y") == "Y"
    ]
    items.sort(key=lambda i: i.get("expsrSeq") or 0)
    return [GsRegion(str(i["commCd"]), str(i.get("commCdNm") or i["commCd"])) for i in items]


def parse_gungu(payload: Any) -> list[GsRegion]:
    """Parse searchGungu response."""
    if not isinstance(payload, dict) or not isinstance(payload.get("result"), list):
        raise MartHolidayConnectionError("Unexpected gungu payload")
    code = payload.get("resultCode")
    if code not in (None, "00000"):
        raise MartHolidayConnectionError(f"searchGungu resultCode={code}")
    regions = [
        GsRegion(str(i["gunguCd"]), str(i.get("gunguNm") or i["gunguCd"]))
        for i in payload["result"]
        if isinstance(i, dict) and i.get("gunguCd")
    ]
    return sorted(regions, key=lambda r: (r.name, r.code))


def parse_stores(payload: Any) -> list[GsStore]:
    """Parse selectGtfStores response."""
    if not isinstance(payload, list):
        raise MartHolidayConnectionError("Unexpected store payload")
    stores: list[GsStore] = []
    for item in payload:
        if not isinstance(item, dict) or not item.get("shopCode"):
            continue
        leaflet_url = parse_http_url(item.get("hmpgLefltPcUrl"))
        leaflet_pdf_url = parse_leaflet_pdf_url(
            item.get("hmpgLefltMobileUrl"), leaflet_url
        )
        stores.append(
            GsStore(
                shop_code=str(item["shopCode"]),
                name=str(item.get("shopName") or item["shopCode"]),
                address=item.get("address") or None,
                begin_time=format_hhmm(item.get("strBeginTime")),
                end_time=format_hhmm(item.get("strEndTime")),
                holidays=parse_day_off(item.get("strDayOff")),
                day_off_raw=item.get("strDayOff") or None,
                leaflet_url=leaflet_url,
                leaflet_pdf_url=leaflet_pdf_url,
            )
        )
    return stores


class GsTheFreshClient:
    """Async client for the gsretail.com store search API."""

    def __init__(self, session: aiohttp.ClientSession, timeout: float = DEFAULT_TIMEOUT) -> None:
        self._session = session
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._image_timeout = aiohttp.ClientTimeout(total=IMAGE_TIMEOUT)
        self._cache: dict[str, tuple[float, Any]] = {}
        self._image_cache: dict[str, tuple[float, bytes, str]] = {}

    async def _get_json(self, url: str, params: dict[str, str], ttl: float) -> Any:
        key = f"{url}?{sorted(params.items())}"
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < ttl:
            _LOGGER.debug("GS cache hit: %s %s", url, params)
            return cached[1]
        _LOGGER.debug("GS request: %s %s", url, params)
        try:
            async with self._session.get(
                url, params=params, headers=GS_HEADERS, timeout=self._timeout
            ) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise MartHolidayConnectionError(f"GS request failed: {err}") from err
        self._cache[key] = (time.monotonic(), data)
        return data

    async def async_get_sido(self) -> list[GsRegion]:
        data = await self._get_json(
            GS_SIDO_URL, {"commGrpCd": GS_SIDO_GROUP_CODE}, REGION_CACHE_TTL
        )
        return parse_sido(data)

    async def async_get_gungu(self, sido: str) -> list[GsRegion]:
        return parse_gungu(await self._get_json(GS_GUNGU_URL, {"sido": sido}, REGION_CACHE_TTL))

    async def async_get_stores(self, sido: str, gungu: str | None = None) -> list[GsStore]:
        params = {"sido": sido}
        if gungu:
            params["gungu"] = gungu
        return parse_stores(await self._get_json(GS_STORE_URL, params, STORE_CACHE_TTL))

    async def async_get_store(self, sido: str, gungu: str, shop_code: str) -> GsStore:
        for store in await self.async_get_stores(sido, gungu):
            if store.shop_code == shop_code:
                return store
        raise GsStoreNotFoundError(f"Store {shop_code} not found in {sido}/{gungu}")

    async def async_get_leaflet_meta(self, store: GsStore) -> GsLeafletMeta:
        """Fetch and parse leaflet metadata for a store; never fails holiday updates."""
        if not store.leaflet_url:
            return GsLeafletMeta()

        cache_key = f"leaflet_meta:{store.leaflet_url}"
        cached = self._cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < LEAFLET_CACHE_TTL:
            _LOGGER.debug("GS leaflet meta cache hit: %s", store.leaflet_url)
            return cached[1]

        _LOGGER.debug("GS leaflet viewer request: %s", store.leaflet_url)
        try:
            async with self._session.get(
                store.leaflet_url, timeout=self._timeout
            ) as resp:
                resp.raise_for_status()
                html = await resp.text(errors="replace")
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            _LOGGER.debug(
                "GS leaflet viewer fetch failed (%s): %s", store.leaflet_url, err
            )
            return GsLeafletMeta(
                viewer_url=store.leaflet_url,
                pdf_url=store.leaflet_pdf_url,
                title=None,
                cover_url=None,
                available=not is_no_leaflet_viewer(store.leaflet_url),
            )

        meta = parse_leaflet_html(html, store.leaflet_url, store.leaflet_pdf_url)
        bookcode = extract_bookcode(html)
        if bookcode:
            book_url = urljoin(store.leaflet_url, f"/Viewer/getBookXML/{bookcode}")
            try:
                async with self._session.get(
                    book_url, timeout=self._timeout
                ) as book_resp:
                    book_resp.raise_for_status()
                    raw_book = await book_resp.text(errors="replace")
                book_payload = json.loads(raw_book)
                meta = apply_book_pages(meta, book_payload)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
                _LOGGER.debug(
                    "GS leaflet getBookXML failed (%s): %s", book_url, err
                )

        self._cache[cache_key] = (time.monotonic(), meta)
        return meta

    async def _fetch_single_image(self, image_url: str) -> tuple[bytes, str] | None:
        """Fetch a single image URL with bounded TTL cache."""
        cached = self._image_cache.get(image_url)
        if cached and time.monotonic() - cached[0] < LEAFLET_CACHE_TTL:
            _LOGGER.debug("GS leaflet image cache hit: %s", image_url)
            return (cached[1], cached[2])

        _LOGGER.debug("GS leaflet image request: %s", image_url)
        try:
            async with self._session.get(
                image_url, timeout=self._image_timeout
            ) as resp:
                resp.raise_for_status()
                body = await resp.read()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            _LOGGER.debug("GS leaflet cover fetch failed (%s): %s", image_url, err)
            return None

        if not body:
            return None

        content_type = (
            (resp.headers.get("Content-Type") or "image/jpeg")
            .split(";")[0]
            .strip()
            or "image/jpeg"
        )
        if (
            len(self._image_cache) >= MAX_IMAGE_CACHE_ENTRIES
            and image_url not in self._image_cache
        ):
            oldest_key = min(
                self._image_cache, key=lambda k: self._image_cache[k][0]
            )
            self._image_cache.pop(oldest_key, None)

        self._image_cache[image_url] = (time.monotonic(), body, content_type)
        return (body, content_type)

    async def async_fetch_image(
        self, image_url: str, fallback_url: str | None = None
    ) -> tuple[bytes, str] | None:
        """Fetch leaflet image bytes, falling back to fallback_url if primary fails."""
        result = await self._fetch_single_image(image_url)
        if result is None and fallback_url and fallback_url != image_url:
            result = await self._fetch_single_image(fallback_url)
        return result


def _nth_weekdays_of_month(
    year: int, month: int, weeks: list[int], weekday: int
) -> list[date]:
    """Return dates matching the 1-based nth weekday(s) in the given month."""
    matching = [
        week[weekday]
        for week in calendar.monthcalendar(year, month)
        if week[weekday] != 0
    ]
    return [
        date(year, month, matching[n - 1])
        for n in weeks
        if 1 <= n <= len(matching)
    ]


def parse_lotte_holidays(raw: str | None, today: date) -> list[date]:
    """Parse Lotte Mart day-off text ('12/13(일), 12/27(일)' or '2,4번째 일요일')."""
    if not raw or raw.strip() == "-":
        return []

    matches = _MMDD_RE.findall(raw)
    if matches:
        dates: set[date] = set()
        for m_str, d_str in matches:
            month, day = int(m_str), int(d_str)
            if today.month - month >= 6:
                year = today.year + 1
            elif month - today.month >= 6:
                year = today.year - 1
            else:
                year = today.year
            try:
                dates.add(date(year, month, day))
            except ValueError:
                continue
        if dates:
            return sorted(dates)

    nth_match = _NTH_WEEKDAY_RE.search(raw)
    if nth_match:
        weeks = [
            int(x.strip())
            for x in nth_match.group(1).split(",")
            if x.strip().isdigit()
        ]
        wd = _KOR_WEEKDAY[nth_match.group(2)]
        result = set(_nth_weekdays_of_month(today.year, today.month, weeks, wd))
        if not any(d >= today for d in result):
            ny, nm = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
            result = set(_nth_weekdays_of_month(ny, nm, weeks, wd))
        return sorted(result)

    return []


def parse_lotte_stores_html(html: str, today: date) -> list[LotteStore]:
    """Parse Lotte Mart store search HTML table (table.read4)."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_="read4")
    if table is None:
        return []
    container = table.find("tbody") or table
    stores: list[LotteStore] = []
    for tr in container.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 5:
            continue
        img = tds[0].find("img")
        brand = str(img.get("alt") or "").strip() if img else ""
        name = tds[1].get_text(strip=True)
        if not name:
            continue
        time_el = tds[2].select_one("span.time")
        call_el = tds[2].select_one("span.call")
        day_off_el = tds[3].select_one("span.day-off")
        addr_parts = [
            div.get_text(strip=True)
            for div in tds[4].select("div.address")
            if div.get_text(strip=True)
        ]
        address = (
            " ".join(addr_parts)
            if addr_parts
            else (tds[4].get_text(" ", strip=True) or None)
        )
        day_off_raw = (day_off_el.get_text(strip=True) or None) if day_off_el else None
        stores.append(
            LotteStore(
                brand=brand,
                name=name,
                address=address,
                business_hours=(time_el.get_text(strip=True) or None) if time_el else None,
                tel=(call_el.get_text(strip=True) or None) if call_el else None,
                day_off_raw=day_off_raw,
                holidays=parse_lotte_holidays(day_off_raw, today),
            )
        )
    return stores


def match_lotte_store(stores: list[LotteStore], query: str) -> LotteStore | None:
    """Match a Lotte Mart store from search results, preferring primary brands."""
    q_norm = query.strip().replace(" ", "")
    if not stores or not q_norm:
        return None
    q_jeom = q_norm if q_norm.endswith("점") else f"{q_norm}점"

    for s in stores:
        if s.name.replace(" ", "") == q_norm:
            return s
    for s in stores:
        if s.name.replace(" ", "") == q_jeom:
            return s

    ordered = sorted(
        stores, key=lambda s: (0 if s.brand in LOTTE_PRIMARY_BRANDS else 1)
    )
    for s in ordered:
        stripped = s.name
        for prefix in _LOTTE_PREFIXES:
            if stripped.startswith(prefix):
                stripped = stripped[len(prefix) :]
                break
        s_norm = stripped.replace(" ", "")
        if s_norm in (q_norm, q_jeom):
            return s

    candidates = [s for s in ordered if q_norm in s.name.replace(" ", "")]
    if not candidates:
        candidates = [s for s in ordered if s.name.replace(" ", "") in q_norm]
    return candidates[0] if candidates else None


class LotteMartClient:
    """Async client for company.lottemart.com store & holiday search."""

    def __init__(
        self, session: aiohttp.ClientSession, timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        self._session = session
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._cache: dict[str, tuple[float, str]] = {}

    async def _post_html(self, url: str, form: dict[str, str]) -> str:
        key = f"{url}?{sorted(form.items())}"
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < STORE_CACHE_TTL:
            _LOGGER.debug("Lotte cache hit: %s %s", url, form)
            return cached[1]
        _LOGGER.debug("Lotte request: %s %s", url, form)
        try:
            async with self._session.post(
                url, data=form, timeout=self._timeout
            ) as resp:
                resp.raise_for_status()
                html = await resp.text(errors="replace")
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise MartHolidayConnectionError(
                f"Lotte Mart request failed: {err}"
            ) from err
        self._cache[key] = (time.monotonic(), html)
        return html

    async def async_get_stores_by_area(
        self, area: str, today: date | None = None
    ) -> list[LotteStore]:
        html = await self._post_html(
            LOTTE_SEARCH_TYPE_URL,
            {"schArea": area, "schType": "", "list_num": "200"},
        )
        stores = parse_lotte_stores_html(html, today or date.today())
        return sorted(
            stores,
            key=lambda s: (0 if s.brand in LOTTE_PRIMARY_BRANDS else 1, s.name),
        )

    async def async_find_store(
        self, query: str, today: date | None = None
    ) -> LotteStore:
        ref_date = today or date.today()
        cleaned = query.strip()
        html = await self._post_html(
            LOTTE_SEARCH_URL, {"schWord": cleaned, "list_num": "200"}
        )
        stores = parse_lotte_stores_html(html, ref_date)
        matched = match_lotte_store(stores, cleaned)
        if matched is None and " " in cleaned:
            last_token = cleaned.rsplit(" ", 1)[-1]
            html2 = await self._post_html(
                LOTTE_SEARCH_URL, {"schWord": last_token, "list_num": "200"}
            )
            matched = match_lotte_store(
                parse_lotte_stores_html(html2, ref_date), last_token
            )
        if matched is None:
            raise LotteStoreNotFoundError(f"Lotte Mart store not found: {query}")
        return matched


def classify_emart_store_type(store_tp: str | None, name: str) -> str:
    """Map E-mart STORE_TP / name to one of emart, traders, everyday, nobrand."""
    tp = (store_tp or "").strip().upper()
    if tp in ("A", "E"):
        return "emart"
    if tp == "T":
        return "traders"
    if tp == "D":
        return "everyday"
    if tp == "S":
        return "nobrand"
    if "트레이더스" in name:
        return "traders"
    if "에브리데이" in name:
        return "everyday"
    if "이마트" in name or "스타필드" in name:
        return "emart"
    return "nobrand"


def parse_emart_search_list(payload: Any) -> list[EmartBranchSummary]:
    """Parse store.emart.com /branch/searchList.do JSON payload."""
    if not isinstance(payload, dict) or not isinstance(payload.get("dataList"), list):
        raise MartHolidayConnectionError("Unexpected E-mart searchList payload")
    branches: list[EmartBranchSummary] = []
    for item in payload["dataList"]:
        if not isinstance(item, dict) or not item.get("ID") or not item.get("NAME"):
            continue
        branch_id = str(item["ID"]).strip()
        name = str(item["NAME"]).strip()
        branches.append(
            EmartBranchSummary(
                branch_id=branch_id,
                name=name,
                category=classify_emart_store_type(item.get("STORE_TP"), name),
                area_code=str(item.get("AREA_CODE") or "").strip(),
                address=str(item.get("ADDRESS1") or "").strip() or None,
                tel=str(item.get("TEL") or "").strip() or None,
            )
        )
    return sorted(branches, key=lambda b: b.name)


def _clean_text(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = " ".join(text.split()).replace(" ,", ",")
    return cleaned or None


def parse_emart_detail_html(
    html: str, branch_id: str, today: date
) -> EmartBranchDetail:
    """Parse emartapp.emart.com/branch/view.do HTML."""
    soup = BeautifulSoup(html, "html.parser")
    closed_dt = soup.find("dt", class_="icon-closed")
    other_info = soup.find("div", class_="other-info")
    if closed_dt is None and other_info is None:
        raise EmartStoreNotFoundError(f"E-mart branch {branch_id} not found")

    title_el = soup.find("title")
    raw_title = title_el.get_text(strip=True) if title_el else ""
    name = (
        (raw_title.split("<")[0].strip() or None)
        if "<" in raw_title
        else (raw_title or None)
    )

    closed_dd = closed_dt.find_next_sibling("dd") if closed_dt else None
    day_off_raw = _clean_text(closed_dd.get_text(" ", strip=True)) if closed_dd else None
    holidays = parse_lotte_holidays(day_off_raw, today)

    time_dt = soup.find("dt", class_="icon-time")
    time_dd = time_dt.find_next_sibling("dd") if time_dt else None
    business_hours = _clean_text(time_dd.get_text(" ", strip=True)) if time_dd else None

    cust_dt = soup.find("dt", class_="icon-customer")
    cust_dd = cust_dt.find_next_sibling("dd") if cust_dt else None
    tel = _clean_text(cust_dd.get_text(" ", strip=True)) if cust_dd else None
    if not tel and other_info is not None:
        tel_a = other_info.select_one('a[href^="tel:"]')
        tel = _clean_text(tel_a.get_text(strip=True)) if tel_a else None

    address: str | None = None
    local_info = soup.find("div", class_="local-info")
    if local_info is not None:
        for label in ("도로명", "지번"):
            for dt_el in local_info.find_all("dt"):
                if dt_el.get_text(strip=True) == label:
                    dd_el = dt_el.find_next_sibling("dd")
                    address = (
                        _clean_text(dd_el.get_text(" ", strip=True))
                        if dd_el
                        else None
                    )
                    break
            if address:
                break

    return EmartBranchDetail(
        branch_id=branch_id,
        name=name,
        address=address,
        business_hours=business_hours,
        tel=tel,
        day_off_raw=day_off_raw,
        holidays=holidays,
    )


class EmartClient:
    """Async client for E-mart / Traders / Everyday / No Brand directory and details."""

    def __init__(
        self, session: aiohttp.ClientSession, timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        self._session = session
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._cache: dict[str, tuple[float, Any]] = {}

    async def async_get_all_branches(self) -> list[EmartBranchSummary]:
        key = "search_list_all"
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < REGION_CACHE_TTL:
            _LOGGER.debug("E-mart directory cache hit")
            return cached[1]
        _LOGGER.debug("E-mart directory request: %s", EMART_SEARCH_LIST_URL)
        try:
            async with self._session.post(
                EMART_SEARCH_LIST_URL,
                data={"srchMode": "jijum", "areaId": "", "jMode": "true"},
                timeout=self._timeout,
            ) as resp:
                resp.raise_for_status()
                raw = await resp.text(errors="replace")
            payload = json.loads(raw)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise MartHolidayConnectionError(
                f"E-mart directory request failed: {err}"
            ) from err
        branches = parse_emart_search_list(payload)
        self._cache[key] = (time.monotonic(), branches)
        return branches

    async def async_get_branches(
        self, category: str, area_code: str | None = None
    ) -> list[EmartBranchSummary]:
        all_branches = await self.async_get_all_branches()
        return [
            b
            for b in all_branches
            if b.category == category
            and (area_code is None or b.area_code == area_code)
        ]

    async def async_get_branch_detail(
        self, branch_id: str, today: date | None = None
    ) -> EmartBranchDetail:
        clean_id = str(branch_id).strip()
        key = f"view:{clean_id}"
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < STORE_CACHE_TTL:
            _LOGGER.debug("E-mart detail cache hit: %s", clean_id)
            html = cached[1]
        else:
            _LOGGER.debug("E-mart detail request: id=%s", clean_id)
            try:
                async with self._session.get(
                    EMART_BRANCH_VIEW_URL,
                    params={"id": clean_id},
                    timeout=self._timeout,
                ) as resp:
                    resp.raise_for_status()
                    html = await resp.text(errors="replace")
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                raise MartHolidayConnectionError(
                    f"E-mart detail request failed: {err}"
                ) from err
            self._cache[key] = (time.monotonic(), html)
        return parse_emart_detail_html(html, clean_id, today or date.today())
