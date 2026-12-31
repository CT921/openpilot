"""
TOP: the speed limit where the car is, and the one ahead, from tw_limits' data. mapd tells the road (its OSM way: number,
class, name), the data where on it the car is and what its signs say.
"""
import bisect
import collections
import functools
import math
import os
import re
import threading
import zlib
from dataclasses import astuple, dataclass, replace
from typing import Any, NamedTuple, TypeVar

import numpy as np

from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd.freeway_traffic.roads import network, road_of
from openpilot.top.mapd.tw_limits import SHIPPED_PATH, installed_path, newest_data, read_data
from openpilot.top.mapd.tw_limits.build import BOTH_WAYS, SECTION_MARK, halfwidth, road_in
from openpilot.top.mapd.tw_limits.cameras import ALERT_MAX, Found, Spot
from openpilot.top.mapd.tw_limits.check import M_PER_DEG, SUFFIXES, in_taiwan, is_expressway
from openpilot.top.mapd.tw_limits.enforcement import SPEED, crossings, rows_in, speed_cameras, ticket_kinds
from openpilot.top.mapd.tw_limits.mobile import MobilePlace, mobile_places

KPH = 1 / 3.6

# m from a road's line that's still on it: mapd says which road it is, and the line is straight between posts up to 500 m
# apart, on a mountain road's bends too
ROAD_MAX_OFFSET = 300.
LOOKAHEAD = 2000.  # m
OSM_LOOKAHEAD = 500.  # m mapd looks for OSM's next other limit (its MinWayDist): with none told there, OSM's here goes on so far
OSM_APART = 100.  # m past a sign OSM's limit may change for the same: its ways end at a crossing or a bridge, not at the sign
# m a sign counts for without another after it: a stretch with no sign for longer isn't one known (9 of 10 are within 2 km)
SIGN_REACH, SIGN_REACH_EXPRESSWAY = 5000., 10000.
# the road's kilometre goes on from the last one: another part of the road next to it (a mountain road's turns) isn't taken
JUMP_M = 60.
JUMP_WEIGHT = 0.3
TRACK_S = 5.  # s the last kilometre is worth that
# m driven the other way before the direction along the road changes: a bend's line isn't quite the road, nor its heading
TURN_BACK_M = 60.
# above this only on what's built for it: a street with an expressway's number is its side road
FAST_LIMIT = 70

# *** cameras ***
CAMERA_ROAD_OFFSET = 40.  # m from the road's line for a camera to be on it
CAMERA_LOWER_REACH = 1000.  # m each way the camera's limit is the road's, where a sign's is higher
CAMERA_HIGHER_REACH = 300.  # and where a sign's is lower
CAMERA_MAX_DIFFERENCE = 40  # km/h between them: one of the two is another road's
STRETCH_MATCH_M = 300.  # a stretch's ends (區間測速) are the road's kilometres if the camera is this close to one
STREET_CAMERA_AHEAD, STREET_CAMERA_BEHIND, STREET_CAMERA_OFFSET = 250., 50., 25.
# to warn of: further ahead than its limit is the street's, as wide as a street may bend until there; and those behind, to be passed
WARN_ROAD_OFFSET = 150.  # m from the road's line: straight between its posts, and a freeway's is its middle
WARN_STREET_AHEAD, WARN_STREET_WIDER = 800., 0.12
WARN_BEHIND = 300.
# those whose street has another name on the map (build.by_place), by where they are: on a road this close, going about their way.
# Their own street, where it's there by its name, may be further
PLACE_AHEAD, PLACE_OFFSET, PLACE_WIDER, PLACE_ANGLE = 500., 35., 0.06, 80.
NAMED_OFFSET = 100.
WARNED_WIDER = 40.  # m more aside for the camera that's warned of already: its place in the lists can be that far off its street
RAMP_AHEAD, RAMP_OFFSET = 400., 40.  # one of a 國道's ramp, for the cars on one
# what else is fined for (enforcement.py): at a crossing for the cars on both its streets, and on any other road straight through it,
# from closer. As far aside as the place may be off
TICKET_AHEAD, TICKET_OFFSET = 700., 45.
TICKET_NEAR, TICKET_NEAR_OFFSET = 200., 20.
TICKET_ANGLE = 60.  # deg, of the way it says
STREET_CAMERA_KEEP = 1000.  # m its limit stays, on the same street and while OSM's limit is still the one it corrected
LOST_MAX = 15_000.  # m along a road without a position: 雪山隧道 has 12.9 km
# its limits go on there only while the way the localizer reckons without the GPS is the road's (LostWay): over the last LOST_STRETCH m at most
# LOST_OFFSET off it. It drifts, and more the longer it takes: 5.6 % short and 2 deg off after 3.6 km of 國道5號's 彭山隧道 (00000041), 19 deg after
# 7.8 km and 12 min (00000071, the GPS taken out). So by how the way changes: the heading it's off by is learned over LOST_TURN m.
# An exit that leaves the road by less than 19 deg isn't told from that until it turns further, or the GPS is back: accepted, lower would take
# the limits from cars still on the road. Not in tunnels known by name: they have no exits (limit_on)
LOST_STRETCH, LOST_OFFSET, LOST_TURN = 300., 100., 1000.
LOST_STEP = 10.  # m
TUNNEL = "隧道"  # what the name of a tunnel's way ends in
# and with the GPS back, m more than the car was off the road's line (straight between its posts: 200 m on a mountain road's bends) and a share
# of the way: the localizer isn't where the car is at once
LOST_BACK_OFFSET, LOST_BACK_SHARE = 100., 0.1
# with a position, but on no road mapd knows: between tall buildings the GPS is 20 to 40 m aside, and says it's 2 m off (0000005b, 羅斯福路:
# 26 s without a limit). m along the road its limits go on for at most, m off its line, deg between the way the car goes and the line's, and
# the m and share of what's driven that the place along it may be off by
ASIDE_MAX, ASIDE_OFFSET, ASIDE_ANGLE = 500., 50., 30.
ASIDE_SLACK, ASIDE_SHARE = 30., 0.1
CELL = 0.005  # deg, 500 m at least
CELLS_AROUND = range(-2, 3)  # of the car's own: as far as WARN_STREET_AHEAD
# deg between the way a camera looks and the way the cars go, on the first street its address names, and on another: 中正路與中山路口
STREET_ANGLE, CROSSING_ANGLE = 60., 30.
# and to warn of, on the only street its address names: 往南 is said of a road to the west too, and may be either way of one
# straight across. On the street before another's corner, 水源快速道路同安街口: not one straight across, that's the other's
ONLY_STREET_ANGLE, CORNER_ANGLE = 100., 80.

# *** 臺北市 ***
# the city (lat, lon), a little inside its borders on the rivers: 新北市 has streets of the same names just over them
TAIPEI = ((25.125, 121.458), (25.112, 121.470), (25.100, 121.505), (25.075, 121.512), (25.055, 121.509), (25.035, 121.498), (25.022, 121.503),
          (25.022, 121.518), (25.012, 121.535), (24.995, 121.541), (24.985, 121.540), (24.963, 121.560), (24.963, 121.625), (25.020, 121.625),
          (25.035, 121.665), (25.080, 121.665), (25.115, 121.600), (25.210, 121.620), (25.210, 121.500), (25.150, 121.475))
