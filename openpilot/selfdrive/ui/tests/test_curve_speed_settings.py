"""TOP: Learn Turn Speeds in the T.O.P settings, with how much it learned and resetting it (offroad) right after it"""
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import top as tici_top
from openpilot.selfdrive.ui.layouts.settings.top_common import TOP_TOGGLES, curve_speed_progress_text, reset_curve_speed
from openpilot.system.ui.widgets import DialogResult
from openpilot.top.selfdrive.controls.lib.curve_speed.learned import CALIBRATION_SAMPLES, CURVATURES, LearnedCurve


class FakeParams:
  def __init__(self, **values):
    self.values: dict[str, Any] = dict(values)

  def get_bool(self, key, block=False):
    return bool(self.values.get(key))

  def get(self, key, block=False, return_default=False):
    return self.values.get(key)

  def put_bool(self, key, value, block=False):
    self.values[key] = bool(value)

  def put(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


def learned(buckets: int) -> dict:
  curve = LearnedCurve()
  for i in range(buckets):
    for _ in range(CALIBRATION_SAMPLES):
      curve.observe(CURVATURES[i], 2.3)
  return curve.document()


class TestCurveSpeedSettings(OpenpilotTestCase):
  def test_toggle_after_map_turn_control(self):
    params = [p for p, *_ in TOP_TOGGLES]
    assert params[params.index("SmartCruiseControlMap") + 1] == "CurveSpeedLearning"
    from openpilot.selfdrive.ui.mici.layouts.settings.top import MICI_TITLES
    assert MICI_TITLES["CurveSpeedLearning"] == "learn turn speeds"

  def test_progress_and_reset(self):
    p = FakeParams()
    assert curve_speed_progress_text(cast(Params, p)) == "0%"  # nothing learned yet
    p.values["CurveSpeedLearned"] = learned(6)
    assert curve_speed_progress_text(cast(Params, p)) == "25%"
    p.values["CurveSpeedLearned"] = {"version": 7}
    assert curve_speed_progress_text(cast(Params, p)) == "-"  # can't be read: reset clears it
    reset_curve_speed(cast(Params, p))
    assert "CurveSpeedLearned" not in p.values and curve_speed_progress_text(cast(Params, p)) == "0%"
    broken = mock.MagicMock()
    broken.get.side_effect = RuntimeError
    assert curve_speed_progress_text(broken) == "-"

  def test_comma_3_reset_button(self):
    params = FakeParams(CurveSpeedLearned=learned(3))
    toggles, buttons, pushed = {}, {}, []

    def toggle_item(title, desc, state, callback=None, icon="", enabled=True):
      item = SimpleNamespace(action_item=SimpleNamespace(set_state=lambda s: None, set_enabled=lambda e: None), set_visible=lambda v: None)
      toggles[title()] = item
      return item

    def button_item(title, button_text, description=None, callback=None, enabled=True):
      item = SimpleNamespace(title=title, button_text=button_text, description=description, callback=callback, enabled=enabled,
                             set_visible=lambda v: None)
      buttons[title()] = item
      return item

    state = SimpleNamespace(engaged=False, alka_active=False, navigation_enabled=False, offroad=True)
    state.is_offroad = lambda: state.offroad
    with mock.patch.object(tici_top, "toggle_item", toggle_item), mock.patch.object(tici_top, "button_item", button_item), \
         mock.patch.object(tici_top, "percent_slider_item", mock.MagicMock()), \
         mock.patch.object(tici_top, "Params", lambda: params), mock.patch.object(tici_top, "tr", lambda t: t), \
         mock.patch.object(tici_top, "Scroller", lambda items, **kw: SimpleNamespace(items=items)), \
         mock.patch.object(tici_top, "ui_state", state), \
         mock.patch.object(tici_top.gui_app, "push_widget", pushed.append), \
         mock.patch.object(tici_top, "ConfirmDialog", lambda text, button, callback=None: SimpleNamespace(text=text, callback=callback)):
      page = tici_top.TopLayout()
      items = cast(Any, page._scroller).items
      reset = buttons["Learned Turn Speeds"]
      assert items[items.index(toggles["Learn Turn Speeds"]) + 1] is reset
      assert reset.button_text() == "RESET" and reset.description().endswith("12%")
      assert reset.enabled()
      state.offroad = False
      assert not reset.enabled()  # plannerd keeps what it learned while it runs
      state.offroad = True
      reset.callback()
      pushed[-1].callback(DialogResult.CANCEL)
      assert "CurveSpeedLearned" in params.values
      reset.callback()
      state.offroad = False  # the car started while the dialog was open
      pushed[-1].callback(DialogResult.CONFIRM)
      assert "CurveSpeedLearned" in params.values
      state.offroad = True
      reset.callback()
      pushed[-1].callback(DialogResult.CONFIRM)
      assert "CurveSpeedLearned" not in params.values and reset.description().endswith("0%")

  def test_comma_four_reset(self):
    from openpilot.selfdrive.ui.mici.layouts.settings import top as mici_top
    params = FakeParams(CurveSpeedLearned=learned(6))
    page = object.__new__(mici_top.TopLayoutMici)
    value = SimpleNamespace(text="")
    button = SimpleNamespace(set_value=lambda t: setattr(value, "text", t))
    vars(page).update(_params=params, _curve_reset_btn=button, _curve_reset_icon=None)
    pushed = []
    state = SimpleNamespace(offroad=False)
    state.is_offroad = lambda: state.offroad
    with mock.patch.object(mici_top.gui_app, "push_widget", pushed.append), mock.patch.object(mici_top, "ui_state", state), \
         mock.patch.object(mici_top, "BigConfirmationDialog", lambda title, icon, confirm, red=False: SimpleNamespace(confirm=confirm, red=red)):
      page._curve_reset_prompt()
      pushed[-1].confirm()  # the car started meanwhile: kept
      assert "CurveSpeedLearned" in params.values and value.text == "25%" and pushed[-1].red
      state.offroad = True
      page._curve_reset_prompt()
      pushed[-1].confirm()
      assert "CurveSpeedLearned" not in params.values and value.text == "0%"
