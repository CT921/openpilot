"""TOP: the V-TSC / M-TSC badges right of the current speed, clear of the speed limit sign, the speed and the top-right
button, with or without the navigation panel (it narrows the camera's part: left of the speed they ran into the sign)"""
import math
from types import SimpleNamespace
from typing import Any, cast
import unittest
from unittest import mock

import raylib_nb as rl
from openpilot.cereal import log
from openpilot.selfdrive.ui.onroad.hud_renderer import UI_CONFIG
from openpilot.selfdrive.ui.onroad import augmented_road_view as arv
from openpilot.selfdrive.ui.onroad import top_hud, top_state
from openpilot.selfdrive.ui.onroad.top_hud import SCC_BADGE_ORDERS, SCC_BADGE_WIDTH, scc_badge_rect
from openpilot.selfdrive.ui.onroad.top_navigation import split_rect

SCREEN = rl.Rectangle(0, 0, 2160, 1080)  # comma 3/3X
BORDER = 30  # augmented_road_view's UI_BORDER_SIZE
SPEED_HALF = 0.7 * 176 * 3 / 2  # three digits at the current speed's 176 px, wider than Inter Bold's (measured at runtime)
BADGE_HEIGHT = 52  # 42 px text + 10


def overlap(a: rl.Rectangle, b: rl.Rectangle) -> bool:
  return a.x < b.x + b.width and b.x < a.x + a.width and a.y < b.y + b.height and b.y < a.y + a.height


class TestSccBadges(unittest.TestCase):
  def test_clear_of_the_rest(self):
    for shown in (False, True):
      camera, panel = split_rect(SCREEN, shown)
      assert (panel is not None) == shown
      hud = rl.Rectangle(camera.x + BORDER, camera.y + BORDER, camera.width - 2 * BORDER, camera.height - 2 * BORDER)
      center = hud.x + hud.width / 2
      for metric in (True, False):  # top_hud._sign_rect
        sign = rl.Rectangle(hud.x + (280 if metric else 272), hud.y + 45, 200 if metric else 172, 204)
        button_x = hud.x + hud.width - UI_CONFIG.border_size - UI_CONFIG.button_size
        road_name_bottom = hud.y - 4 + 60
        badges = [scc_badge_rect(hud, SPEED_HALF, y, BADGE_HEIGHT) for y in SCC_BADGE_ORDERS]  # V-, M-, N-TSC
        for badge in badges:
          assert badge.width == SCC_BADGE_WIDTH
          assert not overlap(badge, sign), (shown, metric)
          assert badge.x > center + SPEED_HALF  # right of three digits of speed
          assert badge.x + badge.width < button_x  # left of the top-right button
          assert badge.y > road_name_bottom  # under the road name
        assert all(not overlap(a, b) for i, a in enumerate(badges) for b in badges[i + 1:])
        unit = rl.Rectangle(center - 90, 290 - 40, 180, 80)  # the speed's unit under its digits (hud_renderer)
        assert not any(overlap(b, unit) for b in badges)
        assert badges[2].y + badges[2].height < hud.y + 350  # above the turn signals
    # the same spot beside the speed with and without the panel (raylib's floats are 32 bits: not exactly)
    a = scc_badge_rect(rl.Rectangle(0, 0, 2000, 1000), SPEED_HALF, -70, BADGE_HEIGHT)
    b = scc_badge_rect(rl.Rectangle(0, 0, 1400, 1000), SPEED_HALF, -70, BADGE_HEIGHT)
    assert math.isclose(a.x - 1000, b.x - 700, abs_tol=0.01) and math.isclose(a.y, b.y, abs_tol=0.01)


  def test_which_badges(self):
    # TOP: N-TSC with V-TSC and M-TSC, V-, M-, N- from the top whichever are shown, as on C4 (with V-TSC off, N-TSC was
    # over M-TSC); blinking while it slows down
    assert list(SCC_BADGE_ORDERS) == sorted(SCC_BADGE_ORDERS)
    drawn = []
    hud = SimpleNamespace(_scc_vision_frame=0, _scc_map_frame=0, _scc_nav_frame=0, _pulse=lambda frame: frame % 2 == 0,
                          _draw_scc_badge=lambda rect, y, text: drawn.append((text, y)))
    vars(hud).update(scc_vision_enabled=False, scc_vision_active=False, scc_map_enabled=False, scc_map_active=False,
                     scc_nav_enabled=True, scc_nav_active=False)
    top_hud.TopHudRenderer._draw_scc_badges(cast(top_hud.TopHudRenderer, hud), SCREEN)
    assert drawn == [("N-TSC", SCC_BADGE_ORDERS[0])]  # alone: the first spot
    drawn.clear()
    hud.scc_map_enabled = True
    top_hud.TopHudRenderer._draw_scc_badges(cast(top_hud.TopHudRenderer, hud), SCREEN)
    assert drawn == [("M-TSC", SCC_BADGE_ORDERS[0]), ("N-TSC", SCC_BADGE_ORDERS[1])]
    drawn.clear()
    hud.scc_vision_enabled = True
    top_hud.TopHudRenderer._draw_scc_badges(cast(top_hud.TopHudRenderer, hud), SCREEN)
    assert drawn == [("V-TSC", SCC_BADGE_ORDERS[0]), ("M-TSC", SCC_BADGE_ORDERS[1]), ("N-TSC", SCC_BADGE_ORDERS[2])]
    hud.scc_nav_active = True
    shown = []
    for _ in range(4):
      drawn.clear()
      top_hud.TopHudRenderer._draw_scc_badges(cast(top_hud.TopHudRenderer, hud), SCREEN)
      shown.append(any(text == "N-TSC" for text, _ in drawn))
    assert shown == [True, False, True, False]  # blinking


