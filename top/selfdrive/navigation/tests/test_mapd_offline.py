"""TOP: the navigation map from mapd's offline maps (top/selfdrive/navigation/mapd_offline.py)"""
import math
import re
import shutil
import struct
import tempfile
from pathlib import Path
from typing import cast
from unittest import mock

import numpy as np

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.navigation.pmtiles import PMTiles
from openpilot.selfdrive.navigation.renderer import MAJOR, MEDIUM, STREET, MapRenderer, mercator, road_style
from openpilot.top.selfdrive.navigation import mapd_offline, sources
from openpilot.top.selfdrive.navigation.mapd_offline import (AREA_CACHE, Area, MapdTiles, Message, area_path, area_paths, mapd_maps_present,
                                                             tile_bounds, unpack)
from openpilot.top.selfdrive.navigation.sources import MapboxTiles, MapSources
from openpilot.top.selfdrive.navigation.tests.test_sources import TOKEN, FakeParams


# *** a Cap'n Proto writer for the tests: mapd's layout, any segment, both kinds of far pointer ***

def pointer(kind: int, offset: int, upper: int) -> int:
  return ((offset & 0x3fffffff) << 2) | kind | (upper << 32)


def struct_upper(data_words: int, pointers: int) -> int:
  return data_words | (pointers << 16)


def list_upper(element: int, count: int) -> int:
  return element | (count << 3)


