import os
import numpy as np
import time
import tomllib
from abc import abstractmethod, ABC
from difflib import SequenceMatcher
from json import load
from enum import StrEnum
from typing import Any
from collections.abc import Callable
from functools import cache

from opendbc.car import DT_CTRL, apply_hysteresis, gen_empty_fingerprint, scale_rot_inertia_per_mass, scale_tire_stiffness_per_mass
from opendbc.car import structs
from opendbc.car.can_definitions import CanData, CanRecvCallable, CanSendCallable
from opendbc.car.common.basedir import BASEDIR
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.common.simple_kalman import KF1D, get_kalman_gain
from opendbc.car.values import PLATFORMS
from opendbc.can import CANParser

GearShifter = structs.CarState.GearShifter
ButtonType = structs.CarState.ButtonEvent.Type

V_CRUISE_MAX = 145
MAX_CTRL_SPEED = (V_CRUISE_MAX + 4) * CV.KPH_TO_MS
ACCEL_MAX = 2.0
ACCEL_MIN = -3.5

TORQUE_PARAMS_PATH = os.path.join(BASEDIR, 'torque_data/params.toml')
TORQUE_OVERRIDE_PATH = os.path.join(BASEDIR, 'torque_data/override.toml')
TORQUE_SUBSTITUTE_PATH = os.path.join(BASEDIR, 'torque_data/substitute.toml')
TORQUE_NN_MODEL_PATH = os.path.join(BASEDIR, 'torque_data/lat_models')

GEAR_SHIFTER_MAP: dict[str, structs.CarState.GearShifter] = {
  'P': GearShifter.park, 'PARK': GearShifter.park,
  'R': GearShifter.reverse, 'REVERSE': GearShifter.reverse,
  'N': GearShifter.neutral, 'NEUTRAL': GearShifter.neutral,
  'E': GearShifter.eco, 'ECO': GearShifter.eco,
  'T': GearShifter.manumatic, 'MANUAL': GearShifter.manumatic,
  'D': GearShifter.drive, 'DRIVE': GearShifter.drive,
  'S': GearShifter.sport, 'SPORT': GearShifter.sport,
  'L': GearShifter.low, 'LOW': GearShifter.low,
  'B': GearShifter.brake, 'BRAKE': GearShifter.brake,
}

TorqueFromLateralAccelCallbackType = Callable[[float, structs.CarParams.LateralTorqueTuning], float]
LateralAccelFromTorqueCallbackType = Callable[[float, structs.CarParams.LateralTorqueTuning], float]


def similarity(s1:str, s2:str) -> float:
  return SequenceMatcher(None, s1, s2).ratio()


@cache
def get_torque_params():
  with open(TORQUE_SUBSTITUTE_PATH, 'rb') as f:
    sub = tomllib.load(f)
  with open(TORQUE_PARAMS_PATH, 'rb') as f:
    params = tomllib.load(f)
  with open(TORQUE_OVERRIDE_PATH, 'rb') as f:
    override = tomllib.load(f)

  torque_params = {}
  for candidate in (sub.keys() | params.keys() | override.keys()) - {'legend'}:
    if sum([candidate in x for x in [sub, params, override]]) > 1:
      raise RuntimeError(f'{candidate} is defined twice in torque config')

    sub_candidate = sub.get(candidate, candidate)

    if sub_candidate in override:
      out = override[sub_candidate]
    elif sub_candidate in params:
      out = params[sub_candidate]
    else:
      raise NotImplementedError(f"Did not find torque params for {sub_candidate}")

    torque_params[sub_candidate] = {key: out[i] for i, key in enumerate(params['legend'])}
    if candidate in sub:
      torque_params[candidate] = torque_params[sub_candidate]

  return torque_params


