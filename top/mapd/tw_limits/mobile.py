"""
TOP: the places where the police often put a mobile speed camera (移動式), to warn of (cameras.py), from the lists the police publish:
新北市's, 臺中市's and 新竹市's are read into tw_limits' data (MOBILE's groups), as build.py does the others, and from it. 臺北市's is a PDF:
mobile_taipei.csv is made of it by hand, and comes with the version. Not known to be there now, so never a road's limit.

A row says a 省道's kilometre, or a street. The kilometre is on the road's line. A street has its position in 臺中市's and 新竹市's files, if
it has it filled in, or in mobile_streets.csv: where the two streets of it meet, or its bridge, found with OpenStreetMap's roads. That
one is also for a row whose words or position aren't enough: another name in OSM, the way of a side road. A row with neither (a house
number, a lamp post) isn't warned of. More: README.md
"""
import csv
import functools
import itertools
import math
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from html.parser import HTMLParser

from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd.tw_limits import MOBILE
from openpilot.top.mapd.tw_limits.build import BOTH_WAYS, BOTH_WAYS_UNKNOWN, HEADINGS, BuildError, camera_heading, check_counts, decode, halfwidth, \
  limit_in, nearest, position, read_csv, road_number
from openpilot.top.mapd.tw_limits.check import SUFFIXES

STREETS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mobile_streets.csv")
TAIPEI_PATH = os.path.join(os.path.dirname(STREETS_PATH), "mobile_taipei.csv")
# what's made of the lists: to be raised when mobile_streets.csv or the reading has more of the same list (newest_data)
MOBILE_FORM = 2
UP, DOWN = 1, 2  # the cars whose kilometres go up, and down

Lines = dict[str, dict]  # the provincial group's roads
Row = tuple[str, str, str, int, tuple[float, float] | None]  # district, place, the way it says, limit (0 not said), its position

# (lat, lon): a kilometre in another county isn't meant. 臺7甲線12.5公里處 is in a list of 臺中市's, and in 宜蘭
NTPC_AREA, TAICHUNG_AREA = ((24.67, 121.25), (25.31, 122.01)), ((23.99, 120.45), (24.45, 121.46))
HSINCHU_AREA = (24.71, 120.86), (24.86, 121.04)
# where 往 is to: up or down the road is where it comes nearest to that
TOWNS = {"三峽": (24.934, 121.369), "桃園": (24.99, 121.30), "金山": (25.222, 121.637), "淡水": (25.168, 121.445), "基隆": (25.131, 121.739),
         "宜蘭": (24.757, 121.753), "台北": (25.047, 121.517), "新莊": (25.036, 121.45), "土城": (24.973, 121.444), "八里": (25.146, 121.399),
         "新店": (24.968, 121.541), "蘆洲": (25.085, 121.47), "板橋": (25.012, 121.463), "坪林": (24.937, 121.711), "瑞芳": (25.109, 121.806),
         "瑞濱": (25.124, 121.826), "福隆": (25.016, 121.944), "雙溪": (25.034, 121.866), "平溪": (25.026, 121.739), "三芝": (25.258, 121.500),
         "石門": (25.290, 121.568), "東勢": (24.259, 120.828), "谷關": (24.204, 121.005), "梨山": (24.255, 121.251)}
TOWN_NEAR_M, TOWN_AWAY_M = 8000., 500.  # m from the road at most, m along it at least
TOWN_WAYS = {("台2", "台北"): DOWN, ("台3", "桃園"): UP, ("台7乙", "桃園"): UP, ("台61", "桃園"): UP}  # further from the road than that
ALONG_ANGLE = 75.  # deg between a way it says and the road's: more, and it may be either

NUMERALS = "一二三四五六七八九"
TENS = NUMERALS + "十"
_KILOMETRE = re.compile(rf"台(\d{{1,2}}[{SUFFIXES}]?)線\)?(?:快速公路|西濱公路)?(?:[東西南北]向)?(\d{{1,3}}(?:\.\d+)?)(?:K|公里)(?:\+(\d{{1,3}})M?)?")
_TO = re.compile(r"往([\u4e00-\u9fff]{1,5}?)(?:市區|市|方向|$|[(),、])")
_SAID_WAY = re.compile(r"線(?:快速公路)?([東西南北])向")
_FIRST_STREET = re.compile(r"近|與|及|、|/|\(")
_DISTRICT = re.compile(r"[\u4e00-\u9fff]{1,3}區")
_HSINCHU = re.compile(r"新竹市([\u4e00-\u9fff]{1,2}區)(.+)")
_HSINCHU_WAY = re.compile(r"往[東西南北](?=$|[()])|南下|北上")  # not 往東山街方向


@dataclass(frozen=True)
class MobilePlace:
  """on a numbered road at its kilometre, or on a street by its position"""
  road: str
  m: float
  ways: tuple[bool, ...]  # whether up
  limit: int  # km/h, 0 if the list doesn't say
  lat: float
  lon: float
  heading: int  # build.camera_heading's
  street: str