TAIPEI_ALIASES = {"建國快速道路": "建國高架道路"}  # OSM's name: the table's
# its streets that are 省道 too, m along them. The table has all streets with another limit than 50, and these aren't in it (Dec 2026) but for
# 承德路五 to 七段, 大業路 and 大度路 (台2乙), that have more: a lower sign there is the bus lane's or the slow lane's, or was some works' in 2016, when
# most were listed. Few say so: 羅斯福路 had 40 for 4 km each way by two of the bus lanes' (20 others say 公車速限) and a slow lane's, and cars have 50
# there; the cameras on 中山北路, 中山南路, 中華路 and 和平西路 have 50 between signs of 40. 台2甲's part before (陽金公路 to 仰德大道) has 40 in the table
TAIPEI_LIMIT = 50
TAIPEI_ROADS = {"台1": (0, 1_400), "台1甲": (0, 3_550), "台2甲": (31_950, 36_510), "台2乙": (0, 10_950), "台3": (0, 3_500),
                "台5": (0, 10_750), "台9": (0, 7_400)}

_REF = re.compile(rf"(國道|國|台|省道)?(\d{{1,2}})([{SUFFIXES}]?)(?:號|線)*")
_CROSSING = re.compile(r"[與及、/]")
_SECTION = re.compile(r"[一二三四五六七八九十]+段$")
_COUNTIES = "基北桃竹苗中投彰雲嘉南高屏宜花東澎"
# 縣道 and 鄉道: 185線, 縣道203線, 145乙縣道, 市道182號, 縣141線; 屏75線, 雲2-1鄉道, 澎14號
_LOCAL_ROAD = re.compile(rf"""(?:縣道|市道)(?P<a>(?:1\d|20)\d[甲乙丙丁]?)|縣?(?<![\d.])(?P<b>(?:1\d|20)\d[甲乙丙丁]?)(?=線|縣|市道)|
                             (?P<c>[{_COUNTIES}]\d{{1,3}}(?:-\d{{1,2}})?)(?=線|鄉道|號道)|(?P<d>澎\d{{1,2}})(?=號)""", re.VERBOSE)
_LOCAL_REF = re.compile(rf"(?:縣道|市道|鄉道)?((?:1\d|20)\d[甲乙丙丁]?|[{_COUNTIES}]\d{{1,3}}(?:-\d{{1,2}})?)(?:線|號)?")
_EXPRESS = re.compile(r"(.{2,}?)(?:大道|[東西南北]?路)?(?:高架|快速)(?:道路|公路|道|橋)")  # 水源快速道路, 市民大道高架道路
_STREET_BEFORE = re.compile(r"[路街道線橋]")
_CORNER = re.compile(r"[路街道段].*[路街]口")
_KILOMETRE = re.compile(r"(\d{1,3}(?:\.\d+)?)(?:K|公里)")
_ELEVATED = re.compile(r"高架|快速|快官霧峰")  # 市民大道高架道路 isn't at the crossings under it
_ROADS_IN = re.compile(rf"台\d{{1,2}}[{SUFFIXES}]?(?=線)|(?<=國道)\d{{1,2}}")
_TWO_ROADS = re.compile(r"^([\u4e00-\u9fff]{2})(?=、[\u4e00-\u9fff]{2}路口)")  # 信二、義一路口: 信二路's


NONE_AHEAD = (0., math.inf)


@dataclass(frozen=True)
class Way:
  """where mapd has the car: its OSM way's number, class (mapdOut.highwayClass), name and limit (m/s, 0 for none). ahead: OSM's next
  other limit on the way there and the m to it, NONE_AHEAD for none in OSM_LOOKAHEAD, None if mapd can't tell"""
  ref: str = ""
  highway: str = "unknown"
  name: str = ""
  limit: float = 0.
  ahead: tuple[float, float] | None = None

  def limit_ahead(self, distance: float) -> float:
    """OSM's limit so many m ahead (m/s), 0 if it isn't known"""
    if self.ahead is None:
      return 0.
    limit, change = self.ahead
    if distance < change:
      return self.limit if distance <= OSM_LOOKAHEAD else 0.
    return limit if distance <= max(OSM_LOOKAHEAD, change + OSM_APART) else 0.  # it may be another one again further on


@dataclass(frozen=True)
class Limit:
  """m/s, 0 for none; ahead: the next other limit on this road and the metres to it. source: custom.LiveMapDataTOP's"""
  limit: float = 0.
  ahead: float = 0.
  ahead_distance: float = 0.
  source: str = "none"


NO_LIMIT = Limit()
NO_SPOT = Spot(0, 0)


def street(name: str) -> str:
  return halfwidth(name or "").replace(" ", "")


def in_taipei(lat: float, lon: float) -> bool:
  inside = False
  for (lat0, lon0), (lat1, lon1) in zip(TAIPEI, (*TAIPEI[1:], TAIPEI[0]), strict=True):
    if (lat0 > lat) != (lat1 > lat) and lon < lon0 + (lat - lat0) / (lat1 - lat0) * (lon1 - lon0):
      inside = not inside
  return inside


def refs(ref: str, highway: str) -> list[str]:
  """the roads of the data an OSM way's number may be: 國道 in OSM is "1" on a motorway, 省道 and 快速公路 "61" or "台61" on
  a trunk or primary one, more than one with ;. A plain number of another class is a 縣道's or none of these; one of an
  unknown class (maps from before mapd's classes) may be either"""
  out: list[str] = []
  if highway.endswith("Link"):
    return out  # a ramp, with the number of the road it's of: that one's limit isn't its
  for part in re.split(r"[;,/]", halfwidth(ref or "").replace(" ", "")):
    if (m := _REF.fullmatch(part)) is None:
      continue
    kind, digits, suffix = m.groups()
    road = f"{int(digits)}{suffix}"
    if kind in ("國", "國道") or (kind is None and highway == "motorway"):
      out.append("國1" if road == "1甲" else f"國{road}")  # the elevated 國道1號 is 1甲 in OSM
    elif kind is not None or highway in ("trunk", "primary"):
      out.append(f"台{road}")
    elif highway == "unknown":
      out += [f"國{road}", f"台{road}"]
  return out


def heading_difference(a: float, b: float) -> float:
  return abs((a - b + 180.) % 360. - 180.)


def faces(camera_heading: int, heading: float, most: float, either_way: bool = False) -> bool:
  """whether a camera (its build.camera_heading, not BOTH_WAYS_UNKNOWN) looks at cars going this way, most deg off"""
  off = heading_difference(camera_heading % BOTH_WAYS, heading)
  return (min(off, 180. - off) if either_way or camera_heading >= BOTH_WAYS else off) <= most


@dataclass(frozen=True)
class Street:
  """what a camera's address may call the street the car is on"""
  name: str  # without its 段
  numbers: frozenset[str]  # a 縣道's or 鄉道's: 185, 屏75
  express: re.Pattern | None  # an elevated or fast one's: addresses have 水源快道路 and 市民高架道

  def find(self, address: str) -> int:
    """where the address names it, -1 if it doesn't"""
    places = [address.find(self.name)] if len(self.name) >= 2 else []
    if self.numbers:
      places += [m.start() for m in _LOCAL_ROAD.finditer(address) if m[m.lastgroup or 0] in self.numbers]
    if self.express is not None and (m := self.express.search(address)):
      places.append(m.start())
    return min((place for place in places if place >= 0), default=-1)