class FluxModel:
  # Twilsonco's Lateral Neural Network Feedforward
  # dict used to rename activation functions whose names aren't valid python identifiers
  activation_function_names = {'σ': 'sigmoid'}

  def __init__(self, params_file, zero_bias=False):
    with open(params_file) as f:
      params = load(f)

    self.input_size = params["input_size"]
    self.output_size = params["output_size"]
    self.input_mean = np.array(params["input_mean"], dtype=np.float32).T
    self.input_std = np.array(params["input_std"], dtype=np.float32).T
    # Optional: a model trained with a measured jerk input can state that it learned the car's friction itself
    self.friction_override_setting = params.get("friction_override")
    # Optional: multiple of the car's friction the controller adds while the steering wheel is held still by static
    # friction (0 = off). For EPS that hold the wheel through a wide torque band (Prius v: 0.2-0.4 of max).
    self.stuck_friction_gain = float(params.get("stuck_friction_gain", 0.0))
    self.layers = []

    for layer_params in params["layers"]:
      W = np.array(layer_params[next(key for key in layer_params.keys() if key.endswith('_W'))], dtype=np.float32).T
      b = np.array(layer_params[next(key for key in layer_params.keys() if key.endswith('_b'))], dtype=np.float32).T
      if zero_bias:
        b = np.zeros_like(b)
      activation = layer_params["activation"]
      for k, v in self.activation_function_names.items():
        activation = activation.replace(k, v)
      self.layers.append((W, b, activation))

    self.validate_layers()
    self.check_for_friction_override()

  # Begin activation functions.
  # These are called by name using the keys in the model json file
  def sigmoid(self, x):
    x_clipped = np.clip(x, -500.0, 500.0)
    x_clipped = np.asarray(x_clipped)
    positive_mask = x_clipped >= 0
    negative_mask = ~positive_mask
    result = np.zeros_like(x_clipped, dtype=np.float32)

    if np.any(positive_mask):
      exp_neg_x = np.exp(-x_clipped[positive_mask])
      result[positive_mask] = 1.0 / (1.0 + exp_neg_x)

    if np.any(negative_mask):
      exp_x = np.exp(x_clipped[negative_mask])
      result[negative_mask] = exp_x / (1.0 + exp_x)

    return result

  def identity(self, x):
    return x
  # End activation functions

  def forward(self, x):
    for W, b, activation in self.layers:
      x = getattr(self, activation)(x.dot(W) + b)
    return x

  def evaluate(self, input_array):
    in_len = len(input_array)
    if in_len != self.input_size:
      # If the input is length 2-4, then it's a simplified evaluation.
      # In that case, need to add on zeros to fill out the input array to match the correct length.
      if 2 <= in_len:
        input_array = input_array + [0] * (self.input_size - in_len)
      else:
        raise ValueError(f"Input array length {len(input_array)} must be length 2 or greater")

    input_array = np.array(input_array, dtype=np.float32)

    # Rescale the input array using the input_mean and input_std
    input_array = (input_array - self.input_mean) / self.input_std

    output_array = self.forward(input_array)

    return float(output_array[0, 0])

  def validate_layers(self):
    for _W, _b, activation in self.layers:
      if not hasattr(self, activation):
        raise ValueError(f"Unknown activation: {activation}")

  def check_for_friction_override(self):
    # The probe below asks for 0.1 torque at 0.2 m/s^3 with no lateral accel. A model that learned a smaller friction
    # response from the car's own data would get the classic friction added on top of it, counting friction twice.
    if isinstance(self.friction_override_setting, bool):
      self.friction_override = self.friction_override_setting
      return
    try:
      y = self.evaluate([10.0, 0.0, 0.2])
      self.friction_override = (y < 0.1)
    except (OverflowError, RuntimeWarning, FloatingPointError, ValueError) as e:
      print(f"Warning: Numerical issue in NN model check: {e}")
      self.friction_override = True


