"""TOP: navmapd, the comma 3 / 3X navigation panel's map process (navmapd.py)"""
import math
import time
from types import SimpleNamespace
from typing import cast
from unittest import mock

import numpy as np

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.navigation import display_map as dm
from openpilot.top.selfdrive.navigation import navmapd
from openpilot.top.selfdrive.navigation.mapd_offline import MapdTiles
from openpilot.top.selfdrive.navigation.map_features import decode_mapbox, decode_protomaps, from_mapd
from openpilot.top.selfdrive.navigation.sources import MapboxRefused, MapboxTiles, MapSources
from openpilot.top.selfdrive.navigation.tests.test_display_map import LAT, LON, lon_lat, mercator

ROAD = np.array([(0.0, -500.0), (0.0, 1500.0)])  # meters east / north: a road north through the origin


def tile_features(z: int, x: int, y: int) -> dm.TileFeatures:
  """the road, in the fractions of a tile"""
  features = dm.TileFeatures()
  features.lines = [(dm.PRIMARY, mercator(ROAD) * (1 << z) - (x, y), 0, '中山北路')]
  return features


class FakeArchive:
  min_zoom, max_zoom = 0, 16

  def __init__(self):
    self.fail: set = set()
    self.empty: set = set()
    self.refuse = False
    self.prefetched: list[set] = []
    self.closed = False

  def get(self, z, x, y):
    if self.refuse:
      raise MapboxRefused("refused (401)")
    if (z, x, y) in self.fail:
      raise OSError("timed out")
    return b'' if (z, x, y) in self.empty else f'{z},{x},{y}'.encode()

  def prefetch(self, tiles):
    self.prefetched.append(set(tiles))

  def close(self):
    self.closed = True


class FakeSources:
  def __init__(self, archive):
    self.archive, self.name, self.opened = archive, 'fake', 0

  def open(self):
    self.opened += 1
    if self.archive is None:
      raise OSError("no map")
    return self.archive


def fake_decoder(archive):
  return lambda data: tile_features(*(int(v) for v in data.decode().split(',')))


def loader(archive) -> navmapd.TileLoader:
  return navmapd.TileLoader(cast(MapSources, FakeSources(archive)), start=False)  # stepped by hand


class FakeSM(dict):
  def __init__(self, route, longitude, latitude, speed=10.0, bearing=0.0, route_time=1000):
    super().__init__()
    self['navRoute'] = SimpleNamespace(coordinates=[SimpleNamespace(longitude=lon, latitude=lat) for lon, lat in route])
    self['gpsLocation'] = SimpleNamespace(hasFix=True, longitude=longitude, latitude=latitude, speed=speed, bearingDeg=bearing)
    self['gpsLocationExternal'] = SimpleNamespace(hasFix=False)
    self['carState'] = SimpleNamespace(vEgo=speed)
    self.updated = {'navRoute': True}
    self.valid = {'gpsLocation': True, 'gpsLocationExternal': False, 'carState': True}
    self.alive = {'carState': True}
    self.recv_time = {'gpsLocation': time.monotonic(), 'gpsLocationExternal': 0.0}
    self.logMonoTime = {'gpsLocation': 123456789, 'gpsLocationExternal': 0, 'navRoute': route_time, 'carState': 555}


