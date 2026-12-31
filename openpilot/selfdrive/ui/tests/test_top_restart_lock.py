"""TOP: toggles that restart openpilot can't be flipped while it steers, engaged or with ALKA alone (F-04, F-17)"""
import inspect
from types import SimpleNamespace
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import developer as tici_developer, device as tici_device, toggles as tici_toggles
from openpilot.selfdrive.ui.layouts.settings import software as tici_software
from openpilot.selfdrive.ui.layouts.settings import top as tici_top
from openpilot.selfdrive.ui.layouts.settings.top_common import restart_locked
from openpilot.selfdrive.ui.mici.layouts.settings import developer as mici_developer, driving as mici_driving
from openpilot.selfdrive.ui.mici.layouts.settings import top as mici_top
from openpilot.selfdrive.ui.mici.layouts.settings.device import device_layout as mici_device
from openpilot.system.ui.widgets import DialogResult

STATES = ((False, False), (True, False), (False, True), (True, True))  # (engaged, alka_active)


class FakeParams:
  def __init__(self):
    self.values: dict[str, bool] = {}
    self.removed: list[str] = []

  def put_bool(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.removed.append(key)


def steering_state(engaged: bool, alka: bool):
  return mock.MagicMock(engaged=engaged, alka_active=alka, CP=None)


class FakeControl:
  """the tici toggle's action item, or a mici BigParamControl"""
  def __init__(self):
    self.enabled = None
    self.state = None

  def set_enabled(self, enabled):
    self.enabled = enabled

  def set_state(self, state):
    self.state = state

  set_checked = set_state

  def is_enabled(self) -> bool:
    return self.enabled() if callable(self.enabled) else bool(self.enabled)


class TestRestartLock(OpenpilotTestCase):
  def test_restart_locked(self):
    for engaged, alka in STATES:
      assert restart_locked(engaged, alka) == (engaged or alka)

  def test_steering(self):
    for module in (tici_top, mici_top):
      for engaged, alka in STATES:
        with mock.patch.object(module, "ui_state", SimpleNamespace(engaged=engaged, alka_active=alka)):
          assert module.steering() == (engaged or alka), (module.__name__, engaged, alka)

  def _check_lag(self, module, lock):
    """lock(nnff_on) locks the lag toggle; the lock has to follow steering live, and NNFF"""
    for nnff_on in (False, True):
      control = lock(nnff_on)
      for engaged, alka in STATES:
        with mock.patch.object(module, "ui_state", SimpleNamespace(engaged=engaged, alka_active=alka)):
          assert control.is_enabled() == (not nnff_on and not engaged and not alka), (module.__name__, nnff_on, engaged, alka)
      if nnff_on:
        assert control.state is True

  def test_tici_lag_toggle(self):
    def lock(nnff_on):
      page = object.__new__(tici_top.TopLayout)
      control = FakeControl()
      vars(page).update(_params=FakeParams(), _toggles={"DisableLateralLagLearning": SimpleNamespace(action_item=control)})
      page._lock_lag_toggle(nnff_on)
      return control
    self._check_lag(tici_top, lock)

  def test_mici_lag_toggle(self):
    def lock(nnff_on):
      page = object.__new__(mici_top.TopLayoutMici)
      control = FakeControl()
      vars(page).update(_params=FakeParams(), _toggles={"DisableLateralLagLearning": control})
      page._lock_lag_toggle(nnff_on)
      return control
    self._check_lag(mici_top, lock)

  # upstream's settings that restart openpilot lock while ALKA alone steers too, not only engaged (they did only engaged)

  def test_tici_toggles(self):
    # the page updates them on engaged changes only, so the lock is checked live, not set once
    page = object.__new__(tici_toggles.TogglesLayout)
    controls = {param: FakeControl() for param in ("Restart", "NoRestart", "ParamLocked")}
    toggles = {param: mock.MagicMock(action_item=control) for param, control in controls.items()}
    toggles["ExperimentalMode"] = mock.MagicMock()
    vars(page).update(_params=mock.MagicMock(), _refresh_personalities=mock.Mock(), _initial_cruise_speed=mock.MagicMock(),
                      _toggles=toggles, _locked_toggles={"ParamLocked"},
                      _toggle_defs={"Restart": ("", "", "", True), "NoRestart": ("", "", "", False), "ParamLocked": ("", "", "", True)})
    state = steering_state(False, False)
    with mock.patch.object(tici_toggles, "ui_state", state), mock.patch.object(tici_toggles, "tr", lambda text: text):
      page._update_toggles()
      for engaged, alka in STATES:
        state.engaged, state.alka_active = engaged, alka
        assert controls["Restart"].is_enabled() == (not engaged and not alka), (engaged, alka)
    assert controls["NoRestart"].enabled is None and controls["ParamLocked"].enabled is None

  def test_tici_reset_calibration(self):
    for engaged, alka in STATES:
      page = object.__new__(tici_device.DeviceLayout)
      params = FakeParams()
      vars(page).update(_params=params, _update_calib_description=mock.MagicMock())
      state = steering_state(engaged, alka)
      with mock.patch.multiple(tici_device, ui_state=state, gui_app=mock.DEFAULT, alert_dialog=mock.DEFAULT, ConfirmDialog=mock.DEFAULT,
                               tr=lambda text: text) as m:
        page._reset_calibration_prompt()
        locked = engaged or alka
        assert m["alert_dialog"].called == locked and m["ConfirmDialog"].called != locked, (engaged, alka)
        if locked:
          continue
        reset = m["ConfirmDialog"].call_args.kwargs["callback"]
        state.alka_active = True  # ALKA began steering while the dialog was open
        reset(DialogResult.CONFIRM)
        assert not params.removed and "OnroadCycleRequested" not in params.values
        state.alka_active = False
        reset(DialogResult.CONFIRM)
        assert "CalibrationParams" in params.removed and params.values["OnroadCycleRequested"]

  def test_mici_confirmation(self):
    # reset calibration (restart) waits for ALKA alone too; reboot, power off, flash and uninstall stay as upstream: engaged only
    for restart in (False, True):
      for engaged, alka in STATES:
        callback = mock.MagicMock()
        state = steering_state(engaged, alka)
        with mock.patch.multiple(mici_device, ui_state=state, gui_app=mock.DEFAULT, BigConfirmationDialog=mock.DEFAULT, BigDialog=mock.DEFAULT) as m:
          mici_device._engaged_confirmation_click(callback, "reset", mock.MagicMock(), restart=restart)
          locked = engaged or (alka and restart)
          assert m["BigDialog"].called == locked and m["BigConfirmationDialog"].called != locked, (restart, engaged, alka)
          if locked:
            continue
          confirm = m["BigConfirmationDialog"].call_args.args[2]
          state.alka_active = True  # ALKA began steering while the dialog was open
          confirm()
          assert callback.called == (not restart)
          state.alka_active = False
          confirm()
          assert callback.called

  def test_mici_confirmation_button(self):
    with mock.patch.object(mici_device.BigButton, "__init__", lambda *args, **kwargs: None), \
         mock.patch.object(mici_device, "_engaged_confirmation_click") as click:
      buttons = ((mici_device.EngagedConfirmationButton("reboot", "reboot", mock.MagicMock(), mock.MagicMock()), False),  # as upstream
                 (mici_device.EngagedConfirmationButton("reset calibration", "reset", mock.MagicMock(), mock.MagicMock(), restart=True), True))
      for button, restart in buttons:
        assert button._click_callback is not None
        button._click_callback()
        assert click.call_args.kwargs["restart"] is restart

  def test_tici_alpha_confirm(self):
    # checked again on confirm: openpilot may have started steering (ALKA too) while the dialog was open
    page = object.__new__(tici_developer.DeveloperLayout)
    params, toggle = FakeParams(), mock.MagicMock()
    vars(page).update(_params=params, _alpha_long_toggle=toggle, _update_toggles=mock.MagicMock())
    state = steering_state(False, False)
    with mock.patch.multiple(tici_developer, ui_state=state, gui_app=mock.DEFAULT, ConfirmDialog=mock.DEFAULT, tr=lambda text: text) as m:
      page._on_alpha_long_enabled(True)
      confirm = m["ConfirmDialog"].call_args.kwargs["callback"]
      state.alka_active = True
      confirm(DialogResult.CONFIRM)
      assert not params.values
      toggle.action_item.set_state.assert_called_with(False)  # back off
      state.alka_active = False
      confirm(DialogResult.CONFIRM)
      assert params.values == {"AlphaLongitudinalEnabled": True, "OnroadCycleRequested": True}

  def test_mici_alpha_confirm(self):
    page = object.__new__(mici_developer.DeveloperLayoutMici)
    params = FakeParams()
    vars(page).update(_alpha_long_toggle=mock.MagicMock(), _update_toggles=mock.MagicMock())
    state = steering_state(False, False)
    state.params = params
    with mock.patch.multiple(mici_developer, ui_state=state, gui_app=mock.DEFAULT, AlphaLongConfirmPage=mock.DEFAULT,
                             restart_needed_callback=mock.DEFAULT) as m:
      page._on_alpha_long_enabled(True)
      confirm = m["AlphaLongConfirmPage"].call_args.args[0]
      state.alka_active = True
      confirm()
      assert not params.values and not m["restart_needed_callback"].called
      state.alka_active = False
      confirm()
      assert params.values == {"AlphaLongitudinalEnabled": True} and m["restart_needed_callback"].called

  def test_tici_model_pick(self):
    # a new model restarts openpilot (at a stop): not picked while it steers, checked again when the dialog closes
    model = object()
    for alka, picked in ((True, False), (False, True)):
      page = object.__new__(tici_top.TopLayout)
      vars(page).update(_params=mock.MagicMock(), _model_texts=("a", "", ""), _model_dialog=None, _model_texts_t=0.)
      state = steering_state(False, False)
      with mock.patch.multiple(tici_top, ui_state=state, gui_app=mock.DEFAULT, MultiOptionDialog=mock.DEFAULT, pick_driving_model=mock.DEFAULT,
                               driving_model_options=mock.Mock(return_value=[("a", "Model A", model)]), tr=lambda text: text) as m:
        m["MultiOptionDialog"].return_value.selection = "Model A"
        page._open_model_dialog()
        state.alka_active = alka  # while the dialog was open
        m["MultiOptionDialog"].call_args.kwargs["callback"](DialogResult.CONFIRM)
        assert m["pick_driving_model"].called == picked, alka
        if picked:
          assert m["pick_driving_model"].call_args.args[1] is model

  def test_mici_model_pick(self):
    model = object()
    for alka, picked in ((True, False), (False, True)):
      page = object.__new__(mici_top.TopLayoutMici)
      vars(page).update(_params=mock.MagicMock(), _model_texts=("a", "", ""), _model_texts_t=0.)
      state = steering_state(False, False)
      with mock.patch.multiple(mici_top, ui_state=state, gui_app=mock.DEFAULT, CompactOptionDialog=mock.DEFAULT, pick_driving_model=mock.DEFAULT,
                               driving_model_options=mock.Mock(return_value=[("a", "Model A", model)])) as m:
        m["CompactOptionDialog"].return_value.get_selected_option.return_value = "a"
        page._open_model_dialog()
        state.alka_active = alka
        m["CompactOptionDialog"].call_args.kwargs["right_btn_callback"]()
        assert m["pick_driving_model"].called == picked, alka

  def test_tici_uninstall(self):
    # not while engaged, as on mici: checked again on confirm (ALKA alone doesn't lock it, as reboot and power off)
    for engaged, alka in STATES:
      state = steering_state(False, alka)
      state.params = FakeParams()
      with mock.patch.multiple(tici_software, ui_state=state, gui_app=mock.DEFAULT, ConfirmDialog=mock.DEFAULT, tr=lambda text: text) as m:
        object.__new__(tici_software.SoftwareLayout)._on_uninstall()
        state.engaged = engaged  # engaged while the dialog was open
        m["ConfirmDialog"].call_args.kwargs["callback"](DialogResult.CONFIRM)
        assert state.params.values.get("DoUninstall", False) == (not engaged), (engaged, alka)

  def test_locks_left(self):
    # tripwire, per page: the locks on engaged alone left are stops the user picks (reboot, power off, force offroad,
    # uninstall, the mici confirmation's default); every lock on steering is still there, and checked live (a lambda)
    # where it's set once. A lock taken out, made a one-time check, or put back on engaged alone (an upstream merge) shows
    # up here. Only these pages, by their text: a setting taken off a restart list, or one added elsewhere, is for the
    # behaviour tests
    steer = "restart_locked(ui_state.engaged, ui_state.alka_active)"
    # module: (engaged alone, steering locks, live steering locks)
    expected = {
      tici_toggles: (0, 1, 1),    # the restart toggles
      tici_developer: (0, 2, 1),  # alpha longitudinal, and its confirm
      tici_device: (4, 2, 0),     # reboot, power off (prompt and confirm); reset calibration (prompt and confirm)
      tici_software: (4, 0, 0),   # Go Offroad, uninstall (button and confirm)
      tici_top: (0, 1, 2),        # steering(): the DISENGAGED_ONLY toggles and the driving model button (live)
      mici_driving: (0, 1, 1),    # enable openpilot
      mici_developer: (0, 2, 1),  # the maneuver modes and alpha longitudinal, and its confirm
      mici_device: (2, 3, 2),     # the confirmation's default, force offroad; the restart confirmation, the two record toggles
      mici_top: (0, 1, 2),
    }
    for module, (engaged, locks, live) in expected.items():
      source = inspect.getsource(module)
      found = (source.count("ui_state.engaged") - source.count(steer), source.count(steer),
               source.count(f"lambda: not {steer}") + source.count("lambda: not steering()"))
      assert found == (engaged, locks, live), (module.__name__, found)
    assert "reset_calibration_callback, restart=True," in inspect.getsource(mici_device)
