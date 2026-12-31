#!/usr/bin/env python3
import math
import time
from numbers import Number

from openpilot.cereal import log
from opendbc.car.structs import car
import openpilot.cereal.messaging as messaging
from openpilot.common.constants import CV
from openpilot.common.params import Params
from openpilot.common.realtime import config_realtime_process, DT_CTRL, Priority, Ratekeeper
from openpilot.common.swaglog import cloudlog

from opendbc.car import structs
from opendbc.car.car_helpers import interfaces
from opendbc.car.vehicle_model import VehicleModel
from openpilot.selfdrive.controls.lib.drive_helpers import clip_curvature
from openpilot.selfdrive.controls.lib.lane_centering import LaneCentering
from openpilot.selfdrive.controls.lib.latcontrol import LatControl
from openpilot.selfdrive.controls.lib.latcontrol_pid import LatControlPID
from openpilot.selfdrive.controls.lib.latcontrol_angle import LatControlAngle, STEER_ANGLE_SATURATION_THRESHOLD
from openpilot.selfdrive.controls.lib.latcontrol_curvature import LatControlCurvature
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.selfdrive.controls.lib.longcontrol import LongControl
from openpilot.selfdrive.modeld.modeld import LAT_SMOOTH_SECONDS
from openpilot.selfdrive.locationd.helpers import PoseCalibrator, Pose
from openpilot.top.selfdrive.car.car_params_top import get_car_params_top
from openpilot.top.selfdrive.controls.lib.alka import alka_enabled, alka_steers
from openpilot.top.selfdrive.controls.lib.not_finite_log import NotFiniteLog
from openpilot.top.selfdrive.controls.lib.pitch_offset import PitchOffset, learn_now

State = log.SelfdriveState.OpenpilotState
LaneChangeState = log.LaneChangeState
LaneChangeDirection = log.LaneChangeDirection

ACTUATOR_FIELDS = tuple(car.CarControl.Actuators.schema.fields.keys())



def maneuver_plan_active(sm) -> bool:
  """The lateral maneuver tool's plan (openpilot/tools/lateral_maneuvers) steers, from a tool still sending. TOP: valid
  alone was its last message's, which stays: once it had run, its last curvature steered the car after it stopped"""
  return bool(sm.valid['lateralManeuverPlan'] and sm.alive['lateralManeuverPlan'])

