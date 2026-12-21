import json
import math
import platform

import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom
from openpilot.common.gps import get_gps_location_service
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.top import PARAMS_UPDATE_PERIOD
from openpilot.top.navd.helpers import Coordinate
from openpilot.top.selfdrive.controls.lib.smart_cruise_control import MIN_V
from openpilot.top.selfdrive.controls.lib.speed_limit import LIMIT_MAX_MAP_DATA_AGE
from openpilot.top.selfdrive.controls.lib.speed_limit.helpers import gps_service
from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_resolver import current, gps_fix_age

MapState = VisionState = custom.LongitudinalPlanTOP.SmartCruiseControl.MapState

ACTIVE_STATES = (MapState.turning, )
ENABLED_STATES = (MapState.enabled, MapState.overriding, *ACTIVE_STATES)

R = 6373000.0  # approximate radius of earth in meters
TO_RADIANS = math.pi / 180
TO_DEGREES = 180 / math.pi
TARGET_JERK = -0.6  # m/s^3 There's some jounce limits that are not consistent so we're fudging this some
TARGET_ACCEL = -1.2  # m/s^2 should match up with the long planner limit
# TOP (B-34): more points than this isn't a list mapd writes (a road's curve speeds ahead, a few hundred at most), and
# every one is a distance on every frame of the 20 Hz planner
MAX_TARGET_VELOCITIES = 1000
TARGET_OFFSET = 1.0  # seconds - This controls how soon before the curve you reach the target velocity. It also helps
                     # reach the target velocity when inaccuracies in the distance modeling logic would cause overshoot.
                     # The value is multiplied against the target velocity to determine the additional distance. This is
                     # done to keep the distance calculations consistent but results in the offset actually being less
                     # time than specified depending on how much of a speed differential there is between v_ego and the
                     # target velocity.


def parse_velocities(raw) -> list[dict]:
  """TOP: mapd's MapTargetVelocities, a list of {latitude, longitude, velocity}. [] for anything else: a bad value
  used to crash plannerd (json.loads, or a missing key further on). And (F-08) for a negative velocity: it took the
  target down to MIN_V.

  TOP (B-13): without its points of velocity 0. mapd (v1.12.0, GetTargetVelocities) leaves a point where the road is
  straight (curvature 0) as its zero value, {0, 0, 0}, among the curves': no speed, not a stop. As the lowest, one in
  reach was the target, and a v_target of 0 is none (_update_state_machine): it hid the curves after it and never
  turned. Its own point is skipped, not the list: straight points are in most lists, and dropping those would have
  turned the map's curve speeds off on most roads. (At 0, 0 they're out of reach on a road, but not at any position a
  mapd puts them)

  TOP (B-33, B-34): nor for a number too big for a float (OverflowError in isfinite: plannerd died), a point that isn't
  a place (out of range, the trigonometry wrapped it around to another), or too long a list (MAX_TARGET_VELOCITIES)"""
  try:
    velocities = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
  except ValueError:
    return []
  if not isinstance(velocities, list) or len(velocities) > MAX_TARGET_VELOCITIES:
    return []
  points = []
  for v in velocities:
    if not isinstance(v, dict):
      return []
    values = [v.get(k) for k in ("latitude", "longitude", "velocity")]
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in values):
      return []
    try:
      lat, lon, vel = (float(x) for x in values)
    except OverflowError:
      return []
    if not all(math.isfinite(x) for x in (lat, lon, vel)) or abs(lat) > 90. or abs(lon) > 180. or vel < 0:
      return []
    if vel > 0:
      points.append({"latitude": lat, "longitude": lon, "velocity": vel})
  return points


def velocities_from_param(param: str, params: Params):
  if params is None:
    params = Params()

  json_str = params.get(param)
  if json_str is None:
    return None

  return parse_velocities(json_str)


def calculate_accel(t, target_jerk, a_ego):
  return a_ego + target_jerk * t


def calculate_velocity(t, target_jerk, a_ego, v_ego):
  return v_ego + a_ego * t + target_jerk/2 * (t ** 2)


def calculate_distance(t, target_jerk, a_ego, v_ego):
  return t * v_ego + a_ego/2 * (t ** 2) + target_jerk/6 * (t ** 3)


# points should be in radians
# output is meters
def distance_to_point(ax, ay, bx, by):
  a = math.sin((bx-ax)/2)*math.sin((bx-ax)/2) + math.cos(ax) * math.cos(bx)*math.sin((by-ay)/2)*math.sin((by-ay)/2)
  a = min(1.0, max(0.0, a))  # TOP (B-34): a hair over 1 near the antipode, and sqrt(1 - a) raised
  c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

  return R * c  # in meters


