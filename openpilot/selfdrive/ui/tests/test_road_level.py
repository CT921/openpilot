"""TOP: 高架 / 平面 on the driving screen's map (selfdrive/ui/onroad/road_level.py)"""
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

import raylib_nb as rl

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.mici.onroad import augmented_road_view as mici_view
from openpilot.selfdrive.ui.mici.onroad import navigation as mici_nav
from openpilot.selfdrive.ui.onroad import augmented_road_view as view
from openpilot.selfdrive.ui.onroad import road_level as rlv
from openpilot.selfdrive.ui.onroad.road_level import BACKGROUND, C3_SIZE, C4_SIZE, CHOSEN, TAKEN, RoadLevelSwitch
from openpilot.system.ui.lib.multilang import TRANSLATIONS_DIR, load_translations
from openpilot.top.mapd.road_level import ELEVATED, SURFACE

AREA = rl.Rectangle(1564, 230, 572, 760)
C4_AREA = rl.Rectangle(283, 61, 245, 129)


class FakeSM(dict):
  def __init__(self, level="none", chosen=False, alive=True, frame=5):
    super().__init__(liveMapDataTOP=SimpleNamespace(roadLevel=level, roadLevelChosen=chosen))
    self.alive, self.recv_frame = {"liveMapDataTOP": alive}, {"liveMapDataTOP": frame}


def at(x, y):
  return cast(Any, SimpleNamespace(x=x, y=y))


