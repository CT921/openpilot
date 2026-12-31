"""TOP: where navigation gets its routes and its map, so it also works without comma prime.

Routes (navd): comma's server, as upstream. Once comma refuses one (no prime), the user's own Mapbox token
(NavMapboxToken, entered on the opview /nav page) asks Mapbox directly. MAPBOX_TOKEN in the environment stays navd's
override, as upstream.

Map (mapsd), the first one there is:
  1. an offline PMTiles archive on the device (offline_map_path(), a Protomaps basemap extract: no network at all),
  2. comma's hosted archive (upstream's RemoteTiles),
  3. mapd's offline maps (the country or state picked under Offline maps, mapd_offline.py: no network or token),
  4. Mapbox's vector tiles with the user's token, read as the Protomaps roads the renderer draws.
The comma 3 / 3X panel's map (navmapd, MapSources(detail=True)) takes Mapbox's before mapd's: mapd's have the roads and
their names, no buildings, water or parks. What Mapbox doesn't give (no network, the token refused) is mapd's there too.
"""
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import requests

from openpilot.common.api import API_HOST
from openpilot.common.hardware import PC
from openpilot.common.hardware.hw import Paths
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.navigation.pmtiles import PMTiles
from openpilot.selfdrive.navigation.tiles import RemoteTiles
from openpilot.selfdrive.navigation.vector_tile import Road, decode_lines, decode_value, fields, integers
from openpilot.top.selfdrive.navigation.mapd_offline import MapdTiles, mapd_maps_present

TOKEN_PARAM = "NavMapboxToken"
MAPBOX_HOST = "https://api.mapbox.com"
COMMA_NAV_HOST = API_HOST.rstrip('/') + '/v1/nav'
TOKEN_RE = re.compile(r"pk\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")  # a public token: secret (sk.) ones aren't needed
REFUSED = (401, 402, 403)

# Mapbox's names for the device's languages where they differ: an unknown code gives English instructions
MAPBOX_LANGUAGES = {"zh-CHT": "zh-TW", "zh-CHS": "zh-CN"}

TILE_URL = MAPBOX_HOST + "/v4/mapbox.mapbox-streets-v8/{z}/{x}/{y}.vector.pbf"
TILE_MAX_ZOOM = 16
TILE_TIMEOUT = 10
# bytes a tile may have: Mapbox Streets' are tens to hundreds of KB. Past it the answer isn't one (read no further: the
# prefetch reads PREFETCH_JOBS at once)
MAX_TILE_BYTES = 4 << 20
TILE_CHUNK = 64 * 1024
TILE_CACHE_LIMIT = 64 * 1024 * 1024
PREFETCH_JOBS = 4


def navigation_root() -> Path:
  """Where upstream keeps comma's map cache too"""
  return Path(Paths.comma_home() if PC else '/data') / 'navigation'


def offline_map_path() -> Path:
  return navigation_root() / 'offline.pmtiles'


def valid_token(token: object) -> bool:
  return isinstance(token, str) and TOKEN_RE.fullmatch(token) is not None


def user_token(params) -> str | None:
  """The user's Mapbox token, or None (none, or not a public token)"""
  try:
    token = params.get(TOKEN_PARAM)
  except Exception:
    return None
  if isinstance(token, bytes):
    token = token.decode('utf-8', 'replace')
  token = token.strip() if isinstance(token, str) else None
  return token if valid_token(token) else None


def mask_token(token: str | None) -> str:
  """For showing which token is set: pk.abcd…wxyz"""
  return f"{token[:7]}…{token[-4:]}" if token else ""


def mapbox_language(setting: str | None) -> str | None:
  """The Directions API's language for the device's LanguageSetting (main_zh-CHT): upstream passed zh-CHT, which Mapbox
  doesn't know, so the instructions came in English"""
  if not setting:
    return None
  lang = setting.replace('main_', '')
  return MAPBOX_LANGUAGES.get(lang, lang)


