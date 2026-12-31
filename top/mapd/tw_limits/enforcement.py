"""
TOP: what else a camera fines for (闖紅燈, 車距, 未停讓行人, 違規轉彎, 違規停車...) and where, to warn of (cameras.py), and the speed cameras
警政署's file (7320) doesn't have, from the lists that the police of the counties and of 國道 publish: read into tw_limits' data (the
"enforcement" group), as build.py does the others, and from it. Nothing that can end in a fine is left out for what it is: what a list
calls by a name that isn't known here is 科技執法. Only to warn: none of it is a road's limit.

The group has a list for each of LISTS, with a date of its own: one that can't be had keeps its last. A row: [lat * 1e6, lon * 1e6 (0, 0:
by its road's kilometres only), kinds (KINDS' bits), limit (0: not said), heading (build.camera_heading), route ("" a street), from m, to m
(the same: at that kilometre; 0, 0: not said; of a street, 0 and the stretch's length), address]. More: README.md
"""
import csv
import functools
import io
import math
import os
import re
import time
import zipfile
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass

from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd.tw_limits import ENFORCEMENT, SHIPPED_PATH, camera_places, read_data
from openpilot.top.mapd.tw_limits.build import BOTH_WAYS, BOTH_WAYS_UNKNOWN, HEADINGS, OFF_THE_ROAD, SECTION_MARK, BuildError, address_heading, \
  camera_heading, decode, freeway_heading, freeway_place, halfwidth, limit_in, metres, position, road_in, stretches, together
from openpilot.top.mapd.tw_limits.check import MAX_ROWS, SUFFIXES, shape_problem

# what's made of the lists: to be raised when it has more of the same ones (newest_data). Those shipped that are read as before may keep
# the last one: a device's own newer ones of them aren't put aside then
ENFORCEMENT_FORM = 5
MIN_SHARE = 0.7  # of a list's last count: fewer isn't all of it
LEAST_SHARE = 0.5  # nor of the one that comes with this branch: not less and less of it with every update
# a list: what it really has none for any more, as its police say. Else its last places for it are kept (with_kinds_gone), on a device
# too, whatever the shipped list has. The new places for it, if there are any again, are taken all the same
KINDS_ENDED: dict[str, tuple[str, ...]] = {}
KIND_GONE = 4  # of what's fined for, that a list had and has none of now: it isn't the same list
COPY_SAME = 0.8  # of a list that a copy of it still has, and of the copy that the list had
WRITTEN_M = 20.  # from where a place was written when it was put right: as long as it still is, not once the list has it right
FREEWAY_LOWEST = 60  # km/h, on any 國道 but its ramps
PLACES_DATE = "2026-12-26"  # when the lists in the next one were read
PLACES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "enforcement_places.csv")
ZIP_MAX_BYTES, ZIP_FILES = 4 * 1024 * 1024, 5

# what's fined, in the order it's told: (its name in the messages, how the lists write it). The name is in custom.capnp too
_KINDS = (
  ("speed", r"超速|測速|平均速率"),
  ("redLight", r"闖紅燈|紅燈越線"),
  ("distance", r"車距|安全距離|安距"),
  ("laneChange", r"變換車道|雙白|雙黃|槽化線|跨線|跨越"),
  ("pedestrian", r"停讓行人|禮讓行人|讓行人|暫停讓|不讓人"),
  ("turn", r"轉彎|違左|違右|左轉|右轉|迴轉|迴車"),
  ("signs", r"標誌|標線|號誌|標字|行駛車道|側車道|行駛路肩|人行道|行穿道|人行穿越道線|遵行方向|公路命令|方向燈|內車道|外車道|逆向|占用|佔用|上匝|停車再開"),
  ("junction", r"淨空"),
  ("parking", r"違規停車|違停|臨停|停車時間|\(臨時?\)停車|下客|攬客|^停車$|^違規上$"),
  ("banned", r"禁行|禁駛|砂石車|貨車違規|公車專用道|機車違規|機車行駛|汽車行駛機車道|違規駛入|限制車種"),
  ("seatbelt", r"安全帶"),
  ("tooSlow", r"低速|最低速限"),
  ("other", r"(?!)"),  # 科技執法: a name not known here
)
KINDS = {name: 1 << i for i, (name, _) in enumerate(_KINDS)}
SPEED, OTHER = KINDS["speed"], KINDS["other"]
_PATTERNS = tuple((KINDS[name], re.compile(pattern)) for name, pattern in _KINDS)
_NOT_A_KIND = re.compile(r"偵測長度|執法距離|公尺|速限|公里|^\d|多車道")  # what's written with them

XUESHAN = "雪山隧道科技執法"  # 警政署's file has the speed cameras of 國道5號's tunnel, that look at these as well (data.gov.tw 100857)
XUESHAN_KINDS = KINDS["distance"] | KINDS["laneChange"] | KINDS["tooSlow"]

Row = list  # as above

# (lat, lon) of the counties, and a little around them: a position in another one isn't meant
AREAS = {
  "基隆市": ((25.04, 121.61), (25.21, 121.83)), "台北市": ((24.94, 121.44), (25.23, 121.68)), "新北市": ((24.66, 121.26), (25.32, 122.03)),
  "桃園市": ((24.57, 120.96), (25.14, 121.50)), "新竹市": ((24.70, 120.86), (24.87, 121.05)), "新竹縣": ((24.41, 120.89), (24.96, 121.43)),
  "苗栗縣": ((24.27, 120.60), (24.76, 121.28)), "台中市": ((23.98, 120.42), (24.46, 121.47)), "彰化縣": ((23.77, 120.23), (24.22, 120.70)),
  "南投縣": ((23.42, 120.60), (24.29, 121.37)), "雲林縣": ((23.49, 120.04), (23.87, 120.75)), "嘉義市": ((23.42, 120.37), (23.53, 120.52)),
  "嘉義縣": ((23.20, 120.01), (23.66, 120.98)), "台南市": ((22.87, 120.01), (23.43, 120.68)), "高雄市": ((22.45, 120.16), (23.49, 121.07)),
  "屏東縣": ((21.88, 120.32), (22.91, 120.92)), "台東縣": ((21.92, 120.72), (23.46, 121.63)), "花蓮縣": ((23.08, 120.97), (24.39, 121.79)),
  "宜蘭縣": ((24.29, 121.30), (25.01, 121.99)), "澎湖縣": ((23.17, 119.29), (23.81, 119.74)), "金門縣": ((24.14, 118.12), (24.55, 118.52)),
}


