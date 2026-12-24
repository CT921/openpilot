"""TOP: the display map's features (display_map.TileFeatures) from the map sources' tiles: Mapbox Streets v8 (the user's
token), Protomaps basemap tiles (an offline PMTiles archive, comma's), and mapd's offline maps (roads only). Mapbox Vector
Tiles decoded without a protobuf runtime, as upstream's vector_tile.py (which only reads roads)."""
import struct

import numpy as np

from openpilot.selfdrive.navigation.vector_tile import fields, integers, unzigzag
from openpilot.top.selfdrive.navigation import display_map as dm

# Mapbox Streets v8
MAPBOX_AREAS = {
  'park': dm.PARK, 'pitch': dm.PARK, 'grass': dm.PARK, 'wood': dm.PARK, 'scrub': dm.PARK, 'cemetery': dm.PARK,
  'national_park': dm.PARK, 'wetland': dm.PARK, 'golf_course': dm.PARK,
  'school': dm.SCHOOL, 'hospital': dm.HOSPITAL, 'sand': dm.SAND, 'airport': dm.AIRPORT,
}
MAPBOX_ROADS = {
  'motorway': dm.MOTORWAY, 'trunk': dm.MOTORWAY, 'motorway_link': dm.MOTORWAY_LINK, 'trunk_link': dm.MOTORWAY_LINK,
  'primary': dm.PRIMARY, 'secondary': dm.SECONDARY, 'tertiary': dm.SECONDARY,
  'primary_link': dm.LINK, 'secondary_link': dm.LINK, 'tertiary_link': dm.LINK,
  'street': dm.STREET, 'street_limited': dm.STREET, 'service': dm.SERVICE, 'track': dm.SERVICE,
  'major_rail': dm.RAIL, 'minor_rail': dm.RAIL,
}
WATERWAYS = ('river', 'canal')

# Protomaps basemap (kind, and kind_detail as OSM's highway type)
PROTOMAPS_AREAS = {
  'park': dm.PARK, 'cemetery': dm.PARK, 'golf_course': dm.PARK, 'grass': dm.PARK, 'forest': dm.PARK, 'wood': dm.PARK,
  'nature_reserve': dm.PARK, 'national_park': dm.PARK, 'playground': dm.PARK, 'pitch': dm.PARK, 'garden': dm.PARK,
  'grassland': dm.PARK, 'scrub': dm.PARK, 'farmland': dm.PARK,
  'school': dm.SCHOOL, 'university': dm.SCHOOL, 'college': dm.SCHOOL, 'kindergarten': dm.SCHOOL,
  'hospital': dm.HOSPITAL, 'beach': dm.SAND, 'sand': dm.SAND, 'aerodrome': dm.AIRPORT, 'airfield': dm.AIRPORT,
}
PROTOMAPS_DETAILS = {
  'motorway': dm.MOTORWAY, 'trunk': dm.MOTORWAY, 'motorway_link': dm.MOTORWAY_LINK, 'trunk_link': dm.MOTORWAY_LINK,
  'primary': dm.PRIMARY, 'secondary': dm.SECONDARY, 'tertiary': dm.SECONDARY,
  'primary_link': dm.LINK, 'secondary_link': dm.LINK, 'tertiary_link': dm.LINK,
  'residential': dm.STREET, 'unclassified': dm.STREET, 'living_street': dm.STREET, 'road': dm.STREET,
  'service': dm.SERVICE, 'track': dm.SERVICE,
}
PROTOMAPS_KINDS = {'highway': dm.MOTORWAY, 'major_road': dm.PRIMARY, 'minor_road': dm.STREET, 'other': dm.SERVICE}
HIDDEN_DETAILS = ('platform', 'pier', 'raceway', 'footway', 'cycleway', 'path', 'steps', 'pedestrian', 'bridleway')

# mapd's details (mapd_offline.road_details)
MAPD_DETAILS = {'primary': dm.PRIMARY, 'tertiary': dm.SECONDARY, 'residential': dm.STREET}


