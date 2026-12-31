"""TOP: an option of another setting (Learn Turn Speeds', the local file server's, opview's) is only there while that one is on"""
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import top as tici_top
from openpilot.selfdrive.ui.layouts.settings.top_common import CURVE_SPEED_RESET, SUB_SETTINGS, TOP_TOGGLES
from openpilot.selfdrive.ui.lib.sound_volume import ALERTS
from openpilot.selfdrive.ui.mici.layouts.settings import top as mici_top

PARENTS = ("CurveSpeedLearning", "fleetmanager", "dp_dev_opview")


class Item:
  """a row or a card: its param (or title), on or off as it's shown, there or not"""
  def __init__(self, name, on=False):
    self.name, self._checked, self.value, self.click, self.there = name, on, "", None, True
    self.action_item = SimpleNamespace(get_state=lambda: self._checked, set_state=self.set_checked, set_enabled=lambda e: None)

  def set_checked(self, on):
    self._checked = on

  def set_value(self, value):
    self.value = value

  def set_click_callback(self, callback):
    self.click = callback

  def set_visible(self, visible):
    self.there = visible

  def set_enabled(self, enabled):
    pass

  def is_visible(self):
    return self.there() if callable(self.there) else self.there


class TestSubSettings(OpenpilotTestCase):
  def test_right_after_their_setting(self):
    # what appears is next to what was turned on
    params = [param for param, *_ in TOP_TOGGLES]
    assert set(SUB_SETTINGS.values()) == set(PARENTS)
    for sub, parent in SUB_SETTINGS.items():
      assert sub == CURVE_SPEED_RESET or params.index(sub) == params.index(parent) + 1

  def _check(self, shown, parents, code, curve, order):
    """shown(): the names there now. code / curve: the pairing code's and the learned speeds' button"""
    options = {"CurveSpeedLearning": [curve], "fleetmanager": order("FleetManagerPairing", code), "dp_dev_opview": order("OpviewStreamPairing", code)}
    for n in range(2 ** len(PARENTS)):
      on = {p for i, p in enumerate(PARENTS) if n >> i & 1}
      for param, item in parents.items():
        item.set_checked(param in on)  # tapped: before it's written
      names = shown()
      for parent, subs in options.items():
        if parent == "fleetmanager" and "dp_dev_opview" in on:
          subs = ["FleetManagerPairing"]  # the same code: once, with opview's
        after = names[names.index(parent) + 1:][:len(subs)]
        assert after == subs if parent in on else not set(after) & set(subs), (on, parent, names)
      assert names.count(code) == bool(on & {"fleetmanager", "dp_dev_opview"}) and names.count(curve) == ("CurveSpeedLearning" in on), on
      # the others are always there
      assert names[names.index("QuietDrive") + 1] == ALERTS
      assert [p for p in names if p not in {*SUB_SETTINGS, code, curve, ALERTS}][2:] == [p for p, *_ in TOP_TOGGLES if p not in SUB_SETTINGS]

  def test_comma_three(self):
    params = iter([param for param, *_ in TOP_TOGGLES])
    state = SimpleNamespace(engaged=False, alka_active=False, navigation_enabled=False, is_offroad=lambda: True)
    with mock.patch.multiple(tici_top, toggle_item=lambda title, desc, on, **kw: Item(next(params)), button_item=lambda title, *a, **kw: Item(title()),
                             percent_slider_item=lambda title, *a, **kw: Item(ALERTS),
                             Params=mock.MagicMock(), tr=lambda t: t, ui_state=state, Scroller=lambda items, **kw: SimpleNamespace(items=items)):
      page = tici_top.TopLayout()
    items = cast(Any, page._scroller).items
    self._check(lambda: [i.name for i in items if i.is_visible()], {p: page._toggles[p] for p in PARENTS}, "Reset Pairing Code", "Learned Turn Speeds",
                lambda sub, code: [sub, code])

  def test_comma_four(self):
    items = []
    state = SimpleNamespace(engaged=False, alka_active=False, navigation_enabled=False, is_offroad=lambda: True)
    scroller = SimpleNamespace(add_widgets=items.extend)
    with mock.patch.multiple(mici_top, BigParamControl=lambda title, param, **kw: Item(param), BigButton=lambda title, *a, **kw: Item(title),
                             VolumeButton=lambda title, param, *a, **kw: Item(param),
                             gui_app=mock.MagicMock(), Params=mock.MagicMock(), tr=lambda t: t, ui_state=state), \
         mock.patch.object(mici_top.NavScroller, "__init__", lambda self: setattr(self, "_scroller", scroller)), \
         mock.patch.object(mici_top.TopLayoutMici, "_car_value", lambda self: ""):
      page = mici_top.TopLayoutMici()
    self._check(lambda: [i.name for i in items if i.is_visible()], {p: page._toggles[p] for p in PARENTS}, "pairing code", "learned turn speeds",
                lambda sub, code: [code, sub])
    # the code on whichever of the two cards is there, and either makes a new one
    page._show_code("123456")
    cards = [i for i in items if i.name == "pairing code"]
    assert len(cards) == 2 and all(c.value == "123456" and c.click == page._pairing_reset_prompt for c in cards)