class Copy(bytes):
  """a list's file that isn't from its own site (sources.LISTS_COPY)"""
  date: str  # the day it's of

  def __new__(cls, raw: bytes, date: str) -> "Copy":
    copy = super().__new__(cls, raw)
    copy.date = date
    return copy


@dataclass(frozen=True)
class Listing:
  title: str
  kinds: int = 0  # all of it is for these, whatever else a row says
  county: str = ""  # taken off the start of an address
  section: bool = False  # all of it is 區間測速, whether a row says so or not


LISTS: dict[str, Listing] = {
  "freeway": Listing("國道公路警察局 固定式測速照相", SPEED),
  "freeway_ramps": Listing("國道公路警察局 闖紅燈照相", KINDS["redLight"]),
  "freeway_interchanges": Listing("國道公路警察局 交流道區重點違規錄影"),
  "yilan": Listing("宜蘭縣 固定式照相", county="宜蘭縣"),
  "yilan_tech": Listing("宜蘭縣 科技執法（公告）", county="宜蘭縣"),  # 蘇花改's tunnels and crossings aren't in the other's file
  "keelung": Listing("基隆市 科技執法", county="基隆市"),
  "taipei": Listing("臺北市 固定測速與闖紅燈照相", county="台北市"),
  "taipei_tech": Listing("臺北市 科技執法", county="台北市"),
  "ntpc": Listing("新北市 固定測速照相", SPEED, "新北市"),
  "ntpc_tech": Listing("新北市 固定式與科技執法（公告）", county="新北市"),
  "taoyuan": Listing("桃園市 測速暨闖紅燈照相", county="桃園市"),
  "taoyuan_tech": Listing("桃園市 科技執法", county="桃園市"),
  "taoyuan_sections": Listing("桃園市 區間測速", SPEED, "桃園市", True),
  "hsinchu": Listing("新竹市 固定測速照相", SPEED, "新竹市"),
  "hsinchu_tech": Listing("新竹市 科技執法", county="新竹市"),
  "hsinchu_county": Listing("新竹縣 固定式照相", county="新竹縣"),
  "miaoli_tech": Listing("苗栗縣 科技執法", county="苗栗縣"),
  "miaoli_sections": Listing("苗栗縣 區間測速", SPEED, "苗栗縣", True),
  "taichung": Listing("臺中市 固定式照相", county="台中市"),
  "taichung_tech": Listing("臺中市 科技執法", county="台中市"),
  "changhua": Listing("彰化縣 固定式照相", county="彰化縣"),
  "changhua_tech": Listing("彰化縣 科技執法", county="彰化縣"),
  "nantou": Listing("南投縣 固定式照相", county="南投縣"),
  "yunlin": Listing("雲林縣 固定式照相", county="雲林縣"),
  "yunlin_tech": Listing("雲林縣 科技執法", county="雲林縣"),
  "chiayi": Listing("嘉義市 測速與闖紅燈照相", county="嘉義市"),
  "chiayi_tech": Listing("嘉義市 科技執法", county="嘉義市"),
  "chiayi_county": Listing("嘉義縣 固定式照相", county="嘉義縣"),
  "chiayi_county_tech": Listing("嘉義縣 科技執法", county="嘉義縣"),
  "tainan_tech": Listing("臺南市 科技執法", county="台南市"),
  "kaohsiung": Listing("高雄市 固定式違規照相", county="高雄市"),
  "kaohsiung_sections": Listing("高雄市 區間測速", SPEED, "高雄市", True),
  "kaohsiung_junctions": Listing("高雄市 路口科技執法", county="高雄市"),
  "kaohsiung_transport": Listing("高雄市交通局 科技執法", county="高雄市"),
  "kaohsiung_pedestrian": Listing("高雄市 不停讓行人科技執法", KINDS["pedestrian"], "高雄市"),
  "kaohsiung_rented": Listing("高雄市 租賃式車不停讓行人科技執法", KINDS["pedestrian"], "高雄市"),
  "kaohsiung_red_light": Listing("高雄市 租賃式闖紅燈科技執法", KINDS["redLight"], "高雄市"),
  "kaohsiung_parking": Listing("高雄市 違規停車科技執法", KINDS["parking"], "高雄市"),
  "kaohsiung_banned": Listing("高雄市 限制車種違規駛入", KINDS["banned"], "高雄市"),
  "kaohsiung_light_rail": Listing("高雄市 輕軌沿線科技執法", county="高雄市"),
  "pingtung": Listing("屏東縣 固定測速照相", SPEED, "屏東縣"),
  "pingtung_tech": Listing("屏東縣 科技執法", county="屏東縣"),
  "taitung": Listing("臺東縣 固定式照相", county="台東縣"),
  "taitung_tech": Listing("臺東縣 科技執法", county="台東縣"),
  "taitung_sections": Listing("臺東縣 區間測速", SPEED, "台東縣", True),
  "hualien": Listing("花蓮縣 固定式與科技執法（公告）", county="花蓮縣"),
  "penghu": Listing("澎湖縣 固定式照相", county="澎湖縣"),
  "penghu_tech": Listing("澎湖縣 科技執法", county="澎湖縣"),
  "kinmen_tech": Listing("金門縣 科技執法", county="金門縣"),
  "sections": Listing("區間測速的長度（公告）", SPEED),
}