class Builder:
  """words per segment; objects placed where asked, pointers to other segments as far pointers"""

  def __init__(self, segments: int = 1):
    self.segments: list[list[int]] = [[] for _ in range(segments)]

  def alloc(self, segment: int, words: int) -> int:
    start = len(self.segments[segment])
    self.segments[segment].extend([0] * words)
    return start

  def point(self, at: tuple[int, int], target: tuple[int, int], kind: int, upper: int, far: str = 'single', pad_segment: int = 0):
    """the pointer at `at` to the object at `target`: direct in its segment, else through a landing pad: 'single' (in the
    target's segment) or 'double' (in pad_segment: a far pointer to the object and its tag)"""
    (seg, index), (target_seg, start) = at, target
    if seg == target_seg:
      self.segments[seg][index] = pointer(kind, start - index - 1, upper)
    elif far == 'single':
      pad = self.alloc(target_seg, 1)
      self.segments[target_seg][pad] = pointer(kind, start - pad - 1, upper)
      self.segments[seg][index] = 2 | (pad << 3) | (target_seg << 32)
    else:
      pad = self.alloc(pad_segment, 2)
      self.segments[pad_segment][pad] = 2 | (start << 3) | (target_seg << 32)
      self.segments[pad_segment][pad + 1] = pointer(kind, 0, upper)
      self.segments[seg][index] = 2 | 4 | (pad << 3) | (pad_segment << 32)

  def text(self, at: tuple[int, int], value: str, segment: int | None = None, **far):
    data = value.encode() + b'\0'
    segment = at[0] if segment is None else segment
    start = self.alloc(segment, (len(data) + 7) // 8)
    padded = data + bytes(-len(data) % 8)
    for i in range(0, len(padded), 8):
      self.segments[segment][start + i // 8] = struct.unpack_from('<Q', padded, i)[0]
    self.point(at, (segment, start), 1, list_upper(2, len(data)), **far)

  def struct_list(self, at: tuple[int, int], segment: int, count: int, data_words: int, pointers: int, **far) -> int:
    """the first element's word"""
    words = count * (data_words + pointers)
    tag = self.alloc(segment, 1 + words)
    self.segments[segment][tag] = pointer(0, count, struct_upper(data_words, pointers))
    self.point(at, (segment, tag), 1, list_upper(7, words), **far)
    return tag + 1

  def f64(self, segment: int, index: int, value: float):
    self.segments[segment][index] = struct.unpack('<Q', struct.pack('<d', value))[0]

  def to_bytes(self) -> bytes:
    header = struct.pack(f'<I{len(self.segments)}I', len(self.segments) - 1, *(len(s) for s in self.segments))
    header += bytes(-len(header) % 8)
    return header + b''.join(struct.pack(f'<{len(s)}Q', *s) for s in self.segments)


def pack(data: bytes) -> bytes:
  """Cap'n Proto's packing (runs of zero words, and of raw words after a full one, up to 255)"""
  words = [data[i:i + 8] for i in range(0, len(data), 8)]
  out = bytearray()
  i = 0
  while i < len(words):
    word = words[i]
    tag = sum(1 << b for b in range(8) if word[b])
    out.append(tag)
    out += bytes(b for b in word if b)
    i += 1
    if tag in (0, 0xff):
      start = i
      while i < len(words) and i - start < 255 and (words[i] == bytes(8) if tag == 0 else words[i].count(0) <= 1):
        i += 1
      out.append(i - start)
      if tag == 0xff:
        out += b''.join(words[start:i])
  return bytes(out)


WAY_WORDS, WAY_POINTERS = 9, 4  # mapd v1.12.0's Way
V2_WAY_WORDS, V2_WAY_POINTERS = 10, 7  # v2.5.0's: id (word 9), highwayClass (bytes 42-43), 3 conditional limits (texts)


def way_data(b: Builder, segment: int, index: int, nodes: list[tuple[float, float]], speed: float = 0, lanes: int = 0,
             one_way: bool = False):
  lats, lons = [n[0] for n in nodes], [n[1] for n in nodes]
  for word, value in enumerate((speed, min(lats), min(lons), max(lats), max(lons))):
    b.f64(segment, index + word, value)
  b.segments[segment][index + 5] = lanes | (int(one_way) << 8)


def coordinates(b: Builder, at: tuple[int, int], segment: int, nodes: list[tuple[float, float]], **far):
  first = b.struct_list(at, segment, len(nodes), 2, 0, **far)
  for i, (lat, lon) in enumerate(nodes):
    b.f64(segment, first + 2 * i, lat)
    b.f64(segment, first + 2 * i + 1, lon)


# three ways in Sanchong, New Taipei (the box 25.00-25.25 N, 121.25-121.50 E): a provincial road with a ref, a wide road
# without one, a residential street; their nodes in other segments through both kinds of far pointer
ROAD_A = [(25.0610, 121.4900), (25.0620, 121.4930), (25.0630, 121.4960)]  # ref 台1線
ROAD_B = [(25.0600, 121.4920), (25.0640, 121.4920)]  # 3 lanes
ROAD_C = [(25.0615, 121.4925), (25.0618, 121.4940), (25.0612, 121.4950)]  # residential, one way, ref ''
FAR_AWAY = [(25.2000, 121.3000), (25.2010, 121.3010)]  # in the box, not in the tiles near the others


def sanchong_box(far: bool = True, way_words: int = WAY_WORDS, way_pointers: int = WAY_POINTERS, classes: tuple[int, ...] = (1, 1, 1, 1),
                 names: tuple[str, ...] = ("road 0", "road 1", "road 2", "road 3")) -> bytes:
  b = Builder(4 if far else 1)
  b.alloc(0, 1)  # root pointer
  root = b.alloc(0, 6)  # Offline: 5 data words, 1 pointer
  b.point((0, 0), (0, root), 0, struct_upper(5, 1))
  for word, value in enumerate((25.0, 121.25, 25.25, 121.5, 0.01)):
    b.f64(0, root + word, value)
  ways = [(ROAD_A, '台1線', 0.0, 2), (ROAD_B, '', 0.0, 3), (ROAD_C, '', 30 / 3.6, 1), (FAR_AWAY, '', 0.0, 0)]
  first = b.struct_list((0, root + 5), 1 if far else 0, len(ways), way_words, way_pointers, far='single')
  seg = 1 if far else 0
  stride = way_words + way_pointers
  for i, (nodes, ref, speed, lanes) in enumerate(ways):
    way = first + i * stride
    way_data(b, seg, way, nodes, speed, lanes, one_way=i == 2)  # oneWay: the bit after lanes
    if way_words > WAY_WORDS:  # v2: its id, and its highwayClass next to lanes and oneWay (a motorway, 1)
      b.segments[seg][way + 9] = 1_000_000 + i
      b.segments[seg][way + 5] |= classes[i] << 16
    ptr = way + way_words
    b.text((seg, ptr), names[i], segment=3 if far else None)  # name
    if i == 0 and far:
      b.text((seg, ptr + 1), ref, segment=2, far='single')
    else:
      b.text((seg, ptr + 1), ref)
    node_segment, how = ((2, 'single'), (3, 'double'), (seg, 'single'), (2, 'double'))[i] if far else (seg, 'single')
    coordinates(b, (seg, ptr + 2), node_segment, nodes, far=how, pad_segment=0)
    b.text((seg, ptr + 3), "")  # hazard
  return pack(b.to_bytes())


def tile_of(lat: float, lon: float, z: int = 15) -> tuple[int, int]:
  x, y = mercator(np.array([[lon, lat]]))[0] * (1 << z)
  return int(x), int(y)


class TestCapnp(OpenpilotTestCase):
  def test_unpack(self):
    rng = np.random.default_rng(7)
    words = [bytes(8)] * 300 + [rng.integers(1, 256, 8, dtype=np.uint8).tobytes() for _ in range(600)]
    words += [bytes([0, 5, 0, 0, 9, 0, 0, 1]), bytes([1, 2, 3, 0, 0, 0, 0, 0]), bytes(8), bytes([0] * 7 + [4])]
    words += [rng.integers(0, 3, 8, dtype=np.uint8).tobytes() for _ in range(500)]
    data = b''.join(words)
    assert unpack(pack(data)) == data
    for cut in (1, 5, 11):
      with self.assertRaises(ValueError):
        unpack(pack(data)[:-cut])
    # past the limit it isn't a message, however it grows: zero runs (2 bytes -> 2 KB), raw words, other words
    assert len(unpack(b'\x00\xff' * 4, limit=8 * 1024)) == 8 * 1024
    for packed, limit in ((b'\x00\xff' * 5, 8 * 1024),
                          (b'\xff' + bytes(8) + b'\x02' + bytes(16), 16), (b'\x01\x07' * 3, 16)):
      with self.assertRaises(ValueError):
        unpack(packed, limit=limit)
    assert unpack(pack(data), limit=len(data)) == data
    with mock.patch.object(mapd_offline, 'MAX_UNPACKED_BYTES', 8 * 1024):  # the limit when none is given
      assert len(unpack(b'\x00\xff' * 4)) == 8 * 1024
      with self.assertRaises(ValueError):
        unpack(b'\x00\xff' * 5)

  def test_pointers(self):
    message = Message(unpack(sanchong_box()))
    assert len(message.segments) == 4
    root = message.struct(0, 0)
    assert root is not None and root[2:] == (5, 1)
    ways = message.struct_list(root[0], root[1] + 5)
    assert ways is not None and ways[0] == 1 and ways[2:] == (4, WAY_WORDS, WAY_POINTERS)
    for bad in (b'', b'\x05\0\0\0', struct.pack('<II', 0, 10)):  # no segments, a table past the end, a short segment
      with self.assertRaises(ValueError):
        Message(bad)
    with self.assertRaises(ValueError):
      message.word(9, 0)

  def test_matches_capnp_lite_layouts(self):
    # the byte and bit offsets the capnp compiler gives offline.capnp, as mapd's generated offline.capnp.go reads them
    assert (mapd_offline.WAY_MIN_LAT * 8, mapd_offline.WAY_MAX_LON * 8, mapd_offline.WAY_LANES_WORD * 8) == (8, 32, 40)
    assert (mapd_offline.WAY_REF, mapd_offline.WAY_NODES, mapd_offline.OFFLINE_WAYS) == (1, 2, 0)


class TestArea(OpenpilotTestCase):
  def test_reads_ways(self):
    for far in (True, False):
      area = Area(sanchong_box(far))
      assert len(area.min_lat) == 4
      np.testing.assert_allclose(area.min_lat[:2], [25.0610, 25.0600])
      np.testing.assert_allclose(area.max_lon[:2], [121.4960, 121.4920])
      # nodes as (lon, lat), in each way's order
      np.testing.assert_allclose(area.nodes(0), [(lon, lat) for lat, lon in ROAD_A])
      np.testing.assert_allclose(area.nodes(1), [(lon, lat) for lat, lon in ROAD_B])
      assert area.nodes(0) is area.nodes(0)  # read once
      # a ref: major; 3 lanes: medium; a one-way street at 30 km/h with ref '': street
      assert [mapd_offline.DETAILS[d] for d in area.details[:3]] == ['primary', 'tertiary', 'residential']

  def test_reads_mapd_v2_ways(self):
    # mapd v2's Way is larger (V2_WAY_WORDS, V2_WAY_POINTERS): the list's tag says how large, the fields read are where
    # they were. A highwayClass next to lanes isn't taken for lanes
    for far in (True, False):
      v1, v2 = Area(sanchong_box(far)), Area(sanchong_box(far, V2_WAY_WORDS, V2_WAY_POINTERS))
      assert (v2.data_words, v2.pointers) == (V2_WAY_WORDS, V2_WAY_POINTERS)
      for field in ("min_lat", "min_lon", "max_lat", "max_lon", "details"):
        np.testing.assert_array_equal(getattr(v2, field), getattr(v1, field), err_msg=field)
      for i in range(4):
        np.testing.assert_array_equal(v2.nodes(i), v1.nodes(i))

  def test_highway_types(self):
    # mapd v2's: OSM's, as Protomaps has them, so the freeways and streets look as on the other maps. Unknown (0, one it doesn't have
    # yet) and v1's: by the ref, the lanes and the limit as before
    assert len(mapd_offline.HIGHWAYS) == 14  # offline.capnp's HighwayClass
    x, y = tile_of(25.0620, 121.4930)
    for far in (True, False):
      def roads(classes, box=(V2_WAY_WORDS, V2_WAY_POINTERS), far=far):
        return [(r.kind, r.detail) for r in Area(sanchong_box(far, *box, classes=classes)).roads(15, x, y)]
      assert roads((1, 4, 9, 0)) == [('highway', 'motorway'), ('major_road', 'trunk_link'), ('major_road', 'tertiary')]
      assert roads((2, 11, 13, 0)) == [('highway', 'motorway_link'), ('minor_road', 'unclassified'), ('minor_road', 'living_street')]
      guessed = [('major_road', 'primary'), ('major_road', 'tertiary'), ('minor_road', 'residential')]
      assert roads((0, 14, 0xffff, 0)) == guessed == roads((1, 1, 1, 1), (WAY_WORDS, WAY_POINTERS))
    schema = (Path(BASEDIR) / "third_party/mapd_pfeiferj/cereal/offline.capnp").read_text()
    enum = re.findall(r"^  (\w+) @(\d+);", schema[schema.index("enum HighwayClass"):].split("}")[0], re.M)
    camel = [h.split('_')[0] + ''.join(part.capitalize() for part in h.split('_')[1:]) or 'unknown' for h in mapd_offline.HIGHWAYS]
    assert enum == [(name, str(i)) for i, name in enumerate(camel)]

  def test_names(self):
    x, y = tile_of(25.0620, 121.4930)
    for far in (True, False):
      for box in ((WAY_WORDS, WAY_POINTERS), (V2_WAY_WORDS, V2_WAY_POINTERS)):
        area = Area(sanchong_box(far, *box, names=("水源快速道路", "", "長泰街297巷", "1234567")))
        assert [r.name for r in area.roads(15, x, y)] == ["水源快速道路", "", "長泰街297巷"]
        assert area.name(3) == "1234567"  # 8 bytes with its NUL: a word
    # one that isn't a text: the road's there without it
    area = Area(sanchong_box(False))
    seg, pointer_word = area._pointer(0, mapd_offline.WAY_NAME)
    for broken in (pointer(0, 0, struct_upper(26, 0)), pointer(1, 0, list_upper(5, 3)), pointer(1, 1 << 20, list_upper(2, 8)),
                   pointer(1, 0, list_upper(2, 1 << 20))):
      area.message.segments[seg] = area.message.segments[seg].copy()
      area.message.segments[seg][pointer_word], area.name_cache = broken, {}
      assert [r.name for r in area.roads(15, x, y)] == ["", "road 1", "road 2"], broken

  def test_styles(self):
    details = mapd_offline.road_details(np.array([0, 4, 0, 3, 0, 2, 0]), np.array([0, 0, 80 / 3.6, 0, 50 / 3.6, 30 / 3.6, 0]),
                                        np.array([True, False, False, False, False, False, False]))
    assert details.tolist() == [0, 0, 0, 1, 1, 2, 2]

  def test_roads_in_a_tile(self):
    area = Area(sanchong_box())
    x, y = tile_of(25.0620, 121.4930)
    roads = area.roads(15, x, y)
    assert len(roads) == 3  # not the one far away
    styles = [road_style(r) for r in roads]
    assert styles == [MAJOR, MEDIUM, STREET]
    # in the tile's fractions, as vector_tile's roads
    expected = mercator(np.array([(lon, lat) for lat, lon in ROAD_A])) * (1 << 15) - np.array([x, y])
    np.testing.assert_allclose(roads[0].points, expected)
    assert 0 <= roads[0].points[1, 0] <= 1 and 0 <= roads[0].points[1, 1] <= 1
    assert not roads[0].tunnel and not roads[0].bridge
    assert Area(sanchong_box()).roads(15, *tile_of(24.9, 121.0)) == []

  def test_empty_and_broken(self):
    b = Builder()
    b.alloc(0, 1)
    root = b.alloc(0, 6)
    b.point((0, 0), (0, root), 0, struct_upper(5, 1))  # no ways
    area = Area(pack(b.to_bytes()))
    assert len(area.min_lat) == 0 and area.roads(15, *tile_of(25.06, 121.49)) == []
    data = unpack(sanchong_box(far=False))
    with self.assertRaises(ValueError):
      Area(pack(data[:len(data) // 16 * 8]))  # the segment table says more than there is


class TestPaths(OpenpilotTestCase):
  def test_mapd_names(self):
    root = Path('/osm/offline')
    assert area_path(root, 25.0, 121.25) == root / '24' / '120' / '25.000000_121.250000_25.250000_121.500000'
    assert area_path(root, -34.0, 151.0) == root / '-34' / '150' / '-34.000000_151.000000_-33.750000_151.250000'
    assert area_path(root, -0.25, -0.25) == root / '-2' / '-2' / '-0.250000_-0.250000_0.000000_0.000000'
    x, y = tile_of(25.0616845, 121.492598)
    assert area_paths(root, 15, x, y) == [root / '24' / '120' / '25.000000_121.250000_25.250000_121.500000']
    # a tile across a box edge: both
    x, y = tile_of(25.2500, 121.3000)
    _, south, _, north = tile_bounds(15, x, y)
    assert south < 25.25 < north
    assert len(area_paths(root, 15, x, y)) == 2

  def test_tile_bounds(self):
    west, south, east, north = tile_bounds(1, 1, 0)
    assert (west, east) == (0, 180) and south == 0 and math.isclose(north, 85.0511287798, rel_tol=1e-9)


class TestTiles(OpenpilotTestCase):
  def setUp(self):
    self.root = Path(tempfile.mkdtemp())
    self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

  def write(self, min_lat: float, min_lon: float, data: bytes) -> Path:
    path = area_path(self.root, min_lat, min_lon)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path

  def test_source(self):
    assert not mapd_maps_present(self.root) and not mapd_maps_present(self.root / 'missing')
    self.write(25.0, 121.25, sanchong_box())
    assert mapd_maps_present(self.root)
    tiles = MapdTiles(self.root)
    x, y = tile_of(25.0620, 121.4930)
    roads = tiles.get(15, x, y)
    assert len(roads) == 3 and tiles.decode_roads(roads) is roads
    assert tiles.get(15, *tile_of(24.5, 121.0)) == []  # no box there
    tiles.prefetch([(15, x, y)])
    tiles.close()

  def test_unreadable_box(self):
    self.write(25.0, 121.25, b'\xff' * 7)
    tiles = MapdTiles(self.root)
    with mock.patch.object(mapd_offline, 'cloudlog') as log:
      assert tiles.get(15, *tile_of(25.06, 121.49)) == []
      tiles.get(15, *tile_of(25.06, 121.49))
    assert log.exception.call_count == 1  # read once, not every frame

  def test_box_from_mapd_v1(self):
    # mapd v1's Way (9 data words) or v2's (10): from the start of the file when the ways' tag is there, else all of it
    for far in (False, True):
      for words, pointers, v1 in ((WAY_WORDS, WAY_POINTERS, True), (V2_WAY_WORDS, V2_WAY_POINTERS, False)):
        path = self.write(25.0, 121.25, sanchong_box(far, words, pointers))
        assert mapd_offline.box_from_mapd_v1(path) is v1, (far, words)
        assert mapd_offline.from_mapd_v1(path.read_bytes()) is v1
        with mock.patch.object(mapd_offline, 'BOX_PREFIX_BYTES', 48):
          if far:  # the ways in another segment: the whole box read
            assert mapd_offline.box_from_mapd_v1(path) is v1, (far, words)
          else:  # its start alone
            with mock.patch.object(Path, 'read_bytes', side_effect=AssertionError("read whole")):
              assert mapd_offline.box_from_mapd_v1(path) is v1, (far, words)
    for data in (b'', b'map', b'\x00' * 100):
      path = self.write(25.0, 121.25, data)
      assert mapd_offline.box_from_mapd_v1(path) is None
    # a start unpacked as far as it goes, whole words, wherever it's cut (in a zero run, raw words, a tagged word)
    for packed in (sanchong_box(False), sanchong_box(True), pack(bytes(8) * 300 + bytes(range(1, 9)) * 40 + bytes([0, 5, 0, 0, 9, 0, 0, 1]))):
      full = mapd_offline.unpack(packed)
      for cut in range(len(packed) + 1):
        start = mapd_offline.unpack(packed[:cut], partial=True)
        assert len(start) % 8 == 0 and full.startswith(start), cut
      assert mapd_offline.unpack(packed, partial=True) == full

  def test_box_too_big(self):
    self.write(25.0, 121.25, sanchong_box())
    tiles = MapdTiles(self.root)
    with mock.patch.object(mapd_offline, 'MAX_UNPACKED_BYTES', 64), mock.patch.object(mapd_offline, 'cloudlog') as log:
      assert tiles.get(15, *tile_of(25.06, 121.49)) == []  # unpacked past it: not read
    assert log.exception.call_count == 1
    tiles = MapdTiles(self.root)
    with mock.patch.object(mapd_offline, 'MAX_FILE_BYTES', 64), mock.patch.object(mapd_offline, 'cloudlog') as log:
      assert tiles.get(15, *tile_of(25.06, 121.49)) == []  # packed past it: not read either
    assert log.exception.call_count == 1

  def test_cache_bytes(self):
    for i in range(3):
      self.write(25.0, 121.25 + 0.25 * i, sanchong_box())
    tiles = MapdTiles(self.root)
    size = Area(sanchong_box()).size
    with mock.patch.object(mapd_offline, 'AREA_CACHE_BYTES', 2 * size):
      for i in range(3):
        tiles.get(15, *tile_of(25.1, 121.3 + 0.25 * i))
      assert len(tiles.areas) == 2  # two fit, the third dropped the first
    with mock.patch.object(mapd_offline, 'AREA_CACHE_BYTES', size // 2):
      tiles.get(15, *tile_of(25.1, 121.3))
      assert len(tiles.areas) == 1  # the one just read is kept even past it

  def test_cache(self):
    for i in range(AREA_CACHE + 2):
      self.write(25.0, 121.25 + 0.25 * i, sanchong_box())
    tiles = MapdTiles(self.root)
    with mock.patch.object(mapd_offline, 'Area', wraps=Area) as reads:
      for i in range(AREA_CACHE + 2):
        tiles.get(15, *tile_of(25.1, 121.3 + 0.25 * i))
      assert len(tiles.areas) == AREA_CACHE
      tiles.get(15, *tile_of(25.1, 121.3 + 0.25 * (AREA_CACHE + 1)))  # kept
      assert reads.call_count == AREA_CACHE + 2
      tiles.get(15, *tile_of(25.1, 121.3))  # dropped first: read again
      assert reads.call_count == AREA_CACHE + 3

  def test_renderer_draws_mapd_roads(self):
    self.write(25.0, 121.25, sanchong_box())
    renderer = MapRenderer(cast(PMTiles, MapdTiles(self.root)))  # a tile source like PMTiles (get, zooms, decode_roads)
    assert renderer.zoom == 15
    route = np.array([(lon, lat) for lat, lon in ROAD_B])  # north along road B
    image, valid = renderer.render(121.4920, 25.0620, 0.0, route)
    assert valid
    assert (image == 128).any()  # the route
    assert (image == 255).sum() > 200  # mapd's roads around it

  def test_map_sources(self):
    self.write(25.0, 121.25, sanchong_box())
    navigation = Path(tempfile.mkdtemp())
    self.addCleanup(shutil.rmtree, navigation, ignore_errors=True)
    self.enterContext(mock.patch.object(sources, 'navigation_root', return_value=navigation))
    refused = OSError('Unable to fetch map tiles')
    # comma refusing (no prime), mapd's maps there: mapd, without a token, and for the rest of the drive
    with mock.patch.object(sources, 'mapd_maps_present', return_value=True), \
         mock.patch.object(sources, 'MapdTiles', side_effect=lambda: MapdTiles(self.root)), \
         mock.patch.object(sources, 'CommaTiles', side_effect=refused) as remote:
      map_sources = MapSources(FakeParams())
      assert isinstance(map_sources.open(), MapdTiles) and map_sources.name == 'mapd'
      assert isinstance(MapSources(FakeParams(NavMapboxToken=TOKEN)).open(), MapdTiles)  # before Mapbox
      map_sources.open()
      assert remote.call_count == 2  # once per MapSources
    # comma working (prime): comma's
    with mock.patch.object(sources, 'mapd_maps_present', return_value=True), mock.patch.object(sources, 'CommaTiles'), \
         mock.patch.object(sources, 'PMTiles', return_value='comma archive'):
      map_sources = MapSources(FakeParams())
      assert map_sources.open() == 'comma archive' and map_sources.name == 'comma'
    # no mapd maps: Mapbox with a token, else as upstream (tried again later)
    with mock.patch.object(sources, 'mapd_maps_present', return_value=False), \
         mock.patch.object(sources, 'CommaTiles', side_effect=refused):
      assert isinstance(MapSources(FakeParams(NavMapboxToken=TOKEN)).open(), MapboxTiles)
      with self.assertRaises(OSError):
        MapSources(FakeParams()).open()
