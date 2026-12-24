"""TOP: the comma four's HUD: nothing at the top or the bottom of the camera is drawn over something else, with and without the
navigation panel, which leaves it 275 px of 536 (the set speed was under the V-TSC / M-TSC chips and the speed limit sign)"""
import itertools
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

import raylib_nb as rl

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.mici.onroad import SIDE_PANEL_WIDTH, hud_renderer, top_hud
from openpilot.selfdrive.ui.mici.onroad import navigation as nav
from openpilot.selfdrive.ui.mici.onroad.augmented_road_view import ACCEL_TAP_MARGIN, LEFT_COLUMN_WIDTH, AugmentedRoadView
from openpilot.selfdrive.ui.onroad.road_level import C4_SIZE
from openpilot.selfdrive.ui.mici.onroad.torque_bar import TORQUE_ANGLE_SPAN
from openpilot.selfdrive.ui.mici.onroad.top_hud import TopHudRendererMici
from openpilot.selfdrive.ui.onroad.top_state import SPEED_LIMIT_MODE_OFF, SPEED_LIMIT_MODE_WARNING, AssistState

WIDTH, HEIGHT = 536, 240
WIDE = rl.Rectangle(SIDE_PANEL_WIDTH, 0, WIDTH - SIDE_PANEL_WIDTH, HEIGHT)
BESIDE_MAP = rl.Rectangle(0, 0, WIDTH - nav.PANEL_WIDTH, HEIGHT)


def measure(font, text, size, spacing=0):
  """no narrower than the fonts': 1.16 (FONT_SCALE), a Chinese character a whole one, others 0.55 of it"""
  return SimpleNamespace(x=1.16 * size * sum(1. if ord(c) >= 0x2E80 else 0.55 for c in text), y=1.16 * size)


def overlap(a: rl.Rectangle, b: rl.Rectangle) -> bool:
  return a.x < b.x + b.width and b.x < a.x + a.width and a.y < b.y + b.height and b.y < a.y + a.height


