"""TOP (B-53): ExperimentalMode is kept on a car without openpilot longitudinal (stock ACC), shown off there as it is, and on
again on a car with it. selfdrived and both settings pages removed it, for every car after"""
import inspect
from typing import Any, cast
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD
from openpilot.selfdrive.ui.layouts.settings import toggles as tici_toggles
from openpilot.selfdrive.ui.mici.layouts.settings import driving as mici_driving
from openpilot.selfdrive.ui.ui_state import UIState
from openpilot.selfdrive.ui.widgets import exp_mode_button


class FakeParams:
  def __init__(self, experimental: bool = True):
    self.values = {"ExperimentalMode": experimental}
    self.removed: list[str] = []

  def get_bool(self, key, block=False):
    return bool(self.values.get(key, False))

  def remove(self, key):
    self.removed.append(key)
    self.values.pop(key, None)


def car_state(long: bool | None):
  """ui_state for a car with (True) or without (False) openpilot longitudinal, or none seen yet (None)"""
  state = mock.MagicMock(CP=None if long is None else mock.MagicMock(), has_longitudinal_control=bool(long))
  state.experimental_mode_available = lambda: UIState.experimental_mode_available(state)
  return state


class FakeToggle:
  """the tici toggle's action item"""
  def __init__(self):
    self.state = None
    self.enabled = None

  def set_state(self, value):
    self.state = value

  def get_state(self):
    return self.state

  def set_enabled(self, value):
    self.enabled = value


class TestExperimentalModeKept(OpenpilotTestCase):
  def test_available(self):
    for long, available in ((None, True), (True, True), (False, False)):
      assert car_state(long).experimental_mode_available() is available, long

  def test_selfdrived_keeps_it(self):
    assert 'remove("ExperimentalMode")' not in inspect.getsource(SelfdriveD.__init__)

  def _tici(self, long: bool | None, params: FakeParams):
    page = object.__new__(tici_toggles.TogglesLayout)
    toggle = FakeToggle()
    vars(page).update(_params=params, _initial_cruise_speed=mock.MagicMock(), _long_personality_setting=mock.MagicMock(),
                      _refresh_personalities=mock.Mock(),
                      _toggles={"ExperimentalMode": mock.MagicMock(action_item=toggle)},
                      _toggle_defs={"ExperimentalMode": ("", "", "", False)}, _locked_toggles=set(),
                      _is_release=False)
    with mock.patch.object(tici_toggles, "ui_state", car_state(long)), mock.patch.object(tici_toggles, "tr", lambda t: t):
      page._update_toggles()
    return toggle.state

  def test_tici_settings(self):
    params = FakeParams()
    assert self._tici(False, params) is False  # shown off on stock ACC
    assert params.removed == [] and params.values["ExperimentalMode"]
    assert self._tici(True, params) is True  # on again on a car with openpilot longitudinal
    assert self._tici(None, params) is True

  def _mici(self, long: bool | None, params: FakeParams):
    page = object.__new__(mici_driving.DrivingLayoutMici)
    btn = mock.MagicMock()
    vars(page).update(_initial_cruise_speed=mock.MagicMock(), _experimental_btn=btn, _personality_toggle=mock.MagicMock(),
                      _accel_personality_toggle=mock.MagicMock(), _refresh_toggles=(("ExperimentalMode", btn),))
    state = car_state(long)
    state.params = params
    with mock.patch.object(mici_driving, "ui_state", state):
      page._update_toggles()
    return btn.set_checked.call_args_list[-1].args[0]

  def test_mici_settings(self):
    params = FakeParams()
    assert self._mici(False, params) is False
    assert params.removed == [] and params.values["ExperimentalMode"]
    assert self._mici(True, params) is True

  def test_tici_home_button(self):
    button = object.__new__(exp_mode_button.ExperimentalModeButton)
    button.params = cast(Any, FakeParams())
    for long, shown in ((False, False), (True, True), (None, True)):
      with mock.patch.object(exp_mode_button, "ui_state", car_state(long)):
        assert button._read() is shown, long
