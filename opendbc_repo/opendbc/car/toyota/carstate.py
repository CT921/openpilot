import copy
import math

from opendbc.can import CANDefine, CANParser
from opendbc.car import Bus, DT_CTRL, create_button_events, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.common.filter_simple import FirstOrderFilter
from opendbc.car.interfaces import CarStateBase
from opendbc.car.toyota.values import ToyotaFlags, CAR, DBC, STEER_THRESHOLD, EPS_SCALE, auto_brakehold_supported, rsa_speed_limit
from opendbc.car.toyota.top_mass import get_mass

ButtonType = structs.CarState.ButtonEvent.Type
SteerControlType = structs.CarParams.SteerControlType

# These steering fault definitions seem to be common across LKA (torque) and LTA (angle):
# - high steer rate fault: goes to 21 or 25 for 1 frame, then 9 for 2 seconds
# - lka/lta msg drop out: goes to 9 then 11 for a combined total of 2 seconds, then 3.
#     if using the other control command, goes directly to 3 after 1.5 seconds
# - initializing: LTA can report 0 as long as STEER_TORQUE_SENSOR->STEER_ANGLE_INITIALIZING is 1,
#     and is a catch-all for LKA
TEMP_STEER_FAULTS = (0, 9, 11, 21, 25)
# - lka/lta msg drop out: 3 (recoverable)
# - prolonged high driver torque: 17 (permanent)
PERM_STEER_FAULTS = (3, 17)

# AleSato's automatic brakehold doesn't hold on a downhill this steep or more (VSC1S07.ASLP, whole degrees) (CT921, 2025-06)
BRAKEHOLD_MAX_DOWNHILL = 3


class AccelPersonality:
    sport = 0
    normal = 1
    eco = 2
    stock = 3


def _fresh_signal(cp, message, signal, max_age_s):
  """TOP (from dodgypilot): a signal received within max_age_s on the parser's clock, else None."""
  timestamp = cp.ts_nanos.get(message, {}).get(signal, 0)
  age = cp._last_update_nanos - timestamp
  if timestamp <= 0 or not 0 <= age <= max_age_s * 1e9:
    return None
  value = cp.vl.get(message, {}).get(signal)
  return value if value is not None and math.isfinite(value) else None