class TestNavMapD(OpenpilotTestCase):
  def test_decoders(self):
    with mock.patch.object(MapboxTiles, '__init__', return_value=None):
      assert navmapd.decoder(MapboxTiles('pk.x')) is decode_mapbox
    assert navmapd.decoder(MapdTiles()) is from_mapd
    assert navmapd.decoder(object()) is decode_protomaps

  def test_source_order(self):
    # navmapd: Mapbox's map (buildings) before mapd's (roads only) with a token; mapsd keeps mapd's first
    params = SimpleNamespace(get=lambda key: 'pk.' + 'a' * 20 + '.' + 'b' * 20 if key == 'NavMapboxToken' else None)
    with mock.patch('openpilot.top.selfdrive.navigation.sources.offline_map_path', return_value=mock.Mock(is_file=lambda: False)), \
         mock.patch('openpilot.top.selfdrive.navigation.sources.mapd_maps_present', return_value=True), \
         mock.patch('openpilot.top.selfdrive.navigation.sources.RemoteTiles', side_effect=OSError("403")), \
         mock.patch('openpilot.top.selfdrive.navigation.sources.MapboxTiles') as mapbox, \
         mock.patch('openpilot.top.selfdrive.navigation.sources.MapdTiles') as mapd:
      detail = MapSources(params, detail=True)
      assert detail.open() is mapbox.return_value and detail.name == 'mapbox'
      plain = MapSources(params)
      assert plain.open() is mapd.return_value and plain.name == 'mapd'
      no_token = MapSources(SimpleNamespace(get=lambda key: None), detail=True)
      assert no_token.open() is mapd.return_value and no_token.name == 'mapd'

  def test_route_tiles(self):
    route = lon_lat([(0, 0), (0, 3000.0)])
    distance = np.array([0.0, 3000.0])
    tiles = navmapd.route_tiles(route, distance, 0.0, 1000.0, 15)
    start = mercator([(0, 0)])[0] * (1 << 15)
    end = mercator([(0, 3000.0)])[0] * (1 << 15)
    assert (15, int(start[0]), int(start[1])) in tiles and (15, int(end[0]), int(end[1])) not in tiles  # only the stretch
    assert all(z == 15 for z, _, _ in tiles) and 2 <= len(tiles) <= 12
    assert navmapd.route_tiles(route, distance, 2000.0, 1000.0, 15) == set()
    assert len(navmapd.route_tiles(route, distance, 0.0, 3000.0, 15)) > len(tiles)

  def test_loader(self):
    archive = FakeArchive()
    tiles = loader(archive)
    with mock.patch.object(navmapd, 'decoder', fake_decoder):
      assert tiles.zoom is None and tiles.step() and tiles.zoom == 15  # opened
      a, b, c = (15, 27400, 14000), (15, 27401, 14000), (15, 27402, 14000)
      archive.empty.add(b)
      archive.fail.add(c)
      tiles.want([a, b, c])
      assert tiles.step() and tiles.step()
      assert not tiles.step()  # the failing one: later
      ready = dict(tiles.ready([a, b, c]))
      assert isinstance(ready[a], dm.TilePart) and ready[b] is None and c not in ready  # b: nothing there
      assert c in tiles.failed
      tiles.failed[c] = 0.0  # time to try again
      archive.fail.clear()
      assert tiles.step() and dict(tiles.ready([c]))[c] is not None
      # the route's tiles a few at a time, after the wanted ones
      tiles.prefetch({(15, 27500 + i, 14000) for i in range(navmapd.PREFETCH_BATCH + 3)})
      assert tiles.step() and len(archive.prefetched[-1]) == navmapd.PREFETCH_BATCH
      assert tiles.step() and len(archive.prefetched[-1]) == 3 and not tiles.step()
      # Mapbox refusing the token: the map is closed, opened again later (another source, or a new token)
      tiles.want([(15, 1, 1)])
      archive.refuse = True
      assert not tiles.step() and archive.closed and tiles.zoom is None and tiles.ready([a]) == []
      assert not tiles.step()  # not right away
      tiles.retry_at = 0.0
      assert tiles.step() and tiles.zoom == 15
    no_map = loader(None)
    assert not no_map.step() and no_map.zoom is None and not no_map.step() and no_map.sources.opened == 1

  def test_update(self):
    archive = FakeArchive()
    tiles = loader(archive)
    nav = navmapd.NavMapD(tiles)
    route = lon_lat([(0, -100.0), (0, 1000.0)])
    here = lon_lat([(0, 0)])[0]
    with mock.patch.object(navmapd, 'decoder', fake_decoder):
      sm = FakeSM(route, *here)
      assert nav.update(sm) is None  # no map open yet
      tiles.step()
      sm.updated['navRoute'] = False
      assert nav.update(sm) is None  # no tile loaded yet
      assert tiles.prefetch_tiles  # the route's tiles asked for
      while tiles.wanted and any(t not in tiles.parts for t in tiles.wanted):
        assert tiles.step()
      result = nav.update(sm)
      assert result is not None
      frame, timestamp = result
      assert timestamp == 123456789 and nav.scene_tiles and nav.scale is not None
      camera = dm.Camera(LON, LAT, 0.0, nav.scale)
      x, y, _ = camera.project(np.array([0.0]), np.array([30.0]))
      assert tuple(frame.rgba[int(y[0]), int(x[0]), :3]) == tuple(dm.ROUTE)  # the rest of the route, from the car
      x, y, _ = camera.project(np.array([0.0]), np.array([-30.0]))
      assert tuple(frame.rgba[int(y[0]), int(x[0]), :3]) == dm.LINE_STYLES[dm.PRIMARY].fill  # behind the car: the road only
      assert frame.labels == []  # the only road is the route's: named above the map, not on it
      assert abs(nav.scale - dm.zoom_for_speed(10.0)) < 1e-9
      # standing still: the same frame again, not drawn again
      with mock.patch.object(nav.map, 'render', side_effect=AssertionError("drawn again")):
        again = nav.update(sm)
        assert again is not None and again[0] is frame
      moved = FakeSM(route, *lon_lat([(0, 5.0)])[0])
      moved.updated['navRoute'] = False
      newer = nav.update(moved)
      assert newer is not None and newer[0] is not frame  # moved on: a new frame

      # off the route: the map follows the car, headed where it goes
      east = lon_lat([(120.0, 0)])[0]
      nav.update(FakeSM(route, *east, speed=10.0, bearing=90.0))
      assert nav.bearing == 90.0
      nav.update(FakeSM(route, *east, speed=0.5, bearing=180.0))
      assert nav.bearing == 90.0  # standing: the GPS bearing is noise
      # no fix and no car speed: nothing
      lost = FakeSM(route, *here)
      lost.valid['gpsLocation'] = False
      lost.alive['carState'] = False
      assert nav.update(lost) is None
    nav.close()

  def test_map_always_on_without_a_route(self):
    # TOP (MapAlwaysOn): no route, the map where the fix is, headed where it goes; nothing without it on or without a fix
    archive = FakeArchive()
    tiles = loader(archive)
    nav = navmapd.NavMapD(tiles)
    here = lon_lat([(0, 0)])[0]
    with mock.patch.object(navmapd, 'decoder', fake_decoder):
      sm = FakeSM([], *here, speed=10.0, bearing=90.0)
      tiles.step()
      assert nav.update(sm) is None and not tiles.wanted  # off: no route, no map
      nav.free = True
      assert nav.update(sm) is None  # on: the fix's tiles asked for
      assert tiles.wanted and not tiles.prefetch_tiles  # no route to fetch ahead of
      while any(t not in tiles.parts for t in tiles.wanted):
        assert tiles.step()
      result = nav.update(sm)
      assert result is not None and result[1] == 123456789
      frame = result[0]
      assert frame.image.shape == (dm.FULL_FRAME_HEIGHT, dm.FULL_FRAME_WIDTH)  # the whole panel
      assert nav.bearing == 90.0 and nav.scale is not None and abs(nav.scale - dm.zoom_for_speed(10.0)) < 1e-9
      assert not (frame.rgba[..., :3] == np.array(dm.ROUTE, dtype=np.uint8)).all(axis=-1).any()  # no route drawn
      # standing: the GPS bearing is noise, the last one kept
      nav.update(FakeSM([], *here, speed=0.5, bearing=200.0))
      assert nav.bearing == 90.0
      # no fix: the map where the last fix left it (test_map_always_on_without_a_fix)
      lost = FakeSM([], *here)
      lost.valid['gpsLocation'] = False
      assert nav.update(lost) is not None
      # a route set: on it as before, the route drawn
      route = lon_lat([(0, -100.0), (0, 1000.0)])
      routed = FakeSM(route, *here, route_time=2000)
      while True:
        result = nav.update(routed)
        if all(t in tiles.parts for t in tiles.wanted) and result is not None:
          break
        tiles.step()
      assert nav.tracker is not None and result[0].image.shape == (dm.FRAME_HEIGHT, dm.FRAME_WIDTH)  # the route's panel
      assert (result[0].rgba[..., :3] == np.array(dm.ROUTE, dtype=np.uint8)).all(axis=-1).any()
    nav.close()

  def test_map_always_on_without_a_fix(self):
    # TOP: a car park: the map stays where the last fix left it (saved as the fix is lost); at a start without a fix,
    # where navmapd last saw the car (NavMapLastPose)
    class FakeParams(dict):
      def put(self, key, value):
        self[key] = value
    params = FakeParams()
    archive = FakeArchive()
    tiles = loader(archive)
    nav = navmapd.NavMapD(tiles)
    nav.free, nav.params = True, params
    here = lon_lat([(0, 0)])[0]
    with mock.patch.object(navmapd, 'decoder', fake_decoder):
      tiles.step()
      sm = FakeSM([], *here, speed=10.0, bearing=90.0)
      while (result := nav.update(sm)) is None or any(t not in tiles.parts for t in tiles.wanted):
        tiles.step()
      frame = result[0]
      saved = params[navmapd.LAST_POSE_PARAM]  # saved with the first fix, then once a SAVE_POSE_S
      assert (saved["longitude"], saved["latitude"], saved["bearing"]) == (here[0], here[1], 90.0)
      del params[navmapd.LAST_POSE_PARAM]
      lost = FakeSM([], *here)
      lost.valid['gpsLocation'] = False
      with mock.patch.object(nav.map, 'render', side_effect=AssertionError("drawn again")):
        held = nav.update(lost)  # the fix lost: the same map, not drawn again, zoomed as it was
      assert held is not None and held[0] is frame and held[1] == 555
      assert params[navmapd.LAST_POSE_PARAM]["bearing"] == 90.0  # where the car went in
      del params[navmapd.LAST_POSE_PARAM]
      assert nav.update(lost) is not None and navmapd.LAST_POSE_PARAM not in params  # once a loss
      nav.close()

      # a start without a fix: where navmapd last saw the car, headed as it was, zoomed for standing
      params[navmapd.LAST_POSE_PARAM] = {"longitude": here[0], "latitude": here[1], "bearing": 450.0}
      tiles = loader(FakeArchive())
      nav = navmapd.NavMapD(tiles)
      nav.free, nav.params = True, params
      tiles.step()
      while (result := nav.update(lost)) is None or any(t not in tiles.parts for t in tiles.wanted):
        tiles.step()
      assert nav.bearing == 90.0 and nav.scale == dm.zoom_for_speed(0.0)
      nav.close()
      # none saved, or not a place: nothing
      for value in (None, {"longitude": 500.0, "latitude": 0.0, "bearing": 0.0}, {"latitude": 1.0}, "x"):
        params[navmapd.LAST_POSE_PARAM] = value
        nav = navmapd.NavMapD(loader(FakeArchive()))
        nav.free, nav.params = True, params
        nav.loader.step()
        assert nav.update(lost) is None and nav.saved_pose is None, value
        nav.close()
      # the map always on off: nothing either
      params[navmapd.LAST_POSE_PARAM] = {"longitude": here[0], "latitude": here[1], "bearing": 0.0}
      nav = navmapd.NavMapD(loader(FakeArchive()))
      nav.params = params
      nav.loader.step()
      assert nav.update(lost) is None
      nav.close()

  def test_map_state(self):
    # TOP: the panel says why there's no map: none of the sources opens (no token, no offline maps), or not tried yet
    class NoSources:
      name = 'none'

      def open(self):
        raise OSError("no map")
    tiles = navmapd.TileLoader(cast(MapSources, NoSources()), start=False)
    params = mock.Mock()
    assert tiles.state() == dm.MAP_STATE_OPENING
    state = navmapd.publish_map_state(params, tiles, None)
    params.put.assert_called_once_with(dm.MAP_STATE_PARAM, dm.MAP_STATE_OPENING)
    with mock.patch.object(navmapd, 'cloudlog'):
      assert not tiles.step()
    assert tiles.state() == dm.MAP_STATE_NONE
    params.reset_mock()
    state = navmapd.publish_map_state(params, tiles, state)
    assert state == dm.MAP_STATE_NONE and params.put.call_args.args == (dm.MAP_STATE_PARAM, dm.MAP_STATE_NONE)
    params.reset_mock()
    assert navmapd.publish_map_state(params, tiles, state) == dm.MAP_STATE_NONE and not params.put.called  # as it changes only
    opened = loader(FakeArchive())
    with mock.patch.object(navmapd, 'decoder', fake_decoder):
      assert opened.step()
    assert opened.state() == dm.MAP_STATE_READY
    opened.close_archive()  # Mapbox refused the token: closed, tried again later
    opened.retry_at = 1.0
    assert opened.state() == dm.MAP_STATE_NONE

  def test_tunnel(self):
    # TOP: no fix (a tunnel): the map goes on along the route by the car's speed, from the last fix on it
    archive = FakeArchive()
    tiles = loader(archive)
    nav = navmapd.NavMapD(tiles)
    route = lon_lat([(0, -100.0), (0, 1000.0)])
    clock = [50.0]
    fake_time = SimpleNamespace(monotonic=lambda: clock[0])
    with mock.patch.object(navmapd, 'decoder', fake_decoder), mock.patch.object(navmapd, 'time', fake_time):
      sm = FakeSM(route, *lon_lat([(0, 0)])[0], speed=20.0)
      nav.update(sm)
      tiles.step()
      sm.updated['navRoute'] = False
      nav.update(sm)
      while tiles.wanted and any(t not in tiles.parts for t in tiles.wanted):
        assert tiles.step()
      assert nav.update(sm) is not None and nav.tracker is not None
      start = nav.tracker.progress
      sm.valid['gpsLocation'] = False  # into the tunnel
      for _ in range(2):
        clock[0] += 1.0
        result = nav.update(sm)
        while result is None and tiles.wanted and any(t not in tiles.parts for t in tiles.wanted):
          assert tiles.step()
          result = nav.update(sm)
      assert result is not None and result[1] == 555  # carState's time: an estimate
      assert abs(nav.tracker.progress - start - 40.0) < 1e-6 and nav.dead_reckoning.estimating
      assert nav.scale is not None and abs(nav.scale - dm.zoom_for_speed(20.0)) < 0.05
      # TOP: a speed that isn't a number is none: the zoom and the estimate stayed NaN for good
      progress = nav.tracker.progress
      sm['carState'].vEgo = math.nan
      clock[0] += 1.0
      nav.update(sm)
      assert nav.tracker.progress == progress and math.isfinite(nav.scale) and math.isfinite(nav.dead_reckoning.travelled)
      sm['carState'].vEgo = 20.0
      clock[0] += 1.0
      nav.update(sm)
      assert abs(nav.tracker.progress - progress - 20.0) < 1e-6
      sm.valid['gpsLocation'] = True  # out of it, a GPS speed that isn't one
      sm['gpsLocation'].speed = math.inf
      nav.update(sm)
      assert math.isfinite(nav.scale)
    nav.close()

  def test_slow_logged(self):
    # how long a scene or a frame takes on the device, from its logs: past SLOW_S
    # once SLOW_LOG_S at most (each frame past it was a warning), with how many and the slowest since
    with mock.patch.object(navmapd, '_slow', {}), mock.patch.object(navmapd, 'cloudlog') as log:
      def slow(what, start, took):
        with mock.patch.object(navmapd.time, 'monotonic', lambda: start + took):
          navmapd.log_if_slow(what, start, 4)
      slow("scene", 0., 0.05)
      assert log.warning.call_count == 0
      slow("frame", 10., 0.25)
      assert log.warning.call_count == 1 and "frame of 4 tiles in 250 ms" in log.warning.call_args[0][0]
      for n in range(40):  # every frame slow for 8 s
        slow("frame", 10.5 + 0.2 * n, 0.15 + (0.2 if n == 7 else 0.))
      assert log.warning.call_count == 1
      slow("scene", 19., 0.3)  # another kind: its own
      assert log.warning.call_count == 2
      slow("frame", 20.3, 0.12)
      assert log.warning.call_count == 3 and "(41 past 100 ms, the slowest 350 ms)" in log.warning.call_args[0][0]

  def test_new_route_between_frames(self):
    # navd's new route arrives while navmapd isn't drawing: sm.updated is gone by the next frame, the route isn't
    archive = FakeArchive()
    tiles = loader(archive)
    nav = navmapd.NavMapD(tiles)
    old = lon_lat([(0, -100.0), (0, 1000.0)])  # straight ahead
    new = lon_lat([(0, -100.0), (0, 50.0), (-600.0, 50.0)])  # rerouted: left 50 m ahead
    here = lon_lat([(0, 0)])[0]
    with mock.patch.object(navmapd, 'decoder', fake_decoder):
      tiles.step()
      sm = FakeSM(old, *here)
      nav.update(sm)
      while tiles.wanted and any(t not in tiles.parts for t in tiles.wanted):
        assert tiles.step()
      assert nav.update(sm) is not None and np.array_equal(nav.route, old)
      with mock.patch.object(nav, '_new_route', side_effect=AssertionError("read again")):
        assert nav.update(FakeSM(old, *here)) is not None  # the same navRoute: not converted again each frame
      rerouted = FakeSM(new, *here, route_time=2000)
      rerouted.updated['navRoute'] = False  # it came between frames
      result = nav.update(rerouted)
      assert result is not None and np.array_equal(nav.route, new) and nav.scale is not None
      frame, _ = result
      camera = dm.Camera(LON, LAT, 0.0, nav.scale)
      x, y, _ = camera.project(np.array([-50.0, 0.0]), np.array([50.0, 200.0]))
      assert tuple(frame.rgba[int(y[0]), int(x[0]), :3]) == tuple(dm.ROUTE)  # the new route's turn
      assert tuple(frame.rgba[int(y[1]), int(x[1]), :3]) != tuple(dm.ROUTE)  # not the old one ahead
    nav.close()

  def test_frame_bytes(self):
    assert navmapd.BUFFER_BYTES == dm.FRAME_WIDTH * dm.FRAME_HEIGHT * 4 + dm.LABEL_BYTES
    frame = dm.DisplayMap().render(LON, LAT, 0.0, 0.5)
    assert len(dm.frame_bytes(frame)) == navmapd.BUFFER_BYTES
    assert dm.unpack_frame(dm.frame_bytes(frame)[dm.FRAME_BYTES:])[2] is False
    # TOP: the full panel's (the map always on without a route): fewer pixels, padded, its labels where a frame's are
    full = dm.DisplayMap(dm.FULL_FRAME_WIDTH, dm.FULL_FRAME_HEIGHT).render(LON, LAT, 0.0, 0.5)
    data = dm.frame_bytes(full)
    assert len(data) == navmapd.BUFFER_BYTES and data[:dm.FULL_FRAME_BYTES] == full.image.tobytes()
    labels, haze, is_full = dm.unpack_frame(data[dm.FRAME_BYTES:])
    assert labels == full.labels and is_full and haze is not None and full.haze is not None
    assert all(abs(a - b) <= 0.05 for a, b in zip(haze, full.haze, strict=True))  # rows to a tenth
    # as tall as the panel for its width, about as many pixels as a frame (a comma 3's time to draw one)
    assert abs(dm.FULL_FRAME_HEIGHT / dm.FULL_FRAME_WIDTH - dm.PANEL_HEIGHT / dm.PANEL_WIDTH) < 0.01
    assert 0.98 < dm.FULL_FRAME_BYTES / dm.FRAME_BYTES <= 1.0
