"""TOP additions to the comma four (mici) onroad HUD, sized for the small screen.

- speed limit sign top right (round sign in metric, US style in imperial) with the offset bubble,
  red when over the limit in warning mode, the upcoming limit below it and the speed limit assist arrow
- where the speed cameras are known (Taiwan): that sign with the limit of the one ahead and how far it is, until it's passed, and no
  sign without one (SpeedLimitSign), but for a moment the limit the assist drives at after it changed; the average speed in 區間測速
- the place ahead where cameras fine for something else, 闖紅燈 or 車距: a box of its own, below the sign and its box
- V-TSC / M-TSC / N-TSC chips next to the sign, blinking while they slow the car down
- blinker (green) / blind spot (yellow) strips on the left and right edge
- the acceleration personality's gauge left of the torque bar, right of it beside the navigation panel (a tap changes it:
  augmented_road_view.py)
- the traffic ahead on the freeway (freeway_traffic.py) in the set speed's place while that isn't shown; beside the navigation
  panel below the speed limit sign
- steering wheel icon in teal while lateral only (ALKA) is active, upstream dims it when disengaged

State comes from TopOnroadState, shared with the comma 3/3X HUD.
"""
import math
import time

import raylib_nb as rl
from openpilot.selfdrive.ui.mici.onroad.hud_renderer import HudRenderer
from openpilot.selfdrive.ui.onroad.freeway_traffic import countdown_text, draw_freeway_lines, freeway_box
from openpilot.selfdrive.ui.onroad.top_state import TopOnroadState, AssistState, SPEED_LIMIT_MODE_WARNING, TICKET_AMBER, nearbyint
from openpilot.selfdrive.ui.ui_state import ui_state, UIStatus
from openpilot.system.ui.lib.application import gui_app, FontWeight
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.text_measure import measure_text_cached

MARGIN = 14
SIGN_SIZE = 64            # metric sign diameter, imperial sign height
SIGN_WIDTH_IMPERIAL = 52
OFFSET_SIZE = 28
AHEAD_HEIGHT = 44
BOX_MARGIN = 4            # the box below the sign, from the camera's edge and from the chips
CHIP_WIDTH = 70
CHIP_HEIGHT = 24

RED = rl.Color(230, 20, 20, 255)
STRETCH_RED = rl.Color(255, 92, 92, 255)  # on a dark box
NOTE_GREY = rl.Color(190, 190, 190, 255)
BLACK = rl.Color(0, 0, 0, 255)
GREEN = rl.Color(0, 255, 0, 255)
OVERRIDE_GREY = rl.Color(0x91, 0x9b, 0x95, 0xf1)
ALKA_TEAL = rl.Color(0x6f, 0xc0, 0xc9, 230)

CHIP_GAP = 22             # from the sign: clear of the offset bubble on its top left corner
CHIP_GAP_ASSIST = 44      # and of the assist arrow
TOP_LEFT_X, TOP_LEFT_GAP = 17, 8  # the set speed's left edge (HudRenderer), what's kept clear right of it
# the camera beside the navigation panel (536 - PANEL_WIDTH), and its torque bar: clear of the steering wheel left of it
NARROW_WIDTH = 400
NARROW_TORQUE_BAR_WIDTH = 200

# the acceleration personality's gauge: the picture's size, and beside the navigation panel, where the steering wheel is left of
# the torque bar. Clear of the bar at any torque (it grows upwards) and of the confidence ball on the right
ACCEL_SIZE, ACCEL_SIZE_NARROW = (84, 58), (64, 44)
ACCEL_MARGIN_X, ACCEL_MARGIN_Y = 4, 10

# the freeway ahead: the text's size, and beside the navigation panel, between the limit ahead and the bottom's icons
FREEWAY_SIZE, FREEWAY_SIZE_NARROW = 22, 17
FREEWAY_Y, FREEWAY_X_NARROW, FREEWAY_Y_NARROW = 12, 8, 128

EDGE_WIDTH = 26
BLINKER_COLOR = rl.Color(0, 255, 0, 200)
BSM_COLOR = rl.Color(255, 220, 0, 220)
BLINK_STD = 0.4   # s
BLINK_FAST = 0.2  # s, blinker towards a car in the blind spot


