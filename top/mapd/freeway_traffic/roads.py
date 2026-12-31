"""
TOP: where on Taiwan's freeways the car is: the road, which way, and its kilometre (freeway.json.gz, build.py).
"""
import bisect
import functools
import gzip
import itertools
import json
import math
import os
import re
from dataclasses import dataclass

PATH = os.path.join(os.path.dirname(__file__), "freeway.json.gz")
VERSION = 1

M_PER_DEG = 111320.
ON_ROAD_M = 60.  # m from the road's line (its middle): six lanes, and the GPS's error
HEADING_DEG = 45.
# m driven without a position (a tunnel: 國道5號's 雪山 12.9 km), or s with one that isn't on the road (mapd on a ramp beside it),
# before the road isn't known any more
UNSEEN_M = 16000.
OFF_ROAD_S = 6.
GAP_M = 400.  # between a section and the next that are still one stretch

Point = tuple[float, float, float]  # m along the road, lat, lon


def metres(a, b) -> float:
  """between two (lat, lon)"""
  return math.hypot((a[1] - b[1]) * math.cos(math.radians(a[0])), a[0] - b[0]) * M_PER_DEG


def nearest(line: list[Point], place) -> tuple[float, float, float]:
  """(m along the line, m from it, the line's bearing there with m going up)"""
  best, at, east, north = math.inf, 0., 0., 1.
  k = math.cos(math.radians(place[0]))
  for (m0, lat0, lon0), (m1, lat1, lon1) in itertools.pairwise(line):
    dx, dy, x, y = (lon1 - lon0) * k, lat1 - lat0, (place[1] - lon0) * k, place[0] - lat0
    t = min(max((x * dx + y * dy) / max(dx * dx + dy * dy, 1e-18), 0.), 1.)
    off = (x - t * dx) ** 2 + (y - t * dy) ** 2
    if off < best:
      best, at, east, north = off, m0 + t * (m1 - m0), dx, dy
  return at, math.sqrt(best) * M_PER_DEG, math.degrees(math.atan2(east, north)) % 360.


def heading_difference(a: float, b: float) -> float:
  return abs((a - b + 180.) % 360. - 180.)


@dataclass(frozen=True)
class Section:
  """from one interchange to the next, low and high its ends' m (whichever way it's driven), start and end as it's driven"""
  id: str
  low: float
  high: float
  start: str
  end: str


@dataclass(frozen=True)
class Place:
  road: str  # "1", "1H" the elevated 國道1號, "2A" 國道2甲
  up: bool  # the kilometres go up: south, east
  m: float

  def distance(self, m: float) -> float:
    """m to there, below 0 behind"""
    return m - self.m if self.up else self.m - m


class Side:
  """a freeway one way"""
  def __init__(self, road: str, up: bool, line: list, sections: list):
    self.road, self.up = road, up
    self.line: list[Point] = [(float(m), lat * 1e-6, lon * 1e-6) for m, lat, lon in line]
    self.starts = [m for m, _, _ in self.line]
    self.sections = [Section(id_, float(low), float(high), start, end) for id_, low, high, start, end in sections]
    self.low, self.high = self.starts[0], self.starts[-1]

  def locate(self, lat: float, lon: float, around: float | None = None) -> tuple[float, float, float]:
    """nearest(), looked for close to where the car last was first (around, m)"""
    if around is not None:
      first = max(bisect.bisect(self.starts, around - 1500.) - 1, 0)
      last = bisect.bisect(self.starts, around + 1500.) + 1
      if len(near := self.line[first:last]) >= 2 and (found := nearest(near, (lat, lon)))[1] <= ON_ROAD_M:
        return found
    return nearest(self.line, (lat, lon))

  def place(self, m: float) -> tuple[float, float]:
    """(lat, lon) at m, of its ends past them"""
    i = min(max(bisect.bisect(self.starts, m), 1), len(self.line) - 1)
    (m0, lat0, lon0), (m1, lat1, lon1) = self.line[i - 1:i + 1]
    t = min(max((m - m0) / max(m1 - m0, 1e-6), 0.), 1.)
    return lat0 + t * (lat1 - lat0), lon0 + t * (lon1 - lon0)