@functools.lru_cache(maxsize=16)
def street_of(name: str, ref: str, highway: str) -> Street:
  name = _SECTION.sub("", street(name))
  parts = [] if highway.endswith("Link") else re.split(r"[;,/]", street(ref))
  numbers = frozenset(m[1] for part in parts if (m := _LOCAL_REF.fullmatch(part)))
  m = _EXPRESS.fullmatch(name)
  return Street(name, numbers, re.compile(rf"{re.escape(m[1])}(?:大道|[東西南北]?路)?(?:高架|快)") if m else None)


@dataclass
class Segment:
  """a limit's stretch one way along the road: s is the metres that way (m going up, -m going down)"""
  start: float
  end: float
  limit: int
  other: int
  source: str


class Road:
  def __init__(self, name: str, road: dict, reach: float, source: str):
    self.name = name
    starts, ends = [], []
    self.pieces: list[tuple[float, float]] = []
    for piece in road["line"]:
      starts += piece[:-1]
      ends += piece[1:]
      self.pieces.append((piece[0][0], piece[-1][0]))
    if reach == math.inf:
      self.pieces = [(self.pieces[0][0], self.pieces[-1][1])]  # a freeway has no gaps, its shapes may
    a, b = np.array(starts, dtype=float), np.array(ends, dtype=float)
    self.m0, self.dm = a[:, 0], b[:, 0] - a[:, 0]
    self.lat0, self.lon0 = a[:, 1] * 1e-6, a[:, 2] * 1e-6
    self.dlat, self.dlon = b[:, 1] * 1e-6 - self.lat0, b[:, 2] * 1e-6 - self.lon0
    self.segments = {up: self._segments(road["up" if up else "down"], up, reach, source) for up in (True, False)}
    self.starts = {up: [s.start for s in self.segments[up]] for up in (True, False)}
    self.spots: dict[bool, list[tuple[float, Spot]]] = {True: [], False: []}  # its cameras, to warn of

  def _segments(self, signs: list[list[int]], up: bool, reach: float, source: str) -> list[Segment]:
    """each sign's stretch: to the next one, not over a gap in the road's line"""
    signs = self._taipei_signs(signs, up)
    out = []
    way = 1 if up else -1
    for i, (m, limit, other) in enumerate(signs):
      start = way * m
      end = min(start + reach, way * signs[i + 1][0] if i + 1 < len(signs) else math.inf)
      for piece in self.pieces:
        low, high = sorted((way * piece[0], way * piece[1]))
        # a sign a few metres before the line starts, too; a freeway's range from its other end
        if limit and max(start, low) < min(end, high) and (reach == math.inf or start >= low - 50.):
          out.append(Segment(max(start, low), min(end, high), limit, other, source))
    return sorted(out, key=lambda s: s.start)

  def _taipei_signs(self, signs: list[list[int]], up: bool) -> list[list[int]]:
    """with 臺北市's limit for the lower ones on its streets; the sign's where OSM has that too"""
    if self.name not in TAIPEI_ROADS:
      return signs
    first, last = TAIPEI_ROADS[self.name]
    out = []
    for i, (m, limit, other) in enumerate(signs):
      if limit >= TAIPEI_LIMIT or not first <= m <= last or not in_taipei(*self.nearest_place(m)[:2]):
        out.append([m, limit, other])
        continue
      out.append([m, TAIPEI_LIMIT, limit])
      if not up and first and (i + 1 == len(signs) or signs[i + 1][0] < first):
        out.append([first, limit, other])  # up 仰德大道 it's the road's
      # out of the city, over the river, on to the next sign: the road's too if that's as low (台3 on 華江橋: 40 and 40), and 50 where OSM has
      # that. Not if it's higher: 台1 on 忠孝橋 keeps 50 for 856 m past the city, between a 30 from the works of 2016 and a 50 (60 the other way)
      elif up and (i + 1 == len(signs) or (signs[i + 1][0] > last and signs[i + 1][1] <= limit)):
        out.append([last, limit, other or TAIPEI_LIMIT])
    return out

  def locate(self, lat: float, lon: float, last_m: float | None = None, moved: float = 0.) -> tuple[float, float, float]:
    """(m along the road, m from its line, the line's heading there going up, deg)"""
    kx, ky = M_PER_DEG * math.cos(math.radians(lat)), M_PER_DEG
    x0, y0, dx, dy = (self.lon0 - lon) * kx, (self.lat0 - lat) * ky, self.dlon * kx, self.dlat * ky
    t = np.clip(-(x0 * dx + y0 * dy) / np.maximum(dx * dx + dy * dy, 1e-6), 0., 1.)
    offset = np.hypot(x0 + t * dx, y0 + t * dy)
    m = self.m0 + t * self.dm
    cost = offset if last_m is None else offset + JUMP_WEIGHT * np.maximum(np.abs(m - last_m) - moved - JUMP_M, 0.)
    i = int(np.argmin(cost))
    return float(m[i]), float(offset[i]), math.degrees(math.atan2(dx[i], dy[i])) % 360.

  def nearest_place(self, m: float) -> tuple[float, float, float]:
    """(lat, lon, the line's heading there going up, deg) at the metre nearest to m: its line has gaps, a freeway's too, and ends"""
    i = int(np.argmin(np.maximum(np.maximum(self.m0 - m, m - self.m0 - self.dm), 0.)))
    t = min(max((m - self.m0[i]) / max(self.dm[i], 1e-6), 0.), 1.)
    heading = math.degrees(math.atan2(self.dlon[i] * math.cos(math.radians(self.lat0[i])), self.dlat[i])) % 360.
    return float(self.lat0[i] + t * self.dlat[i]), float(self.lon0[i] + t * self.dlon[i]), heading

  def at(self, s: float, up: bool) -> tuple[Segment | None, int]:
    """the segment at s and the index of the first one after it"""
    i = bisect.bisect_right(self.starts[up], s)
    found = self.segments[up][i - 1] if i else None
    return (found if found is not None and s < found.end else None), i

  def put(self, up: bool, start: float, end: float, limit: int, source: str) -> None:
    """a camera's limit over the signs' between start and end"""
    out = []
    for s in self.segments[up]:
      if s.end <= start or s.start >= end:
        out.append(s)
        continue
      if s.start < start:
        out.append(Segment(s.start, start, s.limit, s.other, s.source))
      if s.end > end:
        out.append(Segment(end, s.end, s.limit, s.other, s.source))
    self.segments[up] = sorted([*out, Segment(start, end, limit, 0, source)], key=lambda s: s.start)
    self.starts[up] = [s.start for s in self.segments[up]]

  def on_stretch(self, lat: float, lon: float, stretches: list[tuple[int, int]]) -> bool:
    """whether a camera is at one of its address' stretches: their kilometres are this road's"""
    m, _, _ = self.locate(lat, lon)
    return any(first - STRETCH_MATCH_M <= m <= last + STRETCH_MATCH_M for first, last in stretches)

  def put_camera(self, lat: float, lon: float, limit: int, heading: int, stretch: tuple[int, int]) -> bool:
    """stretch: (0, 0) for none"""
    m, offset, line_heading = self.locate(lat, lon)
    if offset > CAMERA_ROAD_OFFSET:
      return False
    ways = (heading_difference(heading, line_heading) < 90.,) if 0 <= heading < BOTH_WAYS else (True, False)
    for up in ways:
      s = m if up else -m
      if stretch[1] > stretch[0]:
        start, end = sorted((stretch[0] if up else -stretch[0], stretch[1] if up else -stretch[1]))
        # a sign with a lower limit in the stretch isn't the road's (a ramp's), nor is it just before it if the one before that is
        # higher, or on to the next sign if that's higher again. If that's as low, or there's none, it is the road's before or after
        # the stretch: 60 went on for up to 1 km on 台2's 50, and began 40 m early
        before, after = self.at(start, up)[0], self.at(end, up)[0]
        if before is not None and before.limit < limit and start - before.start <= CAMERA_HIGHER_REACH:
          previous = self.at(before.start - 1., up)[0]
          if previous is not None and previous.limit > before.limit:
            start = before.start
        if after is not None and after.limit < limit and after.start >= start:
          following = self.at(after.end, up)[0]
          if following is not None and following.limit > after.limit:
            end = min(after.end, end + CAMERA_LOWER_REACH)
        self.put(up, start, end, limit, "camera")
        continue
      sign, _ = self.at(s, up)
      if sign is None:
        self.put(up, s - CAMERA_HIGHER_REACH, s + CAMERA_HIGHER_REACH, limit, "camera")
      elif limit != sign.limit and abs(limit - sign.limit) <= CAMERA_MAX_DIFFERENCE:
        reach = CAMERA_LOWER_REACH if limit < sign.limit else CAMERA_HIGHER_REACH
        self.put(up, max(sign.start, s - reach), min(sign.end, s + reach), limit, "camera")
    return True

  def put_spot(self, lat: float, lon: float, heading: int, stretch: tuple[int, int], spot: Spot, crossing: bool) -> bool:
    """a camera to warn of, whatever its limit: at its own place, or at the end of its stretch the car comes to first. False if
    it isn't this road's. crossing: its address names another street before this road, whose it may be"""
    m, offset, line_heading = self.locate(lat, lon)
    if offset > WARN_ROAD_OFFSET or (crossing and (heading < 0 or not faces(heading, line_heading, CROSSING_ANGLE, either_way=True))):
      return False
    self._add_spot(m, line_heading, heading, stretch, spot)
    return True

  def limit_at(self, lat: float, lon: float, heading: int) -> int:
    """the signs' there, km/h, the lower one of both ways; 0 if there's none"""
    m, offset, line_heading = self.locate(lat, lon)
    if offset > WARN_ROAD_OFFSET:
      return 0
    ways = (heading_difference(heading, line_heading) < 90.,) if 0 <= heading < BOTH_WAYS else (True, False)
    return min((found.limit for up in ways if (found := self.at(m if up else -m, up)[0]) is not None), default=0)

  def place(self, m: float) -> tuple[float, float] | None:
    """(lat, lon) of its metre"""
    on_it = np.flatnonzero((self.m0 <= m) & (m <= self.m0 + self.dm))
    if not len(on_it):
      return None
    i = on_it[0]
    t = (m - self.m0[i]) / max(self.dm[i], 1e-6)
    return float(self.lat0[i] + t * self.dlat[i]), float(self.lon0[i] + t * self.dlon[i])

  def put_spot_at(self, m: float, heading: int, spot: Spot, stretch: tuple[int, int] = (0, 0)) -> None:
    """one that's written away from the road, at its address' kilometre"""
    on_it = np.flatnonzero((self.m0 <= m) & (m <= self.m0 + self.dm))
    if len(on_it):
      i = on_it[0]
      line_heading = math.degrees(math.atan2(self.dlon[i] * math.cos(math.radians(self.lat0[i])), self.dlat[i])) % 360.
      self._add_spot(m, line_heading, heading, stretch, spot)

  def _add_spot(self, m: float, line_heading: float, heading: int, stretch: tuple[int, int], spot: Spot) -> None:
    for up in (heading_difference(heading, line_heading) < 90.,) if 0 <= heading < BOTH_WAYS else (True, False):
      s = m if up else -m
      length = 0.
      if stretch[1] > stretch[0]:
        s, length = stretch[0] if up else -stretch[1], stretch[1] - stretch[0]
      spot = replace(spot, id=spot.id + (0 if up else 1), length=length)
      if not any(abs(other - s) < 1. and (known.limit, known.section, known.length, known.kinds) == (spot.limit, spot.section, spot.length, spot.kinds)
                 for other, known in self.spots[up]):
        self.spots[up].append((s, spot))
        self.spots[up].sort(key=lambda found: found[0])

  def put_mobile(self, place: MobilePlace, spot: Spot) -> None:
    """where the police often put one: with the road's own limit there, if the list doesn't say"""
    if not np.any((self.m0 <= place.m) & (place.m <= self.m0 + self.dm)):
      return
    for up in place.ways:
      s = place.m if up else -place.m
      segment, _ = self.at(s, up)
      limit = spot.limit or (segment.limit if segment is not None else 0)
      bisect.insort(self.spots[up], (s, replace(spot, id=spot.id + (0 if up else 1), limit=limit)), key=lambda found: found[0])

  def spots_near(self, s: float, up: bool) -> list[Found]:
    return [Found(spot, at - s) for at, spot in self.spots[up] if -WARN_BEHIND - spot.length <= at - s <= ALERT_MAX]


