"""TOP: the navigation map from mapd's offline maps (the country or state picked under Offline maps, kept in
<mapd root>/offline): their roads for mapsd's renderer, so navigation draws a map without comma prime, a Mapbox token,
an extra file or any network.

mapd (pfeiferj/mapd, MIT) keeps one Cap'n Proto message per 0.25-degree box, packed, at
offline/<min lat floored to 2 degrees>/<min lon floored to 2 degrees>/<minLat>_<minLon>_<maxLat>_<maxLon> (Go's %f),
with the ways overlapping the box and a margin (offline.capnp):

  struct Offline { minLat @0, minLon @1, maxLat @2, maxLon @3 :Float64; ways @4 :List(Way); overlap @5 :Float64; }
  struct Way { name @0, ref @1 :Text; maxSpeed @2, minLat @3, minLon @4, maxLat @5, maxLon @6 :Float64;
               nodes @7 :List(Coordinates); lanes @8 :UInt8; advisorySpeed @9 :Float64; hazard @10 :Text;
               oneWay @11 :Bool; maxSpeedForward @12, maxSpeedBackward @13 :Float64;
               id @14 :Int64; highwayClass @15 :HighwayClass; }  (the last two and more in mapd v2's boxes)
  struct Coordinates { latitude @0, longitude @1 :Float64; }

Its ways are OSM's motorway to residential roads and their links, with their names. mapd v2's boxes have the highway type;
v1's don't: there the style comes from the ref, the lanes and the speed limit. Nothing says which are bridges or tunnels.
Read here without a schema compiler, with the layouts the capnp compiler gives these structs (the offsets in mapd's
generated offline.capnp.go), from messages of any number of segments: mapd writes them with a MultiSegment arena, so with
far pointers."""
import math
import struct
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from openpilot.common.hardware.hw import Paths
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.navigation.renderer import mercator
from openpilot.selfdrive.navigation.vector_tile import Road

AREA_DEGREES = 0.25
GROUP_DEGREES = 2
AREA_CACHE = 4  # boxes kept read: a view at a box corner needs 4; a busy city's box is ~10 MB unpacked
# a box unpacked past it isn't one of mapd's (a zero run of 2 bytes unpacks to 2 KB: a broken file could ask for GBs), nor
# one packed past it. The boxes kept read take AREA_CACHE_BYTES at most (the last one read is always kept)
MAX_UNPACKED_BYTES = 128 << 20
MAX_FILE_BYTES = MAX_UNPACKED_BYTES
AREA_CACHE_BYTES = 256 << 20
MAX_SEGMENTS = 1 << 16

# offline.capnp's layouts: data words (Float64), byte / bit offsets, pointer indexes
OFFLINE_WAYS = 0  # pointer
WAY_MAX_SPEED, WAY_MIN_LAT, WAY_MIN_LON, WAY_MAX_LAT, WAY_MAX_LON = 0, 1, 2, 3, 4
WAY_LANES_WORD = 5  # lanes: UInt8 at byte 40 (word 5's low byte); in v2 its highway class: UInt16 at byte 42
WAY_CLASS_SHIFT = 16
WAY_NAME, WAY_REF, WAY_NODES = 0, 1, 2  # pointers
COORDINATE_WORDS = 2  # latitude, longitude

# offline.capnp's HighwayClass, as OSM's highway types: Protomaps' kind_detail, as in the other map sources' tiles
HIGHWAYS = ('', 'motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link', 'secondary', 'secondary_link', 'tertiary',
            'tertiary_link', 'unclassified', 'residential', 'living_street')
MINOR_ROADS = ('unclassified', 'residential', 'living_street')

# styles without it (renderer.road_style reads Protomaps' kind / kind_detail): roads with a ref or a high limit, wide roads, streets
MAJOR_SPEED = 70 / 3.6  # m/s
MEDIUM_SPEED = 50 / 3.6


# TOP: data words of mapd v2's Way: v1.12.0's 9, and its id (Int64) and highway class. Same schema id and file paths, so a
# v1 box reads in v2, but with every way's id 0: mapd v2 looks the next way up by id (MatchingWays skips its own id, all
# of them), mapdOut.wayId is 0 (roadKnown never), the highway class unknown
MAPD_V2_WAY_WORDS = 10


BOX_PREFIX_BYTES = 64 * 1024  # of a box read first to tell its format: the ways list's tag is near its start


