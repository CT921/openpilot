import math
from collections.abc import Callable

import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom
from openpilot.common.gps import get_gps_location_service
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.top import PARAMS_UPDATE_PERIOD
from openpilot.top.mapd import MAPD_CURVE_LAT_A, mapd_curve_lat_a_applied
from openpilot.top.selfdrive.controls.lib.curve_speed.learned import PRIOR
from openpilot.top.selfdrive.controls.lib.curve_speed.learner import curvature_of
from openpilot.top.selfdrive.controls.lib.smart_cruise_control import MIN_V
from openpilot.top.selfdrive.controls.lib.speed_limit import LIMIT_MAX_MAP_DATA_AGE
from openpilot.top.selfdrive.controls.lib.speed_limit.helpers import gps_service
from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_resolver import current, gps_fix_age

MapState = VisionState = custom.LongitudinalPlanTOP.SmartCruiseControl.MapState

ACTIVE_STATES = (MapState.turning, )
ENABLED_STATES = (MapState.enabled, MapState.overriding, *ACTIVE_STATES)

TARGET_ACCEL = -1.2  # m/s^2 should match up with the long planner limit


# TOP: m/s, mapd's curve speeds under it aren't a road's curve (a 4.5 m radius at 2.0 m/s^2): mapd averages the curvature
# of the way's points and has no bound for it, a junction's corner on the way it predicts (the car going straight on)
# gave fractions of a m/s, and M-TSC braked to MIN_V (20 km/h) for them. A hairpin's (10 m: 4.5 m/s) is over it
MIN_MAP_CURVE_SPEED = 3.
# and over it isn't a curve speed (252 km/h; mapd counts curves up to 10 mph over the car's speed): none, not a number
# carried into learned_speed's curvature (MAPD_CURVE_LAT_A / v^2)
MAX_MAP_CURVE_SPEED = 70.
# TOP: s a higher curve speed from mapd (or none ahead) waits before it's taken; a lower one is taken at once. mapd's
# speed going up and down around the set speed (a curve at the edge of its window, +15 m once taken) took turning on and
# off, the target with it: now the lowest of the last second's
RISE_HOLD_S = 1.


def curve_speed(out) -> float:
  """TOP: the map's curve speed from mapd (v2), mapdOut.mapCurveSpeed: the lowest of the curve speeds ahead within the
  distance it takes to slow down to them, 0 for none. mapd measures it along the road (its way and the ways it takes next),
  20 times a second, by the car's speed between GPS fixes, and starts it by the personality (target_speed_accel, _jerk,
  curve_target_speed_time_offset, +15 m once taken). It counts curves up to 10 mph over the speed: one a little above it
  holds the speed under it. What isn't a finite number from MIN_MAP_CURVE_SPEED to MAX_MAP_CURVE_SPEED is none.

  It was worked out here from mapd's curve points (MapTargetVelocities, then mapdExtendedOut.path), by the straight-line
  distance to each from the nearest one on: a loop ramp whose exit passes the road 40 m before it was skipped from there
  (its exit's points the nearest, 56 km/h instead of 32) until 40 m before, too late to slow down; two hairpins 120 m
  apart braked 150 m before the first, twice what it takes (top/selfdrive/controls/lib/smart_cruise_control/tests)"""
  v = out.mapCurveSpeed
  if isinstance(v, bool) or not isinstance(v, (int, float)):
    return 0.
  return float(v) if math.isfinite(v) and MIN_MAP_CURVE_SPEED <= v <= MAX_MAP_CURVE_SPEED else 0.


def learned_speed(mapd_speed: float, comfort: Callable[[float], float]) -> float:
  """TOP (CurveSpeedLearning): mapd's curve speed at the learned lateral acceleration. mapd takes it at
  MAPD_CURVE_LAT_A (mapd_manager sets it), so its curvature is MAPD_CURVE_LAT_A / v^2 and the speed there
  sqrt(comfort / curvature) = v * sqrt(comfort / MAPD_CURVE_LAT_A). mapd starts it for its own speed: a lower learned
  one (under 2.0) is braked to a little later than it would start for it"""
  if mapd_speed <= 0.:
    return 0.
  return mapd_speed * math.sqrt(max(comfort(curvature_of(mapd_speed, MAPD_CURVE_LAT_A)), 0.) / MAPD_CURVE_LAT_A)


