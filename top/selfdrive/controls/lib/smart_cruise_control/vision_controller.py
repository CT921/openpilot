"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
from collections.abc import Callable

import numpy as np

import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.top import PARAMS_UPDATE_PERIOD
from openpilot.top.selfdrive.controls.lib.smart_cruise_control import MIN_V

VisionState = custom.LongitudinalPlanTOP.SmartCruiseControl.VisionState

ACTIVE_STATES = (VisionState.entering, VisionState.turning, VisionState.leaving)
ENABLED_STATES = (VisionState.enabled, VisionState.overriding, *ACTIVE_STATES)

_ENTERING_PRED_LAT_ACC_TH = 1.3  # Predicted Lat Acc threshold to trigger entering turn state.
_ABORT_ENTERING_PRED_LAT_ACC_TH = 1.1  # Predicted Lat Acc threshold to abort entering state if speed drops.

_TURNING_LAT_ACC_TH = 1.6  # Lat Acc threshold to trigger turning state.

_LEAVING_LAT_ACC_TH = 1.3  # Lat Acc threshold to trigger leaving turn state.
_FINISH_LAT_ACC_TH = 1.1  # Lat Acc threshold to trigger the end of the turn cycle.

_A_LAT_REG_MAX = 2.  # Maximum lateral acceleration
_LAT_SCALE_MIN, _LAT_SCALE_MAX = 0.6, 1.3  # TOP: lat_scale's bounds, the learned 1.2 and 2.6 (curve_speed/learned.py)
# TOP (F-16): the most lateral acceleration a prediction counts for, about what tyres hold: a real curve stays under it
# and still slows the car as before; a model output past it (garbage) slowed it as far as MIN_V
_MAX_PRED_LAT_ACC = 10.  # m/s^2

_NO_OVERSHOOT_TIME_HORIZON = 4.  # s. Time to use for velocity desired based on a_target when not overshooting.

# Lookup table for the minimum smooth deceleration during the ENTERING state
# depending on the actual maximum absolute lateral acceleration predicted on the turn ahead.
_ENTERING_SMOOTH_DECEL_V = [-0.2, -1.]  # min decel value allowed on ENTERING state
_ENTERING_SMOOTH_DECEL_BP = [1.3, 3.]  # absolute value of lat acc ahead

# Lookup table for the acceleration for the TURNING state
# depending on the current lateral acceleration of the vehicle.
_TURNING_ACC_V = [0.5, 0., -0.4]  # acc value
_TURNING_ACC_BP = [1.5, 2.3, 3.]  # absolute value of current lat acc

_LEAVING_ACC = 0.5  # Conformable acceleration to regain speed while leaving a turn.

# TOP (B-14): the time each plan point stands for (T_IDXS gets sparser ahead: 0.01 s near, 0.6 s at the end)
_PLAN_POINT_TIMES = np.gradient(np.array(ModelConstants.T_IDXS, dtype=float))


def _time_percentile(values: np.ndarray, q: float) -> float:
  """TOP (B-14): the q-th percentile of the plan's values over its time, not over its points. A short curve far ahead
  is one point (0.6 s of the plan), and the 97th percentile of the 33 points took it as the road around it until it
  was closer; over time it's 6% of the plan and counts. A one-point blip near (0.01-0.2 s) still doesn't."""
  n = len(values)
  weights = _PLAN_POINT_TIMES[:n] if n <= len(_PLAN_POINT_TIMES) else np.ones(n)
  order = np.argsort(values)
  cumulative = np.cumsum(weights[order]) / weights.sum()
  return float(values[order][min(int(np.searchsorted(cumulative, q / 100.)), n - 1)])