class TestRoadLevelSwitch(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.switch = RoadLevelSwitch(**C3_SIZE)
    self.state = SimpleNamespace(sm=FakeSM(), params=object())
    self.clock = 100.
    self.rounded, self.label, self.choose = mock.Mock(), mock.Mock(), mock.Mock()
    for target, name, value in ((rlv, "ui_state", self.state), (rlv, "gui_label", self.label), (rlv, "choose", self.choose),
                                (rlv.rl, "draw_rectangle_rounded", self.rounded), (rlv, "tr", lambda t: t),
                                (rlv.time, "monotonic", lambda: self.clock), (rlv.gui_app, "font", lambda weight: None),
                                (rlv, "measure_text_cached", lambda font, text, size: SimpleNamespace(x=size * 0.6 * len(text)))):
      patch = mock.patch.object(target, name, value)
      patch.start()
      self.addCleanup(patch.stop)

  def _draw(self, sm, area=AREA):
    """(the box lit, its color), None if it isn't drawn, "framed" if it's both to choose from"""
    self.state.sm = sm
    self.rounded.reset_mock()
    self.label.reset_mock()
    self.switch.draw(area)
    if not self.label.called:
      assert not self.rounded.called
      return None
    texts = [c.args[1] for c in self.label.call_args_list]
    assert texts == ["Elevated", "Surface"]
    lit = [c.args for c in self.rounded.call_args_list[1:]]
    if len(lit) == 4:  # each a frame: a box, and the background's color in it
      for (frame, *_, color), (inside, *_, inside_color), c in zip(lit[::2], lit[1::2], self.label.call_args_list, strict=True):
        assert color is TAKEN and inside_color is BACKGROUND and c.args[3] is TAKEN
        assert c.args[0].y < frame.y < inside.y < inside.y + inside.height < frame.y + frame.height < c.args[0].y + c.args[0].height
      return "framed", None
    (box, *_, color), = lit
    middle = box.y + box.height / 2
    return next(t for t, c in zip(texts, self.label.call_args_list, strict=True)
                if c.args[0].y < middle < c.args[0].y + c.args[0].height), color

  def test_only_where_there_are_two(self):
    assert self._draw(FakeSM()) is None
    assert self._draw(FakeSM("elevated")) == ("Elevated", TAKEN)
    assert self._draw(FakeSM("surface")) == ("Surface", TAKEN)
    assert self._draw(FakeSM("surface", True)) == ("Surface", CHOSEN)
    assert self._draw(FakeSM("either")) == ("framed", None)  # not known which: neither lit
    assert self._draw(FakeSM("elevated", alive=False)) is None and self._draw(FakeSM("elevated", frame=0)) is None

  def test_place(self):
    # the higher road's box over the lower one's, in the map's bottom left corner, clear of the car in its middle
    for area, size, car in ((AREA, C3_SIZE, 26), (C4_AREA, C4_SIZE, 10)):  # half the car's marker, with its rim
      self.switch = RoadLevelSwitch(**size)
      self._draw(FakeSM("surface"), area)
      high, low = (c.args[0] for c in self.label.call_args_list)
      assert (high.x, high.width) == (low.x, low.width) == (area.x + size["margin"], size["width"]) and high.y + high.height == low.y
      assert low.y + low.height == area.y + area.height - size["margin"] and high.y > area.y
      assert high.x + high.width < area.x + area.width / 2 - car

  def test_big_enough(self):
    # C3 / C3X's screen: 2160 x 1080, about 14 x 7 cm
    assert C3_SIZE["width"] >= 230 and C3_SIZE["height"] >= 128

  def test_not_see_through(self):
    # a road name of the map's under it was read with its own words
    self._draw(FakeSM("either"))
    whole = self.rounded.call_args_list[0].args
    assert whole[3] is BACKGROUND and BACKGROUND.a == 255

  def test_text_fits(self):
    self._draw(FakeSM("surface"))
    for call in self.label.call_args_list:
      assert call.args[2] * 0.6 * len(call.args[1]) <= C3_SIZE["width"] - 2 * C3_SIZE["margin"]

  def test_tap(self):
    assert not self.switch.tap(at(AREA.x + 30, 900))  # not drawn yet
    self._draw(FakeSM("surface"))
    high, low = (c.args[0] for c in self.label.call_args_list)
    for pos in (at(high.x - 1, high.y + 5), at(high.x + high.width, high.y + 5), at(high.x + 5, high.y - 1), at(low.x + 5, low.y + low.height)):
      assert not self.switch.tap(pos)
    assert not self.choose.called
    assert self.switch.tap(at(high.x + 5, high.y + 5))
    self.choose.assert_called_once_with(self.state.params, ELEVATED)
    # shown at once, until mapd has it
    assert self._draw(FakeSM("surface")) == ("Elevated", CHOSEN)
    assert self._draw(FakeSM("elevated", True)) == ("Elevated", CHOSEN)
    assert self._draw(FakeSM("surface")) == ("Surface", TAKEN)
    assert self.switch.tap(at(low.x + 5, low.y + 5)) and self.choose.call_args.args[1] == SURFACE

  def test_not_taken(self):
    # mapd didn't take it: mapd's again after a moment, and gone with the other road
    self._draw(FakeSM("surface"))
    high = self.label.call_args_list[0].args[0]
    self.switch.tap(at(high.x, high.y))
    self.clock += rlv.TAKE_S - 0.1
    assert self._draw(FakeSM("either")) == ("Elevated", CHOSEN)
    self.clock += 0.2
    assert self._draw(FakeSM("surface")) == ("Surface", TAKEN)
    self.switch.tap(at(high.x, high.y))
    assert self._draw(FakeSM()) is None and self._draw(FakeSM("surface")) == ("Surface", TAKEN)

  def test_hidden(self):
    self._draw(FakeSM("surface"))
    high = self.label.call_args_list[0].args[0]
    self.switch.hide()
    assert not self.switch.tap(at(high.x + 5, high.y + 5))
    self._draw(FakeSM("surface"))
    self._draw(FakeSM())
    assert not self.switch.tap(at(high.x + 5, high.y + 5)) and not self.choose.called


class TestTaps(OpenpilotTestCase):
  def test_c3(self):
    # a tap on it is no tap on the map (a double tap hides that) nor the sidebar's
    level = mock.Mock(tap=mock.Mock(return_value=True))
    no_tap = lambda pos, margin: False  # noqa: E731
    hud = mock.Mock(user_interacting=lambda: False, tap_accel_personality=no_tap, tap_personality=no_tap)
    road_view = cast(Any, SimpleNamespace(_hud_renderer=hud, _navigation=SimpleNamespace(road_level=level),
                                          _handle_map_tap=mock.Mock(return_value=False), _handle_double_tap=mock.Mock(),
                                          _click_callback=mock.Mock()))
    view.AugmentedRoadView._handle_mouse_press(road_view, at(1, 1))
    assert not road_view._handle_map_tap.called and not road_view._click_callback.called
    level.tap.return_value = False
    view.AugmentedRoadView._handle_mouse_press(road_view, at(1, 1))
    assert road_view._handle_map_tap.called and road_view._click_callback.called

  def test_c4(self):
    # nor the way home
    level = mock.Mock(tap=mock.Mock(return_value=True))
    interacting = mock.Mock(return_value=True)
    road_view = cast(Any, mock.Mock(spec=mici_view.AugmentedRoadView, _navigation=SimpleNamespace(road_level=level),
                                    _bookmark_icon=SimpleNamespace(interacting=interacting), _accel_pressed=False))
    mici_view.AugmentedRoadView._handle_mouse_release(road_view, at(1, 1))
    assert level.tap.called and not interacting.called
    level.tap.return_value = False
    mici_view.AugmentedRoadView._handle_mouse_release(road_view, at(1, 1))
    assert interacting.called


class TestC4Remaining(OpenpilotTestCase):
  def test_translated(self):
    # the time left under C4's map: "21 min" in every language, C3's was translated
    instruction = SimpleNamespace(maneuverModifier="right", maneuverDistance=350., timeRemaining=1260., distanceRemaining=15400.)
    panel = cast(Any, SimpleNamespace(routing=True, map_ready=False, _texture=None, _accent=None, _draw_status=mock.Mock(),
                                      road_level=mock.Mock(shown=False), _eta_label=mock.Mock()))
    state = SimpleNamespace(sm={"navInstruction": instruction}, is_metric=True)
    per_size = [0.]
    for language, text in (("zh-CHT", "21 分鐘 · 15.4 km"), ("zh-CHS", "21 分钟 · 15.4 km"), ("en", "21 min · 15.4 km")):
      translations, _ = load_translations(TRANSLATIONS_DIR.joinpath(f"app_{language}.po"))
      with mock.patch.multiple(mici_nav, ui_state=state, gui_label=mock.Mock(), tr=lambda t, table=translations: table.get(t) or t), \
           mock.patch.multiple(mici_nav.rl, draw_rectangle_rec=mock.Mock(), draw_line_ex=mock.Mock(), draw_circle_v=mock.Mock()), \
           mock.patch.object(mici_nav.gui_app, "font", lambda weight: None), \
           mock.patch.object(mici_nav, "measure_text_cached", lambda font, t, size: SimpleNamespace(x=size * per_size[0])):
        panel._eta_label.text = text
        for per_size[0], size in ((7., mici_nav.ETA_SIZE), (8., 30), (20., mici_nav.ETA_MIN_SIZE)):  # fits, smaller to fit in 243 px, scrolls
          mici_nav.NavigationPanel._render(panel, rl.Rectangle(275, 0, 261, 240))
          panel._eta_label.set_font_size.assert_called_with(size)
      panel._eta_label.set_text.assert_called_with(text)

  def test_status_beside_the_switch(self):
    # without the map's frames what's waited for is told in its place: the switch was drawn over it
    panel = cast(Any, SimpleNamespace(routing=False, map_ready=False, _texture=None, _draw_status=mock.Mock(), road_level=RoadLevelSwitch(**C4_SIZE)))
    for level, left in (("none", 0), ("either", C4_SIZE["margin"] + C4_SIZE["width"])):
      state = SimpleNamespace(sm=FakeSM(level))
      state.sm["navInstruction"] = SimpleNamespace()
      with mock.patch.multiple(mici_nav, ui_state=state, gui_label=mock.Mock()), \
           mock.patch.multiple(rlv, ui_state=state, gui_label=mock.Mock(), measure_text_cached=lambda *a: SimpleNamespace(x=0)), \
           mock.patch.object(rlv.gui_app, "font", lambda weight: None), \
           mock.patch.multiple(rl, draw_rectangle_rec=mock.Mock(), draw_rectangle_rounded=mock.Mock()):
        mici_nav.NavigationPanel._render(panel, rl.Rectangle(275, 0, 261, 240))
      area = panel._draw_status.call_args.args[0]
      assert (area.x, area.x + area.width) == (275 + 8 + left, 275 + 261 - 8)
