"""
TOP: the speed limit where the car is, and the one ahead, from tw_limits' data. mapd tells the road (its OSM way: number,
class, name), the data where on it the car is and what its signs say.
"""
import bisect
import math
import os
import re
from dataclasses import dataclass

import numpy as np

from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd.tw_limits import SHIPPED_PATH, installed_path, newest_data
from openpilot.top.mapd.tw_limits.build import BOTH_WAYS, halfwidth
from openpilot.top.mapd.tw_limits.check import M_PER_DEG, SUFFIXES, in_taiwan, is_expressway

KPH = 1 / 3.6

# m from a road's line that's still on it: mapd says which road it is, and the line is straight between posts up to 500 m
# apart, on a mountain road's bends too
ROAD_MAX_OFFSET = 300.
LOOKAHEAD = 2000.  # m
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
STREET_CAMERA_KEEP = 1000.  # m its limit stays, on the same street and while OSM's limit is still the one it corrected
CELL = 0.005  # deg

# *** 臺北市 ***
# the city (lat, lon), a little inside its borders on the rivers: 新北市 has streets of the same names just over them
TAIPEI = ((25.125, 121.458), (25.112, 121.470), (25.100, 121.505), (25.075, 121.512), (25.055, 121.509), (25.035, 121.498), (25.022, 121.503),
          (25.022, 121.518), (25.012, 121.535), (24.995, 121.541), (24.985, 121.540), (24.963, 121.560), (24.963, 121.625), (25.020, 121.625),
          (25.035, 121.665), (25.080, 121.665), (25.115, 121.600), (25.210, 121.620), (25.210, 121.500), (25.150, 121.475))
TAIPEI_ALIASES = {"建國快速道路": "建國高架道路"}  # OSM's name: the table's

_REF = re.compile(rf"(國道|國|台|省道)?(\d{{1,2}})([{SUFFIXES}]?)(?:號|線)*")
_SECTION = re.compile(r"[一二三四五六七八九十]+段$")


@dataclass(frozen=True)
class Way:
  """where mapd has the car: its OSM way's number, class (mapdOut.highwayClass), name and limit (m/s, 0 for none)"""
  ref: str = ""
  highway: str = "unknown"
  name: str = ""
  limit: float = 0.


@dataclass(frozen=True)
class Limit:
  """m/s, 0 for none; ahead: the next other limit on this road and the metres to it. source: custom.LiveMapDataTOP's"""
  limit: float = 0.
  ahead: float = 0.
  ahead_distance: float = 0.
  source: str = "none"


NO_LIMIT = Limit()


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

  def _segments(self, signs: list[list[int]], up: bool, reach: float, source: str) -> list[Segment]:
    """each sign's stretch: to the next one, not over a gap in the road's line"""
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

  def put_camera(self, lat: float, lon: float, limit: int, heading: int, stretch: tuple[int, int]) -> bool:
    m, offset, line_heading = self.locate(lat, lon)
    if offset > CAMERA_ROAD_OFFSET:
      return False
    ways = (heading_difference(heading, line_heading) < 90.,) if 0 <= heading < BOTH_WAYS else (True, False)
    for up in ways:
      s = m if up else -m
      if stretch[1] > stretch[0] and stretch[0] - STRETCH_MATCH_M <= m <= stretch[1] + STRETCH_MATCH_M:
        ends = sorted((stretch[0] if up else -stretch[0], stretch[1] if up else -stretch[1]))
        self.put(up, ends[0], ends[1], limit, "camera")
        continue
      sign, _ = self.at(s, up)
      if sign is None:
        self.put(up, s - CAMERA_HIGHER_REACH, s + CAMERA_HIGHER_REACH, limit, "camera")
      elif limit != sign.limit and abs(limit - sign.limit) <= CAMERA_MAX_DIFFERENCE:
        reach = CAMERA_LOWER_REACH if limit < sign.limit else CAMERA_HIGHER_REACH
        self.put(up, max(sign.start, s - reach), min(sign.end, s + reach), limit, "camera")
    return True