def decode_any_value(data: bytes):
  """A layer value of any type: string, float, double, int, uint, sint or bool"""
  for number, wire, value in fields(data):
    if number == 1 and wire == 2:
      return value.decode('utf-8', errors='replace')
    if number == 2 and wire == 5:
      return struct.unpack('<f', value)[0]
    if number == 3 and wire == 1:
      return struct.unpack('<d', value)[0]
    if number == 4 and wire == 0:
      return value - (1 << 64) if value >= 1 << 63 else value
    if number == 5 and wire == 0:
      return value
    if number == 6 and wire == 0:
      return unzigzag(value)
    if number == 7 and wire == 0:
      return bool(value)
  return None


def decode_rings(commands: list[int]) -> list[np.ndarray]:
  """The rings of a polygon geometry (MoveTo, LineTo..., ClosePath), each without its closing point"""
  rings = []
  ring: list[tuple[int, int]] = []
  x = y = offset = 0
  while offset < len(commands):
    command = commands[offset]
    offset += 1
    kind, count = command & 7, command >> 3
    if kind == 7:
      if len(ring) >= 3:
        rings.append(np.array(ring, dtype=np.float64))
      ring = []
      continue
    if kind not in (1, 2) or offset + 2 * count > len(commands):
      raise ValueError("Invalid MVT polygon geometry")
    for _ in range(count):
      x += unzigzag(commands[offset])
      y += unzigzag(commands[offset + 1])
      offset += 2
      if kind == 1:
        ring = []
      ring.append((x, y))
  return rings


def decode_lines(commands: list[int]) -> list[np.ndarray]:
  lines = []
  line: list[tuple[int, int]] = []
  x = y = offset = 0
  while offset < len(commands):
    command = commands[offset]
    offset += 1
    kind, count = command & 7, command >> 3
    if kind not in (1, 2) or offset + 2 * count > len(commands):
      raise ValueError("Invalid MVT line geometry")
    for _ in range(count):
      x += unzigzag(commands[offset])
      y += unzigzag(commands[offset + 1])
      offset += 2
      if kind == 1:
        if len(line) >= 2:
          lines.append(np.array(line, dtype=np.float64))
        line = []
      line.append((x, y))
  if len(line) >= 2:
    lines.append(np.array(line, dtype=np.float64))
  return lines


def layers(data: bytes, wanted: set[str]):
  """(layer name, extent, [(geometry type, properties, geometry commands)]) of the wanted layers of a tile"""
  for number, wire, layer in fields(data):
    if number != 3 or wire != 2:
      continue
    layer_fields = list(fields(layer))
    name = next((v.decode('utf-8') for n, w, v in layer_fields if n == 1 and w == 2), '')
    if name not in wanted:
      continue
    extent = next((v for n, w, v in layer_fields if n == 5 and w == 0), 4096)
    if extent <= 0:
      raise ValueError("Unsupported MVT layer extent")
    keys = [v.decode('utf-8') for n, w, v in layer_fields if n == 3 and w == 2]
    values = [decode_any_value(v) for n, w, v in layer_fields if n == 4 and w == 2]
    features = []
    for n, w, feature in layer_fields:
      if n != 2 or w != 2:
        continue
      tags: list[int] = []
      geometry: list[int] = []
      geometry_type = 0
      for fn, fw, fv in fields(feature):
        if fn in (2, 4):
          target = tags if fn == 2 else geometry
          if fw == 2:
            target.extend(integers(fv))
          elif fw == 0:
            target.append(fv)
        elif fn == 3 and fw == 0:
          geometry_type = fv
      if len(tags) % 2:
        raise ValueError("Unpaired MVT tags")
      properties = {}
      for i in range(0, len(tags), 2):
        if tags[i] >= len(keys) or tags[i + 1] >= len(values):
          raise ValueError("MVT tag index out of bounds")
        properties[keys[tags[i]]] = values[tags[i + 1]]
      features.append((geometry_type, properties, geometry))
    yield name, extent, features


