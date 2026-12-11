#!/usr/bin/env python3
import math
import numpy as np

import openpilot.cereal.messaging as messaging
from opendbc.car.interfaces import ACCEL_MIN, ACCEL_MAX
from openpilot.common.constants import CV
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.selfdrive.controls.lib.accel_boost import AccelBoost
from openpilot.selfdrive.controls.lib.curve_speed import CurveSpeed
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import LongitudinalMpc, LongitudinalPlanSource
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import T_IDXS as T_IDXS_MPC
from openpilot.selfdrive.controls.lib.drive_helpers import CONTROL_N, get_accel_from_plan, should_stop
from openpilot.selfdrive.car.cruise import V_CRUISE_MAX, V_CRUISE_UNSET
from openpilot.common.swaglog import cloudlog
from openpilot.common.params import Params
from openpilot.top.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlannerTOP
from openpilot.top.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanSource as TopLongitudinalPlanSource

A_CRUISE_MAX_VALS = [1.6, 1.2, 0.8, 0.6]
A_CRUISE_MAX_BP = [0., 10.0, 25., 40.]
J_CRUISE_VALS = [1.6, 1.2, 0.8, 0.6]
A_CRUISE_MIN = -0.5
# TOP: Smart Cruise Control / Speed Limit Assist may slow down harder than a set speed change, up to the old
# cruise obstacle's -1.2 (upstream moved cruise out of the MPC in 0.11.2 and floors it at A_CRUISE_MIN)
A_TOP_TARGET_MIN = -1.2
# TOP: Toyota cruise accel table (non-experimental), replaces A_CRUISE_MAX_VALS on Toyota
# A_CRUISE_MAX_VALS_TOYOTA = [2.0, 1.7, 1.3,  .95,  .75, .70, .65, .45, .32, .20, .085]
A_CRUISE_MAX_VALS_TOYOTA =   [2.0, 1.9, 1.7, 1.42, .95, .83, .61, .54, .45, .38, .15]
# CRUISE_MAX_BP in kmh =     [0.,  3,   10,  20,    30,  40,  53,  72,  90,  107, 150]
A_CRUISE_MAX_BP_TOYOTA =     [0.,  1,   3.,  6.,    8.,  11., 16., 20., 25., 30., 55.]
A_FORCE_DECEL_MIN = -1.2  # unresponsive driver, soft disable
CONTROL_N_T_IDX = ModelConstants.T_IDXS[:CONTROL_N]
ALLOW_THROTTLE_THRESHOLD = 0.4
MIN_ALLOW_THROTTLE_SPEED = 2.5

# Lookup table for turns
_A_TOTAL_MAX_V = [1.7, 3.2]
_A_TOTAL_MAX_BP = [20., 40.]

RED_LIGHT_DISTANCE_THRESHOLD = 25.0
GREEN_LIGHT_DISTANCE_THRESHOLD = 35.0
FILTER_TIME_CONSTANT = 0.5
FILTER_THRESHOLD = 0.6

def get_max_accel(v_ego):
  return np.interp(v_ego, A_CRUISE_MAX_BP, A_CRUISE_MAX_VALS)

def get_max_accel_toyota(v_ego):
  return np.interp(v_ego, A_CRUISE_MAX_BP_TOYOTA, A_CRUISE_MAX_VALS_TOYOTA)

def get_coast_accel(pitch):
  return np.sin(pitch) * -5.65 - 0.3  # fitted from data using xx/projects/allow_throttle/compute_coast_accel.py