def get_nn_model_path(car, eps_firmware) -> tuple[str | None, str | None, bool, float]:
  def check_nn_path(car, check_model):
    model_path = None
    max_similarity = -1.0
    try:
      files = os.listdir(TORQUE_NN_MODEL_PATH)
    except OSError:  # TOP: no lat_models: no model, not a car interface that fails to build
      return None, max_similarity
    for f in files:
      if f.endswith(".json"):
        model = f.removesuffix(".json")
        # TOP: only this car's own models, the car alone or with an EPS firmware: the closest name could be another car
        # (HYUNDAI_IONIQ_5 for HYUNDAI_IONIQ)
        if model != car and not model.startswith(f"{car} b'"):
          continue
        similarity_score = similarity(model, check_model)
        if similarity_score > max_similarity:
          max_similarity = similarity_score
          model_path = os.path.join(TORQUE_NN_MODEL_PATH, f)
    return model_path, max_similarity

  def check_candidate(car, eps_firmware):
    if len(eps_firmware) > 3:
      eps_firmware_clean = eps_firmware.replace("\\", "")
      model_path, max_similarity = check_nn_path(car, f"{car} {eps_firmware_clean}")
      if model_path is not None and max_similarity >= 0.9:
        return model_path, max_similarity

    # the car's model without a firmware
    model_path, max_similarity = check_nn_path(car, car)
    if model_path is None or max_similarity < 0.9:
      return None, 0.0
    return model_path, max_similarity

  try:
    with open(TORQUE_SUBSTITUTE_PATH, 'rb') as f:
      sub = tomllib.load(f)
  except (OSError, tomllib.TOMLDecodeError):
    sub = {}
  sub_candidate = sub.get(car, car)

  best_model = None
  best_similarity = 0.0

  candidates = [car, sub_candidate] if sub_candidate != car else [car]

  for candidate in candidates:
    model_path, similarity_score = check_candidate(candidate, eps_firmware)
    if model_path is not None and similarity_score > best_similarity:
      best_model = model_path
      best_similarity = similarity_score
  exact_match = best_similarity >= 0.99

  model_name = None
  if best_model is not None:
    model_name = os.path.splitext(os.path.basename(best_model))[0]

  return best_model, model_name, exact_match, best_similarity


def get_nn_model(car, eps_firmware) -> tuple[FluxModel | None, str | None, bool, float]:
  model_path, model_name, exact_match, similarity_score = get_nn_model_path(car, eps_firmware)
  model = None
  if model_path is not None:
    try:
      model = FluxModel(model_path)
    except Exception as e:
      print(f"Warning: Failed to load NN model from {model_path}: {e}")
      model = None

  return model, model_name, exact_match, similarity_score

# generic car and radar interfaces


class RadarInterfaceBase(ABC):
  trigger_msg: int  # last message of a radar frame, required when rcp is set

  def __init__(self, CP: structs.CarParams):
    self.CP = CP
    self.rcp: CANParser | None = None
    self.updated_messages: set[int] = set()
    self.pts: dict[int, structs.RadarData.RadarPoint] = {}
    self.track_id: int = 0
    self.frame = 0

  def update(self, can_strings: list[tuple[int, list[CanData]]]) -> structs.RadarDataT | None:
    # no radar parser: publish empty radar data at 20Hz to keep radard running
    if self.rcp is None:
      self.frame += 1
      return structs.RadarData() if self.frame % 5 == 0 else None

    # accumulate updated messages until the radar frame is complete
    self.updated_messages.update(self.rcp.update(can_strings))
    if self.trigger_msg not in self.updated_messages:
      return None

    ret = self._update(self.rcp, self.updated_messages)
    self.updated_messages.clear()
    return ret

  def _update(self, rcp: CANParser, updated_messages: set[int]) -> structs.RadarDataT | None:
    raise NotImplementedError


