#!/usr/bin/env python3
"""TOP: the comma 3 / 3X navigation panel's map in the style of Google Maps (display_map.py), the buildings flat.

Publishes RGBA frames over VisionIpc (server 'navmapd', VISION_STREAM_MAP), after the pixels which of the panel's two maps
it is (display_map.unpack_state), as often as it can without taking more than DUTY of a core, at most
MAX_RATE a second.
Only frames of a map: without one (no tiles yet, no GPS fix, no route) nothing is sent and the panel says what it waits for.
With the map always on (MapAlwaysOn) frames without a route too: the map where the GPS fix is, no route drawn.

The map comes from the same sources as mapsd's (sources.MapSources), but Mapbox's comes before mapd's when the user
has a token: mapd's offline maps have the roads and their names, no buildings, water or parks. They stand in for the tiles Mapbox
or comma doesn't give (no network): mapsd's map did, but it no longer runs on these devices (process_config.py). Tiles are read and
decoded on a thread (TileLoader), the ones along the route ahead fetched before the car gets there."""
import math
import threading
import time
from collections import OrderedDict
from dataclasses import replace

import numpy as np

import openpilot.cereal.messaging as messaging
from msgq.visionipc import VisionIpcServer
from openpilot.cereal.visionipc import VisionStreamType
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.navigation.helpers import latest_gps_source
from openpilot.selfdrive.navigation.renderer import ZOOM
from openpilot.selfdrive.navigation.route import RouteTracker, cumulative_distance, local_meters
from openpilot.top.selfdrive.navigation import display_map as dm
from openpilot.top.selfdrive.navigation.dead_reckoning import RouteDeadReckoning
from openpilot.top.selfdrive.navigation.gps import car_speed
from openpilot.top.selfdrive.navigation.map_features import decode_mapbox, decode_protomaps, from_mapd
from openpilot.top.selfdrive.navigation.mapd_offline import MapdTiles, mapd_maps_present
from openpilot.top.selfdrive.navigation.sources import MapboxRefused, MapboxTiles, MapSources, NotOnDisk, disk_only

SERVER = 'navmapd'
BUFFER_BYTES = dm.PIXEL_BYTES + dm.STATE_BYTES
MAX_RATE = 5.0  # frames a second
DUTY = 0.3  # of a core at most
OFF_ROUTE = 40.0  # meters from the route past which the map follows the GPS fix instead
ZOOM_SMOOTHING = 0.25  # of the way to the speed's zoom each frame
TILE_PARTS = 40  # decoded tiles kept
PREFETCH_AHEAD = 20000.0  # meters of the route ahead whose tiles are fetched beforehand
PREFETCH_STEP = 8000.0  # meters driven before fetching the next stretch
PREFETCH_SPACING = 150.0  # meters between the route points whose surroundings are fetched
PREFETCH_RADIUS = 700.0  # meters around them (the view reaches this far to the side)
PREFETCH_BATCH = 8  # tiles fetched at a time, so tiles the view wants needn't wait long
RETRY_SECONDS = 10.0
STAND_IN_WAIT = 3.0  # s a tile is waited for before mapd's stand in for it
PARAMS_INTERVAL = 1.0  # s between reads of MapAlwaysOn
# TOP: the map always on without a fix (a car park) stays where the last fix left it; that place is saved (NavMapLastPose)
# as the fix is lost and once this often with one, for a start without a fix
LAST_POSE_PARAM = "NavMapLastPose"
SAVE_POSE_S = 60.0
# standing still (lights, traffic): the last frame again instead of drawing the same one
SAME_METERS, SAME_DEGREES, SAME_SCALE = 0.3, 0.5, 0.005


def decoder(archive):
  """the archive's tiles as display_map.TileFeatures"""
  if isinstance(archive, MapboxTiles):
    return decode_mapbox
  if isinstance(archive, MapdTiles):
    return from_mapd
  return decode_protomaps  # PMTiles: the offline archive or comma's, Protomaps basemap tiles


