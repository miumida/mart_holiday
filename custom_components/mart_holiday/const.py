"""Constants for Mart Holiday."""

from __future__ import annotations

DOMAIN     = 'mart_holiday'
PLATFORM   = [ "sensor", "image" ]
SW_VERSION = '1.5.0'
MANUFACT   = 'miumida'
MODEL      = '대형마트 휴무일'

_MART_KIND = {
    'e' : 'E마트',
    'l' : '롯데마트',
    'h' : 'Homeplus',
    'c' : 'Costco',
    'g' : 'GS슈퍼마켓',
}

HOMEPLUS_DETAIL_URL = 'https://my.homeplus.co.kr/store/store_detail?storId={}'

_MART_NAME = {
    'e' : 'E마트({})',
    'l' : '롯데마트({})',
    'h' : 'Homeplus({})',
    'c' : 'Costco({})',
    'g' : 'GS슈퍼마켓({})',
}

CONF_MART_KIND = 'mart_kind'
CONF_MART_CODE = 'mart_code'
CONF_NAME = 'name'
CONF_AREA = 'area'
CONF_SIDO = 'sido'
CONF_GUNGU = 'gungu'
CONF_EMART_TYPE = 'emart_type'

MART_KIND_EMART = 'e'
EMART_STORE_TYPES = (
    ('emart', '이마트 / 스타필드 마켓'),
    ('traders', '트레이더스 홀세일 클럽'),
    ('everyday', '이마트 에브리데이'),
    ('nobrand', '노브랜드 / 전문점'),
)
EMART_AREAS = (
    ('A', '서울'),
    ('I', '경기'),
    ('C', '인천'),
    ('H', '강원'),
    ('F', '대전'),
    ('Q', '세종'),
    ('N', '충남'),
    ('O', '충북'),
    ('B', '부산'),
    ('G', '울산'),
    ('D', '대구'),
    ('J', '경남'),
    ('K', '경북'),
    ('E', '광주'),
    ('L', '전남'),
    ('M', '전북'),
    ('P', '제주'),
)

MART_KIND_GS = 'g'
MART_KIND_LOTTE = 'l'
MART_KIND_HOMEPLUS = 'h'
MART_KIND_COSTCO = 'c'
LOTTE_AREAS = (
    ('서울', '서울'),
    ('경기', '경기'),
    ('인천', '인천'),
    ('강원', '강원'),
    ('대전', '대전'),
    ('충남', '충남'),
    ('충북', '충북'),
    ('부산', '부산'),
    ('울산', '울산'),
    ('대구', '대구'),
    ('경남', '경남'),
    ('경북', '경북'),
    ('광주', '광주'),
    ('전남', '전남'),
    ('전북', '전북'),
    ('기타', '기타 (제주)'),
)
ISSUE_GS_RECONFIGURE = 'gs_reconfigure_required'

DEFAULT_MART_ALPHA_ICON = 'mdi:alpha-{}-box'

ATTR_NAME = 'name'
ATTR_ID   = 'id'
ATTR_TEL  = 'tel'
ATTR_ADDR = 'address'

ATTR_HOLIDAY = 'holiday'
ATTR_HOLIDAY_1 = 'holiday_1'
ATTR_HOLIDAY_2 = 'holiday_2'
ATTR_HOLIDAY_3 = 'holiday_3'

ATTR_HOLIDATE = 'holidate'

ATTR_BUSSINESS_HOURS = 'bussiness_hours'
ATTR_OPERTIME = 'opertime'

ATTR_DAYOFF = 'day-off'

ATTR_LEAFLET_AVAILABLE = 'leaflet_available'
ATTR_LEAFLET_TITLE = 'leaflet_title'
ATTR_LEAFLET_URL = 'leaflet_url'
ATTR_LEAFLET_PDF_URL = 'leaflet_pdf_url'
ATTR_LEAFLET_COVER_URL = 'leaflet_cover_url'
ATTR_LEAFLET_PAGE_COUNT = 'leaflet_page_count'
ATTR_LEAFLET_PAGE_URLS = 'leaflet_page_urls'

#COSTCO 매장별 휴무일
_COSTCO_STORES = {
  '01': ['대전점',          6, 6],
  '02': ['대구점',          6, 6],
  '03': ['세종점',          6, 6],
  '04': ['대구 혁신도시점',  6, 6],
  '05': ['천안점',          6, 6],
  '06': ['부산점',          6, 6],
  '07': ['울산점',          2, 6],
  '08': ['공세점',          6, 6],
  '09': ['양재점',          6, 6],
  '10': ['광명점',          6, 6],
  '11': ['하남점',          6, 6],
  '12': ['송도점',          6, 6],
  '13': ['양평점',          6, 6],
  '14': ['상봉점',          6, 6],
  '15': ['일산점',          2, 2],
  '16': ['의정부점',        6, 6],
  '17': ['김해점',          6, 6],
  '18': ['고척점',          6, 6],
  '19': ['청라점',          6, 6],
  '20': ['평택점',          6, 6],
}


