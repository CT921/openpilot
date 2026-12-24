"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import math
from types import SimpleNamespace
from typing import Any

import numpy as np

import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom, log
from openpilot.common.params import Params
from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.values import CAR
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.selfdrive.controls.lib.longitudinal_planner import A_CRUISE_MIN, A_TOP_TARGET_MIN, get_cruise_accel
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.top.selfdrive.controls.lib.smart_cruise_control import MIN_V
from openpilot.top.selfdrive.controls.lib.smart_cruise_control.vision_controller import SmartCruiseControlVision, _A_LAT_REG_MAX, \
  _MAX_PRED_LAT_ACC
from openpilot.common.test import OpenpilotTestCase

VisionState = custom.LongitudinalPlanTOP.SmartCruiseControl.VisionState


def generate_modelV2():
  model = messaging.new_message('modelV2')
  position = log.XYZTData.new_message()
  speed = 30
  position.x = [float(x) for x in (speed + 0.5) * np.array(ModelConstants.T_IDXS)]
  model.modelV2.position = position
  orientation = log.XYZTData.new_message()
  curvature = 0.05
  orientation.x = [float(curvature) for _ in ModelConstants.T_IDXS]
  orientation.y = [0.0 for _ in ModelConstants.T_IDXS]
  model.modelV2.orientation = orientation
  orientationRate = log.XYZTData.new_message()
  orientationRate.z = [float(z) for z in ModelConstants.T_IDXS]
  model.modelV2.orientationRate = orientationRate
  velocity = log.XYZTData.new_message()
  velocity.x = [float(x) for x in (speed + 0.5) * np.ones_like(ModelConstants.T_IDXS)]
  velocity.x[0] = float(speed)  # always start at current speed
  model.modelV2.velocity = velocity
  acceleration = log.XYZTData.new_message()
  acceleration.x = [float(x) for x in np.zeros_like(ModelConstants.T_IDXS)]
  acceleration.y = [float(y) for y in np.zeros_like(ModelConstants.T_IDXS)]
  model.modelV2.acceleration = acceleration

  return model


def generate_carState():
  car_state = messaging.new_message('carState')
  speed = 30
  v_cruise = 50
  car_state.carState.vEgo = float(speed)
  car_state.carState.standstill = False
  car_state.carState.vCruise = float(v_cruise * 3.6)

  return car_state


def generate_controlsState():
  controls_state = messaging.new_message('controlsState')
  controls_state.controlsState.curvature = 0.05

  return controls_state


class TestSmartCruiseControlVision(OpenpilotTestCase):

  def setup_method(self):
    self.params = Params()
    self.reset_params()
    self.scc_v = SmartCruiseControlVision()

    mdl = generate_modelV2()
    cs = generate_carState()
    controls_state = generate_controlsState()
    self.sm: Any = {'modelV2': mdl.modelV2, 'carState': cs.carState, 'controlsState': controls_state.controlsState}

  def reset_params(self):
    self.params.put_bool("SmartCruiseControlVision", True, block=True)

  def test_initial_state(self):
    assert self.scc_v.state == VisionState.disabled
    assert not self.scc_v.is_active
    assert self.scc_v.output_v_target == V_CRUISE_UNSET
    assert self.scc_v.output_a_target == 0.

  def test_system_disabled(self):
    self.params.put_bool("SmartCruiseControlVision", False, block=True)
    self.scc_v.enabled = self.params.get_bool("SmartCruiseControlVision")

    for _ in range(int(10. / DT_MDL)):
      self.scc_v.update(self.sm, True, False, 0., 0., 0.)
    assert self.scc_v.state == VisionState.disabled
    assert not self.scc_v.is_active

  def test_disabled(self):
    for _ in range(int(10. / DT_MDL)):
      self.scc_v.update(self.sm, False, False, 0., 0., 0.)
    assert self.scc_v.state == VisionState.disabled

  def test_transition_disabled_to_enabled(self):
    for _ in range(int(10. / DT_MDL)):
      self.scc_v.update(self.sm, True, False, 0., 0., 0.)
    assert self.scc_v.state == VisionState.enabled

  # TODO-TOP: mock modelV2 data to test other states