class CarInterfaceBase(ABC):
  CarState: type['CarStateBase']
  CarController: type['CarControllerBase']
  RadarInterface: type['RadarInterfaceBase'] = RadarInterfaceBase

  DRIVABLE_GEARS: tuple[structs.CarState.GearShifter, ...] = ()

  def __init__(self, CP: structs.CarParams, top_params: int = 0):
    self.CP = CP
    self.CP_TOP = structs.CarParamsTOP()  # set by get_car() via get_params_top()
    eps_firmware = str(next((fw.fwVersion for fw in CP.carFw if fw.ecu == "eps"), ""))
    # TOP: the NN model only with NNFF on: searching the lat_models and loading one for every car was wasted otherwise
    self.lat_torque_nn_model, self.nn_model_name, self.nn_exact_match, self.nn_similarity = None, None, False, 0.0
    self.has_lateral_torque_nn = bool(top_params & structs.TopFlags.NNFF) and self.initialize_lat_torque_nn(CP.carFingerprint, eps_firmware)

    self.frame = 0
    self.v_ego_cluster_seen = False

    self.CS: CarStateBase = self.CarState(CP)
    self.can_parsers: dict[StrEnum, CANParser] = self.CS.get_can_parsers(CP)

    dbc_names = {bus: cp.dbc_name for bus, cp in self.can_parsers.items()}
    self.CC: CarControllerBase = self.CarController(dbc_names, CP)

  def apply(self, c: structs.CarControl, now_nanos: int | None = None) -> tuple[structs.CarControl.Actuators, list[CanData]]:
    if now_nanos is None:
      now_nanos = int(time.monotonic() * 1e9)
    return self.CC.update(c, self.CS, now_nanos)

  def get_ff_nn(self, x):
    assert self.lat_torque_nn_model is not None, "get_ff_nn needs a loaded NNFF model"
    return self.lat_torque_nn_model.evaluate(x)

  def initialize_lat_torque_nn(self, car, eps_firmware):
    self.lat_torque_nn_model, self.nn_model_name, self.nn_exact_match, self.nn_similarity = get_nn_model(car, eps_firmware)

    if self.lat_torque_nn_model is not None:
      match_type = "exact" if self.nn_exact_match else "fuzzy"
      print(f"NN Model loaded: {self.nn_model_name} ({match_type} match, similarity: {self.nn_similarity:.3f})")
    else:
      print(f"No suitable NN model found for {car} (EPS: {eps_firmware})")

    return (self.lat_torque_nn_model is not None)

  @staticmethod
  def get_pid_accel_limits(CP, current_speed, cruise_speed):
    return ACCEL_MIN, ACCEL_MAX

  @classmethod
  def get_non_essential_params(cls, candidate: str) -> structs.CarParams:
    """
    Parameters essential to controlling the car may be incomplete or wrong without FW versions or fingerprints.
    """
    return cls.get_params(candidate, gen_empty_fingerprint(), list(), False, False, 0, False)

  @classmethod
  def get_params(cls, candidate: str, fingerprint: dict[int, dict[int, int]], car_fw: list[structs.CarParams.CarFw],
                 alpha_long: bool, is_release: bool, top_params: int, docs: bool) -> structs.CarParams:
    ret = CarInterfaceBase.get_std_params(candidate, top_params)

    platform = PLATFORMS[candidate]
    ret.wheelbase = platform.config.specs.wheelbase
    ret.steerRatio = platform.config.specs.steerRatio
    ret.centerToFront = ret.wheelbase * platform.config.specs.centerToFrontRatio
    ret.minEnableSpeed = platform.config.specs.minEnableSpeed
    ret.minSteerSpeed = platform.config.specs.minSteerSpeed
    ret.tireStiffnessFactor = platform.config.specs.tireStiffnessFactor
    ret.flags |= int(platform.config.flags)

    ret = cls._get_params(ret, candidate, fingerprint, car_fw, alpha_long, is_release, top_params, docs)

    if ret.steerControlType != structs.CarParams.SteerControlType.angle:
      if top_params & structs.TopFlags.NNFF:
        ret = CarInterfaceBase.top_configure_torque_tune(candidate, ret)

    # Set params dependent on values set by the car interface
    ret.rotationalInertiaPerMass = scale_rot_inertia_per_mass(ret.wheelbase)
    ret.tireStiffnessFrontPerMass, ret.tireStiffnessRearPerMass = scale_tire_stiffness_per_mass(ret.wheelbase, ret.centerToFront,
                                                                                              ret.tireStiffnessFactor)

    return ret

  @classmethod
  def get_params_top(cls, CP: structs.CarParams, top_params: int) -> structs.CarParamsTOP:
    ret = structs.CarParamsTOP()
    cls._get_params_top(ret, CP, top_params)
    ret.twilsoncoNNFF = bool(top_params & structs.TopFlags.NNFF)

    # TOP: the model's name is for NNFF (nnff_active, its alert): looked up only with it on
    if ret.twilsoncoNNFF and CP.lateralTuning.which() == 'torque':
      eps_firmware = str(next((fw.fwVersion for fw in CP.carFw if fw.ecu == "eps"), ""))
      model_path, model_name, exact_match, similarity_score = get_nn_model_path(CP.carFingerprint, eps_firmware)

      if model_path is not None:
        ret.nnModelName = model_name or ""
        ret.nnModelFuzzyMatch = not exact_match

        match_info = f"exact ({similarity_score:.3f})" if exact_match else f"fuzzy ({similarity_score:.3f})"
        print(f"Torque NN model: {model_name} - {match_info}")
      else:
        print(f"No torque NN model available for {CP.carFingerprint}")

    return ret

  @staticmethod
  @abstractmethod
  def _get_params(ret: structs.CarParams, candidate, fingerprint: dict[int, dict[int, int]],
                  car_fw: list[structs.CarParams.CarFw], alpha_long: bool, is_release: bool, top_params: int, docs: bool) -> structs.CarParams:
    raise NotImplementedError

  @staticmethod
  def init(CP: structs.CarParams, can_recv: CanRecvCallable, can_send: CanSendCallable):
    """Used to disable longitudinal ECUs as needed"""

  @staticmethod
  def deinit(CP: structs.CarParams, can_recv: CanRecvCallable, can_send: CanSendCallable):
    """Used to re-enable longitudinal ECUs as needed"""

  @staticmethod
  def get_steer_feedforward_default(desired_angle, v_ego):
    # Proportional to realigning tire momentum: lateral acceleration.
    return desired_angle * (v_ego**2)

  def get_steer_feedforward_function(self):
    return self.get_steer_feedforward_default

  def torque_from_lateral_accel_linear(self, lateral_acceleration: float, torque_params: structs.CarParams.LateralTorqueTuning) -> float:
    # The default is a linear relationship between torque and lateral acceleration (accounting for road roll and steering friction)
    return lateral_acceleration / float(torque_params.latAccelFactor)

  def torque_from_lateral_accel(self) -> TorqueFromLateralAccelCallbackType:
    return self.torque_from_lateral_accel_linear

  def lateral_accel_from_torque_linear(self, torque: float, torque_params: structs.CarParams.LateralTorqueTuning) -> float:
    return torque * float(torque_params.latAccelFactor)

  def lateral_accel_from_torque(self) -> LateralAccelFromTorqueCallbackType:
    return self.lateral_accel_from_torque_linear

  @staticmethod
  def _get_params_top(ret: structs.CarParamsTOP, CP: structs.CarParams, top_params: int) -> None:
    # TOP: brand specific CarParamsTOP, override in the brand's CarInterface
    pass

  # returns a set of default params to avoid repetition in car specific params
  @staticmethod
  def get_std_params(candidate: str, top_params: int = 0) -> structs.CarParams:
    ret = structs.CarParams()
    ret.carFingerprint = candidate

    # Car docs fields
    ret.maxLateralAccel = get_torque_params()[candidate]['MAX_LAT_ACCEL_MEASURED']
    ret.autoResumeSng = True  # describes whether car can resume from a stop automatically

    # standard ALC params
    ret.tireStiffnessFactor = 1.0
    ret.steerControlType = structs.CarParams.SteerControlType.torque
    ret.minSteerSpeed = 0.
    ret.wheelSpeedFactor = 1.0

    ret.pcmCruise = True     # openpilot's state is tied to the PCM's cruise state on most cars
    ret.minEnableSpeed = -1. # enable is done by stock ACC, so ignore this
    ret.openpilotLongitudinalControl = False
    ret.stopAccel = -2.0
    ret.longitudinalTuning.kiBP = [0.]
    ret.longitudinalTuning.kiV = [0.]
    # TODO estimate car specific lag, use .15s for now
    ret.longitudinalActuatorDelay = 0.15
    ret.steerLimitTimer = 1.0
    return ret

  @staticmethod
  def configure_torque_tune(candidate: str, tune: structs.CarParams.LateralTuning, steering_angle_deadzone_deg: float = 0.0):
    params = get_torque_params()[candidate]

    tune.init('torque')
    tune.torque.friction = params['FRICTION']
    tune.torque.latAccelFactor = params['LAT_ACCEL_FACTOR']
    tune.torque.latAccelOffset = 0.0
    tune.torque.steeringAngleDeadzoneDeg = steering_angle_deadzone_deg

  @staticmethod
  def top_configure_torque_tune(candidate, ret):
    CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)
    return ret

  def update(self, can_packets: list[tuple[int, list[CanData]]]) -> structs.CarState:
    # parse can
    for cp in self.can_parsers.values():
      if cp is not None:
        cp.update(can_packets)

    # get CarState
    self.CS.out_top = structs.CarStateTOP()
    ret = self.CS.update(self.can_parsers)

    ret.canValid = all(cp.can_valid for cp in self.can_parsers.values())
    ret.canTimeout = any(cp.bus_timeout for cp in self.can_parsers.values())

    if ret.vEgoCluster == 0.0 and not self.v_ego_cluster_seen:
      ret.vEgoCluster = ret.vEgo
    else:
      self.v_ego_cluster_seen = True

    # Many cars apply hysteresis to the ego dash speed
    ret.vEgoCluster = apply_hysteresis(ret.vEgoCluster, self.CS.out.vEgoCluster, self.CS.cluster_speed_hyst_gap)
    if abs(ret.vEgo) < self.CS.cluster_min_speed:
      ret.vEgoCluster = 0.0

    if ret.cruiseState.speedCluster == 0:
      ret.cruiseState.speedCluster = ret.cruiseState.speed

    ret.buttonEnable = self.CS.update_button_enable(ret.buttonEvents)

    # save for next iteration
    self.CS.out = ret

    return ret


