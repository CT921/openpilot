"""
TOP: N-TSC, navigation based turn control: the cruise speed lowered for the route's next turn, U-turn or roundabout
(top/selfdrive/navigation/nav_control.py, as StarPilot's). The same states as M-TSC (map_controller.py), and the same
parts: a v_target and the braking it may take, while openpilot controls the speed and the driver doesn't override.

Unlike M-TSC it goes under MIN_V (20 km/h): a U-turn's speed is 8 km/h. Only on a GPS fix now (nav_control).
"""
import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.top import PARAMS_UPDATE_PERIOD
from openpilot.top.selfdrive.navigation.nav_control import current_maneuver, turn_speed

NavState = custom.LongitudinalPlanTOP.SmartCruiseControl.MapState

PARAM = "SmartCruiseControlNav"
TARGET_ACCEL = -1.0  # m/s^2: the braking it may take (StarPilot's), its curve asks for 0.45-0.75
ACTIVE_STATES = (NavState.turning, )
ENABLED_STATES = (NavState.enabled, NavState.overriding, *ACTIVE_STATES)


class SmartCruiseControlNav:
  def __init__(self, params: Params | None = None):
    self.params = params if params is not None else Params()
    self.enabled = self.params.get_bool(PARAM)
    self.long_enabled = False
    self.long_override = False
    self.is_enabled = False
    self.is_active = False
    self.state = NavState.disabled
    self.v_ego = 0.
    self.v_cruise = 0.
    self.v_target = 0.  # 0: no maneuver to slow down for
    self.output_v_target = V_CRUISE_UNSET
    self.output_a_target = 0.
    self.frame = -1

  def update_params(self) -> None:
    if self.frame % int(PARAMS_UPDATE_PERIOD / DT_MDL) == 0:
      self.enabled = self.params.get_bool(PARAM)

  def update_calculations(self, sm: messaging.SubMaster) -> None:
    maneuver = current_maneuver(sm, self.v_ego)
    speed = turn_speed(maneuver) if maneuver is not None else None
    self.v_target = speed if speed is not None else 0.

  def _update_state_machine(self) -> tuple[bool, bool]:
    if self.state != NavState.disabled:
      if not self.long_enabled or not self.enabled:
        self.state = NavState.disabled
      elif self.long_override:
        self.state = NavState.overriding
      elif self.state == NavState.enabled:
        if self.v_cruise > self.v_target != 0:
          self.state = NavState.turning
      elif self.state == NavState.turning:
        if self.v_cruise <= self.v_target or self.v_target == 0:
          self.state = NavState.enabled
      elif self.state == NavState.overriding:
        self.state = NavState.turning if self.v_cruise > self.v_target != 0 else NavState.enabled
    elif self.long_enabled and self.enabled:
      self.state = NavState.overriding if self.long_override else NavState.enabled
    return self.state in ENABLED_STATES, self.state in ACTIVE_STATES

  def update(self, sm: messaging.SubMaster, long_enabled: bool, long_override: bool, v_ego: float, a_ego: float, v_cruise: float) -> None:
    self.long_enabled, self.long_override = long_enabled, long_override
    self.v_ego, self.v_cruise = v_ego, v_cruise
    self.frame += 1
    self.update_params()
    if self.enabled:
      self.update_calculations(sm)
    else:
      self.v_target = 0.
    self.is_enabled, self.is_active = self._update_state_machine()
    self.output_v_target = self.v_target if self.is_active else V_CRUISE_UNSET
    self.output_a_target = TARGET_ACCEL if self.is_active else 0.