# TOP: as StarPilot does, chill (no Experimental mode) keeps the pre-Autospeed cruise law below, with its turn and
# throttle limits. In both modes the speed error runs on the planner's predicted speed (v_pred), like upstream (#39589,
# which replaced the 1 s smoothing of #39266): with the raw v_ego, chill echoed speed ripple straight back into aTarget
# (Prius v rlogs: ~1.3 Hz surge at highway set speeds, chill, no lead). The limits still use the actual v_ego. Both
# take upstream's jerk floor from the last output (#39127), so lowering the set speed brakes without a delay.
def get_cruise_accel(e2e, v_cruise, v_ego, a_cruise_prev, angle_steers, CP, dt, accel_coast, allow_throttle,
                     max_accel_cruise=None, min_accel_cruise=A_CRUISE_MIN, a_target_prev=None, v_pred=None):
  v_pred = v_ego if v_pred is None else v_pred
  # TOP: max_accel_cruise (Toyota table / accel personality) and min_accel_cruise (accel personality) override the stock limits
  max_accel = ACCEL_MAX if e2e else (get_max_accel(v_ego) if max_accel_cruise is None else max_accel_cruise)

  if not e2e:
    a_total_max = np.interp(v_ego, _A_TOTAL_MAX_BP, _A_TOTAL_MAX_V)
    a_y = v_ego ** 2 * angle_steers * CV.DEG_TO_RAD / (CP.steerRatio * CP.wheelbase)
    a_x_allowed = math.sqrt(max(a_total_max ** 2 - a_y ** 2, 0.))
    max_accel = min(max_accel, a_x_allowed)
    if not allow_throttle:
      clipped_accel_coast = max(accel_coast, ACCEL_MIN)
      coast_limit = np.interp(v_ego, [MIN_ALLOW_THROTTLE_SPEED, MIN_ALLOW_THROTTLE_SPEED*2], [max_accel, clipped_accel_coast])
      max_accel = min(max_accel, coast_limit)

  target_accel = np.clip(v_cruise - v_pred, min_accel_cruise, max_accel)
  j_cruise = np.interp(v_pred, A_CRUISE_MAX_BP, J_CRUISE_VALS)
  decel_start = a_cruise_prev if a_target_prev is None else min(a_cruise_prev, a_target_prev)
  target_accel = float(np.clip(target_accel, decel_start - j_cruise * dt, a_cruise_prev + j_cruise * dt))

  return target_accel