class CarStateBase(ABC):
  def __init__(self, CP: structs.CarParams):
    self.CP = CP
    self.car_fingerprint = CP.carFingerprint
    self.out = structs.CarState()
    self.out_top = structs.CarStateTOP()

    self.cruise_buttons = 0
    self.left_blinker_cnt = 0
    self.right_blinker_cnt = 0
    self.steering_pressed_cnt = 0
    self.left_blinker_prev = False
    self.right_blinker_prev = False
    self.low_speed_alert = False
    self.cluster_speed_hyst_gap = 0.0
    self.cluster_min_speed = 0.0  # min speed before dropping to 0
    self.secoc_key: bytes = b"00" * 16

    Q = [[0.0, 0.0], [0.0, 100.0]]
    R = 0.3
    A = [[1.0, DT_CTRL], [0.0, 1.0]]
    C = [[1.0, 0.0]]
    x0=[[0.0], [0.0]]
    K = get_kalman_gain(DT_CTRL, np.array(A), np.array(C), np.array(Q), R)
    self.v_ego_kf = KF1D(x0=x0, A=A, C=C[0], K=K)

  @abstractmethod
  def update(self, can_parsers) -> structs.CarState:
    pass

  def parse_wheel_speeds(self, cs, fl, fr, rl, rr, unit=CV.KPH_TO_MS):
    cs.vEgoRaw = sum((fl, fr, rl, rr)) / 4 * unit * self.CP.wheelSpeedFactor
    cs.vEgo, cs.aEgo = self.update_speed_kf(cs.vEgoRaw)

  def update_speed_kf(self, v_ego_raw):
    if abs(v_ego_raw - self.v_ego_kf.x[0][0]) > 2.0:  # Prevent large accelerations when car starts at non zero speed
      self.v_ego_kf.set_x([[v_ego_raw], [0.0]])

    v_ego_x = self.v_ego_kf.update(v_ego_raw)
    return float(v_ego_x[0]), float(v_ego_x[1])

  def update_blinker_from_lamp(self, blinker_time: int, left_blinker_lamp: bool, right_blinker_lamp: bool):
    """Update blinkers from lights. Enable output when light was seen within the last `blinker_time`
    iterations"""
    # TODO: Handle case when switching direction. Now both blinkers can be on at the same time
    self.left_blinker_cnt = blinker_time if left_blinker_lamp else max(self.left_blinker_cnt - 1, 0)
    self.right_blinker_cnt = blinker_time if right_blinker_lamp else max(self.right_blinker_cnt - 1, 0)
    return self.left_blinker_cnt > 0, self.right_blinker_cnt > 0

  def update_steering_pressed(self, steering_pressed, steering_pressed_min_count):
    """Applies filtering on steering pressed for noisy driver torque signals."""
    self.steering_pressed_cnt += 1 if steering_pressed else -1
    self.steering_pressed_cnt = int(np.clip(self.steering_pressed_cnt, 0, steering_pressed_min_count * 2 + 1))
    return self.steering_pressed_cnt > steering_pressed_min_count

  def update_blinker_from_stalk(self, blinker_time: int, left_blinker_stalk: bool, right_blinker_stalk: bool):
    """Update blinkers from stalk position. When stalk is seen the blinker will be on for at least blinker_time,
    or until the stalk is turned off, whichever is longer. If the opposite stalk direction is seen the blinker
    is forced to the other side. On a rising edge of the stalk the timeout is reset."""

    if left_blinker_stalk:
      self.right_blinker_cnt = 0
      if not self.left_blinker_prev:
        self.left_blinker_cnt = blinker_time

    if right_blinker_stalk:
      self.left_blinker_cnt = 0
      if not self.right_blinker_prev:
        self.right_blinker_cnt = blinker_time

    self.left_blinker_cnt = max(self.left_blinker_cnt - 1, 0)
    self.right_blinker_cnt = max(self.right_blinker_cnt - 1, 0)

    self.left_blinker_prev = left_blinker_stalk
    self.right_blinker_prev = right_blinker_stalk

    return bool(left_blinker_stalk or self.left_blinker_cnt > 0), bool(right_blinker_stalk or self.right_blinker_cnt > 0)

  def update_button_enable(self, buttonEvents: list[structs.CarState.ButtonEvent]):
    if not self.CP.pcmCruise:
      for b in buttonEvents:
        # Enable OP long on falling edge of enable buttons
        if b.type in (ButtonType.accelCruise, ButtonType.decelCruise) and not b.pressed:
          return True
    return False

  @staticmethod
  def parse_gear_shifter(gear: str | None) -> structs.CarState.GearShifter:
    if gear is None:
      return GearShifter.unknown
    return GEAR_SHIFTER_MAP.get(gear.upper(), GearShifter.unknown)

  @staticmethod
  def get_can_parsers(CP) -> dict[StrEnum, CANParser]:
    return {}