@dataclass(frozen=True)
class Camera:
  lat: float
  lon: float
  limit: int
  heading: int  # build.camera_heading's
  address: str

  def looks_at(self, name: str, heading: float) -> bool:
    """at a car on this street going this way: a crossing's camera names both its streets"""
    if name not in self.address:
      return False
    first = name in re.split(r"[與及、/]", self.address)[0]
    if self.heading < 0:  # both ways, of the first street it names
      return first
    off = heading_difference(self.heading % BOTH_WAYS, heading)
    return (min(off, 180. - off) if self.heading >= BOTH_WAYS else off) <= (60. if first else 30.)


class TwLimits:
  """the limits of the newest data there is; read again when it's updated"""
  def __init__(self):
    self.built = ""
    self.roads: dict[str, Road] = {}
    self.cells: dict[tuple[int, int], list[Camera]] = {}
    self.streets: dict[str, int] = {}
    self._files: tuple | None = None
    self.reset()

  def reset(self) -> None:
    """where the car was on a road is no longer so: another drive, or the position lost a while"""
    self.road: Road | None = None
    self.m = 0.
    self.up_m = 0.  # m driven up along the road (down below 0), to TURN_BACK_M
    self.seen_at = -math.inf
    self.camera: tuple[Camera, str, float] | None = None  # the street camera passed or ahead, its street, OSM's limit there
    self.camera_m = 0.  # m since it was seen last

  def refresh(self) -> None:
    """the data, when its files changed. Once a second or so: reading it takes a tenth of a second on the device"""
    def stamp(path: str):
      try:
        return os.stat(path).st_mtime_ns
      except OSError:
        return None
    files = (stamp(installed_path()), stamp(SHIPPED_PATH))
    if files == self._files:
      return
    self._files = files
    data = newest_data()
    try:
      self.load(data or {})
    except (LookupError, TypeError, ValueError, AttributeError):
      cloudlog.exception("tw_limits: data that can't be used")
      self.load({})

  def load(self, data: dict) -> None:
    self.reset()
    roads = {}
    for name, road in data.get("provincial", {}).get("routes", {}).items():
      roads[name] = Road(name, road, SIGN_REACH_EXPRESSWAY if is_expressway(name) else SIGN_REACH, "sign")
    for name, road in data.get("freeway", {}).get("routes", {}).items():
      roads[name] = Road(name, road, math.inf, "freeway")
    cells: dict[tuple[int, int], list[Camera]] = {}
    for lat, lon, limit, heading, route, first, last, address in data.get("cameras", {}).get("list", []):
      if route:
        if route in roads:
          roads[route].put_camera(lat * 1e-6, lon * 1e-6, limit, heading, (first, last))
      else:
        camera = Camera(lat * 1e-6, lon * 1e-6, limit, heading, address)
        cells.setdefault((math.floor(camera.lat / CELL), math.floor(camera.lon / CELL)), []).append(camera)
    self.roads, self.cells = roads, cells
    self.streets = {str(name): int(limit) for name, limit in data.get("taipei", {}).get("streets", {}).items()}
    self.built = str(data.get("built", ""))

  # *** where the car is ***

  def update(self, now: float, lat: float, lon: float, heading: float, moved: float, way: Way) -> Limit:
    """heading: the way the car moves, deg from north. moved: m since the last update"""
    if not in_taiwan(lat, lon):
      return NO_LIMIT
    self.camera_m += moved
    on_road = self._road_limit(now, lat, lon, heading, moved, way)
    if on_road.limit > 0.:
      self.camera = None
      return on_road
    limit = self._street_camera(lat, lon, heading, way) or self._taipei_street(lat, lon, way)
    # the road's next limit is the one ahead on a stretch without one
    return Limit(limit.limit, on_road.ahead, on_road.ahead_distance, limit.source) if limit is not None else on_road

  def _find_road(self, now: float, lat: float, lon: float, moved: float, way: Way) -> tuple[Road, float, float] | None:
    """(the road, m along it, its line's heading): the one the car was on, of two that share this one, or the nearest"""
    roads = [self.roads[name] for name in refs(way.ref, way.highway) if name in self.roads]
    if self.road in roads and now - self.seen_at <= TRACK_S:
      m, offset, line_heading = self.road.locate(lat, lon, self.m, moved)
      if offset <= ROAD_MAX_OFFSET:
        return self.road, m, line_heading
    found = [(offset, m, line_heading, road) for road in roads for m, offset, line_heading in (road.locate(lat, lon),)]
    offset, m, line_heading, road = min(found, key=lambda f: f[0], default=(math.inf, 0., 0., None))
    return (road, m, line_heading) if road is not None and offset <= ROAD_MAX_OFFSET else None

  def _road_limit(self, now: float, lat: float, lon: float, heading: float, moved: float, way: Way) -> Limit:
    found = self._find_road(now, lat, lon, moved, way)
    if found is None:
      return NO_LIMIT
    road, m, line_heading = found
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
    segment, following = road.at(s, up)
    limit, source = self._value(segment, way), segment.source if segment is not None else "none"
    if limit > FAST_LIMIT and way.highway not in ("motorway", "trunk", "unknown"):
      return NO_LIMIT
    end = segment.end if segment is not None else math.inf
    for after in road.segments[up][following:]:
      if after.start - s > LOOKAHEAD or after.start > end + 1.:
        break  # too far, or a stretch without a limit between
      if after.limit != limit:
        return Limit(limit * KPH, after.limit * KPH, max(after.start - s, 0.1), source)
      end = after.end
    return Limit(limit * KPH, source=source)

  @staticmethod
  def _value(segment: Segment | None, way: Way) -> int:
    """the segment's limit; the other one it may be if OSM's here is that, or nearer to it"""
    if segment is None:
      return 0
    osm = round(way.limit / KPH)
    return segment.other if segment.other and osm and abs(osm - segment.other) < abs(osm - segment.limit) else segment.limit

  def _street_camera(self, lat: float, lon: float, heading: float, way: Way) -> Limit | None:
    """a camera's limit on its street: from STREET_CAMERA_AHEAD before it, and after it while nothing says it changed"""
    name = _SECTION.sub("", street(way.name))
    if len(name) >= 2:
      row, column = math.floor(lat / CELL), math.floor(lon / CELL)
      kx = M_PER_DEG * math.cos(math.radians(lat))
      sin, cos = math.sin(math.radians(heading)), math.cos(math.radians(heading))
      near = []
      for camera in (c for i in (-1, 0, 1) for j in (-1, 0, 1) for c in self.cells.get((row + i, column + j), ())):
        x, y = (camera.lon - lon) * kx, (camera.lat - lat) * M_PER_DEG
        ahead, aside = x * sin + y * cos, abs(x * cos - y * sin)
        if -STREET_CAMERA_BEHIND <= ahead <= STREET_CAMERA_AHEAD and aside <= STREET_CAMERA_OFFSET and \
           camera.looks_at(name, heading):
          near.append((abs(ahead), camera))
      if near:
        self.camera = (min(near, key=lambda n: n[0])[1], name, way.limit)
        self.camera_m = 0.
    if self.camera is None or self.camera[1:] != (name, way.limit) or self.camera_m > STREET_CAMERA_KEEP:
      self.camera = None
      return None
    return Limit(self.camera[0].limit * KPH, source="camera")

  def _taipei_street(self, lat: float, lon: float, way: Way) -> Limit | None:
    name = street(way.name)
    name = TAIPEI_ALIASES.get(name, name)
    limit = self.streets.get(name) or self.streets.get(_SECTION.sub("", name))  # 仰德大道: all its 段
    if not limit or not in_taipei(lat, lon):
      return None
    # the table has one limit for all of it: OSM's lower one is a part's (its end, a ramp)
    return Limit(min(limit * KPH, way.limit or math.inf), source="taipei")