class RouteSource:
  """navd's route server and token: comma's, until comma refuses one and the user has a Mapbox token"""

  def __init__(self, params, api, env_token: str | None):
    self.params = params
    self.api = api  # comma's Api, None with MAPBOX_TOKEN
    self.env_token = env_token
    self.comma_refused = False

  def endpoint(self) -> tuple[str, str]:
    if self.env_token is not None:
      return MAPBOX_HOST, self.env_token
    own = user_token(self.params)
    if own is not None and (self.comma_refused or self.api is None):
      return MAPBOX_HOST, own
    return COMMA_NAV_HOST, self.api.get_token()

  def refused(self, host: str, status: int) -> bool:
    """comma refused the route (no prime): True when there's a token of the user's to ask Mapbox with now"""
    if host != COMMA_NAV_HOST or status not in REFUSED:
      return False
    self.comma_refused = True
    return user_token(self.params) is not None


# *** map tiles ***

class LocalTiles:
  """An archive on the device's disk, as a PMTiles source"""

  def __init__(self, path: Path):
    self.fd = os.open(path, os.O_RDONLY)
    self.size = os.fstat(self.fd).st_size

  def read(self, offset: int, length: int) -> bytes:
    return os.pread(self.fd, length, offset)

  def prefetch(self, ranges) -> None:
    pass

  def close(self) -> None:
    if self.fd >= 0:
      os.close(self.fd)
      self.fd = -1


# Mapbox Streets v8 road classes as the Protomaps kind and kind_detail the renderer styles (renderer.road_style)
MAPBOX_CLASSES = {
  'motorway': ('highway', 'motorway'), 'trunk': ('highway', 'trunk'), 'primary': ('major_road', 'primary'),
  'secondary': ('major_road', 'secondary'), 'tertiary': ('major_road', 'tertiary'),
  'motorway_link': ('highway', 'motorway_link'), 'trunk_link': ('highway', 'trunk_link'),
  'primary_link': ('major_road', 'primary_link'), 'secondary_link': ('major_road', 'secondary_link'),
  'tertiary_link': ('major_road', 'tertiary_link'),
  'street': ('minor_road', 'residential'), 'street_limited': ('minor_road', 'residential'),
  'service': ('minor_road', 'service'), 'track': ('minor_road', 'track'),
}
SERVICE_TYPES = {'service:driveway': 'driveway', 'service:parking_aisle': 'parking_aisle', 'service:alley': 'alley'}


def read_limited(response, limit: int) -> bytes:
  """a streamed answer's body, OSError past limit bytes (read no further)"""
  data = bytearray()
  try:
    for chunk in response.iter_content(TILE_CHUNK):
      data += chunk
      if len(data) > limit:
        raise OSError(f"Mapbox tile past {limit} bytes")
  except requests.RequestException as e:
    raise OSError(f"Mapbox tile request failed ({type(e).__name__})") from None
  return bytes(data)