def warn_angle(address: str) -> float:
  """deg between the way a place's camera is said to look and the cars' to warn of, on the first street its address names"""
  if any("巷" not in other for other in _CROSSING.split(address)[1:]):
    return STREET_ANGLE
  return CORNER_ANGLE if _CORNER.search(address) else ONLY_STREET_ANGLE


def is_elevated(way: Way) -> bool:
  """國道1號's elevated road (五楊高架)"""
  return road_of(way.ref, way.highway, way.name) == "1H"


class RoadPlace(NamedTuple):
  """on a numbered road: m along it the way the car goes (s: below 0 going down), and mapd's way there"""
  road: Road
  s: float
  up: bool
  way: Way
  off: float = 0.  # m the car was from the road's line there


class LostWay:
  """whether the way the car goes without the GPS is still the road's: metre by metre, not by where they'd have it"""
  def __init__(self, moved: float, place: tuple[float, float], road: tuple[float, float]):
    """moved: m driven; place, road: (lat, lon) as the localizer reckons, and that far along the road's line"""
    self.last = self.start = moved, place, road
    self.turned = 0.  # rad, clockwise, that the localizer's way is to be turned by to be the road's
    self.off: collections.deque[tuple[float, float, float]] = collections.deque()  # (moved, m east, m north) off the road's, each step's

  def on_road(self, moved: float, place: tuple[float, float], road: tuple[float, float]) -> bool:
    if moved <= self.last[0]:  # stopped: what it drifts then isn't driven
      self.start = self.start[0], (self.start[1][0] + place[0] - self.last[1][0], self.start[1][1] + place[1] - self.last[1][1]), self.start[2]
    self.last = moved, place, road
    step = moved - self.start[0]
    if step >= LOST_STEP:
      (east, north), (road_east, road_north) = _metres(self.start[1], place), _metres(self.start[2], road)
      sin, cos = math.sin(self.turned), math.cos(self.turned)
      east, north = east * cos + north * sin, north * cos - east * sin
      self.off.append((moved, east - road_east, north - road_north))
      self.turned += math.atan2(north * road_east - east * road_north, north * road_north + east * road_east) * min(step / LOST_TURN, 1.)
      self.start = self.last
      while moved - self.off[0][0] >= LOST_STRETCH:
        self.off.popleft()
    return math.hypot(sum(o[1] for o in self.off), sum(o[2] for o in self.off)) <= LOST_OFFSET