def from_mapd_v1(data: bytes) -> bool | None:
  """whether a box is mapd v1's (its Way without id and highway class); None if it isn't a box with ways"""
  try:
    area = Area(data)
  except (ValueError, IndexError):
    return None
  return area.data_words < MAPD_V2_WAY_WORDS if len(area.min_lat) else None


def _ways_tag(message: 'Message') -> tuple[int, int] | None:
  """(the ways' count, their data words) from the ways list's tag alone, None without ways"""
  root = message.struct(0, 0)
  if root is None or root[3] <= OFFLINE_WAYS:
    return None
  found = message.target(root[0], root[1] + root[2] + OFFLINE_WAYS)
  if found is None:
    return None
  seg, start, p = found
  if p & 3 != 1 or (p >> 32) & 7 != 7:
    raise ValueError("not a list of structs")
  tag = message.word(seg, start)
  return (tag & 0xffffffff) >> 2, (tag >> 32) & 0xffff


def box_from_mapd_v1(path: Path) -> bool | None:
  """from_mapd_v1 for a box file: from its first BOX_PREFIX_BYTES when the ways list's tag is in them (a box's start,
  in the first segment), else the whole box; None if it isn't a box with ways"""
  with open(path, 'rb') as f:
    head = f.read(BOX_PREFIX_BYTES)
  whole = len(head) < BOX_PREFIX_BYTES
  try:
    ways = _ways_tag(Message(unpack(head, partial=not whole), partial=not whole))
    return ways[1] < MAPD_V2_WAY_WORDS if ways is not None and ways[0] else None
  except ValueError:
    if whole:
      return None
  if path.stat().st_size > MAX_FILE_BYTES:
    return None
  return from_mapd_v1(path.read_bytes())


def mapd_offline_root() -> Path:
  return Path(Paths.mapd_root()) / 'offline'


def mapd_maps_present(root: Path | None = None) -> bool:
  """mapd has maps (its offline folder has something in it, as mapd_manager.offline_maps)"""
  try:
    return any((root or mapd_offline_root()).iterdir())
  except OSError:
    return False


# *** Cap'n Proto ***

_RUNS = []  # per tag byte: (leading zero bytes, ((bytes that follow, zero bytes after them), ...), bytes that follow)
for _tag in range(256):
  _bits = [_tag >> b & 1 for b in range(8)]
  _lead = _bits.index(1) if 1 in _bits else 8
  _runs, _b = [], _lead
  while _b < 8:
    _count = 0
    while _b < 8 and _bits[_b]:
      _count, _b = _count + 1, _b + 1
    _zeros = 0
    while _b < 8 and not _bits[_b]:
      _zeros, _b = _zeros + 1, _b + 1
    _runs.append((_count, bytes(_zeros)))
  _RUNS.append((bytes(_lead), tuple(_runs), sum(_bits)))


def unpack(data: bytes, limit: int | None = None, partial: bool = False) -> bytes:
  """Cap'n Proto's packing undone. A tag byte says which bytes of the word follow; 0x00 is followed by a count of zero
  words more, 0xff by its word and a count of raw words copied as they are (most of mapd's data: coordinates). Past
  limit bytes unpacked (MAX_UNPACKED_BYTES), it isn't a message (ValueError). partial: data is the start of a packed
  message, unpacked as far as its whole words go"""
  limit = MAX_UNPACKED_BYTES if limit is None else limit
  out = bytearray()
  i, n = 0, len(data)
  table = _RUNS
  try:
    while i < n:
      tag = data[i]
      if tag == 0:
        out += bytes(8 * (data[i + 1] + 1))
        i += 2
        if len(out) > limit:
          raise ValueError("unpacked past the limit")
      elif tag == 0xff:
        count = data[i + 9]
        end = i + 10 + 8 * count
        if end > n:
          if partial:
            break
          raise ValueError("truncated packed data")
        out += data[i + 1:i + 9]
        out += data[i + 10:end]
        i = end
        if len(out) > limit:
          raise ValueError("unpacked past the limit")
      else:
        lead, runs, length = table[tag]
        if i + 1 + length > n:
          if partial:
            break
          raise ValueError("truncated packed data")
        out += lead
        j = i + 1
        for count, zeros in runs:
          out += data[j:j + count]
          out += zeros
          j += count
        i = j
        if len(out) > limit:
          raise ValueError("unpacked past the limit")
  except IndexError:
    if not partial:
      raise ValueError("truncated packed data") from None
  return bytes(out)  # whole words: each tag gives one or more


