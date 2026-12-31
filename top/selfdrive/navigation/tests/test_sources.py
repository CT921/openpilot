"""TOP: navigation without comma prime: the route and map sources (top/selfdrive/navigation/sources.py)"""
import re
import tempfile
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import requests

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.navigation import navd
from openpilot.selfdrive.navigation.pmtiles import PMTiles
from openpilot.selfdrive.navigation.renderer import MAJOR, MINOR, STREET, TRACK, MapRenderer, road_style
from openpilot.selfdrive.navigation.mapsd import RETRY_SECONDS, MapsD
from openpilot.selfdrive.navigation.tests.test_navigation import (TileServerCase, field, make_archive, mapbox_response, road_tile, route_engine,
                                                                  varint)
from openpilot.top.selfdrive.navigation import sources
from openpilot.top.selfdrive.navigation.sources import (COMMA_NAV_HOST, MAPBOX_HOST, CommaTiles, LocalTiles, MapboxRefused, MapboxTiles, MapSources,
                                                         NotOnDisk, RouteSource, decode_mapbox_roads, disk_only, mapbox_language, mask_token,
                                                         user_token, valid_token)

TOKEN = "pk.eyJ1IjoidG9wIiwiYSI6ImNsdGVzdCJ9.abcdefghijklmnopqrstuv"


