import numpy as np
from opendbc.car.structs import car
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.controls.lib.drive_helpers import CONTROL_N
from openpilot.common.pid import PIDController
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.common.params import Params
from openpilot.selfdrive.controls.lib.smooth_stops import SmoothStopController, PARAMS_UPDATE_PERIOD

CONTROL_N_T_IDX = ModelConstants.T_IDXS[:CONTROL_N]

LongCtrlState = car.CarControl.Actuators.LongControlState

# TOP: ToyotaTune start debounce. Right after leaving the standstill hold the plan's should_stop can flicker while
# the lead pulls away (Prius v rlog: 0.05-0.3 s bursts for ~1.5 s), and every burst dropped back into the hold and
# wiped the positive request. Inside the start window should_stop only counts once it has persisted.
START_STOP_CONFIRM_TIME = 0.5  # s should_stop must persist to re-enter the hold during the start window
START_WINDOW_TIME = 3.0        # s after leaving the hold
START_WINDOW_SPEED = 1.0       # m/s, the start is over once rolling faster than this

# TOP: once the wheels read standstill, the hold ramps to stopAccel at least this fast (upstream's fixed rate). The slow
# per-car stopping rate is for the last metres while rolling; at standstill it left the hold too weak for too long.
# Corolla TSS2 hybrid rlog 00000030--5: 0.03 m/s^2/s held -0.39..-0.6 for 7 s after the wheels read 0 (they read 0 below
# ~0.5 km/h), the hybrid's creep kept the car rolling at 0.2-0.4 km/h, 0.3-0.8 m toward a stopped lead, until the hold
# reached ~-0.6 and the driver braked
STANDSTILL_DECEL_RATE = 1.0    # m/s^2/s


def long_control_state_trans(active, long_control_state, should_stop, brake_pressed, cruise_standstill):
  starting_condition = (not should_stop and
                        not cruise_standstill and
                        not brake_pressed)

  if not active:
    long_control_state = LongCtrlState.off

  else:
    if long_control_state == LongCtrlState.off:
      if not starting_condition:
        long_control_state = LongCtrlState.stopping
      else:
        long_control_state = LongCtrlState.pid

    elif long_control_state == LongCtrlState.stopping:
      if starting_condition:
        long_control_state = LongCtrlState.pid

    elif long_control_state == LongCtrlState.pid:
      if should_stop:
        long_control_state = LongCtrlState.stopping

  return long_control_state

def apply_deadzone(error, deadzone):
  if error > deadzone:
    error -= deadzone
  elif error < - deadzone:
    error += deadzone
  else:
    error = 0.
  return error