def _signed30(value: int) -> int:
  return value - (1 << 30) if value >= 1 << 29 else value


class Message:
  """An unpacked message's segments (as 64-bit words) and its pointers. partial: the start of one, its segments as far as
  they go (a word past them is out of the message)"""

  def __init__(self, data: bytes, partial: bool = False):
    if len(data) < 8:
      raise ValueError("no message")
    count = struct.unpack_from('<I', data, 0)[0] + 1
    if count > MAX_SEGMENTS or 4 + 4 * count > len(data):
      raise ValueError("bad segment table")
    sizes = struct.unpack_from(f'<{count}I', data, 4)
    offset = (4 + 4 * count + 7) // 8 * 8
    self.segments: list[np.ndarray] = []
    for size in sizes:
      if partial:
        size = min(size, max(len(data) - offset, 0) // 8)
      if offset + 8 * size > len(data):
        raise ValueError("truncated message")
      self.segments.append(np.frombuffer(data, dtype='<u8', count=size, offset=offset))
      offset += 8 * size

  def word(self, segment: int, index: int) -> int:
    if not 0 <= segment < len(self.segments) or not 0 <= index < len(self.segments[segment]):
      raise ValueError("pointer out of the message")
    return int(self.segments[segment][index])

  def text(self, segment: int, index: int) -> str:
    """'' for a null pointer"""
    found = self.target(segment, index)
    if found is None:
      return ''
    seg, start, p = found
    if p & 3 != 1 or (p >> 32) & 7 != 2:
      raise ValueError("not a text")
    size = p >> 35  # with its NUL
    if start < 0 or start + (size + 7) // 8 > len(self.segments[seg]):
      raise ValueError("text out of its segment")
    return self.segments[seg][start:start + (size + 7) // 8].tobytes()[:max(size - 1, 0)].decode('utf-8', errors='replace')

  def target(self, segment: int, index: int) -> tuple[int, int, int] | None:
    """What the pointer at a word points at: (its segment, its first word, the pointer word with its kind and size),
    None for a null pointer. Far pointers: a landing pad in another segment, the object's own pointer (one word), or
    a far pointer to the object and its tag (two words)."""
    p = self.word(segment, index)
    if p == 0:
      return None
    if p & 3 == 2:
      pad_segment, pad = p >> 32, (p >> 3) & 0x1fffffff
      if not p & 4:
        segment, index, p = pad_segment, pad, self.word(pad_segment, pad)
        if p & 3 == 2:
          raise ValueError("a landing pad that is far again")
        if p == 0:
          return None
      else:
        far, tag = self.word(pad_segment, pad), self.word(pad_segment, pad + 1)
        if far & 7 != 2:
          raise ValueError("bad double-far landing pad")
        return far >> 32, (far >> 3) & 0x1fffffff, tag
    return segment, index + 1 + _signed30((p & 0xffffffff) >> 2), p

  def struct(self, segment: int, index: int) -> tuple[int, int, int, int] | None:
    """A struct pointer's struct: (segment, first word, data words, pointer words)"""
    found = self.target(segment, index)
    if found is None:
      return None
    seg, start, p = found
    if p & 3 != 0:
      raise ValueError("not a struct")
    data_words, pointers = (p >> 32) & 0xffff, p >> 48
    if start < 0 or start + data_words + pointers > len(self.segments[seg]):
      raise ValueError("struct out of its segment")
    return seg, start, data_words, pointers

  def struct_list(self, segment: int, index: int) -> tuple[int, int, int, int, int] | None:
    """A list of structs (inline composite): (segment, first element's word, count, data words, pointer words)"""
    found = self.target(segment, index)
    if found is None:
      return None
    seg, start, p = found
    if p & 3 != 1 or (p >> 32) & 7 != 7:
      raise ValueError("not a list of structs")
    words = p >> 35
    if start < 0 or start + 1 + words > len(self.segments[seg]):
      raise ValueError("list out of its segment")
    tag = self.word(seg, start)
    count, data_words, pointers = (tag & 0xffffffff) >> 2, (tag >> 32) & 0xffff, tag >> 48
    if tag & 3 != 0 or count * (data_words + pointers) > words:
      raise ValueError("bad list tag")
    return seg, start + 1, count, data_words, pointers

  def list_length(self, segment: int, index: int) -> int:
    """The element count of a (non-struct) list, 0 for a null pointer"""
    found = self.target(segment, index)
    if found is None:
      return 0
    if found[2] & 3 != 1:
      raise ValueError("not a list")
    return found[2] >> 35


# *** mapd's boxes ***

@dataclass
class MapdRoad(Road):
  name: str = ''


DETAILS = ('primary', 'tertiary', 'residential')  # Protomaps kind_detail for renderer.road_style: MAJOR, MEDIUM, STREET


def road_details(lanes: np.ndarray, max_speeds: np.ndarray, has_refs: np.ndarray) -> np.ndarray:
  """Each way's index in DETAILS: major roads (a ref, 4+ lanes, 70+ km/h), medium (3 lanes, 50+ km/h), streets"""
  major = has_refs | (lanes >= 4) | (max_speeds >= MAJOR_SPEED - 0.01)
  medium = (lanes >= 3) | (max_speeds >= MEDIUM_SPEED - 0.01)
  return np.where(major, 0, np.where(medium, 1, 2))


class Area:
  """One of mapd's boxes: the ways' bounds and styles up front, their nodes read when a tile needs them"""

  def __init__(self, data: bytes):
    unpacked = unpack(data)
    self.size = len(unpacked)  # bytes it keeps (AREA_CACHE_BYTES)
    self.message = Message(unpacked)
    self.node_cache: dict[int, np.ndarray] = {}
    self.name_cache: dict[int, str] = {}
    root = self.message.struct(0, 0)
    ways = None
    if root is not None and root[3] > OFFLINE_WAYS:
      ways = self.message.struct_list(root[0], root[1] + root[2] + OFFLINE_WAYS)
    if ways is None:
      ways = (0, 0, 0, 0, 0)
    self.segment, self.first, count, self.data_words, self.pointers = ways
    self.stride = self.data_words + self.pointers
    block = self.message.segments[self.segment][self.first:self.first + count * self.stride].reshape(count, self.stride)

    def f64(word: int) -> np.ndarray:
      return block[:, word].view('<f8') if word < self.data_words else np.zeros(count)

    self.min_lat, self.min_lon, self.max_lat, self.max_lon = (f64(w) for w in (WAY_MIN_LAT, WAY_MIN_LON, WAY_MAX_LAT, WAY_MAX_LON))
    lanes = (block[:, WAY_LANES_WORD] & 0xff).astype(int) if WAY_LANES_WORD < self.data_words else np.zeros(count, int)
    self.details = road_details(lanes, f64(WAY_MAX_SPEED), self._has_refs(block, count))
    classes = (block[:, WAY_LANES_WORD] >> np.uint64(WAY_CLASS_SHIFT) & np.uint64(0xffff)).astype(int) \
      if self.data_words >= MAPD_V2_WAY_WORDS else np.zeros(count, int)
    self.classes = np.where(classes < len(HIGHWAYS), classes, 0)  # HIGHWAYS, 0: not known

  def _has_refs(self, block: np.ndarray, count: int) -> np.ndarray:
    """A ref that isn't '' (Go writes '' as a list of its NUL): read off the list pointers, far ones followed"""
    if self.pointers <= WAY_REF:
      return np.zeros(count, bool)
    words = block[:, self.data_words + WAY_REF]
    has = ((words & 3) == 1) & ((words >> np.uint64(35)) > 1)
    for way in np.flatnonzero((words & 3) == 2).tolist():
      has[way] = self._text_length(way, WAY_REF) > 1
    return has

  def _pointer(self, way: int, pointer: int) -> tuple[int, int]:
    return self.segment, self.first + way * self.stride + self.data_words + pointer

  def _text_length(self, way: int, pointer: int) -> int:
    """with its NUL: 1 for '' (Go writes empty texts)"""
    return self.message.list_length(*self._pointer(way, pointer))

  def detail(self, way: int) -> str:
    """the way's highway type, else what stands for it"""
    return HIGHWAYS[self.classes[way]] or DETAILS[self.details[way]]

  def name(self, way: int) -> str:
    if (cached := self.name_cache.get(way)) is None:
      try:
        cached = self.message.text(*self._pointer(way, WAY_NAME)) if self.pointers > WAY_NAME else ''
      except ValueError:  # the road is there without it
        cached = ''
      self.name_cache[way] = cached
    return cached

  def nodes(self, way: int) -> np.ndarray:
    """A way's nodes as (longitude, latitude) rows"""
    if (cached := self.node_cache.get(way)) is not None:
      return cached
    found = self.message.struct_list(*self._pointer(way, WAY_NODES)) if self.pointers > WAY_NODES else None
    if found is None or found[3] < COORDINATE_WORDS:
      nodes = np.zeros((0, 2))
    else:
      seg, start, count, data_words, pointers = found
      rows = self.message.segments[seg][start:start + count * (data_words + pointers)].reshape(count, data_words + pointers)
      nodes = np.ascontiguousarray(rows[:, :COORDINATE_WORDS].view('<f8')[:, ::-1])
    self.node_cache[way] = nodes
    return nodes

  def roads(self, z: int, x: int, y: int) -> list[MapdRoad]:
    """The ways crossing a tile, in the tile's fractions"""
    west, south, east, north = tile_bounds(z, x, y)
    near = (self.max_lat >= south) & (self.min_lat <= north) & (self.max_lon >= west) & (self.min_lon <= east)
    scale = 1 << z
    roads = []
    for way in np.flatnonzero(near).tolist():
      nodes = self.nodes(way)
      if len(nodes) < 2:
        continue
      points = mercator(nodes) * scale - np.array([x, y])
      detail = self.detail(way)
      kind = 'highway' if detail.startswith('motorway') else 'minor_road' if detail in MINOR_ROADS else 'major_road'
      roads.append(MapdRoad(points, kind, detail, False, False, self.name(way)))
    return roads


def tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
  """A web mercator tile's west, south, east, north"""
  n = 1 << z

  def latitude(row: float) -> float:
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / n))))

  return x / n * 360 - 180, latitude(y + 1), (x + 1) / n * 360 - 180, latitude(y)


