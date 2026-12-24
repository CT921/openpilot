import time
from collections.abc import Callable

from openpilot.cereal import log

from openpilot.system.ui.widgets.scroller import NavScroller
from openpilot.selfdrive.ui.mici.widgets.button import BigParamControl, BigMultiParamToggle
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.selfdrive.ui.layouts.settings.common import restart_needed_callback
from openpilot.selfdrive.ui.layouts.settings.top_common import restart_locked
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.selfdrive.ui.mici.layouts.settings.initial_cruise_speed import InitialCruiseSpeedButton

PERSONALITY_TO_INT = log.LongitudinalPersonality.schema.enumerants
PERSONALITIES_REFRESH = 1.0  # s, TOP


class AccelPersonalityToggle(BigMultiParamToggle):
  """TOP acceleration personality. Unset means stock, same as the accel controller."""
  OPTIONS = [tr_noop("sport"), tr_noop("normal"), tr_noop("eco"), tr_noop("stock")]  # LongitudinalPlanTOP.AccelerationPersonality order

  def __init__(self, select_callback: Callable | None = None):
    super().__init__(tr("acceleration personality"), "AccelPersonality", [tr(o) for o in self.OPTIONS], select_callback=select_callback)

  def _load_value(self):
    value = self._params.get(self._param)
    self.set_value(self._options[value if value in range(len(self._options)) else 3])


class DrivingLayoutMici(NavScroller):
  def __init__(self):
    super().__init__()

    self._personalities_t = 0.0
    self._personality_toggle = BigMultiParamToggle(tr("driving personality"), "LongitudinalPersonality",
                                                   [tr("aggressive"), tr("standard"), tr("relaxed")],
                                                   select_callback=self._personality_selected,
                                                   description=tr("Standard is recommended.\n" +
                                                                  "Aggressive follows closer, with firmer gas and braking.\n" +
                                                                  "Relaxed leaves more space.\n" +
                                                                  "Use the steering wheel distance button on supported cars."))
    self._accel_personality_toggle = AccelPersonalityToggle(self._personality_selected)
    self._experimental_btn = BigParamControl(tr("experimental mode"), "ExperimentalMode",
                                       description_icon=gui_app.texture("icons_mici/experimental_mode.png", 64, 64),
                                       description=tr("Let the driving model control gas and brakes.\n" +
                                                      "Includes stopping for red lights and stop signs.\n" +
                                                      "Set speed is a maximum, not a target.\n" +
                                                      "These are alpha features. Expect mistakes.\n" +
                                                      "The path colors show acceleration and braking."))
    self._initial_cruise_speed = InitialCruiseSpeedButton()
    self._initial_cruise_speed.set_visible(lambda: ui_state.CP is not None and ui_state.has_longitudinal_control and not ui_state.CP.pcmCruise)
    ldw_toggle = BigParamControl(tr("lane departure warnings"), "IsLdwEnabled",
                                 description=tr("Warn when you drift across a detected lane line.\n" +
                                                "Only above 31 mph (50 km/h), with no turn signal."))
    always_on_dm_toggle = BigParamControl(tr("always-on driver monitor"), "AlwaysOnDM",
                                          description=tr("Monitor the driver even when openpilot is not engaged."))
    enable_openpilot = BigParamControl(tr("enable openpilot"), "OpenpilotEnabledToggle", toggle_callback=restart_needed_callback,
                                       description=tr("Enable to use openpilot driver assistance.\n" +
                                                      "Disable to use your car's stock driver assistance."))

    self._scroller.add_widgets([
      self._personality_toggle,
      self._accel_personality_toggle,
      self._experimental_btn,
      self._initial_cruise_speed,
      always_on_dm_toggle,
      ldw_toggle,
      enable_openpilot,
    ])

    # Toggle lists
    self._refresh_toggles = (
      ("ExperimentalMode", self._experimental_btn),
      ("IsLdwEnabled", ldw_toggle),
      ("AlwaysOnDM", always_on_dm_toggle),
      ("OpenpilotEnabledToggle", enable_openpilot),
    )

    # TOP: it restarts openpilot, so not while ALKA alone steers either
    enable_openpilot.set_enabled(lambda: not restart_locked(ui_state.engaged, ui_state.alka_active))
    always_on_dm_toggle.set_enabled(not ui_state.params.get_bool("AlwaysOnDMLock"))

    if ui_state.params.get_bool("ShowDebugInfo"):
      gui_app.set_show_touches(True)
      gui_app.set_show_fps(True)

    ui_state.add_engaged_transition_callback(self._update_toggles)

  def _update_state(self):
    super()._update_state()

    if ui_state.sm.updated["selfdriveState"]:
      personality = PERSONALITY_TO_INT[ui_state.sm["selfdriveState"].personality]
      if personality != ui_state.personality and ui_state.started:
        self._personality_toggle.set_value(self._personality_toggle._options[personality])
      ui_state.personality = personality
    if time.monotonic() - self._personalities_t >= PERSONALITIES_REFRESH:
      self._refresh_personalities()

  def _personality_selected(self, _):
    self._personalities_t = time.monotonic()  # it's written after this, without waiting: not read again until it is

  def _refresh_personalities(self):
    """TOP: both personalities as the settings are: a tap on the HUD, topview and the car's buttons change them too. The driving's,
    above, only follows a change since this page was last open, with the car on"""
    self._personalities_t = time.monotonic()
    self._personality_toggle._load_value()
    self._accel_personality_toggle._load_value()

  def show_event(self):
    super().show_event()
    self._update_toggles()

  def _update_toggles(self):
    ui_state.update_params()
    self._initial_cruise_speed.refresh()

    if ui_state.CP is not None:
      if ui_state.has_longitudinal_control:
        self._experimental_btn.set_visible(True)
        self._personality_toggle.set_visible(True)
        self._accel_personality_toggle.set_visible(True)
      else:
        # no long for now
        self._experimental_btn.set_visible(False)
        self._experimental_btn.set_checked(False)
        self._personality_toggle.set_visible(False)
        self._accel_personality_toggle.set_visible(False)
        # TOP (B-53): kept, shown off here (below): it was removed, for every car after this one

    self._refresh_personalities()

    # Refresh toggles from params to mirror external changes
    for key, item in self._refresh_toggles:
      item.set_checked(ui_state.params.get_bool(key) and (key != "ExperimentalMode" or ui_state.experimental_mode_available()))
