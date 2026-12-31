"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import math
import time
from typing import cast

from openpilot.cereal import log
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.navigation.helpers import latest_gps_source
from openpilot.top.mapd.live_map_data.base_map_data import BaseMapData
from openpilot.top.mapd.tw_limits.cameras import KPH, CameraWatch, Found, ticket_distance
from openpilot.top.mapd.tw_limits.check import in_taiwan
from openpilot.top.mapd.tw_limits.enforcement import names_of
from openpilot.top.mapd.tw_limits.limits import NO_LIMIT, NONE_AHEAD, TUNNEL, Limit, RoadPlace, TwLimits, Way
from openpilot.top.navd.helpers import Coordinate
from openpilot.top.selfdrive.car_ratio import CarRatio

# TOP: a position older than this isn't where the car is, nor the speed limit mapd looked up there current
POSITION_STALE_S = 5.

# TOP (B-08): s after the position came back (a new drive, the localizer back after a tunnel), or a mapd (re)started,
# before mapdOut is the position's: mapd (v2) reads the GPS itself, 20 times a second, and until then still has the old
# road (or the last drive's message is what's there)
OUTPUTS_SETTLE_S = 1.

# TOP (B-43 for mapd v2): m/s (7 km/h) below which mapd's outputs are held at the last ones from moving. mapd (v2) reads
# the GPS itself and takes its bearing as the heading at any speed: stopped or creeping that's noise, and at a way's end
# (a junction's stop line) mapd picks the next way by it, and the direction by it (a one-way limit's). v1 took the
# localizer's heading only while it was known (B-43). Moving again, or HOLD_MAX_DISTANCE crept (a queue past a
# junction), mapd's own outputs as they come
# With nothing from moving to hold (a drive starting stopped, the GPS back after a tunnel), none of mapd's outputs: its
# first road is picked by a stopped GPS's bearing (0000005d: 348° ±79° with the car facing 172°, the opposite one-way
# carriageway of 羅斯福路 for its first 12 s); moving, or HOLD_MAX_DISTANCE crept, mapd's
HOLD_BELOW_SPEED = 2.
HOLD_MAX_DISTANCE = 20.  # m
# s between ticks counted as driven: mapd_manager ticks 5 times a second, its work once a second can hold one up
SPEED_MAX_DT = 2.5

# TOP: TwLimitsSource, whose limits in Taiwan: the government's (tw_limits) and OSM's where it has none, only one of them
TW_LIMITS_GOVERNMENT_FIRST, TW_LIMITS_GOVERNMENT_ONLY, TW_LIMITS_OSM_ONLY = range(3)
CAMERAS_KNOWN_S = 10.  # s mapd may be without its maps or start again
UNKNOWN_MAX_M = 300.  # m driven with a position but on no road mapd knows: after them a tunnel isn't the last road's
OTHER_ROAD_MAX_M = 100.  # m on another road mapd has the car on: after them, on none, it isn't still on the numbered road before
TW_LIMITS_CHECK_S = 1.  # s between looking for new data, and at the setting
TW_LIMITS_LOG_S = 60.  # s between logging that they fail


def valid_position(lat: float, lon: float) -> bool:
  return math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 90. and abs(lon) <= 180.


def finite_number(value) -> float | None:
  """a number that's finite, else None (true/false aren't numbers here). TOP (B-33): an integer too big for a float
  (400 digits) raised OverflowError in isfinite"""
  if isinstance(value, bool) or not isinstance(value, (int, float)):
    return None
  try:
    number = float(value)
  except OverflowError:
    return None
  return number if math.isfinite(number) else None


