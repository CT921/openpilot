"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
from collections.abc import Callable

import openpilot.cereal.messaging as messaging
from openpilot.top.selfdrive.controls.lib.smart_cruise_control.vision_controller import SmartCruiseControlVision
from openpilot.top.selfdrive.controls.lib.smart_cruise_control.map_controller import SmartCruiseControlMap
from openpilot.top.selfdrive.controls.lib.smart_cruise_control.nav_controller import SmartCruiseControlNav


class SmartCruiseControl:
  def __init__(self, comfort: Callable[[float], float] | None = None):
    """comfort: TOP's learned turn speeds (CurveSpeedLearner.comfort), the lateral acceleration V-TSC and M-TSC take a
    curve of a curvature at"""
    self.vision = SmartCruiseControlVision(comfort)
    self.map = SmartCruiseControlMap(comfort)
    self.nav = SmartCruiseControlNav()  # TOP: N-TSC

  def update(self, sm: messaging.SubMaster, long_enabled: bool, long_override: bool, v_ego: float, a_ego: float, v_cruise: float) -> None:
    self.map.update(sm, long_enabled, long_override, v_ego, a_ego, v_cruise)
    self.vision.update(sm, long_enabled, long_override, v_ego, a_ego, v_cruise)
    self.nav.update(sm, long_enabled, long_override, v_ego, a_ego, v_cruise)
