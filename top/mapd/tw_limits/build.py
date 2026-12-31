"""
TOP: the government's files read into tw_limits' data (see __init__.py). Each reader takes the files' bytes and raises
BuildError when they aren't what they should be (another format, cut short, an error page): the last data is kept then.
"""
import csv
import io
import itertools
import math
import re
from collections.abc import Iterable

from openpilot.top.mapd.freeway_traffic.roads import network
from openpilot.top.mapd.tw_limits import SHIPPED_PATH, camera_places, check, read_data
from openpilot.top.mapd.tw_limits.check import LIMITS, M_PER_DEG, SUFFIXES, highest, in_taiwan, is_expressway

# fewer isn't the whole file (Dec 2026: 95 roads, 11622 signs, 30089 posts, 10 freeways, 23975 freeway posts, 1729 cameras
# and 166 of 國道, 35 streets, 220, 119 and 72 places of mobile cameras). About as much of them as update.MIN_SHARE: a device's first
# 國道 and 臺北市 have no last ones to be compared with
MIN_COUNTS = {"roads": check.MIN_ROADS, "signs": 8000, "posts": 20000, "limits": check.MIN_LIMITS,
              "freeways": 9, "freeway_posts": 16000, "cameras": 1200, "freeway_cameras": 110, "streets": 24, "ntpc_mobile": 140, "taichung_mobile": 80,
              "hsinchu_mobile": 45}

# *** a road's line ***
MERGE_M = 40.  # posts and signs this close along the road are one point: on its two sides, their line would cross it
GAP_M = 1600.  # 省道: no post nor sign for this long (they're 100-500 m apart): not 公路局's road there (a city's), a gap
SIMPLIFY_M = 10.

# *** signs ***
# 15 and 20 on a 省道's bends are 聯結車's: some say so, and OSM has no road of theirs with them (nor does TOP use any under 30)
CAR_LIMIT_MIN = 25
# signs for others than a car on the road itself (their 備註)
NOT_FOR_CARS = re.compile(r"大貨車|大型車|大客車|聯結車|公車|客運|噸|叉路|機慢|機車道速限|外側車道|(?<![內外])側車道|匝道")
NOT_THERE = re.compile(r"工區|施工工地|臨時|可變|未使用|無設施")
SAME_PLACE_M = 50.  # signs this close, the same way, are one place's: for different vehicles or lanes
# an expressway's own limit isn't this low, nor does it go down more than 20 km/h at once (公路局's 通車情形與速限統計表 says
# so): such a sign is a ramp's or the side road's, only some say so
EXPRESSWAY_LOW = 50
EXPRESSWAY_HIGH = 60
EXPRESSWAY_STEP = 20
# another road's sign this much lower than the ones before and after it (within BETWEEN_M) is the slow lane's, or a stretch's
# own, and few say which. Against OSM's limits (Dec 2026, 220 km of such signs): on a divided road (a sign in the middle of
# it, 中央) the road's limit is right for 3 to 20 times as many km as the sign's, but for a sign of SLOW_LANE_MAX and more
# that's in the middle itself; on others about as many. This much lower (70 to 30) it's a side road's on any (叉路速限)
LOWER = 20
MUCH_LOWER = 40
BETWEEN_M = 3000.
SLOW_LANE_MAX = 40


class BuildError(Exception):
  pass


def check_counts(**counts: int) -> None:
  if any(count < MIN_COUNTS[what] for what, count in counts.items()):
    raise BuildError(f"not whole: {counts}")


def decode(raw: bytes) -> str:
  for encoding in ("utf-8-sig", "cp950", "big5hkscs"):
    try:
      return raw.decode(encoding)
    except UnicodeDecodeError:
      continue
  raise BuildError("not UTF-8 nor Big5")


def read_csv(raw: bytes, columns: Iterable[str]) -> list[dict[str, str]]:
  """the rows, by the columns' names (without spaces around); an error page or another table has other columns"""
  rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(decode(raw)))]
  if not rows or not set(columns) <= set(rows[0]):
    raise BuildError(f"columns {rows[0][:12] if rows else None}")
  return [dict(zip(rows[0], row, strict=False)) for row in rows[1:] if any(row)]


def halfwidth(text: str) -> str:
  """full-width digits, letters and signs as plain ones, 臺 as 台: they're mixed in the files and in OSM"""
  return "".join(chr(ord(c) - 0xFEE0) if "！" <= c <= "～" else " " if c == "\u3000" else c for c in text).replace("臺", "台")


def kilometre(text: str) -> int | None:
  """m of "12K+345" (公路局's and 高公局's), None if it isn't one"""
  m = re.fullmatch(r"\s*(\d+)\s*[Kk]\s*\+\s*(\d{1,3})(?:\.\d+)?\s*", text or "")
  return int(m[1]) * 1000 + int(m[2]) if m else None