def _metres(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
  """(m east, m north) from a to b, (lat, lon) both"""
  return (b[1] - a[1]) * M_PER_DEG * math.cos(math.radians(a[0])), (b[0] - a[0]) * M_PER_DEG


class SpotIds:
  """each camera's, by what it is: the same after the data was read again, for what goes on over it (the one ahead, those passed, the
  stretch the car is in, what the voice told of). Even: the next one is its road's other way's"""
  def __init__(self):
    self._used = {0}

  def of(self, *what) -> int:
    n = zlib.crc32(repr(what).encode()) & 0x7FFFFFFE
    while n in self._used:
      n = (n + 2) & 0x7FFFFFFE
    self._used.add(n)
    return n


Placed = TypeVar("Placed", "Camera", "Ticket")


@dataclass(frozen=True)
class Camera:
  lat: float
  lon: float
  limit: int
  heading: int  # build.camera_heading's
  address: str
  spot: Spot = NO_SPOT
  route: str = ""  # its road's, one the data has no line of (國道 before the first update), or not there
  warn_only: bool = False
  angle: float = STREET_ANGLE  # to warn of it, on the street its address names first
  by_place: bool = False  # build.by_place's
  ramp: bool = False  # of a 國道's

  def looks_at(self, on: Street, heading: float, to_warn: bool = False) -> bool:
    """at a car on this street going this way: a crossing's camera names both its streets"""
    at = on.find(self.address)
    if at < 0:
      return False
    first = on.find(_CROSSING.split(self.address)[0]) >= 0
    if self.heading < 0:  # both ways, of the first street it names
      return first
    most = STREET_ANGLE if first else CROSSING_ANGLE
    if to_warn and first and _STREET_BEFORE.search(self.address[:at]) is None and "巷" not in on.name:
      most = self.angle
    return faces(self.heading, heading, most)


  def warns(self, on: Street, way: Way, heading: float, ahead: float, aside: float, warned: bool = False) -> bool:
    """whether a car on this way is to be warned of it. heading: the car's; ahead, aside: m to it. warned: it is already"""
    if not -WARN_BEHIND <= ahead <= WARN_STREET_AHEAD:
      return False
    wider = max(ahead, 0.)
    named = STREET_CAMERA_OFFSET + (WARNED_WIDER if warned else 0.)  # on its own street: not by its place alone, a street beside it
    if self.ramp:
      return way.highway.endswith("_link") and ahead <= RAMP_AHEAD and aside <= RAMP_OFFSET + WARN_STREET_WIDER * wider and \
        (self.heading < 0 or faces(self.heading, heading, PLACE_ANGLE))
    if self.route in refs(way.ref, way.highway) and (self.heading < 0 or faces(self.heading, heading, STREET_ANGLE)):
      return aside <= named + WARN_STREET_WIDER * wider
    if self.looks_at(on, heading, to_warn=True):
      return aside <= (NAMED_OFFSET if self.by_place else named) + WARN_STREET_WIDER * wider
    return self.by_place and ahead <= PLACE_AHEAD and aside <= PLACE_OFFSET + PLACE_WIDER * wider and \
           not way.highway.startswith("motorway") and (self.heading < 0 or faces(self.heading, heading, PLACE_ANGLE))


@dataclass(frozen=True)
class Ticket:
  """a place where something else than the speed is fined for, that isn't on a numbered road's line"""
  lat: float
  lon: float
  heading: int
  address: str
  spot: Spot
  roads: frozenset[str]  # the numbered ones its address names
  ramp: bool = False
  angle: float = TICKET_ANGLE  # on the streets its address names: of an only one, whose way it says may be across it

  def warns(self, on: Street, way: Way, heading: float, ahead: float, aside: float) -> bool:
    named = on.find(self.address) >= 0
    if not -WARN_BEHIND <= ahead <= TICKET_AHEAD or (self.heading >= 0 and not faces(self.heading, heading, self.angle if named else TICKET_ANGLE)):
      return False
    wider = WARN_STREET_WIDER * max(ahead, 0.)
    if self.ramp:
      return way.highway.endswith("_link") and ahead <= RAMP_AHEAD and aside <= RAMP_OFFSET + wider
    if named or not self.roads.isdisjoint(refs(way.ref, way.highway)):
      return aside <= TICKET_OFFSET + wider
    offset = TICKET_NEAR_OFFSET if _STREET_BEFORE.search(self.address) else TICKET_OFFSET  # 高鐵站8號出口 names no street: any beside it
    return ahead <= TICKET_NEAR and aside <= offset + wider and not way.highway.startswith(("motorway", "trunk_link")) and \
      _ELEVATED.search(way.name) is None


class TwLimits:
  """the limits of the newest data there is; read again when it's updated"""
  def __init__(self):
    self.built = ""
    self.roads: dict[str, Road] = {}
    self.cells: dict[tuple[int, int], list[Camera]] = {}
    self.tickets: dict[tuple[int, int], list[Ticket]] = {}
    self.places: dict[int, int] = {}  # the place of each of the tickets, by its id: of one alone it's that
    self.streets: dict[str, int] = {}
    self.has_cameras = False
    self._files: tuple | None = None
    self._reading: tuple[threading.Thread, TwLimits] | None = None
    self.reset()

  def reset(self) -> None:
    """where the car was on a road is no longer so: another drive, or the position lost a while"""
    self.road: Road | None = None
    self.m = 0.
    self.up_m = 0.  # m driven up along the road (down below 0), to TURN_BACK_M
    self.seen_at = -math.inf
    self.camera: tuple[Camera, Street, float] | None = None  # the street camera passed or ahead, its street, OSM's limit there
    self.camera_m = 0.  # m since it was seen last
    self.here: RoadPlace | None = None  # the car's now
    self.lost_way: tuple[RoadPlace, LostWay] | None = None  # from it without the GPS

  def refresh(self) -> None:
    """the data, when its files changed. Once a second or so. Reading it takes most of a second on the device: with some there already,
    in a thread, that data used until the new one is read"""
    if self._reading is not None:
      thread, new = self._reading
      if thread.is_alive():
        return
      self._reading = None
      self._take(new)

    def stamp(path: str):
      try:
        return os.stat(path).st_mtime_ns
      except OSError:
        return None
    files = (stamp(installed_path()), stamp(SHIPPED_PATH))
    if files == self._files:
      return
    self._files = files
    if self.has_cameras:
      new = TwLimits()
      new.places = self.places
      self._reading = threading.Thread(target=new.read, daemon=True), new
      self._reading[0].start()
    else:
      self.read()

  def _take(self, new: "TwLimits") -> None:
    """another one's data, where the car is as it was"""
    self.roads, self.cells, self.tickets, self.places, self.streets, self.has_cameras, self.built = \
      new.roads, new.cells, new.tickets, new.places, new.streets, new.has_cameras, new.built
    if self.road is not None:
      self.road = self.roads.get(self.road.name)
    self.here = self.current(self.here)

  def current(self, place: RoadPlace | None) -> RoadPlace | None:
    """the place in the data there is now, None if its road is gone from it"""
    road = self.roads.get(place.road.name) if place is not None else None
    return place._replace(road=road) if place is not None and road is not None else None

  def read(self) -> None:
    for read in (newest_data, lambda: read_data(SHIPPED_PATH), dict):  # the one that comes with this branch rather than none
      try:
        self.load(read() or {})
        return
      except Exception:  # whatever is wrong with it: there are the others
        cloudlog.exception("tw_limits: data that can't be used")

  def load(self, data: dict) -> None:
    self.reset()
    roads = {}
    for name, road in data.get("provincial", {}).get("routes", {}).items():
      roads[name] = Road(name, road, SIGN_REACH_EXPRESSWAY if is_expressway(name) else SIGN_REACH, "sign")
    for name, road in data.get("freeway", {}).get("routes", {}).items():
      roads[name] = Road(name, road, math.inf, "freeway")
    cells: dict[tuple[int, int], list[Camera]] = {}
    cameras = data.get("cameras", {})
    # 國道's lines without its limits (none before the first update): where along it its cameras are, in 雪山隧道 without a position too
    named = {row[4] for row in (*cameras.get("list", ()), *cameras.get("more", ()))} | {row[5] for row in rows_in(data)}
    for (name, up), side in network().sides.items() if any(route.startswith("國") and route not in roads for route in named) else ():
      route = "國" + name.replace("A", "甲")
      if up and route in named and route not in roads:
        roads[route] = Road(route, {"line": [[[m, lat * 1e6, lon * 1e6] for m, lat, lon in side.line]], "up": [], "down": []}, math.inf, "freeway")
    by_place = set(cameras.get("by_place", []))
    ids = SpotIds()
    others = speed_cameras(data, lambda road, m: roads[road].place(m) if road in roads else None)
    by_place |= {row[7] for row in others.missing}
    groups = (False, cameras.get("list", [])), (True, cameras.get("more", [])), (True, others.missing)
    stretches: dict[str, list[tuple[int, int]]] = {}  # of an address: two rows have both
    for _, group in groups:
      for *_, first, last, address in group:
        if last > first:
          stretches.setdefault(address, []).append((first, last))
    for warn_only, group in groups:
      for lat, lon, limit, heading, route, first, last, address in group:
        if (lat, lon, limit, heading, route, first, last, address) in others.replaced:
          continue
        where = lat * 1e-6, lon * 1e-6
        lower = others.lower.get((lat, lon, limit, heading, address), limit)
        if not lower and route in roads:  # 臺東縣's list doesn't say what 台9戊's 區間測速 is of
          lower = roads[route].limit_at(*where, heading)
        ramp = "國道" in address and not route
        spot = Spot(ids.of(lat, lon, limit, heading, route, first, last, address), lower, SECTION_MARK[1:-1] in address,
                    0. if route else float(last - first), elevated="高架" in address if route == "國1" else None)
        road = roads.get(route)
        only_warns = warn_only or bool(route) or lower != limit  # its limit may be the road's, not this street's
        if road is not None:
          stretch = (first, last) if last > first and road.on_stretch(*where, stretches[address]) else (0, 0)
          crossing = bool(_CROSSING.search(address)) and road_in(_CROSSING.split(address)[0]) != route
          if (not warn_only or (stretch[1] and group is not others.missing)) and lower == limit:
            road.put_camera(*where, limit, heading, stretch)
          on_line = road.put_spot(*where, heading, stretch, spot, crossing)
          if on_line and address not in by_place:
            continue
          if crossing:
            route = ""  # the other street's
          elif not on_line and (m := _KILOMETRE.search(address)):
            road.put_spot_at(float(m[1]) * 1000., heading, spot)  # and where it's written, if that's the road's place now
        # a street's, or a road's that isn't on its line: 國道's before the first update has theirs
        named = _TWO_ROADS.sub(r"\1路", address)
        streets = re.sub(r"\([^()]*\)", "", named)
        placed = address in by_place
        angle = ONLY_STREET_ANGLE if placed else warn_angle(streets)
        camera = Camera(*where, limit, heading, named, spot, route, only_warns, angle, placed, ramp)
        cells.setdefault((math.floor(camera.lat / CELL), math.floor(camera.lon / CELL)), []).append(camera)
    for place in mobile_places(data):
      spot = Spot(ids.of(*astuple(place)), place.limit, mobile=True)
      if place.road:
        if place.road in roads:
          roads[place.road].put_mobile(place, spot)
      else:
        # the angle as a fixed one's on an only street: 往南 is said of a road to the west too
        camera = Camera(place.lat, place.lon, place.limit, place.heading, street(place.street), spot, warn_only=True, angle=ONLY_STREET_ANGLE)
        cells.setdefault((math.floor(camera.lat / CELL), math.floor(camera.lon / CELL)), []).append(camera)
    self.roads, self.cells = roads, cells
    self.tickets = self._load_tickets(data, ids)
    self.has_cameras = bool(cameras.get("list"))
    self.streets = {str(name): int(limit) for name, limit in data.get("taipei", {}).get("streets", {}).items()}
    self.built = str(data.get("built", ""))

  def _load_tickets(self, data: dict, ids: SpotIds) -> dict[tuple[int, int], list[Ticket]]:
    """on the numbered roads' lines, else in cells"""
    cells: dict[tuple[int, int], list[Ticket]] = {}
    cameras = data.get("cameras", {})
    red_light = set(cameras.get("red_light", ()))
    rows: list[list[Any]] = [[*row[:2], ticket_kinds(row[7], red_light), 0, *row[3:]] for row in (*cameras.get("list", ()), *cameras.get("more", ()))]
    rows = [row for row in (*rows, *rows_in(data)) if row[2] & ~SPEED]
    where = [(lat * 1e-6, lon * 1e-6) if lat else self.roads[route].place(first) if route in self.roads else None
             for lat, lon, _, _, _, route, first, *_ in rows]
    places = crossings([(*(pos or (0., 0.)), row[8] if pos is not None else str(i)) for i, (row, pos) in enumerate(zip(rows, where, strict=True))])
    tickets = [ids.of(lat, lon, kinds, *row) for lat, lon, kinds, _, *row in rows]
    of_place = [(n, place or -n) for n, place in zip(tickets, places, strict=True)]
    place_ids: dict[int, int] = {}  # what it had before the data was read again, whichever of its tickets comes first now; or its first one's
    used: set[int] = set()
    for n, place in of_place:
      if place not in place_ids and (before := self.places.get(n, 0)) and before not in used:
        place_ids[place] = before
        used.add(before)
    for n, place in of_place:
      place_ids.setdefault(place, n if n not in used else n + 1)  # a place that's two now: the other one's (the ids are even)
    self.places = {n: place_ids[place] for n, place in of_place}
    for (lat, lon, kinds, _, heading, route, first, last, address), n, (_, place) in zip(rows, tickets, of_place, strict=True):
      its_place = self.places[n] if place > 0 or self.places[n] != n else 0
      spot = Spot(n, 0, elevated="高架" in address if route == "國1" else None, kinds=kinds & ~SPEED, place=its_place)
      road = self.roads.get(route)
      crossing = _CROSSING.search(re.sub(r"\([^()]*\)", "", address)) is not None
      if road is not None and not crossing:
        stretch = (first, last) if last > first else (0, 0)
        if lat and road.put_spot(lat * 1e-6, lon * 1e-6, heading, stretch, spot, False):
          continue
        if first:
          road.put_spot_at(first, heading, spot, stretch)
          continue
      if not lat:
        if road is None or (pos := road.place(first)) is None:
          continue
        lat, lon = (round(value * 1e6) for value in pos)
      numbered = frozenset(m if m.startswith("台") else f"國{m}" for m in _ROADS_IN.findall(address))
      angle = warn_angle(re.sub(r"\([^()]*\)", "", _TWO_ROADS.sub(r"\1路", address)))
      ticket = Ticket(lat * 1e-6, lon * 1e-6, heading, street(address), spot, numbered, "國道" in address and not route, angle)
      cells.setdefault((math.floor(ticket.lat / CELL), math.floor(ticket.lon / CELL)), []).append(ticket)
    return cells

  # *** where the car is ***

  def update(self, now: float, lat: float, lon: float, heading: float, moved: float, way: Way) -> Limit:
    """heading: the way the car moves, deg from north. moved: m since the last update"""
    if not in_taiwan(lat, lon):
      return NO_LIMIT
    self.camera_m += moved
    self.here = None
    on_road = self._road_limit(now, lat, lon, heading, moved, way)
    if on_road.limit > 0.:
      self.camera = None
      return on_road
    limit = self._street_camera(lat, lon, heading, way) or self._taipei_street(lat, lon, way)
    # the road's next limit is the one ahead on a stretch without one
    return Limit(limit.limit, on_road.ahead, on_road.ahead_distance, limit.source) if limit is not None else on_road

  def _find_road(self, now: float, lat: float, lon: float, moved: float, way: Way) -> tuple[Road, float, float, float] | None:
    """(the road, m along it, its line's heading, m from it): the one the car was on, of two that share this one, or the nearest"""
    roads = [self.roads[name] for name in refs(way.ref, way.highway) if name in self.roads]
    if self.road in roads and now - self.seen_at <= TRACK_S:
      m, offset, line_heading = self.road.locate(lat, lon, self.m, moved)
      if offset <= ROAD_MAX_OFFSET:
        return self.road, m, line_heading, offset
    found = [(offset, m, line_heading, road) for road in roads for m, offset, line_heading in (road.locate(lat, lon),)]
    offset, m, line_heading, road = min(found, key=lambda f: f[0], default=(math.inf, 0., 0., None))
    return (road, m, line_heading, offset) if road is not None and offset <= ROAD_MAX_OFFSET else None

  def _road_limit(self, now: float, lat: float, lon: float, heading: float, moved: float, way: Way) -> Limit:
    found = self._find_road(now, lat, lon, moved, way)
    if found is None:
      return NO_LIMIT
    road, m, line_heading, off = found
    along = math.cos(math.radians(heading - line_heading))
    if road is not self.road or now - self.seen_at > TRACK_S:
      self.road, self.up_m = road, 0.
    self.m, self.seen_at = m, now
    if self.up_m == 0.:
      if abs(along) < 0.5:  # turning onto it: not known yet which way
        return NO_LIMIT
      self.up_m = math.copysign(TURN_BACK_M, along)
    before = self.up_m
    self.up_m = min(max(self.up_m + moved * along, -TURN_BACK_M), TURN_BACK_M)
    if self.up_m * before <= 0.:  # turned back
      self.up_m = math.copysign(TURN_BACK_M, -before)

    up = self.up_m > 0.
    s = m if up else -m
    self.here = RoadPlace(road, s, up, way, off)
    return self._limit_at(self.here)

  def _limit_at(self, place: RoadPlace) -> Limit:
    road, s, up, way, _ = place
    segment, following = road.at(s, up)
    limit, source = self._value(segment, way.limit), segment.source if segment is not None else "none"
    if limit > FAST_LIMIT and way.highway not in ("motorway", "trunk", "unknown"):
      return NO_LIMIT
    # a sign of two limits: the one it will be when the car's there, by OSM's there, and its first one where mapd can't tell yet. Always that on
    # an expressway: the other one is a ramp's there (all of 392), and the car would slow down for it if mapd thinks it leaves
    if is_expressway(road.name):
      way = replace(way, ahead=None)
    changes, taken = way.ahead[1] if way.ahead is not None else math.inf, 0.  # m to where OSM's limit is another; m it's been looked at up to
    for after in (*road.segments[up][following:], None):
      start = after.start - s if after is not None else math.inf
      if segment is not None and taken < changes < segment.end - s:  # on it, before the next sign
        value = self._value_ahead(segment, way.limit_ahead(changes))
        if value != limit:
          return Limit(limit * KPH, value * KPH, changes, source)
      if after is None or start > LOOKAHEAD or (segment is not None and after.start > segment.end + 1.):
        break  # too far, or a stretch without a limit between
      taken = max(start, 0.) + OSM_APART
      value = self._value_ahead(after, way.limit_ahead(taken))
      if value != limit:
        return Limit(limit * KPH, value * KPH, max(start, 0.1), source)
      segment = after
    return Limit(limit * KPH, source=source)

  @staticmethod
  def _value(segment: Segment | None, osm_limit: float) -> int:
    """the segment's limit; the other one it may be if OSM's there (m/s) is that, or nearer to it"""
    if segment is None:
      return 0
    osm = round(osm_limit / KPH)
    return segment.other if segment.other and osm and abs(osm - segment.other) < abs(osm - segment.limit) else segment.limit

  @classmethod
  def _value_ahead(cls, segment: Segment, osm_limit: float) -> int:
    """_value, to be told of and slowed down for before the car's there: a lower one only if OSM has the very same"""
    value = cls._value(segment, osm_limit)
    return value if value >= segment.limit or value == round(osm_limit / KPH) else segment.limit

  def _street_camera(self, lat: float, lon: float, heading: float, way: Way) -> Limit | None:
    """a camera's limit on its street: from STREET_CAMERA_AHEAD before it, and after it while nothing says it changed"""
    on = street_of(way.name, way.ref, way.highway)
    near = [(abs(ahead), camera) for camera, ahead, aside in self._cameras_around(lat, lon, heading)
            if not camera.warn_only and -STREET_CAMERA_BEHIND <= ahead <= STREET_CAMERA_AHEAD and aside <= STREET_CAMERA_OFFSET and
            camera.looks_at(on, heading)]
    if near:
      self.camera = (min(near, key=lambda n: n[0])[1], on, way.limit)
      self.camera_m = 0.
    if self.camera is None or self.camera[1:] != (on, way.limit) or self.camera_m > STREET_CAMERA_KEEP:
      self.camera = None
      return None
    return Limit(self.camera[0].limit * KPH, source="camera")

  def _cameras_around(self, lat: float, lon: float, heading: float) -> list[tuple[Camera, float, float]]:
    return self._around(self.cells, lat, lon, heading)

  @staticmethod
  def _around(cells: dict[tuple[int, int], list[Placed]], lat: float, lon: float, heading: float) -> list[tuple[Placed, float, float]]:
    """(a camera, m to it the way the car goes, m aside)"""
    row, column = math.floor(lat / CELL), math.floor(lon / CELL)
    kx = M_PER_DEG * math.cos(math.radians(lat))
    sin, cos = math.sin(math.radians(heading)), math.cos(math.radians(heading))
    out = []
    for camera in (c for i in CELLS_AROUND for j in CELLS_AROUND for c in cells.get((row + i, column + j), ())):
      x, y = (camera.lon - lon) * kx, (camera.lat - lat) * M_PER_DEG
      out.append((camera, x * sin + y * cos, abs(x * cos - y * sin)))
    return out

  def cameras(self, lat: float, lon: float, heading: float, way: Way, mobile: bool = True, warned: int = 0) -> list[Found]:
    """the cameras to warn of on the road the car is on, where the last update() had it: a numbered road's by its kilometres, a
    street's by its name or number in their address. mobile: with the places of mobile ones. warned: the id of the one warned of,
    which stays till it's passed while the car's on its street: WARN_STREET_WIDER has it narrower the closer it is (中興橋's, 36 m
    aside of the bridge, went 90 m before it)"""
    elevated = is_elevated(way)
    found = []
    if self.here is not None:
      road, s, up, *_ = self.here
      # as the limits: a street with an expressway's number is its side road
      found += [f for f in road.spots_near(s, up) if not f.spot.kinds and (f.spot.limit <= FAST_LIMIT or way.highway in ("motorway", "trunk", "unknown"))]
    on = street_of(way.name, way.ref, way.highway)
    found += [Found(camera.spot, ahead) for camera, ahead, aside in self._cameras_around(lat, lon, heading)
              if camera.warns(on, way, heading, ahead, aside, camera.spot.id == warned)]
    return [f for f in found if f.spot.elevated in (None, elevated) and (mobile or not f.spot.mobile)]

  def tickets_near(self, lat: float, lon: float, heading: float, way: Way) -> list[Found]:
    """as cameras(), what else is fined for"""
    elevated = is_elevated(way)
    found = [f for f in self.here.road.spots_near(self.here.s, self.here.up) if f.spot.kinds] if self.here is not None else []
    on = street_of(way.name, way.ref, way.highway)
    found += [Found(ticket.spot, ahead) for ticket, ahead, aside in self._around(self.tickets, lat, lon, heading)
              if ticket.warns(on, way, heading, ahead, aside)]
    return [f for f in found if f.spot.elevated in (None, elevated)]

  def go_on(self, moved: float) -> list[Found] | None:
    """what's on the numbered road the car was on at the last update(), m moved further since: without a position, in a tunnel. None if
    it wasn't on one, or too far"""
    if self.here is None or moved > LOST_MAX:
      return None
    road, s, up, way, _ = self.here
    return [f for f in road.spots_near(s + moved, up) if f.spot.elevated in (None, is_elevated(way))]

  def limit_on(self, moved: float, lat: float, lon: float, gps: bool = False) -> Limit | None:
    """its limits there, as go_on(), called all the way. lat, lon: where the localizer reckons the car is without the GPS: None too where
    that isn't on the road any more: no tunnel, that mapd has by its name, but a car park or a GPS that's gone. gps: it has one, just gone or
    just back: not by how it drifts, as it may jump to where the car is"""
    if self.here is None or moved > LOST_MAX:
      return None
    road, s, up, way, off = self.here
    on_road = road.nearest_place(s + moved if up else -s - moved)[:2]
    if gps:
      self.lost_way = None
      if math.hypot(*_metres(on_road, (lat, lon))) > off + LOST_BACK_OFFSET + LOST_BACK_SHARE * moved:
        return None
    elif way.name.endswith(TUNNEL):
      self.lost_way = None  # there's no way off it, and it may take an hour of a jam
    elif self.lost_way is None or self.lost_way[0] is not self.here:
      self.lost_way = self.here, LostWay(moved, (lat, lon), on_road)
    elif not self.lost_way[1].on_road(moved, (lat, lon), on_road):
      return None
    way = replace(way, ahead=None)
    if road.at(s + moved, up)[0] is not road.at(s, up)[0]:
      way = replace(way, limit=0.)  # OSM's, of where the position went: it chooses between a segment's two there only
    return self._limit_at(RoadPlace(road, s + moved, up, way))

  def limit_aside(self, place: RoadPlace, moved: float, lat: float, lon: float, heading: float) -> Limit | None:
    """the limits of the road the car was on at place, moved m ago, with a position now that mapd has no road at. None if that isn't where the
    car would be on it by now. Not on 國道 and expressways: the GPS is good there, and what mapd has no road at may be a new ramp"""
    road, s, up, way, _ = place
    if moved > ASIDE_MAX or road.name.startswith("國") or is_expressway(road.name):
      return None
    m, off, line_heading = road.locate(lat, lon, s if up else -s, moved)
    now = m if up else -m
    angle = abs((heading - line_heading + (0. if up else 180.) + 180.) % 360. - 180.)
    if off > ASIDE_OFFSET or angle > ASIDE_ANGLE or abs(now - s - moved) > ASIDE_SLACK + ASIDE_SHARE * moved:
      return None
    # OSM's limit is of where mapd had the car last: it chooses between a segment's two there only
    way = replace(way, ahead=None, limit=way.limit if road.at(now, up)[0] is road.at(s, up)[0] else 0.)
    return self._limit_at(RoadPlace(road, now, up, way, off))

  def lost_place(self, moved: float) -> tuple[float, float, float] | None:
    """(lat, lon, the way it goes, deg) there on the road's line, for the map. Not on a street, that has car parks"""
    if self.here is None or moved > LOST_MAX or not (self.here.way.highway in ("motorway", "trunk") or self.here.way.name.endswith(TUNNEL)):
      return None
    road, s, up, *_ = self.here
    lat, lon, heading = road.nearest_place(s + moved if up else -s - moved)
    return lat, lon, heading if up else (heading + 180.) % 360.

  def _taipei_street(self, lat: float, lon: float, way: Way) -> Limit | None:
    name = street(way.name)
    name = TAIPEI_ALIASES.get(name, name)
    limit = self.streets.get(name) or self.streets.get(_SECTION.sub("", name))  # 仰德大道: all its 段
    if not limit or not in_taipei(lat, lon):
      return None
    # the table has one limit for all of it: OSM's lower one is a part's (its end, a ramp)
    return Limit(min(limit * KPH, way.limit or math.inf), source="taipei")