class SmartCruiseControlVision:
  v_target: float = 0
  a_target: float = 0.
  v_ego: float = 0.
  a_ego: float = 0.
  output_v_target: float = V_CRUISE_UNSET
  output_a_target: float = 0.

  def __init__(self, comfort: Callable[[float], float] | None = None):
    self.params = Params()
    self.comfort = comfort or (lambda curvature: _A_LAT_REG_MAX)  # TOP: learned turn speeds (CurveSpeedLearner.comfort)
    # TOP: the learned lateral acceleration for the curve ahead over _A_LAT_REG_MAX: the states' thresholds and the decel
    # tables go by the lateral accelerations over it (1 until learned, as before). Only v_target followed what was
    # learned: a driver learned slow still had the turning state speed up to 2.3 m/s^2, one learned fast slowed from 2.3
    self.lat_scale = 1.
    self.frame = -1
    self.long_enabled = False
    self.long_override = False
    self.is_enabled = False
    self.is_active = False
    self.enabled = self.params.get_bool("SmartCruiseControlVision")
    self.v_cruise_setpoint = 0.

    self.state = VisionState.disabled
    self.current_lat_acc = 0.
    self.max_pred_lat_acc = 0.

  def get_a_target_from_control(self) -> float:
    return self.a_target

  def get_v_target_from_control(self) -> float:
    if self.is_active:
      if self.state == VisionState.entering:
        # TOP (B-14): not under MIN_V either: at the -1.0 entering decel the horizon's -4 m/s took it to 1.56 m/s
        return max(max(self.v_target, MIN_V) + self.a_target * _NO_OVERSHOOT_TIME_HORIZON, MIN_V)
      else:
        return max(self.v_target, MIN_V)

    return V_CRUISE_UNSET

  def _update_params(self) -> None:
    if self.frame % int(PARAMS_UPDATE_PERIOD / DT_MDL) == 0:
      self.enabled = self.params.get_bool("SmartCruiseControlVision")

  def _update_calculations(self, sm: messaging.SubMaster) -> None:
    if not self.long_enabled:
      return
    else:
      # TOP (F-16): the model's plan as finite numbers, yaw rates as their size and speeds not below 0: a NaN or a negative
      # speed made the lateral accelerations, and v_target, NaN. An empty plan (it raised in plannerd) is no curve
      rate_plan = np.abs(np.nan_to_num(np.array(sm['modelV2'].orientationRate.z, dtype=float), nan=0., posinf=0., neginf=0.))
      vel_plan = np.clip(np.nan_to_num(np.array(sm['modelV2'].velocity.x, dtype=float), nan=0., posinf=0., neginf=0.), 0., None)
      n = min(len(rate_plan), len(vel_plan))
      if n == 0:
        self.current_lat_acc = self.max_pred_lat_acc = 0.
        self.v_target = V_CRUISE_UNSET
        self.lat_scale = 1.
        return

      current_yaw_rate = rate_plan[0]
      self.current_lat_acc = float(current_yaw_rate * max(self.v_ego, 0.1))

      # TOP (B-04): a point's curvature is its yaw rate over the plan's speed there. The plan slows down for a curve, and
      # its lat accel over the current speed squared took the curve as (v_plan / v_ego)^2 as sharp: 30 m/s toward a
      # curve the plan takes at 15 m/s gave a v_target of 30.4 for 15.2. A plan speed under MIN_V (it doesn't run under
      # it) counts as MIN_V, so near a planned stop a small yaw rate isn't a sharp curve
      v_plan = np.maximum(vel_plan[:n], MIN_V)
      curvatures = np.minimum(rate_plan[:n] * v_plan, _MAX_PRED_LAT_ACC) / v_plan ** 2
      max_curve = _time_percentile(curvatures, 97)

      # TOP (B-04): the lat accel the curve ahead gives at the current speed, what the states and the entering decel go
      # by. At the plan's (slowed) speeds it was 1.3-2 m/s^2 for a curve 4-8 m/s^2 at the current speed: the entering
      # decel stayed at -0.2 to -0.5, so a correct v_target alone still entered the curve as fast
      v_ego = max(self.v_ego, 0.1)  # ensure a value greater than 0 for calculations
      self.max_pred_lat_acc = min(max_curve * v_ego ** 2, _MAX_PRED_LAT_ACC)

      # Get the target velocity for the maximum curve. No curve ahead: no target (it was inf, published as it was)
      # TOP (CurveSpeedLearning): at the learned lateral acceleration for this curvature (_A_LAT_REG_MAX until learned)
      comfort = max(self.comfort(max_curve), 0.) if max_curve > 0. else _A_LAT_REG_MAX
      self.v_target = (comfort / max_curve) ** 0.5 if max_curve > 0. else V_CRUISE_UNSET
      self.lat_scale = min(max(comfort / _A_LAT_REG_MAX, _LAT_SCALE_MIN), _LAT_SCALE_MAX)

  def _update_state_machine(self) -> tuple[bool, bool]:
    # ENABLED, ENTERING, TURNING, LEAVING, OVERRIDING
    if self.state != VisionState.disabled:
      # longitudinal and feature disable always have priority in a non-disabled state
      if not self.long_enabled or not self.enabled:
        self.state = VisionState.disabled
      elif self.long_override:
        self.state = VisionState.overriding

      else:
        # ENABLED
        if self.state == VisionState.enabled:
          # Do not enter a turn control cycle if the speed is low.
          if self.v_ego <= MIN_V:
            pass
          # If significant lateral acceleration is predicted ahead, then move to Entering turn state.
          elif self.max_pred_lat_acc / self.lat_scale >= _ENTERING_PRED_LAT_ACC_TH:
            self.state = VisionState.entering

        # OVERRIDING
        elif self.state == VisionState.overriding:
          if not self.long_override:
            self.state = VisionState.enabled

        # ENTERING
        elif self.state == VisionState.entering:
          # Transition to Turning if current lateral acceleration is over the threshold.
          if self.current_lat_acc / self.lat_scale >= _TURNING_LAT_ACC_TH:
            self.state = VisionState.turning
          # Abort if the predicted lateral acceleration drops
          elif self.max_pred_lat_acc / self.lat_scale < _ABORT_ENTERING_PRED_LAT_ACC_TH:
            self.state = VisionState.enabled

        # TURNING
        elif self.state == VisionState.turning:
          # Transition to Leaving if current lateral acceleration drops below a threshold.
          if self.current_lat_acc / self.lat_scale <= _LEAVING_LAT_ACC_TH:
            self.state = VisionState.leaving

        # LEAVING
        elif self.state == VisionState.leaving:
          # Transition back to Turning if current lateral acceleration goes back over the threshold.
          if self.current_lat_acc / self.lat_scale >= _TURNING_LAT_ACC_TH:
            self.state = VisionState.turning
          # Finish if current lateral acceleration goes below a threshold.
          elif self.current_lat_acc / self.lat_scale < _FINISH_LAT_ACC_TH:
            self.state = VisionState.enabled

    # DISABLED
    elif self.state == VisionState.disabled:
      if self.long_enabled and self.enabled:
        if self.long_override:
          self.state = VisionState.overriding
        else:
          self.state = VisionState.enabled

    enabled = self.state in ENABLED_STATES
    active = self.state in ACTIVE_STATES

    return enabled, active

  def _update_solution(self) -> float:
    # DISABLED, ENABLED, OVERRIDING
    if self.state not in ACTIVE_STATES:
      # when not overshooting, calculate v_turn as the speed at the prediction horizon when following
      # the smooth deceleration.
      a_target = float(self.a_ego)
    # ENTERING
    elif self.state == VisionState.entering:
      # when not overshooting, target a smooth deceleration in preparation for a sharp turn to come.
      a_target = float(np.interp(self.max_pred_lat_acc / self.lat_scale, _ENTERING_SMOOTH_DECEL_BP, _ENTERING_SMOOTH_DECEL_V))
    # TURNING
    elif self.state == VisionState.turning:
      # When turning, we provide a target acceleration that is comfortable for the lateral acceleration felt.
      a_target = float(np.interp(self.current_lat_acc / self.lat_scale, _TURNING_ACC_BP, _TURNING_ACC_V))
    # LEAVING
    elif self.state == VisionState.leaving:
      # When leaving, we provide a comfortable acceleration to regain speed.
      a_target = float(_LEAVING_ACC)
    else:
      raise NotImplementedError(f"SCC-V state not supported: {self.state}")

    return a_target

  def update(self, sm: messaging.SubMaster, long_enabled: bool, long_override: bool, v_ego: float, a_ego: float,
             v_cruise_setpoint: float) -> None:
    self.long_enabled = long_enabled
    self.long_override = long_override
    self.v_ego = v_ego
    self.a_ego = a_ego
    self.v_cruise_setpoint = v_cruise_setpoint

    self._update_params()
    self._update_calculations(sm)

    self.is_enabled, self.is_active = self._update_state_machine()
    self.a_target = self._update_solution()

    self.output_v_target = self.get_v_target_from_control()
    self.output_a_target = self.get_a_target_from_control()

    self.frame += 1