class _EdgeBlink:
  def __init__(self):
    self._start = 0.0

  def color(self, blinker: bool, bsm: bool) -> "rl.Color | None":
    now = time.monotonic()
    if not blinker and not bsm:
      self._start = now
      return None
    if not blinker:
      return BSM_COLOR
    period = BLINK_FAST if bsm else BLINK_STD
    if int((now - self._start) / period) % 2 == 0:
      return None
    return BSM_COLOR if bsm else BLINKER_COLOR


class TopHudRendererMici(TopOnroadState, HudRenderer):
  def __init__(self):
    super().__init__()
    self._init_top_state()
    self._font_display_regular = gui_app.font(FontWeight.DISPLAY_REGULAR)
    self._edge_left = _EdgeBlink()
    self._edge_right = _EdgeBlink()

  def _update_state(self) -> None:
    super()._update_state()
    self._update_top_state()

  def _render(self, rect: rl.Rectangle) -> None:
    self._draw_edges(rect)
    super()._render(rect)

    # alerts cover the top of the screen
    self._sign_bottom: float | None = None  # of the sign and the box below it, None without
    if self._can_draw_top_icons and (self.is_cruise_available or self._camera_shown() or self.ticket_ahead):
      sign_rect = self._draw_speed_limit(rect) if self.is_cruise_available or self._camera_shown() else None
      if self.ticket_ahead:
        sign_rect = self._draw_ticket(rect)
      # beside the navigation panel the set speed takes their place for the moment it's shown, as the driver's face does
      if self.is_cruise_available and not (self._narrow(rect) and self.drawing_top_icons()):
        self._draw_scc_chips(rect, sign_rect)
    self._accel_box = None
    if self._can_draw_top_icons:
      self._draw_accel_personality(rect)
      covered = self._narrow(rect) and self._sign_bottom is not None and self._sign_bottom > rect.y + FREEWAY_Y_NARROW
      if self.freeway and not self.drawing_top_icons() and not covered:  # the set speed takes its place for the moment it's shown
        draw_freeway_lines(*self._freeway_box(rect))

  # *** where things are ***

  @staticmethod
  def _narrow(rect: rl.Rectangle) -> bool:
    return rect.width < NARROW_WIDTH

  def _camera_shown(self) -> bool:
    """the camera ahead or 區間測速 in the sign's place"""
    return self.speed_limit_assist_state != AssistState.preActive and \
      (self.camera_sign_shown() or (self.stretch_shown() and not (self.road_sign_shown() and self.is_cruise_available)))

  def _sign_shown(self) -> bool:
    return self._camera_shown() or (self.is_cruise_available and (self.speed_limit_assist_state == AssistState.preActive or
                                                                 self.road_sign_shown() or self.assist_limit_new()))

  def _sign_rect(self, rect: rl.Rectangle) -> rl.Rectangle:
    width = SIGN_SIZE if ui_state.is_metric else SIGN_WIDTH_IMPERIAL
    return rl.Rectangle(rect.x + rect.width - MARGIN - width, rect.y + MARGIN, width, SIGN_SIZE)

  def _chips_right(self, rect: rl.Rectangle, sign_rect: "rl.Rectangle | None") -> float:
    if sign_rect is None:
      return rect.x + rect.width - MARGIN
    return sign_rect.x - (CHIP_GAP_ASSIST if self.speed_limit_assist_state == AssistState.preActive else CHIP_GAP)

  def _top_left_width(self, rect: rl.Rectangle) -> float:
    left = self._chips_right(rect, self._sign_rect(rect) if self._sign_shown() or self.ticket_ahead else None)
    if not self._narrow(rect) and (self.scc_vision_enabled or self.scc_map_enabled or self.scc_nav_enabled):
      left -= CHIP_WIDTH
    return left - rect.x - TOP_LEFT_X - TOP_LEFT_GAP

  def _torque_bar_rect(self, rect: rl.Rectangle) -> rl.Rectangle:
    if not self._narrow(rect):
      return rect
    return rl.Rectangle(rect.x + (rect.width - NARROW_TORQUE_BAR_WIDTH) / 2, rect.y, NARROW_TORQUE_BAR_WIDTH, rect.height)

  def _accel_rect(self, rect: rl.Rectangle) -> rl.Rectangle:
    width, height = ACCEL_SIZE_NARROW if self._narrow(rect) else ACCEL_SIZE
    x = rect.x + rect.width - ACCEL_MARGIN_X - width if self._narrow(rect) else rect.x + ACCEL_MARGIN_X
    return rl.Rectangle(x, rect.y + rect.height - ACCEL_MARGIN_Y - height, width, height)

  def _freeway_box(self, rect: rl.Rectangle):
    if self._narrow(rect):
      return freeway_box(self.freeway, rect.x + FREEWAY_X_NARROW, FREEWAY_SIZE_NARROW, rect.width - 2 * FREEWAY_X_NARROW, self._font_bold,
                         self._font_semi_bold, top=rect.y + FREEWAY_Y_NARROW)
    return freeway_box(self.freeway, rect.x + TOP_LEFT_X, FREEWAY_SIZE, self._top_left_width(rect), self._font_bold, self._font_semi_bold,
                       top=rect.y + FREEWAY_Y)

  # *** acceleration personality ***

  def _draw_accel_personality(self, rect: rl.Rectangle) -> None:
    name = self.accel_personality_name()
    if name is None or not ui_state.driving_personalities_ui_wheel:
      return
    if not self._narrow(rect) and self._chestnut_alpha_filter.x > 1e-2:  # the external GPU's icon, there for a moment
      return
    r = self._accel_box = self._accel_rect(rect)
    rl.draw_texture_v(gui_app.texture(f"icons_mici/onroad/accel_{name}.png", int(r.width), int(r.height)), rl.Vector2(r.x, r.y), rl.WHITE)

  # *** helpers ***

  def _text_in_rect(self, font: rl.Font, text: str, size: float, r: rl.Rectangle, color: rl.Color) -> None:
    sz = measure_text_cached(font, text, int(size))
    rl.draw_text_ex(font, text, rl.Vector2(r.x + (r.width - sz.x) / 2, r.y + (r.height - sz.y) / 2), size, 0, color)

  # *** blinker / blind spot ***

  def _draw_edges(self, rect: rl.Rectangle) -> None:
    left = self._edge_left.color(self.turn_signal_left, self.blind_spot_left)
    right = self._edge_right.color(self.turn_signal_right, self.blind_spot_right)
    if left is not None:
      rl.draw_rectangle_gradient_h(int(rect.x), int(rect.y), EDGE_WIDTH, int(rect.height), left, rl.BLANK)
    if right is not None:
      rl.draw_rectangle_gradient_h(int(rect.x + rect.width - EDGE_WIDTH), int(rect.y), EDGE_WIDTH, int(rect.height), rl.BLANK, right)

  # *** ALKA steering wheel ***

  def _draw_steering_wheel(self, rect: rl.Rectangle) -> None:
    if not (ui_state.alka_active and ui_state.status == UIStatus.DISENGAGED and not self._show_wheel_critical):
      super()._draw_steering_wheel(rect)
      return

    # same place and rotation as upstream's wheel (bottom center of rect), in teal and not dimmed: lateral is active
    wheel_txt = self._txt_wheel
    pos_x = int(rect.x + rect.width / 2)
    pos_y = int(rect.y + rect.height - 10 - wheel_txt.height / 2)
    rotation = -ui_state.sm['carState'].steeringAngleDeg * self._wheel_angle_filter.update(ui_state.started and
                                                                                            ui_state.received_since_started('carState'))
    rl.draw_texture_pro(wheel_txt, rl.Rectangle(0, 0, wheel_txt.width, wheel_txt.height),
                        rl.Rectangle(pos_x, pos_y, wheel_txt.width, wheel_txt.height),
                        rl.Vector2(wheel_txt.width / 2, wheel_txt.height / 2), rotation, ALKA_TEAL)

  # *** speed limit ***

  def _draw_speed_limit(self, rect: rl.Rectangle) -> "rl.Rectangle | None":
    sign_rect = self._sign_rect(rect)
    if self._camera_shown():
      self._speed_limit_assist_frame = 0
      self._draw_sign(sign_rect, self.camera_limit_text(), RED if self.camera_overspeed() else OVERRIDE_GREY if self.camera_limit_stale() else BLACK)
      if self.camera_sign_shown():
        self._draw_sign_box(sign_rect, countdown_text(self.camera_distance), self.camera_text())
      else:
        self._draw_stretch(sign_rect)
      return sign_rect

    if self.speed_limit_assist_state == AssistState.preActive:
      self._speed_limit_assist_frame += 1
      show = self._pulse(self._speed_limit_assist_frame)
      self._sign_bottom = sign_rect.y + SIGN_SIZE  # it blinks there: what's below it stays where it is
      self._draw_assist_arrow(sign_rect)
    else:
      self._speed_limit_assist_frame = 0
      show = self._sign_shown()

    if show:
      self._draw_road_sign(sign_rect)
    if self.speed_limit_assist_state == AssistState.preActive:  # what's ahead all the same, and doesn't blink
      if self.camera_sign_shown():
        over = STRETCH_RED if self.camera_overspeed() else NOTE_GREY
        self._draw_sign_box(sign_rect, countdown_text(self.camera_distance), self.camera_text_and_limit(), over)
      elif self.stretch_shown():
        self._draw_stretch(sign_rect, own_sign=False)
      return sign_rect
    if not show:
      return None
    if self.stretch_shown():
      self._draw_stretch(sign_rect, own_sign=False)
    elif self.show_speed_limit_ahead():
      self._draw_sign_box(sign_rect, str(nearbyint(self.speed_limit_ahead)), self._ahead_distance_text())
    return sign_rect

  def _draw_road_sign(self, sign_rect: rl.Rectangle) -> None:
    warning = ui_state.speed_limit_mode >= SPEED_LIMIT_MODE_WARNING
    if warning and self.speed_limit_overspeed():
      text_color = RED
    elif self.speed_limit_stale():
      text_color = OVERRIDE_GREY
    else:
      text_color = BLACK
    self._draw_sign(sign_rect, self.speed_limit_text(), text_color)

    offset = self.speed_limit_offset_text()
    if offset:
      bubble = rl.Vector2(sign_rect.x + 2, sign_rect.y + 4)
      rl.draw_circle_v(bubble, OFFSET_SIZE / 2 + 2, rl.Color(77, 77, 77, 255))
      rl.draw_circle_v(bubble, OFFSET_SIZE / 2, BLACK)
      self._text_in_rect(self._font_bold, offset, 13 if len(offset) >= 3 else 15,
                         rl.Rectangle(bubble.x - OFFSET_SIZE / 2, bubble.y - OFFSET_SIZE / 2, OFFSET_SIZE, OFFSET_SIZE), rl.WHITE)

  def _draw_ticket(self, rect: rl.Rectangle) -> rl.Rectangle:
    """what else than the speed is fined for ahead, and how far that is. The sign's place, there or not"""
    sign_rect = self._sign_rect(rect)
    top = sign_rect.y if self._sign_bottom is None else self._sign_bottom + BOX_MARGIN
    self._draw_sign_box(sign_rect, countdown_text(self.ticket_distance), self.ticket_text(), TICKET_AMBER, top)
    return sign_rect

  def _draw_sign(self, sign_rect: rl.Rectangle, text: str, text_color: rl.Color) -> None:
    width = sign_rect.width
    self._sign_bottom = sign_rect.y + SIGN_SIZE
    if ui_state.is_metric:
      center = rl.Vector2(sign_rect.x + width / 2, sign_rect.y + SIGN_SIZE / 2)
      rl.draw_circle_v(center, SIGN_SIZE / 2, RED)
      rl.draw_circle_v(center, SIGN_SIZE / 2 * 0.76, rl.WHITE)
      self._text_in_rect(self._font_bold, text, 22 if len(text) >= 3 else 28, sign_rect, text_color)
    else:
      rl.draw_rectangle_rounded(sign_rect, 0.3, 8, rl.WHITE)
      inner = rl.Rectangle(sign_rect.x + 3, sign_rect.y + 3, sign_rect.width - 6, sign_rect.height - 6)
      rl.draw_rectangle_rounded_lines_ex(inner, 0.3, 8, 2, BLACK)
      label = tr("LIMIT")
      label_w = measure_text_cached(self._font_semi_bold, label, 12).x
      rl.draw_text_ex(self._font_semi_bold, label, rl.Vector2(inner.x + inner.width - label_w - 3, inner.y + 3), 12, 0, BLACK)
      self._text_in_rect(self._font_bold, text, 22 if len(text) >= 3 else 26, rl.Rectangle(inner.x, inner.y + 14, inner.width, inner.height - 14),
                         text_color)

  def _draw_sign_box(self, sign_rect: rl.Rectangle, value: str, note: str, note_color: rl.Color = NOTE_GREY, top: float | None = None) -> None:
    """a box below the sign (or from top on): a value, and a smaller line below it"""
    size, most = 22, sign_rect.width + MARGIN - BOX_MARGIN + CHIP_GAP - BOX_MARGIN  # from the edge to the chips left of the sign
    while size > 14 and measure_text_cached(self._font_bold, value, size).x + 10 > most:
      size -= 1
    note_size = 14
    while top is not None and note_size > 10 and measure_text_cached(self._font_medium, note, note_size).x + 10 > most:
      note_size -= 1  # beside the chips when there's no sign
    width = max(68, measure_text_cached(self._font_bold, value, size).x + 10, measure_text_cached(self._font_medium, note, note_size).x + 10)
    x = min(sign_rect.x + sign_rect.width / 2 - width / 2, sign_rect.x + sign_rect.width + MARGIN - BOX_MARGIN - width)
    box = rl.Rectangle(x, sign_rect.y + SIGN_SIZE + 6 if top is None else top, width, AHEAD_HEIGHT)
    self._sign_bottom = box.y + box.height
    rl.draw_rectangle_rounded(box, 0.3, 8, rl.Color(0, 0, 0, 180))
    self._text_in_rect(self._font_bold, value, size, rl.Rectangle(box.x, box.y + 2, box.width, 24), rl.WHITE)
    self._text_in_rect(self._font_medium, note, note_size, rl.Rectangle(box.x, box.y + 25, box.width, 16), note_color)

  def _draw_stretch(self, sign_rect: rl.Rectangle, own_sign: bool = True) -> None:
    """區間測速, below the sign as before its start: what's left of it, counted down to its end, and the average speed so far. own_sign:
    the sign is its own, red when the car is too fast now. Not the road's: then this is"""
    over = self.stretch_overspeed() or (not own_sign and self.camera_overspeed())
    self._draw_sign_box(sign_rect, countdown_text(self.stretch_left), tr("AVG {}").format(self.stretch_average_text(own_sign)),
                        STRETCH_RED if over else rl.WHITE)

  def _draw_assist_arrow(self, sign_rect: rl.Rectangle) -> None:
    up = self.assist_arrow_up(self.set_speed * (1.0 if ui_state.is_metric else 0.621371))
    if up is None:
      return
    fps = max(gui_app.target_fps, 1)
    bounce = 5 * math.sin(self._speed_limit_assist_frame * 2.0 * math.pi / fps)
    cx = sign_rect.x - 22
    cy = sign_rect.y + SIGN_SIZE / 2 + (bounce if up else -bounce)
    color = rl.Color(255, 255, 255, 230)
    # raylib_nb binds no draw_triangle: a three point fan is the triangle (counter-clockwise, as raylib wants)
    if up:
      points = [rl.Vector2(cx, cy - 12), rl.Vector2(cx - 11, cy + 8), rl.Vector2(cx + 11, cy + 8)]
    else:
      points = [rl.Vector2(cx - 11, cy - 8), rl.Vector2(cx, cy + 12), rl.Vector2(cx + 11, cy - 8)]
    rl.draw_triangle_fan(points, len(points), color)

  # *** smart cruise control ***

  def _draw_scc_chips(self, rect: rl.Rectangle, sign_rect: "rl.Rectangle | None") -> None:
    right = self._chips_right(rect, sign_rect)
    y = rect.y + MARGIN
    chips = (("V-TSC", self.scc_vision_enabled, self.scc_vision_active, "_scc_vision_frame"),
             ("M-TSC", self.scc_map_enabled, self.scc_map_active, "_scc_map_frame"),
             ("N-TSC", self.scc_nav_enabled, self.scc_nav_active, "_scc_nav_frame"))  # TOP: the navigation route's turns
    for text, enabled, active, frame_attr in chips:
      frame = getattr(self, frame_attr)
      setattr(self, frame_attr, frame + 1 if active else 0)
      if not enabled:
        continue
      if not active or self._pulse(frame):
        chip = rl.Rectangle(right - CHIP_WIDTH, y, CHIP_WIDTH, CHIP_HEIGHT)
        rl.draw_rectangle_rounded(chip, 0.4, 8, OVERRIDE_GREY if self.long_override else GREEN)
        self._text_in_rect(self._font_bold, text, 16, chip, rl.Color(0, 0, 0, 220))
      y += CHIP_HEIGHT + 6
