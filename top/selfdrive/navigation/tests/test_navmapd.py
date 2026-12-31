"""TOP: navmapd, the comma 3 / 3X navigation panel's map process (navmapd.py)"""
import math
import threading
import time
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

import numpy as np

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.navigation.route import local_meters
from openpilot.top.selfdrive.navigation import display_map as dm, raster
from openpilot.top.selfdrive.navigation import navmapd
from openpilot.top.selfdrive.navigation.mapd_offline import MapdTiles
from openpilot.top.selfdrive.navigation.map_features import decode_mapbox, decode_protomaps, from_mapd
from openpilot.top.selfdrive.navigation.sources import MapboxRefused, MapboxTiles, MapSources, NotOnDisk, reading_disk_only
from openpilot.top.selfdrive.navigation.tests.test_display_map import LAT, LON, lon_lat, mercator

ROAD = np.array([(0.0, -500.0), (0.0, 1500.0)])  # meters east / north: a road north through the origin


def tile_features(z: int, x: int, y: int) -> dm.TileFeatures:
  """the road, in the fractions of a tile"""
  features = dm.TileFeatures()
  features.lines = [(dm.PRIMARY, mercator(ROAD) * (1 << z) - (x, y), 0, '中山北路')]
  return features


class FakeArchive:
  """a map on the device"""
  min_zoom, max_zoom = 0, 16

  def __init__(self):
    self.unreadable: set = set()
    self.empty: set = set()
    self.prefetched: list[set] = []
    self.closed = False

  def get(self, z, x, y):
    if (z, x, y) in self.unreadable:
      raise ValueError("not a tile")
    return b'' if (z, x, y) in self.empty else f'{z},{x},{y}'.encode()

  def prefetch(self, tiles):
    self.prefetched.append(set(tiles))

  def close(self):
    self.closed = True


class FakeRemote(FakeArchive):
  """comma's or Mapbox's: what was fetched is on the disk"""
  def __init__(self):
    super().__init__()
    self.on_disk: set = set()
    self.fail: set = set()
    self.network = True
    self.refuse = False

  def get(self, z, x, y):
    if (z, x, y) not in self.on_disk:
      assert reading_disk_only(), "waited for the network"
      raise NotOnDisk
    return super().get(z, x, y)

  def prefetch(self, tiles):
    super().prefetch(tiles)
    if self.refuse:
      raise MapboxRefused("refused (401)")
    if not self.network or tiles & self.fail:
      raise OSError("timed out")
    self.on_disk |= tiles


class FakeSources:
  def __init__(self, archive):
    self.archive, self.name, self.opened, self.refusals = archive, 'fake', 0, 0

  def refused(self):
    self.refusals += 1

  def open(self):
    self.opened += 1
    if self.archive is None:
      raise OSError("no map")
    return self.archive


def fake_decoder(archive):
  return lambda data: tile_features(*(int(v) for v in data.decode().split(',')))


def stands_in(tiles: navmapd.TileLoader, *wanted) -> list[bool]:
  """whether mapd's stand in for them, all there"""
  parts = dict(tiles.ready(list(wanted)))
  return [cast(dm.TilePart, parts[t]).stand_in for t in wanted]


def run(tiles: navmapd.TileLoader) -> int:
  """steps until there's nothing to do: how many did something"""
  for steps in range(100):
    if not tiles.step():
      return steps
  raise AssertionError("never done")


def wait_for(condition, timeout: float = 10.) -> bool:
  end = time.monotonic() + timeout
  while not condition():
    if time.monotonic() > end:
      return False
    time.sleep(0.01)
  return True


def loader(archive) -> navmapd.TileLoader:
  return navmapd.TileLoader(cast(MapSources, FakeSources(archive)), start=False)  # stepped by hand


