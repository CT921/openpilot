"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import math
import re
import time

import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom
from openpilot.common.constants import CV
from openpilot.common.gps import get_gps_location_service
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.common.swaglog import cloudlog
from openpilot.top import PARAMS_UPDATE_PERIOD
from openpilot.top.selfdrive.controls.lib.speed_limit import LIMIT_MAX_MAP_DATA_AGE, LIMIT_ADAPT_ACC, LIMIT_ADAPT_LEAD_TIME, LIMIT_MIN_SPEED, \
                                                             LIMIT_LAST_MAX_DISTANCE, LIMIT_LAST_OTHER_ROAD_DISTANCE, \
                                                             LIMIT_LAST_OTHER_ROAD_MESSAGES, MAX_SPEED_LIMIT
from openpilot.top.selfdrive.controls.lib.speed_limit.common import Policy, OffsetType
from openpilot.top.selfdrive.controls.lib.speed_limit.helpers import gps_service, message_age

SpeedLimitSource = custom.LongitudinalPlanTOP.SpeedLimit.Source

ALL_SOURCES = tuple(SpeedLimitSource.schema.enumerants.values())


# TOP (F-15): the offset range the settings offer (km/h or mph, or %)
OFFSET_RANGE = (-30, 30)
# TOP (B-25): s a liveMapDataTOP message is used for. SubMaster's alive took it for 10 s (at 1 Hz): once mapd_manager stopped,
# its last limit and the distance to the one ahead (not counted down meanwhile, ~300 m at 30 m/s) were used that long
MAP_DATA_MAX_MSG_AGE = 3.
# TOP (B-26): the longest time between two updates counted as driven (the planner runs on modelV2, 20 Hz)
MAX_FRAME_DT = 1.


def _enum(cls, value, default):
  """value as a member of cls, else default: a param holding what the settings can't make (corrupt, another fork's)"""
  try:
    return cls(value)
  except (ValueError, TypeError):
    return default


# TOP: a road's section, part of its name in Taiwan ("中正路一段", "中豐路山頂段"): the same road for the map's last limit
_SECTION = re.compile(r"^(.+?[路街道線])[^路街道線\s]{1,4}段$")


def road_of(name) -> str:
  """the road a way's name (mapd: its name, else its ref) is part of. Not a name (the tests' stand-ins): none"""
  if not isinstance(name, str):
    return ""
  name = name.strip()
  section = _SECTION.match(name)
  return section.group(1) if section else name


def usable_limit(speed_limit: float) -> float:
  """TOP (B-24): a speed limit from the map or the car if it is one, finite and from LIMIT_MIN_SPEED (30 km/h, 8.333 m/s,
  is one) to MAX_SPEED_LIMIT, else 0. (none). The map's inf went on to SLA (round() raised: plannerd crashed every
  frame), and the car's 0.1 m/s was a limit to brake to. LIMIT_MIN_SPEED is what the limit controllers take as the
  lowest one; posted limits under 30 km/h (a 20 km/h lane, a 15 mph school zone) are left to the driver, as a
  decoding error's small number is"""
  return float(speed_limit) if math.isfinite(speed_limit) and LIMIT_MIN_SPEED <= speed_limit < MAX_SPEED_LIMIT else 0.


def gps_fix_age(gps_data) -> float:
  """TOP: how old the fix is. Its time is GPS (Unix) time, which timed keeps the clock on: against time.monotonic()
  (time since boot) every fix looked fresh, map data never expired and the limit ahead never came."""
  return time.time() - gps_data.unixTimestampMillis * 1e-3  # noqa: TID251 - GPS time is Unix time


def current(sm, service: str, valid: bool = False) -> bool:
  """TOP: the service's messages still coming (and valid, if asked). The longitudinal maneuver tests hand the planner a
  dict of messages, not a SubMaster: theirs count as current, as LongitudinalPlannerTOP takes them (hasattr updated)"""
  if not hasattr(sm, "alive"):
    return True
  return bool(sm.alive[service] and (not valid or sm.valid[service]))


