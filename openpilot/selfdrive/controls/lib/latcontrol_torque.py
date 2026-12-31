import math
import numpy as np
from collections import deque

from openpilot.cereal import log
from opendbc.car.lateral import FRICTION_THRESHOLD, get_friction
from openpilot.common.constants import ACCELERATION_DUE_TO_GRAVITY
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.selfdrive.controls.lib.latcontrol import LatControl
from openpilot.common.pid import PIDController
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.modeld.constants import ModelConstants

# TOP (F-22): torqued's widest window around the car's offline values (its qlog sanity, FACTOR_SANITY_QLOG and
# FRICTION_SANITY_QLOG): it never sends values outside it, so they aren't torqued's
TORQUED_FACTOR_SANITY = 0.5
TORQUED_FRICTION_SANITY = 0.8
# TOP (F-22): torqued only fits points with |lateral accel| <= LAT_ACC_THRESHOLD (1 m/s^2), so an offset past that
# can't be its estimate either (a huge one restored from cache pushed the feedforward to its limit)
TORQUED_OFFSET_SANITY = 1.0

# At higher speeds (25+mph) we can assume:
# Lateral acceleration achieved by a specific car correlates to
# torque applied to the steering rack. It does not correlate to
# wheel slip, or to speed.

# This controller applies torque to achieve desired lateral
# accelerations. To compensate for the low speed effects the
# proportional gain is increased at low speeds by the PID controller.
# Additionally, there is friction in the steering wheel that needs
# to be overcome to move it at all, this is compensated for too.

KP = 0.8
KI = 0.15
INTERP_SPEEDS = [1, 1.5, 2.0, 3.0, 5, 7.5, 10, 15, 30]
KP_INTERP = [250, 120, 65, 30, 11.5, 5.5, 3.5, 2.0, KP]

LP_FILTER_CUTOFF_HZ = 1.2
JERK_LOOKAHEAD_SECONDS = 0.19
JERK_GAIN = 0.3
LAT_ACCEL_REQUEST_BUFFER_SECONDS = 1.0
VERSION = 1

# NNFF specific parameters
# PID gains for the NN path, in torque space. These used to come from CarParams.lateralTuning.torque
# (kp=1.0, ki=0.3, kf=1.0 for every car) until upstream deprecated those fields (commaai/opendbc#2851).
NN_KP = 1.0
NN_KI = 0.3
# Static friction on the NN path (models that set stuck_friction_gain). Below STUCK_STEER_RATE (deg/s) the wheel counts
# as held; the Prius v reports the rate in 1 deg/s steps, so this means a reading of 0. The push fades in and out over
# STUCK_FADE_TIME so it doesn't drop off the instant the wheel starts to turn.
STUCK_STEER_RATE = 1.0
STUCK_FADE_TIME = 0.15
LOW_SPEED_X = [0, 10, 20, 30]
LOW_SPEED_Y_NN = [12, 3, 1, 0]
LAT_PLAN_MIN_IDX = 5
LATERAL_LAG_MOD = 0.0
T_IDXS = np.array(ModelConstants.T_IDXS)

def get_predicted_lateral_jerk(lat_accels, t_diffs):
  # compute finite difference between subsequent model_data.acceleration.y values
  # this is just two calls of np.diff followed by an element-wise division
  lat_accel_diffs = np.diff(lat_accels)
  lat_jerk = lat_accel_diffs / t_diffs
  # return as python list
  return lat_jerk.tolist()

def sign(x):
  return 1.0 if x > 0.0 else (-1.0 if x < 0.0 else 0.0)

def get_lookahead_value(future_vals, current_val):
  if len(future_vals) == 0:
    return current_val

  same_sign_vals = [v for v in future_vals if sign(v) == sign(current_val)]

  # if any future val has opposite sign of current val, return 0
  if len(same_sign_vals) < len(future_vals):
    return 0.0

  # otherwise return the value with minimum absolute value
  min_val = min(same_sign_vals + [current_val], key=lambda x: abs(x))
  return min_val

# At a given roll, if pitch magnitude increases, the
# gravitational acceleration component starts pointing
# in the longitudinal direction, decreasing the lateral
# acceleration component. Here we do the same thing
# to the roll value itself, then passed to nnff.
def roll_pitch_adjust(roll, pitch):
  return roll * math.cos(pitch)