def number(value, default: float = 0.0) -> float:
  return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def decode_mapbox(data: bytes) -> dm.TileFeatures:
  tile = dm.TileFeatures()
  for name, extent, features in layers(data, {'water', 'waterway', 'landuse', 'landuse_overlay', 'road', 'building'}):
    for geometry_type, properties, geometry in features:
      if name == 'water' and geometry_type == 3:
        tile.areas.append((dm.WATER, [r / extent for r in decode_rings(geometry)]))
      elif name in ('landuse', 'landuse_overlay') and geometry_type == 3 and properties.get('class') in MAPBOX_AREAS:
        tile.areas.append((MAPBOX_AREAS[properties['class']], [r / extent for r in decode_rings(geometry)]))
      elif name == 'waterway' and geometry_type == 2 and properties.get('class') in WATERWAYS:
        tile.lines.extend((dm.WATERWAY, line / extent, 0, '') for line in decode_lines(geometry))
      elif name == 'road' and geometry_type == 2 and properties.get('class') in MAPBOX_ROADS:
        structure = properties.get('structure')
        level = 1 if structure == 'bridge' else -1 if structure == 'tunnel' else 0
        road_name = properties.get('name')
        road_name = road_name if isinstance(road_name, str) else ''
        tile.lines.extend((MAPBOX_ROADS[properties['class']], line / extent, level, road_name) for line in decode_lines(geometry))
      elif name == 'building' and geometry_type == 3:
        # as Mapbox's own styles: extrude 'false' marks an outline whose parts (with their own heights) are drawn instead
        if properties.get('underground') == 'true' or properties.get('extrude') == 'false':
          continue
        rings = [r / extent for r in decode_rings(geometry)]
        if rings:
          tile.buildings.append((rings, number(properties.get('height')), number(properties.get('min_height'))))
  return tile


def decode_protomaps(data: bytes) -> dm.TileFeatures:
  tile = dm.TileFeatures()
  for name, extent, features in layers(data, {'water', 'landuse', 'landcover', 'roads', 'buildings', 'transit'}):
    for geometry_type, properties, geometry in features:
      kind = properties.get('kind', '')
      if name == 'water':
        if geometry_type == 3:
          tile.areas.append((dm.WATER, [r / extent for r in decode_rings(geometry)]))
        elif geometry_type == 2 and kind in WATERWAYS:
          tile.lines.extend((dm.WATERWAY, line / extent, 0, '') for line in decode_lines(geometry))
      elif name in ('landuse', 'landcover') and geometry_type == 3 and kind in PROTOMAPS_AREAS:
        tile.areas.append((PROTOMAPS_AREAS[kind], [r / extent for r in decode_rings(geometry)]))
      elif name == 'roads' and geometry_type == 2:
        detail = properties.get('kind_detail', '')
        if detail in HIDDEN_DETAILS or kind == 'path':
          continue
        style = PROTOMAPS_DETAILS.get(detail, PROTOMAPS_KINDS.get(kind))
        if style is None:
          continue
        level = 1 if properties.get('is_bridge') is True else -1 if properties.get('is_tunnel') is True else 0
        road_name = properties.get('name')
        road_name = road_name if isinstance(road_name, str) else ''
        tile.lines.extend((style, line / extent, level, road_name) for line in decode_lines(geometry))
      elif name == 'transit' and geometry_type == 2 and kind == 'rail' and properties.get('kind_detail', 'rail') == 'rail':
        tile.lines.extend((dm.RAIL, line / extent, 0, '') for line in decode_lines(geometry))
      elif name == 'buildings' and geometry_type == 3:
        rings = [r / extent for r in decode_rings(geometry)]
        if rings:
          tile.buildings.append((rings, number(properties.get('height')), number(properties.get('min_height'))))
  return tile


def from_mapd(roads) -> dm.TileFeatures:
  """mapd's offline maps: roads without names (mapd_offline.MapdTiles.get), no buildings or areas"""
  tile = dm.TileFeatures()
  for road in roads:
    style = MAPD_DETAILS.get(road.detail)
    if style is not None:
      tile.lines.append((style, road.points, 1 if road.bridge else -1 if road.tunnel else 0, ''))
  return tile