def area_path(root: Path, min_lat: float, min_lon: float) -> Path:
  """mapd's file for the box at its south west corner (GenerateBoundsFileName)"""
  group_lat = math.floor(min_lat / GROUP_DEGREES) * GROUP_DEGREES
  group_lon = math.floor(min_lon / GROUP_DEGREES) * GROUP_DEGREES
  return root / str(group_lat) / str(group_lon) / f"{min_lat:f}_{min_lon:f}_{min_lat + AREA_DEGREES:f}_{min_lon + AREA_DEGREES:f}"


def area_paths(root: Path, z: int, x: int, y: int) -> list[Path]:
  """The boxes a tile touches"""
  west, south, east, north = tile_bounds(z, x, y)
  rows = range(math.floor(south / AREA_DEGREES), math.floor(north / AREA_DEGREES) + 1)
  columns = range(math.floor(west / AREA_DEGREES), math.floor(east / AREA_DEGREES) + 1)
  return [area_path(root, r * AREA_DEGREES, c * AREA_DEGREES) for r in rows for c in columns]


class MapdTiles:
  """A tile source for MapRenderer from mapd's boxes: get() returns the tile's roads, decode_roads passes them on.
  Tiles where mapd has no box (the sea, outside the maps picked) have no roads."""
  min_zoom = 12  # the renderer draws at 15; lower zooms would read many boxes for a tile
  max_zoom = 16

  def __init__(self, root: Path | None = None):
    self.root = root or mapd_offline_root()
    self.areas: OrderedDict[Path, Area | None] = OrderedDict()
    self.lock = threading.Lock()

  @staticmethod
  def decode_roads(roads: list[MapdRoad]) -> list[MapdRoad]:
    return roads

  def get(self, z: int, x: int, y: int) -> list[MapdRoad]:
    roads: list[MapdRoad] = []
    for path in area_paths(self.root, z, x, y):
      area = self._area(path)
      if area is not None:
        roads.extend(area.roads(z, x, y))
    return roads

  def _area(self, path: Path) -> Area | None:
    with self.lock:
      if path in self.areas:
        self.areas.move_to_end(path)
        return self.areas[path]
    try:
      if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("too big")
      area: Area | None = Area(path.read_bytes())
    except FileNotFoundError:
      area = None  # no roads there
    except (OSError, ValueError):
      cloudlog.exception(f"navigation: unreadable mapd box {path.name}")
      area = None
    with self.lock:
      self.areas[path] = area
      self.areas.move_to_end(path)
      while len(self.areas) > AREA_CACHE or (len(self.areas) > 1 and self._cached_bytes() > AREA_CACHE_BYTES):
        self.areas.popitem(last=False)
    return area

  def _cached_bytes(self) -> int:
    return sum(area.size for area in self.areas.values() if area is not None)

  def prefetch(self, tiles) -> None:
    """boxes are read as the car reaches them (a few tenths of a second each, every 25 km or so)"""

  def close(self) -> None:
    with self.lock:
      self.areas.clear()