class LatControlTorque(LatControl):
  def __init__(self, CP, CI, dt):
    super().__init__(CP, CI, dt)
    self.steerActuatorDelay = CP.steerActuatorDelay
    self.torque_params = CP.lateralTuning.torque.as_builder()
    self.torque_from_lateral_accel = CI.torque_from_lateral_accel()
    self.lateral_accel_from_torque = CI.lateral_accel_from_torque()
    self.steering_angle_deadzone_deg = self.torque_params.steeringAngleDeadzoneDeg

    self.pid_official = PIDController([INTERP_SPEEDS, KP_INTERP], KI, rate=1/self.dt)
    # Twilsonco's Lateral Neural Network Feedforward
    self.use_nn = CI.has_lateral_torque_nn if hasattr(CI, 'has_lateral_torque_nn') else False
    if self.use_nn:
      self.pid_nnff = PIDController(NN_KP, NN_KI, rate=1/self.dt)
    # TOP (F-22): the official controller after the NN gave something that isn't a number, until disengaged (reset)
    self.nn_fallback = False
    # TOP: what the NN path reads of the model's plan (_read_plan)
    self._plan_msg = None
    self._plan_good = False
    self._plan_roll = self._plan_pitch = self._plan_lat_accel = np.zeros(0)
    self._plan_lat_jerk: list[float] = []
    self._unused_torque_params = ""  # the last torque parameters not used, logged once (they come every frame)
    offline = CP.lateralTuning.torque
    self._factor_range = ((1. - TORQUED_FACTOR_SANITY) * offline.latAccelFactor, (1. + TORQUED_FACTOR_SANITY) * offline.latAccelFactor)
    self._friction_range = ((1. - TORQUED_FRICTION_SANITY) * offline.friction, (1. + TORQUED_FRICTION_SANITY) * offline.friction)

    # TOP lane centering: lateral accel controlsd added to the model's request; the NN path shifts the plan's accels by it
    self.plan_lat_accel_offset = 0.0
    self.pid = self.pid_official
    self.update_limits()

    # Official new jerk lookahead (for standard mode)
    self.lat_accel_request_buffer_len = int(LAT_ACCEL_REQUEST_BUFFER_SECONDS / self.dt)
    self.lat_accel_request_buffer = deque([0.] * self.lat_accel_request_buffer_len, maxlen=self.lat_accel_request_buffer_len)
    self.lookahead_frames = int(JERK_LOOKAHEAD_SECONDS / self.dt)
    # Official new jerk filter (for standard mode)
    self.jerk_filter = FirstOrderFilter(0.0, 1 / (2 * np.pi * LP_FILTER_CUTOFF_HZ), self.dt)

    # NNFF: friction factor initialisation
    if self.use_nn:
      self.lat_jerk_friction_factor = 0.4
      self.lat_accel_friction_factor_default = 0.7
      self.lat_accel_friction_factor = self.lat_accel_friction_factor_default

      # Lookahead configuration (speed-dependent)
      self.friction_look_ahead_v = [1.4, 2.0]   # seconds
      self.friction_look_ahead_bp = [9.0, 30.0]  # m/s

      # Precompute time differences for jerk calculation
      self.t_diffs = np.diff(ModelConstants.T_IDXS)
      self.pitch = FirstOrderFilter(0.0, 0.5, 0.01)
      self.pitch_last = 0.0
      # NN model takes current v_ego, lateral_accel, lat accel/jerk error, roll, and past/future/planned data
      # of lat accel and roll
      # Past value is computed using previous desired lat accel and observed roll
      self.torque_from_nn = CI.get_ff_nn
      self.nn_friction_override = CI.lat_torque_nn_model.friction_override
      self.stuck_friction_gain = getattr(CI.lat_torque_nn_model, 'stuck_friction_gain', 0.0)
      self.stuck_factor = 0.0

      # setup future time offsets
      self.future_times = [0.3, 0.6, 1.0, 1.5]  # seconds in the future
      self.set_fixed_nn_lag()

      # setup past time offsets
      self.past_times = [-0.3, -0.2, -0.1]
      history_check_frames = [int(abs(t) * 100) for t in self.past_times]
      self.history_frame_offsets = [history_check_frames[0] - f for f in history_check_frames]
      self.lateral_accel_desired_deque = deque(maxlen=history_check_frames[0])
      self.roll_deque = deque(maxlen=history_check_frames[0])
      self.past_future_len = len(self.past_times) + len(self.nn_future_times)

      # desired_curvature requests, to compare the measurement with the one from lat_delay ago (see update)
      self.curvature_request_buffer = deque([0.] * self.lat_accel_request_buffer_len, maxlen=self.lat_accel_request_buffer_len)

  def set_fixed_nn_lag(self):
    # NNFF runs on a fixed lag from steerActuatorDelay, lagd doesn't learn while it's active (see lagd.main)
    self.desired_lat_jerk_time = self.steerActuatorDelay + 0.3
    nn_time_offset = self.steerActuatorDelay + 0.2
    self.nn_future_times = [t + nn_time_offset for t in self.future_times]
    self.nn_future_times_np = np.array(self.nn_future_times)

  def update_lateral_lag(self, lag):
    if self.use_nn:
      self.set_fixed_nn_lag()
    else:
      self.desired_lat_jerk_time = max(0.01, lag) + LATERAL_LAG_MOD

  def takes_torqued_values(self, use_params: bool) -> bool:
    """TOP (F-22): torqued's values, also when it says not to use them (useParams) while the NN path drives: torqued
    keeps them at the car's offline values then (nnff_active, as torqued and lagd decide it). The NNFF toggle alone did
    it, also on a car without an NN model, which took torqued's learning where openpilot doesn't trust it"""
    return use_params or self.use_nn

  def update_torque_parameters(self, latAccelFactor, latAccelOffset, friction):
    # TOP (F-22): numbers only, and a latAccelFactor above 0: it divides (friction / latAccelFactor on the NN path, the
    # torque conversion), so 0 stopped controlsd and NaN made every output NaN. Nor a factor or friction outside the
    # window torqued keeps them in (a huge finite one), nor an offset past the lateral accels torqued fits.
    # Bad ones keep the ones before
    lo_factor, hi_factor = self._factor_range
    lo_friction, hi_friction = self._friction_range
    if not all(math.isfinite(v) for v in (latAccelFactor, latAccelOffset, friction)) or latAccelFactor <= 0. or \
       not lo_factor <= latAccelFactor <= hi_factor or not lo_friction <= friction <= hi_friction or \
       abs(latAccelOffset) > TORQUED_OFFSET_SANITY:
      unused = f"latAccelFactor {latAccelFactor}, latAccelOffset {latAccelOffset}, friction {friction}"
      if unused != self._unused_torque_params:
        self._unused_torque_params = unused
        cloudlog.error(f"torque parameters not used: {unused}")
      return
    self.torque_params.latAccelFactor = latAccelFactor
    self.torque_params.latAccelOffset = latAccelOffset
    self.torque_params.friction = friction
    self.update_limits()

  def update_limits(self):
    limit_pos = self.lateral_accel_from_torque(self.steer_max, self.torque_params)
    limit_neg = self.lateral_accel_from_torque(-self.steer_max, self.torque_params)
    self.pid_official.set_limits(limit_pos, limit_neg)
    if self.use_nn:
      self.pid_nnff.set_limits(limit_pos, limit_neg)

  def _read_plan(self, model_data) -> bool:
    """TOP: the plan's points the NN path reads, once per modelV2: controlsd is here 5 times with the same one (its SubMaster
    has a new reader for a new message), and each time every point came out of the message again, for each time looked up.
    Whether all of them are there: a shorter array raised below, and controlsd with it"""
    if model_data is not self._plan_msg:
      self._plan_msg = model_data
      self._plan_good = False
      if model_data is not None:
        self._plan_roll, self._plan_pitch, self._plan_lat_accel = (
          np.array(points, dtype=float) for points in (model_data.orientation.x, model_data.orientation.y, model_data.acceleration.y))
        self._plan_good = all(len(points) == len(T_IDXS) for points in (self._plan_roll, self._plan_pitch, self._plan_lat_accel))
      if self._plan_good:
        self._plan_lat_jerk = get_predicted_lateral_jerk(self._plan_lat_accel, self.t_diffs)
    return self._plan_good

  def reset(self):
    super().reset()
    self.nn_fallback = False  # TOP (F-22): the NN gets another go from the next engagement

  def reset_integrals(self):
    # TOP (B-01): neither PID is reset on disengaging (nor upstream's), so a NaN integral stayed for the drive
    super().reset_integrals()
    self.pid_official.reset()
    self.jerk_filter.x = 0.0
    self.lat_accel_request_buffer.extend([0.] * self.lat_accel_request_buffer_len)
    if self.use_nn:
      self.pid_nnff.reset()
      self.stuck_factor = 0.0
      self.pitch.x = 0.0
      self.lateral_accel_desired_deque.clear()
      self.roll_deque.clear()
      self.curvature_request_buffer.extend([0.] * self.lat_accel_request_buffer_len)

  def update(self, active, CS, VM, params, steer_limited_by_safety, desired_curvature, calibrated_pose, curvature_limited, lat_delay, model_data=None):
    pid_log = log.ControlsState.LateralTorqueState.new_message()
    pid_log.version = VERSION
    measured_curvature = -VM.calc_curvature(math.radians(CS.steeringAngleDeg - params.angleOffsetDeg), CS.vEgo, params.roll)
    actual_lateral_accel = measured_curvature * CS.vEgo ** 2   # pure lateral accel, no low-speed factor
    roll_compensation = params.roll * ACCELERATION_DUE_TO_GRAVITY
    curvature_deadzone = abs(VM.calc_curvature(math.radians(self.steering_angle_deadzone_deg), CS.vEgo, 0.0))
    lateral_accel_deadzone = curvature_deadzone * CS.vEgo ** 2

    if self.use_nn and not self.nn_fallback and self._read_plan(model_data):
      self.pid = self.pid_nnff

      desired_lateral_accel = desired_curvature * CS.vEgo ** 2
      low_speed_factor = float(np.interp(CS.vEgo, LOW_SPEED_X, LOW_SPEED_Y_NN)) ** 2

      # Like the official path, compare the measurement with the request from lat_delay ago: desired_curvature is
      # where the car should be lat_delay from now. Comparing it with now made the NN chase the model's reaction to
      # the car's own wiggle (desired swings with the car through the vision loop), which locked into a ~1.5 Hz
      # left-right limit cycle after a bump. The NN feedforward below still uses the current request and the plan.
      self.curvature_request_buffer.append(desired_curvature)
      delay_frames = int(np.clip(lat_delay / self.dt + 1, 1, self.lat_accel_request_buffer_len))
      expected_curvature = self.curvature_request_buffer[-delay_frames]
      expected_lateral_accel = expected_curvature * CS.vEgo ** 2
      setpoint = expected_lateral_accel + low_speed_factor * expected_curvature
      measurement = actual_lateral_accel + low_speed_factor * measured_curvature
      actual_curvature_rate = -VM.calc_curvature(math.radians(CS.steeringRateDeg), CS.vEgo, 0.0)
      actual_lateral_jerk = actual_curvature_rate * CS.vEgo ** 2
      lookahead = np.interp(CS.vEgo, self.friction_look_ahead_bp, self.friction_look_ahead_v)
      friction_upper_idx = next((i for i, val in enumerate(ModelConstants.T_IDXS) if val > lookahead), 16)
      desired_lateral_jerk_model = (np.interp(self.desired_lat_jerk_time, T_IDXS, self._plan_lat_accel) + self.plan_lat_accel_offset
                                    - desired_lateral_accel) / self.desired_lat_jerk_time
      lookahead_lateral_jerk = get_lookahead_value(self._plan_lat_jerk[LAT_PLAN_MIN_IDX:friction_upper_idx], desired_lateral_jerk_model)

      if lookahead_lateral_jerk == 0.0:
        actual_lateral_jerk = 0.0
        self.lat_accel_friction_factor = 1.0
      else:
        self.lat_accel_friction_factor = self.lat_accel_friction_factor_default

      lateral_jerk_setpoint = self.lat_jerk_friction_factor * lookahead_lateral_jerk
      lateral_jerk_measurement = self.lat_jerk_friction_factor * actual_lateral_jerk

    # FF and error calculation
      pitch = self.pitch.update(calibrated_pose.orientation.pitch) if calibrated_pose is not None else 0.0
      roll = roll_pitch_adjust(params.roll, pitch)
      self.pitch_last = pitch
      self.roll_deque.append(roll)
      self.lateral_accel_desired_deque.append(desired_lateral_accel)

      if not active:
        output_torque = 0.0
        pid_log.active = False
        self.stuck_factor = 0.0
      else:
        past_rolls = [self.roll_deque[min(len(self.roll_deque)-1, i)] for i in self.history_frame_offsets]
        past_lateral_accels_desired = [self.lateral_accel_desired_deque[min(len(self.lateral_accel_desired_deque)-1, i)] for i in self.history_frame_offsets]
        adjusted_future_times = [t + 0.5 * CS.aEgo * (t / max(CS.vEgo, 1.0)) for t in self.nn_future_times]

        plan_rolls, plan_pitches, plan_lat_accels = (np.interp(adjusted_future_times, T_IDXS, points).tolist() for points in (
          self._plan_roll, self._plan_pitch, self._plan_lat_accel))
        future_rolls = [roll_pitch_adjust(plan_roll + roll, plan_pitch + self.pitch_last)
                        for plan_roll, plan_pitch in zip(plan_rolls, plan_pitches, strict=True)]
        future_planned_lateral_accels = [lat_accel + self.plan_lat_accel_offset for lat_accel in plan_lat_accels]

        friction_input = self.lat_accel_friction_factor * (setpoint - measurement) + lateral_jerk_setpoint

        nnff_setpoint_input = [CS.vEgo, setpoint, lateral_jerk_setpoint, roll] + [setpoint] * self.past_future_len + past_rolls + future_rolls
        nnff_measurement_input = [CS.vEgo, measurement, lateral_jerk_measurement, roll] + [measurement] * self.past_future_len + past_rolls + future_rolls

        torque_from_setpoint = self.torque_from_nn(nnff_setpoint_input)
        torque_from_measurement = self.torque_from_nn(nnff_measurement_input)
        pid_log.error = torque_from_setpoint - torque_from_measurement

        error_blend_factor = float(np.interp(abs(desired_lateral_accel), [1.0, 2.0], [0.0, 1.0]))
        if error_blend_factor > 0.0:
          nnff_error_input = [CS.vEgo, setpoint - measurement, lateral_jerk_setpoint - lateral_jerk_measurement, 0.0]
          torque_from_error = self.torque_from_nn(nnff_error_input)
          if sign(pid_log.error) == sign(torque_from_error) and abs(pid_log.error) < abs(torque_from_error):
            pid_log.error = pid_log.error * (1.0 - error_blend_factor) + torque_from_error * error_blend_factor

        nn_input = ([CS.vEgo, desired_lateral_accel, friction_input, roll] + past_lateral_accels_desired + future_planned_lateral_accels +
                    past_rolls + future_rolls)
        nn_torque = self.torque_from_nn(nn_input)  # kf was 1.0

        friction = get_friction(friction_input, lateral_accel_deadzone, FRICTION_THRESHOLD, self.torque_params)

        # Static friction. On the Prius v the wheel holds still while the torque moves 0.2-0.4 of max (up to 0.55), so
        # when the model asks to unwind it stays put for 1-5 s while the PID walks the torque across that band, and the
        # car keeps turning toward the inside of the curve. While the wheel is held, add stuck_friction_gain x the car's
        # friction (torque) to the feedforward. get_friction returns lateral accel (friction * latAccelFactor): without
        # the conversion the push was 2.28x too strong on the Prius v (gain 1.5 pushed 0.29 of max, more than the ~0.19
        # it takes to free the wheel), so it knocked the wheel loose at every small error and the car made constant small
        # corrections at ~1 Hz. At gain 2 (0.17): closed loop with a sticking column, the unwind after a curve comes
        # 0.1-0.5 s late instead of 5 s, and the 1.5 Hz margin stays at 74 deg (75 without). While the wheel turns, the
        # NN's own friction response covers it; adding friction then (sunnypilot's override) cuts the margin to 43 deg.
        if self.stuck_friction_gain > 0.0:
          stuck = abs(CS.steeringRateDeg) < STUCK_STEER_RATE and not CS.steeringPressed
          self.stuck_factor += (float(stuck) - self.stuck_factor) * min(1.0, self.dt / STUCK_FADE_TIME)
          nn_torque += self.stuck_friction_gain * self.stuck_factor * friction / self.torque_params.latAccelFactor

        if self.nn_friction_override:
          # get_friction returns lateral accel (friction * latAccelFactor) for the official controller, this error is torque.
          # Unconverted it was latAccelFactor times too strong (2.28x on the Prius v) and made the wheel hunt left and right
          pid_log.error += friction / self.torque_params.latAccelFactor

        if not (math.isfinite(pid_log.error) and math.isfinite(nn_torque)):
          # TOP (F-22): a NaN or inf from the NN (or its inputs) went into the PID's integral and stayed there: the
          # steering torque was NaN from then on. Both PIDs start over, and the official controller steers, this frame
          # too, until openpilot is disengaged
          cloudlog.error(f"NNFF: error {pid_log.error}, feedforward {nn_torque}: the official torque controller until disengaged")
          self.pid_nnff.reset()
          self.pid_official.reset()
          self.nn_fallback = True
          return self.update(active, CS, VM, params, steer_limited_by_safety, desired_curvature, calibrated_pose, curvature_limited,
                             lat_delay, model_data)

        self.pid.set_limits(self.steer_max, -self.steer_max)
        freeze_integrator = steer_limited_by_safety or CS.steeringPressed or CS.vEgo < 5
        output_torque = self.pid.update(pid_log.error, speed=CS.vEgo, feedforward=nn_torque, freeze_integrator=freeze_integrator)

        pid_log.active = True
        pid_log.p, pid_log.i, pid_log.d, pid_log.f = float(self.pid.p), float(self.pid.i), float(self.pid.d), float(self.pid.f)
        pid_log.output = float(-output_torque)
        pid_log.actualLateralAccel = float(actual_lateral_accel)
        pid_log.desiredLateralAccel = float(expected_lateral_accel)
        pid_log.saturated = bool(self._check_saturation(self.steer_max - abs(output_torque) < 1e-3, CS, steer_limited_by_safety, curvature_limited))

    else:
      self.pid = self.pid_official

      future_desired_lateral_accel = desired_curvature * CS.vEgo ** 2
      self.lat_accel_request_buffer.append(future_desired_lateral_accel)

      delay_frames = int(np.clip(lat_delay / self.dt + 1, 1, self.lat_accel_request_buffer_len))
      setpoint = self.lat_accel_request_buffer[-delay_frames]
      error = setpoint - actual_lateral_accel

      lookahead_idx = int(np.clip(-delay_frames + self.lookahead_frames, -self.lat_accel_request_buffer_len+1, -2))
      raw_lateral_jerk = (self.lat_accel_request_buffer[lookahead_idx+1] - self.lat_accel_request_buffer[lookahead_idx-1]) / (2 * self.dt)
      desired_lateral_jerk = self.jerk_filter.update(raw_lateral_jerk)

      ff = (future_desired_lateral_accel - roll_compensation) - self.torque_params.latAccelOffset
      ff += get_friction(error + JERK_GAIN * desired_lateral_jerk, lateral_accel_deadzone, FRICTION_THRESHOLD, self.torque_params)

      if not active:
        output_torque = 0.0
        pid_log.active = False
      else:
        pid_log.error = float(error)
        freeze_integrator = steer_limited_by_safety or CS.steeringPressed or CS.vEgo < 5
        output_lataccel = self.pid.update(pid_log.error, speed=CS.vEgo, feedforward=ff, freeze_integrator=freeze_integrator)
        output_torque = self.torque_from_lateral_accel(output_lataccel, self.torque_params)

        pid_log.active = True
        pid_log.p, pid_log.i, pid_log.d, pid_log.f = float(self.pid.p), float(self.pid.i), float(self.pid.d), float(self.pid.f)
        pid_log.output = float(-output_torque)
        pid_log.actualLateralAccel = float(actual_lateral_accel)
        pid_log.desiredLateralAccel = float(setpoint)
        pid_log.desiredLateralJerk = float(desired_lateral_jerk)
        pid_log.saturated = bool(self._check_saturation(self.steer_max - abs(output_torque) < 1e-3, CS, steer_limited_by_safety, curvature_limited))

    # TODO left is positive in this convention
    return -output_torque, 0.0, pid_log
