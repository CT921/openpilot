"""
Copyright (c) 2021-, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

TOP: the traffic light view that sunnypilot's own driving models (like Chronos) take as light_img: a 512x256 yuv420
crop of the main road camera, zoomed in and aimed higher than the driving view. The same view as sunnypilot's
modeld_v2 (light_frame.py), so their models see what they were trained on. modeld feeds it to a picked model that has
a light_img input, through the driving_lightwarp_*.pkl warps the modeld SConscript compiles.
"""
import numpy as np

from openpilot.common.transformations.camera import get_view_frame_from_calib_frame, view_frame_from_device_frame
from openpilot.common.transformations.orientation import rot_from_euler

LIGHT_INPUT = "light_img"
LIGHT_INPUT_SIZE = (512, 256)
light_intrinsics = np.array([
  [1000.0, 0.0, 256.0],
  [0.0, 1000.0, 200.0],
  [0.0, 0.0, 1.0]])
calib_from_light = np.linalg.inv((light_intrinsics @ get_view_frame_from_calib_frame(0, 0, 0, 0))[:, :3])


def get_light_warp_matrix(device_from_calib_euler: np.ndarray, intrinsics: np.ndarray) -> np.ndarray:
  camera_from_calib = intrinsics @ view_frame_from_device_frame @ rot_from_euler(device_from_calib_euler)
  return (camera_from_calib @ calib_from_light).astype(np.float32)