def number(text) -> float | None:
  try:
    value = float(text)
  except (TypeError, ValueError):
    return None
  return value if math.isfinite(value) else None


def limit_in(text) -> int:
  """km/h, 0 if it isn't a limit"""
  value = number(text)
  return int(value) if value is not None and value in LIMITS else 0


def position(lat, lon) -> tuple[float, float] | None:
  la, lo = number(lat), number(lon)
  return (la, lo) if la is not None and lo is not None and in_taiwan(la, lo) else None


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
  return math.hypot((a[0] - b[0]) * M_PER_DEG, (a[1] - b[1]) * M_PER_DEG * math.cos(math.radians(a[0])))


Point = tuple[float, float, float]  # (m along the road, lat, lon)


def without_outliers(points: list[Point]) -> list[Point]:
  """points placed wrong (km away, or another kilometre's) out: too far from most of their neighbours along the road"""
  def fits(a: Point, b: Point) -> bool:
    return metres(a[1:], b[1:]) <= abs(a[0] - b[0]) * 1.25 + 120.

  for _ in range(3):
    kept = []
    for i, p in enumerate(points):
      near = points[max(0, i - 3):i] + points[i + 1:i + 4]
      if not near or 2 * sum(fits(p, q) for q in near) >= len(near):
        kept.append(p)
    if len(kept) == len(points):
      break
    points = kept
  return points


def mean(points: list[Point]) -> Point:
  m, lat, lon = (sum(values) / len(points) for values in zip(*points, strict=True))
  return m, lat, lon


def merged(points: list[Point]) -> list[Point]:
  """points within MERGE_M along the road as one, their mean (its place and its metres go together)"""
  out: list[Point] = []
  group: list[Point] = []
  for p in points:
    if group and p[0] - group[0][0] > MERGE_M:
      out.append(mean(group))
      group = []
    group.append(p)
  return [*out, mean(group)] if group else out


def simplified(points: list[Point]) -> list[Point]:
  """the points needed for every other one's place, by its metres between them, to be within SIMPLIFY_M"""
  keep = {0, len(points) - 1}
  stack = [(0, len(points) - 1)]
  while stack:
    first, last = stack.pop()
    a, b = points[first], points[last]
    worst, at = SIMPLIFY_M, 0
    for i in range(first + 1, last):
      t = (points[i][0] - a[0]) / (b[0] - a[0])
      off = metres(points[i][1:], (a[1] + t * (b[1] - a[1]), a[2] + t * (b[2] - a[2])))
      if off > worst:
        worst, at = off, i
    if at:
      keep.add(at)
      stack += [(first, at), (at, last)]
  return [points[i] for i in sorted(keep)]


def road_line(points: Iterable[Point], gap: float = GAP_M) -> list[list[list[int]]]:
  """a road's line: pieces of [m, lat, lon] (1e-6 deg), one from the next where the road isn't known (gap) or jumps"""
  pieces: list[list[Point]] = []
  for p in merged(without_outliers(sorted(points))):
    last = pieces[-1][-1] if pieces else None
    if last is None or p[0] - last[0] > gap or metres(last[1:], p[1:]) > (p[0] - last[0]) * 1.3 + 300.:
      pieces.append([])
    pieces[-1].append(p)
  return [[[round(m), round(lat * 1e6), round(lon * 1e6)] for m, lat, lon in simplified(piece)]
          for piece in pieces if len(piece) > 1]


def on_line(line: list[list[list[int]]], m: float) -> bool:
  return any(piece[0][0] - MERGE_M <= m <= piece[-1][0] + MERGE_M for piece in line)


# *** 省道, 快速公路 ***

def provincial_route(text: str) -> str | None:
  """ "台61甲" of 公路編號, or None (台16臨29: a temporary road)"""
  m = re.fullmatch(rf"台(\d{{1,2}})([{SUFFIXES}]?)線?", halfwidth(text or "").replace(" ", ""))
  return f"台{int(m[1])}{m[2]}" if m else None


def for_a_car(note: str) -> bool:
  if NOT_FOR_CARS.search(note) or NOT_THERE.search(note):
    return False
  return "慢車道" not in note or "快車道" in note