class FakeParams:
  def __init__(self, **values):
    self.values = values

  def get(self, key, block=False, return_default=False):
    return self.values.get(key)

  def get_bool(self, key, block=False):
    return bool(self.values.get(key))

  def put(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


def mapbox_tile(features, extent=4096):
  """A Mapbox Streets road layer: features as (properties, geometry commands, geometry type)"""
  keys, values, encoded = [], [], b''
  for props, commands, geometry_type in features:
    tags = []
    for k, v in props.items():
      if k not in keys:
        keys.append(k)
      if v not in values:
        values.append(v)
      tags += [keys.index(k), values.index(v)]
    encoded += field(2, field(2, b''.join(varint(t) for t in tags)) + field(3, geometry_type) +
                     field(4, b''.join(varint(c) for c in commands)))
  layer = field(15, 2) + field(1, b'road') + encoded + b''.join(field(3, k.encode()) for k in keys)
  layer += b''.join(field(4, field(1, v.encode())) for v in values) + field(5, extent)
  return field(3, field(1, b'building')) + field(3, layer)


LINE = [9, 0, 0, 10, 4096, 0]  # (0, 0) to (2048, 0)


class TestTokensAndLanguage(OpenpilotTestCase):
  def test_tokens(self):
    assert valid_token(TOKEN)
    for bad in ("", "sk.abcdefghijklmnop.abcdefghijklmnop", "pk.short.x", "pk.abc def.ghi", None, 12, TOKEN + "\n" + TOKEN):
      assert not valid_token(bad), bad
    assert user_token(FakeParams(NavMapboxToken=f"  {TOKEN}\n")) == TOKEN
    assert user_token(FakeParams(NavMapboxToken=TOKEN.encode())) == TOKEN
    assert user_token(FakeParams(NavMapboxToken="sk.secret.secret")) is None
    assert user_token(FakeParams()) is None
    broken = mock.Mock()
    broken.get.side_effect = OSError
    assert user_token(broken) is None
    assert mask_token(TOKEN) == "pk.eyJ1…stuv" and TOKEN not in mask_token(TOKEN) and mask_token(None) == ""

  def test_language(self):
    # upstream passed zh-CHT, which Mapbox doesn't know: English instructions
    assert mapbox_language("main_zh-CHT") == "zh-TW"
    assert mapbox_language("main_zh-CHS") == "zh-CN"
    assert mapbox_language("main_ja") == "ja" and mapbox_language("main_en") == "en"
    assert mapbox_language(None) is None and mapbox_language("") is None


class TestRouteSource(OpenpilotTestCase):
  def setUp(self):
    self.api = mock.Mock()
    self.api.get_token.return_value = "comma-jwt"

  def test_comma_until_refused(self):
    params = FakeParams(NavMapboxToken=TOKEN)
    source = RouteSource(params, self.api, None)
    assert source.endpoint() == (COMMA_NAV_HOST, "comma-jwt")
    assert not source.refused(COMMA_NAV_HOST, 500) and not source.refused(MAPBOX_HOST, 401)
    assert source.endpoint() == (COMMA_NAV_HOST, "comma-jwt")
    assert source.refused(COMMA_NAV_HOST, 403)  # no prime: Mapbox with the token, from now on
    assert source.endpoint() == (MAPBOX_HOST, TOKEN)

  def test_refused_without_token(self):
    source = RouteSource(FakeParams(), self.api, None)
    assert not source.refused(COMMA_NAV_HOST, 401)
    assert source.endpoint() == (COMMA_NAV_HOST, "comma-jwt")  # nothing else to ask

  def test_environment_token(self):
    source = RouteSource(FakeParams(NavMapboxToken=TOKEN), None, "pk.env")
    assert source.endpoint() == (MAPBOX_HOST, "pk.env")


class TestNavdRoutes(OpenpilotTestCase):
  """navd asking comma, then Mapbox with the user's token (top/selfdrive/navigation/sources.py RouteSource)"""

  def engine(self, **values):
    sm = mock.MagicMock()
    engine = route_engine(sm, mock.MagicMock(), {"NavDestination": {"latitude": 0, "longitude": 0.002}, **values})
    engine.last_position, engine.last_bearing = (0, 0), 90
    return engine

  def steps(self):
    return [{'geometry': {'coordinates': [[0, 0], [0.002, 0]]}, 'distance': 222, 'duration': 20, 'bannerInstructions': []}]

  def test_refused_then_mapbox(self):
    engine = self.engine(NavMapboxToken=TOKEN, LanguageSetting="main_zh-CHT")
    refused = mock.MagicMock(status_code=403)
    with mock.patch('requests.get', side_effect=[refused, mapbox_response(self.steps())]) as get:
      engine.calculate_route((0.002, 0))
    assert engine.route is not None
    (first, first_kw), (second, second_kw) = [(c.args[0], c.kwargs) for c in get.call_args_list]
    assert first.startswith(COMMA_NAV_HOST) and first_kw['params']['access_token'] == 'test-token'
    assert second.startswith(MAPBOX_HOST + '/directions/v5/') and second_kw['params']['access_token'] == TOKEN
    assert second_kw['params']['language'] == 'zh-TW'
    with mock.patch('requests.get', return_value=mapbox_response(self.steps())) as get:
      engine.calculate_route((0.002, 0))  # straight to Mapbox now
    assert get.call_count == 1 and get.call_args.args[0].startswith(MAPBOX_HOST)

  def test_refused_without_token(self):
    engine = self.engine()
    with mock.patch('requests.get', return_value=mock.MagicMock(status_code=401, text='no prime')) as get:
      engine.calculate_route((0.002, 0))
    assert get.call_count == 1 and engine.route is None

  def test_token_not_logged(self):
    # requests' errors carry the URL, the token in it: logged by type only
    engine = self.engine(NavMapboxToken=TOKEN)
    engine.source.comma_refused = True
    error = requests.ConnectionError(f"Max retries exceeded with url: /directions?access_token={TOKEN}")
    with mock.patch('requests.get', side_effect=error), mock.patch.object(navd, 'cloudlog') as log:
      engine.calculate_route((0.002, 0))
    assert engine.route is None
    logged = repr(log.mock_calls)
    assert TOKEN not in logged and 'ConnectionError' in logged
    with mock.patch('requests.get', return_value=mock.MagicMock(status_code=500, text='server error')), \
         mock.patch.object(navd, 'cloudlog') as log:
      engine.calculate_route((0.002, 0))
    assert engine.route is None and TOKEN not in repr(log.mock_calls)


class TestMapboxRoads(OpenpilotTestCase):
  def test_classes(self):
    tile = mapbox_tile([
      ({'class': 'motorway', 'structure': 'bridge'}, LINE, 2),
      ({'class': 'street', 'type': 'living_street'}, LINE, 2),
      ({'class': 'street_limited'}, LINE, 2),
      ({'class': 'service', 'type': 'service:driveway', 'structure': 'tunnel'}, LINE, 2),
      ({'class': 'secondary_link'}, LINE, 2),
      ({'class': 'motorway_link'}, LINE, 2),
      ({'class': 'track'}, LINE, 2),
      ({'class': 'path'}, LINE, 2),  # not a road for a car
      ({'class': 'major_rail'}, LINE, 2),
      ({'class': 'traffic_signals'}, [9, 100, 100], 1),  # a point
    ])
    roads = decode_mapbox_roads(tile)
    assert [(r.kind, r.detail) for r in roads] == [('highway', 'motorway'), ('minor_road', 'living_street'), ('minor_road', 'residential'),
                                                   ('minor_road', 'driveway'), ('major_road', 'secondary_link'),
                                                   ('highway', 'motorway_link'), ('minor_road', 'track')]
    assert [road_style(r) for r in roads] == [MAJOR, STREET, STREET, MINOR, MINOR, STREET, TRACK]
    assert roads[0].bridge and not roads[0].tunnel and roads[3].tunnel
    np.testing.assert_allclose(roads[0].points, [[0, 0], [0.5, 0]])

  def test_no_road_layer(self):
    assert decode_mapbox_roads(field(3, field(1, b'water'))) == []
    assert decode_mapbox_roads(b'') == []


class FakeSession:
  def __init__(self, responses):
    self.responses = responses  # (z, x, y) -> status, content or an exception
    self.calls = []

  def get(self, url, params=None, timeout=None, stream=False):
    assert stream, "a tile is read up to MAX_TILE_BYTES, not whole"
    self.calls.append((url, params))
    tile = re.search(r'/(\d+)/(\d+)/(\d+)\.vector\.pbf$', url)
    assert tile is not None, url
    z, x, y = (int(v) for v in tile.groups())
    result = self.responses.get((z, x, y), (404, b''))
    if isinstance(result, Exception):
      raise result
    return FakeResponse(*result)

  def close(self):
    pass


class FakeResponse:
  def __init__(self, status_code, content):
    self.status_code, self.content, self.read, self.closed = status_code, content, 0, False

  def iter_content(self, chunk_size):
    for i in range(0, len(self.content), chunk_size):
      self.read += chunk_size
      yield self.content[i:i + chunk_size]

  def close(self):
    self.closed = True


class TestMapboxTiles(OpenpilotTestCase):
  def setUp(self):
    self.dir = Path(tempfile.mkdtemp())

  def tiles(self, responses):
    session = FakeSession(responses)
    return MapboxTiles(TOKEN, self.dir / 'mapbox', session), session

  def test_fetch_and_cache(self):
    tile = mapbox_tile([({'class': 'primary'}, LINE, 2)])
    archive, session = self.tiles({(15, 1, 2): (200, tile)})
    assert archive.get(15, 1, 2) == tile
    assert archive.get(15, 1, 2) == tile and len(session.calls) == 1  # from the cache
    assert session.calls[0][1] == {'access_token': TOKEN} and TOKEN not in session.calls[0][0]
    assert archive.get(15, 9, 9) == b'' and archive.decode_roads(b'') == []  # none there (the sea): empty, not missing
    assert archive.get(17, 1, 2) is None  # past Mapbox's zoom

  def test_disk_only(self):
    # navmapd reads what's there on one thread, and asks for the rest on another (TileLoader)
    tile = mapbox_tile([({'class': 'primary'}, LINE, 2)])
    archive, session = self.tiles({(15, 1, 2): (200, tile)})
    with disk_only():
      for missing in ((15, 1, 2), (15, 9, 9)):
        with self.assertRaises(NotOnDisk):
          archive.get(*missing)
      assert archive.get(17, 1, 2) is None and not session.calls
    archive.prefetch([(15, 1, 2), (15, 9, 9)])
    with disk_only():
      assert archive.get(15, 1, 2) == tile and archive.get(15, 9, 9) == b'' and len(session.calls) == 2
    with self.assertRaises(ZeroDivisionError), disk_only():
      raise ZeroDivisionError
    assert not sources.reading_disk_only()

  def test_errors(self):
    archive, _ = self.tiles({(15, 0, 0): (401, b''), (15, 0, 1): (500, b''),
                             (15, 0, 2): requests.ConnectionError(f"url: ...?access_token={TOKEN}")})
    with self.assertRaises(MapboxRefused):
      archive.get(15, 0, 0)
    with self.assertRaisesRegex(OSError, '500'):
      archive.get(15, 0, 1)
    with self.assertRaises(OSError) as e:
      archive.get(15, 0, 2)
    assert TOKEN not in str(e.exception) and 'ConnectionError' in str(e.exception)
    assert not list((self.dir / 'mapbox').glob('*.pbf'))  # nothing cached from a failure

  def test_too_big(self):
    big = bytes(sources.MAX_TILE_BYTES + 1)
    archive, session = self.tiles({(15, 0, 0): (200, big), (15, 0, 1): (200, big[:-1])})
    response = FakeResponse(200, big)
    session.get = lambda *args, **kwargs: response
    with self.assertRaisesRegex(OSError, 'past'):
      archive.get(15, 0, 0)
    assert response.closed and response.read <= sources.MAX_TILE_BYTES + sources.TILE_CHUNK  # read no further
    assert not list((self.dir / 'mapbox').glob('*.pbf'))
    del session.get
    assert archive.get(15, 0, 1) == big[:-1]  # up to it is a tile

  def test_prefetch_and_trim(self):
    tile = mapbox_tile([({'class': 'primary'}, LINE, 2)])
    archive, session = self.tiles({(15, x, 0): (200, tile) for x in range(6)})
    archive.get(15, 0, 0)
    archive.prefetch([(15, x, 0) for x in range(6)] + [(15, 1, 0)])
    assert len(session.calls) == 6  # each missing tile once
    with mock.patch.object(sources, 'TILE_CACHE_LIMIT', 3 * len(tile)):
      archive._trim()
    assert len(list((self.dir / 'mapbox').glob('*.pbf'))) == 3

  def test_renderer_draws_mapbox_roads(self):
    # the renderer takes the roads from the archive's own decoder
    vertical = [9, 4096, 0, 10, 0, 8192]  # (2048, 0) to (2048, 4096)
    tile = mapbox_tile([({'class': 'street', 'type': 'residential'}, vertical, 2)])
    archive, _ = self.tiles({})
    archive.max_zoom = 0  # one tile for the world, as the upstream rendering tests
    with mock.patch.object(archive, 'get', return_value=tile):
      renderer = MapRenderer(archive)
      image, valid = renderer.render(0, 0, 0, np.array([[0, -0.001], [0, 0.001]]))
    assert valid and (image[100, 128], image[100, 131]) == (128, 255)  # the route over the road


class TestMapSources(OpenpilotTestCase):
  def setUp(self):
    self.dir = Path(tempfile.mkdtemp())
    self.enterContext(mock.patch.object(sources, 'navigation_root', return_value=self.dir))
    self.enterContext(mock.patch.object(sources, 'mapd_maps_present', return_value=False))  # test_mapd_offline.py has them

  def test_offline_first(self):
    (self.dir / 'offline.pmtiles').write_bytes(make_archive())
    with mock.patch.object(sources, 'CommaTiles') as remote:
      sources_ = MapSources(FakeParams(NavMapboxToken=TOKEN))
      with closing(sources_.open()) as archive:
        assert sources_.name == 'offline' and archive.get(0, 0, 0) == road_tile()
    remote.assert_not_called()

  def test_unreadable_offline_falls_back(self):
    (self.dir / 'offline.pmtiles').write_bytes(b'not a map')
    with mock.patch.object(sources, 'CommaTiles') as remote, mock.patch.object(sources, 'PMTiles', side_effect=[ValueError, 'comma']):
      sources_ = MapSources(FakeParams())
      assert sources_.open() == 'comma' and sources_.name == 'comma'
    remote.assert_called_once()

  def test_comma_then_mapbox(self):
    with mock.patch.object(sources, 'CommaTiles', side_effect=OSError('Unable to fetch map tiles')):
      with self.assertRaises(OSError):
        MapSources(FakeParams()).open()  # no token: as upstream, tried again later
      sources_ = MapSources(FakeParams(NavMapboxToken=TOKEN))
      archive = sources_.open()
      assert isinstance(archive, MapboxTiles) and sources_.name == 'mapbox' and archive.token == TOKEN
    with mock.patch.object(sources, 'CommaTiles') as remote:
      assert isinstance(sources_.open(), MapboxTiles)  # the rest of the drive on Mapbox
    remote.assert_not_called()

  def test_comma_when_it_works(self):
    with mock.patch.object(sources, 'CommaTiles'), mock.patch.object(sources, 'PMTiles', return_value='comma archive'):
      sources_ = MapSources(FakeParams(NavMapboxToken=TOKEN))
      assert sources_.open() == 'comma archive' and sources_.name == 'comma'


class FakeSM:
  """mapsd's inputs: a north-south route through the origin, and a GPS fix there"""
  def __init__(self):
    self.updated = {'navRoute': True}
    self.alive = {'carState': False}
    self.valid = {'carState': False, 'gpsLocation': False, 'gpsLocationExternal': True}
    self.recv_time = {'gpsLocation': 0.0, 'gpsLocationExternal': 0.0}
    self.logMonoTime = {'gpsLocation': 0, 'gpsLocationExternal': 123}
    self.data = {'navRoute': SimpleNamespace(coordinates=[SimpleNamespace(longitude=0.0, latitude=lat) for lat in (-0.01, 0.01)]),
                 'gpsLocationExternal': SimpleNamespace(hasFix=True, longitude=0.0, latitude=0.0, bearingDeg=0.0, speed=0.0, horizontalAccuracy=3.0,
                                                        speedAccuracy=0.5),
                 'gpsLocation': SimpleNamespace(hasFix=False)}

  def __getitem__(self, key):
    return self.data[key]


class TestCommaRefusesTheMap(TileServerCase):
  """mapsd on a device without prime: comma's tile service answers 403 (a C3X on 2026-12-20, routes too)"""

  def setUp(self):
    super().setUp()
    response = self.api.get.return_value
    response.status_code = 403
    response.raise_for_status.side_effect = requests.HTTPError("403 Client Error: Forbidden for url: .../nav/tiles")
    self.enterContext(mock.patch.object(sources, 'mapd_maps_present', return_value=False))  # no mapd maps either

  def update(self, mapsd):
    sm = FakeSM()
    sm.recv_time['gpsLocationExternal'] = time.monotonic()
    return mapsd.update(sm)

  def test_without_token(self):
    # as upstream: a black map, tried again later, mapsd running on
    mapsd = MapsD()
    self.addCleanup(mapsd.close)
    mapsd.sources = MapSources(FakeParams())
    image, timestamp = self.update(mapsd)
    assert not image.any() and not timestamp and mapsd.renderer is None
    assert mapsd.retry_at >= time.monotonic() + RETRY_SECONDS - 1
    self.update(mapsd)
    assert self.api.get.call_count == 1  # not before RETRY_SECONDS
    mapsd.retry_at = 0.0  # RETRY_SECONDS later
    self.update(mapsd)
    assert self.api.get.call_count == 2 and mapsd.renderer is None

  def test_with_token(self):
    mapsd = MapsD()
    self.addCleanup(mapsd.close)
    mapsd.sources = MapSources(FakeParams(NavMapboxToken=TOKEN))
    tile = mapbox_tile([({'class': 'street', 'type': 'residential'}, [9, 4096, 0, 10, 0, 8192], 2)])
    with mock.patch.object(MapboxTiles, 'max_zoom', 0), mock.patch.object(MapboxTiles, '_fetch', return_value=tile) as fetch, \
         mock.patch.object(sources, 'navigation_root', return_value=Path(self.directory.name) / 'navigation'):
      image, timestamp = self.update(mapsd)
    assert mapsd.sources.name == 'mapbox' and timestamp == 123
    assert (image[128, 128], image[128, 131]) == (128, 255)  # the route over the Mapbox road
    assert self.api.get.call_count == 1 and fetch.called
    assert not self.server.requests  # nothing from comma's archive


class TestCommaTiles(TileServerCase):
  """comma's archive, for navmapd: its tiles on the disk without asking the network"""

  def test_disk_only(self):
    for leaf in (False, True):
      self.server.archive = make_archive(leaf=leaf)
      self.server.etag = f'"leaf-{leaf}"'
      with closing(PMTiles(CommaTiles())) as archive:
        asked = len(self.server.requests)
        with disk_only(), self.assertRaises(NotOnDisk):  # the tile, or the directory that says where it is
          archive.get(0, 0, 0)
        with disk_only():
          assert archive.get(1, 0, 0) is None and len(self.server.requests) == asked  # not in the archive: known
        archive.prefetch([(0, 0, 0)])
        asked = len(self.server.requests)
        with disk_only():
          assert archive.get(0, 0, 0) == road_tile()
        # cut short by a power cut: asked for again, the file away (prefetch goes by its name)
        largest = max((p for p in self.cache.iterdir() if p.name != 'version'), key=lambda p: int(p.name.split('-')[0]))
        largest.write_bytes(b'x')
        with disk_only(), self.assertRaises(NotOnDisk):
          archive.get(0, 0, 0)
        assert not largest.exists() and len(self.server.requests) == asked
        assert archive.get(0, 0, 0) == road_tile() and len(self.server.requests) == asked + 1
        assert not list(self.cache.glob('*.tmp'))


class TestLocalTiles(OpenpilotTestCase):
  def test_reads(self):
    path = Path(tempfile.mkdtemp()) / 'offline.pmtiles'
    data = make_archive(leaf=True)
    path.write_bytes(data)
    source = LocalTiles(path)
    assert source.size == len(data) and source.read(3, 5) == data[3:8]
    source.prefetch([(0, 10)])
    source.close()
    source.close()  # twice is fine