class SpeedLimitResolver:
  limit_solutions: dict[custom.LongitudinalPlanTOP.SpeedLimit.Source, float]
  distance_solutions: dict[custom.LongitudinalPlanTOP.SpeedLimit.Source, float]
  v_ego: float
  speed_limit: float
  speed_limit_last: float
  speed_limit_final: float
  speed_limit_final_last: float
  distance: float
  source: custom.LongitudinalPlanTOP.SpeedLimit.Source
  speed_limit_offset: float

  def __init__(self):
    self.params = Params()
    self.frame = -1
    self.dt = DT_MDL  # TOP (B-26): s since the last update
    self._frame_time: int | None = None

    self._gps_location_service = get_gps_location_service(self.params)
    self.limit_solutions = {}  # Store for speed limit solutions from different sources
    self.distance_solutions = {}  # Store for distance to current speed limit start for different sources

    self._unusable_logged: set[tuple[str, str]] = set()
    self._read_params()
    self._policy_to_sources_map = {
      Policy.car_state_only: [SpeedLimitSource.car],
      Policy.map_data_only: [SpeedLimitSource.map],
      Policy.car_state_priority: [SpeedLimitSource.car, SpeedLimitSource.map],
      Policy.map_data_priority: [SpeedLimitSource.map, SpeedLimitSource.car],
      Policy.combined: [SpeedLimitSource.car, SpeedLimitSource.map],
    }
    self.source = SpeedLimitSource.none
    for source in ALL_SOURCES:
      self._reset_limit_sources(source)

    self.speed_limit = 0.
    self.speed_limit_last = 0.
    self.speed_limit_final = 0.
    self.speed_limit_final_last = 0.
    self.speed_limit_offset = 0.
    self.v_ego = 0.
    self.dash_ratio = 1.  # TOP: the dash's speed, the limits', over v_ego (helpers.DashRatio)
    self.distance_without_limit = 0.  # m, since the last limit from any source (TOP, F-06)
    # TOP: the road (road_of) the map's last limit was on; None if the last limit wasn't the map's
    self.last_map_road: str | None = None
    self.map_road: str | None = None  # this frame's road from the map, None without one (no map data, no road found)
    self.map_road_message: int | None = None  # the liveMapDataTOP (its logMonoTime) map_road is from
    self.other_road_distance = 0.  # m on another road than last_map_road, without a limit
    self.other_road_messages = 0  # map messages one after another on it
    self.other_road_last_message: int | None = None

  def update_speed_limit_states(self) -> None:
    self.speed_limit_final = self.speed_limit + self.speed_limit_offset
    if self.speed_limit > 0.:
      # TOP: a negative offset (down to -30 or -30 %) doesn't take the target below LIMIT_MIN_SPEED, or below the limit
      # itself where that's lower: at 0 or less the cruise law braked to a stop
      self.speed_limit_final = max(self.speed_limit_final, min(self.speed_limit, LIMIT_MIN_SPEED))

    if self.speed_limit > 0.:
      self.speed_limit_last = self.speed_limit
      self.speed_limit_final_last = self.speed_limit_final
      self.distance_without_limit = 0.
      self.last_map_road = self.map_road if self.source == SpeedLimitSource.map else None
      self.other_road_distance, self.other_road_messages, self.other_road_last_message = 0., 0, None
    elif self.speed_limit_last > 0.:
      # TOP (F-06): the last limit used to stay for the rest of the drive, on any road after it. Distance, not time:
      # it stays while stopped (a red light) and goes sooner the faster the car goes. TOP (B-26): over the time that
      # passed, not a frame's: with modelV2 at 10 Hz it was kept for 1000 m
      driven = max(self.v_ego, 0.) * self.dt
      self.distance_without_limit += driven
      # TOP: the map's last limit, on another road the map has the car on (another name: a turn, the exit) with no limit,
      # isn't this road's: it went on for 500 m (an untagged street after a 70 road). Kept on the same road (a stretch
      # missing from the map, its next section) and without the map's road (no data, none found), as before
      on_another_road = self.last_map_road is not None and self.map_road is not None and self.map_road != self.last_map_road
      if on_another_road:
        self.other_road_distance += driven
        if self.map_road_message != self.other_road_last_message:
          self.other_road_messages += 1
          self.other_road_last_message = self.map_road_message
      else:
        self.other_road_distance, self.other_road_messages, self.other_road_last_message = 0., 0, None
      if self.distance_without_limit > LIMIT_LAST_MAX_DISTANCE or \
         (self.other_road_distance >= LIMIT_LAST_OTHER_ROAD_DISTANCE and self.other_road_messages >= LIMIT_LAST_OTHER_ROAD_MESSAGES):
        self.forget_last()

  def forget_last(self) -> None:
    """TOP (F-06): no limit kept from before openpilot engaged: the last one bridges a gap while engaged (a sign the
    camera lost), not one from the drive before engaging, maybe on another road"""
    self.speed_limit_last = 0.
    self.speed_limit_final_last = 0.
    self.distance_without_limit = 0.
    self.last_map_road = None
    self.other_road_distance, self.other_road_messages, self.other_road_last_message = 0., 0, None

  @property
  def speed_limit_valid(self) -> bool:
    return self.speed_limit > 0.

  @property
  def speed_limit_last_valid(self) -> bool:
    return self.speed_limit_last > 0.

  def _unusable(self, key: str, value, used) -> None:
    """log a setting that can't be used, once per value (it's read every few seconds)"""
    if (key, repr(value)) not in self._unusable_logged:
      self._unusable_logged.add((key, repr(value)))
      cloudlog.warning(f"speed limit: {key}={value!r} can't be used, using {used!r}")

  def _read_params(self) -> None:
    # TOP (F-15): what the settings can't make falls back to the default: an unknown policy or offset type raised in
    # plannerd (KeyError, NotImplementedError) on every frame, even with the speed limit only shown
    policy = self.params.get("SpeedLimitPolicy", return_default=True)
    self.policy = _enum(Policy, policy, Policy.map_data_priority)
    if self.policy != policy:
      self._unusable("SpeedLimitPolicy", policy, self.policy)
    self.is_metric = self.params.get_bool("IsMetric")
    offset_type = self.params.get("SpeedLimitOffsetType", return_default=True)
    self.offset_type = _enum(OffsetType, offset_type, OffsetType.off)
    if self.offset_type != offset_type:
      self._unusable("SpeedLimitOffsetType", offset_type, self.offset_type)
    offset = self.params.get("SpeedLimitValueOffset", return_default=True)
    try:
      self.offset_value = min(max(int(offset), OFFSET_RANGE[0]), OFFSET_RANGE[1])
    except (ValueError, TypeError, OverflowError):
      self.offset_value = 0
    if self.offset_value != offset:
      self._unusable("SpeedLimitValueOffset", offset, self.offset_value)

  def update_params(self):
    if self.frame % int(PARAMS_UPDATE_PERIOD / DT_MDL) == 0:
      self._read_params()

  def _get_speed_limit_offset(self) -> float:
    if self.offset_type == OffsetType.off:
      return 0
    elif self.offset_type == OffsetType.fixed:
      return float(self.offset_value * (CV.KPH_TO_MS if self.is_metric else CV.MPH_TO_MS))
    elif self.offset_type == OffsetType.percentage:
      return float(self.offset_value * 0.01 * self.speed_limit)
    else:
      raise NotImplementedError("Offset not supported")

  def _reset_limit_sources(self, source: custom.LongitudinalPlanTOP.SpeedLimit.Source) -> None:
    self.limit_solutions[source] = 0.
    self.distance_solutions[source] = 0.

  def _get_from_car_state(self, sm: messaging.SubMaster) -> None:
    self._reset_limit_sources(SpeedLimitSource.car)
    # TOP (F-15): from a carStateTOP still coming, and only a number that is a limit (as the map's, MAX_SPEED_LIMIT): a
    # stopped card's last limit stayed, and NaN, a negative or a unit mistake went on to the planner (NaN and inf fail
    # the range check)
    # TOP (B-24): and valid (card: canValid), as the map's must be: a carStateTOP decoded from bad CAN is no limit; and one
    # usable_limit takes
    if current(sm, 'carStateTOP', valid=True):
      self.limit_solutions[SpeedLimitSource.car] = usable_limit(sm['carStateTOP'].speedLimit)
    self.distance_solutions[SpeedLimitSource.car] = 0.

  def _get_from_map_data(self, sm: messaging.SubMaster) -> None:
    self._reset_limit_sources(SpeedLimitSource.map)
    self.map_road = None
    self._process_map_data(sm)

  def _process_map_data(self, sm: messaging.SubMaster) -> None:
    gps_data = sm[gps_service(sm, self._gps_location_service)]  # TOP (B-27): the one plannerd subscribed
    map_data = sm['liveMapDataTOP']

    # TOP: without a fix, mapd's position is old; a clock off from GPS time can't tell the fix's age. In a tunnel the limits of the
    # road the car was on go on by the distance driven instead (goesOn: not one of the tests' stand-ins)
    if getattr(map_data, "goesOn", False) is not True and (not gps_data.hasFix or abs(gps_fix_age(gps_data)) > LIMIT_MAX_MAP_DATA_AGE):
      return
    # TOP: nor from map data that stopped coming, or that mapd_manager marked invalid (an old position). TOP (B-25): nor
    # from a message older than MAP_DATA_MAX_MSG_AGE
    if not current(sm, 'liveMapDataTOP', valid=True) or message_age(sm, 'liveMapDataTOP') > MAP_DATA_MAX_MSG_AGE:
      return

    # TOP: the road the map has the car on, with or without a limit (roadKnown: not one of the tests' stand-ins)
    if getattr(map_data, "roadKnown", False) is True:
      self.map_road = road_of(map_data.roadName)
      self.map_road_message = sm.logMonoTime['liveMapDataTOP'] if hasattr(sm, "logMonoTime") else None

    # TOP (B-24): the Valid flags said only that mapd has one, not that it's a number: one usable_limit takes
    speed_limit = usable_limit(map_data.speedLimit) if map_data.speedLimitValid else 0.
    next_speed_limit = usable_limit(map_data.speedLimitAhead) if map_data.speedLimitAheadValid else 0.

    self._calculate_map_data_limits(sm, speed_limit, next_speed_limit)

  def _calculate_map_data_limits(self, sm: messaging.SubMaster, speed_limit: float, next_speed_limit: float) -> None:
    map_data = sm['liveMapDataTOP']

    # TOP (B-25): the distance ahead is the map data's, counted down by the message's age, the time driven since. It was
    # by the GPS fix's age (the planner's latest fix, ~0.1 s old), whatever the age of the map data it went with
    distance_since_map_data = self.v_ego * message_age(sm, 'liveMapDataTOP')
    # TOP (B-24): a limit ahead at a distance that isn't one (NaN, inf, negative) isn't one: max(0., NaN) is 0, and a
    # negative one went to 0 too, the limit ahead taken as here
    ahead_distance = map_data.speedLimitAheadDistance
    if not (math.isfinite(ahead_distance) and ahead_distance >= 0.):
      next_speed_limit = 0.
      ahead_distance = 0.
    distance_to_speed_limit_ahead = max(0., ahead_distance - distance_since_map_data)

    self.limit_solutions[SpeedLimitSource.map] = speed_limit
    self.distance_solutions[SpeedLimitSource.map] = 0.

    # TOP (B-18): only a limit ahead lower than this one is adapted to (lower than the speed, without one here), from the
    # speed the car is heading for: this limit, or its own if it's faster. It went by the speed alone: at 80 km/h in a 50
    # zone a 70 ahead was taken 58 m before it, the target raised while still in the 50; and at 45 km/h in a 90 zone a
    # 50 ahead wasn't until the car, heading for 90, was over 50, with little room left to slow down
    # TOP: the limits as the car's own speed there, and LIMIT_ADAPT_LEAD_TIME earlier
    v_limit, v_next = speed_limit / self.dash_ratio, next_speed_limit / self.dash_ratio
    v_ref = max(self.v_ego, v_limit)
    if 0. < v_next < (v_limit if v_limit > 0. else self.v_ego):
      adapt_time = (v_next - v_ref) / LIMIT_ADAPT_ACC
      adapt_distance = v_ref * (adapt_time + LIMIT_ADAPT_LEAD_TIME) + 0.5 * LIMIT_ADAPT_ACC * adapt_time ** 2

      if distance_to_speed_limit_ahead <= adapt_distance:
        self.limit_solutions[SpeedLimitSource.map] = next_speed_limit
        self.distance_solutions[SpeedLimitSource.map] = distance_to_speed_limit_ahead

  def _get_source_solution_according_to_policy(self) -> custom.LongitudinalPlanTOP.SpeedLimit.Source:
    sources_for_policy = self._policy_to_sources_map[self.policy]

    if self.policy != Policy.combined:
      # They are ordered in the order of preference, so we pick the first that's non-zero
      for source in sources_for_policy:
        if self.limit_solutions[source] > 0.:
          return source
      return SpeedLimitSource.none

    sources_with_limits = [(s, limit) for s, limit in [(s, self.limit_solutions[s]) for s in sources_for_policy] if limit > 0.]
    if sources_with_limits:
      return min(sources_with_limits, key=lambda x: x[1])[0]

    return SpeedLimitSource.none

  def _resolve_limit_sources(self, sm: messaging.SubMaster) -> tuple[float, float, custom.LongitudinalPlanTOP.SpeedLimit.Source]:
    """Get limit solutions from each data source"""
    self._get_from_car_state(sm)
    self._get_from_map_data(sm)

    source = self._get_source_solution_according_to_policy()
    speed_limit = self.limit_solutions[source] if source else 0.
    distance = self.distance_solutions[source] if source else 0.

    return speed_limit, distance, source

  def _frame_dt(self, sm) -> float:
    """TOP (B-26): s since the last update, from modelV2's times (the planner runs on it); DT_MDL when they aren't there
    (a test's stand-in, the maneuvers' dict) or go backwards"""
    times = getattr(sm, "logMonoTime", None)
    t = times.get("modelV2") if isinstance(times, dict) else None
    prev, self._frame_time = self._frame_time, t
    if not t or not prev or t <= prev:
      return DT_MDL
    return min((t - prev) * 1e-9, MAX_FRAME_DT)

  def update(self, v_ego: float, sm: messaging.SubMaster, dash_ratio: float = 1.) -> None:
    self.v_ego = v_ego
    self.dash_ratio = dash_ratio
    self.dt = self._frame_dt(sm)
    self.update_params()

    self.speed_limit, self.distance, self.source = self._resolve_limit_sources(sm)
    self.speed_limit_offset = self._get_speed_limit_offset()

    self.update_speed_limit_states()

    self.frame += 1