def one_way_signs(signs: list[tuple[int, int, bool]], up: bool, expressway: bool) -> list[list[int]]:
  """the signs (m, limit, in the middle of the road) one way along the road, in the order they're passed, as [m, limit,
  other]. `other`: the limit it may be instead, taken only when OSM has that one there too:
  - signs at one place: the highest is a car's (大型車's or the slow lane's is the lower one)
  - an expressway's low sign: a ramp's or the side road's, the expressway keeps its limit
  - another road's low sign between higher ones: the road's limit on a divided road, its own on others (LOWER). One
    MUCH_LOWER with none after it: its own"""
  places: list[tuple[int, int, int, bool]] = []
  for m, limit, middle in sorted(signs, key=lambda s: (s[0] if up else -s[0], s[1])):
    if places and abs(m - places[-1][0]) <= SAME_PLACE_M:
      first, highest, lowest, highest_middle = places[-1]
      places[-1] = (first, max(highest, limit), min(lowest, limit), middle if limit > highest else highest_middle)
    else:
      places.append((m, limit, limit, middle))
  out: list[list[int]] = []
  road, road_middle = 0, False  # the road's limit so far, and whether its sign is in the middle
  for i, (m, limit, lowest, middle) in enumerate(places):
    if expressway:
      if (limit <= EXPRESSWAY_LOW and (road >= EXPRESSWAY_HIGH or not road)) or road - limit > EXPRESSWAY_STEP:
        if road:
          out.append([m, road, limit])
        continue  # before its first sign: not known which it is
      out.append([m, limit, 0])
    else:
      after = next((p for p in places[i + 1:] if p[1] >= limit + LOWER), None)
      if road >= limit + LOWER and after is not None and abs(after[0] - m) <= BETWEEN_M:
        slow_lane = middle or road_middle or after[3] if limit <= SLOW_LANE_MAX else not middle and (road_middle or after[3])
        out.append([m, road, limit] if slow_lane or road >= limit + MUCH_LOWER else [m, limit, road])
        continue
      out.append([m, limit, road if road >= limit + MUCH_LOWER else lowest if lowest != limit else 0])
    road, road_middle = limit, middle
  return out


def provincial(signs_raw: bytes, posts_raw: bytes) -> dict:
  """省道速限圖資 (105021) and 省道里程坐標 (7040)"""
  columns = ("公路編號", "起點樁號", "坐標-N-WGS84", "坐標-E-WGS84", "牌面內容", "備註", "牌面方向", "現況", "性質", "設置位置")
  signs, posts = read_csv(signs_raw, columns), read_csv(posts_raw, columns[:4])
  if not any(row["性質"] == "限5" for row in signs):
    raise BuildError("no speed limit signs")
  points: dict[str, list[Point]] = {}
  placed: dict[str, dict[bool, list[tuple[int, int, bool]]]] = {}

  def place(row) -> tuple[str, int, Point] | None:
    route, m = provincial_route(row["公路編號"]), kilometre(row["起點樁號"])
    pos = position(row["坐標-N-WGS84"], row["坐標-E-WGS84"])
    return (route, m, (float(m), *pos)) if route and m is not None and pos else None

  for row in posts:
    if (found := place(row)) is not None:
      points.setdefault(found[0], []).append(found[2])
  used = 0
  for row in signs:
    limit = limit_in(row["牌面內容"])
    if row["性質"] != "限5" or limit < CAR_LIMIT_MIN or re.search(r"拆除|撤除|遺失", row["現況"]) or not for_a_car(row["備註"]):
      continue
    ways = {"順向": (True,), "逆向": (False,), "雙向": (True, False)}.get(row["牌面方向"], ())
    if (found := place(row)) is None or not ways:
      continue
    route, m, point = found
    if limit > highest(route):  # one slip in 11,000 rows: not this road's, and no reason to have none of them
      continue
    points.setdefault(route, []).append(point)
    for up in ways:
      placed.setdefault(route, {True: [], False: []})[up].append((m, limit, row["設置位置"] == "中央"))
    used += 1

  routes = {}
  for route, ways in placed.items():
    line = road_line(points[route])
    if not line:
      continue
    kept = {up: [s for s in ways[up] if on_line(line, s[0])] for up in (True, False)}
    routes[route] = {"line": line, "up": one_way_signs(kept[True], True, is_expressway(route)),
                     "down": one_way_signs(kept[False], False, is_expressway(route))}
  check_counts(roads=len(routes), signs=used, posts=len(posts))
  data = {"routes": routes, "count": used}
  problem = check.routes_problem(data, MIN_COUNTS["roads"], MIN_COUNTS["limits"])
  if problem is not None:  # it goes on the tw-limits branch too (its workflow makes it with this): devices wouldn't take it
    raise BuildError(problem)
  return data


# *** 國道 ***

DIRECTIONS = {"北": False, "西": False, "南": True, "東": True}  # 國道's kilometres go south and east
END_M = 1_000_000
_KM = r"(\d+)\s*K(?:\s*\+\s*(\d{1,3}))?"
_PART = re.compile(rf"([東西南北])向\s*{_KM}\s*[~～\-至]\s*{_KM}\s*[^，、；()]*?(\d{{2,3}})\s*公里")