class TestHudLayout(OpenpilotTestCase):
  def _draw(self, rect, metric, assist, mode, set_speed_shown, personality=None):
    """what's drawn at the top: (texts at the left, the sign with its bubble and arrow, the chips)"""
    hud = cast(Any, TopHudRendererMici.__new__(TopHudRendererMici))

    def alpha(on):
      return mock.Mock(update=mock.Mock(return_value=1. if on else 0.))
    hud.__dict__.update(
      _font_bold=None, _font_semi_bold=None, _font_display=None, _font_medium=None, _personality=personality or "", _show_personality=personality is not None,
      _set_speed_changed_time=0, _can_draw_top_icons=True, _status=mock.Mock(weight=mock.Mock(return_value=0.)), is_cruise_set=True, is_cruise_available=True,
      _set_speed_alpha_filter=alpha(set_speed_shown and personality is None), _personality_alpha_filter=alpha(set_speed_shown and personality is not None),
      _set_speed_alpha=0., set_speed=110., _torque_bar=mock.Mock(), _draw_model_source=mock.Mock(), _draw_edges=mock.Mock(),
      speed_limit_assist_state=AssistState.preActive if assist else AssistState.inactive, scc_vision_enabled=True, scc_map_enabled=True, scc_nav_enabled=True)
    texts, chips = [], []
    state = SimpleNamespace(is_metric=metric, speed_limit_mode=mode)
    with mock.patch.multiple(top_hud, ui_state=state):
      sign = hud._sign_rect(rect)
    assert sign.width == (top_hud.SIGN_SIZE if metric else top_hud.SIGN_WIDTH_IMPERIAL)
    beside = 33 if assist else 14  # the arrow, or the bubble
    group = rl.Rectangle(sign.x - beside, sign.y - 12, sign.width + beside, sign.height + 12)
    hud._draw_speed_limit = lambda r: sign if hud._sign_shown() else None

    def draw_chips(r, sign_rect):
      right = hud._chips_right(r, sign_rect)
      chips.extend(rl.Rectangle(right - top_hud.CHIP_WIDTH, r.y + top_hud.MARGIN + i * (top_hud.CHIP_HEIGHT + 6), top_hud.CHIP_WIDTH, top_hud.CHIP_HEIGHT)
                   for i in range(3))
    hud._draw_scc_chips = draw_chips

    def draw_text(font, text, pos, size, alpha, clip):
      m = measure(font, text, size)
      texts.append(rl.Rectangle(pos.x, pos.y, m.x, m.y))
    with mock.patch.multiple(hud_renderer, ui_state=state, _draw_text=draw_text, measure_text_cached=measure, tr=lambda t: t), \
         mock.patch.multiple(top_hud, ui_state=state), mock.patch.object(hud_renderer.rl, "get_time", lambda: 1.):
      hud._render(rect)
      shown = hud._sign_shown()
    return texts, group if shown else None, chips, hud._torque_bar.render.call_args.args[0]

  def test_top(self):
    for rect, metric, assist, mode, shown, name in itertools.product(
        (WIDE, BESIDE_MAP), (True, False), (False, True), (SPEED_LIMIT_MODE_OFF, SPEED_LIMIT_MODE_WARNING), (False, True), (None, "aggressive", "積極")):
      case = (rect.width, metric, assist, mode, shown, name)
      texts, sign, chips, _ = self._draw(rect, metric, assist, mode, shown, name)
      assert bool(texts) == shown, case
      # the set speed fills the narrow camera's top for its 2.5 s: the chips are back after them
      assert bool(chips) == (rect is WIDE or not shown), case
      for box in texts:
        assert box.x + box.width <= rect.x + rect.width, case
        assert sign is None or not overlap(box, sign), case
        assert not any(overlap(box, chip) for chip in chips), case
      assert sign is None or not any(overlap(chip, sign) for chip in chips), case

  def test_readable(self):
    # made smaller only as much as it has to be
    sizes = {}
    for rect in (WIDE, BESIDE_MAP):
      texts, *_ = self._draw(rect, True, False, SPEED_LIMIT_MODE_WARNING, True)
      sizes[rect.width] = round(texts[0].height / 1.16)
    assert sizes[WIDE.width] == hud_renderer.FONT_SIZES.set_speed and sizes[BESIDE_MAP.width] >= 64

  def test_accel_gauge(self):
    # clear of what's at the bottom at any torque: the bar grows upwards and is as wide, so what counts is beside it
    hud = cast(Any, TopHudRendererMici.__new__(TopHudRendererMici))
    for rect in (WIDE, BESIDE_MAP):
      gauge = hud._accel_rect(rect)
      assert rect.x <= gauge.x and gauge.x + gauge.width <= rect.x + rect.width and gauge.y + gauge.height <= HEIGHT, rect.width
      texts, sign, _, bar = self._draw(rect, True, True, SPEED_LIMIT_MODE_WARNING, True)
      assert not any(overlap(gauge, box) for box in [*texts, sign]), rect.width
      assert gauge.y > sign.y + sign.height + 6 + top_hud.AHEAD_HEIGHT, rect.width  # the next limit under the sign
      half = 1200 * 3.1416 / 180 * TORQUE_ANGLE_SPAN * bar.width / (WIDTH - SIDE_PANEL_WIDTH) / 2
      center = bar.x + bar.width / 2
      assert gauge.x + gauge.width <= center - half + 1 or gauge.x >= center + half - 1, rect.width
    assert hud._accel_rect(WIDE).x + top_hud.ACCEL_SIZE[0] < WIDTH - 42  # and of the confidence ball on the right
    assert hud._accel_rect(BESIDE_MAP).x > LEFT_COLUMN_WIDTH  # and of the steering wheel, left of the bar there

  def test_accel_gauge_shown(self):
    hud = cast(Any, TopHudRendererMici.__new__(TopHudRendererMici))
    for name, setting, gpu_icon, rect, shown in (("eco", True, 0., WIDE, True), (None, True, 0., WIDE, False), ("eco", False, 0., WIDE, False),
                                                 ("sport", True, 1., WIDE, False), ("sport", True, 1., BESIDE_MAP, True)):
      hud.accel_personality_name = lambda name=name: name
      hud._chestnut_alpha_filter = SimpleNamespace(x=gpu_icon)
      hud._accel_box = None
      app = mock.Mock()
      with mock.patch.multiple(top_hud, ui_state=SimpleNamespace(driving_personalities_ui_wheel=setting), gui_app=app), \
           mock.patch.object(top_hud.rl, "draw_texture_v") as draw:
        hud._draw_accel_personality(rect)
      assert draw.called == shown and (hud._accel_box is not None) == shown, (name, setting, gpu_icon, rect.width)
      if shown:
        assert app.texture.call_args.args == (f"icons_mici/onroad/accel_{name}.png", *(top_hud.ACCEL_SIZE if rect is WIDE else top_hud.ACCEL_SIZE_NARROW))

  def test_accel_gauge_not_under_an_alert(self):
    # nor is where it was tapped
    hud = cast(Any, TopHudRendererMici.__new__(TopHudRendererMici))
    hud.__dict__.update(is_cruise_available=False, _draw_edges=mock.Mock(), _accel_box=None, _chestnut_alpha_filter=SimpleNamespace(x=0.),
                        accel_personality_name=lambda: "eco")
    with mock.patch.multiple(top_hud, ui_state=SimpleNamespace(driving_personalities_ui_wheel=True), gui_app=mock.Mock()), \
         mock.patch.object(hud_renderer.HudRenderer, "_render"), mock.patch.object(top_hud.rl, "draw_texture_v"):
      for hud._can_draw_top_icons in (True, False, True):
        hud._render(WIDE)
        assert (hud._accel_box is not None) == hud._can_draw_top_icons

  def test_accel_gauge_tap(self):
    # pressed and let go on it. Elsewhere, or a swipe that ends on it, does what it did: the way home, the bookmark
    view = cast(Any, AugmentedRoadView.__new__(AugmentedRoadView))
    gauge, elsewhere = SimpleNamespace(x=100, y=200), SimpleNamespace(x=300, y=100)
    for press, release, on_map, tapped, home in ((gauge, gauge, False, True, False), (elsewhere, gauge, False, False, True),
                                                 (gauge, elsewhere, False, False, True), (gauge, gauge, True, False, False)):
      hud = mock.Mock(on_accel_personality=lambda pos, margin: pos is gauge, tap_accel_personality=mock.Mock(side_effect=lambda pos, margin: pos is gauge))
      view.__dict__.update(_hud_renderer=hud, _navigation=mock.Mock(road_level=mock.Mock(tap=lambda pos, on_map=on_map: on_map)),
                           _bookmark_icon=mock.Mock(interacting=lambda: False), _click_delay=None, _click_callback=mock.Mock())
      view._handle_mouse_press(press)
      view._handle_mouse_release(release)
      assert (hud.tap_accel_personality.called and release is gauge) == tapped, (press, release, on_map)
      assert view._click_callback.called == home, (press, release, on_map)
    # beside the navigation panel, its margin is clear of 高架 / 平面 on the map
    box = cast(Any, TopHudRendererMici.__new__(TopHudRendererMici))._accel_rect(BESIDE_MAP)
    assert box.x + box.width + ACCEL_TAP_MARGIN < WIDTH - nav.PANEL_WIDTH + 8 + C4_SIZE["margin"]

  def test_torque_bar_clear_of_the_wheel(self):
    wheel_right = BESIDE_MAP.x + (LEFT_COLUMN_WIDTH + hud_renderer.WHEEL_SIZE) / 2
    *_, bar = self._draw(BESIDE_MAP, True, False, SPEED_LIMIT_MODE_WARNING, False)
    half = 1200 * 3.1416 / 180 * TORQUE_ANGLE_SPAN * bar.width / (WIDTH - SIDE_PANEL_WIDTH) / 2 + 7  # and its round end
    center = bar.x + bar.width / 2
    assert center == BESIDE_MAP.x + BESIDE_MAP.width / 2 and center - half > wheel_right
    *_, bar = self._draw(WIDE, True, False, SPEED_LIMIT_MODE_WARNING, False)
    assert (bar.x, bar.width) == (WIDE.x, WIDE.width)  # upstream's without the panel