def decode_mapbox_roads(data: bytes) -> list[Road]:
  """The drivable roads of a Mapbox Streets v8 tile ('road' layer), as the renderer's Protomaps roads"""
  roads = []
  for number, wire, layer in fields(data):
    if number != 3 or wire != 2:
      continue
    layer_fields = list(fields(layer))
    if next((v.decode('utf-8') for n, w, v in layer_fields if n == 1 and w == 2), '') != 'road':
      continue
    extent = next((v for n, w, v in layer_fields if n == 5 and w == 0), 4096)
    if extent <= 0:
      raise ValueError("Unsupported MVT road layer")
    keys = [v.decode('utf-8') for n, w, v in layer_fields if n == 3 and w == 2]
    values = [decode_value(v) for n, w, v in layer_fields if n == 4 and w == 2]
    for n, w, feature in layer_fields:
      if n != 2 or w != 2:
        continue
      tags, geometry, geometry_type = [], [], 0
      for fn, fw, fv in fields(feature):
        if fn in (2, 4):
          target = tags if fn == 2 else geometry
          if fw == 2:
            target.extend(integers(fv))
          elif fw == 0:
            target.append(fv)
        elif fn == 3 and fw == 0:
          geometry_type = fv
      if geometry_type != 2:  # signals, crossings: points
        continue
      if len(tags) % 2:
        raise ValueError("Unpaired MVT tags")
      properties = {}
      for i in range(0, len(tags), 2):
        if tags[i] >= len(keys) or tags[i + 1] >= len(values):
          raise ValueError("MVT tag index out of bounds")
        properties[keys[tags[i]]] = values[tags[i + 1]]
      road_class = properties.get('class')
      if road_class not in MAPBOX_CLASSES:  # paths, rail, ferries, construction
        continue
      kind, detail = MAPBOX_CLASSES[road_class]
      road_type = properties.get('type')
      if road_class == 'service':
        detail = SERVICE_TYPES.get(road_type, 'service')
      elif road_class in ('street', 'street_limited') and road_type in ('residential', 'unclassified', 'living_street'):
        detail = road_type
      structure = properties.get('structure')
      roads.extend(Road(points / extent, kind, detail, structure == 'tunnel', structure == 'bridge') for points in decode_lines(geometry))
  return roads


class MapboxRefused(OSError):
  pass


class NotOnDisk(OSError):
  """what the network would have to be asked for, with disk_only"""


_reading = threading.local()


@contextmanager
def disk_only():
  """on this thread, comma's and Mapbox's tiles only as far as they're on the disk: NotOnDisk instead of asking the network, which without one
  takes 10 s and more to say so"""
  _reading.disk_only = True
  try:
    yield
  finally:
    _reading.disk_only = False


def reading_disk_only() -> bool:
  return getattr(_reading, 'disk_only', False)


