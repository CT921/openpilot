"""TOP: the display map's features from Mapbox, Protomaps and mapd tiles (map_features.py)"""
import struct

import numpy as np

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.navigation import display_map as dm
from openpilot.top.selfdrive.navigation import map_features as mf
from openpilot.top.selfdrive.navigation.mapd_offline import MapdRoad

EXTENT = 4096


# a small Mapbox Vector Tile writer
def varint(value: int) -> bytes:
  out = bytearray()
  value &= (1 << 64) - 1
  while True:
    byte = value & 0x7F
    value >>= 7
    out.append(byte | (0x80 if value else 0))
    if not value:
      return bytes(out)


def field(number: int, wire: int, payload: bytes | int) -> bytes:
  head = varint(number << 3 | wire)
  if wire == 0:
    assert isinstance(payload, int)
    return head + varint(payload)
  assert isinstance(payload, bytes)
  if wire == 2:
    return head + varint(len(payload)) + payload
  return head + payload  # fixed32 / fixed64


def zigzag(value: int) -> int:
  return (value << 1) ^ (value >> 63)


def value(v) -> bytes:
  if isinstance(v, bool):
    return field(7, 0, int(v))
  if isinstance(v, str):
    return field(1, 2, v.encode())
  if isinstance(v, float):
    return field(3, 1, struct.pack('<d', v))
  return field(6, 0, zigzag(v)) if v < 0 else field(5, 0, v)


def geometry(parts: list[list[tuple[int, int]]], close: bool) -> list[int]:
  commands, x, y = [], 0, 0
  for part in parts:
    for i, (px, py) in enumerate(part):
      if i == 0:
        commands.append(1 | 1 << 3)
      elif i == 1:
        commands.append(2 | (len(part) - 1) << 3)
      commands += [zigzag(px - x), zigzag(py - y)]
      x, y = px, py
    if close:
      commands.append(7 | 1 << 3)
  return commands


def layer(name: str, features: list[tuple[int, dict, list[list[tuple[int, int]]]]]) -> bytes:
  keys: list[str] = []
  values: list = []
  body = field(15, 0, 2) + field(1, 2, name.encode()) + field(5, 0, EXTENT)
  for geometry_type, properties, parts in features:
    tags = []
    for k, v in properties.items():
      if k not in keys:
        keys.append(k)
      if (type(v), v) not in [(type(w), w) for w in values]:
        values.append(v)
      tags += [keys.index(k), [(type(w), w) for w in values].index((type(v), v))]
    packed_tags = b''.join(varint(t) for t in tags)
    packed_geometry = b''.join(varint(c) for c in geometry(parts, geometry_type == 3))
    body += field(2, 2, field(2, 2, packed_tags) + field(3, 0, geometry_type) + field(4, 2, packed_geometry))
  body += b''.join(field(3, 2, k.encode()) for k in keys) + b''.join(field(4, 2, value(v)) for v in values)
  return field(3, 2, body)


SQUARE = [(100, 100), (300, 100), (300, 300), (100, 300)]  # clockwise with y down: an outer ring
HOLE = [(150, 150), (150, 250), (250, 250), (250, 150)]
LINE = [(0, 2048), (4096, 2048)]
POLYGON, LINESTRING, POINT = 3, 2, 1


