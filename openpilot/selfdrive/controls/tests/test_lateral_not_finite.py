"""TOP (B-01): one NaN or inf on the lateral path kept the steering off for the rest of the drive. The desired
curvature took it for good (clip_curvature's limits come from the previous curvature), lane centering's correction too
(it's only ever nudged toward its target), and the torque controller's integral (neither PID resets on disengaging)."""
import math

import numpy as np
from openpilot.common.test import OpenpilotTestCase

from openpilot.cereal import log
from opendbc.car.structs import car
from opendbc.car.car_helpers import interfaces
from opendbc.car.toyota.values import CAR as TOYOTA
from opendbc.car.honda.values import CAR as HONDA
from opendbc.car.volkswagen.values import CAR as VOLKSWAGEN
from opendbc.car.vehicle_model import VehicleModel
from openpilot.common.realtime import DT_CTRL
from openpilot.common.mock.generators import generate_deviceMotion
from openpilot.selfdrive.controls.lib.drive_helpers import clip_curvature
from openpilot.selfdrive.controls.lib.latcontrol_curvature import LatControlCurvature
from openpilot.selfdrive.controls.lib.latcontrol_pid import LatControlPID
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.selfdrive.locationd.helpers import Pose

NAN, INF = float('nan'), float('inf')
V = 20.0


class TestClipCurvatureNotFinite(OpenpilotTestCase):
  def test_nan_previous_takes_the_new(self):
    curvature, _ = clip_curvature(V, NAN, 0.001, 0.0)
    assert curvature == 0.001

  def test_nan_or_inf_new_keeps_the_previous(self):
    for new in (NAN, INF, -INF):
      curvature, _ = clip_curvature(V, 0.002, new, 0.0)
      assert curvature == 0.002, new

  def test_both_nan(self):
    curvature, _ = clip_curvature(V, NAN, NAN, NAN)
    assert curvature == 0.0

  def test_nan_roll(self):
    assert clip_curvature(V, 0.001, 0.001, NAN) == clip_curvature(V, 0.001, 0.001, 0.0)

  def test_one_nan_frame_doesnt_stay(self):
    # controlsd's loop: the previous output is the next frame's previous curvature
    desired = 0.0
    for frame in range(200):
      new = NAN if frame == 50 else 0.001
      desired, _ = clip_curvature(V, desired, new, 0.0)
      assert math.isfinite(desired), frame
    assert abs(desired - 0.001) < 1e-9


class TestControllerIntegralsAfterNan(OpenpilotTestCase):
  def _setup(self, platform, controller_cls):
    CarInterface = interfaces[platform]
    CP = CarInterface.get_non_essential_params(platform)
    controller = controller_cls(CP.as_reader(), CarInterface(CP), DT_CTRL)
    CS = car.CarState.new_message()
    CS.vEgo = V
    return controller, CS, VehicleModel(CP), log.VehicleParameters.new_message(), \
      Pose.from_device_motion(generate_deviceMotion().deviceMotion)

  def _steer(self, controller, CS, VM, params, pose, desired_curvature, frames=1):
    out = 0.0
    for _ in range(frames):
      out, _, _ = controller.update(True, CS, VM, params, False, desired_curvature, pose, False, 0.2)
    return out

  def test_torque_integral_keeps_a_nan_until_reset(self):
    controller, CS, VM, params, pose = self._setup(TOYOTA.TOYOTA_RAV4, LatControlTorque)
    assert not math.isfinite(self._steer(controller, CS, VM, params, pose, NAN))
    # disengaging (reset) alone kept it, as upstream's
    controller.reset()
    assert not math.isfinite(self._steer(controller, CS, VM, params, pose, 0.001, frames=50))
    controller.reset_integrals()
    assert math.isfinite(self._steer(controller, CS, VM, params, pose, 0.001, frames=50))

  def test_pid_integral_reset(self):
    controller, CS, VM, params, pose = self._setup(HONDA.HONDA_CIVIC, LatControlPID)
    controller.pid.i = NAN
    controller.reset_integrals()
    assert controller.pid.i == 0.0
    assert math.isfinite(self._steer(controller, CS, VM, params, pose, 0.001))

  def test_reset_integrals_clears_the_request_history(self):
    controller = self._setup(TOYOTA.TOYOTA_RAV4, LatControlTorque)[0]
    controller.lat_accel_request_buffer.append(NAN)
    controller.jerk_filter.x = NAN
    controller.reset_integrals()
    assert np.isfinite(list(controller.lat_accel_request_buffer)).all()
    assert controller.jerk_filter.x == 0.0

  def test_reset_integrals_clears_the_curvature_request_history(self):
    # the saturation check reads it: a NaN stayed there for its 1 s
    controller = self._setup(VOLKSWAGEN.VOLKSWAGEN_ID4_MK2, LatControlCurvature)[0]
    controller.desired_curvature_buffer.append(NAN)
    controller.reset_integrals()
    assert np.isfinite(list(controller.desired_curvature_buffer)).all()
    assert len(controller.desired_curvature_buffer) == controller.desired_curvature_buffer_len