class CarControllerBase(ABC):
  def __init__(self, dbc_names: dict[StrEnum, str], CP: structs.CarParams):
    self.CP = CP
    self.frame = 0
    self.secoc_key: bytes = b"00" * 16

  @abstractmethod
  def update(self, CC: structs.CarControl, CS: CarStateBase, now_nanos: int) -> tuple[structs.CarControl.Actuators, list[CanData]]:
    pass


INTERFACE_ATTR_FILE = {
  "FINGERPRINTS": "fingerprints",
  "FW_VERSIONS": "fingerprints",
}

# interface-specific helpers


def get_interface_attr(attr: str, combine_brands: bool = False, ignore_none: bool = False) -> dict[str | StrEnum, Any]:
  # read all the folders in opendbc/car and return a dict where:
  # - keys are all the car models or brand names
  # - values are attr values from all car folders
  result = {}
  for car_folder in sorted([x[0] for x in os.walk(BASEDIR)]):
    try:
      brand_name = car_folder.split('/')[-1]
      brand_values = __import__(f'opendbc.car.{brand_name}.{INTERFACE_ATTR_FILE.get(attr, "values")}', fromlist=[attr])
      if hasattr(brand_values, attr) or not ignore_none:
        attr_data = getattr(brand_values, attr, None)
      else:
        continue

      if combine_brands:
        if isinstance(attr_data, dict):
          for f, v in attr_data.items():
            result[f] = v
      else:
        result[brand_name] = attr_data
    except (ImportError, OSError):
      pass

  return result