def freeway_route(text: str) -> str | None:
  m = re.fullmatch(rf"國道\s*(\d{{1,2}})\s*(?:號)?\s*([{SUFFIXES}]?)(?:線)?", halfwidth(text or "").strip())
  return f"國{int(m[1])}{m[2]}" if m else None


def freeway_ranges(text: str, limit: int) -> list[tuple[bool, int, int, int]]:
  """(up, from m, to m, limit) of a row's 路段, as it's written: 全線, X(155K)以北, X(35K)至Y(43K), and a part with its own limit
  (西向4K+200~3K+800最高速限降為70公里/小時). BuildError for what it doesn't know: no guess"""
  text = halfwidth(text).upper().replace(" ", "")
  parts = []
  for way, a, a_m, b, b_m, part_limit in _PART.findall(text):
    ends = sorted((int(a) * 1000 + int(a_m or 0), int(b) * 1000 + int(b_m or 0)))
    parts.append((DIRECTIONS[way], ends[0], ends[1], int(part_limit)))
  text = re.sub(r"\([^()\d]*\)", "", _PART.sub("", text))

  def bounds(place: str) -> dict[bool, int]:
    """a place's metres, by direction where it has one of each: 大安溪橋(北向155K處、南向155K+600處)"""
    found = [(DIRECTIONS.get(way), int(k) * 1000 + int(m or 0)) for way, k, m in re.findall(rf"(?:([東西南北])向)?{_KM}", place)]
    if not found:
      raise BuildError(f"no kilometre: {place}")
    return {up: next((m for way, m in found if way in (None, up)), found[0][1]) for up in (True, False)}

  if text.startswith("全線"):
    whole = [(up, 0, END_M, limit) for up in (True, False)]
  elif m := re.fullmatch(r"(.+)以([東西南北])", text):
    place, beyond = bounds(m[1]), DIRECTIONS[m[2]]
    whole = [(up, place[up] if beyond else 0, END_M if beyond else place[up], limit) for up in (True, False)]
  elif (m := re.fullmatch(r"(.+?)至(.+)", text)) and re.search(r"\d+K", m[2]):
    first, second = bounds(m[1]), bounds(m[2])
    whole = [(up, min(first[up], second[up]), max(first[up], second[up]), limit) for up in (True, False)]
  else:
    raise BuildError(f"路段: {text}")
  return whole + parts


def freeway(limits_raw: bytes, posts_raw: bytes) -> dict:
  """國道各主要路段速限表 (40476), and the kilometre posts (指45) of 國道交通標誌位置 (98447) for where the kilometres are"""
  ranges: dict[str, list[tuple[bool, int, int, int]]] = {}
  for row in read_csv(limits_raw, ("路線", "路段", "速限")):
    if row["路線"].startswith("註"):
      continue
    route, limit = freeway_route(row["路線"]), limit_in(row["速限"])
    if route is None or limit < 40:
      raise BuildError(f"{row}")
    ranges.setdefault(route, []).extend(freeway_ranges(row["路段"], limit))

  # both carriageways': the two posts of a kilometre are one point between them (MERGE_M). The elevated 國道1號's
  # (國道1號高架路段) are left out: beside 國1, by its kilometres and limits
  points: dict[str, list[Point]] = {}
  signs: dict[tuple[str, bool], list[tuple[tuple[float, float], int]]] = {}
  for row in read_csv(posts_raw, ("國道編號", "坐標X-WGS84", "坐標Y-WGS84", "性質", "牌面內容", "方向與備註")):
    route, m, limit = freeway_route(row["國道編號"]), kilometre(row["牌面內容"]), limit_in(row["牌面內容"])
    pos, way = position(row["坐標Y-WGS84"], row["坐標X-WGS84"]), DIRECTIONS.get(row["方向與備註"][:1])
    if route not in ranges or not pos:
      continue
    if row["性質"] == "指45" and m is not None:
      points.setdefault(route, []).append((float(m), *pos))
    elif row["性質"] == "限5" and limit and way is not None:
      signs.setdefault((route, way), []).append((pos, limit))

  routes = {}
  for route, rules in ranges.items():
    line = road_line(points.get(route, []), math.inf)  # straight for km, no gaps: a freeway all of it
    if not line:
      continue  # OSM's limits there
    routes[route] = {"line": line} | {name: with_end_signs(range_signs(rules, up), line, signs.get((route, up), []), up)
                                      for name, up in (("up", True), ("down", False))}
  check_counts(freeways=len(routes), freeway_posts=sum(len(p) for p in points.values()))
  return {"routes": routes, "count": sum(len(p) for p in points.values())}