class CarState(CarStateBase):
  def __init__(self, CP):
    super().__init__(CP)
    can_define = CANDefine(DBC[CP.carFingerprint][Bus.pt])
    self.eps_torque_scale = EPS_SCALE[CP.carFingerprint] / 100.
    self.cluster_speed_hyst_gap = CV.KPH_TO_MS / 2.
    self.cluster_min_speed = CV.KPH_TO_MS / 2.

    if CP.flags & ToyotaFlags.SECOC.value:
      self.shifter_values = can_define.dv["GEAR_PACKET_HYBRID"]["GEAR"]
    else:
      self.shifter_values = can_define.dv["GEAR_PACKET"]["GEAR"]

    # On cars with cp.vl["STEER_TORQUE_SENSOR"]["STEER_ANGLE"]
    # the signal is zeroed to where the steering angle is at start.
    # Need to apply an offset as soon as the steering angle measurements are both received
    self.accurate_steer_angle_seen = False
    self.angle_offset = FirstOrderFilter(None, 60.0, DT_CTRL, initialized=False)

    self.lkas_button = 0
    self.distance_button = 0

    self.pcm_follow_distance = 0

    self.acc_type = 1
    self.lkas_hud = {}
    self.gvc = 0.0
    self.mass = get_mass(CP.carFingerprint)  # TOP: CarParams.mass is gone upstream
    # TOP: TSS-P tune, PCM_CRUISE NEUTRAL_FORCE as an acceleration. Valid only for a fresh sample (dodgypilot)
    self.pcm_accel_net = 0.0
    self.pcm_accel_net_valid = False
    self.secoc_synchronization = None

    # zss
    if self.CP.flags & ToyotaFlags.ZSS.value:
      from opendbc.car.toyota.zss import ZSS
      self.zss = ZSS(CP.flags)
    else:
      self.zss = None

    # bsm
    self.toyota_bsm = self.CP.flags & ToyotaFlags.BSM.value
    self.left_blindspot = False
    self.left_blindspot_d1 = 0
    self.left_blindspot_d2 = 0
    self.left_blindspot_counter = 0

    self.right_blindspot = False
    self.right_blindspot_d1 = 0
    self.right_blindspot_d2 = 0
    self.right_blindspot_counter = 0

    self.frame = 0

    # Toyota drive mode link
    self.signals_checked = False
    self.sport_signal_seen = False
    self.eco_signal_seen = False
    self.accel_profile = None
    self.prev_accel_profile = None
    self.toyota_drive_mode = self.CP.flags & ToyotaFlags.DRIVE_MODE.value

    # AleSato's automatic brakehold
    self.AutomaticBrakeHold = self.CP.flags & ToyotaFlags.AUTO_BRAKE_HOLD.value
    self.time_to_brakehold = 100 * 1   # 1 seconds stopped to activate
    self.GearShifter = structs.CarState.GearShifter # avoid Rear and Park gears
    self.stock_aeb = {}
    self.brakehold_condition_satisfied = False
    self.brakehold_condition_counter = 0
    self.brakehold_slope_counter = 0  # TOP: stopped as the hold needs, on a downhill too steep for it
    self.brakehold_engaged = False  # TOP: held in this stop: the slope reading doesn't end it
    self.reset_brakehold = False
    self.prev_brakePressed = True
    self.slope_angle = 0.0

  def update(self, can_parsers) -> structs.CarState:
    cp = can_parsers[Bus.pt]
    cp_cam = can_parsers[Bus.cam]

    ret = structs.CarState()
    cp_acc = cp_cam if (self.CP.flags & ToyotaFlags.TSS2) and not (self.CP.flags & ToyotaFlags.RADAR_ACC) else cp

    if not self.CP.flags & ToyotaFlags.SECOC.value:
      self.gvc = cp.vl["VSC1S07"]["GVC"]
    if not (self.CP.flags & ToyotaFlags.SECOC.value):
      force = _fresh_signal(cp, "PCM_CRUISE", "NEUTRAL_FORCE", 0.25)
      self.pcm_accel_net_valid = force is not None and cp.can_valid
      self.pcm_accel_net = force / self.mass if self.pcm_accel_net_valid else 0.0

    ret.doorOpen = any([cp.vl["BODY_CONTROL_STATE"]["DOOR_OPEN_FL"], cp.vl["BODY_CONTROL_STATE"]["DOOR_OPEN_FR"],
                        cp.vl["BODY_CONTROL_STATE"]["DOOR_OPEN_RL"], cp.vl["BODY_CONTROL_STATE"]["DOOR_OPEN_RR"]])
    ret.seatbeltUnlatched = cp.vl["BODY_CONTROL_STATE"]["SEATBELT_DRIVER_UNLATCHED"] != 0
    ret.parkingBrake = cp.vl["BODY_CONTROL_STATE"]["PARKING_BRAKE"] == 1

    ret.brakePressed = cp.vl["BRAKE_MODULE"]["BRAKE_PRESSED"] != 0
    #ret.brakeHoldActive = cp.vl["ESP_CONTROL"]["BRAKE_HOLD_ACTIVE"] == 1

    if self.CP.flags & ToyotaFlags.SECOC.value:
      self.secoc_synchronization = copy.copy(cp.vl["SECOC_SYNCHRONIZATION"])
      ret.gasPressed = cp.vl["GAS_PEDAL"]["GAS_PEDAL_USER"] > 0
      can_gear = int(cp.vl["GEAR_PACKET_HYBRID"]["GEAR"])
    else:
      ret.gasPressed = cp.vl["PCM_CRUISE"]["GAS_RELEASED"] == 0
      can_gear = int(cp.vl["GEAR_PACKET"]["GEAR"])
      if not self.CP.enableDsu and not self.CP.flags & ToyotaFlags.DISABLE_RADAR.value:
        ret.stockAeb = bool(cp_acc.vl["PRE_COLLISION"]["PRECOLLISION_ACTIVE"] and cp_acc.vl["PRE_COLLISION"]["FORCE"] < -1e-5)

    if self.toyota_drive_mode:
      # Determine sport signal based on car model
      sport_signal = 'SPORT_ON_2' if self.CP.carFingerprint in (CAR.TOYOTA_RAV4_TSS2, CAR.LEXUS_ES_TSS2, CAR.TOYOTA_HIGHLANDER_TSS2) else 'SPORT_ON'

      # Check signals once
      if not self.signals_checked:
        self.signals_checked = True

        # Try to detect sport mode signal, handle missing signal with a fallback
        try:
          sport_mode = cp.vl["GEAR_PACKET"][sport_signal]
          self.sport_signal_seen = True
        except KeyError:
          sport_mode = 0
          self.sport_signal_seen = False

        # Try to detect eco mode signal, handle missing signal with a fallback
        try:
          eco_mode = cp.vl["GEAR_PACKET"]['ECON_ON']
          self.eco_signal_seen = True
        except KeyError:
          eco_mode = 0
          self.eco_signal_seen = False
      else:
        # Always re-check the signals to account for mode changes
        sport_mode = cp.vl["GEAR_PACKET"][sport_signal] if self.sport_signal_seen else 0
        eco_mode = cp.vl["GEAR_PACKET"]['ECON_ON'] if self.eco_signal_seen else 0

      # Set acceleration profile based on detected modes, with sport mode having higher priority
      if sport_mode == 1:
        self.accel_profile = AccelPersonality.sport
      elif eco_mode == 1:
        self.accel_profile = AccelPersonality.eco
      else:
        self.accel_profile = AccelPersonality.normal

      self.out_top.accelProfile = self.accel_profile

    wheel_speeds = [cp.vl["WHEEL_SPEEDS"][f"WHEEL_SPEED_{whl}"] for whl in ("FL", "FR", "RL", "RR")]
    self.parse_wheel_speeds(ret, *wheel_speeds)

    if self.CP.carFingerprint == CAR.TOYOTA_PRIUS_V:
      ret.vEgoCluster = ret.vEgo * 1.08987654321
    else:
      ret.vEgoCluster = ret.vEgo * 1.015  # minimum of all the cars

    # moving if any wheel turns, either way, like the safety
    ret.standstill = all(abs(speed) < 1e-3 for speed in wheel_speeds)

    ret.vehicleSensorsInvalid = any(cp.vl["WHEEL_SPEEDS"][f"WHEEL_SPEED_{whl}_FAULT"]
                                    for whl in ("FL", "FR", "RL", "RR"))

    ret.steeringAngleDeg = cp.vl["STEER_ANGLE_SENSOR"]["STEER_ANGLE"] + cp.vl["STEER_ANGLE_SENSOR"]["STEER_FRACTION"]
    ret.steeringRateDeg = cp.vl["STEER_ANGLE_SENSOR"]["STEER_RATE"]
    torque_sensor_angle_deg = cp.vl["STEER_TORQUE_SENSOR"]["STEER_ANGLE"]

    if self.zss is not None:
      self.zss.set_values(can_parsers[Bus.zss])
      if self.CP.flags & ToyotaFlags.UNSUPPORTED_DSU:
        main_on = cp.vl["DSU_CRUISE"]["MAIN_ON"] != 0
      else:
        main_on = cp.vl["PCM_CRUISE_2"]["MAIN_ON"] != 0
      ret.steeringAngleDeg = self.zss.get_steering_angle_deg(main_on, cp.vl["PCM_CRUISE"]["CRUISE_ACTIVE"], ret.steeringAngleDeg)

    # On some cars, the angle measurement is non-zero while initializing
    if abs(torque_sensor_angle_deg) > 1e-3 and not bool(cp.vl["STEER_TORQUE_SENSOR"]["STEER_ANGLE_INITIALIZING"]):
      self.accurate_steer_angle_seen = True

    if self.accurate_steer_angle_seen:
      # Offset seems to be invalid for large steering angles and high angle rates
      if abs(ret.steeringAngleDeg) < 90 and abs(ret.steeringRateDeg) < 100 and cp.can_valid:
        self.angle_offset.update(torque_sensor_angle_deg - ret.steeringAngleDeg)

      if self.angle_offset.initialized:
        ret.steeringAngleOffsetDeg = self.angle_offset.x
        ret.steeringAngleDeg = torque_sensor_angle_deg - self.angle_offset.x

    ret.gearShifter = self.parse_gear_shifter(self.shifter_values.get(can_gear, None))
    ret.leftBlinker = cp.vl["BLINKERS_STATE"]["TURN_SIGNALS"] == 1
    ret.rightBlinker = cp.vl["BLINKERS_STATE"]["TURN_SIGNALS"] == 2

    ret.steeringTorque = cp.vl["STEER_TORQUE_SENSOR"]["STEER_TORQUE_DRIVER"]
    ret.steeringTorqueEps = cp.vl["STEER_TORQUE_SENSOR"]["STEER_TORQUE_EPS"] * self.eps_torque_scale
    # we could use the override bit from dbc, but it's triggered at too high torque values
    ret.steeringPressed = abs(ret.steeringTorque) > STEER_THRESHOLD

    # brake lights
    ret.brakeLights = bool(cp.vl["ESP_CONTROL"]['BRAKE_LIGHTS_ACC'] or cp.vl["BRAKE_MODULE"]["BRAKE_PRESSED"] != 0)

    # Check EPS LKA/LTA fault status
    ret.steerFaultTemporary = cp.vl["EPS_STATUS"]["LKA_STATE"] in TEMP_STEER_FAULTS
    ret.steerFaultPermanent = cp.vl["EPS_STATUS"]["LKA_STATE"] in PERM_STEER_FAULTS

    if self.CP.steerControlType == SteerControlType.angle:
      ret.steerFaultTemporary = ret.steerFaultTemporary or cp.vl["EPS_STATUS"]["LTA_STATE"] in TEMP_STEER_FAULTS
      ret.steerFaultPermanent = ret.steerFaultPermanent or cp.vl["EPS_STATUS"]["LTA_STATE"] in PERM_STEER_FAULTS

      # Lane Tracing Assist control is unavailable (EPS_STATUS->LTA_STATE=0) until
      # the more accurate angle sensor signal is initialized
      if not self.accurate_steer_angle_seen:
        ret.vehicleSensorsInvalid = True

    if self.CP.flags & ToyotaFlags.UNSUPPORTED_DSU:
      # TODO: find the bit likely in DSU_CRUISE that describes an ACC fault. one may also exist in CLUTCH
      ret.cruiseState.available = cp.vl["DSU_CRUISE"]["MAIN_ON"] != 0
      ret.cruiseState.speed = cp.vl["DSU_CRUISE"]["SET_SPEED"] * CV.KPH_TO_MS
      cluster_set_speed = cp.vl["PCM_CRUISE_ALT"]["UI_SET_SPEED"]
    else:
      ret.accFaulted = cp.vl["PCM_CRUISE_2"]["ACC_FAULTED"] != 0
      ret.carFaultedNonCritical = cp.vl["PCM_CRUISE_SM"]["TEMP_ACC_FAULTED"] != 0
      ret.cruiseState.available = cp.vl["PCM_CRUISE_2"]["MAIN_ON"] != 0
      ret.cruiseState.speed = cp.vl["PCM_CRUISE_2"]["SET_SPEED"] * CV.KPH_TO_MS
      cluster_set_speed = cp.vl["PCM_CRUISE_SM"]["UI_SET_SPEED"]

    # UI_SET_SPEED is always non-zero when main is on, hide until first enable
    is_metric = cp.vl["BODY_CONTROL_STATE_2"]["UNITS"] in (1, 2)
    # TOP: the speed limit sign the camera recognized, for the speed limit's car source (0 on cars without RSA)
    self.out_top.speedLimit = rsa_speed_limit(cp_cam.vl["RSA1"]["TSGN1"], cp_cam.vl["RSA1"]["SPDVAL1"], is_metric)
    if ret.cruiseState.speed != 0:
      conversion_factor = CV.KPH_TO_MS if is_metric else CV.MPH_TO_MS
      ret.cruiseState.speedCluster = cluster_set_speed * conversion_factor

    if self.CP.flags & ToyotaFlags.TSS2 and not self.CP.flags & ToyotaFlags.DISABLE_RADAR.value:
      if not (self.CP.flags & ToyotaFlags.SMART_DSU.value):
        self.acc_type = cp_acc.vl["ACC_CONTROL"]["ACC_TYPE"]
      ret.stockFcw = bool(cp_acc.vl["PCS_HUD"]["FCW"])

    # some TSS2 cars have low speed lockout permanently set, so ignore on those cars
    # these cars are identified by an ACC_TYPE value of 2.
    # TODO: it is possible to avoid the lockout and gain stop and go if you
    # send your own ACC_CONTROL msg on startup with ACC_TYPE set to 1
    if (not (self.CP.flags & ToyotaFlags.TSS2) and not (self.CP.flags & ToyotaFlags.UNSUPPORTED_DSU)) or \
       (self.CP.flags & ToyotaFlags.TSS2 and self.acc_type == 1):
      if self.CP.openpilotLongitudinalControl:
        ret.accFaulted = ret.accFaulted or cp.vl["PCM_CRUISE_2"]["LOW_SPEED_LOCKOUT"] == 2

    self.pcm_acc_status = cp.vl["PCM_CRUISE"]["CRUISE_STATE"]
    if not (self.CP.flags & ToyotaFlags.NO_STOP_TIMER and not self.CP.flags & ToyotaFlags.TSS2):
      # ignore standstill state in certain vehicles, since pcm allows to restart with just an acceleration request
      ret.cruiseState.standstill = self.pcm_acc_status == 7
    ret.cruiseState.enabled = bool(cp.vl["PCM_CRUISE"]["CRUISE_ACTIVE"])
    ret.cruiseState.nonAdaptive = self.pcm_acc_status in (1, 2, 3, 4, 5, 6)

    ret.genericToggle = bool(cp.vl["LIGHT_STALK"]["AUTO_HIGH_BEAM"])
    ret.espDisabled = cp.vl["ESP_CONTROL"]["TC_DISABLED"] != 0

    if self.CP.flags & ToyotaFlags.HAS_BSM:
      ret.leftBlindspot = (cp.vl["BSM"]["L_ADJACENT"] == 1) or (cp.vl["BSM"]["L_APPROACHING"] == 1)
      ret.rightBlindspot = (cp.vl["BSM"]["R_ADJACENT"] == 1) or (cp.vl["BSM"]["R_APPROACHING"] == 1)

    if self.CP.carFingerprint != CAR.TOYOTA_PRIUS_V:
      self.lkas_hud = copy.copy(cp_cam.vl["LKAS_HUD"])

    if not (self.CP.flags & ToyotaFlags.UNSUPPORTED_DSU):
      self.pcm_follow_distance = cp.vl["PCM_CRUISE_2"]["PCM_FOLLOW_DISTANCE"]

    buttonEvents = []
    if self.CP.flags & ToyotaFlags.TSS2 or (self.CP.flags & ToyotaFlags.SMART_DSU and not self.CP.flags & ToyotaFlags.RADAR_FILTER):
      if self.CP.carFingerprint != CAR.TOYOTA_PRIUS_V:
        # lkas button is wired to the camera
        prev_lkas_button = self.lkas_button
        self.lkas_button = cp_cam.vl["LKAS_HUD"]["LDA_ON_MESSAGE"]

      # Cycles between 1 and 2 when pressing the button, then rests back at 0 after ~3s
      if self.lkas_button != 0 and self.lkas_button != prev_lkas_button:
        buttonEvents.extend(create_button_events(1, 0, {1: ButtonType.lkas}) +
                            create_button_events(0, 1, {1: ButtonType.lkas}))

      if not (self.CP.flags & (ToyotaFlags.RADAR_ACC | ToyotaFlags.SECOC)):
        # distance button is wired to the ACC module (camera or radar)
        prev_distance_button = self.distance_button
        if self.CP.flags & ToyotaFlags.TSS2:
          self.distance_button = cp_acc.vl["ACC_CONTROL"]["DISTANCE"]
        else:
          self.distance_button = cp.vl["SDSU"]["FD_BUTTON"]

        buttonEvents += create_button_events(self.distance_button, prev_distance_button, {1: ButtonType.gapAdjustCruise})

    ret.buttonEvents = buttonEvents

    # Automatic BrakeHold
    if self.AutomaticBrakeHold and auto_brakehold_supported(self.CP.flags):
      self.stock_aeb = copy.copy(cp_cam.vl["PRE_COLLISION_2"])
      self.brakehold_condition_satisfied = ret.standstill and ret.cruiseState.available and not ret.gasPressed and not \
                                           ret.cruiseState.enabled and (ret.gearShifter not in (self.GearShifter.reverse,
                                           self.GearShifter.park))
      self.slope_angle = cp.vl["VSC1S07"]["ASLP"] # filtered pitch estimate from the car, negative is a downward slope
      self.update_brakehold()
      self.prev_brakePressed = ret.brakePressed

    # DP: Enable blindspot debug mode once (@arne182)
    # let's keep all the commented out code for easy debug purpose for future.
    if self.toyota_bsm and self.frame > 199:
      distance_1 = cp.vl["DEBUG"].get('BLINDSPOTD1')
      distance_2 = cp.vl["DEBUG"].get('BLINDSPOTD2')
      side = cp.vl["DEBUG"].get('BLINDSPOTSIDE')

      if distance_1 is not None and distance_2 is not None and side is not None:
        if side == 65: # Left blind spot
          if distance_1 != self.left_blindspot_d1:
            self.left_blindspot_d1 = distance_1
            self.left_blindspot_counter = 100
          if distance_2 != self.left_blindspot_d2:
            self.left_blindspot_d2 = distance_2
            self.left_blindspot_counter = 100
          if self.left_blindspot_d1 > 10 or self.left_blindspot_d2 > 10:
            self.left_blindspot = True
        elif side == 66: # Right blind spot
          if distance_1 != self.right_blindspot_d1:
            self.right_blindspot_d1 = distance_1
            self.right_blindspot_counter = 100
          if distance_2 != self.right_blindspot_d2:
            self.right_blindspot_d2 = distance_2
            self.right_blindspot_counter = 100
          if self.right_blindspot_d1 > 10 or self.right_blindspot_d2 > 10:
            self.right_blindspot = True

        if self.left_blindspot_counter > 0:
          self.left_blindspot_counter -= 1
        else:
          self.left_blindspot = False
          self.left_blindspot_d1 = 0
          self.left_blindspot_d2 = 0

        if self.right_blindspot_counter > 0:
          self.right_blindspot_counter -= 1
        else:
          self.right_blindspot = False
          self.right_blindspot_d1 = 0
          self.right_blindspot_d2 = 0

        ret.leftBlindspot = self.left_blindspot
        ret.rightBlindspot = self.right_blindspot

    self.frame += 1
    return ret

  def update_brakehold(self) -> None:
    """AleSato's automatic brakehold, from brakehold_condition_satisfied and slope_angle: held (brakeholdGovernor) after
    time_to_brakehold stopped, not on a downhill of BRAKEHOLD_MAX_DOWNHILL or more (CT921, 2025-06). TOP: there, stopped as
    long, brakeholdSlopeBlocked instead: openpilot tells the driver the brakes aren't held (car_events)

    TOP: once held, the slope reading doesn't end it in that stop, only what ends the stop does (moving, gas, cruise
    engaged, reverse or park, ACC main off). ASLP is filtered and keeps moving after the car stops (a downhill stop read
    -5, -6, -7, -6, -5 deg in its first 4 s), and one reading past the limit let go of a car the driver's foot had left"""
    slope_ok = self.slope_angle > -BRAKEHOLD_MAX_DOWNHILL or self.brakehold_engaged
    if self.brakehold_condition_satisfied and slope_ok:
      if self.brakehold_condition_counter > self.time_to_brakehold and not self.reset_brakehold:
        self.out_top.brakeholdGovernor = True
      else:
        self.out_top.brakeholdGovernor = False

      self.brakehold_condition_counter += 1
    else:
      self.out_top.brakeholdGovernor = False
      self.reset_brakehold = False
      self.brakehold_condition_counter = 0
    self.brakehold_engaged = self.brakehold_condition_satisfied and (self.brakehold_engaged or self.out_top.brakeholdGovernor)

    # counted as brakehold_condition_counter: told when it would have held; not while it holds
    if self.brakehold_condition_satisfied and not slope_ok:
      self.out_top.brakeholdSlopeBlocked = self.brakehold_slope_counter > self.time_to_brakehold
      self.brakehold_slope_counter += 1
    else:
      self.out_top.brakeholdSlopeBlocked = False
      self.brakehold_slope_counter = 0

  @staticmethod
  def get_can_parsers(CP):
    pt_messages = [
      ("BLINKERS_STATE", float('nan')),
    ]

    parsers = {
      Bus.pt: CANParser(DBC[CP.carFingerprint][Bus.pt], pt_messages, 0),
      # TOP: Road Sign Assist, only on some cars: never required (nan)
      Bus.cam: CANParser(DBC[CP.carFingerprint][Bus.pt], [("RSA1", float('nan'))], 2),
    }

    if CP.flags & ToyotaFlags.ZSS:
      parsers[Bus.zss] = CANParser("toyota_zss", [("SECONDARY_STEER_ANGLE", 0)], 0)

    return parsers
