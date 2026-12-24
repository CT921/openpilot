"""
Copyright (c) 2021-, rav4kumar, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
from openpilot.cereal import custom
from openpilot.common.realtime import DT_MDL
from openpilot.common.params import Params

from openpilot.top.selfdrive.controls.lib.accel_personality.accel_profiles import (
  get_max_accel_hermite,
  get_min_accel_hermite
)


AccelPersonality = custom.LongitudinalPlanTOP.AccelerationPersonality
# TOP (B-17): the personalities there are. carStateTOP.accelProfile is a UInt8 and the param an int: any other value
# was taken as one (max accel from one curve, min from another), saved to the param, and given to the plan's enum
ACCEL_PERSONALITIES = (AccelPersonality.sport, AccelPersonality.normal, AccelPersonality.eco, AccelPersonality.stock)

class AccelController:
  def __init__(self, brand: str = ""):
    self.params = Params()
    self.personality = AccelPersonality.stock
    self.frame = 0
    self.accel_profile_init = False
    self.prev_car_accel_profile = None
    # TOP: only a Toyota's carstate fills carStateTOP.accelProfile from its drive mode button. Elsewhere it stays 0, which
    # is sport: the toggle on another brand used to put the car in sport and save it to AccelPersonality
    self.toyota_drive_mode_enabled = brand == "toyota" and self.params.get_bool("ToyotaDriveMode")

  def update_from_carstate(self, carstate):
    if (self.toyota_drive_mode_enabled and hasattr(carstate, 'accelProfile') and carstate.accelProfile is not None):
      profile = int(carstate.accelProfile)
      if profile not in ACCEL_PERSONALITIES:  # TOP (B-17): neither saved nor used; the param's stays
        return False

      if (not self.accel_profile_init or profile != self.prev_car_accel_profile):
        self.params.put('AccelPersonality', profile)
        self.personality = profile
        self.accel_profile_init = True
        self.prev_car_accel_profile = profile
        return True
    return False

  def _update_personality_from_param(self):
    if self.frame % int(1. / DT_MDL) == 0:
      personality_int = self.params.get("AccelPersonality")
      if personality_int is not None:
        if personality_int in ACCEL_PERSONALITIES:
          self.personality = personality_int

  def _get_max_accel_for_speed(self, v_ego: float) -> float:

    if self.personality == AccelPersonality.eco:
      mode = "eco"
    elif self.personality == AccelPersonality.sport:
      mode = "sport"
    else:
      mode = "normal"

    return get_max_accel_hermite(v_ego, mode)

  def _get_min_accel_for_speed(self, v_ego: float) -> float:

    if self.personality == AccelPersonality.eco:
      mode = "eco"
    elif self.personality == AccelPersonality.sport:
      mode = "sport"
    elif self.personality == AccelPersonality.normal:
      mode = "normal"
    else:
      mode = "stock"

    return get_min_accel_hermite(v_ego, mode)

  def get_accel_limits(self, v_ego: float, accel_limits: list[float]) -> tuple[float, float]:

    if self.personality == AccelPersonality.stock:
      return (accel_limits[0], accel_limits[1])
    else:
      max_accel = self._get_max_accel_for_speed(v_ego)
      min_accel = self._get_min_accel_for_speed(v_ego)
      return (min_accel, max_accel)

  def is_personality_enabled(self, accel_personality: int = AccelPersonality.stock) -> bool:
    return bool(self.personality != AccelPersonality.stock)

  def update(self, carstate=None):
    self.frame += 1

    toyota_updated = False
    if carstate is not None:
      toyota_updated = self.update_from_carstate(carstate)

    if not toyota_updated:
      self._update_personality_from_param()