def nearest(line: list[list[list[int]]], pos: tuple[float, float]) -> tuple[float, float]:
  """(m along a road's line, m from it) of a place"""
  best = (0., math.inf)
  for piece in line:
    for (m0, lat0, lon0), (m1, lat1, lon1) in itertools.pairwise(piece):
      x, y = ((lon1 - lon0) * math.cos(math.radians(pos[0])), lat1 - lat0)
      px, py = ((pos[1] * 1e6 - lon0) * math.cos(math.radians(pos[0])), pos[0] * 1e6 - lat0)
      t = min(max((x * px + y * py) / max(x * x + y * y, 1e-9), 0.), 1.)
      off = math.hypot(px - t * x, py - t * y) * 1e-6 * M_PER_DEG
      if off < best[1]:
        best = (m0 + t * (m1 - m0), off)
  return best


# the table leaves a freeway's last kilometres to the signs there (its 註3): down to 80 and 60, lower and lower to the end
END_ZONE_M = 2000.
END_LIMITS = range(60, 90, 10)  # 90 is a truck's, 50 and lower a ramp's
END_SIGN_OFFSET = 60.


def with_end_signs(out: list[list[int]], line: list[list[list[int]]], signs: list[tuple[tuple[float, float], int]], up: bool) -> list[list[int]]:
  """the table's limits (range_signs) with the signs towards the road's end, where they're lower. OSM's limit there, if it's
  the table's, says it isn't an end any more (the road was built on)"""
  end = line[-1][-1][0] if up else line[0][0][0]
  way = 1 if up else -1
  found = sorted((way * m, limit) for m, off, limit in ((*nearest(line, pos), limit) for pos, limit in signs)
                 if limit in END_LIMITS and off <= END_SIGN_OFFSET and way * (end - m) <= END_ZONE_M)
  last = END_LIMITS.stop
  for s, limit in found:
    table = next((entry[1] for entry in reversed(out) if way * entry[0] <= s and entry[2] == 0), 0)
    if limit < table and limit <= last:
      out.append([round(way * s), limit, table])
      last = limit
  return sorted(out, key=lambda entry: way * entry[0])


def range_signs(ranges: list[tuple[bool, int, int, int]], up: bool) -> list[list[int]]:
  """the ranges one way as one_way_signs' [m, limit, 0], where the limit changes. A narrower range is over a wider one
  (五甲交流道以南 80, 漁港路以南 60)"""
  mine = sorted((r for r in ranges if r[0] == up), key=lambda r: r[1] - r[2])
  edges = sorted({m for r in mine for m in r[1:3]})
  out: list[list[int]] = []
  for a, b in itertools.pairwise(edges) if up else zip(edges[:0:-1], edges[-2::-1], strict=True):
    middle = (a + b) / 2
    limit = next((r[3] for r in reversed(mine) if r[1] <= middle <= r[2]), 0)
    if not out or out[-1][1] != limit:
      out.append([a, limit, 0])
  return out


# *** cameras ***

# where they look at, as 警政署 writes it: the way the cars go, deg. BOTH_WAYS more for both ways along it (南北雙向),
# BOTH_WAYS_UNKNOWN for 雙向 alone
BOTH_WAYS = 1000
BOTH_WAYS_UNKNOWN = -1
HEADINGS = {"北": 0, "東北": 45, "東": 90, "東南": 135, "南": 180, "西南": 225, "西": 270, "西北": 315}
_COMPASS = "東北|東南|西北|西南|東|西|南|北"
_WHOLE = r"(?=$|方向|[向下上行側,、/()]|車道|[及與和]往?[東西南北])"  # after it: 往南, 往南方向, 往南及往北. Not a place's name: 往南崁
_NUMERALS = "一二三四五六七八九十"
_ROUTE_IN_ADDRESS = re.compile(rf"台\s*(\d{{1,2}}|[{_NUMERALS}]{{1,3}})\s*([{SUFFIXES}]?)\s*線")
_EXPRESSWAY_IN_ADDRESS = re.compile(r"中彰快速道路|快速道路(\d{2})線")  # 台74 has a name as well
_FREEWAY_IN_ADDRESS = re.compile(rf"國道\s*(\d{{1,2}}|[{_NUMERALS}]{{1,3}})\s*(甲?)")
OFF_THE_ROAD = re.compile(r"匝道|高架下|下方|橋下|橋墩|平面|側車道")  # under a 快速公路 or on its ramp: not its limit
# the ends of a stretch, in the ways they're written: 1.6K至5.4K, 21.4K主線至23.2K, 68k+600m至56k+600m, 82.2公里至84.3公里, 177至168.1公里,
# 429.5-433K, 110k+960m至蘇澳鎮台9線108k+224m
_STRETCH_KM = r"(\d+(?:\.\d+)?)(?:([Kk]|公里)(?:\+(\d{1,3})[Mm]?)?)?"
_STRETCH_IN_ADDRESS = re.compile(rf"(?<![\d.+Kk]){_STRETCH_KM}(?:處|主線)?(?:至|到|~|-)(?:[^,;/()]{{0,8}}?線)??{_STRETCH_KM}")
_KILOMETRE_IN_ADDRESS = re.compile(r"(\d+(?:\.\d+)?)公里")  # 國道's: 國道一號北向172.8公里
FREEWAY_CAMERA_OFFSET = 150.  # m from 國道's line, of a road with ramps and side roads: further it isn't there
FREEWAY_CAMERA_ALONG = 1000.  # m between its place and its address' kilometre: the ones on their road have less, but two
# 區間測速: the limit is for the average speed over a stretch. At the end of its cameras' address
SECTION_MARK = "(區間測速)"
CAMERAS_FORM = 7  # what cameras() makes of the file: a newer one goes before an older one's of a newer file (newest_data)