class LongitudinalPlanner(LongitudinalPlannerTOP):
  def __init__(self, CP, init_v=0.0, init_a=0.0, dt=DT_MDL):
    self.CP = CP
    self.mpc = LongitudinalMpc(CP, dt=dt)
    LongitudinalPlannerTOP.__init__(self, self.CP)
    self.fcw = False
    self.dt = dt
    self.allow_throttle = True
    # upstream's Autospeed additions, only in Experimental mode (TOP keeps chill as the default)
    self.accel_boost = AccelBoost()
    self.curve_speed = CurveSpeed(dt)

    self.v_desired_filter = FirstOrderFilter(init_v, 2.0, self.dt)
    self.a_cruise = init_a
    self.output_a_target = init_a
    self.output_should_stop = False

    self.v_desired_trajectory = np.zeros(CONTROL_N)
    self.a_desired_trajectory = np.zeros(CONTROL_N)
    self.j_desired_trajectory = np.zeros(CONTROL_N)
    self.params = Params()
    self.dynamic_follow = False
    self.dynamic_follow = self.params.get_bool("Dynamic_Follow")

    # StandstillMode
    self.sng_e2e = self.params.get_bool("sng_e2e")
    if self.sng_e2e:
      self.standstill_prev = False
      self.standstill_current = False
      self.standstill_transit_counter = 0
      self.STANDSTILL_TRANSIT_FRAMES = 10
      self.experimental_mode_active_by_standstill = False
      self.experimental_mode_active_by_traffic_light = False
      self.LEAD_DISTANCE_THRESHOLD = 5.0
      self.LEAD_SPEED_THRESHOLD = 3.0 * CV.KPH_TO_MS

      # Red light detection
      self.red_light_filter = FirstOrderFilter(0, FILTER_TIME_CONSTANT, self.dt)
      self.red_light_detected = False
      self.green_light_detected = False
      self.model_length = 0
      self.tracking_lead = False
      self.lead_distance = float('inf')
      self.lead_moving = False
      self.lead_velocity = 0.0
      self.update_counter = 0
      self.consecutive_red_detections = 0
      self.consecutive_green_detections = 0
      self.CONSECUTIVE_THRESHOLD = 3

  def detect_traffic_light(self, sm, v_ego):
    model_x = sm['modelV2'].position.x
    if len(model_x) == 0:
      return self.red_light_detected

    self.model_length = model_x[-1]

    # Get lead vehicle info
    lead_one = sm['radarState'].leadOne
    lead_two = sm['radarState'].leadTwo
    has_lead_primary = lead_one.present
    has_lead_secondary = lead_two.present
    self.tracking_lead = has_lead_primary or has_lead_secondary
    active_lead = lead_one if has_lead_primary else (lead_two if has_lead_secondary else None)

    if active_lead is not None:
      self.lead_distance = active_lead.dRel
      self.lead_moving = active_lead.vRel > -0.5  # Consider vehicle moving if relative velocity > -0.5 m/s
      self.lead_velocity = active_lead.vLead
    else:
      self.lead_distance = float('inf')
      self.lead_moving = False
      self.lead_velocity = 0.0

    is_standstill = sm['carState'].standstill
    gas_pressed = sm['carState'].gasPressed

    prev_red_light_detected = self.red_light_detected

    consider_traffic_light = not self.tracking_lead or self.lead_distance > self.model_length

    if consider_traffic_light and is_standstill and not gas_pressed:
      # Red light detection: short model path suggests stopped traffic/red light
      if self.model_length < RED_LIGHT_DISTANCE_THRESHOLD:
        self.consecutive_red_detections += 1
        self.consecutive_green_detections = 0
      # Green light detection: long model path suggests clear road/green light
      elif self.model_length > GREEN_LIGHT_DISTANCE_THRESHOLD:
        self.consecutive_green_detections += 1
        self.consecutive_red_detections = 0
      else:
        # In between - maintain current state but reduce confidence
        self.consecutive_red_detections = max(0, self.consecutive_red_detections - 1)
        self.consecutive_green_detections = max(0, self.consecutive_green_detections - 1)
    else:
      # Not in standstill or other conditions not met - reset
      self.consecutive_red_detections = 0
      self.consecutive_green_detections = 0
      self.red_light_detected = False
      self.green_light_detected = False
      self.red_light_filter.x = 0
      return False

    # Update states based on consecutive detections
    if self.consecutive_red_detections >= self.CONSECUTIVE_THRESHOLD:
      self.red_light_detected = True
      self.green_light_detected = False
      self.red_light_filter.update(1.0)
    elif self.consecutive_green_detections >= self.CONSECUTIVE_THRESHOLD:
      self.red_light_detected = False
      self.green_light_detected = True
      self.red_light_filter.update(0.0)

    # Apply filter threshold for final decision
    if self.red_light_filter.x >= FILTER_THRESHOLD and not self.green_light_detected:
      self.red_light_detected = True
    elif self.red_light_filter.x < (FILTER_THRESHOLD * 0.5):  # Hysteresis
      self.red_light_detected = False

    # Logging for state changes
    if self.red_light_detected != prev_red_light_detected:
      light_status = "RED LIGHT" if self.red_light_detected else "GREEN LIGHT"
      print(f"Traffic light status changed: {light_status}, filter: {self.red_light_filter.x:.2f}, model length: {self.model_length:.2f}m, " +
            f"consecutive R/G: {self.consecutive_red_detections}/{self.consecutive_green_detections}")
    # Periodic status logging
    self.update_counter += 1
    if self.update_counter >= 20:  # Every 1 second at 20Hz
      light_status = "RED" if self.red_light_detected else ("GREEN" if self.green_light_detected else "UNKNOWN")
      lead_info = f"(dist: {self.lead_distance:.1f}m, v: {self.lead_velocity:.1f}m/s)" if self.tracking_lead else "(no lead)"
      print(f"Traffic status: {light_status}, filter: {self.red_light_filter.x:.2f}, model: {self.model_length:.2f}m, lead: {lead_info}, " +
            f"consecutive R/G: {self.consecutive_red_detections}/{self.consecutive_green_detections}")
      self.update_counter = 0

    return self.red_light_detected

  def update(self, sm):
    # standstill e2e
    v_ego = sm['carState'].vEgo
    red_light_detected = self.detect_traffic_light(sm, v_ego) if self.sng_e2e else False

    if self.sng_e2e:
      self.standstill_current = sm['carState'].standstill

      lead_one = sm['radarState'].leadOne
      has_lead = lead_one.present
      lead_dist = lead_one.dRel if has_lead else float('inf')
      lead_speed = lead_one.vRel + sm['carState'].vEgo if has_lead else 0.0
      lead_moving_away = has_lead and lead_dist > self.LEAD_DISTANCE_THRESHOLD and lead_speed > self.LEAD_SPEED_THRESHOLD

      # Enhanced exit conditions
      if lead_moving_away and self.experimental_mode_active_by_standstill:
        self.params.put_bool("ExperimentalMode", False)
        self.experimental_mode_active_by_standstill = False
        print(f"Lead vehicle moving away: dist={lead_dist:.1f}m, speed={lead_speed*3.6:.1f}km/h, disabling ExperimentalMode")

      # Use green light detection for more reliable exit
      elif (self.green_light_detected or not red_light_detected) and self.experimental_mode_active_by_traffic_light:
        self.params.put_bool("ExperimentalMode", False)
        self.experimental_mode_active_by_traffic_light = False
        print("Traffic light turned green or red light no longer detected: disabling ExperimentalMode")

      if self.standstill_current != self.standstill_prev:
        self.standstill_transit_counter = self.STANDSTILL_TRANSIT_FRAMES
        print(f"Standstill state change: {self.standstill_prev} -> {self.standstill_current}")

      if self.standstill_transit_counter > 0:
        self.standstill_transit_counter -= 1

        if self.standstill_transit_counter == 0:
          if self.standstill_current:
            should_enable_experimental = False

            if has_lead:
              should_enable_experimental = True
              self.experimental_mode_active_by_standstill = True
              self.experimental_mode_active_by_traffic_light = False
              print("Entering standstill with lead vehicle: Enabling ExperimentalMode")
            elif red_light_detected:
              should_enable_experimental = True
              self.experimental_mode_active_by_standstill = False
              self.experimental_mode_active_by_traffic_light = True
              print("Entering standstill at red light: Enabling ExperimentalMode")

            if should_enable_experimental:
              self.params.put_bool("ExperimentalMode", True)
          else:
            if self.experimental_mode_active_by_standstill or self.experimental_mode_active_by_traffic_light:
              self.params.put_bool("ExperimentalMode", False)
              self.experimental_mode_active_by_standstill = False
              self.experimental_mode_active_by_traffic_light = False
              print("Leaving standstill: Disabling ExperimentalMode")

      self.standstill_prev = self.standstill_current

    if len(sm['carControl'].orientationNED) == 3:
      accel_coast = get_coast_accel(sm['carControl'].orientationNED[1])
      pitch_rad = sm['carControl'].orientationNED[1]
    else:
      accel_coast = ACCEL_MAX
      pitch_rad = 0.0

    v_ego = sm['carState'].vEgo
    personality = sm['selfdriveState'].personality
    experimental_mode = sm['selfdriveState'].experimentalMode
    v_cruise_kph = min(sm['carState'].vCruise, V_CRUISE_MAX)
    v_cruise = v_cruise_kph * CV.KPH_TO_MS
    a_cruise_min = A_CRUISE_MIN
    if sm['controlsState'].forceDecel:
      v_cruise = 0.0
      a_cruise_min = A_FORCE_DECEL_MIN

    long_control_off = sm['controlsState'].longControlState == LongCtrlState.off

    # Reset current state when not engaged, or user is controlling the speed
    reset_state = long_control_off if self.CP.openpilotLongitudinalControl else not sm['selfdriveState'].enabled
    # PCM cruise speed may be updated a few cycles later, check if initialized
    v_cruise_initialized = sm['carState'].vCruise != V_CRUISE_UNSET
    reset_state = reset_state or not v_cruise_initialized

    throttle_probs = sm['modelV2'].meta.disengagePredictions.gasPressProbs
    throttle_prob = throttle_probs[1] if len(throttle_probs) > 1 else 1.0
    self.allow_throttle = throttle_prob > ALLOW_THROTTLE_THRESHOLD or v_ego <= MIN_ALLOW_THROTTLE_SPEED

    steer_angle_without_offset = sm['carState'].steeringAngleDeg - sm['vehicleParameters'].angleOffsetDeg

    if reset_state:
      self.v_desired_filter.x = v_ego
      self.output_a_target = np.clip(sm['carState'].aEgo, ACCEL_MIN, ACCEL_MAX)
      self.a_cruise = self.output_a_target
      self.accel_boost.reset()
      self.curve_speed.reset()

    # Prevent divergence, smooth in current v_ego
    self.v_desired_filter.x = max(0.0, self.v_desired_filter.update(v_ego))

    # No change cost when user is controlling the speed, or when standstill
    prev_accel_constraint = not (reset_state or sm['carState'].standstill)

    # the cruise law's jerk floor uses the last output from before SCC/SLA reseed it (as sunnypilot does)
    prev_output_a_target = float(self.output_a_target)
    # TOP: Smart Cruise Control and Speed Limit Assist lower v_cruise, and reseed the start accel when one of them leads
    v_cruise, self.output_a_target = LongitudinalPlannerTOP.update_targets(self, sm, self.v_desired_filter.x, self.output_a_target, v_cruise)
    a_target_top = float(self.output_a_target) if self.source != TopLongitudinalPlanSource.cruise else None

    self.mpc.set_weights(prev_accel_constraint, personality=personality)
    if self.CP.openpilotLongitudinalControl:
      self.mpc.set_cur_state(self.v_desired_filter.x, self.output_a_target)
      # TOP: upstream's model predicted lead trajectory (#39445) in chill too. A lead that pulls away no longer gets
      # extrapolated as accelerating forever, which ended stop-and-go catch-ups with a hard brake. Its radar fallback
      # starts earlier for TOP's closer follow distances, see LEAD_FALLBACK_RANGE
      self.mpc.update(sm['modelV2'], sm['radarState'], personality=personality,
                      dynamic_follow=self.dynamic_follow, pitch_rad=pitch_rad)
    else:
      self.mpc.set_cur_state(v_ego, sm['carState'].aEgo)
      self.mpc.update(None, sm['radarState'], personality=personality,
                      dynamic_follow=self.dynamic_follow, pitch_rad=pitch_rad)

    self.v_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.v_solution)
    self.a_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.a_solution)
    self.j_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC[:-1], self.mpc.j_solution)

    # TODO counter is only needed because radar is glitchy, remove once radar is gone
    self.fcw = self.mpc.crash_cnt > 2 and not sm['carState'].standstill
    if self.fcw:
      cloudlog.info("FCW triggered")

    # Save starting point for next iteration
    a_prev = self.output_a_target

    action_t =  self.CP.longitudinalActuatorDelay + DT_MDL
    output_a_target_mpc = get_accel_from_plan(self.v_desired_trajectory, self.a_desired_trajectory, CONTROL_N_T_IDX,
                                              action_t=action_t)
    output_should_stop_mpc = should_stop(v_ego, output_a_target_mpc)
    # upstream's gentle curve slowdown (#39307) rides on the e2e target, so it only acts in Experimental mode;
    # chill keeps the cruise law's turn limit (and TOP's SCC) for curves
    if experimental_mode:
      curve_offset = self.curve_speed.update(sm['modelV2'], sm['vehicleParameters'].roll)
    else:
      self.curve_speed.reset()
      curve_offset = 0.0
    output_a_target_e2e = sm['modelV2'].action.desiredAcceleration + curve_offset
    output_should_stop_e2e = sm['modelV2'].action.shouldStop

    # TOP: accel personality limits (eco/normal/sport), else the Toyota cruise table
    personality_enabled = self.accel_controller.is_personality_enabled()
    if personality_enabled:
      max_accel_cruise = self.accel_controller._get_max_accel_for_speed(v_ego)
      min_accel_cruise = self.accel_controller._get_min_accel_for_speed(v_ego)
    else:
      max_accel_cruise = get_max_accel_toyota(v_ego) if self.CP.brand == "toyota" else None
      min_accel_cruise = A_CRUISE_MIN
    if a_target_top is not None:
      # the SCC/SLA controller's own decel, through upstream's jerk-limited cruise law
      min_accel_cruise = min(min_accel_cruise, max(a_target_top, A_TOP_TARGET_MIN))
    if sm['controlsState'].forceDecel:
      # upstream (#39574): an unresponsive driver (soft disable) keeps full braking, past any of the limits above
      min_accel_cruise = min(min_accel_cruise, a_cruise_min)
    # upstream (#39589): the cruise accel follows the predicted speed, in chill too (TOP); the limits keep v_ego
    self.a_cruise = get_cruise_accel(experimental_mode, v_cruise, v_ego,
                                     self.a_cruise, steer_angle_without_offset, self.CP, self.dt,
                                     accel_coast, self.allow_throttle, max_accel_cruise, min_accel_cruise,
                                     a_target_prev=prev_output_a_target, v_pred=self.v_desired_filter.x)
    cruise_should_stop = should_stop(v_ego, self.a_cruise)

    candidates = [(output_a_target_mpc, self.mpc.source, output_should_stop_mpc),
                  (self.a_cruise, LongitudinalPlanSource.cruise, cruise_should_stop)]
    if experimental_mode:
      # upstream's per-personality accel boost (#39248) on the model's accel
      output_a_target_e2e = self.accel_boost.update(sm, output_a_target_e2e, curve_offset)
      candidates.append((output_a_target_e2e, LongitudinalPlanSource.e2e, output_should_stop_e2e))
    else:
      self.accel_boost.reset()

    output_a_target, self.mpc.source, _ = min(candidates, key=lambda c: c[0])
    self.output_should_stop = any(should_stop for _, _, should_stop in candidates)
    self.output_a_target = np.clip(output_a_target, ACCEL_MIN, max_accel_cruise if personality_enabled else ACCEL_MAX)

    self.v_desired_filter.x = self.v_desired_filter.x + self.dt * (self.output_a_target + a_prev) / 2.0

  def publish(self, sm, pm):
    plan_send = messaging.new_message('longitudinalPlan')

    plan_send.valid = sm.all_checks()

    longitudinalPlan = plan_send.longitudinalPlan
    longitudinalPlan.modelMonoTime = sm.logMonoTime['modelV2']
    longitudinalPlan.processingDelay = (plan_send.logMonoTime - sm.logMonoTime['modelV2']) / 1e9
    longitudinalPlan.solverExecutionTime = self.mpc.solve_time

    longitudinalPlan.speeds = self.v_desired_trajectory.tolist()
    longitudinalPlan.accels = self.a_desired_trajectory.tolist()
    longitudinalPlan.jerks = self.j_desired_trajectory.tolist()

    longitudinalPlan.hasLead = sm['radarState'].leadOne.present or sm['radarState'].leadTwo.present
    longitudinalPlan.longitudinalPlanSource = self.mpc.source
    longitudinalPlan.fcw = self.fcw

    longitudinalPlan.aTarget = float(self.output_a_target)
    longitudinalPlan.shouldStop = bool(self.output_should_stop)
    longitudinalPlan.allowBrake = True
    longitudinalPlan.allowThrottle = bool(self.allow_throttle)

    pm.send('longitudinalPlan', plan_send)
    self.publish_longitudinal_plan_top(sm, pm)