# TOP: s past which a scene rebuilt (new tiles) or a frame drawn is logged, with how long: what it takes on the device
# (5 frames a second, 0.2 s each at most). Once SLOW_LOG_S at most for each: the slowest since, and how many
SLOW_S = 0.1
SLOW_LOG_S = 10.
_slow: dict[str, list] = {}  # what: [logged at, slow ones since, the slowest since]


def log_if_slow(what: str, start: float, tiles: int) -> None:
  now = time.monotonic()
  took = now - start
  if took <= SLOW_S:
    return
  logged_at, count, slowest = _slow.get(what, [None, 0, 0.])
  count, slowest = count + 1, max(slowest, took)
  if logged_at is None or now - logged_at >= SLOW_LOG_S:
    cloudlog.warning(f"navmapd: {what} of {tiles} tiles in {took * 1000:.0f} ms ({count} past {SLOW_S * 1000:.0f} ms, " +
                     f"the slowest {slowest * 1000:.0f} ms)")
    _slow[what] = [now, 0, 0.]
  else:
    _slow[what] = [logged_at, count, slowest]


def finite_or_zero(value) -> float:
  """TOP: a speed that isn't a number is none: max(NaN, 0) is NaN, and the smoothed zoom (and the estimate in a tunnel)
  stayed NaN for good"""
  try:
    value = float(value)
  except (TypeError, ValueError, OverflowError):
    return 0.
  return value if math.isfinite(value) else 0.