class TestAccelPersonality(unittest.TestCase):
  def _draw(self, rect, rhd, name="eco"):
    hud = SimpleNamespace(right_hand_dm=rhd, accel_personality_name=lambda: name)
    hud._personality_center = lambda r: top_hud.TopHudRenderer._personality_center(cast(top_hud.TopHudRenderer, hud), r)
    app = mock.Mock(texture=mock.Mock(return_value=SimpleNamespace(width=194, height=128)))
    with mock.patch.object(top_hud, "gui_app", app), mock.patch.object(top_hud.rl, "draw_texture_v") as draw:
      top_hud.TopHudRenderer._draw_accel_personality(cast(top_hud.TopHudRenderer, hud), rect)
    if not draw.called:
      return None
    assert app.texture.call_args.args == (f"icons/accel_{name}.png",)
    pos = draw.call_args.args[1]
    assert (hud._accel_box.x, hud._accel_box.y, hud._accel_box.width, hud._accel_box.height) == (pos.x, pos.y, 194, 128)  # what a tap goes by
    return rl.Rectangle(pos.x, pos.y, 194, 128), hud._personality_center(rect)

  def test_beside_the_driving_personality(self):
    for shown in (False, True):
      camera, _ = split_rect(SCREEN, shown)
      hud = rl.Rectangle(camera.x + BORDER, camera.y + BORDER, camera.width - 2 * BORDER, camera.height - 2 * BORDER)
      for rhd in (False, True):
        drawn = self._draw(hud, rhd)
        assert drawn is not None
        gauge, center = drawn
        distance = rl.Rectangle(center.x - 188 / 2, center.y - 122 / 2, 188, 122)
        assert gauge.y + gauge.height == distance.y + distance.height and gauge.x + gauge.width + top_hud.ACCEL_GAP == distance.x, (shown, rhd)
        face = 30 + 192  # driver_state.py: the driver monitoring icon in the corner on the driver's side, both icons beside it
        assert distance.x + distance.width <= hud.x + hud.width - (face if rhd else 0), (shown, rhd)
        assert gauge.x > hud.x + (0 if rhd else face), (shown, rhd)
        assert gauge.y > hud.y + hud.height / 2 + 142 / 2 and gauge.y + gauge.height < hud.y + hud.height, (shown, rhd)  # under the turn signals

  def test_none(self):
    assert self._draw(SCREEN, False, None) is None

  def test_tap(self):
    # the icon's or the gauge's before the map's double tap, whose right third they are on, and the sidebar
    view = cast(Any, arv.AugmentedRoadView.__new__(arv.AugmentedRoadView))
    for button, on_map, icon, gauge, after_it in ((False, False, True, False, 0), (False, False, False, True, 0), (False, False, False, False, 3),
                                                  (True, False, True, True, 0), (False, True, True, True, 0)):
      hud = mock.Mock(user_interacting=lambda button=button: button, on_personality=mock.Mock(return_value=icon),
                      on_accel_personality=mock.Mock(return_value=gauge))
      after = mock.Mock(return_value=False)
      view.__dict__.update(_hud_renderer=hud, _navigation=mock.Mock(road_level=mock.Mock(tap=lambda pos, on_map=on_map: on_map)),
                           _handle_map_tap=after, _handle_double_tap=after, _click_callback=after)
      view._handle_mouse_press(SimpleNamespace(x=1700, y=950))
      assert hud.on_personality.called == (not button and not on_map) and after.call_count == after_it, (button, on_map, icon, gauge)
      # what it does comes once the finger's lifted, and once
      assert not hud.tap_personality.called and not hud.tap_accel_personality.called
      release, taken = SimpleNamespace(x=1701, y=950), not button and not on_map
      for _ in range(2):
        view._handle_mouse_release(release)
        for tap, its in ((hud.tap_personality, icon), (hud.tap_accel_personality, gauge and not icon)):
          assert tap.call_args_list == ([mock.call(release, arv.PERSONALITY_TAP_MARGIN)] if taken and its else []), (button, on_map, icon, gauge)
    assert 2 * arv.PERSONALITY_TAP_MARGIN <= top_hud.ACCEL_GAP  # one isn't the other's