def together(headings: set[int]) -> int:
  """of the ways that are said, each of cars that come one way: 南下、北上"""
  if len(headings) == 1:
    return min(headings)
  low, high = min(headings), max(headings)
  return BOTH_WAYS + low if len(headings) == 2 and high - low == 180 else BOTH_WAYS_UNKNOWN


def camera_heading(text: str) -> int | None:
  """the heading of its cars, None if it doesn't say"""
  text = halfwidth(text).replace(" ", "")
  if re.search(r"\d", text):  # 南向50北向60: more than one limit
    return None
  if re.search(r"南北雙|南北向|北南向|南北多", text):
    return BOTH_WAYS
  if re.search(r"東西雙|東西向|西東向|東西多", text):
    return BOTH_WAYS + 90
  if re.search(r"雙向|多向", text):
    return BOTH_WAYS_UNKNOWN
  if len(ways := {HEADINGS[way] for way in re.findall(r"[東西南北][往向至]([東西南北])", text)}) > 1:  # 北向南、南向北: each of them
    return together(ways)
  text = re.sub(rf"(?<![東西南北])往({_COMPASS})[及與和、往]往?({_COMPASS}){_WHOLE}", r"往\1、往\2", text)
  # 東行、往西 is both: all that's said in either of these
  for pattern in (rf"(?:{_COMPASS})(?:往|向|至)({_COMPASS}){_WHOLE}", rf"往({_COMPASS}){_WHOLE}|({_COMPASS})(?:向|下|上|行{_WHOLE})"):
    if said := {HEADINGS["".join(way)] for way in re.findall(pattern, text)}:
      return together(said)
  return None


def limits_by_heading(text: str) -> list[tuple[int, int]]:
  """(heading, limit) of a camera with a limit for each way, 南向60北向70; none if it isn't all of what it says"""
  found = re.findall(rf"({_COMPASS})向(\d+)", text)
  out = {HEADINGS[way]: limit_in(limit) for way, limit in found}
  whole = "".join(f"{way}向{limit}" for way, limit in found) == text
  return list(out.items()) if whole and len(out) == len(found) and all(out.values()) else []


def address_heading(address: str) -> int | None:
  """the one way an address (halfwidth, without spaces) says in brackets, 金門大橋5K至0.5K(西向), or two at one place: (往北)(往南), (往北)、(往南)"""
  found = {camera_heading(part) for part in re.findall(r"\(([^()]*)\)", address)} - {None}
  if len(found) == 1:
    return found.pop()
  each = [camera_heading(part) for pair in re.findall(r"\(([^()]*)\)[、,及與和]?\(([^()]*)\)", address) for part in pair]
  ways = {way for way in each if way is not None and 0 <= way < BOTH_WAYS}
  return together(ways) if ways == found and ways else None


def road_number(text: str) -> int:
  """of a road, as 警政署 writes it: 台64線, 台三線, 國道十號"""
  if text.isdigit():
    return int(text)
  tens, ten, ones = text.rpartition("十")
  return (10 * (_NUMERALS.index(tens) + 1 if tens else 1) if ten else 0) + (_NUMERALS.index(ones) + 1 if ones else 0)


def road_in(address: str) -> str:
  """the numbered road an address (halfwidth, without spaces) names first, 台64 or 國1; "" for none"""
  if "國道" in address:
    m = _FREEWAY_IN_ADDRESS.search(address)
    return f"國{road_number(m[1])}{m[2]}" if m else ""
  m = _ROUTE_IN_ADDRESS.search(address)
  if m:
    return f"台{road_number(m[1])}{m[2]}"
  m = _EXPRESSWAY_IN_ADDRESS.search(address)
  return f"台{m[1] or 74}" if m else ""