class SmartCruiseControlMap:
  v_target: float = 0
  a_target: float = 0.
  v_ego: float = 0.
  a_ego: float = 0.
  output_v_target: float = V_CRUISE_UNSET
  output_a_target: float = 0.

  def __init__(self):
    self.params = Params()
    self.mem_params = Params("/dev/shm/params") if platform.system() != "Darwin" else self.params
    self.enabled = self.params.get_bool("SmartCruiseControlMap")
    self.long_enabled = False
    self.long_override = False
    self.is_enabled = False
    self.is_active = False
    self.state = MapState.disabled
    self.v_cruise = 0
    self.target_lat = 0.0
    self.target_lon = 0.0
    self.frame = -1

    # as sunnypilot: position from plannerd's GPS subscription, not a /dev/shm param read every frame
    self.gps_location_service = get_gps_location_service(self.params)
    self.last_position = Coordinate(0.0, 0.0)
    self._velocities_raw: str | bytes | None = None
    self.target_velocities: list[dict] = []
    self._read_target_velocities()

  def _read_target_velocities(self) -> None:
    # TOP: parsed again only when mapd wrote something new, not every frame
    raw = self.mem_params.get("MapTargetVelocities")
    if raw != self._velocities_raw:
      self._velocities_raw = raw
      self.target_velocities = parse_velocities(raw) if raw is not None else []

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

  def _position(self, sm: messaging.SubMaster) -> Coordinate | None:
    """TOP (F-08): where the car is, while the GPS says so, as for the speed limits (speed_limit_resolver): without a
    fix, or with one older than LIMIT_MAX_MAP_DATA_AGE (GPS stopped sending, its last message stays), the position is
    an old one, maybe at a curve mapd gave a speed for, and the car slowed down for that curve wherever it was"""
    gps = sm[gps_service(sm, self.gps_location_service)]  # TOP (B-27): the one plannerd subscribed
    if not gps.hasFix or abs(gps_fix_age(gps)) > LIMIT_MAX_MAP_DATA_AGE:
      return None
    return Coordinate(gps.latitude, gps.longitude)

  def update_calculations(self, sm: messaging.SubMaster) -> None:
    self._read_target_velocities()

    position = self._position(sm)
    # TOP (F-08): nor while the map data isn't current and valid (mapd_manager: mapd stopped, or an old position):
    # MapTargetVelocities is mapd's param, left as it was when mapd stopped, and was used for the rest of the drive
    if position is None or not current(sm, 'liveMapDataTOP', valid=True):
      # no curve ahead it can tell: back to enabled (_update_state_machine), none kept to find again
      self.v_target = 0.
      self.target_lat = self.target_lon = 0.
      return
    self.last_position = position
    lat = self.last_position.latitude
    lon = self.last_position.longitude

    min_dist = 1000
    min_idx = 0
    distances = []

    # find our location in the path
    for i in range(len(self.target_velocities)):
      target_velocity = self.target_velocities[i]
      tlat = target_velocity["latitude"]
      tlon = target_velocity["longitude"]
      d = distance_to_point(lat * TO_RADIANS, lon * TO_RADIANS, tlat * TO_RADIANS, tlon * TO_RADIANS)
      distances.append(d)
      if d < min_dist:
        min_dist = d
        min_idx = i

    # only look at values from our current position forward
    forward_points = self.target_velocities[min_idx:]
    forward_distances = distances[min_idx:]

    # find velocities that we are within the distance we need to adjust for
    valid_velocities = []
    for i in range(len(forward_points)):
      target_velocity = forward_points[i]
      tlat = target_velocity["latitude"]
      tlon = target_velocity["longitude"]
      tv = target_velocity["velocity"]
      if tv > self.v_ego:
        continue

      d = forward_distances[i]

      a_diff = (self.a_ego - TARGET_ACCEL)
      accel_t = abs(a_diff / TARGET_JERK)
      min_accel_v = calculate_velocity(accel_t, TARGET_JERK, self.a_ego, self.v_ego)

      max_d = 0
      if tv > min_accel_v:
        # calculate time needed based on target jerk
        a = 0.5 * TARGET_JERK
        b = self.a_ego
        c = self.v_ego - tv
        # sunnypilot #1816: divide by (2a), not by 2 then times a
        t_a = -1 * ((b**2 - 4 * a * c) ** 0.5 + b) / (2 * a)
        t_b = ((b**2 - 4 * a * c) ** 0.5 - b) / (2 * a)
        if not isinstance(t_a, complex) and t_a > 0:
          t = t_a
        else:
          t = t_b
        if isinstance(t, complex):
          continue

        max_d = max_d + calculate_distance(t, TARGET_JERK, self.a_ego, self.v_ego)
      else:
        t = accel_t
        max_d = calculate_distance(t, TARGET_JERK, self.a_ego, self.v_ego)

        # calculate additional time needed based on target accel
        t = abs((min_accel_v - tv) / TARGET_ACCEL)
        max_d += calculate_distance(t, 0, TARGET_ACCEL, min_accel_v)

      if d < max_d + tv * TARGET_OFFSET:
        valid_velocities.append((float(tv), tlat, tlon))

    # Find the smallest velocity we need to adjust for
    min_v = 100.0
    target_lat = 0.0
    target_lon = 0.0
    for tv, lat, lon in valid_velocities:
      if tv < min_v:
        min_v = tv
        target_lat = lat
        target_lon = lon

    if self.v_target < min_v and not (self.target_lat == 0 and self.target_lon == 0):
      for i in range(len(forward_points)):
        target_velocity = forward_points[i]
        tlat = target_velocity["latitude"]
        tlon = target_velocity["longitude"]
        tv = target_velocity["velocity"]
        if tv > self.v_ego:
          continue

        if tlat == self.target_lat and tlon == self.target_lon and tv == self.v_target:
          return

      # not found so let's reset
      self.v_target = 0.0
      self.target_lat = 0.0
      self.target_lon = 0.0

    self.v_target = min_v
    self.target_lat = target_lat
    self.target_lon = target_lon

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
    # TOP: nothing to read or work out while it's off
    if self.enabled:
      self.update_calculations(sm)

    self.is_enabled, self.is_active = self._update_state_machine()

    self.output_v_target = self.get_v_target_from_control()
    self.output_a_target = self.get_a_target_from_control()

    self.frame += 1