def mobile_places(data: dict) -> list[MobilePlace]:
  """those of tw_limits' data, and 臺北市's: with any data, none of them otherwise"""
  return [*(MobilePlace(road, float(m), tuple(up for way, up in ((UP, True), (DOWN, False)) if ways & way), limit, lat * 1e-6, lon * 1e-6, heading, street)
            for group in MOBILE for road, m, ways, limit, lat, lon, heading, street, _ in data.get(group, {}).get("list", ())), *(taipei() if data else ())]


@functools.cache
def taipei() -> tuple[MobilePlace, ...]:
  """臺北市's, of mobile_taipei.csv: the rows of the list that have a place, each place once"""
  with open(TAIPEI_PATH, newline="", encoding="utf-8") as f:
    found = {(row["lat"], row["lon"], row["heading"], row["street"]) for row in csv.DictReader(f) if row["street"]}
  return tuple(MobilePlace("", 0., (), 0, float(lat), float(lon), int(heading), street) for lat, lon, heading, street in sorted(found))


# *** what a row says ***

def plain(district: str, place: str) -> str:
  """a row's place without its district before it, written one way: 臺灣大道2段 and 台灣大道二段"""
  text = re.sub(rf"台([{TENS}]{{1,3}})(?=[{SUFFIXES}]?線)", lambda m: f"台{road_number(m[1])}", re.sub(r"[\s。「」]", "", halfwidth(place)).upper())  # 台九線
  text = re.sub(rf"^(?:{re.escape(halfwidth(district))})+", "", text) if district else text
  return re.sub(r"(?<!\d)([1-9])段", lambda m: NUMERALS[int(m[1]) - 1] + "段", text)


def key(district: str, place: str, way: str) -> str:
  """mobile_streets.csv's name of it"""
  return "|".join((halfwidth(district), plain(district, place), re.sub(r"\s", "", halfwidth(way))))


@functools.cache
def known_streets() -> dict[str, tuple[int, int, int, str]]:
  """{key: (lat * 1e6, lon * 1e6, heading, its street's name in OpenStreetMap)}"""
  with open(STREETS_PATH, newline="", encoding="utf-8") as f:
    return {row["place"]: (round(float(row["lat"]) * 1e6), round(float(row["lon"]) * 1e6), int(row["heading"]), row["street"]) for row in csv.DictReader(f)}


def place_at(line: list[list[list[int]]], m: float) -> tuple[float, float, float] | None:
  """(lat, lon, the line's heading there going up, deg), None where there's no road"""
  for piece in line:
    for (m0, lat0, lon0), (m1, lat1, lon1) in itertools.pairwise(piece):
      if m0 <= m <= m1 and m1 > m0:
        t, north = (m - m0) / (m1 - m0), lat1 - lat0
        east = (lon1 - lon0) * math.cos(math.radians(lat0 * 1e-6))
        return (lat0 + t * (lat1 - lat0)) * 1e-6, (lon0 + t * (lon1 - lon0)) * 1e-6, math.degrees(math.atan2(east, north)) % 360.
  return None


def ways_of(road: str, line: list[list[list[int]]], m: float, line_heading: float, text: str, way: str) -> int:
  """UP, DOWN or both: of the way it says, both if that's not to be told from it"""
  to = _TO.search(text.replace("往北市", "往台北") if not way else halfwidth(way))
  heading = camera_heading(way) if way else HEADINGS.get(to[1]) if to else HEADINGS[said[1]] if (said := _SAID_WAY.search(text)) else None
  if heading is not None:
    if not 0 <= heading < BOTH_WAYS:
      return UP | DOWN
    off = abs((heading - line_heading + 180.) % 360. - 180.)
    return UP if off <= ALONG_ANGLE else DOWN if off >= 180. - ALONG_ANGLE else UP | DOWN
  town = to[1] if to else ""
  if town in TOWNS:
    there, off = nearest(line, TOWNS[town])
    if off <= TOWN_NEAR_M and abs(there - m) >= TOWN_AWAY_M:
      return UP if there > m else DOWN
  return TOWN_WAYS.get((road, town), UP | DOWN)