class FakeSM(dict):
  def __init__(self, route, longitude, latitude, speed=10.0, bearing=0.0, route_time=1000):
    super().__init__()
    self['navRoute'] = SimpleNamespace(coordinates=[SimpleNamespace(longitude=lon, latitude=lat) for lon, lat in route])
    self['gpsLocation'] = SimpleNamespace(hasFix=True, longitude=longitude, latitude=latitude, speed=speed, bearingDeg=bearing,
                                          horizontalAccuracy=0.0, verticalAccuracy=1.0, speedAccuracy=0.5)
    self['gpsLocationExternal'] = SimpleNamespace(hasFix=False)
    self['carState'] = SimpleNamespace(vEgo=speed)
    self['liveMapDataTOP'] = SimpleNamespace(placeKnown=False)
    self.updated = {'navRoute': True}
    self.valid = {'gpsLocation': True, 'gpsLocationExternal': False, 'carState': True}
    self.alive = {'carState': True, 'liveMapDataTOP': True}
    self.recv_time = {'gpsLocation': time.monotonic(), 'gpsLocationExternal': 0.0}
    self.logMonoTime = {'gpsLocation': 123456789, 'gpsLocationExternal': 0, 'navRoute': route_time, 'carState': 555}


class TestNavMapD(OpenpilotTestCase):
  def test_decoders(self):
    with mock.patch.object(MapboxTiles, '__init__', return_value=None):
      assert navmapd.decoder(MapboxTiles('pk.x')) is decode_mapbox
    assert navmapd.decoder(MapdTiles()) is from_mapd
    assert navmapd.decoder(object()) is decode_protomaps

  def test_source_order(self):
    # navmapd: Mapbox's map (buildings) before mapd's (roads and names) with a token; mapsd keeps mapd's first
    params = SimpleNamespace(get=lambda key: 'pk.' + 'a' * 20 + '.' + 'b' * 20 if key == 'NavMapboxToken' else None)
    with mock.patch('openpilot.top.selfdrive.navigation.sources.offline_map_path', return_value=mock.Mock(is_file=lambda: False)), \
         mock.patch('openpilot.top.selfdrive.navigation.sources.mapd_maps_present', return_value=True), \
         mock.patch('openpilot.top.selfdrive.navigation.sources.CommaTiles', side_effect=OSError("403")), \
         mock.patch('openpilot.top.selfdrive.navigation.sources.MapboxTiles') as mapbox, \
         mock.patch('openpilot.top.selfdrive.navigation.sources.MapdTiles') as mapd:
      detail = MapSources(params, detail=True)
      assert detail.open() is mapbox.return_value and detail.name == 'mapbox'
      plain = MapSources(params)
      assert plain.open() is mapd.return_value and plain.name == 'mapd'
      # Mapbox refuses the token: mapd's from then on. A new one is asked with
      detail.refused()
      assert detail.open() is mapd.return_value and detail.name == 'mapd'
      token, new = 'pk.' + 'c' * 20 + '.' + 'd' * 20, params.get
      params.get = lambda key: token if key == 'NavMapboxToken' else None
      assert detail.open() is mapbox.return_value and detail.name == 'mapbox'
      params.get = new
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
    archive = FakeRemote()
    tiles = loader(archive)
    clock = [1000.0]
    with mock.patch.object(navmapd, 'decoder', fake_decoder), mock.patch.object(navmapd, 'mapd_maps_present', return_value=False) as present, \
         mock.patch.object(navmapd.time, 'monotonic', lambda: clock[0]):
      assert tiles.zoom is None and tiles.step() and tiles.zoom == 15  # opened
      a, b, c, d = [(15, 27400 + i, 14000) for i in range(4)]
      archive.on_disk |= {a, b, d}
      archive.empty.add(b)
      archive.fail.add(c)
      archive.unreadable.add(d)
      tiles.want([a, b, c, d])
      assert tiles.step() and tiles.step() and not archive.prefetched  # those on the disk
      assert tiles.step() and archive.prefetched == [{c}] and not tiles.step()  # the failing ones: later
      ready = dict(tiles.ready([a, b, c, d]))
      assert isinstance(ready[a], dm.TilePart) and ready[b] is None and c not in ready and d not in ready  # b: nothing there
      assert d in tiles.failed and c in tiles.asked
      clock[0] += navmapd.RETRY_SECONDS - 0.1
      assert not tiles.step()
      clock[0] += 0.2  # time to try again
      archive.fail.clear()
      archive.unreadable.clear()
      assert run(tiles) == 3 and all(part is not None for _, part in tiles.ready([a, c, d]))  # d, c fetched, c
      assert not tiles.failed and not tiles.asked
      # the route's tiles a few at a time, after the wanted ones
      tiles.prefetch({(15, 27500 + i, 14000) for i in range(navmapd.PREFETCH_BATCH + 3)})
      assert tiles.step() and len(archive.prefetched[-1]) == navmapd.PREFETCH_BATCH
      assert tiles.step() and len(archive.prefetched[-1]) == 3 and not tiles.step()
      # Mapbox refusing the token: the map is closed, opened again later (with a new token), or right away as mapd's
      for maps in (False, True):
        present.return_value = maps
        tiles.want([(15, 1, 1 + maps)])
        archive.refuse, archive.closed = True, False
        assert tiles.step() and not tiles.step() and archive.closed and tiles.zoom is None and tiles.ready([a]) == []
        assert cast(Any, tiles.sources).refusals == 1 + maps
        assert maps or not tiles.step()  # not right away
        clock[0] += 0.0 if maps else navmapd.RETRY_SECONDS
        assert tiles.step() and tiles.zoom == 15
    no_map = loader(None)
    assert not no_map.step() and no_map.zoom is None and not no_map.step() and no_map.sources.opened == 1

  def test_mapds_roads_without_a_network(self):
    # comma or Mapbox not answering: mapd's roads (Offline maps) until they do. The map went black once the car left the tiles there were
    # (0000004a, a C3 without a network, the map always on)
    archive = FakeRemote()
    archive.network = False
    clock = [1000.0]
    a, b, c, d = tiles_ = [(15, 27400 + i, 14000) for i in range(4)]
    with mock.patch.object(navmapd, 'decoder', fake_decoder), mock.patch.object(navmapd, 'mapd_maps_present') as present, \
         mock.patch.object(navmapd, 'MapdTiles') as mapd, mock.patch.object(navmapd, 'from_mapd', lambda tile: tile_features(*tile)), \
         mock.patch.object(navmapd.time, 'monotonic', lambda: clock[0]), mock.patch.object(navmapd, 'cloudlog') as log:
      mapd.return_value.get.side_effect = lambda *tile: tile
      tiles = loader(archive)
      assert tiles.step()  # opened
      present.return_value = False  # no offline maps: nothing stands in, each tried again later, one at a time
      tiles.want([a, b])
      assert run(tiles) == 1 and archive.prefetched == [{a}] and tiles.ready([a, b]) == [] and not mapd.called
      clock[0] += navmapd.RETRY_SECONDS
      assert run(tiles) == 1 and archive.prefetched == [{a}, {b}] and present.call_count == 2  # looked for every 10 s, not every step
      present.return_value = True
      archive.prefetched.clear()
      archive.on_disk.add(d)
      tiles.prefetch({(15, 1, 1)})
      clock[0] += navmapd.RETRY_SECONDS
      tiles.want(tiles_)
      run(tiles)
      # none waited for: the network didn't answer last. One asked for again, what's on the disk is Mapbox's, the route's not asked for
      parts = dict(tiles.ready(tiles_))
      assert stands_in(tiles, *tiles_) == [True, True, True, False] and archive.prefetched == [{c}]
      # still none after a while: another one asked for, what's shown stays
      clock[0] += navmapd.RETRY_SECONDS
      assert run(tiles) == 1 and archive.prefetched == [{c}, {a}]
      assert dict(tiles.ready(tiles_)) == parts and mapd.call_count == 1
      # the network's back: Mapbox's instead, then the route's
      clock[0] += navmapd.RETRY_SECONDS
      archive.network = True
      run(tiles)
      assert not any(stands_in(tiles, *tiles_)) and archive.prefetched[-1] == {(15, 1, 1)} and not tiles.no_network
      # the route's failing: nor the view's waited for then
      e = (15, 27404, 14000)
      archive.network = False
      tiles.prefetch({(15, 1, 2)})
      assert run(tiles) == 1
      tiles.want([e])
      count = len(archive.prefetched)
      assert run(tiles) == 1 and stands_in(tiles, e) == [True] and len(archive.prefetched) == count
      # mapd's unreadable: none, not tried again at once (nor logged)
      f, g = (15, 27405, 14000), (15, 27406, 14000)
      mapd.return_value.get.side_effect = ValueError
      tiles.want([f, g])
      log.reset_mock()
      assert run(tiles) == 0 and run(tiles) == 0 and tiles.ready([f, g]) == [] and log.exception.call_count == 1
      # an unreadable one on the disk is no sign of the network
      archive.network = True
      clock[0] += navmapd.RETRY_SECONDS
      run(tiles)
      assert stands_in(tiles, f, g) == [False, False] and not tiles.no_network
      h, i = (15, 27407, 14000), (15, 27408, 14000)
      archive.on_disk.add(h)
      archive.unreadable.add(h)
      tiles.want([h, i])
      run(tiles)
      assert stands_in(tiles, i) == [False] and not tiles.no_network and tiles.ready([h]) == []

  def test_nothing_waits_for_the_network(self):
    # an answer that doesn't come takes 10 s and more: meanwhile what's on the disk is there, and after STAND_IN_WAIT mapd's for the rest
    answer = threading.Event()

    class Waiting(FakeRemote):
      asking = most = 0

      def prefetch(self, tiles):
        self.asking += 1
        self.most = max(self.most, self.asking)
        assert answer.wait(20)
        super().prefetch(tiles)
        self.asking -= 1

    archive = Waiting()
    a, b, c, d = [(15, 27400 + i, 14000) for i in range(4)]
    archive.on_disk.add(c)
    with mock.patch.object(navmapd, 'decoder', fake_decoder), mock.patch.object(navmapd, 'mapd_maps_present', return_value=True), \
         mock.patch.object(navmapd, 'MapdTiles') as mapd, mock.patch.object(navmapd, 'from_mapd', lambda tile: tile_features(*tile)), \
         mock.patch.object(navmapd, 'STAND_IN_WAIT', 0.5):
      mapd.return_value.get.side_effect = lambda *tile: tile
      tiles = navmapd.TileLoader(cast(MapSources, FakeSources(archive)))
      try:
        start = time.monotonic()
        tiles.want([a, b, c])
        assert wait_for(lambda: tiles.ready([c]) != []) and tiles.fetching and tiles.ready([a, b]) == []
        assert wait_for(lambda: tiles.want([a, b, c]) or len(tiles.ready([a, b])) == 2)  # wanted again by every frame
        assert time.monotonic() - start >= 0.5 and stands_in(tiles, a, b, c) == [True, True, False]
        answer.set()  # it does come: the network's then
        tiles.want([a, b, c, d])
        assert wait_for(lambda: len(tiles.ready([a, b, c, d])) == 4 and not any(stands_in(tiles, a, b, c, d)))
        assert all(len(asked) == 1 for asked in archive.prefetched) and archive.most == 1
        # stopped while it's waited for: not held up by it
        answer.clear()
        tiles.want([(15, 1, 1)])
        assert wait_for(lambda: tiles.fetching)
        start = time.monotonic()
      finally:
        tiles.stop()
        assert time.monotonic() - start < 2.
        answer.set()
      assert archive.closed and tiles.archive is None and not tiles.fetching

  def test_answer_for_a_closed_map(self):
    archive = FakeRemote()
    tiles = loader(archive)
    with mock.patch.object(navmapd, 'decoder', fake_decoder):
      tiles.step()
      tiles.close_archive()
      other = FakeRemote()
      cast(Any, tiles.sources).archive = other
      tiles.step()
      archive.network, tiles.fetching = False, True  # the other one's being asked for
      tiles._fetch(archive, {(15, 1, 1)})
      assert tiles.fetching and not tiles.no_network and tiles.fetch_at == 0.0
    tiles.stop()

  def test_the_loader_goes_on(self):
    # whatever a step fails with: its thread ended with it, and the map stayed as it was
    tiles = navmapd.TileLoader(cast(MapSources, FakeSources(FakeArchive())), start=False)
    results = iter([RuntimeError("can't start new thread"), True, False])

    def step():
      result = next(results, None)
      if result is None:
        tiles.running = False
      if isinstance(result, Exception):
        raise result
      return result
    with mock.patch.object(tiles, 'step', step), mock.patch.object(navmapd, 'cloudlog') as log, mock.patch.object(tiles.wake, 'wait'):
      tiles._run()
    assert not tiles.running and log.exception.call_count == 1

  def test_scene_with_mapboxs_after_mapds(self):
    # the same tiles, Mapbox's for mapd's: drawn anew, standing still too
    tiles = loader(FakeArchive())
    nav = navmapd.NavMapD(tiles)
    here = lon_lat([(0, 0)])[0]
    with mock.patch.object(navmapd, 'decoder', fake_decoder):
      sm = FakeSM(lon_lat([(0, -100.0), (0, 1000.0)]), *here, speed=0.0)
      tiles.step()
      nav.update(sm)
      for tile in tiles.wanted:
        tiles.parts[tile] = dm.TilePart(*tile, dm.TileFeatures(), stand_in=True)
      first = nav.update(sm)
      assert first is not None
      again = nav.update(sm)
      assert again is not None and again[0] is first[0]
      for tile in tiles.wanted:
        tiles.parts[tile] = dm.TilePart(*tile, tile_features(*tile))
      new = nav.update(sm)
      assert new is not None and new[0] is not first[0] and not np.array_equal(new[0].image, first[0].image)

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
      # no fix, and none on the route before it, or no car speed: the map stays there, and says so. It went black
      there = nav.shown
      for alive in (True, False):
        lost = FakeSM(route, *here)
        lost.valid['gpsLocation'] = False
        lost.alive['carState'] = alive
        kept = nav.update(lost)
        assert kept is not None and kept[1] == 555 and nav.shown == there and nav.bearing == 90.0
        assert dm.unpack_state(dm.frame_bytes(kept[0])[dm.PIXEL_BYTES:]) == (False, True)
      back = nav.update(FakeSM(route, *east, speed=0.5, bearing=180.0))
      assert back is not None and not back[0].held and back[1] == 123456789
      # with another route by then: that one drawn, from there
      with mock.patch.object(nav.map, 'render', wraps=nav.map.render) as render:
        kept = nav.update(self._lost(lon_lat([(0, -200.0), (0, 900.0)]), here))
        assert kept is not None and kept[0].held and render.called and nav.shown == there
      nav.close()

      # nothing seen yet: nothing
      nav = navmapd.NavMapD(loader(FakeArchive()))
      nav.loader.step()
      assert nav.update(self._lost(route, here)) is None
    nav.close()

  def test_in_a_tunnel_without_a_route(self):
    # on along the road, where mapd_manager has the car by the distance driven; with a route too, that the last fix wasn't on. A car park: held
    for route in ([], lon_lat([(500.0, -100.0), (500.0, 1000.0)])):
      tiles = loader(FakeArchive())
      nav = navmapd.NavMapD(tiles)
      nav.free = True
      here = lon_lat([(0, 0)])[0]
      with mock.patch.object(navmapd, 'decoder', fake_decoder):
        sm = FakeSM(route, *here, speed=20.0, bearing=90.0)
        tiles.step()
        while nav.update(sm) is None or any(t not in tiles.parts for t in tiles.wanted):
          tiles.step()
        for north, known, alive in ((30.0, True, True), (60.0, True, True), (90.0, False, True), (90.0, True, False)):
          sm = FakeSM(route, *here, speed=20.0)
          sm.valid['gpsLocation'] = False
          lon, lat = lon_lat([(0, north)])[0]
          sm['liveMapDataTOP'] = SimpleNamespace(placeKnown=known, placeLongitude=lon, placeLatitude=lat, placeBearing=5.0)
          sm.alive['liveMapDataTOP'] = alive
          before = nav.shown
          result = nav.update(sm)
          assert result is not None and result[1] == 555 and nav.shown is not None, (len(route), north)
          if known and alive:
            assert nav.shown == (lon, lat, 5.0) and not result[0].held, (len(route), north)
          else:  # without a route back at the last fix: where the car went in
            assert result[0].held and nav.shown == (before if len(route) else (*here, 90.0)), (len(route), north)
      nav.close()
      # navmapd started again in the tunnel, no fix this run: there too, not where it was saved going in
      tiles = loader(FakeArchive())
      nav = navmapd.NavMapD(tiles)
      nav.free, nav.saved_pose_read, nav.saved_pose = True, True, (*here, 90.0)
      with mock.patch.object(navmapd, 'decoder', fake_decoder):
        tiles.step()
        lost = self._lost(route, here)
        lost['liveMapDataTOP'] = SimpleNamespace(placeKnown=True, placeLongitude=lon, placeLatitude=lat, placeBearing=5.0)
        while (result := nav.update(lost)) is None or any(t not in tiles.parts for t in tiles.wanted):
          tiles.step()
      assert nav.shown == (lon, lat, 5.0) and not result[0].held, len(route)
      nav.close()

  def test_a_place_that_isnt_one(self):
    # nor is one with anything but numbers: the map stays where the last fix left it, as without one
    place = {'placeLongitude': LON, 'placeLatitude': LAT, 'placeBearing': 5.0}
    sm = FakeSM([], LON, LAT)
    for field, value in (('placeKnown', True), *((field, value) for field in place for value in (math.nan, math.inf, -math.inf))):
      sm['liveMapDataTOP'] = SimpleNamespace(**{'placeKnown': True} | place | {field: value})
      assert navmapd.NavMapD._place_on_road(cast(Any, sm)) == ((LON, LAT, 5.0) if field == 'placeKnown' else None), (field, value)
    nav = navmapd.NavMapD(loader(FakeArchive()))
    nav.free, nav.last_pose = True, (LON, LAT, 90.0)
    sm['liveMapDataTOP'] = SimpleNamespace(**{'placeKnown': True} | place | {'placeLatitude': math.nan})
    assert nav._free_pose(sm, None) == (LON, LAT, 90.0, None, 555, True)
    nav.close()

  @staticmethod
  def _lost(route, here):
    sm = FakeSM(route, *here, route_time=3000)
    sm.valid['gpsLocation'] = False
    return sm

  def test_wheels_that_say_less(self):
    # learned from the fixes, with a route and without one
    for route in (lon_lat([(0, -100.0), (0, 1000.0)]), []):
      nav = navmapd.NavMapD(loader(FakeArchive()))
      nav.free = True
      clock = [50.0]
      with mock.patch.object(navmapd, 'decoder', fake_decoder), mock.patch.object(navmapd, 'time', SimpleNamespace(monotonic=lambda clock=clock: clock[0])):
        nav.loader.step()
        for _ in range(300):
          sm = FakeSM(route, *lon_lat([(0, 0)])[0], speed=21.0)
          sm['carState'].vEgo = 20.0
          clock[0] += 0.2
          nav.update(sm)
      assert abs(nav.dead_reckoning.car_ratio.value - 1.043) < 0.005, len(route)
      nav.close()

  def test_a_fix_that_isnt_the_cars(self):
    # between two tunnels (0000003f): on along the route by the car's speed, not where the GPS has it. The map jumped there
    tiles = loader(FakeArchive())
    nav = navmapd.NavMapD(tiles)
    route = lon_lat([(0, -100.0), (0, 1000.0)])
    clock = [50.0]
    with mock.patch.object(navmapd, 'decoder', fake_decoder), mock.patch.object(navmapd, 'time', SimpleNamespace(monotonic=lambda: clock[0])):
      tiles.step()
      nav.update(FakeSM(route, *lon_lat([(0, 0)])[0], speed=18.0))
      for n in range(1, 11):
        clock[0] += 0.5
        sm = FakeSM(route, *lon_lat([(800.0, 100.0)])[0], speed=18.0)
        sm['gpsLocation'].speed = 9.0
        sm.logMonoTime['gpsLocation'] += n
        nav.update(sm)
      assert nav.shown is not None and np.hypot(*local_meters(nav.shown[:2], lon_lat([(0, 90.0)])[0])) < 1.0 and nav.dead_reckoning.estimating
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
      assert frame.image.shape == (dm.PANEL_HEIGHT, dm.PANEL_WIDTH)  # the whole panel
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
      assert nav.tracker is not None and result[0].image.shape == (dm.HEIGHT, dm.WIDTH)  # the route's panel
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
      assert held is not None and held[0].image is frame.image and held[0].held and not frame.held and held[1] == 555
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
    assert navmapd.BUFFER_BYTES == dm.PANEL_WIDTH * dm.PANEL_HEIGHT * 4 + dm.STATE_BYTES
    frame = dm.DisplayMap().render(LON, LAT, 0.0, 0.5)
    data = dm.frame_bytes(frame)
    assert len(data) == navmapd.BUFFER_BYTES and dm.unpack_state(data[dm.PIXEL_BYTES:]) == (False, False)
    # TOP: the full panel's (the map always on without a route): more pixels, what it is where a frame's is
    full = dm.DisplayMap(*dm.sent_size(True)).render(LON, LAT, 0.0, 0.5)
    data = dm.frame_bytes(full)
    assert len(data) == navmapd.BUFFER_BYTES and dm.unpack_state(data[dm.PIXEL_BYTES:]) == (True, False)
    with self.assertRaises(AssertionError):  # a size the panel doesn't know
      dm.frame_bytes(dm.DisplayMap(dm.WIDTH // 2, dm.HEIGHT // 2).render(LON, LAT, 0.0, 0.5))

  def test_same_frame_sent_again(self):
    # the car standing still: the same frame 5 times a second, packed once; the panel tells by its number it needn't draw it again
    nav = navmapd.NavMapD(loader(FakeArchive()))
    first, second = (dm.DisplayMap().render(LON, LAT, bearing, 0.5) for bearing in (0.0, 90.0))
    held = replace(second, held=True)  # the fix lost: said on the map
    results = iter([None, (first, 1), (first, 2), (first, 3), (second, 4), (second, 5), (held, 6), (held, 7), (first, 8)])
    server = mock.Mock()
    clock = iter(np.arange(0.0, 1000.0, 1.0))
    with mock.patch.object(nav, 'update', side_effect=lambda sm: next(results)), mock.patch.object(navmapd, 'NavMapD', return_value=nav), \
         mock.patch.object(navmapd, 'VisionIpcServer', return_value=server), mock.patch.object(navmapd.messaging, 'SubMaster'), \
         mock.patch.object(navmapd, 'Params'), mock.patch.object(navmapd, 'publish_map_state'), \
         mock.patch.object(navmapd, 'cloudlog') as log, mock.patch.object(navmapd, 'time', SimpleNamespace(monotonic=lambda: float(next(clock)),
                                                                                                          monotonic_ns=lambda: 0)), \
         mock.patch.object(navmapd, 'Ratekeeper') as rate, mock.patch.object(dm, 'frame_bytes', wraps=dm.frame_bytes) as packed:
      rate.return_value.keep_time.side_effect = [None] * 60 + [KeyboardInterrupt]
      with self.assertRaises(KeyboardInterrupt):
        navmapd.main()
    assert all('frame failed' in c.args[0] for c in log.exception.call_args_list)  # out of results
    sent = [c.args for c in server.send.call_args_list]
    assert [(picture, timestamp) for _, _, picture, timestamp, _ in sent] == [(1, 1), (1, 2), (1, 3), (2, 4), (2, 5), (3, 6), (3, 7), (4, 8)]
    assert packed.call_count == 4
    for (_, data, *_), frame in zip(sent, (first, first, first, second, second, held, held, first), strict=True):
      assert data == dm.frame_bytes(frame)

  def test_frames_are_sent_a_pixel_of_the_screen_each(self):
    # the UI copies them onto the screen: scaling them up made one of its frames in 4 late (C3X)
    assert dm.sent_size(False) == (dm.WIDTH, dm.HEIGHT) and dm.sent_size(True) == (dm.PANEL_WIDTH, dm.PANEL_HEIGHT)
    for full in (False, True):
      width, height = dm.sent_size(full)
      frame = dm.DisplayMap(width, height).render(LON, LAT, 0.0, 0.5)
      # red to the right and green down: the way up, both ways round and nothing left out
      frame.image = np.array([[raster.pack(x % 256, y % 256, x // 256 + 8 * (y // 256)) for x in range(width)] for y in range(height)], dtype=np.uint32)
      data = np.frombuffer(dm.frame_bytes(frame), dtype=np.uint8)
      pixels = data[:width * height * 4].reshape(height, width, 4).astype(int)
      assert dm.unpack_state(data[dm.PIXEL_BYTES:])[0] is full
      x, y = np.meshgrid(np.arange(width), np.arange(height))
      np.testing.assert_array_equal(pixels, np.stack([x % 256, y % 256, x // 256 + 8 * (y // 256), np.full_like(x, 255)], axis=-1))
      assert not data[width * height * 4:dm.PIXEL_BYTES].any()
