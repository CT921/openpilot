"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import math
from typing import Protocol

from openpilot.cereal import messaging, custom
from opendbc.car import structs
from openpilot.common.constants import CV
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_MAX, V_CRUISE_UNSET
from openpilot.top.selfdrive.controls.lib.accel_personality.accel_controller import AccelController
from openpilot.top.selfdrive.controls.lib.curve_speed.learner import CurveSpeedLearner
from openpilot.top.selfdrive.controls.lib.smart_cruise_control.smart_cruise_control import SmartCruiseControl
from openpilot.top.selfdrive.controls.lib.speed_limit.helpers import DashRatio
from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_assist import SpeedLimitAssist
from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_resolver import SpeedLimitResolver
from openpilot.selfdrive.selfdrived.events import Events

LongitudinalPlanSource = custom.LongitudinalPlanTOP.LongitudinalPlanSource


def set_speed_kph(v_cruise_kph: float) -> float | None:
  """TOP (B-23, B-28): carState's set speed (vCruise, vCruiseCluster) capped at V_CRUISE_MAX, None when it isn't one:
  unset (255), unknown (-1, a car without it on CAN), NaN or inf"""
  if math.isfinite(v_cruise_kph) and 0. <= v_cruise_kph < V_CRUISE_UNSET:
    return min(v_cruise_kph, V_CRUISE_MAX)
  return None


class CloseFollowTerms(Protocol):
  """the long MPC's close-follow terms the TOP plan logs (long_mpc.py)"""
  lead_ease: float
  close_relief: float
  lead_danger_factor: float


