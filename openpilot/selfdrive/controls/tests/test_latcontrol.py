from unittest import mock

import numpy as np
from openpilot.common.test import OpenpilotTestCase
from openpilot.common.parameterized import parameterized

from openpilot.cereal import log
from opendbc.car.structs import car
from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car import interfaces as car_interfaces
from opendbc.car.car_helpers import interfaces
from opendbc.car.honda.values import CAR as HONDA
from opendbc.car.toyota.values import CAR as TOYOTA
from opendbc.car.nissan.values import CAR as NISSAN
from opendbc.car.gm.values import CAR as GM
from opendbc.car.volkswagen.values import CAR as VOLKSWAGEN
from opendbc.car.vehicle_model import VehicleModel
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.controls.lib.latcontrol_pid import LatControlPID
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.selfdrive.controls.lib.latcontrol_angle import LatControlAngle
from openpilot.selfdrive.controls.lib.latcontrol_curvature import LatControlCurvature
from openpilot.selfdrive.locationd.helpers import Pose
from openpilot.common.mock.generators import generate_deviceMotion
from openpilot.selfdrive.modeld.constants import ModelConstants


class TestLatControl(OpenpilotTestCase):

  @parameterized.expand([(HONDA.HONDA_CIVIC, LatControlPID), (TOYOTA.TOYOTA_RAV4, LatControlTorque),
                         (NISSAN.NISSAN_LEAF, LatControlAngle), (GM.CHEVROLET_BOLT_EUV, LatControlTorque),
                         (VOLKSWAGEN.VOLKSWAGEN_ID4_MK2, LatControlCurvature)])
  def test_saturation(self, car_name, controller):
    CarInterface = interfaces[car_name]
    CP = CarInterface.get_non_essential_params(car_name)
    CI = CarInterface(CP)
    VM = VehicleModel(CP)

    controller = controller(CP.as_reader(), CI, DT_CTRL)

    CS = car.CarState.new_message()
    CS.vEgo = 30
    CS.steeringPressed = False

    params = log.VehicleParameters.new_message()

    pose = Pose.from_device_motion(generate_deviceMotion().deviceMotion)

    # Saturate for curvature limited and controller limited
    for _ in range(1000):
      _, _, lac_log = controller.update(True, CS, VM, params, False, 0, pose, True, 0.2)
    assert lac_log.saturated

    for _ in range(1000):
      _, _, lac_log = controller.update(True, CS, VM, params, False, 0, pose, False, 0.2)
    assert not lac_log.saturated

    for _ in range(1000):
      _, _, lac_log = controller.update(True, CS, VM, params, False, 1, pose, False, 0.2)
    assert lac_log.saturated

  def test_torque_parameters_that_arent_numbers(self):
    # TOP (F-22): latAccelFactor divides; 0 stopped controlsd, NaN made every output NaN. Bad ones keep the ones before
    CarInterface = interfaces[TOYOTA.TOYOTA_RAV4]
    CP = CarInterface.get_non_essential_params(TOYOTA.TOYOTA_RAV4)
    controller = LatControlTorque(CP.as_reader(), CarInterface(CP), DT_CTRL)
    controller.update_torque_parameters(2.0, 0.1, 0.2)
    good = (controller.torque_params.latAccelFactor, controller.torque_params.latAccelOffset, controller.torque_params.friction)
    for bad in ((0., 0.1, 0.2), (-1., 0.1, 0.2), (float("nan"), 0.1, 0.2), (float("inf"), 0.1, 0.2), (2.5, float("nan"), 0.2),
                (2.5, 0.1, float("inf"))):
      controller.update_torque_parameters(*bad)
      now = (controller.torque_params.latAccelFactor, controller.torque_params.latAccelOffset, controller.torque_params.friction)
      assert now == good, bad
    controller.update_torque_parameters(2.5, 0.0, 0.1)
    assert controller.torque_params.latAccelFactor == 2.5
    # logged once, not every frame
    with mock.patch("openpilot.selfdrive.controls.lib.latcontrol_torque.cloudlog") as log_:
      for _ in range(100):
        controller.update_torque_parameters(float("nan"), 0.1, 0.2)
    assert log_.error.call_count == 1

  def test_torque_parameters_outside_torqueds_window(self):
    # TOP (F-22): torqued keeps its values within a window around the car's offline ones: a huge finite value isn't
    # torqued's either. The window is torqued's own
    from openpilot.selfdrive.locationd import torqued
    from openpilot.selfdrive.controls.lib import latcontrol_torque
    assert latcontrol_torque.TORQUED_FACTOR_SANITY == torqued.FACTOR_SANITY_QLOG
    assert latcontrol_torque.TORQUED_FRICTION_SANITY == torqued.FRICTION_SANITY_QLOG
    assert latcontrol_torque.TORQUED_OFFSET_SANITY == torqued.LAT_ACC_THRESHOLD
    CarInterface = interfaces[TOYOTA.TOYOTA_RAV4]
    CP = CarInterface.get_non_essential_params(TOYOTA.TOYOTA_RAV4)
    factor, friction = CP.lateralTuning.torque.latAccelFactor, CP.lateralTuning.torque.friction
    controller = LatControlTorque(CP.as_reader(), CarInterface(CP), DT_CTRL)
    controller.update_torque_parameters(factor * 1.45, 0.5, friction * 1.75)  # inside: taken
    good = (controller.torque_params.latAccelFactor, controller.torque_params.latAccelOffset, controller.torque_params.friction)
    assert np.allclose(good, (factor * 1.45, 0.5, friction * 1.75), rtol=1e-6)  # stored as float32
    for bad in ((factor * 1.55, 0., friction), (factor * 0.45, 0., friction), (1e9, 0., friction), (factor, 0., friction * 1.85),
                (factor, 0., friction * 0.15), (factor, 0., 1e9),
                (factor, 1.0001, friction), (factor, -1.0001, friction), (factor, 1e6, friction), (factor, -1e6, friction)):
      controller.update_torque_parameters(*bad)
      now = (controller.torque_params.latAccelFactor, controller.torque_params.latAccelOffset, controller.torque_params.friction)
      assert now == good, bad
    # an offset at torqued's fit threshold itself is still its own: taken
    for offset in (1.0, -1.0, 0.0):
      controller.update_torque_parameters(factor, offset, friction)
      assert controller.torque_params.latAccelOffset == offset
    # a huge offset restored from cache is logged once, not every frame
    with mock.patch("openpilot.selfdrive.controls.lib.latcontrol_torque.cloudlog") as log_:
      for _ in range(100):
        controller.update_torque_parameters(factor, 1e6, friction)
    assert log_.error.call_count == 1
    assert controller.torque_params.latAccelOffset == 0.0

  def test_takes_torqued_values(self):
    # TOP (F-22): beyond torqued's useParams only while the NN path drives (as torqued and lagd decide it), not for the
    # NNFF toggle on a car without an NN model
    CarInterface = interfaces[TOYOTA.TOYOTA_RAV4]
    CP = CarInterface.get_non_essential_params(TOYOTA.TOYOTA_RAV4)
    with mock.patch.object(CarInterface, "initialize_lat_torque_nn", return_value=False):  # NNFF on, no NN model for the car
      no_nn = LatControlTorque(CP.as_reader(), CarInterface(CP, structs.TopFlags.NNFF), DT_CTRL)
    assert not no_nn.use_nn and not no_nn.takes_torqued_values(False) and no_nn.takes_torqued_values(True)
    platform = TOYOTA.TOYOTA_RAV4_TSS2
    CarInterface = interfaces[platform]
    fw = car.CarParams.CarFw.new_message(ecu="eps", fwVersion=b"8965B42170\x00\x00\x00\x00\x00\x00")
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [fw], False, False, 0, False)
    CP.carFw = [fw]
    nn = LatControlTorque(CP.as_reader(), CarInterface(CP, structs.TopFlags.NNFF), DT_CTRL)
    assert nn.use_nn and nn.takes_torqued_values(False)
    # controlsd decides with it, not with the NNFF param
    import importlib.util
    spec = importlib.util.find_spec("openpilot.selfdrive.controls.controlsd")
    assert spec is not None and spec.origin is not None
    source = open(spec.origin).read()
    assert "self.LaC.takes_torqued_values(torque_params.useParams)" in source and 'get_bool("NNFF")' not in source

  def test_no_nn_model_without_nnff(self):
    # TOP: the NN model is looked up and loaded only with the NNFF flag
    platform = TOYOTA.TOYOTA_RAV4_TSS2
    CarInterface = interfaces[platform]
    fw = car.CarParams.CarFw.new_message(ecu="eps", fwVersion=b"8965B42170\x00\x00\x00\x00\x00\x00")
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [fw], False, False, 0, False)
    CP.carFw = [fw]
    CI = CarInterface(CP, 0)
    assert CI.lat_torque_nn_model is None and not CI.has_lateral_torque_nn
    assert CarInterface.get_params_top(CP, 0).nnModelName == ""
    assert CarInterface.get_params_top(CP, structs.TopFlags.NNFF).nnModelName != ""

  def test_no_lat_models_folder(self):
    # TOP: without the folder there's no model, the interface still builds
    with mock.patch.object(car_interfaces, "TORQUE_NN_MODEL_PATH", "/nonexistent/lat_models"):
      assert car_interfaces.get_nn_model_path(TOYOTA.TOYOTA_RAV4_TSS2, "")[0] is None

  def test_nnff(self):
    # TOP: with the NNFF flag the interface loads its NN model and LatControlTorque runs the NN path
    platform = TOYOTA.TOYOTA_RAV4_TSS2
    CarInterface = interfaces[platform]
    fw = car.CarParams.CarFw.new_message(ecu="eps", fwVersion=b"8965B42170\x00\x00\x00\x00\x00\x00")
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [fw], False, False, structs.TopFlags.NNFF, False)
    CP.carFw = [fw]
    CI = CarInterface(CP, structs.TopFlags.NNFF)
    assert CI.has_lateral_torque_nn

    controller = LatControlTorque(CP.as_reader(), CI, DT_CTRL)
    assert controller.use_nn

    VM = VehicleModel(CP)
    CS = car.CarState.new_message()
    CS.vEgo = 20
    params = log.VehicleParameters.new_message()
    pose = Pose.from_device_motion(generate_deviceMotion().deviceMotion)

    desired_curvature = 0.004
    model = log.ModelDataV2.new_message()
    n = len(ModelConstants.T_IDXS)
    model.orientation.x, model.orientation.y = [0.] * n, [0.] * n
    model.acceleration.y = [desired_curvature * CS.vEgo ** 2] * n

    outputs = []
    for _ in range(300):
      output, _, lac_log = controller.update(True, CS, VM, params, False, desired_curvature, pose, False, 0.2, model)
      outputs.append(output)
    assert controller.pid is controller.pid_nnff
    assert lac_log.active
    assert np.all(np.isfinite(outputs)) and np.max(np.abs(outputs)) <= controller.steer_max

    # TOP (F-22): something from the NN that isn't a number: its PID started over, the official controller steers (this
    # frame too) until disengaged, then the NN again. It stayed in the NN PID's integral: NaN torque from then on
    nn = controller.torque_from_nn
    for bad in (float("nan"), float("inf")):
      controller.pid_nnff.i, controller.pid_official.i = 0.3, 0.3  # from earlier: both start over
      with mock.patch.object(controller, "torque_from_nn", return_value=bad):
        output, _, lac_log = controller.update(True, CS, VM, params, False, desired_curvature, pose, False, 0.2, model)
      assert np.isfinite(output) and lac_log.active and np.isfinite(lac_log.error), bad
      assert controller.pid is controller.pid_official and controller.pid_nnff.i == 0.
      assert abs(controller.pid_official.i) < 0.1  # one frame of the official controller since its reset
      output, _, _ = controller.update(True, CS, VM, params, False, desired_curvature, pose, False, 0.2, model)
      assert controller.pid is controller.pid_official and np.isfinite(output)  # stays, with the NN fine again
      controller.reset()
      controller.update(True, CS, VM, params, False, desired_curvature, pose, False, 0.2, model)
      assert controller.pid is controller.pid_nnff and controller.torque_from_nn is nn