class TestVisionPlanValues(OpenpilotTestCase):
  """TOP (F-16): what the model's plan holds doesn't make v_target NaN or inf, nor raise in plannerd"""

  def _calc(self, z, x, v_ego=20., comfort=None):
    scc_v = SmartCruiseControlVision(comfort)
    scc_v.long_enabled = True
    scc_v.v_ego = v_ego
    sm: Any = {'modelV2': SimpleNamespace(orientationRate=SimpleNamespace(z=list(z)), velocity=SimpleNamespace(x=list(x)))}
    scc_v._update_calculations(sm)
    return scc_v

  def test_curve(self):
    scc_v = self._calc([0.1] * 33, [20.] * 33)
    assert abs(scc_v.max_pred_lat_acc - 2.) < 1e-9 and abs(scc_v.current_lat_acc - 2.) < 1e-9
    assert abs(scc_v.v_target - 20.) < 1e-9  # 2 m/s^2 at 20 m/s: the limit itself

  def test_learned_turn_speeds(self):
    # TOP (CurveSpeedLearning): at the learned lateral acceleration for the curve's curvature (0.1 / 20 here)
    seen = []
    scc_v = self._calc([0.1] * 33, [20.] * 33, comfort=lambda k: seen.append(k) or 2.42)
    assert abs(scc_v.v_target - 22.) < 1e-9 and abs(seen[-1] - 0.005) < 1e-12

  def test_learned_thresholds_and_tables(self):
    # TOP: the states' thresholds and the decel tables go by the lateral accelerations over the learned one / 2.0: only
    # v_target followed it, a driver learned slow still had the turning state speed up to 2.3 m/s^2
    VS = custom.LongitudinalPlanTOP.SmartCruiseControl.VisionState
    # 1.0 m/s^2 ahead at 20 m/s (0.05 rad/s): not a curve to enter at 2.0, one at 1.4 (learned slow)
    for comfort, entering in ((None, False), (lambda k: 2.0, False), (lambda k: 1.4, True)):
      scc_v = self._calc([0.05] * 33, [20.] * 33, comfort=comfort)
      scc_v.enabled, scc_v.state = True, VS.enabled
      scc_v._update_state_machine()
      assert (scc_v.state == VS.entering) == entering, comfort
    # turning at 1.8 m/s^2: speeding up at 2.0 (0.19), slowing down at 1.4 (learned slow), up more at 2.6
    accels = {}
    for value in (2.0, 1.4, 2.6):
      scc_v = self._calc([0.09] * 33, [20.] * 33, comfort=lambda k, value=value: value)
      scc_v.state = VS.turning
      accels[value] = scc_v._update_solution()
    assert abs(accels[2.0] - np.interp(1.8, [1.5, 2.3, 3.], [0.5, 0., -0.4])) < 1e-9
    assert accels[1.4] < 0. < accels[2.0] < accels[2.6]
    # bounded as what can be learned: 1.2 and 2.6
    assert self._calc([0.1] * 33, [20.] * 33, comfort=lambda k: 0.1).lat_scale == 0.6
    assert self._calc([0.1] * 33, [20.] * 33, comfort=lambda k: 9.).lat_scale == 1.3
    assert self._calc([0.] * 33, [20.] * 33, comfort=lambda k: 2.6).lat_scale == 1.  # no curve: not asked, as before
    assert self._calc([], [], comfort=lambda k: 2.6).lat_scale == 1.

  def test_straight_road_is_no_target(self):
    scc_v = self._calc([0.] * 33, [20.] * 33)
    assert scc_v.v_target == V_CRUISE_UNSET and scc_v.max_pred_lat_acc == 0.  # it was inf

  def test_values_that_arent_speeds_or_rates(self):
    for z, x in (([math.nan] * 33, [20.] * 33), ([0.1] * 33, [math.nan] * 33), ([0.1] * 33, [-5.] * 33),
                 ([math.inf] * 33, [20.] * 33), ([0.1, math.nan] + [0.1] * 31, [20.] * 33)):
      scc_v = self._calc(z, x)
      for value in (scc_v.v_target, scc_v.max_pred_lat_acc, scc_v.current_lat_acc):
        assert math.isfinite(value) and value >= 0., (z[:2], x[:2], value)

  def test_empty_or_uneven_plan(self):
    for z, x in (([], []), ([0.1] * 33, []), ([], [20.] * 33)):
      scc_v = self._calc(z, x)
      assert (scc_v.v_target, scc_v.max_pred_lat_acc, scc_v.current_lat_acc) == (V_CRUISE_UNSET, 0., 0.), (len(z), len(x))
    scc_v = self._calc([0.1] * 33, [20.] * 10)  # the shorter one sets the length
    assert abs(scc_v.v_target - 20.) < 1e-9

  def test_prediction_past_what_tyres_hold(self):
    # a model output past ~10 m/s^2 (garbage) slowed the car as far as MIN_V; a real curve is under it
    scc_v = self._calc([1e30] * 33, [20.] * 33)
    assert scc_v.max_pred_lat_acc == _MAX_PRED_LAT_ACC
    assert abs(scc_v.v_target - 20. * (_A_LAT_REG_MAX / _MAX_PRED_LAT_ACC) ** 0.5) < 1e-9
    scc_v = self._calc([0.4] * 33, [20.] * 33)  # 8 m/s^2: counted as it is
    assert abs(scc_v.max_pred_lat_acc - 8.) < 1e-9

  def test_plan_slowing_for_the_curve(self):
    # TOP (B-04): 30 m/s toward a curve the plan takes at 15 m/s (0.13 rad/s): its curvature is 0.13 / 15, not
    # 0.13 * 15 / 30^2. The v_target was 30.4 (no slowing), the lat accel the states go by 1.95 (it's 7.8 at 30 m/s)
    scc_v = self._calc([0.] * 20 + [0.13] * 13, [30.] * 10 + [22.] * 10 + [15.] * 13, v_ego=30.)
    curve = 0.13 / 15.
    assert abs(scc_v.v_target - (_A_LAT_REG_MAX / curve) ** 0.5) < 1e-6  # 15.2
    assert abs(scc_v.max_pred_lat_acc - curve * 30. ** 2) < 1e-6  # 7.8

  def test_plan_near_a_stop(self):
    # a small yaw rate where the plan is all but stopped isn't a sharp curve: it counts at MIN_V
    scc_v = self._calc([0.01] * 33, [0.5] * 33, v_ego=10.)
    assert abs(scc_v.v_target - (_A_LAT_REG_MAX / (0.01 / MIN_V)) ** 0.5) < 1e-6  # 33 m/s: no target to speak of
    assert scc_v.max_pred_lat_acc < 0.2


  def test_short_curve_far_ahead(self):
    # TOP (B-14): a short curve at the end of the plan is one point but 0.6 s of it: the points' 97th percentile took it
    # as the straight road before it (no target), over the plan's time it counts
    scc_v = self._calc([0.] * 32 + [0.2], [25.] * 33, v_ego=25.)
    assert abs(scc_v.v_target - (_A_LAT_REG_MAX / (0.2 / 25.)) ** 0.5) < 1e-6  # 15.8 m/s

  def test_one_point_blip_near_is_no_curve(self):
    # a point near stands for 0.03 s: one there still isn't a curve
    scc_v = self._calc([0.] * 3 + [0.2] + [0.] * 29, [25.] * 33, v_ego=25.)
    assert scc_v.v_target == V_CRUISE_UNSET

  def test_entering_target_not_under_min_v(self):
    # TOP (B-14): at the -1.0 entering decel the horizon's -4 m/s took max(v_target, MIN_V) to 1.56 m/s
    scc_v = SmartCruiseControlVision()
    scc_v.is_active, scc_v.state, scc_v.v_target, scc_v.a_target = True, VisionState.entering, 3., -1.
    assert scc_v.get_v_target_from_control() == MIN_V
    scc_v.v_target = 20.
    assert scc_v.get_v_target_from_control() == 16.