# *** what a row says ***

def kinds_in(text: str) -> int:
  """what it's for: every kind that's named, and OTHER for a part of it that names none known here"""
  found = 0
  for part in re.split(r"[、,;\n]|兼|與(?=闖)", halfwidth(text)):
    part = re.sub(r"\s", "", part)
    named = sum(bit for bit, pattern in _PATTERNS if pattern.search(part))
    found |= named or (OTHER if part and not _NOT_A_KIND.search(part) else 0)
  return found


_RAMP = re.compile(r"匝道|環道|交會處")
_ROAD_ALONE = re.compile(rf"^台(\d{{1,2}}[{SUFFIXES}]?)(?=[\u4e00-\u9fff]{{2}}段|快速道路)")  # 台61桃園段41.5K, 台66快速道路3K
_AT_A_CROSSING = re.compile(r"(?<=[Kk])[\u4e00-\u9fff]{1,6}路口")  # 51.7K健康路口至50.5K新龍路口
_HEAVY = re.compile(r"噸|大貨|大客|大型|重型|大車|重車|貨車|貨櫃|砂石|槽車|機慢|慢車道|機車|聯結|曳引|拖車|公車|巴士|客運|遊覽")  # and a scooter's
_A_CAR = re.compile(r"(?<!大型)(?<!聯結)汽車|汽機車|小型|小客|小車")  # 50(機車、汽車), 汽機車50: a car's too
_BUT_HEAVY = re.compile(r"\d(?!\d|噸)|除外|以外|不含|禁行|禁止")  # 50(大型車40), 50(大型車除外): a car's all the same


_WAY_ALONE = re.compile(r"[、,]?(?:南下|北上|東行|西行|往?[東西南北]向?)")


def limits_in(text: str) -> list[tuple[int | None, int]]:
  """[(heading or None, a car's limit)]: 50, 50(往北)60(往南), 快車道60 機慢車道40, 40(20噸以上大貨車)50(其他車種)"""
  text = re.sub(r"[ \t]", "", halfwidth(text))
  if (two := re.fullmatch(r"(\d{2,3})/(\d{2,3})", text)) and int(two[1]) > int(two[2]):  # 90/80, 60/40: a car's, then a truck's or a scooter's
    text = two[1]
  found = []
  for before, value, note in re.findall(r"([^\d()/\n]*)(?<!\d)(\d{2,3})(?!\d|噸)(?:公里)?(\([^()]*\))?", text):
    whose = before + ("" if _BUT_HEAVY.search(note) else note)
    if (limit := limit_in(value)) and (_A_CAR.search(whose) or not _HEAVY.search(whose)):
      way = note.strip("()") or (before.strip("、,") if _WAY_ALONE.fullmatch(before) else "")  # 南下50、北上60
      found.append((camera_heading(way) if way else None, limit))
  if len(found) > 1 and any(heading is None for heading, _ in found):
    return found[:1] if len({limit for _, limit in found}) == 1 else []
  return found


def way_in(text: str) -> int | None:
  """the way the cars come, of 拍攝方向 too: 北往西 are those from the north, that turn"""
  if m := re.search(rf"^({_FROM}|[東西南北]、[東西南北])(?:往|向)([東西南北])$", text):
    came = [HEADINGS[c] for c in m[1].split("、")]
    turns = (HEADINGS[m[2]] - came[0]) % 180 != 0
    if len(came) == 2:
      return BOTH_WAYS + min(came) % 180 if (came[0] - came[1]) % 360 == 180 else BOTH_WAYS_UNKNOWN
    if turns:
      return (came[0] + 180) % 360
  pairs = {HEADINGS[a]: HEADINGS[b] for a, b in re.findall(r"([東西南北])[往向]([東西南北])", text)}
  if len(pairs) > 1 and any((a - b) % 180 for a, b in pairs.items()):  # 北向南、東向北: from the north and the east
    return BOTH_WAYS_UNKNOWN
  return camera_heading(text)


def _column(names: list[str], *patterns: str) -> int | None:
  """the first of the columns that one of these is all of, the first pattern first"""
  return next((i for pattern in patterns for i, name in enumerate(names) if re.fullmatch(pattern, name)), None)


@dataclass(frozen=True)
class Columns:
  address: int
  street: int | None  # 臺北市's: 設置路段 before its 設置地點
  items: int | None
  lat: int | None
  lon: int | None
  both: int | None  # 座標: the two in one
  way: int | None
  limit: int | None
  km: int | None
  road: int | None
  district: int | None = None
  length: int | None = None

  def says_more(self) -> bool:
    """than where it is"""
    return any(i is not None for i in (self.items, self.lat, self.both, self.way, self.limit, self.km, self.road, self.length))

  @staticmethod
  def of(row: list[str]) -> "Columns | None":
    """None if this row isn't the columns' names: some files have a title above them"""
    names = [re.sub(r"[\s\ufeff\"]", "", halfwidth(cell)).lower() for cell in row]
    address = _column(names, r"設置地點.*", r"設置位置.*", r"測照地點.*", r"取締地點.*", r"設置路段.*", r"地點.*", r"路段",
                      r"address", r"location", r"position")
    if address is None:
      return None
    street = _column(names, r"設置路段")
    return Columns(address, street if street != address else None,
                   _column(names, r"違?規?取締項目.*", r"測照型式", r"ban", r"功能", r"設備型式", r"備註"),
                   _column(names, r".*緯度?.*", r"latitude|lat"), _column(names, r".*經度?.*", r"longitude|lon|lng"),
                   _column(names, r"(?:座標)?經緯度(?:座標)?|座標"),
                   _column(names, r"(?:拍攝|測照|取締|道路|行車)?(?:方向|行向)", r"direct(?:ion)?"),
                   _column(names, r"[速限]{2}.*", r"limit|speed(?:limit)?"), _column(names, r"里程數.*"), _column(names, r"道路編號"),
                   _column(names, r"行政區"), _column(names, r"偵.長度.*"))