def stretches(address: str) -> list[tuple[int, int]]:
  """the stretches (區間測速) an address (halfwidth, without spaces) has the kilometres of, m, each from the end written first"""
  out = []
  for a, unit_a, more_a, b, unit_b, more_b in _STRETCH_IN_ADDRESS.findall(address):
    if unit_a or unit_b:  # else other numbers: 中正路1-3號
      out.append((round(float(a) * 1000) + int(more_a or 0), round(float(b) * 1000) + int(more_b or 0)))
  return out


def from_dms(value: float) -> float | None:
  """degrees of 25.02599 that means 25°02'59.9", None if it can't"""
  degrees, rest = divmod(round(value * 1e8), 10 ** 8)  # whole numbers: 0.29 is a little less than 29 minutes otherwise
  minutes, seconds = divmod(rest, 10 ** 6)
  return degrees + minutes / 60 + seconds / 1e4 / 3600 if minutes < 60 and seconds < 60 * 10 ** 4 else None


def freeway_place(address: str, route: str, heading: int, pos: tuple[float, float]) -> tuple[float, float]:
  """where a 國道's camera is: some are written km away from it (Dec 2026: 9 of 166). As degrees, minutes and seconds, if that's
  on the road about where its address says (all but two), or at its address' kilometre"""
  roads = network()
  name = route.removeprefix("國").replace("甲", "A")
  up = heading % BOTH_WAYS in (90, 180)
  sides = [side for (road, _), side in roads.sides.items() if road == name]  # the elevated 國道1號 is less far from it than that
  if not sides or min(side.locate(*pos)[1] for side in sides) <= FREEWAY_CAMERA_OFFSET:
    return pos
  m = _KILOMETRE_IN_ADDRESS.search(address)
  side = roads.sides.get((name + "H" if "高架" in address else name, up)) or roads.sides.get((name, up))
  if m is None or side is None or not side.low <= (at := float(m[1]) * 1000) <= side.high:
    return pos
  lat, lon = (from_dms(value) for value in pos)
  if lat is not None and lon is not None:
    along, off, _ = side.locate(lat, lon)
    if off <= FREEWAY_CAMERA_OFFSET and abs(along - at) <= FREEWAY_CAMERA_ALONG:
      return lat, lon
  return side.place(at)


def freeway_heading(address: str, route: str, heading: int, pos: tuple[float, float]) -> int:
  """the way the cars really go there: 國道一號北向33.2公里 is to the west"""
  roads = network()
  up = heading % BOTH_WAYS in (90, 180)
  name = route.removeprefix("國").replace("甲", "A")
  side = roads.sides.get((name + "H" if "高架" in address else name, up)) or roads.sides.get((name, up))
  if side is None:
    return heading
  _, off, going_up = side.locate(*pos)
  if off > FREEWAY_CAMERA_OFFSET:
    return heading
  real = round(going_up if up else going_up + 180.) % 360
  return BOTH_WAYS + real % 180 if heading >= BOTH_WAYS else real


def freeway_cameras(group: dict) -> int:
  """國道's of the cameras: all in more, which count isn't of"""
  return sum(camera[4].startswith("國") for camera in group.get("more", []))


def camera_place(address: str, pos: tuple[float, float]) -> tuple[tuple[float, float], bool]:
  """where a camera is, and whether that's exactly: some are written at another place, up to 11 km away"""
  for places in (camera_places.CROSSINGS, camera_places.KILOMETRES, camera_places.CITY_LISTS, camera_places.STREETS):
    written, place = places.get(address, (None, None))
    if written is not None and place is not None and metres(written, pos) < 10.:
      return place, places is not camera_places.STREETS
  return pos, True


def by_place(found: dict, checked: dict) -> list[str]:
  """the addresses whose street has another name on the map, to warn of where they are whatever the street's called: those
  checked with OpenStreetMap's roads (the shipped data's), and the ones that weren't in the file then"""
  def places(cameras: dict) -> set[tuple]:
    return {(*row[:2], row[-1]) for group in ("list", "more") for row in cameras.get(group, ())}

  known, other_name = places(checked), set(checked.get("by_place", ()))
  return sorted({address for lat, lon, address in places(found) if address in other_name or (lat, lon, address) not in known})