class CommaTiles(RemoteTiles):
  """comma's hosted archive, read from the disk on one thread (disk_only) while another fetches"""

  def _store(self, offset: int, data: bytes):
    path = self.cache / f'{offset}-{len(data)}'
    tmp = path.with_name(f'{path.name}.{id(data)}.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, path)  # not half of it to the other thread

  def read(self, offset: int, length: int) -> bytes:
    if not reading_disk_only():
      return super().read(offset, length)
    path = self.cache / f'{offset}-{length}'
    try:
      data = path.read_bytes()
    except FileNotFoundError:
      raise NotOnDisk from None
    if len(data) != length:
      path.unlink(missing_ok=True)  # prefetch() goes by its name
      raise NotOnDisk
    return data


class MapboxTiles:
  """Mapbox Streets vector tiles with the user's token, as the renderer's archive: get(z, x, y), prefetch, close and
  the roads in them (decode_roads, which the renderer takes from its archive when there's one). Cached on disk,
  least recently used out past TILE_CACHE_LIMIT. A tile Mapbox has none of (404, the sea) is an empty one."""
  min_zoom = 0
  max_zoom = TILE_MAX_ZOOM

  def __init__(self, token: str, cache: Path | None = None, session=None):
    self.token = token
    self.cache = cache or navigation_root() / 'mapbox'
    self.cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    self.session = session or requests.Session()

  @staticmethod
  def decode_roads(data: bytes) -> list[Road]:
    return decode_mapbox_roads(data)

  def _path(self, z: int, x: int, y: int) -> Path:
    return self.cache / f'{z}-{x}-{y}.pbf'

  def _fetch(self, z: int, x: int, y: int) -> bytes:
    try:
      response = self.session.get(TILE_URL.format(z=z, x=x, y=y), params={'access_token': self.token}, timeout=TILE_TIMEOUT,
                                  stream=True)
    except requests.RequestException as e:
      raise OSError(f"Mapbox tile request failed ({type(e).__name__})") from None  # the URL has the token
    try:
      if response.status_code == 404:
        return b''
      if response.status_code in REFUSED:
        raise MapboxRefused(f"Mapbox refused the token ({response.status_code})")
      if response.status_code != 200:
        raise OSError(f"Mapbox tile request failed ({response.status_code})")
      return read_limited(response, MAX_TILE_BYTES)
    finally:
      response.close()

  def get(self, z: int, x: int, y: int) -> bytes | None:
    if not self.min_zoom <= z <= self.max_zoom:
      return None
    path = self._path(z, x, y)
    try:
      data = path.read_bytes()
      os.utime(path)  # recently used
      return data
    except FileNotFoundError:
      if reading_disk_only():
        raise NotOnDisk from None
    data = self._fetch(z, x, y)
    self._store(path, data)
    self._trim()
    return data

  def _store(self, path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + f'.{os.getpid()}.{id(data)}.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, path)

  def prefetch(self, tiles) -> None:
    """Fetch the (z, x, y) tiles not cached yet, a few at a time"""
    missing = [t for t in set(tiles) if self.min_zoom <= t[0] <= self.max_zoom and not self._path(*t).exists()]
    if not missing:
      return
    with ThreadPoolExecutor(PREFETCH_JOBS) as pool:
      for tile, data in zip(missing, pool.map(lambda t: self._fetch(*t), missing), strict=True):
        self._store(self._path(*tile), data)
    self._trim()

  def _trim(self) -> None:
    files = []
    for cached in self.cache.iterdir():
      if cached.suffix == '.pbf':
        try:
          stat = cached.stat()
        except FileNotFoundError:
          continue
        files.append((stat.st_mtime, stat.st_size, cached))
    size = sum(s for _, s, _ in files)
    for _, cached_size, cached in sorted(files):
      if size <= TILE_CACHE_LIMIT:
        break
      cached.unlink(missing_ok=True)
      size -= cached_size

  def close(self) -> None:
    self.session.close()


class MapSources:
  """mapsd's map: offline archive, comma's, mapd's offline maps, Mapbox's (see the module docstring). comma failing
  once with one of the last two there, that one for the rest of the drive (comma reports no reason: a refusal and a
  dropped connection look the same)"""

  def __init__(self, params=None, detail: bool = False):
    self._params = params
    self.detail = detail  # Mapbox before mapd (navmapd: buildings, water and parks)
    self.comma_failed = False
    self.refused_token: str | None = None  # by Mapbox: mapd's maps before it from then on, with detail too
    self.name = ''  # the source in use: 'offline', 'comma', 'mapd' or 'mapbox'

  @property
  def params(self):
    if self._params is None:
      from openpilot.common.params import Params
      self._params = Params()
    return self._params

  def open(self):
    path = offline_map_path()
    if path.is_file():
      try:
        archive = PMTiles(LocalTiles(path))
        self.name = 'offline'
        return archive
      except (OSError, ValueError):
        cloudlog.exception('navigation: the offline map is unreadable')
    token = user_token(self.params)
    mapd = mapd_maps_present()  # TOP: the OSM maps picked under Offline maps, no network or token needed
    use_mapd = mapd and (token is None or not self.detail or token == self.refused_token)
    if not (self.comma_failed and (mapd or token is not None)):
      try:
        archive = PMTiles(CommaTiles())
        self.name = 'comma'
        return archive
      except OSError:
        if not mapd and token is None:
          raise
        self.comma_failed = True
        cloudlog.warning(f"navigation: no map from comma, using {'mapd' if use_mapd else 'Mapbox'}'s")
    if use_mapd:
      self.name = 'mapd'
      return MapdTiles()
    assert token is not None
    self.name = 'mapbox'
    return MapboxTiles(token)

  def refused(self) -> None:
    """Mapbox refused the token there is"""
    self.refused_token = user_token(self.params)