class SmartCruiseControlMap:
  v_target: float = 0
  a_target: float = 0.
  v_ego: float = 0.
  a_ego: float = 0.
  output_v_target: float = V_CRUISE_UNSET
  output_a_target: float = 0.

  def __init__(self, comfort: Callable[[float], float] | None = None):
    self.params = Params()
    self.comfort = comfort or (lambda curvature: PRIOR)  # TOP: learned turn speeds (CurveSpeedLearner.comfort)
    self.enabled = self.params.get_bool("SmartCruiseControlMap")
    self.long_enabled = False
    self.long_override = False
    self.is_enabled = False
    self.is_active = False
    self.state = MapState.disabled
    self.v_cruise = 0
    self.frame = -1
    self.settings_seen_at: int | None = None  # mapdExtendedOut's logMonoTime its settings were read from
    self.settings_applied = False
    # mapdExtendedOut's logMonoTime when mapdOut last stopped: the settings read only from a later one (a mapd restarted
    # sends its own; the last one's, a second's worth of messages alive for 10 s, isn't its)
    self.settings_after = -1
    self.rise_since: int | None = None  # the frame mapd's curve speed first went over v_target (RISE_HOLD_S)

    # as sunnypilot: the GPS from plannerd's subscription (whether it has a fix), not a /dev/shm param read every frame
    self.gps_location_service = get_gps_location_service(self.params)

  def get_v_target_from_control(self) -> float:
    if self.is_active:
      return max(self.v_target, MIN_V)

    return V_CRUISE_UNSET

  def get_a_target_from_control(self) -> float:
    if self.state == MapState.turning:
      return TARGET_ACCEL

    return 0.

  def update_params(self):
    if self.frame % int(PARAMS_UPDATE_PERIOD / DT_MDL) == 0:
      self.enabled = self.params.get_bool("SmartCruiseControlMap")

  def _gps_current(self, sm: messaging.SubMaster) -> bool:
    """TOP (F-08): while the GPS has a fix, as for the speed limits (speed_limit_resolver): without one, or with one older
    than LIMIT_MAX_MAP_DATA_AGE (GPS stopped sending, its last message stays), mapd's position is an old one, maybe at a
    curve, and the car slowed down for that curve wherever it was"""
    gps = sm[gps_service(sm, self.gps_location_service)]  # TOP (B-27): the one plannerd subscribed
    return bool(gps.hasFix and abs(gps_fix_age(gps)) <= LIMIT_MAX_MAP_DATA_AGE)

  @staticmethod
  def _mapd_out(sm: messaging.SubMaster):
    """mapd's mapdOut while it's sending it (SubMaster keeps its last one, an old road's, once mapd stops); the
    longitudinal maneuver tests' dict of messages (current(), speed_limit_resolver): theirs if it has one"""
    if not hasattr(sm, "alive"):
      return sm['mapdOut'] if 'mapdOut' in sm else None
    return sm['mapdOut'] if sm.alive['mapdOut'] and sm.valid['mapdOut'] else None

  @staticmethod
  def _on_a_road(sm: messaging.SubMaster, out) -> bool:
    """TOP: mapd has the car on a road of the map where it is. Past the downloaded maps' edge mapd keeps the last road, with
    its curves; at a start it has none until the car moves. And as liveMapDataTOP has it, whose limits wait for the car to
    move too (roadKnown), but for maps made by mapd v1: their ways have no id, and it's never known there. The
    longitudinal maneuver tests' mapdOut doesn't say"""
    if not hasattr(sm, "alive"):
      return True
    if not out.tileLoaded or str(out.waySelectionType) == "fail":
      return False
    if sm['liveMapDataTOP'].goesOn:
      return False  # without a position: mapd's is a GPS's without a good fix (a mountain road's curves between 國道5號's tunnels)
    return out.wayId == 0 or bool(sm['liveMapDataTOP'].roadKnown)

  def _mapd_settings_applied(self, sm: messaging.SubMaster) -> bool:
    """TOP: mapd's curve speeds are at MAPD_CURVE_LAT_A once it runs with the settings mapd_manager writes; until then
    (it can start with its own: aggressive's 2.4, a curve 9.5 % faster) or while that can't be told (mapd's
    mapdExtendedOut not coming, its settings not its JSON), M-TSC takes no curve speed from it. mapdExtendedOut comes once
    a second: its settings are read when a new one came"""
    if not hasattr(sm, "alive"):  # the longitudinal maneuver tests' dict of messages: theirs are TOP's
      return True
    if not (sm.alive['mapdExtendedOut'] and sm.seen['mapdExtendedOut']):
      return False
    seen_at = sm.logMonoTime['mapdExtendedOut']
    if seen_at <= self.settings_after:
      return False
    if seen_at != self.settings_seen_at:
      self.settings_seen_at = seen_at
      self.settings_applied = mapd_curve_lat_a_applied(str(sm['mapdExtendedOut'].settings)) is True
    return self.settings_applied

  def update_calculations(self, sm: messaging.SubMaster) -> None:
    out = self._mapd_out(sm)
    if out is None and hasattr(sm, "alive"):
      self.settings_after = max(self.settings_after, sm.logMonoTime['mapdExtendedOut'])  # mapd stopped: its settings with it
    # TOP (F-08): nor while the map data isn't current and valid (mapd_manager: mapd stopped, or an old position)
    if out is None or not self._gps_current(sm) or not current(sm, 'liveMapDataTOP', valid=True) or \
       not self._mapd_settings_applied(sm) or not self._on_a_road(sm, out):
      self.v_target = 0.  # no curve ahead it can tell: back to enabled (_update_state_machine), at once
      return
    target = learned_speed(curve_speed(out), self.comfort)
    if self.v_target == 0. or (target != 0. and target <= self.v_target):
      self.v_target, self.rise_since = target, None  # a curve, or a lower speed for it: at once
    else:  # higher, or none ahead: once it's been so RISE_HOLD_S
      if self.rise_since is None:
        self.rise_since = self.frame
      if (self.frame - self.rise_since) * DT_MDL >= RISE_HOLD_S - 1e-9:
        self.v_target, self.rise_since = target, None

  def _update_state_machine(self) -> tuple[bool, bool]:
    # ENABLED, TURNING
    if self.state != MapState.disabled:
      if not self.long_enabled or not self.enabled:
        self.state = MapState.disabled
      elif self.long_override:
        self.state = MapState.overriding

      else:
        # ENABLED
        if self.state == MapState.enabled:
          if self.v_cruise > self.v_target != 0:
            self.state = MapState.turning

        # TURNING
        elif self.state == MapState.turning:
          if self.v_cruise <= self.v_target or self.v_target == 0:
            self.state = MapState.enabled

        # OVERRIDING
        elif self.state == MapState.overriding:
          if not self.long_override:
            if self.v_cruise > self.v_target != 0:
              self.state = MapState.turning
            else:
              self.state = MapState.enabled

    # DISABLED
    elif self.state == MapState.disabled:
      if self.long_enabled and self.enabled:
        if self.long_override:
          self.state = MapState.overriding
        else:
          self.state = MapState.enabled

    enabled = self.state in ENABLED_STATES
    active = self.state in ACTIVE_STATES

    return enabled, active

  def update(self, sm: messaging.SubMaster, long_enabled: bool, long_override: bool, v_ego, a_ego, v_cruise) -> None:
    self.long_enabled = long_enabled
    self.long_override = long_override
    self.v_ego = v_ego
    self.a_ego = a_ego
    self.v_cruise = v_cruise

    self.update_params()
    # TOP: nothing to read or work out while it's off, nor the curve from before kept: on again, a curve long gone held the
    # speed down for RISE_HOLD_S
    if self.enabled:
      self.update_calculations(sm)
    else:
      self.v_target, self.rise_since = 0., None

    self.is_enabled, self.is_active = self._update_state_machine()

    self.output_v_target = self.get_v_target_from_control()
    self.output_a_target = self.get_a_target_from_control()

    self.frame += 1
