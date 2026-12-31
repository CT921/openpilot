from opendbc.car import Bus, structs, get_safety_config, uds
from opendbc.car.toyota.carstate import CarState
from opendbc.car.toyota.carcontroller import CarController
from opendbc.car.toyota.radar_interface import RadarInterface
from opendbc.car.toyota.values import Ecu, CAR, DBC, ToyotaFlags, CarControllerParams, MIN_ACC_SPEED, \
                                                  EPS_SCALE, ToyotaSafetyFlags
from opendbc.car.disable_ecu import disable_ecu
from opendbc.car.interfaces import CarInterfaceBase

SteerControlType = structs.CarParams.SteerControlType


def dsu_on_bus(fingerprint) -> bool:
  """TOP: the DSU's ACC_CONTROL on the powertrain bus while fingerprinting, before openpilot sends any"""
  return 0x343 in fingerprint.get(0, {})


class CarInterface(CarInterfaceBase):
  CarState = CarState
  CarController = CarController
  RadarInterface = RadarInterface

  DRIVABLE_GEARS = (structs.CarState.GearShifter.sport,)

  @staticmethod
  def get_pid_accel_limits(CP, current_speed, cruise_speed):
    return CarControllerParams(CP).ACCEL_MIN, CarControllerParams(CP).ACCEL_MAX

  @staticmethod
  def _get_params(ret: structs.CarParams, candidate, fingerprint, car_fw, alpha_long, is_release, top_params, docs) -> structs.CarParams:
    ret.brand = "toyota"
    ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.toyota)]
    ret.safetyConfigs[0].safetyParam = EPS_SCALE[candidate]

    # BRAKE_MODULE is on a different address for these cars
    if DBC[candidate][Bus.pt] == "toyota_new_mc_pt_generated":
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.ALT_BRAKE.value

    if ret.flags & ToyotaFlags.SECOC.value:
      ret.secOcRequired = True
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.SECOC.value
      ret.dashcamOnly = is_release

    if ret.flags & ToyotaFlags.ANGLE_CONTROL:
      ret.steerControlType = SteerControlType.angle
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.LTA.value

      # LTA control can be more delayed and winds up more often
      ret.steerActuatorDelay = 0.18
      ret.steerLimitTimer = 0.8
    else:
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

      ret.steerActuatorDelay = 0.12  # Default delay, Prius has larger delay
      ret.steerLimitTimer = 0.4

    stop_and_go = bool(ret.flags & ToyotaFlags.TSS2)

    # In TSS2 cars, the camera does long control
    found_ecus = [fw.ecu for fw in car_fw]
    # TOP: also on the bus, not only in the firmware answers: a DSU that missed the query (or a stale cache) would
    # still send ACC_CONTROL, and openpilot's on top of it is two longitudinal controllers
    ret.enableDsu = len(found_ecus) > 0 and Ecu.dsu not in found_ecus and not (ret.flags & (ToyotaFlags.NO_DSU | ToyotaFlags.UNSUPPORTED_DSU)) \
                    and not dsu_on_bus(fingerprint)

    if Ecu.hybrid in found_ecus:
      ret.flags |= ToyotaFlags.HYBRID.value

    if 0x23 in fingerprint[0]:
      print("----------------------------------------------")
      print("dragonpilot: ZSS detected!")
      print("----------------------------------------------")
      ret.flags |= ToyotaFlags.ZSS.value

    if candidate == CAR.TOYOTA_PRIUS:
      stop_and_go = True
      # Only give steer angle deadzone to for bad angle sensor prius
      for fw in car_fw:
        if fw.ecu == "eps" and not fw.fwVersion == b'8965B47060\x00\x00\x00\x00\x00\x00':
          if ret.flags & ToyotaFlags.ZSS.value:
            CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)
          else:
            ret.steerActuatorDelay = 0.25
            CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning, steering_angle_deadzone_deg=0.2)
        # 2021+ TSS2 steering rack swapped into a TSS-P car, not supported
        if fw.ecu == "eps" and fw.fwVersion == b'8965B47070\x00\x00\x00\x00\x00\x00':
          ret.dashcamOnly = True

    elif candidate in (CAR.LEXUS_RX, CAR.LEXUS_RX_TSS2):
      stop_and_go = True
      ret.wheelSpeedFactor = 1.035

    elif candidate in (CAR.TOYOTA_AVALON, CAR.TOYOTA_AVALON_2019, CAR.TOYOTA_AVALON_TSS2):
      # starting from 2019, all Avalon variants have stop and go
      # https://engage.toyota.com/static/images/toyota_safety_sense/TSS_Applicability_Chart.pdf
      stop_and_go = candidate != CAR.TOYOTA_AVALON

    elif candidate in (CAR.TOYOTA_CHR, CAR.TOYOTA_CAMRY, CAR.TOYOTA_SIENNA, CAR.LEXUS_CTH, CAR.LEXUS_LS, CAR.LEXUS_NX):
      # TODO: Some of these platforms are not advertised to have full range ACC, do they really all have sng?
      stop_and_go = True

    # TODO: these models can do stop and go, but unclear if it requires sDSU or unplugging DSU.
    #  For now, don't list stop and go functionality in the docs
    if ret.flags & ToyotaFlags.SNG_WITHOUT_DSU:
      stop_and_go = stop_and_go or (ret.enableDsu and not docs)

    ret.centerToFront = ret.wheelbase * 0.44

    # TODO: Some TSS-P platforms have BSM, but are flipped based on region or driving direction.
    # Detect flipped signals and enable for C-HR and others
    if 0x3F6 in fingerprint[0] and ret.flags & ToyotaFlags.TSS2:
      ret.flags |= ToyotaFlags.HAS_BSM.value

    ret.radarUnavailable = Bus.radar not in DBC[candidate]

    # since we don't yet parse radar on TSS2 radar-based ACC cars, gate longitudinal behind alpha toggle
    if ret.flags & ToyotaFlags.RADAR_ACC:
      ret.alphaLongitudinalAvailable = True

      if alpha_long:
        ret.flags |= ToyotaFlags.DISABLE_RADAR.value

      # RADAR_ACC = CHR TSS2 / RAV4 TSS2
      # NO_DSU = CAMRY / CHR
      if 0x2FF in fingerprint[0] or 0x2AA in fingerprint[0]:
        print("----------------------------------------------")
        print("dragonpilot: RADAR_FILTER detected!")
        print("----------------------------------------------")
        ret.alphaLongitudinalAvailable = False
        ret.flags |= ToyotaFlags.RADAR_FILTER.value | ToyotaFlags.DISABLE_RADAR.value

    sdsu_active = False
    if not (ret.flags & (ToyotaFlags.RADAR_ACC | ToyotaFlags.NO_DSU)) and 0x2FF in fingerprint[0]:
      print("----------------------------------------------")
      print("dragonpilot: SDSU detected!")
      print("----------------------------------------------")

      ret.enableDsu = False
      sdsu_active = True
      stop_and_go = True

      ret.flags |= ToyotaFlags.SMART_DSU.value
      ret.alphaLongitudinalAvailable = False
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.SDSU.value

    # openpilot longitudinal enabled by default:
    #  - non-(TSS2 radar ACC cars) w/ smartDSU installed
    #  - cars w/ DSU disconnected
    #  - TSS2 cars with camera sending ACC_CONTROL where we can block it
    # openpilot longitudinal behind alpha long toggle:
    #  - TSS2 radar ACC cars w/ smartDSU installed
    #  - TSS2 radar ACC cars w/o smartDSU installed (disables radar)
    #  - TSS-P DSU-less cars w/ CAN filter installed (no radar parser yet)

    ret.openpilotLongitudinalControl = ret.enableDsu or \
      (bool(ret.flags & ToyotaFlags.TSS2) and not (ret.flags & ToyotaFlags.RADAR_ACC)) or \
      bool(ret.flags & ToyotaFlags.DISABLE_RADAR.value) or \
      sdsu_active

    if top_params & structs.TopFlags.ToyotaStockLong:
      ret.openpilotLongitudinalControl = False
      ret.alphaLongitudinalAvailable = False

    ret.autoResumeSng = ret.openpilotLongitudinalControl and bool(ret.flags & ToyotaFlags.NO_STOP_TIMER)

    if not ret.openpilotLongitudinalControl:
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.STOCK_LONGITUDINAL.value

    if ret.flags & ToyotaFlags.UNSUPPORTED_DSU:
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.UNSUPPORTED_DSU_CAR.value

    # min speed to enable ACC. if car can do stop and go, then set enabling speed
    # to a negative value, so it won't matter.
    ret.minEnableSpeed = -1. if stop_and_go else MIN_ACC_SPEED

    # TOP: stopping/starting values moved to CarParamsTOP (see _get_params_top)
    # TOP: TSS-P tune + sDSU keeps LongControl's ki at 0 (upstream default, and what 0.11.1 effectively ran).
    # kiV [1.6, 1.2] wound up while the PCM lagged big plan changes (Prius v rlogs: -1.2 then +1.0 m/s^2 of integral
    # around a hard brake -> deeper brake, then a surge to 1.5 m/s^2 against a 0.7 plan). Launch strength comes from
    # the TSS-P launch feedforward in carcontroller instead.

    if ret.flags & ToyotaFlags.TSS2:
      ret.flags |= ToyotaFlags.RAISED_ACCEL_LIMIT.value

      if top_params & structs.TopFlags.ToyotaTSSPTune:
        ret.longitudinalTuning.kiBP = [0., 10.]
        ret.longitudinalTuning.kiV = [1.4, 1.2]

    # Hybrids have much quicker longitudinal actuator response
    if ret.flags & ToyotaFlags.HYBRID.value:
      ret.longitudinalActuatorDelay = 0.05

    if top_params & structs.TopFlags.ToyotaTSSPTune:
      ret.flags |= ToyotaFlags.TSSP_TUNE.value

    if top_params & structs.TopFlags.ToyotaAutoLock:
      ret.flags |= ToyotaFlags.AUTO_LOCK.value

    if top_params & structs.TopFlags.ToyotaAutoUnlock:
      ret.flags |= ToyotaFlags.AUTO_UNLOCK.value

    if top_params & structs.TopFlags.ToyotaReverseAccChange:
      ret.flags |= ToyotaFlags.REVERSE_ACC_CHANGE.value

    if top_params & structs.TopFlags.ToyotaTSSPSNG:
      ret.flags |= ToyotaFlags.TSSP_SNG.value

    if top_params & structs.TopFlags.ToyotaBSM and not ret.flags & ToyotaFlags.SECOC:
      ret.flags |= ToyotaFlags.BSM.value
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.ENHANCED_BSM.value

    if top_params & structs.TopFlags.ToyotaAutoBrakeHold:
      ret.flags |= ToyotaFlags.AUTO_BRAKE_HOLD.value

    if top_params & structs.TopFlags.ToyotaExperimentalMode:
      ret.flags |= ToyotaFlags.EXPERIMENTAL_MODE.value

    if top_params & structs.TopFlags.ToyotaDriveMode:
      ret.flags |= ToyotaFlags.DRIVE_MODE.value

    return ret

  @staticmethod
  def _get_params_top(ret: structs.CarParamsTOP, CP: structs.CarParams, top_params: int) -> None:
    # TOP: Toyota stopping/starting tune. Upstream dropped these from CarParams in 0.11.2 (per-car stopping
    # tunes removed from openpilot's longcontrol), so they live in TOP's own CarParamsTOP now.
    if (top_params & structs.TopFlags.ToyotaTSSPTune) and (CP.flags & ToyotaFlags.SMART_DSU):
      ret.stoppingDecelRate = 0.25  # reach stopping target smoothly

    if CP.flags & ToyotaFlags.TSS2:
      ret.vEgoStopping = 0.25
      ret.vEgoStarting = 0.01
      if top_params & structs.TopFlags.ToyotaTSSPTune:
        ret.stoppingDecelRate = 0.15  # reach stopping target smoothly
      else:
        ret.stoppingDecelRate = 0.03  # reach stopping target smoothly
      if CP.carFingerprint == CAR.TOYOTA_RAV4_TSS2:
        ret.stoppingDecelRate = 0.3  # optimal on rav4

  @staticmethod
  def init(CP, can_recv, can_send, communication_control=None):
    # disable radar if alpha longitudinal toggled on radar-ACC car
    if not CP.flags & ToyotaFlags.RADAR_FILTER.value and CP.flags & ToyotaFlags.DISABLE_RADAR.value:
      if communication_control is None:
        communication_control = bytes([uds.SERVICE_TYPE.COMMUNICATION_CONTROL, uds.CONTROL_TYPE.ENABLE_RX_DISABLE_TX, uds.MESSAGE_TYPE.NORMAL])
      disable_ecu(can_recv, can_send, bus=0, addr=0x750, sub_addr=0xf, com_cont_req=communication_control)

  @staticmethod
  def deinit(CP, can_recv, can_send):
    # re-enable radar if alpha longitudinal toggled on radar-ACC car
    communication_control = bytes([uds.SERVICE_TYPE.COMMUNICATION_CONTROL, uds.CONTROL_TYPE.ENABLE_RX_ENABLE_TX, uds.MESSAGE_TYPE.NORMAL])
    CarInterface.init(CP, can_recv, can_send, communication_control)