def human_plan(curve_start: float, curve: float, v_ego: float) -> tuple[list[float], list[float]]:
  """The model's plan toward a curve curve_start m ahead: slowing at 1.5 m/s^2 to take it at 2 m/s^2 lat accel"""
  v_curve = (2. / curve) ** 0.5
  v, x, rates, speeds = v_ego, 0., [], []
  for i, t in enumerate(ModelConstants.T_IDXS):
    if i:
      x += v * (t - ModelConstants.T_IDXS[i - 1])
      v = min(v_ego, (v_curve ** 2 + 2. * 1.5 * max(curve_start - x, 0.)) ** 0.5)
    rates.append(curve * v if x >= curve_start else 0.)
    speeds.append(v)
  return rates, speeds


def curve_entry_speed(v_ego: float, curve: float, old_formula: bool = False) -> float:
  """The chill cruise law with the vision controller (as the planner floors its decel: A_TOP_TARGET_MIN at most), from
  v_ego with a curve 300 m ahead: the speed it gets to the curve at"""
  CP = CarInterface.get_non_essential_params(CAR.TOYOTA_PRIUS_V)
  scc_v = SmartCruiseControlVision()
  scc_v.enabled = True
  scc_v._update_params = lambda: None  # type: ignore[method-assign]
  v_cruise, a, s = v_ego, 0., 0.
  while s < 300.:
    rates, speeds = human_plan(300. - s, curve, v_ego)
    sm: Any = {'modelV2': SimpleNamespace(orientationRate=SimpleNamespace(z=rates), velocity=SimpleNamespace(x=speeds))}
    scc_v.update(sm, True, False, v_ego, a, v_cruise)
    if old_formula:  # before B-04: the plan's lat accel, the curve from it over v_ego^2
      lat = min(float(np.percentile(np.array(rates) * np.array(speeds), 97)), _MAX_PRED_LAT_ACC)
      scc_v.max_pred_lat_acc = lat
      scc_v.v_target = (_A_LAT_REG_MAX / (lat / v_ego ** 2)) ** 0.5 if lat > 0. else V_CRUISE_UNSET
      scc_v.is_enabled, scc_v.is_active = scc_v._update_state_machine()
      scc_v.a_target = scc_v._update_solution()
      scc_v.output_v_target, scc_v.output_a_target = scc_v.get_v_target_from_control(), scc_v.get_a_target_from_control()
    v_target = min(v_cruise, scc_v.output_v_target) if scc_v.is_active else v_cruise
    min_accel = min(A_CRUISE_MIN, max(scc_v.output_a_target, A_TOP_TARGET_MIN)) if scc_v.is_active else A_CRUISE_MIN
    a_prev = a
    a = get_cruise_accel(False, v_target, v_ego, a, 0., CP, DT_MDL, 0., True, max_accel_cruise=1.0,
                         min_accel_cruise=min_accel, a_target_prev=a_prev, v_pred=v_ego)
    v_ego += a * DT_MDL
    s += v_ego * DT_MDL
  return v_ego


class TestVisionCurveClosedLoop(OpenpilotTestCase):
  """TOP (B-04): the curve's curvature from the plan's speeds, its lat accel at the current speed"""

  def test_brakes_for_a_curve_the_plan_slows_for(self):
    # 25 m/s toward a 150 m radius curve (17.3 m/s at 2 m/s^2): it got there at 20.0 m/s (2.7 m/s^2), now 16.9
    curve = 1. / 150.
    old, new = curve_entry_speed(25., curve, old_formula=True), curve_entry_speed(25., curve)
    assert old > 20.
    assert new < (2. / curve) ** 0.5 + 0.5

  def test_sharp_curve_brakes_harder(self):
    # 30 m/s toward a 115 m radius curve (15.2 m/s): still too fast (the plan shows it some 10 s ahead, the entering
    # decel is -1.0 at most), but slower than before
    curve = 1. / 115.
    assert curve_entry_speed(30., curve) < curve_entry_speed(30., curve, old_formula=True) - 3.

  def test_gentle_curve_unchanged(self):
    # a 700 m radius curve at 30 m/s (1.3 m/s^2): no slowing, as before
    assert curve_entry_speed(30., 1. / 700.) > 29.9

