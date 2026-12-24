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
from openpilot.selfdrive.car.cruise import V_CRUISE_MAX
from openpilot.common.swaglog import cloudlog
from openpilot.common.params import Params
from openpilot.top.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlannerTOP, set_speed_kph
from openpilot.top.selfdrive.controls.lib.pitch_offset import top_pitch
from openpilot.top.selfdrive.controls.lib.sng_lead import SngLead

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
# TOP: sng_e2e's green light exit at a standstill: the model's path past GREEN_LIGHT_DISTANCE_THRESHOLD this long, with no
# lead nearer than GREEN_EXIT_LEAD_MIN_D, the radar's or the model's (prob over GREEN_EXIT_MODEL_LEAD_PROB). One farther
# is ACC's to follow (it stops behind it): 00000046--34, stopped 21-24 m behind a car the model saw (0.8), the path went
# 1.7 -> 47-52 m at the green, plan 0.8-1.6 m/s at 2 s for 4 s, its accel at most +0.08; detect_traffic_light's green
# (no radar lead short of the path) never came, and the driver pressed the gas 4.1 s after it
GREEN_EXIT_FRAMES = 10  # 0.5 s
GREEN_EXIT_MODEL_LEAD_PROB = 0.5
GREEN_EXIT_LEAD_MIN_D = 15.0  # m
# TOP: a lead that stopped in front of us after the standstill began (sng_lead.py: adopted, a scooter in the waiting box)
# driving off takes ACC only after a red light this standstill, once the model's path is past where it reads a red
# light (RED_LIGHT_DISTANCE_THRESHOLD; the lead in the path keeps it short of the green's 35 m) this long
ADOPTED_GREEN_FRAMES = 6  # 0.3 s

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
    # TOP: sng_e2e turns ExperimentalMode on at a standstill (behind a lead, or at a red light) and off once the car has
    # driven off (0.5 s out of standstill), or, at the standstill, once the lead in front of us drives off (sng_lead.py:
    # the one we stopped behind, or one that stopped in front of us since; radar-followed, a scooter riding in isn't it),
    # or at a green light with nothing ahead (GREEN_EXIT_FRAMES): the model decides when to go otherwise, the drive
    # after it is in ACC whoever had turned it on. It shows, everything that goes by experimental mode takes it.
    # Until 12/17 any lead over 5 m and 3 km/h, or a green light (the model's path), or the red light no longer detected
    # turned it off at the standstill: a scooter riding up to the waiting box ahead was a lead driving off (or put the
    # red light out), and ACC drove up behind it at the red light. d983eb69 then left it to the model, which held behind
    # leads crawling off in jams, and at green lights: standing still its accel stays under should_stop's 0.1
    # (00000042--27: the path 46-55 m for 1.4 s at the green, its accel at most +0.07, until the driver pressed the gas).
    # So the green exit is back, not the red light going out: green 0.5 s (TOP01130: 0.15 s), nothing within
    # GREEN_EXIT_LEAD_MIN_D by radar or the model (a lead farther is ACC's to follow). A lead that stopped in front
    # after us driving off counts only from a red light gone green (ADOPTED_GREEN_FRAMES): a scooter riding on to the
    # waiting box on our red isn't the light changing.
    # 12/12 kept it in the planner and never touched the param: one left on stayed on, and
    # the whole drive was in experimental mode (00000019--86382eabe2, the param on from the start). SngExperimental
    # marks it as sng's: one left on (plannerd restarted, or the power went with it on) goes back off here.
    # sng_experimental plans with experimental mode while it's on, also for the frames before selfdrived reads the param
    self.sng_e2e = self.params.get_bool("sng_e2e")
    self.sng_experimental = False
    if self.params.get_bool("SngExperimental"):
      self.params.put_bool("ExperimentalMode", False)
      self.params.put_bool("SngExperimental", False)
    if self.sng_e2e:
      self.standstill_prev = False
      self.standstill_current = False
      self.standstill_transit_counter = 0
      self.STANDSTILL_TRANSIT_FRAMES = 10
      self.experimental_mode_active_by_standstill = False
      self.experimental_mode_active_by_traffic_light = False
      self.sng_lead = SngLead()
      self.green_exit_frames = 0
      self.red_seen = False  # a red light detected this standstill
      self.path_go_frames = 0  # the model's path past RED_LIGHT_DISTANCE_THRESHOLD, in a row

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

  def _set_sng_experimental(self, on: bool) -> None:
    """TOP: sng_e2e's experimental mode, the ExperimentalMode param with it (see __init__)"""
    self.sng_experimental = on
    if on:
      self.params.put_bool("SngExperimental", True)
      self.params.put_bool("ExperimentalMode", True)
    else:
      self.params.put_bool("ExperimentalMode", False)
      self.params.put_bool("SngExperimental", False)

  def _leave_sng_standstill(self) -> None:
    """TOP: sng_e2e back to ACC at the standstill (the lead in front driving off, or a green light): for the rest of it"""
    self._set_sng_experimental(False)
    self.experimental_mode_active_by_standstill = False
    self.experimental_mode_active_by_traffic_light = False
    self.sng_lead.stop()

  def update(self, sm):
    # standstill e2e
    v_ego = sm['carState'].vEgo
    red_light_detected = self.detect_traffic_light(sm, v_ego) if self.sng_e2e else False

    if self.sng_e2e:
      self.standstill_current = sm['carState'].standstill

      lead_one = sm['radarState'].leadOne
      has_lead = lead_one.present

      if self.standstill_current != self.standstill_prev:
        self.standstill_transit_counter = self.STANDSTILL_TRANSIT_FRAMES
        self.red_seen = False
        print(f"Standstill state change: {self.standstill_prev} -> {self.standstill_current}")
      self.red_seen = self.red_seen or (self.standstill_current and red_light_detected)
      self.path_go_frames = self.path_go_frames + 1 if self.model_length > RED_LIGHT_DISTANCE_THRESHOLD else 0

      if self.standstill_transit_counter > 0:
        self.standstill_transit_counter -= 1

        if self.standstill_transit_counter == 0:
          if self.standstill_current:
            should_enable_experimental = False

            if has_lead:
              should_enable_experimental = True
              self.experimental_mode_active_by_standstill = True
              self.experimental_mode_active_by_traffic_light = False
              self.sng_lead.start(lead_one.dRel)
              print("Entering standstill with lead vehicle: sng experimental mode")
            elif red_light_detected:
              should_enable_experimental = True
              self.experimental_mode_active_by_standstill = False
              self.experimental_mode_active_by_traffic_light = True
              self.sng_lead.watch()  # nothing ahead yet: a lead that stops in front of us gets followed
              print("Entering standstill at red light: sng experimental mode")

            if should_enable_experimental:
              self._set_sng_experimental(True)
          else:
            if self.experimental_mode_active_by_standstill or self.experimental_mode_active_by_traffic_light:
              self._set_sng_experimental(False)
              self.experimental_mode_active_by_standstill = False
              self.experimental_mode_active_by_traffic_light = False
              print("Leaving standstill: leaving sng experimental mode")
            self.sng_lead.stop()

      # TOP: at the standstill, the lead in front of us driving off (sng_lead.py): ACC follows it. Or a green light with
      # no lead within GREEN_EXIT_LEAD_MIN_D: ACC drives off (and follows one farther)
      model_leads = sm['modelV2'].leadsV3
      lead_near = any(lead.present and lead.dRel < GREEN_EXIT_LEAD_MIN_D for lead in (lead_one, sm['radarState'].leadTwo)) or \
                  (len(model_leads) > 0 and len(model_leads[0].x) > 0 and model_leads[0].prob > GREEN_EXIT_MODEL_LEAD_PROB and
                   model_leads[0].x[0] < GREEN_EXIT_LEAD_MIN_D)
      green = self.standstill_current and not sm['carState'].gasPressed and \
              self.model_length > GREEN_LIGHT_DISTANCE_THRESHOLD and not lead_near
      self.green_exit_frames = self.green_exit_frames + 1 if green else 0
      sng_standstill = self.sng_experimental and self.standstill_current and \
                       (self.experimental_mode_active_by_standstill or self.experimental_mode_active_by_traffic_light)
      lead_off = sng_standstill and self.sng_lead.driving_off(has_lead, lead_one.dRel, lead_one.vLead)
      if lead_off and self.sng_lead.adopted and not (self.red_seen and self.path_go_frames >= ADOPTED_GREEN_FRAMES):
        lead_off = False  # one that stopped in front of us: only after the red light went green
      if lead_off:
        print(f"Lead driving off: {lead_one.dRel:.1f}m, {lead_one.vLead * 3.6:.1f}km/h, adopted {self.sng_lead.adopted}, " +
              f"path {self.model_length:.1f}m, leaving sng experimental mode")
        sng_standstill = False
        self._leave_sng_standstill()
      if sng_standstill and self.green_exit_frames >= GREEN_EXIT_FRAMES:
        print(f"Green light, no lead within {GREEN_EXIT_LEAD_MIN_D:.0f}m: path {self.model_length:.1f}m, leaving sng experimental mode")
        self._leave_sng_standstill()

      self.standstill_prev = self.standstill_current

    if len(sm['carControl'].orientationNED) == 3:
      accel_coast = get_coast_accel(sm['carControl'].orientationNED[1])
      pitch_rad = sm['carControl'].orientationNED[1]
    else:
      accel_coast = ACCEL_MAX
      pitch_rad = 0.0
    # TOP: the MPC's downhill follow/stop adds read controlsd's pitch without upstream locationd's offset
    # (top/selfdrive/controls/lib/pitch_offset.py); upstream's coast accel keeps the calibrated one
    pitch_rad = top_pitch(sm, pitch_rad)

    v_ego = sm['carState'].vEgo
    personality = sm['selfdriveState'].personality
    experimental_mode = sm['selfdriveState'].experimentalMode or self.sng_experimental
    # TOP (B-28): a set speed that isn't one is uninitialized, as upstream takes an unset one (255): unknown (-1, a car
    # without it on CAN) aimed the cruise law at -0.28 m/s, braking toward a stop; NaN made a_cruise and its jerk limits
    # NaN until a disengagement, and SCC/SLA never led (LongitudinalPlannerTOP)
    v_cruise_set_kph = set_speed_kph(sm['carState'].vCruise)
    v_cruise_kph = V_CRUISE_MAX if v_cruise_set_kph is None else v_cruise_set_kph
    v_cruise = v_cruise_kph * CV.KPH_TO_MS
    a_cruise_min = A_CRUISE_MIN
    if sm['controlsState'].forceDecel:
      v_cruise = 0.0
      a_cruise_min = A_FORCE_DECEL_MIN

    long_control_off = sm['controlsState'].longControlState == LongCtrlState.off

    # Reset current state when not engaged, or user is controlling the speed
    reset_state = long_control_off if self.CP.openpilotLongitudinalControl else not sm['selfdriveState'].enabled
    # PCM cruise speed may be updated a few cycles later, check if initialized
    v_cruise_initialized = v_cruise_set_kph is not None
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
    a_target_top = self.a_target_floor  # TOP (B-02, B-03): every active SCC/SLA controller's braking, not the leader's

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
      # the active SCC/SLA controllers' own decel, through upstream's jerk-limited cruise law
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
    self.publish_longitudinal_plan_top(sm, pm, self.mpc)