class OsmMapData(BaseMapData):
  """TOP: liveMapDataTOP from pfeiferj's mapd (v2), its mapdOut (msgq). mapd v1 wrote params in /dev/shm/params, and
  read the position from LastGPSPosition, written here; v2 reads the GPS itself"""
  def __init__(self):
    super().__init__()
    self.seen_mapd_pid: int | None = -1  # none yet: the first tick starts the settling
    self.settle_since = 0.
    self.speed: float | None = None  # m/s, the localizer's; None if it hasn't one
    # (limit, (limit ahead, distance), road name, road known, source) as they were moving: held below HOLD_BELOW_SPEED
    self.held: tuple | None = None
    self.held_way = 0  # mapd's road then
    self.slow_distance = 0.  # m crept since the car went under HOLD_BELOW_SPEED
    self.speed_t: float | None = None
    self.car_ratio = CarRatio()  # the car's speed over vEgo
    # TOP: Taiwan's limits (tw_limits), where the car is now
    self.tw_limits = TwLimits()
    self.tw_limit: Limit = NO_LIMIT
    self.tw_limits_source = TW_LIMITS_GOVERNMENT_FIRST
    self.tw_limits_checked = -math.inf
    self.tw_limits_t: float | None = None  # the last tw_limit's
    # the last place on a numbered road: its limits go on where mapd has no road (TwLimits.limit_aside)
    self.numbered: RoadPlace | None = None
    self.numbered_m = self.other_road_m = 0.  # m driven since, and of them on another road mapd had the car on
    self.numbered_t: float | None = None
    self.heading: float | None = None  # deg, the way the car moved last
    # TOP: the speed camera ahead (tw_limits.cameras), whatever limits are used
    self.camera_watch = CameraWatch()
    self.cameras_known = False  # the car is in Taiwan, with data that has them and maps that tell its road
    self.cameras_known_t = -math.inf
    self.camera_t: float | None = None  # the last update's
    self.mobile_cameras = True  # warned of too: MobileCameraWarning
    self.ticket_watch = CameraWatch(ticket_distance)  # the same of what else is fined for: EnforcementWarning
    self.tickets = True
    self.tw_limits_failed: float | None = None  # when it was logged that they fail
    self.lost_m = 0.  # m driven since the road and the place on it were known
    self.unknown_m = 0.  # and of them with a position: the car may be on another road by now
    # TOP: without a position on a numbered road, in a tunnel: its limits by the distance driven, None otherwise
    self.lost_limit: Limit | None = None
    self.lost_place: tuple[float, float, float] | None = None  # and where on it, for the map: (lat, lon, the way it goes, deg)
    self.left_road = True  # nor from now on: it's not known to be on that road
    self.open_name = ("", "")  # that road's (number, name) outside its tunnels: which one the car is in by then isn't known

  def try_tw_limits(self, now: float, location) -> None:
    """Taiwan's limits and cameras: when they fail, none, and the cameras not known; mapd's road and OSM's limits go on"""
    try:
      self.update_tw_limits(now, location)
    except Exception:
      if self.tw_limits_failed is None or now - self.tw_limits_failed >= TW_LIMITS_LOG_S:
        self.tw_limits_failed = now
        cloudlog.exception("tw_limits: failed")
      self.tw_limit, self.tw_limits_t, self.cameras_known, self.lost_limit, self.lost_place = NO_LIMIT, None, False, None, None
      self.camera_watch.reset()
      self.ticket_watch.reset()

  def update_tw_limits(self, now: float, location) -> None:
    """the limit of Taiwan's data on the road mapd has the car on"""
    if now - self.tw_limits_checked >= TW_LIMITS_CHECK_S:
      self.tw_limits_checked = now
      self.tw_limits.refresh()
      self.numbered = self.tw_limits.current(self.numbered)  # not on in the data before
      self.tw_limits_source = self.params.get("TwLimitsSource", return_default=True)
      self.mobile_cameras = self.params.get_bool("MobileCameraWarning")
      self.tickets = self.params.get_bool("EnforcementWarning")
    if not self.position_fresh:
      self.heading = None
    velocity = getattr(location, "velocityNED", None)
    if velocity is not None and velocity.valid and self.speed is not None and not self.slow:
      north, east = (finite_number(v) for v in list(velocity.value)[:2])
      if north is not None and east is not None:
        self.heading = math.degrees(math.atan2(east, north)) % 360.
    self.tw_limit = NO_LIMIT
    moved = self.drive_from_numbered(now)
    known = False
    cameras, tickets = None, None  # not where the car was: without a position now, by the distance driven
    if self.last_position is None or self.heading is None or not self.outputs_current or not self._road_known():
      self.tw_limits_t = None
      if self.localizer_valid:
        cameras, tickets = [], []  # on no road mapd knows, or none yet
        self.limit_beside_the_road(moved)
    else:
      dt = min(max(now - self.tw_limits_t, 0.), SPEED_MAX_DT) if self.tw_limits_t is not None else 0.
      self.tw_limits_t = now
      out = self.sm['mapdOut']
      way = Way(str(out.wayRef or ""), str(out.highwayClass), str(out.wayName or ""), self._osm_speed_limit(), self._osm_next_limit() or NONE_AHEAD)
      place = self.last_position.latitude, self.last_position.longitude, self.heading
      here = self.tw_limits.here
      limit = self.tw_limits.update(now, *place, (self.speed or 0.) * dt, way)
      if not self.localizer_valid:  # the place is the last one, and mapd's road one by a GPS without a good fix: a tunnel's was 北32
        self.tw_limits.here = here
      if self.tw_limits_source != TW_LIMITS_OSM_ONLY:
        self.tw_limit = limit
      if self.localizer_valid:
        known = True
        warned = self.camera_watch.ahead.spot.id if self.camera_watch.ahead is not None else 0
        cameras, tickets = self.tw_limits.cameras(*place, way, self.mobile_cameras, warned), self.tw_limits.tickets_near(*place, way)
        self.know_road_name()
        if self.tw_limits.here is not None:
          self.numbered, self.numbered_m, self.other_road_m = self.tw_limits.here, 0., 0.
        else:
          self.other_road_m += moved
    self.update_cameras(now, cameras, tickets, known)
    self.update_lost_limit(now, location)

  def drive_from_numbered(self, now: float) -> float:
    """m driven since the last tick. Not known, or without a position: the car may have left the numbered road"""
    dt = now - self.numbered_t if self.numbered_t is not None else math.inf
    self.numbered_t = now
    if not self.localizer_valid or self.speed is None or not 0. <= dt <= SPEED_MAX_DT:
      self.numbered = None
      return 0.
    moved = self.speed * dt
    self.numbered_m += moved
    return moved

  def limit_beside_the_road(self, moved: float) -> None:
    """TOP: mapd looked and has no road where the GPS is, 20 to 40 m aside of the one the car's on: a numbered road's limits go on while the car
    goes along it. Once it doesn't they're gone, till mapd has it on that road again. While it's not known what mapd has, there's none, and what's
    driven after another road counts as on that one still: such a pause doesn't make OTHER_ROAD_MAX_M longer"""
    if self.numbered is None:
      return
    if self.last_position is None or self.heading is None or not self.outputs_current or not self.sm['mapdOut'].tileLoaded:
      if self.other_road_m > 0.:
        self.other_road_m += moved
      return
    limit = None
    if self.other_road_m <= OTHER_ROAD_MAX_M:
      limit = self.tw_limits.limit_aside(self.numbered, self.numbered_m, self.last_position.latitude, self.last_position.longitude, self.heading)
    if limit is None:
      self.numbered = None
    elif self.tw_limits_source != TW_LIMITS_OSM_ONLY:
      self.tw_limit = limit

  def know_road_name(self) -> None:
    """of the numbered road the car is on, for its tunnels: 蔣渭水高速公路, not 石碇隧道, which 南港隧道 follows before the GPS is back"""
    if self.tw_limits.here is None:
      return
    number, name = self.tw_limits.here.road.name, self._road_name()
    if number != self.open_name[0] or (name and not (name.endswith(TUNNEL) and self.open_name[1])):
      self.open_name = number, name

  def update_lost_limit(self, now: float, location) -> None:
    """TOP: the limits of the numbered road the car was on go on in a tunnel, as its cameras do (update_cameras). They were gone 3 s in, and
    the last one shown 500 m on: 國道5號 had none for 2.5 min through 石碇隧道 and 南港隧道. Only while the localizer, that reckons where the
    car is from the camera, the IMU and the last fix, has it on that road"""
    self.lost_limit = self.lost_place = None
    no_fix = latest_gps_source(self.sm) is None
    # the localizer goes on without the GPS for 2 s, mapd doesn't: no road at once. And back in the open mapd has none for OUTPUTS_SETTLE_S
    waiting = self.mapd_running() and (now - self.settle_since < OUTPUTS_SETTLE_S or (not self._road_known() and no_fix))
    if self.localizer_valid and not waiting:
      self.left_road = False
    else:
      position, limit = list(location.positionGeodetic.value), None
      if not self.left_road and self.unknown_m <= UNKNOWN_MAX_M and self.sm.alive['liveLocationKalman'] and len(position) >= 2 and \
         valid_position(*position[:2]):
        limit = self.tw_limits.limit_on(self.lost_m, *position[:2], gps=bool(location.gpsOK))
      self.left_road = limit is None  # until mapd has the car's road again, wherever it goes now; and once a drive ended
      if self.tw_limits_source != TW_LIMITS_OSM_ONLY:
        self.lost_limit = limit
    if no_fix and not self.left_road:
      self.lost_place = self.tw_limits.lost_place(self.lost_m)

  def camera_speed(self) -> float | None:
    """m/s: the localizer's, or the car's while it has none, in a tunnel: 區間測速 is in some, and more than one camera in 雪山隧道"""
    if self.speed is not None and self.localizer_valid:
      return self.speed
    speed = self.car_speed()
    return speed * self.car_ratio.value if speed is not None else self.speed

  def car_speed(self) -> float | None:
    """vEgo, None if it isn't known"""
    return finite_number(self.sm['carState'].vEgo) if self.sm.alive['carState'] and self.sm.valid['carState'] else None

  def update_cameras(self, now: float, found: list[Found] | None, tickets: list[Found] | None, known: bool) -> None:
    """known: the road and the place on it are the car's now"""
    if self.camera_t is not None and now - self.camera_t >= POSITION_STALE_S:  # this process was held up: the car isn't where it was
      self.camera_watch.reset()
      self.ticket_watch.reset()
      self.unknown_m = math.inf
    # all of the time, of a late tick too: a stretch's average is where the car is now over it
    dt = min(max(now - self.camera_t, 0.), POSITION_STALE_S) if self.camera_t is not None else 0.
    self.camera_t = now
    if self.position_fresh and self.last_position is not None:  # without a position, a tunnel: as it was
      here = self.tw_limits.has_cameras and in_taiwan(self.last_position.latitude, self.last_position.longitude)
      if here and self.outputs_current and self.sm['mapdOut'].tileLoaded:
        self.cameras_known_t = now
      self.cameras_known = here and now - self.cameras_known_t < CAMERAS_KNOWN_S
    speed = self.camera_speed()
    moved, lost = (speed or 0.) * dt, found is None
    self.lost_m = 0. if known else self.lost_m + moved
    self.unknown_m = 0. if known else self.unknown_m + (0. if lost else moved)
    if found is None and self.unknown_m <= UNKNOWN_MAX_M and (on_road := self.tw_limits.go_on(self.lost_m)) is not None:
      found, tickets = [f for f in on_road if not f.spot.kinds and (self.mobile_cameras or not f.spot.mobile)], [f for f in on_road if f.spot.kinds]
    self.camera_watch.update(dt, speed, found, lost)
    self.ticket_watch.update(dt, speed, tickets if self.tickets else [], lost)

  def fill_speed_camera(self, camera) -> None:
    camera.known = self.cameras_known
    camera.passedId = self.camera_watch.last_passed
    if (ahead := self.camera_watch.ahead) is not None:
      camera.ahead = True
      camera.id, camera.average, camera.limit = ahead.spot.id, ahead.spot.section, ahead.spot.limit * KPH
      camera.distance, camera.mobile = max(ahead.distance, 0.), ahead.spot.mobile
    if (section := self.camera_watch.section) is not None:
      camera.inStretch, camera.stretchLength = True, section.spot.length
      camera.stretchLimit, camera.stretchLeft, camera.stretchAverage = section.spot.limit * KPH, max(section.left, 0.), section.average

  def fill_enforcement(self, enforcement) -> None:
    if (ahead := self.ticket_watch.ahead) is not None:
      enforcement.ahead, enforcement.id = True, ahead.spot.place or ahead.spot.id  # told of once
      enforcement.distance, enforcement.kinds = max(ahead.distance, 0.), names_of(self.ticket_watch.kinds)

  @property
  def osm_limits(self) -> bool:
    """OSM's limits are used where Taiwan's data has none"""
    return self.tw_limits_source != TW_LIMITS_GOVERNMENT_ONLY or self.last_position is None or \
      not in_taiwan(self.last_position.latitude, self.last_position.longitude)

  def update_outputs_current(self, now: float, position_came_back: bool) -> None:
    pid = self.mapd_pid()
    if pid != self.seen_mapd_pid or position_came_back:
      self.seen_mapd_pid = pid
      self.settle_since = now
    # (F-06, B-08) and from a mapd that's sending: SubMaster keeps its last message, an old road's, after it stopped
    self.outputs_current = bool(pid is not None and now - self.settle_since >= OUTPUTS_SETTLE_S
                                and self.sm.alive['mapdOut'] and self.sm.valid['mapdOut'])

  def update_location(self) -> None:
    location = self.sm['liveLocationKalman']
    position = list(location.positionGeodetic.value)
    # TOP (F-39): from a localizer that's still sending: SubMaster keeps its last message, whose position kept looking
    # current after it stopped. And one that's a place
    # (B-38) and from GPS: dead reckoning without it (a tunnel, the GPS lost) passed for tens of seconds before
    self.localizer_valid = bool(self.sm.alive['liveLocationKalman'] and location.status == log.LiveLocationKalman.Status.valid
                                and location.gpsOK and location.positionGeodetic.valid and len(position) >= 2
                                and valid_position(*position[:2]))

    now = time.monotonic()
    # by now, not by the last time: this process may have been held up
    was_fresh = self.last_valid_t is not None and now - self.last_valid_t < POSITION_STALE_S
    if not was_fresh:
      self.held = self.heading = None
    if self.localizer_valid:
      self.last_position = Coordinate(position[0], position[1])
      self.last_valid_t = now

    # TOP: the position saved from an earlier drive, or the last one before the localizer lost it, isn't where the car is
    self.position_fresh = self.last_valid_t is not None and now - self.last_valid_t < POSITION_STALE_S
    self.update_outputs_current(now, self.position_fresh and not was_fresh)

    # the localizer's speed, None without a valid one (locationd: at a start and after a reset it's about 0, whatever the
    # car does) or once it stopped sending: then mapd's outputs as they come, and what's held kept as it is
    velocity = getattr(location, "velocityDevice", None)
    usable = velocity is not None and velocity.valid and self.sm.alive['liveLocationKalman']
    value = [finite_number(v) for v in (list(velocity.value) if usable else [])]
    self.speed = math.hypot(*cast(list[float], value[:3])) if len(value) >= 3 and None not in value[:3] else None
    if self.speed is not None:
      # TOP: late ticks, a second and more, are counted (0 < dt < 1 skipped them: never released crept)
      if self.slow and self.speed_t is not None and 0. < now - self.speed_t <= SPEED_MAX_DT:
        self.slow_distance += self.speed * (now - self.speed_t)
      elif not self.slow:
        self.slow_distance = 0.
      self.speed_t = now
    self.car_ratio.learn(now, self.speed if self.localizer_valid else None, self.car_speed())
    self.try_tw_limits(now, location)
    if not self.position_fresh:
      self.held = None  # another drive, or after a tunnel: not where the car is
    elif self.speed is not None and self.outputs_current and (not self.slow or self.other_road_chosen):
      self.held_way = self.sm['mapdOut'].wayId
      self.held = (self._speed_limit(), self._next_speed_limit_and_distance(), self._road_name(), self._road_known(),
                   self._source())

  @property
  def other_road_chosen(self) -> bool:
    """the driver chose the road over or under the one held, at a stop: its limit then"""
    out = self.sm['mapdOut']
    return bool(out.roadLevelChosen) and self._road_known() and out.wayId != self.held_way

  @property
  def slow(self) -> bool:
    return self.speed is not None and self.speed < HOLD_BELOW_SPEED

  @property
  def holding(self) -> bool:
    """stopped or creeping (not HOLD_MAX_DISTANCE yet), with mapd's outputs from moving to hold"""
    return self.slow and self.slow_distance < HOLD_MAX_DISTANCE and self.held is not None

  @property
  def waiting(self) -> bool:
    """stopped or creeping (not HOLD_MAX_DISTANCE yet) with nothing from moving to hold: mapd's road isn't known yet"""
    return self.slow and self.slow_distance < HOLD_MAX_DISTANCE and self.held is None

  @property
  def lost(self) -> Limit | None:
    """the lost_limit used. Where Taiwan's data has none on this road, or stopped: first what mapd had, while that's fresh"""
    limit = self.lost_limit
    return limit if limit is not None and not self.holding and (limit.limit > 0. or not self.position_fresh) else None

  @property
  def goes_on(self) -> bool:
    return self.lost is not None

  @property
  def place(self) -> tuple[float, float, float] | None:
    return self.lost_place

  def get_current_speed_limit(self) -> float:
    if (lost := self.lost) is not None:
      return lost.limit
    if self.held is not None and self.holding:
      return self.held[0]
    return 0. if self.waiting else self._speed_limit()

  def get_current_road_name(self) -> str:
    if self.goes_on:
      return self.open_name[1]
    if self.held is not None and self.holding:
      return self.held[2]
    return "" if self.waiting else self._road_name()

  def get_road_known(self) -> bool:
    if self.goes_on:
      return True
    if self.held is not None and self.holding:
      return self.held[3]
    return False if self.waiting else self._road_known()

  def get_speed_limit_source(self) -> str:
    if (lost := self.lost) is not None:
      return lost.source
    if self.held is not None and self.holding:
      return self.held[4]
    return "none" if self.waiting else self._source()

  def get_next_speed_limit_and_distance(self) -> tuple[float, float]:
    if (lost := self.lost) is not None:
      return lost.ahead, lost.ahead_distance
    if self.held is not None and self.holding:
      return self.held[1]
    return (0., 0.) if self.waiting else self._next_speed_limit_and_distance()

  def get_road_level(self) -> tuple[str, bool]:
    out = self.sm['mapdOut']
    return str(out.roadLevel), bool(out.roadLevelChosen)

  def _speed_limit(self) -> float:
    if self.tw_limit.limit > 0.:
      return self.tw_limit.limit
    return self._osm_speed_limit() if self.osm_limits else 0.

  def _source(self) -> str:
    if self.tw_limit.limit > 0.:
      return self.tw_limit.source
    return "osm" if self._speed_limit() > 0. else "none"

  def _osm_speed_limit(self) -> float:
    if not self.sm['mapdOut'].tileLoaded:  # past the downloaded maps' edge mapd keeps the last road, with its limit
      return 0.
    limit = finite_number(self.sm['mapdOut'].speedLimit)  # TOP (B-33): what isn't a finite number is none
    return limit if limit is not None and limit > 0. else 0.

  def _road_name(self) -> str:
    return str(self.sm['mapdOut'].roadName or "")

  def _road_known(self) -> bool:
    """mapd has the car on a road: its tile loaded, a way chosen (one with no limit too). Not while it found none"""
    out = self.sm['mapdOut']
    return bool(out.tileLoaded and out.wayId != 0 and str(out.waySelectionType) != "fail")

  def _next_speed_limit_and_distance(self) -> tuple[float, float]:
    """(the limit ahead, m to where it starts), (0, 0) for none. mapd (v2) gives the distance along the road (v1 a
    place, the distance taken here in a straight line). TOP (F-44): none either without a distance that's a number
    ahead: a limit at a distance of 0 or behind would show as starting here. TOP: Taiwan's data's on a road it has"""
    if self.tw_limit.ahead > 0.:
      return self.tw_limit.ahead, self.tw_limit.ahead_distance
    if self.tw_limit.source in ("sign", "freeway") or not self.osm_limits:
      return 0., 0.
    return self._osm_next_limit() or (0., 0.)

  def _osm_next_limit(self) -> tuple[float, float] | None:
    """OSM's next other limit and the m to it"""
    out = self.sm['mapdOut']
    limit, distance = finite_number(out.nextSpeedLimit), finite_number(out.nextSpeedLimitDistance)
    if not out.tileLoaded or limit is None or limit <= 0. or distance is None or distance <= 0.:
      return None
    return limit, distance
