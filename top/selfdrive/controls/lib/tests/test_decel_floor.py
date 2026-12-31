"""TOP (B-02, B-03): the braking the planner's cruise accel may use while Smart Cruise Control or Speed Limit Assist is
active. It took the leading controller's (the lowest v_target's) only, and SLA's was its own last output: SLA braked at
the stock -0.5 at most, and a set speed or SLA target a bit under a curve's took the curve's braking away."""
from opendbc.car.honda.interface import CarInterface as HondaInterface
from opendbc.car.honda.values import CAR as HONDA
from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.values import CAR
from openpilot.common.constants import CV
from openpilot.common.realtime import DT_MDL
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib.longitudinal_planner import A_CRUISE_MIN, A_TOP_TARGET_MIN, get_cruise_accel
from openpilot.top.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlannerTOP
from openpilot.top.selfdrive.controls.lib.speed_limit import LIMIT_ADAPT_ACC
from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_assist import SpeedLimitAssist, SpeedLimitAssistState
from openpilot.top.selfdrive.navigation.nav_control import Maneuver, turn_speed

CP = CarInterface.get_non_essential_params(CAR.TOYOTA_PRIUS_V)


def min_accel(floor: float | None) -> float:
  # as the planner sets min_accel_cruise (no accel personality)
  return A_CRUISE_MIN if floor is None else min(A_CRUISE_MIN, max(floor, A_TOP_TARGET_MIN))


def drive(v0: float, v_cruise: float, distance: float, floor_fn) -> float:
  """The chill cruise law from v0 toward v_cruise, its floor from floor_fn(v, distance left, last output): the speed
  after distance (m)"""
  v, a_cruise, a_prev, s = v0, 0., 0., 0.
  while s < distance:
    a_cruise = get_cruise_accel(False, v_cruise, v, a_cruise, 0., CP, DT_MDL, 0., True, max_accel_cruise=1.0,
                                min_accel_cruise=min_accel(floor_fn(v, distance - s, a_prev)), a_target_prev=a_prev, v_pred=v)
    a_prev = a_cruise
    v += a_cruise * DT_MDL
    s += v * DT_MDL
  return v


class TestSpeedLimitAssistRequest(OpenpilotTestCase):
  def _sla(self, state, v_ego, limit, distance):
    sla = SpeedLimitAssist(HondaInterface.get_non_essential_params(HONDA.HONDA_CIVIC))
    sla.state, sla.is_active = state, state in (SpeedLimitAssistState.adapting, SpeedLimitAssistState.active)
    sla.v_ego, sla.a_ego, sla._speed_limit_final_last, sla._distance = v_ego, 0.3, limit, distance
    sla.v_offset = limit - v_ego
    return sla

  def test_adapting_asks_for_the_braking_to_the_limit(self):
    sla = self._sla(SpeedLimitAssistState.adapting, 25., 15., 200.)
    assert sla.get_a_request_from_control() == (15. ** 2 - 25. ** 2) / (2 * 200.)
    # the start accel it reseeds the planner with stays the current one
    assert sla.get_a_target_from_control() == 0.3

  def test_no_request_unless_active(self):
    for state in (SpeedLimitAssistState.disabled, SpeedLimitAssistState.inactive, SpeedLimitAssistState.preActive,
                  SpeedLimitAssistState.pending):
      assert self._sla(state, 25., 15., 200.).get_a_request_from_control() is None, state


class TestDecelFloor(OpenpilotTestCase):
  def setUp(self):
    self.planner = LongitudinalPlannerTOP(HondaInterface.get_non_essential_params(HONDA.HONDA_CIVIC))

  def test_none_active(self):
    assert self.planner._decel_floor() is None

  def test_the_lowest_active_request(self):
    p = self.planner
    p.scc.vision.is_active, p.scc.vision.output_a_target = True, -0.8
    p.scc.map.is_active, p.scc.map.output_a_target = False, -1.2  # not active: not counted
    p.sla.output_a_request = -0.6
    assert p._decel_floor() == -0.8
    p.scc.map.is_active = True
    assert p._decel_floor() == -1.2
    p.scc.map.is_active = False
    p.scc.nav.is_active, p.scc.nav.output_a_target = True, -1.0  # TOP: N-TSC's
    assert p._decel_floor() == -1.0


class TestDecelFloorClosedLoop(OpenpilotTestCase):
  def test_sla_gets_to_the_limit(self):
    # B-02: 25 m/s, a 15 m/s limit where the resolver starts adapting (LIMIT_ADAPT_ACC, -1.0: 200 m ahead)
    v0, limit = 25., 15.
    distance = (limit ** 2 - v0 ** 2) / (2 * LIMIT_ADAPT_ACC)
    old = drive(v0, limit, distance, lambda v, left, a_prev: a_prev)  # its own last output
    new = drive(v0, limit, distance, lambda v, left, a_prev: (limit ** 2 - v ** 2) / (2 * max(left, 1.)))
    assert old > limit + 5.
    assert new < limit + 1., new

  def test_n_tsc_gets_to_the_turn(self):
    # TOP: N-TSC: 15 m/s with a left turn 150 m ahead, its speed on its braking curve as the cruise speed, its -1.0 the
    # floor: at the turn's 23 km/h by the turn's settling 20 m before it
    v, a_cruise, s = 15., 0., 0.
    target = 23 * CV.KPH_TO_MS
    while s < 130.:
      v_cruise = min(25., turn_speed(Maneuver('turn', 'left', 150. - s)) or 25.)
      a_cruise = get_cruise_accel(False, v_cruise, v, a_cruise, 0., CP, DT_MDL, 0., True, max_accel_cruise=1.0,
                                  min_accel_cruise=min_accel(-1.0), a_target_prev=a_cruise, v_pred=v)
      v += a_cruise * DT_MDL
      s += v * DT_MDL
    assert v < target + 1.0, v

  def test_a_curve_under_a_lower_set_speed(self):
    # B-03: 30 m/s, a curve's 22 m/s target ~214 m ahead (Vision asks for its most, -1.0), the set speed 20 m/s leads
    v0, curve, set_speed, request = 30., 22., 20., -1.0
    distance = (v0 ** 2 - 26.2 ** 2) / (2 * -A_CRUISE_MIN)
    old = drive(v0, set_speed, distance, lambda v, left, a_prev: None)  # cruise leads: the stock -0.5
    new = drive(v0, set_speed, distance, lambda v, left, a_prev: request)
    assert old > curve + 4.
    assert new < curve + 1., new  # the cruise law's jerk limit takes its time to the request