def cameras(raw: bytes) -> dict:
  """測速執法設置點 (7320): [lat, lon, limit, heading (camera_heading), route ("" a street), from m, to m (0, 0 not a stretch), address].
  more: those that only warn (cameras.py): 國道's, whose limits have a table, a road's that don't say which way they look, and the
  other stretches of an address with two. by_place: by_place()'s. red_light: the addresses of those for 闖紅燈 too (雙向兼闖紅燈)"""
  out, more = [], []
  red_light = set()
  for row in read_csv(raw, ("Address", "Longitude", "Latitude", "direct", "limit")):
    pos, limit = position(row["Latitude"], row["Longitude"]), limit_in(row["limit"])
    direct = re.sub(rf"台\d{{1,2}}[{SUFFIXES}]?線?", "", halfwidth(row["direct"]).replace(" ", ""))  # 台15線南北雙向
    heading = camera_heading(direct)
    address = halfwidth(row["Address"]).replace(" ", "")
    if pos is None or not limit:
      continue
    if "闖紅燈" in direct:
      red_light.add(address)
    if heading is None:
      heading = address_heading(address)
    route = "" if OFF_THE_ROAD.search(address) else road_in(address)
    if "國道" in address:
      if route and heading is not None:
        lat, lon = freeway_place(address, route, heading, pos)
        more.append([round(lat * 1e6), round(lon * 1e6), limit, freeway_heading(address, route, heading, (lat, lon)), route, 0, 0, address])
      continue
    pos, exact = camera_place(address, pos)
    lat_lon = round(pos[0] * 1e6), round(pos[1] * 1e6)
    where = *lat_lon, limit
    if each := limits_by_heading(direct):
      out += [[*lat_lon, its_limit, way, route, 0, 0, address] for way, its_limit in each]
      continue
    if heading is None:
      # 往大溪方向: a street's limit is both ways' nearly always, a road's maybe not. Nor with other numbers in it
      warn_only = route or not exact or re.search(r"\d", direct) is not None
      (more if warn_only else out).append([*where, BOTH_WAYS_UNKNOWN, route, 0, 0, address])
      continue
    found = stretches(address) if route else []
    if (found or "區間" in direct or "區間" in address) and "區間測速" not in address:
      address += SECTION_MARK
    one_way = len({a < b for a, b in found}) > 1  # each its own way: its kilometres go up to the south and the east
    up = 90 if heading % BOTH_WAYS in (90, 270) else 180
    for i, (a, b) in enumerate(found or [(0, 0)]):
      way = (up if a < b else up + 180) % 360 if one_way else heading
      (more if i or not exact else out).append([*where, way, route, *sorted((a, b)), address])
  found = {"list": sorted(out), "more": sorted(more), "count": len(out), "form": CAMERAS_FORM, "red_light": sorted(red_light)}
  found["by_place"] = by_place(found, (read_data(SHIPPED_PATH) or {}).get("cameras", {}))
  check_counts(cameras=len(out), freeway_cameras=freeway_cameras(found))
  return found


# *** 臺北市 ***

def taipei_streets(text: str) -> list[str]:
  """the streets a 路段 names whole (with their 段), as OSM names them; none for part of one (its ends, its curves)"""
  text = halfwidth(text).replace(" ", "")
  text = re.sub(r"\((?:以上[^()]*|直線段|高架段)\)", "", text).removeprefix("含")  # whole streets' kind, or other name
  out: list[str] = []
  street = ""
  for part in filter(None, re.split(r"[、,，]", text)):
    part = part.replace("平面道路", "")
    if m := re.fullmatch(rf"(.*?)([{_NUMERALS}])段?至([{_NUMERALS}])段", part):
      street = m[1] or street
      first, last = _NUMERALS.index(m[2]), _NUMERALS.index(m[3])
      out += [f"{street}{n}段" for n in _NUMERALS[first:last + 1]]
    elif m := re.fullmatch(rf"(.*?)([{_NUMERALS}])(?:段)?", part):  # 承德路五、六、七段
      street = m[1] or street
      out.append(f"{street}{m[2]}段")
    elif re.fullmatch(r".{1,12}(?:路|街|大道|道路|高架)", part):
      street = part
      out.append(part)
    else:
      return []
  return out if all(len(s) > 2 for s in out) else []


def taipei(raw: bytes) -> dict:
  """臺北市市區道路行車速限別於法定速限(50公里)之道路及路段 (121671). A street with more than one limit is none here"""
  limits: dict[str, set[int]] = {}
  for row in read_csv(raw, ("路段", "速限")):
    numbers = {int(n) for n in re.findall(r"\d{2,3}", halfwidth(row["速限"]))}
    for street in taipei_streets(row["路段"]):
      limits.setdefault(street, set()).update(numbers)
  streets = {street: min(found) for street, found in sorted(limits.items()) if len(found) == 1 and min(found) in LIMITS}
  check_counts(streets=len(streets))
  return {"streets": streets, "count": len(streets)}