def placed(rows: Iterable[Row], lines: Lines, area: tuple[tuple[float, float], tuple[float, float]]) -> dict:
  """a group of the data: "list": [[road ("" a street), m, UP | DOWN, limit, lat * 1e6, lon * 1e6, heading, street, place]], 0s and ""
  for what isn't its kind's; "count" of them"""
  if not lines:
    raise BuildError("no roads to put them on")
  (south, west), (north, east) = area

  def inside(lat: float, lon: float) -> bool:
    return south <= lat <= north and west <= lon <= east

  on_roads: dict[tuple[str, int, int], list] = {}
  streets: dict[tuple, list] = {}
  left = set()
  for district, place, way, limit, pos in rows:
    text = plain(district, place)
    known = known_streets().get(key(district, place, way))
    if known is None and (m := _KILOMETRE.search(text)) is not None:
      road, along = f"台{m[1]}", round(float(m[2]) * 1000) + int(m[3] or 0)
      line = lines.get(road, {}).get("line", [])
      if (there := place_at(line, along)) is not None and inside(*there[:2]):
        row = on_roads.setdefault((road, along, limit), [road, along, 0, limit, 0, 0, 0, "", f"{halfwidth(district)}{text}"])
        row[2] |= ways_of(road, line, along, there[2], text, way)
        continue
    if known is not None:
      found = known
    elif pos is not None and inside(*pos):
      heading = camera_heading(way)
      found = round(pos[0] * 1e6), round(pos[1] * 1e6), BOTH_WAYS_UNKNOWN if heading is None else heading, _FIRST_STREET.split(text)[0]
    else:
      left.add((district, text, way))
      continue
    streets.setdefault((found, limit), ["", 0, 0, limit, *found, f"{halfwidth(district)}{text}"])
  cloudlog.warning(f"tw_limits: mobile cameras: {len(on_roads)} on roads, {len(streets)} on streets, {len(left)} not placed")
  out = sorted([*on_roads.values(), *streets.values()])
  return {"list": out, "count": len(out), "form": MOBILE_FORM}


# *** the lists ***

class _Tables(HTMLParser):
  """the rows of a page's tables, each its cells' texts; a table in a cell is that cell's text too"""
  def __init__(self):
    super().__init__()
    self.rows: list[list[str]] = []
    self._tables: list[list[list[str]] | None] = []  # the row being read of each open table, outer ones first: its cells, in pieces

  def _end_row(self) -> None:
    if self._tables and self._tables[-1] is not None:
      self.rows.append(["".join(cell).strip() for cell in self._tables[-1]])
      self._tables[-1] = None

  def handle_starttag(self, tag, attrs):
    if tag == "table":
      self._tables.append(None)
    elif tag == "tr" and self._tables:
      self._end_row()  # its </tr> may be left out
      self._tables[-1] = []
    elif tag in ("td", "th") and self._tables and (row := self._tables[-1]) is not None:
      row.append([])

  def handle_endtag(self, tag):
    if tag in ("tr", "table"):
      self._end_row()
    if tag == "table" and self._tables:
      self._tables.pop()

  def handle_data(self, data):
    for row in self._tables:
      if row:
        row[-1].append(data)


def ntpc(page: bytes, lines: Lines) -> dict:
  """新北市's: a page with a table of 地區別 and 地點, 板橋區 and 板橋區臺64線快速公路20.1K(往八里)"""
  tables = _Tables()
  tables.feed(decode(page))
  tables.close()
  found = placed([(row[0], row[1], "", 0, None) for row in tables.rows if len(row) == 2 and _DISTRICT.fullmatch(row[0])], lines, NTPC_AREA)
  check_counts(ntpc_mobile=found["count"])
  return found


def taichung(raw: bytes, lines: Lines) -> dict:
  """臺中市's (170672)"""
  rows: list[Row] = []
  for row in read_csv(raw, ("行政區", "取締地點", "取締行向", "速限Speed")):
    limit = re.fullmatch(r"(\d{2,3})(?:/\d+)?", row["速限Speed"].replace(" ", ""))  # 60/40: the slow lane's after it
    slow = "慢車道" in re.sub(r"\([^()]*限速[^()]*\)", "", halfwidth(row["取締地點"]))  # its limit is that lane's
    rows.append((row["行政區"], row["取締地點"], row["取締行向"], limit_in(limit[1]) if limit and not slow else 0,
                 position(row.get("緯度"), row.get("經度"))))
  found = placed(rows, lines, TAICHUNG_AREA)
  check_counts(taichung_mobile=found["count"])
  return found


def hsinchu(page: bytes, lines: Lines) -> dict:
  """新竹市's: a page with tables of 地點 (新竹市北區竹光路184巷口(往南)), 速限, 經度, 緯度 and 備註: what each row is, 移動式 for these"""
  tables = _Tables()
  tables.feed(decode(page))
  tables.close()
  rows: list[Row] = []
  for row in tables.rows:
    if len(row) == 5 and row[4] == "移動式" and (where := _HSINCHU.fullmatch(re.sub(r"\s", "", halfwidth(row[0])))) is not None:
      side = "側車道" in where[2]  # its limit is that road's: beside 台61, where OSM has both under one name
      rows.append((where[1], where[2], way[0] if (way := _HSINCHU_WAY.search(where[2])) else "", 0 if side else limit_in(row[1]), position(row[3], row[2])))
  found = placed(rows, lines, HSINCHU_AREA)
  check_counts(hsinchu_mobile=found["count"])
  return found