class TestMapFeatures(OpenpilotTestCase):
  def test_values(self):
    assert mf.decode_any_value(value('街')) == '街' and mf.decode_any_value(value(True)) is True
    assert mf.decode_any_value(value(12.5)) == 12.5 and mf.decode_any_value(value(7)) == 7
    assert mf.decode_any_value(field(2, 5, struct.pack('<f', 1.5))) == 1.5
    assert mf.decode_any_value(field(4, 0, -3 & ((1 << 64) - 1))) == -3  # int64
    assert mf.decode_any_value(field(6, 0, zigzag(-9))) == -9  # sint64
    assert mf.decode_any_value(b'') is None
    assert mf.number(True) == 0.0 and mf.number('3') == 0.0 and mf.number(4) == 4.0

  def test_mapbox(self):
    tile = b''.join([
      layer('water', [(POLYGON, {}, [SQUARE, HOLE])]),
      layer('landuse', [(POLYGON, {'class': 'park'}, [SQUARE]), (POLYGON, {'class': 'residential'}, [SQUARE]),
                        (POLYGON, {'class': 'hospital'}, [SQUARE])]),
      layer('landuse_overlay', [(POLYGON, {'class': 'national_park'}, [SQUARE])]),
      layer('waterway', [(LINESTRING, {'class': 'river'}, [LINE]), (LINESTRING, {'class': 'ditch'}, [LINE])]),
      layer('road', [
        (LINESTRING, {'class': 'primary', 'name': '中山北路', 'structure': 'none'}, [LINE]),
        (LINESTRING, {'class': 'motorway', 'structure': 'bridge', 'name': 'Freeway 1'}, [LINE, [(0, 0), (10, 10)]]),
        (LINESTRING, {'class': 'street', 'structure': 'tunnel'}, [LINE]),
        (LINESTRING, {'class': 'major_rail'}, [LINE]),
        (LINESTRING, {'class': 'path', 'name': 'trail'}, [LINE]),
        (POINT, {'class': 'traffic_signals'}, [[(5, 5)]]),
      ]),
      layer('building', [
        (POLYGON, {'height': 32.5, 'min_height': 3, 'extrude': 'true', 'underground': 'false'}, [SQUARE]),
        (POLYGON, {'height': 50, 'extrude': 'false'}, [SQUARE]),  # an outline whose parts are drawn instead
        (POLYGON, {'height': 9, 'underground': 'true'}, [SQUARE]),
        (POLYGON, {}, [SQUARE, HOLE]),  # no height: the renderer's default
      ]),
      layer('poi_label', [(POINT, {'name': 'x'}, [[(1, 1)]])]),
    ])
    features = mf.decode_mapbox(tile)
    assert [k for k, _ in features.areas] == [dm.WATER, dm.PARK, dm.HOSPITAL, dm.PARK]
    rings = features.areas[0][1]
    assert len(rings) == 2 and np.allclose(rings[0][0], (100 / EXTENT, 100 / EXTENT)) and len(rings[0]) == 4  # no closing point
    styles = [(s, level, name) for s, _, level, name in features.lines]
    assert styles == [(dm.WATERWAY, 0, ''), (dm.PRIMARY, 0, '中山北路'), (dm.MOTORWAY, 1, 'Freeway 1'), (dm.MOTORWAY, 1, 'Freeway 1'),
                      (dm.STREET, -1, ''), (dm.RAIL, 0, '')]
    assert np.allclose(features.lines[1][1], [(0, 0.5), (1, 0.5)])
    assert [(len(r), h, b) for r, h, b in features.buildings] == [(1, 32.5, 3.0), (2, 0.0, 0.0)]
    # all of it renders
    scene = dm.Scene.from_tiles({(15, 27400, 14000): features})
    assert not scene.empty and len(scene.building_heights) == 2 and scene.names == ['中山北路', 'Freeway 1']

  def test_protomaps(self):
    tile = b''.join([
      layer('water', [(POLYGON, {'kind': 'water'}, [SQUARE]), (LINESTRING, {'kind': 'river'}, [LINE]), (LINESTRING, {'kind': 'stream'}, [LINE])]),
      layer('landuse', [(POLYGON, {'kind': 'park'}, [SQUARE]), (POLYGON, {'kind': 'school'}, [SQUARE]), (POLYGON, {'kind': 'retail'}, [SQUARE])]),
      layer('landcover', [(POLYGON, {'kind': 'forest'}, [SQUARE])]),
      layer('roads', [
        (LINESTRING, {'kind': 'highway', 'kind_detail': 'motorway', 'is_bridge': True, 'name': '國道一號'}, [LINE]),
        (LINESTRING, {'kind': 'major_road', 'kind_detail': 'secondary_link'}, [LINE]),
        (LINESTRING, {'kind': 'minor_road', 'kind_detail': 'residential', 'is_tunnel': True, 'name': '巷'}, [LINE]),
        (LINESTRING, {'kind': 'major_road'}, [LINE]),  # no detail: by its kind
        (LINESTRING, {'kind': 'path', 'kind_detail': 'footway'}, [LINE]),
        (LINESTRING, {'kind': 'other', 'kind_detail': 'platform'}, [LINE]),
      ]),
      layer('transit', [(LINESTRING, {'kind': 'rail', 'kind_detail': 'rail'}, [LINE]), (LINESTRING, {'kind': 'rail', 'kind_detail': 'tram'}, [LINE])]),
      layer('buildings', [(POLYGON, {'height': 21.0, 'min_height': 0}, [SQUARE]), (POLYGON, {'kind': 'building'}, [SQUARE])]),
    ])
    features = mf.decode_protomaps(tile)
    assert [k for k, _ in features.areas] == [dm.WATER, dm.PARK, dm.SCHOOL, dm.PARK]
    assert [(s, level, name) for s, _, level, name in features.lines] == [
      (dm.WATERWAY, 0, ''), (dm.MOTORWAY, 1, '國道一號'), (dm.LINK, 0, ''), (dm.STREET, -1, '巷'), (dm.PRIMARY, 0, ''), (dm.RAIL, 0, '')]
    assert [(h, b) for _, h, b in features.buildings] == [(21.0, 0.0), (0.0, 0.0)]

  def test_mapd(self):
    roads = [MapdRoad(np.array([(0.1, 0.1), (0.5, 0.5)]), 'major_road', 'primary', False, True),
             MapdRoad(np.array([(0.1, 0.2), (0.5, 0.2)]), 'major_road', 'tertiary', True, False),
             MapdRoad(np.array([(0.1, 0.3), (0.5, 0.3)]), 'minor_road', 'residential', False, False),
             MapdRoad(np.array([(0.1, 0.4), (0.5, 0.4)]), 'other', 'footway', False, False),
             MapdRoad(np.array([(0.1, 0.5), (0.5, 0.5)]), 'major_road', 'trunk', False, False, '水源快速道路')]
    features = mf.from_mapd(roads)
    assert [(s, level, name) for s, _, level, name in features.lines] == [(dm.PRIMARY, 1, ''), (dm.SECONDARY, -1, ''), (dm.STREET, 0, ''),
                                                                           (dm.MOTORWAY, 0, '水源快速道路')]
    assert features.areas == [] and features.buildings == []

  def test_bad_tiles(self):
    assert mf.decode_mapbox(b'').areas == []
    with self.assertRaises(ValueError):
      mf.decode_rings([9, 1])  # MoveTo without its point
    with self.assertRaises(ValueError):
      mf.decode_mapbox(layer('building', [(POLYGON, {}, [SQUARE])])[:-3] + b'\xff')
    assert mf.decode_rings(geometry([[(0, 0), (1, 1)]], True)) == []  # not a ring
