import numpy as np

from openpilot.common.test import OpenpilotTestCase
from openpilot.common.transformations import model
from openpilot.common.transformations.camera import DEVICE_CAMERAS
from openpilot.top.selfdrive.modeld import light_warp

EULERS = [np.zeros(3), np.array([0.01, -0.03, 0.02]), np.array([-0.02, 0.05, -0.04])]


class TestLightWarp(OpenpilotTestCase):
  """TOP: the light_img view of sunnypilot's own driving models"""

  def test_same_convention_as_the_driving_warp(self, monkeypatch):
    # with the driving view's intrinsics it has to be exactly the stock warp: camera pixel from model pixel (M_inv)
    monkeypatch.setattr(light_warp, "calib_from_light", model.calib_from_medmodel)
    intrinsics = DEVICE_CAMERAS[("tici", "ar0231")].narrow_road.intrinsics
    for euler in EULERS:
      np.testing.assert_allclose(light_warp.get_light_warp_matrix(euler, intrinsics),
                                 model.get_warp_matrix(euler, intrinsics, False), rtol=1e-5, atol=1e-4)

  def test_straight_ahead(self):
    # the light view's principal point (256, 200) is straight ahead of a calibrated camera: its principal point
    intrinsics = DEVICE_CAMERAS[("tici", "ar0231")].narrow_road.intrinsics
    camera = light_warp.get_light_warp_matrix(np.zeros(3), intrinsics) @ np.array([256., 200., 1.])
    np.testing.assert_allclose(camera[:2] / camera[2], intrinsics[:2, 2], atol=1e-3)
    assert light_warp.LIGHT_INPUT_SIZE == model.MEDMODEL_INPUT_SIZE, "same size as the driving view: 6x128x256 yuv420"