def place_in(lat: str, lon: str, county: str = "") -> tuple[float, float] | None:
  """some lists have the two in each other's column. None in another county too"""
  pos = position(lat, lon) or position(lon, lat)
  if pos is None or county not in AREAS:
    return pos
  (south, west), (north, east) = AREAS[county]
  return pos if south <= pos[0] <= north and west <= pos[1] <= east else None


_FROM = "東北|東南|西北|西南|東|西|南|北"
# 區間測速, in whichever column. Not one that it says it isn't
_SECTION_SAID = re.compile(r"區[間段](?:測速|平均|速率|車速|超速)|平均(?:車速|速率|速度|時速)")
_SECTION_OF = re.compile(r"區間(?:科技|執法)")  # of what, the row says: 車距 is looked at along a stretch too
_NO_SECTION = re.compile(r"非區[間段]")
_METRES_TOO = re.compile(r"(?<![\d.])(\d{1,3})公里(\d{1,3})公尺")  # 389公里500公尺至392公里500公尺, 389公里500公尺處至
_EACH_WAY = re.compile(r"-?(?:[東西南北]往[東西南北](?:為|偵測)[^往]*){2,}$")
# 往東內門市區方向, not 往東港鎮方向
_TO_A_TOWN = re.compile(r"往([東西南北])(?![港勢石山區河投門斗埔屯螺湖州化澳崁寮竿庄嶼引莒光里平橋田園海口])[\u4e00-\u9fff]{2,}方向$")
_BOUND = {"北上": 0, "南下": 180, "東行": 90, "西行": 270}


def place_key(address: str) -> str:
  """of a place's name, however it's joined: 舊城南路、神農路、中山路口 and 舊城南路,神農路及中山路口"""
  text = re.sub(r"\([^()]*\)|[與和及、,./\s]|周邊", "", halfwidth(address))
  return re.sub(r"(?<=[路街道巷線])口", "", text)  # 中山路與林森西路 too


