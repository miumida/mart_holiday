# 주말에 마트 가도 될까요?(대형마트 휴무일) Sensor

![HAKC)][hakc-shield]
![Version v1.4.2][version-shield]

주말에 마트 가도 될까요?(대형마트 휴무일) Sensor for Home Assistant<br>
E마트(이마트·스타필드 마켓·트레이더스·에브리데이·노브랜드/전문점), 롯데마트(롯데마트·MAXX·토이저러스·보틀벙커), Homeplus, Costco, GS슈퍼마켓(GS THE FRESH)의 의무휴업일을 조회하는 Home Assistant 커스텀 통합구성요소입니다.<br>
GS THE FRESH의 경우 휴무일 센서와 함께 **고해상도 마트 전단 이미지(`image` 엔티티)** 및 전단 뷰어/PDF 링크도 제공합니다.<br>
롯데마트의 경우 지점 담당자가 휴무일을 입력하지 않거나 갱신하지 않아 `-` 등으로 표시되는 지점이 있을 수 있습니다.<br>
<br>
## Version history
| Version | Date        |               |
| :-----: | :---------: | ------------- |
| v1.0.0    | 2019.11.29  | First version  |
| v1.1.0    | 2021.05.25  | 통합구성요소 적용. |
| v1.2.0    | 2023.10.26  | 수정  |
| v1.3.0    | 2025.01.16  | 수정  |
| v1.4.0    | 2025.08.26  | 홈플러스 홈페이지 개편에 따른 휴무일로직 변경  |
| v1.5.0 | 2026.12.19 | GS THE FRESH 신규 API 전환 및 고해상도 전단 `image` 엔티티 추가<br>E마트·롯데마트·Costco UI 드롭다운 지점 선택 지원(MAXX·트레이더스·에브리데이·노브랜드 포함)<br>코스트코 평택점(`20`) 추가 및 레거시 코드 정리 |

---
## Installation

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=miumida&repository=mart_holiday&category=Integration)

### HACS
1. **HACS > 우측 상단 메뉴(⋮) > 사용자 정의 저장소(Custom repositories)** 선택
2. 저장소 주소에 `https://github.com/miumida/mart_holiday`, 카테고리에 **통합구성요소(Integration)** 입력 후 추가
3. HACS에서 **대형마트 휴무일**을 검색해 다운로드한 뒤 Home Assistant를 재시작합니다.

### Manual
- Home Assistant 설정 경로 아래 `custom_components/mart_holiday/` 디렉터리에 아래 파일들을 복사한 뒤 Home Assistant를 재시작합니다. (UI 설정 전용이므로 `configuration.yaml` 편집은 필요하지 않습니다.)
  - `__init__.py`, `client.py`, `config_flow.py`, `const.py`, `coordinator.py`, `icons.json`, `image.py`, `manifest.json`, `sensor.py`, `strings.json`, `translations/`

---
## Usage

### 통합구성요소 추가
- **설정 > 기기 및 서비스 > 통합구성요소 추가하기 > 대형마트 휴무일** 선택 후 마트 종류에 따라 진행합니다.

### 마트 종류별 설정 방법

| 코드 | 마트 | UI 설정 흐름 | 비고 |
| :---: | :--- | :--- | :--- |
| `e` | **E마트** | 매장 유형 선택 → 시/도 선택 → 매장 선택 | 이마트/스타필드 마켓, 트레이더스, 에브리데이, 노브랜드/전문점 지원 |
| `l` | **롯데마트** | 지역 선택(16개 권역) → 매장 선택 | 롯데마트, MAXX, 토이저러스, 보틀벙커 포함 |
| `h` | **Homeplus** | 지점 `storId` + 표시 이름 직접 입력 | [홈플러스 매장 찾기](https://my.homeplus.co.kr/store) URL의 `storId=` 값 사용 |
| `c` | **Costco** | 20개 매장 드롭다운 선택 | 지점별 둘째·넷째 주 의무휴업 요일 및 1월 1일 자체 계산 |
| `g` | **GS슈퍼마켓 (GS THE FRESH)** | 시/도 선택 → 시/군/구 선택 → 매장 선택 | 휴무일 `sensor` + 마트 전단 `image` 엔티티 동시 생성 |

#### Homeplus 지점코드(`storId`) 확인
1. [홈플러스 매장 찾기](https://my.homeplus.co.kr/store)에서 원하는 매장을 검색해 상세 페이지로 이동합니다.
2. 주소창 URL의 `storId=595`에서 `=` 뒤의 숫자(`595`)를 `지점 storId`에 입력합니다.

#### Costco 지원 지점 (총 20개)
| 코드 | 마트명 | 코드 | 마트명 | 코드 | 마트명 |
| :---: | :--- | :---: | :--- | :---: | :--- |
| `01` | 대전점 | `08` | 공세점 | `15` | 일산점 |
| `02` | 대구점 | `09` | 양재점 | `16` | 의정부점 |
| `03` | 세종점 | `10` | 광명점 | `17` | 김해점 |
| `04` | 대구 혁신도시점 | `11` | 하남점 | `18` | 고척점 |
| `05` | 천안점 | `12` | 송도점 | `19` | 청라점 |
| `06` | 부산점 | `13` | 양평점 | `20` | 평택점 |
| `07` | 울산점 | `14` | 상봉점 | | |

> [!IMPORTANT]
> **v1.4.x 이하에서 GS슈퍼마켓(`g`)을 이미 등록한 경우**
> v1.5.0부터 GS THE FRESH 공식 API가 변경되어 기존 항목은 시/도 및 시/군/구 정보가 필요합니다.
> 업데이트 후 수리(Repairs) 알림이 표시되면 **설정 > 기기 및 서비스 > 대형마트 휴무일**에서 해당 항목의 **메뉴(⋮) > 재구성**을 눌러 시/도, 시/군/구, 매장을 다시 선택해 주세요.
<br><br>
### Thx.
- 별명짓기귀찮음님 GS슈퍼마켓 소스제공 감사합니다:D
- 저장장치님 이마트 휴무일 찾는 부분 아이디어 제공해주셔서 감사합니다:D

[version-shield]: https://img.shields.io/badge/version-v1.5.0-orange.svg
[hakc-shield]: https://img.shields.io/badge/HAKC-Enjoy-blue.svg