class LongitudinalPlannerTOP:
  def __init__(self, CP: structs.CarParams):
    self.events = Events()
    self.accel_controller = AccelController(CP.brand)
    self.curve_learner = CurveSpeedLearner()  # TOP: learned turn speeds, V-TSC's and M-TSC's
    self.scc = SmartCruiseControl(self.curve_learner.comfort)
    self.resolver = SpeedLimitResolver()
    self.sla = SpeedLimitAssist(CP)
    self.dash_ratio = DashRatio()  # TOP: a limit is a speed on the dash
    self.source = LongitudinalPlanSource.cruise
    self._long_enabled_prev = False

    self.output_v_target = 0.
    self.output_a_target = 0.
    self.a_target_floor: float | None = None  # TOP (B-02, B-03): see _decel_floor

  def update_targets(self, sm: messaging.SubMaster, v_ego: float, a_ego: float, v_cruise: float) -> tuple[float, float]:
    self.events.clear()

    if hasattr(sm, 'updated') and sm.updated['carStateTOP']:
      self.accel_controller.update(sm['carStateTOP'])
    else:
      self.accel_controller.update()

    return self._update_targets(sm, v_ego, a_ego, v_cruise)

  def _update_targets(self, sm: messaging.SubMaster, v_ego: float, a_ego: float, v_cruise: float) -> tuple[float, float]:
    CS = sm['carState']
    # TOP (B-23): min(NaN, V_CRUISE_MAX) is NaN, and SLA's round() raised on it (on -inf too): plannerd crashed every
    # frame, SLA off too. One that isn't a set speed, as an unset one, is 0: V_CRUISE_MAX, as it was taken, confirms the
    # limits with PCM cruise (PCM_LONG_CONFIRM_SET_SPEED or over)
    v_cruise_cluster = (set_speed_kph(CS.vCruiseCluster) or 0.) * CV.KPH_TO_MS

    long_enabled = sm['carControl'].enabled
    long_override = sm['carControl'].cruiseControl.override

    # TOP (B-28): the planner hands over a set speed it checked (set_speed_kph); one that still isn't a number is unset
    if not math.isfinite(v_cruise):
      v_cruise = V_CRUISE_MAX * CV.KPH_TO_MS

    # Smart Cruise Control
    self.scc.update(sm, long_enabled, long_override, v_ego, a_ego, v_cruise)

    # Speed Limit Resolver
    if long_enabled and not self._long_enabled_prev:
      self.resolver.forget_last()  # TOP (F-06): engaging starts without a limit kept from before
    self._long_enabled_prev = long_enabled
    dash_ratio = self.dash_ratio.update(CS.vEgo, CS.vEgoCluster, DT_MDL)
    self.resolver.update(v_ego, sm, dash_ratio)

    # Speed Limit Assist
    has_speed_limit = self.resolver.speed_limit_valid or self.resolver.speed_limit_last_valid
    self.sla.update(long_enabled, long_override, v_ego, a_ego, v_cruise_cluster, self.resolver.speed_limit,
                    self.resolver.speed_limit_final_last, has_speed_limit, self.resolver.distance, self.events,
                    dt=self.resolver.dt,  # TOP (B-26): the time since the last update, its timers by it
                    dash_ratio=dash_ratio)

    targets = {
      LongitudinalPlanSource.cruise: (v_cruise, a_ego),
      LongitudinalPlanSource.sccVision: (self.scc.vision.output_v_target, self.scc.vision.output_a_target),
      LongitudinalPlanSource.sccMap: (self.scc.map.output_v_target, self.scc.map.output_a_target),
      LongitudinalPlanSource.sccNav: (self.scc.nav.output_v_target, self.scc.nav.output_a_target),  # TOP: N-TSC
      LongitudinalPlanSource.speedLimitAssist: (self.sla.output_v_target, self.sla.output_a_target),
    }

    # TOP (B-28): a v_target that isn't a number never leads. min() keeps a NaN it meets first (cruise's): SCC and SLA
    # never did, their braking lost for as long as it lasted
    finite = [source for source in targets if math.isfinite(targets[source][0])]
    self.source = min(finite, key=lambda k: targets[k][0]) if finite else LongitudinalPlanSource.cruise
    self.output_v_target, self.output_a_target = targets[self.source]
    self.a_target_floor = self._decel_floor()
    # TOP: learned turn speeds, fed back while V-TSC or M-TSC leads the plan (the driver's gas or brake then)
    turn_control = (self.source == LongitudinalPlanSource.sccVision and self.scc.vision.is_active) or \
                   (self.source == LongitudinalPlanSource.sccMap and self.scc.map.is_active)
    self.curve_learner.update(sm, bool(long_enabled and turn_control))
    return self.output_v_target, self.output_a_target

  def _decel_floor(self) -> float | None:
    """The braking the active SCC/SLA controllers ask for, the lowest; None when none is active. The planner floors its
    cruise accel at it (A_TOP_TARGET_MIN at most), whichever controller has the lowest v_target. TOP (B-03): it took
    only the leading one's, so a set speed (or a tie, cruise first) or SLA target a bit under a curve's took the curve's
    braking away: from 30 m/s to a 22 m/s curve under a 20 m/s set speed it got there at 26.2 m/s, at the stock -0.5."""
    requests = []
    if self.scc.vision.is_active:
      requests.append(float(self.scc.vision.output_a_target))
    if self.scc.map.is_active:
      requests.append(float(self.scc.map.output_a_target))
    if self.scc.nav.is_active:
      requests.append(float(self.scc.nav.output_a_target))
    if self.sla.output_a_request is not None:
      requests.append(self.sla.output_a_request)
    return min(requests) if requests else None

  def publish_longitudinal_plan_top(self, sm: messaging.SubMaster, pm: messaging.PubMaster, mpc: CloseFollowTerms | None = None) -> None:
    plan_top_send = messaging.new_message('longitudinalPlanTOP')

    plan_top_send.valid = sm.all_checks(service_list=['carState', 'controlsState'])

    longitudinalPlanTOP = plan_top_send.longitudinalPlanTOP
    longitudinalPlanTOP.longitudinalPlanSource = self.source
    longitudinalPlanTOP.vTarget = float(self.output_v_target)
    longitudinalPlanTOP.aTarget = float(self.output_a_target)
    if mpc is not None:  # TOP: an rlog shows how the MPC weighed a close lead (00000015--33's cut-in had to be rebuilt)
      longitudinalPlanTOP.leadEase = float(mpc.lead_ease)
      longitudinalPlanTOP.closeRelief = float(mpc.close_relief)
      longitudinalPlanTOP.leadDangerFactor = float(mpc.lead_danger_factor)

    # Smart Cruise Control
    smartCruiseControl = longitudinalPlanTOP.smartCruiseControl
    # Vision Control
    sccVision = smartCruiseControl.vision
    sccVision.state = self.scc.vision.state
    sccVision.vTarget = float(self.scc.vision.output_v_target)
    sccVision.aTarget = float(self.scc.vision.output_a_target)
    sccVision.currentLateralAccel = float(self.scc.vision.current_lat_acc)
    sccVision.maxPredictedLateralAccel = float(self.scc.vision.max_pred_lat_acc)
    sccVision.enabled = self.scc.vision.is_enabled
    sccVision.active = self.scc.vision.is_active
    # Map Control
    sccMap = smartCruiseControl.map
    sccMap.state = self.scc.map.state
    sccMap.vTarget = float(self.scc.map.output_v_target)
    sccMap.aTarget = float(self.scc.map.output_a_target)
    sccMap.enabled = self.scc.map.is_enabled
    sccMap.active = self.scc.map.is_active
    # TOP: N-TSC
    sccNav = smartCruiseControl.nav
    sccNav.state = self.scc.nav.state
    sccNav.vTarget = float(self.scc.nav.output_v_target)
    sccNav.aTarget = float(self.scc.nav.output_a_target)
    sccNav.enabled = self.scc.nav.is_enabled
    sccNav.active = self.scc.nav.is_active

    # Speed Limit
    speedLimit = longitudinalPlanTOP.speedLimit
    resolver = speedLimit.resolver
    resolver.speedLimit = float(self.resolver.speed_limit)
    resolver.speedLimitLast = float(self.resolver.speed_limit_last)
    resolver.speedLimitFinal = float(self.resolver.speed_limit_final)
    resolver.speedLimitFinalLast = float(self.resolver.speed_limit_final_last)
    resolver.speedLimitValid = self.resolver.speed_limit_valid
    resolver.speedLimitLastValid = self.resolver.speed_limit_last_valid
    resolver.speedLimitOffset = float(self.resolver.speed_limit_offset)
    resolver.distToSpeedLimit = float(self.resolver.distance)
    resolver.source = self.resolver.source
    assist = speedLimit.assist
    assist.state = self.sla.state
    assist.enabled = self.sla.is_enabled
    assist.active = self.sla.is_active
    assist.vTarget = float(self.sla.output_v_target)
    assist.aTarget = float(self.sla.output_a_target)

    plan_top_send.longitudinalPlanTOP.accelPersonality = self.accel_controller.personality
    pm.send('longitudinalPlanTOP', plan_top_send)
