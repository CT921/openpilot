"""TOP: the settings' driving and acceleration personality are the ones in use: also after a tap on the HUD, topview or the car's
buttons changed them, before the page is opened and while it is. The acceleration's stayed as they were when the UI started"""
import contextlib
import time
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

import raylib_nb as rl
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import toggles as tici_toggles
from openpilot.selfdrive.ui.mici.layouts.settings import driving as mici_driving
from openpilot.selfdrive.ui.mici.widgets import button as mici_button
from openpilot.system.ui.widgets import list_view

DRIVING, ACCEL = "LongitudinalPersonality", "AccelPersonality"
NAMES = ("aggressive", "standard", "relaxed")


class TestPersonalitySettings(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.params = Params()
    self.now = 100.
    # the UI starts: relaxed, normal
    self._set(2, 1)
    self.updated, self.driven = False, 2
    sm = mock.MagicMock(updated={"selfdriveState": False})
    sm.__getitem__.side_effect = lambda service: SimpleNamespace(personality=NAMES[self.driven])
    self.state = mock.MagicMock(sm=sm, started=True, personality=1, params=self.params, CP=None)
    for patch in (mock.patch.object(tici_toggles, "ui_state", self.state), mock.patch.object(mici_driving, "ui_state", self.state),
                  mock.patch.object(tici_toggles, "time", SimpleNamespace(monotonic=lambda: self.now)),
                  mock.patch.object(mici_driving, "time", SimpleNamespace(monotonic=lambda: self.now))):
      patch.start()
      self.addCleanup(patch.stop)

  def _set(self, driving: int | None, accel: int | None):
    for key, value in ((DRIVING, driving), (ACCEL, accel)):
      if value is None:
        self.params.remove(key)
      else:
        self.params.put(key, value, block=True)

  def _comma_three(self):
    """the page, what its two items show, and a tap on the acceleration's button"""
    def item(title, description, buttons, button_width, callback, selected_index, **kw):
      return SimpleNamespace(action_item=list_view.MultipleButtonAction(buttons, button_width, selected_index, callback=callback))
    with mock.patch.multiple(tici_toggles, multiple_button_item=item, toggle_item=mock.MagicMock(), ListItem=mock.MagicMock(), Scroller=mock.MagicMock(),
                             InitialCruiseSpeedControl=mock.MagicMock()), mock.patch.object(list_view, "gui_app"):
      page = tici_toggles.TogglesLayout()
    driving, accel = page._long_personality_setting.action_item, page._accel_personality_setting.action_item
    accel.set_rect(rl.Rectangle(0, 0, 900, 150))

    def tap(index: int):
      accel._handle_mouse_release(cast(Any, rl.Vector2(index * (accel.button_width + list_view.RIGHT_ITEM_PADDING) + 10, 75)))
    return page, lambda: (driving.selected_button, accel.selected_button), tap

  def _comma_four(self):
    page = cast(Any, mici_driving.DrivingLayoutMici.__new__(mici_driving.DrivingLayoutMici))
    with mock.patch.object(mici_driving.NavScroller, "__init__", lambda self: setattr(self, "_scroller", mock.MagicMock())), \
         mock.patch.multiple(mici_driving, BigParamControl=mock.MagicMock(), InitialCruiseSpeedButton=mock.MagicMock(), gui_app=mock.MagicMock()), \
         mock.patch.object(mici_button.BigButton, "__init__", self._button):
      page.__init__()
    driving, accel = page._personality_toggle, page._accel_personality_toggle

    def tap(index: int):
      while accel._options.index(accel.value) != index:
        with mock.patch.object(mici_button.BigToggle, "_handle_mouse_release"):
          accel._handle_mouse_release(cast(Any, None))
    return page, lambda: (driving._options.index(driving.value), accel._options.index(accel.value)), tap

  @staticmethod
  def _button(button, text, value="", *args, **kwargs):
    # without its pictures and fonts
    vars(button).update(text=text, value=value, set_value=lambda v: setattr(button, "value", v))

  @contextlib.contextmanager
  def _page(self, make):
    self._set(2, 1)
    self.driven, self.state.personality = 2, 1
    self.state.sm.updated["selfdriveState"] = False
    with mock.patch.object(mici_driving.NavScroller, "_update_state"), mock.patch.object(mici_driving.NavScroller, "show_event"):
      page, shown, tap = make()
      assert shown() == (2, 1)
      yield page, shown, tap

  def _pages(self):
    return self._comma_three, self._comma_four

  def test_changed_before_its_opened(self):
    for make in self._pages():
      with self._page(make) as (page, shown, _):
        # relaxed to standard, which is also what the UI has until this page is drawn: no change to it
        self._set(1, 0)
        self.driven = 1
        page.show_event()
        self.state.sm.updated["selfdriveState"] = True
        page._update_state()
        assert shown() == (1, 0)
        for accel in (1, 2, 3):
          self._set(0, accel)
          self.driven = 0
          page.show_event()
          assert shown() == (0, accel)

  def test_changed_while_its_open(self):
    for make in self._pages():
      with self._page(make) as (page, shown, _):
        page.show_event()
        for started, driving, accel in ((True, 1, 2), (False, 0, 0), (True, 2, 3)):  # with the car off too: topview
          self.state.started = started
          self._set(driving, accel)
          self.now += 0.5
          page._update_state()
          self.now += 0.5
          page._update_state()
          assert shown() == (driving, accel), (started, driving, accel)

  def test_unset(self):
    # standard and stock, as they're driven with
    for make in self._pages():
      with self._page(make) as (page, shown, _):
        self._set(1, None)
        page.show_event()
        assert shown() == (1, 3)

  def test_a_tap_stays(self):
    # read again right after it: what was tapped, not what was there before it was written
    for make in self._pages():
      with self._page(make) as (page, shown, tap):
        page.show_event()
        for index in (2, 3, 0, 1):
          self.now += 1.
          tap(index)
          page._update_state()
          assert shown() == (2, index)
          for _ in range(500):  # the comma four's is written in the background, one after the other
            if self.params.get(ACCEL) == index:
              break
            time.sleep(0.01)
          self.now += 1.
          page._update_state()
          assert shown() == (2, index) and self.params.get(ACCEL) == index


if __name__ == "__main__":
  import unittest
  unittest.main()