def rows_of(cells: list[str], columns: Columns, listing: Listing, name: str = "") -> list[Row]:
  """more than one if it has more than one way, limit or place: 西區臺灣大道與忠明南路口西區臺灣大道與忠明路口"""
  if columns.address < len(cells) and len(parts := re.split(r"(?<=路口)\s*(?=[\u4e00-\u9fff]{1,2}區)", cells[columns.address].strip())) > 1:
    both = cells[columns.address]
    return [row for part in parts for row in rows_of([part if cell == both else cell for cell in cells], columns, listing, name)]

  def cell(i: int | None) -> str:
    return cells[i].strip() if i is not None and i < len(cells) else ""

  raw = cell(columns.address)
  address = re.sub(r"\s", "", halfwidth(cell(columns.street) + raw))
  said_limit = re.search(r"[,、]?速限:?(\d{2,3})公里", address)  # 宜蘭縣's have it there
  address = whole_address = re.sub(r"[,、]?速限:?(\d{2,3})公里", "", address)
  address = re.sub(rf"^(?:{listing.county})+", "", address) if listing.county else address
  address = address.replace("褔", "福").replace("\\", "/")  # 五褔三路, 沿海三路\\中利街口: as nothing else has them
  address = _METRES_TOO.sub(lambda m: f"{int(m[1]) + int(m[2]) / 1000:g}公里", address)
  if (each := _EACH_WAY.search(address)) is not None:  # 台東縣's: the stretch, then what's measured of it each way
    address = address[:each.start()]
  road = re.sub(r"\s", "", halfwidth(cell(columns.road)))
  if road and cell(columns.km):  # 國道's: the road and its kilometre
    address = f"{road}{cell(columns.way)}{cell(columns.km)}公里"
  elif road.startswith("國道") and "國道" not in address:
    address = road + address  # 桃園交流道南下入口匝道
  address = _ROAD_ALONE.sub(r"台\1線", address).replace("號甲線", "甲線")
  if not address:
    return []
  others: list[Position] = []  # more of the same row
  if columns.both is not None:
    both = halfwidth(cell(columns.both))  # 22.586728120.405140 too
    lats, lons = re.findall(r"(?<![\d.])2\d\.\d+?(?=1[12]\d\.|\D|$)", both), re.findall(r"1[12]\d\.\d+", both)
    # 121.143973,22.757187至121.146473,22.756804, or each the other way round. One that's written in another county isn't meant, the others are
    there = [place for lat, lon in zip(lats, lons, strict=False) if (place := place_in(lat, lon, listing.county)) is not None]
    pos = there[0] if there else None
    others = [other for other in there[1:] if metres(there[0], other) > SAME_CROSSING_M]
  else:
    at_lat, at_lon = cell(columns.lat), cell(columns.lon)
    pos = place_in(at_lat, at_lon, listing.county) or place_in(at_lat, at_lon.removesuffix(at_lat), listing.county)  # 121.6219225.03584
  items = cell(columns.items)
  route = "" if (_RAMP if "國道" in address else OFF_THE_ROAD).search(address) else road_in(address)
  kinds = 0 if items == raw else kinds_in(items)
  if listing.kinds:
    kinds = listing.kinds | (kinds & ~OTHER)
  whole_row = "|".join(re.sub(r"\s", "", halfwidth(text)) for text in cells)
  # and a stretch that's for the speed, or doesn't say what for: the distance between the cars is looked at along one too, and the limit
  # is said there all the same. One that's only written with both its ends and doesn't say either is on 省道 alone
  for_speed = bool(kinds & SPEED) or (not kinds & ~OTHER and bool(limits_in(cell(columns.limit))))
  stretch = (for_speed or not kinds) and ("區間" in f"{address} {items}" or _SECTION_OF.search(whole_row) is not None)
  along = (for_speed or (bool(route) and not kinds)) and any(a != b for a, b in stretches(address))
  section = listing.section or (_NO_SECTION.search(whole_row) is None and (_SECTION_SAID.search(whole_row) is not None or stretch or along))
  if section:
    kinds = kinds & ~OTHER | SPEED
  kinds = kinds or OTHER
  heading = way_in(re.sub(r"\s", "", halfwidth(cell(columns.way))))
  said = set(re.findall(r"(?<![東西南北往])([東西南北])向(?![東西南北])", address))
  if len(said) == 1 and (heading is None or route.startswith("國")):  # 台61桃園段41.5K至46.8K北向. 國道's 拍攝方向 may be the camera's own
    heading = HEADINGS[said.pop()]
  if each is not None:
    heading = camera_heading("、".join(re.findall(r"[東西南北]往[東西南北]", each[0])))
  if heading is None:
    heading = address_heading(address)
  if heading is None and section and (to := _TO_A_TOWN.search(address)):
    heading = HEADINGS[to[1]]
  if heading is None and (to := re.findall(r"([東西南北]往[東西南北])|往([東西南北])(?=[及與和或兼]|[^\u4e00-\u9fff]|$)", address)):  # 往北及往南
    heading = together({way if (way := way_in(both_ends)) is not None else 0 for both_ends, _ in to if both_ends} |
                        {HEADINGS[one] for _, one in to if one})
  if heading is not None and 0 <= heading < BOTH_WAYS and not route.startswith("國"):
    bound = {_BOUND[way] for way in re.findall(r"北上|南下|東行|西行", address)}
    if bound and all(_off(heading, way) > 90 for way in bound):
      heading = BOTH_WAYS + heading % 180  # the two columns say the other of each other: 中山路一段560號前北上, 北向南
  km = re.search(r"(\d{1,3})(?:\.(\d+))?(?:K|公里)(?:\+(\d{1,3}))?", address, re.IGNORECASE) if route else None
  at = round(float(f"{km[1]}.{km[2] or 0}") * 1000) + int(km[3] or 0) if km else 0
  if name and (pos is not None or not at):
    where = known_places()[0]
    known, written = where.get((name, place_key(cell(columns.district) + address))) or where.get((name, place_key(whole_address))) or (None, None)
    if known is not None and (pos is None or (written is not None and metres(pos, written) < WRITTEN_M)):
      pos = known
  if pos is not None:
    pos = crossing_place(address, pos)
  if pos is None and not at:
    return []  # nothing to tell where
  where = [round(pos[0] * 1e6), round(pos[1] * 1e6)] if pos is not None else [0, 0]
  limits = limits_in(cell(columns.limit)) or limits_in((said_limit or re.search(r"速限(\d{2,3})公里", items) or ("", ""))[1]) or [(None, 0)]
  if section and SECTION_MARK not in address:
    address += SECTION_MARK
  length = re.search(r"([\d,]{3,}(?:\.\d+)?)公尺", halfwidth(f"{cell(columns.length)},{items}").replace(" ", "")) if section and not route else None
  parts = stretches(_AT_A_CROSSING.sub("", address)) if section and route else []
  if route.startswith("國") and pos is not None and heading is not None:
    pos = freeway_place(address, route, heading, pos)  # some are written km away from it
    where, heading = [round(value * 1e6) for value in pos], freeway_heading(address, route, heading, pos)
  elif length is not None:
    parts = [(0, round(float(length[1].replace(",", ""))))]
  elif section and not route and pos is not None and (found := stretches(address)):  # 市道182號28.9K至31.8K: how long, on no road's line
    parts = [(0, abs(found[0][1] - found[0][0]))]
  if route.startswith("國") and 0 < max(limit for _, limit in limits) < FREEWAY_LOWEST:
    route, parts = "", []  # 國道三號北向122.5公里, of 40: its ramp's
  out = []
  for its_heading, limit in limits:
    its = heading if its_heading is None else its_heading
    for a, b in parts or [(at, at)]:
      ways = BOTH_WAYS_UNKNOWN if its is None else its
      if a != b and pos is None and ways == BOTH_WAYS_UNKNOWN and len(parts) > 1:
        ways = 180 if a < b else 0  # each its own way: 省道's kilometres go up to the south
      out.append([*where, kinds, limit, ways, route, *sorted((a, b)), address])
  if not section:
    out += [[round(lat * 1e6), round(lon * 1e6), *row[2:]] for lat, lon in others for row in out]
  return out


def _table(raw: bytes) -> tuple[list[list[str]], Columns] | None:
  """(the rows below the columns' names, the columns) of a CSV, None if it isn't a list of places: a table of what the columns mean has
  地點 in a row of its own"""
  table = list(csv.reader(io.StringIO(decode(raw))))
  return next(((table[i:], found) for i, names in enumerate(table[:5], 1) if (found := Columns.of(names)) is not None and found.says_more()), None)


def read(raw: bytes, name: str) -> list[Row]:
  """a list's file: a CSV, or the largest one in a ZIP that's a list of places (there's one about it too: manifest.csv)"""
  raws = [raw]
  if raw[:2] == b"PK":
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
      inside = [info for info in archive.infolist() if info.filename.lower().endswith(".csv") and info.file_size <= ZIP_MAX_BYTES]
      raws = [archive.read(info) for info in sorted(inside, key=lambda info: -info.file_size)[:ZIP_FILES]]
  listing = LISTS[name]
  table, columns = next((found for one in raws if (found := _table(one)) is not None), ([], None))
  if columns is None:
    raise BuildError(f"no list of places: {bytes(raws[0][:60]) if raws else 'no CSV file in it'!r}")
  if len(table) > 2 * MAX_ROWS[ENFORCEMENT]:  # none of them is read: it would take the time of all the others
    raise BuildError(f"too much: {len(table)} rows")
  out: dict[tuple, Row] = {}
  left = 0
  for cells in table:
    if not any(i is not None and i < len(cells) and cells[i].strip() for i in (columns.address, columns.street)):
      continue  # 臺南市's ends with a hundred of them
    rows = rows_of(cells, columns, listing, name)
    left += not rows
    out.update({tuple(row): row for row in rows})
  if left:
    cloudlog.warning(f"tw_limits: {listing.title}: {left} rows don't say where")
  return sorted(out.values())