class Controls:
  def __init__(self) -> None:
    self.params = Params()
    cloudlog.info("controlsd is waiting for CarParams")
    self.CP = messaging.log_from_bytes(self.params.get("CarParams", block=True), car.CarParams)
    cloudlog.info("controlsd got CarParams")

    # card writes CarParamsTOP before CarParams. Without the NNFF flag the interface
    # never enables its NN model (has_lateral_torque_nn), so LatControlTorque can't use it
    self.CP_TOP = get_car_params_top(self.params)
    top_params = structs.TopFlags.NNFF if self.CP_TOP.twilsoncoNNFF else 0
    self.CI = interfaces[self.CP.carFingerprint](self.CP, top_params)

    # TOP: locationd_llk (GPS aided) for the pitch offset, optional (no GPS, not running): out of the checks
    self.sm = messaging.SubMaster(['lateralDelay', 'vehicleParameters', 'lateralTorqueParameters', 'modelV2', 'selfdriveState',
                                   'extrinsicsCalibration', 'deviceMotion', 'longitudinalPlan', 'lateralManeuverPlan', 'carState', 'carOutput',
                                   'driverMonitoringState', 'onroadEvents', 'driverAssistance', 'radarState', 'liveLocationKalman'],
                                  ignore_alive=['liveLocationKalman'], ignore_avg_freq=['liveLocationKalman'], ignore_valid=['liveLocationKalman'],
                                  poll='selfdriveState')
    self.pm = messaging.PubMaster(['carControl', 'controlsState', 'topControlsState'])

    self.steer_limited_by_safety = False
    self.curvature = 0.0
    self.desired_curvature = 0.0

    self.pose_calibrator = PoseCalibrator()
    self.calibrated_pose: Pose | None = None
    self.pitch_offset = PitchOffset(self.params, self.CP.carFingerprint)  # TOP: the pitch TOP's downhill features read

    self.LoC = LongControl(self.CP, self.CP_TOP)
    self.VM = VehicleModel(self.CP)
    self.not_finite_log = NotFiniteLog()  # TOP (B-01)
    self.LaC: LatControl
    if self.CP.steerControlType == car.CarParams.SteerControlType.angle:
      self.LaC = LatControlAngle(self.CP, self.CI, DT_CTRL)
    elif self.CP.steerControlType == car.CarParams.SteerControlType.curvature:
      self.LaC = LatControlCurvature(self.CP, self.CI, DT_CTRL)
    elif self.CP.lateralTuning.which() == 'pid':
      self.LaC = LatControlPID(self.CP, self.CI, DT_CTRL)
    elif self.CP.lateralTuning.which() == 'torque':
      self.LaC = LatControlTorque(self.CP, self.CI, DT_CTRL)

    # TOP: ALKA, as card set it from dp_atl on the cars alka.py offers it on, and not on a passive car (B-11)
    self.alka = alka_enabled(self.CP)
    self.alka_active = False

    # TOP: steer the model's plan part of the way back to the lane centre (read once per drive)
    self.lane_centering_enabled = self.params.get_bool("LaneCentering")
    self.lane_centering = LaneCentering()

  def update(self):
    self.sm.update(15)
    if self.sm.updated["extrinsicsCalibration"]:
      self.pose_calibrator.feed_extrinsics_calibration(self.sm['extrinsicsCalibration'])
    if self.sm.updated["deviceMotion"]:
      device_motion = Pose.from_device_motion(self.sm['deviceMotion'])
      self.calibrated_pose = self.pose_calibrator.build_calibrated_pose(device_motion)
    if self.calibrated_pose is not None and learn_now(self.sm, self.pose_calibrator.calib_valid):
      self.pitch_offset.learn(float(self.calibrated_pose.orientation.xyz[1]), self.sm['liveLocationKalman'], time.monotonic())

  def state_control(self):
    CS = self.sm['carState']

    # Update VehicleModel
    lp = self.sm['vehicleParameters']
    x = max(lp.stiffnessFactor, 0.1)
    sr = max(lp.steerRatio, 0.1)
    self.VM.update_params(x, sr)

    steer_angle_without_offset = math.radians(CS.steeringAngleDeg - lp.angleOffsetDeg)
    self.curvature = -self.VM.calc_curvature(steer_angle_without_offset, CS.vEgo, lp.roll)

    # Update Torque Params
    if isinstance(self.LaC, LatControlTorque):
      torque_params = self.sm['lateralTorqueParameters']
      # TOP (F-22): beyond useParams only while the NN path drives (LatControlTorque.takes_torqued_values)
      if self.sm.all_checks(['lateralTorqueParameters']) and self.LaC.takes_torqued_values(torque_params.useParams):
        self.LaC.update_torque_parameters(torque_params.latAccelFactorFiltered, torque_params.latAccelOffsetFiltered,
                                           torque_params.frictionCoefficientFiltered)

      if self.sm.all_checks(['lateralDelay']):
        self.LaC.update_lateral_lag(self.sm['lateralDelay'].lateralDelay)
    long_plan = self.sm['longitudinalPlan']
    model_v2 = self.sm['modelV2']

    CC = car.CarControl.new_message()
    CC.enabled = self.sm['selfdriveState'].enabled

    # Check which actuators can be enabled
    standstill = abs(CS.vEgo) <= max(self.CP.minSteerSpeed, 0.3) or CS.standstill
    self.alka_active = alka_steers(self.alka, CS, self.sm, standstill)
    lat_active = self.sm['selfdriveState'].active or self.alka_active
    CC.latActive = lat_active and not CS.steerFaultTemporary and not CS.steerFaultPermanent and \
                   (not standstill or self.CP.steerAtStandstill)
    CC.longActive = CC.enabled and not any(e.overrideLongitudinal for e in self.sm['onroadEvents']) and self.CP.openpilotLongitudinalControl

    actuators = CC.actuators
    actuators.longControlState = self.LoC.long_control_state

    # Enable blinkers while lane changing
    if model_v2.meta.laneChangeState != LaneChangeState.off:
      CC.leftBlinker = model_v2.meta.laneChangeDirection == LaneChangeDirection.left
      CC.rightBlinker = model_v2.meta.laneChangeDirection == LaneChangeDirection.right

    if not CC.latActive:
      self.LaC.reset()
    if not CC.longActive:
      self.LoC.reset()

    # accel PID loop
    pid_accel_limits = self.CI.get_pid_accel_limits(self.CP, CS.vEgo, CS.vCruise * CV.KPH_TO_MS)
    radar_lead = self.sm['radarState'].leadOne
    # all_checks (alive + freq + valid), not just valid: a dead radard would otherwise
    # leave the last lead frozen-but-"valid" forever
    has_lead = bool(radar_lead.present) and self.sm.all_checks(['radarState'])
    # TOP: Smooth Stops' downhill thresholds read the pitch without upstream locationd's offset
    pitch = self.pitch_offset.corrected(float(self.calibrated_pose.orientation.xyz[1])) if self.calibrated_pose is not None else 0.0
    actuators.accel = float(self.LoC.update(CC.longActive, CS, long_plan.aTarget, long_plan.shouldStop, pid_accel_limits,
                                            radar_lead.dRel, has_lead, max(float(radar_lead.vLeadK), 0.0), pitch))

    # Steering PID loop and lateral MPC
    # Reset desired curvature to current to avoid violating the limits on engage
    maneuver = maneuver_plan_active(self.sm)
    if maneuver:
      new_desired_curvature = self.sm['lateralManeuverPlan'].desiredCurvature if CC.latActive else self.curvature
    else:
      new_desired_curvature = model_v2.action.desiredCurvature if CC.latActive else self.curvature
    lat_delay = self.sm["lateralDelay"].lateralDelay + LAT_SMOOTH_SECONDS
    if maneuver:
      # TOP: not on top of the lateral maneuver tool's plan, which it measures the car's answer to. Gone at once, not faded over
      # a second: the plan goes on from the desired curvature before it, with the correction in it
      self.lane_centering.reset()
    lane_centering = 0.0
    if self.lane_centering_enabled:  # off, it was worked out for topControlsState only, and always 0
      lane_centering = self.lane_centering.update(CC.latActive and not maneuver, model_v2, self.sm.updated['modelV2'],
                                                  CS.vEgo, CS.steeringPressed, self.curvature, model_v2.action.desiredCurvature, lat_delay)
    # TOP (B-01): one NaN or inf curvature from a picked model or the maneuver plan, or in the lane centering correction,
    # kept the desired curvature and the controller's integral NaN for the rest of the drive (clip_curvature's limits
    # come from the previous curvature, the integral from the previous error): the torque was 0 from then on while
    # latActive said openpilot steers. Unusable input is no request this frame; a NaN still in them starts them over
    measured_curvature = self.curvature if math.isfinite(self.curvature) else 0.0
    if not math.isfinite(lane_centering):
      self.not_finite_log.report("lane centering correction", lane_centering)
      self.lane_centering.reset()
      lane_centering = 0.0
    if not math.isfinite(new_desired_curvature):
      self.not_finite_log.report("desired curvature", new_desired_curvature)
      new_desired_curvature = measured_curvature
    if not math.isfinite(self.desired_curvature):
      self.desired_curvature = measured_curvature
    if CC.latActive:
      new_desired_curvature += lane_centering
    if isinstance(self.LaC, LatControlTorque):
      # NNFF also reads the model's planned lateral accels: shift them by the same amount
      self.LaC.plan_lat_accel_offset = lane_centering * CS.vEgo ** 2 if CC.latActive else 0.0
    self.desired_curvature, curvature_limited = clip_curvature(CS.vEgo, self.desired_curvature, new_desired_curvature, lp.roll)

    actuators.curvature = self.desired_curvature
    steer, lateral_output, lac_log = self.LaC.update(CC.latActive, CS, self.VM, lp,
                                                     self.steer_limited_by_safety, self.desired_curvature,
                                                     self.calibrated_pose, curvature_limited, lat_delay,
                                                     model_data=self.sm['modelV2'])
    if not (math.isfinite(steer) and math.isfinite(lateral_output)):
      self.LaC.reset_integrals()  # TOP (B-01): see above; the actuator check below sends 0 this frame
    actuators.torque = float(steer)
    if self.CP.steerControlType == car.CarParams.SteerControlType.curvature:
      actuators.curvature = float(lateral_output)
    else:
      actuators.steeringAngleDeg = float(lateral_output)
    # Ensure no NaNs/Infs
    for p in ACTUATOR_FIELDS:
      attr = getattr(actuators, p)
      if not isinstance(attr, Number):
        continue

      if not math.isfinite(attr):
        cloudlog.error(f"actuators.{p} not finite {actuators.to_dict()}")
        setattr(actuators, p, 0.0)

    return CC, lac_log

  def publish(self, CC, lac_log):
    CS = self.sm['carState']

    # Orientation and angle rates can be useful for carcontroller
    # Only calibrated (car) frame is relevant for the carcontroller
    CC.currentCurvature = self.curvature
    if self.calibrated_pose is not None:
      CC.orientationNED = self.calibrated_pose.orientation.xyz.tolist()
      CC.angularVelocity = self.calibrated_pose.angular_velocity.xyz.tolist()

    CC.cruiseControl.override = CC.enabled and not CC.longActive and self.CP.openpilotLongitudinalControl
    CC.cruiseControl.cancel = CS.cruiseState.enabled and (not CC.enabled or not self.CP.pcmCruise)
    CC.cruiseControl.resume = CC.enabled and CS.cruiseState.standstill and not self.sm['longitudinalPlan'].shouldStop

    hudControl = CC.hudControl
    hudControl.setSpeed = float(CS.vCruiseCluster * CV.KPH_TO_MS)
    hudControl.speedVisible = CC.enabled
    hudControl.lanesVisible = CC.enabled
    hudControl.leadVisible = self.sm['longitudinalPlan'].hasLead
    hudControl.leadDistanceBars = self.sm['selfdriveState'].personality.raw + 1
    hudControl.visualAlert = self.sm['selfdriveState'].alertHudVisual

    hudControl.rightLaneVisible = True
    hudControl.leftLaneVisible = True
    if self.sm.valid['driverAssistance']:
      hudControl.leftLaneDepart = self.sm['driverAssistance'].leftLaneDeparture
      hudControl.rightLaneDepart = self.sm['driverAssistance'].rightLaneDeparture

    # TOP: also while ALKA steers alone, the lateral controller reads it
    if self.sm['selfdriveState'].active or self.alka_active:
      CO = self.sm['carOutput']
      if self.CP.steerControlType == car.CarParams.SteerControlType.angle:
        self.steer_limited_by_safety = abs(CC.actuators.steeringAngleDeg - CO.actuatorsOutput.steeringAngleDeg) > \
                                              STEER_ANGLE_SATURATION_THRESHOLD
      else:
        self.steer_limited_by_safety = abs(CC.actuators.torque - CO.actuatorsOutput.torque) > 1e-2

    # TODO: both controlsState and carControl valids should be set by
    #       sm.all_checks(), but this creates a circular dependency

    # topControlsState
    dat = messaging.new_message('topControlsState')
    dat.valid = True
    ncs = dat.topControlsState
    ncs.alkaActive = self.alka_active
    ncs.laneCenteringCurvature = float(self.lane_centering.curvature)
    ncs.laneCenteringOffset = float(self.lane_centering.offset)
    ncs.laneCenteringWeight = float(self.lane_centering.weight)
    ncs.laneCenteringHeld = self.lane_centering.held
    ncs.laneCenteringRecovery = float(self.lane_centering.recovery)
    ncs.laneCenteringEdge = float(self.lane_centering.edge)
    ncs.laneCenteringAround = float(self.lane_centering.kept)
    if self.calibrated_pose is not None:  # before the first deviceMotion: 0.0, as carControl.orientationNED's
      ncs.pitch = float(self.pitch_offset.corrected(float(self.calibrated_pose.orientation.xyz[1])))
    ncs.pitchOffset = float(self.pitch_offset.offset)
    self.pm.send('topControlsState', dat)

    # controlsState
    dat = messaging.new_message('controlsState')
    dat.valid = CS.canValid
    cs = dat.controlsState

    cs.curvature = self.curvature
    cs.longitudinalPlanMonoTime = self.sm.logMonoTime['longitudinalPlan']
    cs.lateralPlanMonoTime = self.sm.logMonoTime['modelV2']
    cs.desiredCurvature = self.desired_curvature
    cs.longControlState = self.LoC.long_control_state
    cs.upAccelCmd = float(self.LoC.pid.p)
    cs.uiAccelCmd = float(self.LoC.pid.i)
    cs.ufAccelCmd = float(self.LoC.pid.f)
    cs.forceDecel = bool(self.sm['driverMonitoringState'].noResponseForceDecel or
                         (self.sm['selfdriveState'].state == State.softDisabling))

    # trigger the car's stock driver monitoring escalation
    CC.driverMonitoringEscalation = cs.forceDecel

    lat_tuning = self.CP.lateralTuning.which()
    if self.CP.steerControlType == car.CarParams.SteerControlType.angle:
      cs.lateralControlState.angleState = lac_log
    elif self.CP.steerControlType == car.CarParams.SteerControlType.curvature:
      cs.lateralControlState.curvatureState = lac_log
    elif lat_tuning == 'pid':
      cs.lateralControlState.pidState = lac_log
    elif lat_tuning == 'torque':
      cs.lateralControlState.torqueState = lac_log

    self.pm.send('controlsState', dat)

    # carControl
    cc_send = messaging.new_message('carControl')
    cc_send.valid = CS.canValid
    cc_send.carControl = CC
    self.pm.send('carControl', cc_send)

  def run(self):
    rk = Ratekeeper(100, print_delay_threshold=None)
    while True:
      self.update()
      CC, lac_log = self.state_control()
      self.publish(CC, lac_log)
      rk.monitor_time()


def main():
  config_realtime_process(4, Priority.CTRL_HIGH)
  controls = Controls()
  controls.run()


if __name__ == "__main__":
  main()
