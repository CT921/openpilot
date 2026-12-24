"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import math
import time
from typing import cast

from openpilot.cereal import log
from openpilot.top.mapd.live_map_data.base_map_data import BaseMapData
from openpilot.top.mapd.tw_limits.check import in_taiwan
from openpilot.top.mapd.tw_limits.limits import NO_LIMIT, Limit, TwLimits, Way
from openpilot.top.navd.helpers import Coordinate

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
TW_LIMITS_CHECK_S = 1.  # s between looking for new data, and at the setting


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
    # TOP: Taiwan's limits (tw_limits), where the car is now
    self.tw_limits = TwLimits()
    self.tw_limit: Limit = NO_LIMIT
    self.tw_limits_source = TW_LIMITS_GOVERNMENT_FIRST
    self.tw_limits_checked = -math.inf
    self.tw_limits_t: float | None = None  # the last tw_limit's
    self.heading: float | None = None  # deg, the way the car moved last

  def update_tw_limits(self, now: float, location) -> None:
    """the limit of Taiwan's data on the road mapd has the car on"""
    if now - self.tw_limits_checked >= TW_LIMITS_CHECK_S:
      self.tw_limits_checked = now
      self.tw_limits.refresh()
      self.tw_limits_source = self.params.get("TwLimitsSource", return_default=True)
    if not self.position_fresh:
      self.heading = None
    velocity = getattr(location, "velocityNED", None)
    if velocity is not None and velocity.valid and self.speed is not None and not self.slow:
      north, east = (finite_number(v) for v in list(velocity.value)[:2])
      if north is not None and east is not None:
        self.heading = math.degrees(math.atan2(east, north)) % 360.
    self.tw_limit = NO_LIMIT
    if self.last_position is None or self.heading is None or not self.outputs_current or not self._road_known() or \
       self.tw_limits_source == TW_LIMITS_OSM_ONLY:
      self.tw_limits_t = None
      return
    dt = min(max(now - self.tw_limits_t, 0.), SPEED_MAX_DT) if self.tw_limits_t is not None else 0.
    self.tw_limits_t = now
    out = self.sm['mapdOut']
    way = Way(str(out.wayRef or ""), str(out.highwayClass), str(out.wayName or ""), self._osm_speed_limit())
    self.tw_limit = self.tw_limits.update(now, self.last_position.latitude, self.last_position.longitude, self.heading,
                                          (self.speed or 0.) * dt, way)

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
    if self.localizer_valid:
      self.last_position = Coordinate(position[0], position[1])
      self.last_valid_t = now

    # TOP: the position saved from an earlier drive, or the last one before the localizer lost it, isn't where the car is
    was_fresh = self.position_fresh
    self.position_fresh = self.last_valid_t is not None and now - self.last_valid_t < POSITION_STALE_S
    self.update_outputs_current(now, self.position_fresh and not was_fresh)

    # the localizer's speed, None without a valid one: then mapd's outputs as they come, and what's held kept as it is
    velocity = getattr(location, "velocityDevice", None)
    value = [finite_number(v) for v in (list(velocity.value) if velocity is not None and velocity.valid else [])]
    self.speed = math.hypot(*cast(list[float], value[:3])) if len(value) >= 3 and None not in value[:3] else None
    if self.speed is not None:
      # TOP: late ticks, a second and more, are counted (0 < dt < 1 skipped them: never released crept)
      if self.slow and self.speed_t is not None and 0. < now - self.speed_t <= SPEED_MAX_DT:
        self.slow_distance += self.speed * (now - self.speed_t)
      elif not self.slow:
        self.slow_distance = 0.
      self.speed_t = now
    self.update_tw_limits(now, location)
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

  def get_current_speed_limit(self) -> float:
    if self.held is not None and self.holding:
      return self.held[0]
    return 0. if self.waiting else self._speed_limit()

  def get_current_road_name(self) -> str:
    if self.held is not None and self.holding:
      return self.held[2]
    return "" if self.waiting else self._road_name()

  def get_road_known(self) -> bool:
    if self.held is not None and self.holding:
      return self.held[3]
    return False if self.waiting else self._road_known()

  def get_speed_limit_source(self) -> str:
    if self.held is not None and self.holding:
      return self.held[4]
    return "none" if self.waiting else self._source()

  def get_next_speed_limit_and_distance(self) -> tuple[float, float]:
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
    out = self.sm['mapdOut']
    limit, distance = finite_number(out.nextSpeedLimit), finite_number(out.nextSpeedLimitDistance)
    if not out.tileLoaded or limit is None or limit <= 0. or distance is None or distance <= 0.:
      return 0., 0.
    return limit, distance