class LongControl:
  def __init__(self, CP, CP_TOP=None):
    self.CP = CP
    self.stopping_decel_rate = CP_TOP.stoppingDecelRate if CP_TOP is not None else 1.0
    self.long_control_state = LongCtrlState.off
    self.pid = PIDController(0.0, (CP.longitudinalTuning.kiBP, CP.longitudinalTuning.kiV),
                             rate=1 / DT_CTRL)
    self.last_output_accel = 0.0

    # TOP: poll params instead of reading them twice per 100 Hz frame
    self.params = Params()
    self.frame = 0
    self.use_deadzone = self._read_deadzone_params()
    self.start_debounce = self._read_start_debounce_params()
    self.smooth = SmoothStopController(self.params)
    self._start_frames = -1  # frames since leaving the hold, -1 = not in a start window
    self._start_stop_frames = 0  # consecutive should_stop frames inside the start window

  def _read_deadzone_params(self) -> bool:
    return bool(self.params.get_bool("ExperimentalMode") or self.params.get_bool("ToyotaTune"))

  def _read_start_debounce_params(self) -> bool:
    return bool(self.params.get_bool("ToyotaTune"))

  def _debounce_start_stop(self, should_stop: bool) -> bool:
    if not self.start_debounce or self._start_frames < 0:
      return should_stop
    self._start_stop_frames = self._start_stop_frames + 1 if should_stop else 0
    return self._start_stop_frames >= int(START_STOP_CONFIRM_TIME / DT_CTRL)

  def _update_start_window(self, prev_state, v_ego: float) -> None:
    if prev_state == LongCtrlState.stopping and self.long_control_state == LongCtrlState.pid:
      self._start_frames = 0
      self._start_stop_frames = 0
    elif self._start_frames >= 0:
      self._start_frames += 1
      if (self.long_control_state != LongCtrlState.pid or v_ego > START_WINDOW_SPEED or
          self._start_frames >= int(START_WINDOW_TIME / DT_CTRL)):
        self._start_frames = -1

  def reset(self):
    self.pid.reset()

  def update(self, active, CS, a_target, should_stop, accel_limits, lead_distance=0.0, has_lead=False, lead_speed=0.0,
             pitch=0.0):
    """Update longitudinal control. This updates the state machine and runs a PID loop"""
    self.pid.neg_limit = accel_limits[0]
    self.pid.pos_limit = accel_limits[1]

    if self.frame % int(PARAMS_UPDATE_PERIOD / DT_CTRL) == 0:
      self.use_deadzone = self._read_deadzone_params()
      self.start_debounce = self._read_start_debounce_params()
    self.frame += 1

    # TOP: inside the start window a brief should_stop flicker must not re-enter the hold (ToyotaTune only)
    should_stop = self._debounce_start_stop(should_stop)

    # Smooth Stops fix #4: a (nearly) stopped lead inside the hold zone means stop -- keep the hold while it is
    # held, settle a crawl toward it that isn't slowing (thresholds scale with the downhill grade, fix #7).
    # After the start debounce, so the debounce can't mask it.
    if self.smooth.enabled and active and self.smooth.lead_wants_stop(CS.vEgo, CS.aEgo, lead_distance, has_lead, lead_speed,
                                                                      self.long_control_state == LongCtrlState.stopping, pitch):
      should_stop = True

    # Smooth Stops toggle flips only take effect between stops (never mid-guard / mid-settle / mid-hold)
    self.smooth.update_params(can_apply=(self.long_control_state != LongCtrlState.stopping and not self.smooth.settling and
                                         not self.smooth.guarding))

    # Smooth Stops owns the final approach: while the plan wants to stop but the car is
    # still rolling, defer the hold clamp and settle in the pid branch below. The clamp
    # (stopping state) only arms once we're actually stopped, so it never headbangs.
    # off is exempt and takes the stock edge into stopping.
    # Toggle off = fully stock: raw should_stop everywhere, no settle.
    if self.smooth.enabled and active and self.long_control_state == LongCtrlState.pid:
      stop_now = self.smooth.want_hold(should_stop, CS.vEgo, CS.standstill)
    elif self.smooth.enabled and active and self.long_control_state == LongCtrlState.stopping:
      # debounced hold exit: a one-frame should_stop flicker must not blip the brake at standstill
      stop_now = not self.smooth.hold_release(should_stop)
    else:
      stop_now = should_stop

    prev_state = self.long_control_state
    self.long_control_state = long_control_state_trans(active, self.long_control_state, stop_now,
                                                       CS.brakePressed, CS.cruiseState.standstill)
    if self.long_control_state == LongCtrlState.stopping and prev_state != LongCtrlState.stopping:
      # every entry into the hold gets a fresh release debounce (incl. the stock off edge)
      self.smooth.arm_hold()
    self._update_start_window(prev_state, CS.vEgo)

    if self.long_control_state == LongCtrlState.off:
      self.reset()
      self.smooth.reset()
      output_accel = 0.

    elif self.long_control_state == LongCtrlState.stopping:
      output_accel = self.last_output_accel
      if output_accel > self.CP.stopAccel:
        output_accel = min(output_accel, 0.0)
        # TOP: per-car stopping decel rate (CarParamsTOP, Toyota tunes it), upstream uses a fixed 1.0;
        # at standstill no slower than STANDSTILL_DECEL_RATE, so the hold firms up before the creep moves the car
        rate = max(self.stopping_decel_rate, STANDSTILL_DECEL_RATE) if CS.standstill else self.stopping_decel_rate
        output_accel -= rate * DT_CTRL  # m/s^2/s while trying to stop
      self.reset()
      self.smooth.reset()

    else:  # LongCtrlState.pid
      if self.smooth.enabled and active and self.smooth.want_settle(should_stop):
        # SETTLE: feather to a true standstill instead of clamping while still rolling.
        # Open-loop accel command (like stopping/starting), so keep the PID reset.
        output_accel = self.smooth.settle(a_target, CS.vEgo, lead_distance, has_lead, self.last_output_accel, lead_speed)
        self.reset()
      else:
        error = a_target - CS.aEgo
        # TOP apply deadzone to experimental mode
        if self.use_deadzone:
          error = apply_deadzone(error, np.interp(CS.vEgo, [0., 6., 7., 20., 30.], [0., .001, .003, .1, .15]))
        # freeze the integrator while the approach guard overrides the plan, so it doesn't wind against the extra braking
        output_accel = self.pid.update(error, speed=CS.vEgo,
                                       feedforward=a_target, freeze_integrator=self.smooth.guarding)
        self.smooth.reset(keep_guard=True)
        if self.smooth.enabled and active:
          # Smooth Stops' stop margin also holds on the final approach, before should_stop arms the settle
          output_accel = self.smooth.approach_guard(output_accel, CS.vEgo, lead_distance, has_lead,
                                                    self.last_output_accel, lead_speed, pitch)

    self.last_output_accel = float(np.clip(output_accel, accel_limits[0], accel_limits[1]))
    return self.last_output_accel