# *** the group ***

Position = tuple[float, float]


@functools.cache
def known_places() -> tuple[dict[tuple[str, str], tuple[Position, Position | None]], dict[str, list[Row]]]:
  """(where the places of the lists without positions are, by the list and place_key(), and of those that are written elsewhere, with
  what's written; the lists that aren't a file a program can read, whole): PLACES_PATH's, found with OpenStreetMap's roads: where the
  two streets of a place meet"""
  where: dict[tuple[str, str], tuple[Position, Position | None]] = {}
  whole: dict[str, dict[tuple, Row]] = {}
  with open(PLACES_PATH, newline="", encoding="utf-8") as f:
    table = csv.reader(f)
    columns = Columns(1, None, 2, 5, 6, None, 3, 4, None, None)
    next(table)
    for row in table:
      if row[2]:
        whole.setdefault(row[0], {}).update({tuple(found): found for found in rows_of(row, columns, LISTS[row[0]])})
      else:
        written = (float(row[7]), float(row[8])) if row[7] else None
        where[row[0], place_key(row[1])] = (float(row[5]), float(row[6])), written
  return where, {name: sorted(rows.values()) for name, rows in whole.items()}


@functools.cache
def _crossings_moved() -> dict[frozenset[str], list[camera_places.Place]]:
  out: dict[frozenset[str], list[camera_places.Place]] = {}
  for address, place in camera_places.CROSSINGS.items():
    out.setdefault(crossing_key(address), []).append(place)
  return out


def crossing_place(address: str, pos: Position) -> Position:
  """where a crossing is that 警政署's file has at another place (camera_places): the city's own list has it there too, in other words"""
  return next((place for written, place in _crossings_moved().get(crossing_key(address), ()) if metres(pos, written) < WRITTEN_M), pos)


def copy_problem(rows: list[Row], date: str, known: dict) -> str | None:
  """why a copy of a list can't be used, or None. known: the list there is. Whoever has the repo it's from can write anything in it:
  only one that's newer, and has a few more, a few fewer or a few others than what's known, is taken for the list. And only a few of
  all its copies since it last came from its own site ("copied"): one after another they could make it anything"""
  had = {tuple(row) for row in known.get("list", ())}
  if not had:
    return "nothing to tell it by"
  if date <= str(known.get("date", "")):
    return f"of {date}, no newer than {known.get('date')}"
  same, most = len(had.intersection(map(tuple, rows))), max(len(had), len(rows))
  if same < COPY_SAME * most:
    return f"{same} of its {len(rows)} are among the {len(had)} known"
  before = known.get("copied", 0)
  return f"{before} others with the copies before it, {most - same} more" if same - before < COPY_SAME * most else None


def without_ended(rows: list[Row], key: str) -> list[Row]:
  """a list's rows without what it's known to have ended for (KINDS_ENDED)"""
  bits = sum(KINDS[name] for name in KINDS_ENDED.get(key, ()))
  return rows if not bits else [[*row[:2], row[2] & ~bits, *row[3:]] for row in rows if row[2] & ~bits]


def with_kinds_gone(rows: list[Row], had: list[Row]) -> tuple[list[Row], list[str]]:
  """(a list with the places it had for what it no longer has any for, and had several; what that is). It may be a file that's only for a
  part of it: 宜蘭縣's has as many as what its police published together, and not one of 蘇花改's tunnels (車距). They're only told of, and
  they stay until somebody has seen that they're really gone (KINDS_ENDED). BuildError if the places for the others aren't there either: another
  list"""
  now = functools.reduce(lambda kinds, row: kinds | row[2], rows, OTHER)
  gone = [name for name, bit in KINDS.items() if not now & bit and sum(bool(row[2] & bit) for row in had) >= KIND_GONE]
  if not gone:
    return rows, []
  bits = sum(KINDS[name] for name in gone)
  rest = {(lat, lon, address) for lat, lon, kinds, *_, address in had if kinds & ~bits}
  kept = rest.intersection((lat, lon, address) for lat, lon, *_, address in rows)
  if not rest or len(kept) < COPY_SAME * len(rest):
    raise BuildError(f"none for {', '.join(gone)}: another list?")
  lost: dict[tuple, Row] = {}
  for lat, lon, kinds, limit, *where in had:
    if of_them := kinds & bits:
      before = lost.get(key := (lat, lon, *where), [lat, lon, 0, 0, *where])
      lost[key] = [lat, lon, before[2] | of_them, before[3] or (limit if of_them & SPEED else 0), *where]
  out: list[Row] = []
  for row in rows:
    old = lost.pop((*row[:2], *row[4:]), None)
    out.append(row if old is None else [*row[:2], row[2] | old[2], row[3] or old[3], *row[4:]])
  return out + list(lost.values()), gone


def of_copy(rows: list[Row], date: str, known: dict) -> dict:
  """a copy that has no copy_problem(), as the list it is"""
  others = max(len(known["list"]), len(rows)) - len({tuple(row) for row in known["list"]}.intersection(map(tuple, rows)))
  return {"list": rows, "date": date, "form": ENFORCEMENT_FORM, "copied": known.get("copied", 0) + others}