class TestDrivingPersonality(unittest.TestCase):
  RELAXED, STANDARD, AGGRESSIVE = 2, 1, 0

  def setUp(self):
    self.hud = cast(Any, top_hud.TopHudRenderer.__new__(top_hud.TopHudRenderer))
    self.hud.__dict__.update(right_hand_dm=False, personality=self.STANDARD, _font_bold=None, _last_personality=None, _personality_changed_t=-100.,
                             _personality_box=None, _personality_tapped=None)
    self.now, self.put = 100., mock.Mock()
    self.state = SimpleNamespace(started=True, has_longitudinal_control=True, params=SimpleNamespace(put=self.put))
    self.texts, self.pictures = [], []
    app = mock.Mock(texture=lambda name: self.pictures.append(name) or SimpleNamespace(width=188, height=122))
    for patch in (mock.patch.multiple(top_hud, ui_state=self.state, gui_app=app, tr=lambda t: t, measure_text_cached=lambda *a: rl.Vector2(100, 40)),
                  mock.patch.object(top_hud.time, "monotonic", lambda: self.now),
                  mock.patch.multiple(top_hud.rl, draw_texture_v=mock.Mock(), draw_text_ex=lambda font, text, *a: self.texts.append(text))):
      patch.start()
      self.addCleanup(patch.stop)

  def _shown(self):
    self.texts.clear()
    self.pictures.clear()
    self.hud._draw_personality(SCREEN)
    return [*self.texts, *self.pictures]

  def test_tap(self):
    center = self.hud._personality_center(SCREEN)
    on, close, off = (SimpleNamespace(x=center.x - dx, y=center.y) for dx in (0, 188 / 2 + 20, 188 / 2 + 30))
    margin = arv.PERSONALITY_TAP_MARGIN
    assert not self.hud.tap_personality(on, margin)  # not drawn
    assert self._shown() == ["Standard"]
    self.now += 10.
    assert self._shown() == ["standard.png"]
    assert not self.hud.tap_personality(off, margin) and not self.put.called
    # the wheel's distance button's order, on the icon and on the name in its place, before selfdrived took the one before
    for pos, value, name in ((on, self.AGGRESSIVE, "Aggressive"), (on, self.RELAXED, "Relaxed"), (close, self.STANDARD, "Standard"),
                             (on, self.AGGRESSIVE, "Aggressive")):
      assert self.hud.tap_personality(pos, margin)
      assert self.put.call_args.args == ("LongitudinalPersonality", value)
      self.hud.personality = self.RELAXED if value == self.AGGRESSIVE else self.hud.personality  # behind
      assert self._shown() == [name]  # at once
    self.hud.personality = self.AGGRESSIVE
    assert self.hud.shown_personality() == self.AGGRESSIVE
    self.hud.personality = self.STANDARD  # the wheel's button, the settings or topview since
    assert self._shown() == ["Standard"]
    self.hud.tap_personality(on, margin)
    self.now += top_hud.TAKE_S  # never taken: what it drives with
    assert self.hud.shown_personality() == self.STANDARD

  def test_pressed_and_lifted_on_it(self):
    # a finger that only comes over it, or goes off it, changes nothing: it was taken as it touched the screen
    view = cast(Any, arv.AugmentedRoadView.__new__(arv.AugmentedRoadView))
    self.hud.__dict__.update(user_interacting=lambda: False, _accel_box=None, accel_personality=None, _accel_tapped=None)
    self._shown()
    view.__dict__.update(_hud_renderer=self.hud, _navigation=mock.Mock(road_level=mock.Mock(tap=lambda pos: False)), _rect=SCREEN, _last_tap_t=0.,
                         _click_callback=None, _icon_pressed=None)
    vars(self.state).update(steering_wheel_car=True, map_always_on=False)
    on = self.hud._personality_center(SCREEN)
    off = SimpleNamespace(x=on.x - 400, y=on.y)
    with mock.patch.object(arv, "ui_state", self.state), mock.patch.object(top_state, "ui_state", self.state):
      for press, release, changed in ((on, off, False), (off, on, False), (on, on, True)):
        view._handle_mouse_press(press)
        assert not self.put.called
        view._handle_mouse_release(release)
        assert self.put.called == changed, (press, release)

  def test_no_tap(self):
    self._shown()
    on = self.hud._personality_center(SCREEN)
    for started, long, box in ((False, True, True), (True, False, True), (True, True, False)):  # the car off, its own cruise control, an alert
      self.state.started, self.state.has_longitudinal_control = started, long
      self.hud._personality_box = rl.Rectangle(on.x - 94, on.y - 61, 188, 122) if box else None
      assert not self.hud.tap_personality(on, 24) and not self.put.called, (started, long, box)

  def test_not_under_an_alert(self):
    # hidden with one: where they were isn't tapped either, nor with their setting off
    hud, on = self.hud, self.hud._personality_center(SCREEN)
    hud.__dict__.update({name: mock.Mock() for name in ("_draw_road_name", "_draw_set_speed", "_draw_scc_badges", "_draw_speed_limit",
                                                        "_draw_current_speed", "_draw_turn_signals", "_exp_button")})
    hud.__dict__.update(brake_lights=False, is_cruise_available=False, turn_signal_left=False, turn_signal_right=False, accel_personality=1,
                        _accel_box=None, _accel_tapped=None, freeway=[], camera_sign_shown=lambda: False, stretch_shown=lambda: False,
                        ticket_ahead=False)
    with mock.patch.object(top_state, "ui_state", self.state), mock.patch.object(top_hud.rl, "draw_rectangle_gradient_v"):
      for setting, alert, there in ((True, False, True), (True, True, False), (True, False, True), (False, False, False)):
        self.state.driving_personalities_ui_wheel, self.state.tim_signals, hud.hide_bottom_icons = setting, False, alert
        hud._render(SCREEN)
        assert (hud._personality_box is not None) == (hud._accel_box is not None) == there, (setting, alert)
        assert hud.tap_personality(on, 0) == there, (setting, alert)

  def test_order_of_the_wheels_button(self):
    # selfdrived's: self.personality - 1, and topview's
    assert [str(k) for k, _ in sorted(log.LongitudinalPersonality.schema.enumerants.items(), key=lambda e: e[1])] == ["aggressive", "standard", "relaxed"]
    self._shown()
    for shown in (self.RELAXED, self.STANDARD, self.AGGRESSIVE):
      self.hud.personality, self.hud._personality_tapped = shown, None
      self.hud.tap_personality(self.hud._personality_center(SCREEN), 0)
      assert self.put.call_args.args[1] == (shown - 1) % 3

  def test_no_bottom_left_corner(self):
    # it changed the driving personality on cars without the wheel's buttons, unmarked and over the driver monitoring icon
    view = cast(Any, arv.AugmentedRoadView.__new__(arv.AugmentedRoadView))
    self.hud.__dict__.update(on_accel_personality=lambda pos, margin: False, user_interacting=lambda: False)
    self._shown()
    view.__dict__.update(_hud_renderer=self.hud, _navigation=mock.Mock(road_level=mock.Mock(tap=lambda pos: False)), _rect=SCREEN, _last_tap_t=0.,
                         _click_callback=mock.Mock())
    vars(self.state).update(steering_wheel_car=False, map_always_on=False, experimental_mode_via_wheel=False)
    with mock.patch.object(arv, "ui_state", self.state):
      view._handle_mouse_press(SimpleNamespace(x=124, y=1010))
      view._handle_mouse_release(SimpleNamespace(x=124, y=1010))
    assert view._click_callback.called and not self.put.called  # the sidebar's, as the rest of the screen


if __name__ == "__main__":
  unittest.main()