def route_tiles(route: np.ndarray, distance: np.ndarray, start: float, end: float, zoom: int) -> set[tuple[int, int, int]]:
  """the tiles within PREFETCH_RADIUS of the route between two distances along it"""
  if len(route) < 2 or end <= start:
    return set()
  along = np.arange(start, min(end, distance[-1]) + PREFETCH_SPACING, PREFETCH_SPACING)
  lon = np.interp(along, distance, route[:, 0])
  lat = np.interp(along, distance, route[:, 1])
  count = 1 << zoom
  x = (lon + 180.0) / 360.0 * count
  y = (1.0 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2.0 * count
  tile_meters = dm.EARTH_CIRCUMFERENCE * np.cos(np.radians(lat)) / count
  reach = PREFETCH_RADIUS / tile_meters
  tiles = set()
  for cx, cy, r in zip(x.tolist(), y.tolist(), reach.tolist(), strict=True):
    for tx in range(math.floor(cx - r), math.floor(cx + r) + 1):
      for ty in range(max(math.floor(cy - r), 0), min(math.floor(cy + r), count - 1) + 1):
        tiles.add((zoom, tx % count, ty))
  return tiles


class TileLoader:
  """Opens the map and decodes its tiles on a thread: frames go on while tiles load (want / ready), and the route's
  tiles are fetched ahead (prefetch). TOP: the network is asked on another one (_fetch), one thing at a time, that puts tiles on the
  disk: without a network an answer takes 10 s and more not to come, and all the tiles waited for it, those on the disk and mapd's too"""

  def __init__(self, sources: MapSources | None = None, start: bool = True):
    self.sources = sources or MapSources(detail=True)
    self.archive = None
    self.decode = None
    self.zoom: int | None = None
    self.parts: OrderedDict[tuple[int, int, int], dm.TilePart | None] = OrderedDict()
    self.failed: dict[tuple[int, int, int], float] = {}  # tile that can't be read -> when to try again
    self.mapd: MapdTiles | None = None  # TOP: for the tiles comma or Mapbox doesn't give, open once one was needed
    self.mapd_at = 0.0  # and not tried again before then: no offline maps, or unreadable ones
    self.asked: dict[tuple[int, int, int], float] = {}  # tile the network was asked for -> not again before then
    self.fetching = False
    self.fetch_at = 0.0
    self.no_network = False  # it didn't answer last: mapd's at once, not after STAND_IN_WAIT
    self.refused = False  # Mapbox, the token
    self.wanted: list[tuple[int, int, int]] = []
    self.wanted_since: dict[tuple[int, int, int], float] = {}
    self.prefetch_tiles: set[tuple[int, int, int]] = set()
    self.retry_at = 0.0
    self.lock = threading.Lock()
    self.wake = threading.Event()
    self.running = True
    self.thread = threading.Thread(target=self._run, name='navmapd_tiles', daemon=True) if start else None
    if self.thread is not None:
      self.thread.start()

  def want(self, tiles: list[tuple[int, int, int]]):
    now = time.monotonic()
    with self.lock:
      self.wanted = list(tiles)
      self.wanted_since = {t: self.wanted_since.get(t, now) for t in tiles}
    self.wake.set()

  def ready(self, tiles: list[tuple[int, int, int]]) -> list[tuple[tuple[int, int, int], dm.TilePart | None]]:
    with self.lock:
      return [(t, self.parts[t]) for t in tiles if t in self.parts]

  def prefetch(self, tiles: set[tuple[int, int, int]]):
    with self.lock:
      self.prefetch_tiles |= tiles
    self.wake.set()

  def step(self) -> bool:
    """open the map, or load one wanted tile, or have the network asked for one or for the route's; False with nothing to do"""
    now = time.monotonic()
    if self.archive is None:
      if now < self.retry_at:
        return False
      try:
        archive = self.sources.open()
      except Exception:
        cloudlog.exception('navmapd: no map')
        self.retry_at = now + RETRY_SECONDS
        return False
      with self.lock:
        self.archive, self.decode = archive, decoder(archive)
        self.zoom = min(max(ZOOM, archive.min_zoom), archive.max_zoom)
      cloudlog.info(f'navmapd: map from {self.sources.name}')
      return True
    with self.lock:
      refused = self.refused
      missing = [t for t in self.wanted if (t not in self.parts or ((part := self.parts[t]) is not None and part.stand_in)) and
                 self.failed.get(t, 0.0) <= now]
    if refused:
      cloudlog.warning('navmapd: Mapbox refused the token')
      self.sources.refused()
      self.close_archive()
      self.retry_at = now + (0.0 if mapd_maps_present() else RETRY_SECONDS)  # mapd's map right away, or Mapbox's with another token later
      return False

    away = []  # not on the disk
    for tile in missing:
      try:
        with disk_only():
          data = self.archive.get(*tile)
        assert self.decode is not None
        part = dm.TilePart(*tile, self.decode(data)) if data else None
      except NotOnDisk:
        away.append(tile)
      except Exception:  # unreadable: later
        cloudlog.exception('navmapd: tile failed')
        self.failed[tile] = now + RETRY_SECONDS
      else:
        self._keep(tile, part)
        self.failed.pop(tile, None)
        self.asked.pop(tile, None)
        return True
    for tile in away:
      if tile not in self.parts and (self.no_network or now - self.wanted_since.get(tile, now) >= STAND_IN_WAIT) and self._stand_in(tile, now):
        return True
    if self.fetching or now < self.fetch_at:
      return False
    tile = min((t for t in away if self.asked.get(t, 0.0) <= now), key=lambda t: self.asked.get(t, 0.0), default=None)
    if tile is not None:
      self.asked[tile] = now + RETRY_SECONDS
      self._start_fetch({tile})
      return True
    with self.lock:
      tiles = {self.prefetch_tiles.pop() for _ in range(min(PREFETCH_BATCH, len(self.prefetch_tiles)))}
    if tiles:
      self._start_fetch(tiles)
    return bool(tiles)

  def _start_fetch(self, tiles: set[tuple[int, int, int]]):
    self.fetching = True
    if self.thread is None:  # stepped by hand
      self._fetch(self.archive, tiles)
      return
    try:
      threading.Thread(target=self._fetch, args=(self.archive, tiles), name='navmapd_fetch', daemon=True).start()
    except RuntimeError:  # no thread to be had
      self.fetching = False
      raise

  def _fetch(self, archive, tiles: set[tuple[int, int, int]]):
    """the tiles onto the disk"""
    refused = failed = False
    try:
      archive.prefetch(tiles)
    except MapboxRefused:
      refused = True
    except Exception:
      cloudlog.exception('navmapd: tiles not fetched')
      failed = True
    now = time.monotonic()
    with self.lock:
      if archive is not self.archive:  # closed meanwhile
        return
      self.fetching = False
      self.refused, self.no_network, self.fetch_at = refused, failed, now + RETRY_SECONDS if failed else 0.0
      for tile in tiles:
        if tile in self.asked:
          self.asked[tile] = now + RETRY_SECONDS
    self.wake.set()

  def _keep(self, tile: tuple[int, int, int], part: dm.TilePart | None):
    with self.lock:
      self.parts[tile] = part
      self.parts.move_to_end(tile)
      while len(self.parts) > TILE_PARTS:
        self.parts.popitem(last=False)

  def _stand_in(self, tile: tuple[int, int, int], now: float) -> bool:
    """TOP: mapd's roads for a tile comma or Mapbox doesn't give now, until it does; False with nothing to stand in for it"""
    if now < self.mapd_at:
      return False
    try:
      if mapd_maps_present():
        if self.mapd is None:
          self.mapd = MapdTiles()
        self._keep(tile, dm.TilePart(*tile, from_mapd(self.mapd.get(*tile)), stand_in=True))
        return True
    except Exception:
      cloudlog.exception("navmapd: mapd's tile failed")
    self.mapd_at = now + RETRY_SECONDS
    return False

  def _run(self):
    while self.running:
      try:
        busy = self.step()
      except Exception:  # out of the thread it would end it, and with it the map
        cloudlog.exception('navmapd: tiles failed')
        busy = False
      if not busy:
        self.wake.wait(1.0)
        self.wake.clear()

  def close_archive(self):
    with self.lock:
      archive, self.archive, self.decode, self.zoom = self.archive, None, None, None
      self.mapd, self.mapd_at = None, 0.0
      self.fetching = self.no_network = self.refused = False
      self.fetch_at = 0.0
      self.parts.clear()
      self.failed.clear()
      self.asked.clear()
    if archive is not None:
      try:
        archive.close()
      except Exception:
        cloudlog.exception('navmapd: closing the map')

  def state(self) -> str:
    """for the panel's status: the map open, not tried yet, or none opened (tried again every RETRY_SECONDS)"""
    if self.zoom is not None:
      return dm.MAP_STATE_READY
    return dm.MAP_STATE_NONE if self.retry_at > 0 else dm.MAP_STATE_OPENING

  def stop(self):
    self.running = False
    self.wake.set()
    if self.thread is not None:
      self.thread.join(timeout=5)
    self.close_archive()


class NavMapD:
  def __init__(self, loader: TileLoader | None = None):
    self.loader = loader or TileLoader()
    self.map = dm.DisplayMap()
    # TOP: the map always on without a route fills the whole panel: its frames that size (1.5 times the pixels), the same scene
    self.full_map = dm.DisplayMap(*dm.sent_size(True), lettering=self.map.lettering)
    self.route = np.empty((0, 2))
    self.route_time = None  # logMonoTime of the navRoute read last
    self.distance = np.zeros(0)
    self.tracker: RouteTracker | None = None
    self.prefetched_to = -math.inf
    self.scene_tiles: tuple = ()
    self.scale: float | None = None
    self.bearing = 0.0
    self.last: tuple[float, float, float, float, tuple, int] | None = None  # pose, scale, tiles, route of the last frame
    self.last_frame: dm.Frame | None = None
    self.buffer: tuple[dm.Frame, bytes] | None = None  # the frame sent last, as sent
    self.picture = 0  # its number: sent as the frame's id
    self.dead_reckoning = RouteDeadReckoning()  # without a fix (tunnels): on along the route by the car's speed, as navd
    self.shown: tuple[float, float, float] | None = None  # (lon, lat, bearing) of the last frame: held without an estimate either
    # TOP: the map always on (MapAlwaysOn): without a route too, where the GPS fix is, headed where it goes
    self.free = False
    self.params = None  # main's: the last pose saved and read (NavMapLastPose)
    self.last_pose: tuple[float, float, float] | None = None  # (lon, lat, bearing) of the last fix this run
    self.pose_saved_t = -math.inf
    self.saved_since_lost = False
    self.saved_pose_read = False
    self.saved_pose: tuple[float, float, float] | None = None

  def _new_route(self, route: np.ndarray):
    self.route = route
    self.tracker = RouteTracker(route) if len(route) >= 2 else None
    self.dead_reckoning.set_route(route, self.tracker)
    self.distance = cumulative_distance(route) if len(route) >= 2 else np.zeros(0)
    self.prefetched_to = -math.inf

  def update(self, sm) -> tuple[dm.Frame, int] | None:
    """a frame and the time of the position it shows (a GPS fix's, or carState's for an estimate), or None without a map
    to show"""
    # a new route by the time of the latest navRoute, not sm.updated: that's only for the last sm.update, and frames come
    # a few times a second while sm.update runs 20: a route arriving between frames was missed, and the map kept the old
    # one until navd's resend (every 10 s) happened to land on a frame, often a minute or two later
    route_time = sm.logMonoTime['navRoute']
    if route_time != self.route_time:
      self.route_time = route_time
      route = np.array([(c.longitude, c.latitude) for c in sm['navRoute'].coordinates], dtype=np.float64).reshape((-1, 2))
      if not np.array_equal(route, self.route):
        self._new_route(route)
    source = latest_gps_source(sm)
    zoom = self.loader.zoom
    if zoom is None:
      return None
    speed: float | None
    held = False
    if self.tracker is None:
      # no route: the map always on follows the fix; without one the freeway or the tunnel by the car's speed, else it stays where it was
      free = self._free_pose(sm, source)
      if free is None:
        return None
      lon, lat, bearing, speed, timestamp, held = free
    elif source is not None:
      gps = sm[source]
      snapped = self.dead_reckoning.fix(gps.longitude, gps.latitude, time.monotonic(), gps.speed, car_speed(sm))
      assert snapped is not None  # the tracker is the estimate's
      lon, lat, bearing = snapped
      if np.hypot(*local_meters([gps.longitude, gps.latitude], [lon, lat])) > OFF_ROUTE:
        lon, lat = gps.longitude, gps.latitude  # off the route: where the car is, headed where it goes
        bearing = gps.bearingDeg if gps.speed > 2.0 else self.bearing
      speed, timestamp = finite_or_zero(gps.speed), sm.logMonoTime[source]
    else:
      # no fix (a tunnel): on along the route by the car's speed, from the last fix on it
      v_ego = car_speed(sm)
      speed = finite_or_zero(v_ego) if v_ego is not None else None
      pose = self.dead_reckoning.estimate(speed, time.monotonic()) if speed is not None else None
      if pose is None:  # the last fix off the route, no carState, too long
        pose = self._place_on_road(sm)
      if pose is None:
        # TOP: where it was, and the panel says it waits for the GPS. It went black
        pose, speed, held = self.shown, None, True
      if pose is None:
        return None
      (lon, lat, bearing), timestamp = pose, sm.logMonoTime['carState']
    self.bearing, self.shown = bearing, (lon, lat, bearing)

    progress = self.tracker.progress if self.tracker is not None else 0.0
    if self.tracker is not None and progress >= self.prefetched_to + PREFETCH_STEP:
      self.loader.prefetch(route_tiles(self.route, self.distance, max(progress, 0.0), max(progress, 0.0) + PREFETCH_AHEAD, zoom))
      self.prefetched_to = progress

    if speed is not None or self.scale is None:  # held where the fix left it: as it was zoomed
      target = dm.zoom_for_speed(max(speed or 0.0, 0.0))
      self.scale = target if self.scale is None else self.scale + (target - self.scale) * ZOOM_SMOOTHING
    assert self.scale is not None
    view = self.full_map if self.tracker is None else self.map
    camera = view.camera(lon, lat, bearing, self.scale)
    tiles = camera.tiles(zoom)
    self.loader.want(tiles)
    ready = self.loader.ready(tiles)
    if not any(part is not None for _, part in ready):
      return None
    keys = tuple(sorted((t, part is not None and part.stand_in) for t, part in ready))
    if keys != self.scene_tiles:
      start = time.monotonic()
      scene = dm.Scene([part for _, part in ready if part is not None])
      self.map.set_scene(scene)
      self.full_map.set_scene(scene)
      self.scene_tiles = keys
      log_if_slow("scene", start, len(keys))

    if self.last_frame is not None and self.last is not None and self._same(lon, lat, bearing, self.scale, keys, id(self.route)):
      if self.last_frame.held != held:
        self.last_frame = replace(self.last_frame, held=held)
      return self.last_frame, timestamp
    start = time.monotonic()
    if self.tracker is None:
      frame = self.full_map.render(lon, lat, bearing, self.scale)
    else:
      ahead = int(np.searchsorted(self.distance, progress, side='right'))
      rest = np.vstack([[[lon, lat]], self.route[ahead:]])
      frame = self.map.render(lon, lat, bearing, self.scale, rest, destination=(float(self.route[-1, 0]), float(self.route[-1, 1])))
    frame.held = held
    log_if_slow("frame", start, len(keys))
    self.last, self.last_frame = (lon, lat, bearing, self.scale, keys, id(self.route)), frame
    return frame, timestamp

  def _free_pose(self, sm, source: str | None) -> tuple[float, float, float, float | None, int, bool] | None:
    """the map always on without a route: (lon, lat, bearing, speed, timestamp, held) of the fix; without one where mapd_manager has the car
    on its road by the distance driven (liveMapDataTOP.placeKnown: a tunnel), else (a car park) held: the last fix's this run, else
    the one saved (a start without a fix), speed None (zoomed as it was); None without any"""
    if not self.free:
      return None
    now = time.monotonic()
    if source is not None:
      gps = sm[source]
      lon, lat = gps.longitude, gps.latitude
      if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
      bearing = gps.bearingDeg if gps.speed > 2.0 and math.isfinite(gps.bearingDeg) else self.bearing
      self.last_pose, self.saved_since_lost = (lon, lat, bearing), False
      self.dead_reckoning.car_ratio.learn(now, gps.speed, car_speed(sm))  # for a route's tunnels
      if now - self.pose_saved_t >= SAVE_POSE_S:
        self._save_pose(now)
      return lon, lat, bearing, finite_or_zero(gps.speed), sm.logMonoTime[source], False
    if self.last_pose is not None and not self.saved_since_lost:  # the fix just lost: where the car went in
      self._save_pose(now)
      self.saved_since_lost = True
    if (place := self._place_on_road(sm)) is not None:  # without a fix this run too: started again in the tunnel
      return *place, finite_or_zero(car_speed(sm)), sm.logMonoTime['carState'], False
    pose = self.last_pose if self.last_pose is not None else self._read_saved_pose()
    return (*pose, None, sm.logMonoTime['carState'], True) if pose is not None else None

  @staticmethod
  def _place_on_road(sm) -> tuple[float, float, float] | None:
    """(lon, lat, bearing) without a fix, on the freeway or in the tunnel mapd_manager has the car: by the distance driven, whatever route"""
    live = sm['liveMapDataTOP']
    if not (sm.alive.get('liveMapDataTOP') and live.placeKnown):
      return None
    place = live.placeLongitude, live.placeLatitude, live.placeBearing
    return place if all(map(math.isfinite, place)) else None

  def _save_pose(self, now: float):
    self.pose_saved_t = now
    if self.params is None or self.last_pose is None:
      return
    lon, lat, bearing = self.last_pose
    try:
      self.params.put(LAST_POSE_PARAM, {"longitude": lon, "latitude": lat, "bearing": bearing})
    except Exception:
      cloudlog.exception('navmapd: saving the last pose')

  def _read_saved_pose(self) -> tuple[float, float, float] | None:
    """NavMapLastPose, read once a run; None if missing or not a place"""
    if not self.saved_pose_read and self.params is not None:
      self.saved_pose_read = True
      try:
        value = self.params.get(LAST_POSE_PARAM)
        lon, lat, bearing = (float(value[k]) for k in ("longitude", "latitude", "bearing"))
      except (TypeError, ValueError, KeyError, OverflowError):
        return None
      if all(map(math.isfinite, (lon, lat, bearing))) and abs(lat) <= 90.0 and abs(lon) <= 180.0:
        self.saved_pose = (lon, lat, bearing % 360.0)
    return self.saved_pose

  def _same(self, lon: float, lat: float, bearing: float, scale: float, keys: tuple, route: int) -> bool:
    """the view of the last frame, as far as anyone could see"""
    assert self.last is not None
    last_lon, last_lat, last_bearing, last_scale, last_keys, last_route = self.last
    moved = float(np.hypot(*local_meters([lon, lat], [last_lon, last_lat])))
    turned = abs((bearing - last_bearing + 180.0) % 360.0 - 180.0)
    return (keys == last_keys and route == last_route and moved < SAME_METERS and turned < SAME_DEGREES and
            abs(scale - last_scale) < SAME_SCALE * last_scale)

  def sent(self, frame: dm.Frame) -> tuple[bytes, int]:
    """a frame as it's sent (display_map.frame_bytes) and its picture's number. The last frame again (the car standing still):
    neither packed again here, nor drawn again by the panel, which goes by the number"""
    if self.buffer is None or self.buffer[0] is not frame:
      self.buffer = (frame, dm.frame_bytes(frame))
      self.picture += 1
    return self.buffer[1], self.picture

  def close(self):
    self.loader.stop()


def publish_map_state(params, loader: TileLoader, last: str | None) -> str:
  """the loader's state in NavMapState for the panel's status, written as it changes (a few times a drive)"""
  state = loader.state()
  if state != last:
    params.put(dm.MAP_STATE_PARAM, state)
  return state


def main():
  sm = messaging.SubMaster(['gpsLocation', 'gpsLocationExternal', 'navRoute', 'carState', 'liveMapDataTOP'])
  params = Params()
  next_params = 0.0
  map_state = None
  server = VisionIpcServer(SERVER)
  server.create_buffers_with_sizes(VisionStreamType.VISION_STREAM_MAP, 4, dm.PANEL_WIDTH, dm.PANEL_HEIGHT, BUFFER_BYTES, dm.PANEL_WIDTH * 4,
                                   dm.PIXEL_BYTES)
  server.start_listener()
  navmap = NavMapD()
  navmap.params = params
  rk = Ratekeeper(20.0, print_delay_threshold=None)
  next_frame = 0.0
  try:
    while True:
      sm.update(0)
      now = time.monotonic()
      if now >= next_params:
        navmap.free = params.get_bool("MapAlwaysOn")
        next_params = now + PARAMS_INTERVAL
        map_state = publish_map_state(params, navmap.loader, map_state)
      if now >= next_frame:
        try:
          result = navmap.update(sm)
          if result is not None:
            frame, timestamp = result
            data, picture = navmap.sent(frame)
            server.send(VisionStreamType.VISION_STREAM_MAP, data, picture, timestamp, time.monotonic_ns())
        except Exception:
          cloudlog.exception('navmapd: frame failed')
        spent = time.monotonic() - now
        next_frame = now + max(1.0 / MAX_RATE, spent / DUTY)
      rk.keep_time()
  finally:
    navmap.close()


if __name__ == '__main__':
  main()