def lists(files: dict[str, bytes], current: dict, today: str, until: float = math.inf) -> tuple[dict, dict[str, Exception]]:
  """(the group: the files' lists that came, and current's others; why each that can't be read can't). until (time.monotonic()): the ones
  that aren't read by then stay as they are"""
  shipped = ((read_data(SHIPPED_PATH) or {}).get(ENFORCEMENT) or {}).get("lists") or {}
  out = {key: found | {"list": without_ended(found.get("list", []), key)} for key, found in (current.get("lists") or {}).items() if key in LISTS}
  for key, rows in known_places()[1].items():
    out[key] = {"list": rows, "date": PLACES_DATE, "form": ENFORCEMENT_FORM}
  failed: dict[str, Exception] = {}
  for key, raw in files.items():
    try:
      if time.monotonic() >= until:
        raise BuildError("no time left to read it")
      rows, gone = with_kinds_gone(read(raw, key), out.get(key, {}).get("list", []))
      if gone:
        cloudlog.warning(f"tw_limits: {key}: none for {', '.join(gone)} any more, the last ones are kept")
      # of one that neither has, any: a part of it warns of what it has, and the whole one is taken the next time. None would do neither
      had, least = len(out.get(key, {}).get("list", [])), len(shipped.get(key, {}).get("list", []))
      if not rows or len(rows) < max(MIN_SHARE * had, LEAST_SHARE * least):
        raise BuildError(f"{len(rows)} of {max(had, least)}")
      if (problem := shape_problem(ENFORCEMENT, {"list": rows})) is not None:
        raise BuildError(problem)
      if not isinstance(raw, Copy):
        out[key] = {"list": rows, "date": today, "form": ENFORCEMENT_FORM}
      elif (problem := copy_problem(rows, raw.date, out.get(key, {}))) is None:
        out[key] = of_copy(rows, raw.date, out[key])
      else:
        raise BuildError(f"its copy: {problem}")
    except Exception as e:  # one that can't be read is no reason to stop the others
      cloudlog.warning(f"tw_limits: {key} not updated: {type(e).__name__}: {e}")
      failed[key] = e
  return {"lists": out, "count": sum(len(one["list"]) for one in out.values()), "date": today}, failed


def rows_in(data: dict) -> list[Row]:
  """all lists' rows of tw_limits' data"""
  return [row for one in (data.get(ENFORCEMENT, {}).get("lists") or {}).values() for row in one.get("list", ())]


# *** with the speed cameras of 警政署's file ***

SAME_M = 120.  # between where two lists have a camera: the same one
SAME_ANGLE = 60.  # deg between the ways they say it looks
SAME_KM = 0.3  # km between their kilometres, on the same road
SECTION_M = 400.  # 區間測速 whose length isn't known, this close to the start of one whose is: that one
SECTION_AROUND_M = 2500.  # and one without anything more of it, near one that's known
SECTION_ENDS_M = 500.  # between the ends of a stretch in two lists
SECTION_PART = 0.75  # a stretch in a longer one, this much of it at most: a list has it in several, each with its own average
_SECTION = re.compile("區間")
_KILOMETRE = re.compile(r"(\d{1,3}(?:\.\d+)?)(?:K|公里)(?:\+(\d{1,3}))?", re.IGNORECASE)
_CELL = 0.01  # deg


def _ways(heading: int) -> list[int]:
  return [] if heading < 0 else [heading % BOTH_WAYS % 180, heading % BOTH_WAYS % 180 + 180] if heading >= BOTH_WAYS else [heading]


def _off(a: int, b: int) -> float:
  return abs((a - b + 180) % 360 - 180)


def _cells(rows: Iterable[Row]) -> dict[tuple[int, int], list[Row]]:
  cells: dict[tuple[int, int], list[Row]] = {}
  for row in rows:
    cells.setdefault((math.floor(row[0] * 1e-6 / _CELL), math.floor(row[1] * 1e-6 / _CELL)), []).append(row)
  return cells


def _near(cells: dict[tuple[int, int], list[Row]], lat: float, lon: float, reach: float) -> list[Row]:
  row, column = math.floor(lat / _CELL), math.floor(lon / _CELL)
  return [found for i in (-1, 0, 1) for j in (-1, 0, 1) for found in cells.get((row + i, column + j), ())
          if metres((found[0] * 1e-6, found[1] * 1e-6), (lat, lon)) <= reach]


@dataclass
class SpeedCameras:
  """what the counties' lists say of the speed cameras. Rows of the "cameras" group (build.cameras): [lat, lon, limit, heading, route,
  from m, to m, address]"""
  missing: list[Row]  # those that 警政署's file doesn't have, or not that way
  lower: dict[tuple, int]  # {(lat, lon, limit, heading, address) of one it has: the lower limit another list says}
  replaced: set[tuple]  # 區間測速 it has without its length, that missing has with it


def _kilometre(row: Row) -> float | None:
  m = _KILOMETRE.search(row[7]) if row[4] else None
  return float(m[1]) + float(m[2] or 0) * 1e-3 if m else None


def _same_stretch(a: Row, b: Row) -> bool:
  return bool(a[4]) and a[4] == b[4] and abs(a[5] - b[5]) <= SECTION_ENDS_M and abs(a[6] - b[6]) <= SECTION_ENDS_M