class Network:
  def __init__(self, data: dict):
    if data.get("version") != VERSION:
      raise ValueError(f"version {data.get('version')}")
    self.sides = {(road, up): Side(road, up, side["line"], side["sections"])
                  for road, ways in data["roads"].items() for name, side in ways.items() for up in (name == "up",)}
    self.section_ids = {s.id for side in self.sides.values() for s in side.sections}

  def onward(self, road: str, up: bool) -> str | None:
    """the road it runs into at its end, with the same kilometres: the elevated 國道1號 back on 國道1號"""
    return "1" if road == "1H" and ("1", up) in self.sides else None

  def sections_ahead(self, place: Place) -> list[tuple[Section, float, float]]:
    """(the section, m to it (0 in it), m to its end), as they're driven"""
    side = self.sides[place.road, place.up]
    ahead = [(s, place.distance(s.low if place.up else s.high), place.distance(s.high if place.up else s.low)) for s in side.sections]
    if (onward := self.onward(place.road, place.up)) is not None:
      end = place.distance(side.high if place.up else side.low)
      ahead += [(s, max(near, end), far) for s, near, far in
                self.sections_ahead(Place(onward, place.up, place.m)) if far > end + GAP_M]
    return sorted(((s, max(near, 0.), far) for s, near, far in ahead if far > 0.), key=lambda a: a[1])

  def on_the_way(self, place: Place, road: str, up: bool, m: float) -> bool:
    """what's at m of road that way is where this car drives: its road, or the one it runs into, past where it does"""
    if up != place.up:
      return False
    if road == place.road:
      return True
    side = self.sides[place.road, place.up]
    return road == self.onward(place.road, place.up) and (m > side.high if up else m < side.low)


@functools.cache
def network() -> Network:
  with gzip.open(PATH) as f:
    return Network(json.load(f))


_REF = re.compile(r"(?:國道|國)?(\d+)(甲?)")


def road_of(ref: str, highway: str, name: str = "") -> str | None:
  """the freeway of the road mapd has the car on: in OSM a motorway, "1", the elevated 國道1號 "1甲". Not a ramp"""
  if highway != "motorway":
    return None
  roads = []
  for part in re.split(r"[;,/]", (ref or "").replace(" ", "")):
    if (m := _REF.fullmatch(part)) is not None:
      roads.append("1H" if (m[1], m[2]) == ("1", "甲") else m[1] + ("A" if m[2] else ""))
  if "1" in roads and "高架" in (name or ""):
    roads.insert(0, "1H")
  if "1H" in roads:
    return "1H"
  return roads[0] if roads else None


@dataclass(frozen=True)
class Position:
  lat: float
  lon: float
  heading: float | None  # deg, None when it isn't known (not moved yet)


class Locator:
  """the car's place on the freeways. Which road it is on is mapd's to say (the road under a viaduct isn't the freeway);
  the kilometre is the GPS's, or without it (a tunnel) from how far it drove"""
  def __init__(self, roads: Network):
    self.roads = roads
    self.place: Place | None = None
    self.unseen = 0.
    self.off_since: float | None = None

  def reset(self) -> None:
    self.place = None
    self.unseen = 0.
    self.off_since = None

  def _driven(self, moved: float) -> None:
    """on by what the car drove, not past the road's end"""
    assert self.place is not None
    side = self.roads.sides[self.place.road, self.place.up]
    m = self.place.m + (moved if self.place.up else -moved)
    if side.low <= m <= side.high:
      self.place = Place(self.place.road, self.place.up, m)
    elif (onward := self.roads.onward(self.place.road, self.place.up)) is not None:
      self.place = Place(onward, self.place.up, m)
    else:
      self.reset()

  def _found(self, road: str, position: Position) -> Place | None:
    best: tuple[float, Place] | None = None
    for up in (True, False):
      if (side := self.roads.sides.get((road, up))) is None:
        continue
      last = self.place if self.place is not None and (self.place.road, self.place.up) == (road, up) else None
      m, off, bearing = side.locate(position.lat, position.lon, last.m if last else None)
      if off > ON_ROAD_M:
        continue
      if position.heading is None:
        if last is None:
          continue  # which way isn't known yet
      elif heading_difference(position.heading, bearing if up else bearing + 180.) > HEADING_DEG:
        continue
      if best is None or off < best[0]:
        best = off, Place(road, up, m)
    return best[1] if best else None

  def update(self, now: float, position: Position | None, road_known: bool, road: str | None, moved: float) -> Place | None:
    """road: mapd's, road_of() (None: another road), if road_known. moved: m since the last update"""
    if position is None:
      if self.place is not None:
        self.unseen += moved
        self._driven(moved)
        if self.unseen > UNSEEN_M:
          self.reset()
      return self.place
    self.unseen = 0.
    looked_for = road if road_known else self.place.road if self.place is not None else None
    found = self._found(looked_for, position) if looked_for is not None else None
    if found is not None:
      self.place, self.off_since = found, None
    elif self.place is not None:
      self.off_since = now if self.off_since is None else self.off_since
      if now - self.off_since > OFF_ROAD_S:
        self.reset()
      else:
        self._driven(moved)
    return self.place