def speed_cameras(data: dict, place_of: Callable[[str, float], tuple[float, float] | None]) -> SpeedCameras:
  """place_of: where a road's metre is, None if that isn't known"""
  cameras = data.get("cameras", {})
  known = [*cameras.get("list", ()), *cameras.get("more", ())]
  points = _cells(row for row in known if not _SECTION.search(row[7]))
  sections = [row for row in known if _SECTION.search(row[7])]
  by_road: dict[str, list[tuple[float, Row]]] = {}  # their address' kilometres: a list may have another position for it
  for row in known:
    if row[4] and (km := _kilometre(row)) is not None:
      by_road.setdefault(row[4], []).append((km, row))
  rows: list[Row] = []
  for lat, lon, kinds, limit, heading, route, first, last, address in rows_in(data):
    if not kinds & SPEED:
      continue
    if not lat:
      start = place_of(route, last if last > first and heading in (0, 270, 315) else first)
      if start is None:
        continue
      lat, lon = round(start[0] * 1e6), round(start[1] * 1e6)
    elif last == first or (heading < 0 and not route):
      first = last = 0  # its position says it better; and a street's length says nothing without its way
    rows.append([lat, lon, limit, heading, route, first, last, address])
  # those that say most first: a stretch's length, a limit, the way
  rows.sort(key=lambda row: (row[6] <= row[5], not row[2], row[3] < 0, row))
  found = SpeedCameras([], {}, set())
  added: dict[tuple[int, int], list[Row]] = {}
  said: dict[tuple, set[int]] = {}
  for row in rows:
    lat, lon, limit, heading, route = row[0] * 1e-6, row[1] * 1e-6, *row[2:5]
    is_section, long = _SECTION.search(row[7]) is not None, row[6] > row[5]
    if is_section:
      around = [other for other in (*sections, *(new for new in found.missing if new[6] > new[5])) if tuple(other) not in found.replaced]
      if long:
        for other in around:
          if other[6] <= other[5]:  # the same one without its length, or a longer one that's several
            is_it = metres((other[0] * 1e-6, other[1] * 1e-6), (lat, lon)) <= SECTION_M
          else:
            is_it = other[4] == route != "" and other[5] - SECTION_ENDS_M <= row[5] and row[6] <= other[6] + SECTION_ENDS_M and \
              row[6] - row[5] <= SECTION_PART * (other[6] - other[5])
          if is_it:
            found.replaced.add(tuple(other))
        same = [other for other in around if tuple(other) not in found.replaced and other[6] > other[5] and
                (_same_stretch(other, row) if route else metres((other[0] * 1e-6, other[1] * 1e-6), (lat, lon)) <= SECTION_M)]
      elif any(metres((other[0] * 1e-6, other[1] * 1e-6), (lat, lon)) <= SECTION_AROUND_M for other in around):
        continue  # nothing more of it than is known
      else:
        same = []
    else:
      same = _near(points, lat, lon, SAME_M) + _near(added, lat, lon, SAME_M)
      if (km := _kilometre(row)) is not None:
        same += [other for at, other in by_road.get(route, ()) if abs(at - km) <= SAME_KM and not _SECTION.search(other[7])]
    ways = _ways(heading)
    seen = [way for way in ways if any(other[3] < 0 or any(_off(way, to) <= SAME_ANGLE for to in _ways(other[3])) for other in same)]
    if limit and not is_section:
      for other in same:
        if other[3] < 0 or not ways or any(_off(way, to) <= SAME_ANGLE for way in ways for to in _ways(other[3])):
          said.setdefault((*other[:4], other[7]), set()).add(limit)
    if (ways and len(seen) == len(ways)) or (not ways and same):
      continue
    if len(seen) == 1:  # both ways, one of them known
      row = [*row[:3], next(way for way in ways if way not in seen), *row[4:]]
    found.missing.append(row)
    if not is_section:
      for cell, group in _cells([row]).items():
        added.setdefault(cell, []).extend(group)
  for key, limits in said.items():
    if key[2] not in limits and min(limits) < key[2]:
      found.lower[key] = min(limits)
  found.missing = [row for row in found.missing if tuple(row) not in found.replaced]
  return found


SAME_CROSSING_M = 150.  # between where lists have the same crossing: a corner of it, or its middle
_DISTRICT = r"^[\u4e00-\u9fff]{1,3}[區鄉鎮市](?=[\u4e00-\u9fff][\u4e00-\u9fff\d])"
_NOT_A_STREET = re.compile(rf"\([^()]*\)|\s|周邊|[\d一二三四五六七八九十]段(?:路(?=口))?|{_DISTRICT}")


def crossing_key(address: str) -> frozenset[str]:
  """the streets of a place, in whatever order and however they're joined: 中華路與六合路口 and 六合路、中華路(往北)"""
  text = _NOT_A_STREET.sub("", halfwidth(address))
  parts = re.split(r"(?<=[路街道巷號線口橋])[與和及跟]|[、,/]|(?<=[路街道])(?=[\u4e00-\u9fff]{2,4}[路街]口?$)", text)  # 水管路三段義大二路
  return frozenset(re.sub(r"(?<=[路街道巷線])口$|(?<=路)岔路口$", "", part) for part in parts if part)


def crossings(places: Sequence[tuple[float, float, str]]) -> list[int]:
  """places: (lat, lon, address). A number for each, the same for those of one crossing, 0 for one alone"""
  keys: dict[frozenset[str], list[int]] = {}
  for i, (_, _, address) in enumerate(places):
    keys.setdefault(crossing_key(address), []).append(i)
  out = [0] * len(places)
  for same in keys.values():
    while same:
      group = [same.pop(0)]
      for i in group:  # with the ones it finds
        near = [j for j in same if metres(places[i][:2], places[j][:2]) <= SAME_CROSSING_M]
        group += near
        same = [j for j in same if j not in near]
      if len(group) > 1:
        for i in group:
          out[i] = group[0] + 1
  return out


def ticket_kinds(address: str, red_light: Collection[str] = ()) -> int:
  """what a speed camera of 警政署's file looks at besides the speed: 雙向兼闖紅燈, and the ones in 國道5號's tunnel"""
  return (KINDS["redLight"] if "闖紅燈" in address or address in red_light else 0) | (XUESHAN_KINDS if XUESHAN in address else 0)


def names_of(kinds: int) -> list[str]:
  return [name for name, bit in KINDS.items() if kinds & bit]

