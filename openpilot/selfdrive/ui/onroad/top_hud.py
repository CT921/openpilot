"""TOP additions to the onroad HUD (port of TOP's Qt hud.cc).

- brake light tint on the header, road name (mapd)
- speed limit sign (Vienna style in metric, MUTCD style in imperial) with offset bubble,
  upcoming speed limit box and the speed limit assist +/- arrows
- where the speed cameras are known (Taiwan): the sign with the limit of the one ahead and how far it is, until it's passed, and
  no sign without one (SpeedLimitSign); the average speed in 區間測速; the limit the assist drives at in the set speed's box
- the place ahead where cameras fine for something else, 闖紅燈 or 車距: a box of its own, below the sign
- Smart Cruise Control V-TSC / M-TSC / N-TSC badges, right of the current speed
- set speed colors for speed limit assist
- driving personality icon (DrivingPersonalitiesUIWheel), the acceleration personality's gauge left of it (a tap on either
  takes the next one: augmented_road_view.py)
- turn signal / blind spot animation (TimSignals)
- the traffic ahead on the freeway, above the driver monitoring icon (freeway_traffic.py)
"""
import math
import time

import raylib_nb as rl
from openpilot.selfdrive.ui.onroad.freeway_traffic import countdown_text, draw_freeway_lines, freeway_box
from openpilot.selfdrive.ui.onroad.hud_renderer import HudRenderer, UI_CONFIG, FONT_SIZES, COLORS, CRUISE_DISABLED_CHAR
from openpilot.selfdrive.ui.onroad.top_state import TopOnroadState, AssistState, SPEED_LIMIT_MODE_WARNING, TAKE_S, TICKET_AMBER, near, \
  nearbyint as _round
from openpilot.selfdrive.ui.ui_state import ui_state, UIStatus
from openpilot.system.ui.lib.application import gui_app, FontWeight
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.lib.runtime_font import name_font
from openpilot.system.ui.lib.text_measure import measure_text_cached

SIGN_Y = 45
SIGN_HEIGHT = 204
TICKET_TITLE_WIDTH = 206  # at most: what is fined for, in its box

PERSONALITY_IMAGES = ("aggressive.png", "standard.png", "relaxed.png")
PERSONALITY_NAMES = (tr_noop("Aggressive"), tr_noop("Standard"), tr_noop("Relaxed"))
PERSONALITY_TEXT_DURATION = 3.0
PERSONALITY_FADE_DURATION = 1.0

PERSONALITY_ICON_SIZE = (188, 122)
ACCEL_GAP = 48  # between the acceleration personality's gauge and the driving personality's icon

TURN_SIGNAL_SIZE = 142

SCC_BADGE_WIDTH = 160
SCC_BADGE_ORDERS = (-150, -70, 10)  # y offsets of the badges shown, in turn: V-, M-, N-TSC from the top, as on C4
SCC_BADGE_GAP = 24  # from the widest current speed, three digits
TURN_SIGNAL_FRAME_TIME = 0.4  # s per animation frame

FREEWAY_SIZE = 54
FREEWAY_X = 60  # the set speed's
FREEWAY_BOTTOM = 246  # clear of the driver monitoring icon, and with two lines of the blind spot animation above

GREEN = rl.Color(0, 255, 0, 255)
OVERRIDE_GREY = rl.Color(0x91, 0x9b, 0x95, 0xf1)
RED = rl.Color(255, 0, 0, 255)
STRETCH_RED = rl.Color(255, 92, 92, 255)  # on a dark box
BLACK = rl.Color(0, 0, 0, 255)
OFFSET_BORDER = rl.Color(77, 77, 77, 255)
ROAD_NAME_COLOR = rl.Color(255, 215, 0, 255)
BRAKE_GRADIENT_START = rl.Color(255, 122, 128, 114)



def scc_badge_rect(rect: rl.Rectangle, speed_half_width: float, y_offset: float, height: float) -> rl.Rectangle:
  """A V-TSC / M-TSC badge right of the current speed (the HUD's center), past three digits of it. Left of it (TOP's Qt
  spot, center - 260) the badges ran into the speed limit sign when the navigation panel narrowed the camera's part"""
  cx = rect.x + rect.width / 2 + speed_half_width + SCC_BADGE_GAP + SCC_BADGE_WIDTH / 2
  cy = rect.y + rect.height / 4 + y_offset
  return rl.Rectangle(cx - SCC_BADGE_WIDTH / 2, cy - height / 2, SCC_BADGE_WIDTH, height)

class TopHudRenderer(TopOnroadState, HudRenderer):
  def __init__(self):
    super().__init__()
    self._font_normal: rl.Font = gui_app.font(FontWeight.NORMAL)
    # TOP logo on the experimental mode button, no dark circle behind it (like the Qt UI)
    logo_size = int(UI_CONFIG.wheel_icon_size * 1.4)
    self._exp_button._txt_wheel = gui_app.texture("images/button_home.png", logo_size, logo_size)
    self._exp_button._black_bg = rl.Color(0, 0, 0, 0)

    self._init_top_state()
    # road names have characters the prebuilt atlases don't (they only hold the translations' characters)
    self._road_font = name_font()

    # personality name fade
    self._last_personality: int | None = None
    self._personality_changed_t = -100.0
    self._personality_box: rl.Rectangle | None = None  # the icon's place, its name's too, None while neither is there
    self._personality_tapped: tuple[int, float] | None = None

  # ---------- state ----------

  def _update_state(self) -> None:
    super()._update_state()
    self._update_top_state()

  # ---------- render ----------

  def _render(self, rect: rl.Rectangle) -> None:
    start = BRAKE_GRADIENT_START if self.brake_lights else COLORS.HEADER_GRADIENT_START
    rl.draw_rectangle_gradient_v(int(rect.x), int(rect.y), int(rect.width), UI_CONFIG.header_height, start, COLORS.HEADER_GRADIENT_END)
    self._draw_road_name(rect)
    self._sign_bottom: float | None = None  # of the sign and the box below it, None without

    if self.is_cruise_available:
      self._draw_set_speed(rect)
      self._draw_scc_badges(rect)
    if self.is_cruise_available or self.camera_sign_shown() or self.stretch_shown():
      self._draw_speed_limit(rect)
    if self.ticket_ahead:
      self._draw_ticket(rect)

    self._draw_current_speed(rect)

    button_x = rect.x + rect.width - UI_CONFIG.border_size - UI_CONFIG.button_size
    button_y = rect.y + UI_CONFIG.border_size
    self._exp_button.render(rl.Rectangle(button_x, button_y, UI_CONFIG.button_size, UI_CONFIG.button_size))

    self._accel_box = self._personality_box = None
    if ui_state.driving_personalities_ui_wheel and not self.hide_bottom_icons:
      self._draw_personality(rect)
      self._draw_accel_personality(rect)

    self._draw_freeway(rect)

    if ui_state.tim_signals and (self.turn_signal_left or self.turn_signal_right):
      self._draw_turn_signals(rect)

  # ---------- helpers ----------

  def _text_centered(self, font: rl.Font, text: str, size: float, cx: float, top: float, color: rl.Color) -> None:
    w = measure_text_cached(font, text, int(size)).x
    rl.draw_text_ex(font, text, rl.Vector2(cx - w / 2, top), size, 0, color)

  def _text_in_rect(self, font: rl.Font, text: str, size: float, r: rl.Rectangle, color: rl.Color) -> None:
    sz = measure_text_cached(font, text, int(size))
    rl.draw_text_ex(font, text, rl.Vector2(r.x + (r.width - sz.x) / 2, r.y + (r.height - sz.y) / 2), size, 0, color)

  # ---------- set speed ----------

  def _draw_set_speed(self, rect: rl.Rectangle) -> None:
    set_speed_width = UI_CONFIG.set_speed_width_metric if ui_state.is_metric else UI_CONFIG.set_speed_width_imperial
    x = rect.x + 60 + (UI_CONFIG.set_speed_width_imperial - set_speed_width) // 2
    y = rect.y + 45

    set_speed_rect = rl.Rectangle(x, y, set_speed_width, UI_CONFIG.set_speed_height)
    rl.draw_rectangle_rounded(set_speed_rect, 0.35, 10, COLORS.BLACK_TRANSLUCENT)
    rl.draw_rectangle_rounded_lines_ex(set_speed_rect, 0.35, 10, 6, COLORS.BORDER_TRANSLUCENT)

    max_color = COLORS.GREY
    set_speed_color = COLORS.DARK_GREY
    if self.is_cruise_set:
      set_speed_color = COLORS.WHITE
      if self.speed_limit_assist_active:
        set_speed_color = OVERRIDE_GREY if self.long_override else GREEN
        max_color = OVERRIDE_GREY if self.long_override else COLORS.ENGAGED
      elif ui_state.status == UIStatus.DISENGAGED:
        max_color = COLORS.WHITE
      elif ui_state.status == UIStatus.OVERRIDE:
        max_color = COLORS.OVERRIDE
      else:
        max_color = COLORS.ENGAGED

    cx = x + set_speed_width / 2
    set_speed_text = str(_round(self.set_speed)) if self.is_cruise_set else CRUISE_DISABLED_CHAR
    max_text = tr("MAX")
    limit = self.assist_limit() if self.is_cruise_set else None
    if limit is not None:  # the assist drives at the limit, up to the set speed
      max_text, set_speed_text = f"{max_text} {set_speed_text}", str(min(limit, _round(self.set_speed)))
    self._text_centered(self._font_semi_bold, max_text, FONT_SIZES.max_speed, cx, y + 27, max_color)
    self._text_centered(self._font_bold, set_speed_text, FONT_SIZES.set_speed, cx, y + 77, set_speed_color)

  # ---------- current speed ----------

  def _draw_current_speed(self, rect: rl.Rectangle) -> None:
    unit_text = tr("km/h") if ui_state.is_metric else tr("mph")
    if unit_text.isascii():
      super()._draw_current_speed(rect)
      return

    # translated unit (公里/時): the glyphs fill the line height and touched the digits, move them apart
    speed_text = str(round(self.speed))
    speed_size = measure_text_cached(self._font_bold, speed_text, FONT_SIZES.current_speed)
    rl.draw_text_ex(self._font_bold, speed_text, rl.Vector2(rect.x + rect.width / 2 - speed_size.x / 2, 172 - speed_size.y / 2),
                    FONT_SIZES.current_speed, 0, COLORS.WHITE)
    unit_size = measure_text_cached(self._font_medium, unit_text, FONT_SIZES.speed_unit)
    rl.draw_text_ex(self._font_medium, unit_text, rl.Vector2(rect.x + rect.width / 2 - unit_size.x / 2, 306 - unit_size.y / 2),
                    FONT_SIZES.speed_unit, 0, COLORS.WHITE_TRANSLUCENT)

  # ---------- road name ----------

  def _draw_road_name(self, rect: rl.Rectangle) -> None:
    if not self.road_name:
      return
    size = 48
    text = self.road_name
    font = self._font_semi_bold if text.isascii() else self._road_font.get(text, self._font_semi_bold)
    max_width = rect.width - 40
    text_w = measure_text_cached(font, text, size).x
    if text_w + 40 > max_width:
      while text and measure_text_cached(font, text + "...", size).x + 40 > max_width:
        text = text[:-1]
      text += "..."
      text_w = measure_text_cached(font, text, size).x
    w = max(200.0, min(text_w + 40, max_width))
    r = rl.Rectangle(rect.x + rect.width / 2 - w / 2, rect.y - 4, w, 60)
    rl.draw_rectangle_rounded(r, 12 * 2 / 60, 10, rl.Color(0, 0, 0, 120))
    self._text_in_rect(font, text, size, r, ROAD_NAME_COLOR)

  # ---------- smart cruise control ----------

  def _draw_scc_badges(self, rect: rl.Rectangle) -> None:
    badges = (("V-TSC", self.scc_vision_enabled, self.scc_vision_active, "_scc_vision_frame"),
              ("M-TSC", self.scc_map_enabled, self.scc_map_active, "_scc_map_frame"),
              ("N-TSC", self.scc_nav_enabled, self.scc_nav_active, "_scc_nav_frame"))  # TOP: the navigation route's turns
    shown = 0
    for text, enabled, active, frame_attr in badges:
      frame = getattr(self, frame_attr)
      if enabled:
        if not active or self._pulse(frame):  # blinking while it slows the car down
          self._draw_scc_badge(rect, SCC_BADGE_ORDERS[shown], text)
        shown += 1
      setattr(self, frame_attr, frame + 1 if active else 0)

  def _draw_scc_badge(self, rect: rl.Rectangle, y_offset: int, text: str) -> None:
    size = 42
    text_size = measure_text_cached(self._font_bold, text, size)
    speed_half_width = measure_text_cached(self._font_bold, "000", FONT_SIZES.current_speed).x / 2
    r = scc_badge_rect(rect, speed_half_width, y_offset, text_size.y + 10)
    rl.draw_rectangle_rounded(r, 20 / r.height, 10, OVERRIDE_GREY if self.long_override else GREEN)
    # the Qt version cut the text out of the box, dark text reads the same over the camera
    self._text_in_rect(self._font_bold, text, size, r, rl.Color(0, 0, 0, 200))

  # ---------- speed limit ----------

  def _sign_rect(self, rect: rl.Rectangle) -> rl.Rectangle:
    width = 200 if ui_state.is_metric else 172
    x = 280 if ui_state.is_metric else 272
    return rl.Rectangle(rect.x + x, rect.y + SIGN_Y, width, SIGN_HEIGHT)

  def _draw_speed_limit(self, rect: rl.Rectangle) -> None:
    sign_rect = self._sign_rect(rect)
    if self.speed_limit_assist_state == AssistState.preActive:
      self._speed_limit_assist_frame += 1
      self._sign_bottom = sign_rect.y + sign_rect.height  # it blinks there: what's below it stays where it is
      self._draw_pre_active_arrow(sign_rect)
      if self._pulse(self._speed_limit_assist_frame):
        self._draw_road_speed_limit_sign(sign_rect)
      # what's ahead all the same, and doesn't blink
      if self.camera_sign_shown():
        over = STRETCH_RED if self.camera_overspeed() else None
        self._draw_sign_box(sign_rect, self.camera_text_and_limit(), countdown_text(self.camera_distance), color=over)
      elif self.stretch_shown():
        self._draw_stretch(sign_rect, own_sign=False)
      return

    self._speed_limit_assist_frame = 0
    limit_color = RED if self.camera_overspeed() else OVERRIDE_GREY if self.camera_limit_stale() else BLACK
    if self.camera_sign_shown():
      self._draw_speed_limit_sign(sign_rect, self.camera_limit_text(), limit_color)
      self._draw_sign_box(sign_rect, self.camera_text(), countdown_text(self.camera_distance))
    elif self.stretch_shown() and not (self.road_sign_shown() and self.is_cruise_available):
      self._draw_speed_limit_sign(sign_rect, self.camera_limit_text(), limit_color)
      self._draw_stretch(sign_rect)
    elif self.road_sign_shown():
      self._draw_road_speed_limit_sign(sign_rect)
      if self.stretch_shown():
        self._draw_stretch(sign_rect, own_sign=False)
      else:
        self._draw_upcoming_speed_limit(sign_rect)

  def _draw_road_speed_limit_sign(self, sign_rect: rl.Rectangle) -> None:
    warning_enabled = ui_state.speed_limit_mode >= SPEED_LIMIT_MODE_WARNING
    has_limit = self.speed_limit_valid or self.speed_limit_last_valid
    overspeed = has_limit and _round(self.speed_limit_final_last) < _round(self.speed)
    limit_text = str(_round(self.speed_limit_last)) if has_limit else "---"

    sub_text = ""
    if _round(self.speed_limit_offset) != 0:
      sub_text = ("" if self.speed_limit_offset > 0 else "-") + str(abs(_round(self.speed_limit_offset)))

    if warning_enabled and overspeed:
      speed_color = RED
    elif not self.speed_limit_valid and self.speed_limit_last_valid:
      speed_color = OVERRIDE_GREY
    else:
      speed_color = BLACK
    self._draw_speed_limit_sign(sign_rect, limit_text, speed_color, sub_text if has_limit else "")

  def _draw_ticket(self, rect: rl.Rectangle) -> None:
    """what else than the speed is fined for ahead, and how far that is"""
    sign_rect = self._sign_rect(rect)
    top = sign_rect.y if self._sign_bottom is None else self._sign_bottom + 10
    self._draw_sign_box(sign_rect, self.ticket_text(), countdown_text(self.ticket_distance), color=TICKET_AMBER, top=top)

  def _draw_speed_limit_sign(self, sign_rect: rl.Rectangle, limit_text: str, speed_color: rl.Color, sub_text: str = "") -> None:
    self._sign_bottom = sign_rect.y + sign_rect.height
    sub_factor = 0.475 if len(sub_text) >= 3 else (0.5 if ui_state.is_metric else 0.6)
    if ui_state.is_metric:
      # EU Vienna Convention style round sign
      size = min(sign_rect.width, sign_rect.height)
      cx = sign_rect.x + sign_rect.width / 2
      cy = sign_rect.y + sign_rect.height / 2
      radius = size / 2
      rl.draw_circle_v(rl.Vector2(cx, cy), radius, RED)
      ring = size * 0.12
      rl.draw_circle_v(rl.Vector2(cx, cy), radius - ring, rl.WHITE)
      font_size = 70 if len(limit_text) >= 3 else 85
      inner = rl.Rectangle(cx - radius + ring, cy - radius + ring, size - 2 * ring, size - 2 * ring)
      self._text_in_rect(self._font_bold, limit_text, font_size, inner, speed_color)

      if sub_text:
        off_size = size * 0.4
        overlap = off_size * 0.25
        ox = cx + radius - off_size / 1.25 + overlap
        oy = cy - radius - off_size / 1.75 + overlap
        center = rl.Vector2(ox + off_size / 2, oy + off_size / 2)
        rl.draw_circle_v(center, off_size / 2 + 3, OFFSET_BORDER)
        rl.draw_circle_v(center, off_size / 2 - 3, BLACK)
        self._text_in_rect(self._font_bold, sub_text, off_size * sub_factor, rl.Rectangle(ox, oy, off_size, off_size), rl.WHITE)
    else:
      # US / Canada MUTCD style sign
      rl.draw_rectangle_rounded(sign_rect, 64 / sign_rect.width, 10, rl.WHITE)
      inner = rl.Rectangle(sign_rect.x + 10, sign_rect.y + 10, sign_rect.width - 20, sign_rect.height - 20)
      rl.draw_rectangle_rounded_lines_ex(inner, 44 / inner.width, 10, 4, BLACK)
      cx = inner.x + inner.width / 2
      self._text_centered(self._font_semi_bold, tr("SPEED"), 40, cx, inner.y + 10, BLACK)
      self._text_centered(self._font_semi_bold, tr("LIMIT"), 40, cx, inner.y + 50, BLACK)
      self._text_centered(self._font_bold, limit_text, 90, cx, inner.y + 80, speed_color)

      if sub_text:
        box = sign_rect.width * 0.4
        overlap = box * 0.25
        r = rl.Rectangle(sign_rect.x + sign_rect.width - box / 1.5 + overlap, sign_rect.y - box / 1.25 + overlap, box, box)
        rl.draw_rectangle_rounded(r, 0.4, 10, BLACK)
        rl.draw_rectangle_rounded_lines_ex(r, 0.4, 10, 6, OFFSET_BORDER)
        self._text_in_rect(self._font_bold, sub_text, box * sub_factor, r, rl.WHITE)

  def _draw_upcoming_speed_limit(self, sign_rect: rl.Rectangle) -> None:
    if not self.show_speed_limit_ahead():
      return
    self._draw_sign_box(sign_rect, tr("AHEAD"), str(_round(self.speed_limit_ahead)), self._ahead_distance_text())

  def _draw_sign_box(self, sign_rect: rl.Rectangle, title: str, value: str, note: str = "", color: rl.Color | None = None, top: float | None = None) -> None:
    """a box below the sign (or from top on): a title, and a number with a line below it, or a distance. color: the title's and the frame's"""
    size, value_top = (70, 38) if note else (54, 52)
    title_size = 40
    while top is not None and title_size > 26 and measure_text_cached(self._font_semi_bold, title, title_size).x > TICKET_TITLE_WIDTH:
      title_size -= 1  # beside the set speed when there's no sign
    widths = measure_text_cached(self._font_semi_bold, title, title_size).x, measure_text_cached(self._font_bold, value, size).x
    w = max(170, *(width + 32 for width in widths))
    h = 160 if note else 124
    r = rl.Rectangle(sign_rect.x + (sign_rect.width - w) / 2, sign_rect.y + sign_rect.height + 10 if top is None else top, w, h)
    self._sign_bottom = r.y + h
    rl.draw_rectangle_rounded(r, 32 / h, 10, rl.Color(0, 0, 0, 180))
    rl.draw_rectangle_rounded_lines_ex(r, 32 / h, 10, 3, color or rl.Color(255, 255, 255, 100))
    cx = r.x + w / 2
    self._text_centered(self._font_semi_bold, title, title_size, cx, r.y + (4 if note else 9) + (40 - title_size) / 2, color or rl.Color(200, 200, 200, 255))
    self._text_centered(self._font_bold, value, size, cx, r.y + value_top, rl.WHITE)
    if note:
      self._text_centered(self._font_normal, note, 40, cx, r.y + 110, rl.Color(180, 180, 180, 255))

  def _draw_stretch(self, sign_rect: rl.Rectangle, own_sign: bool = True) -> None:
    """區間測速, below the sign (own_sign: its own, that's red when the car is too fast now; else its title is): the average speed since
    its start, and what's left of it, counted down to its end"""
    title, average, left = tr("AVG SPEED"), self.stretch_average_text(own_sign), tr("{} left").format(countdown_text(self.stretch_left))
    widths = measure_text_cached(self._font_semi_bold, title, 40).x, measure_text_cached(self._font_bold, average, 76).x, \
      measure_text_cached(self._font_bold, left, 46).x
    w = max(170, *(width + 32 for width in widths))
    r = rl.Rectangle(sign_rect.x + (sign_rect.width - w) / 2, sign_rect.y + sign_rect.height + 10, w, 184)
    self._sign_bottom = r.y + r.height
    rl.draw_rectangle_rounded(r, 32 / r.height, 10, rl.Color(0, 0, 0, 180))
    rl.draw_rectangle_rounded_lines_ex(r, 32 / r.height, 10, 3, rl.Color(255, 255, 255, 100))
    cx = r.x + w / 2
    title_color = STRETCH_RED if not own_sign and self.camera_overspeed() else rl.Color(200, 200, 200, 255)
    self._text_centered(self._font_semi_bold, title, 40, cx, r.y + 6, title_color)
    self._text_centered(self._font_bold, average, 76, cx, r.y + 44, STRETCH_RED if self.stretch_overspeed() else rl.WHITE)
    self._text_centered(self._font_bold, left, 46, cx, r.y + 122, rl.WHITE)

  def _draw_pre_active_arrow(self, sign_rect: rl.Rectangle) -> None:
    up = self.assist_arrow_up(self.set_speed)
    if up is None:
      return
    fps = max(gui_app.target_fps, 1)
    bounce = 20 * math.sin(self._speed_limit_assist_frame * 2.0 * math.pi / fps)
    img = gui_app.texture("../../top/selfdrive/assets/img_plus_arrow_up.png" if up else "../../top/selfdrive/assets/img_minus_arrow_down.png",
                          105, 105)
    x = sign_rect.x + sign_rect.width + 36
    y = sign_rect.y + sign_rect.height / 2 - img.height / 2 + (bounce if up else -bounce)
    rl.draw_texture_v(img, rl.Vector2(x, y), rl.WHITE)

  # ---------- personality ----------

  def _personality_center(self, rect: rl.Rectangle) -> rl.Vector2:
    """same spot as the Qt UI: bottom right, moved left of the driver monitoring icon for RHD"""
    right = rect.x + rect.width
    return rl.Vector2(right - 113 - 60 - 250 if self.right_hand_dm else right - 77 - 60, rect.y + rect.height - 30 - 80)

  def shown_personality(self) -> int:
    """the driving personality selfdrived drives with, one just tapped at once"""
    index = max(0, min(2, self.personality))
    if self._personality_tapped is not None and (index == self._personality_tapped[0] or time.monotonic() >= self._personality_tapped[1]):
      self._personality_tapped = None
    return index if self._personality_tapped is None else self._personality_tapped[0]

  def on_personality(self, pos, margin: float) -> bool:
    """whether pos is on the icon (or the name in its place), or that close to it, while a tap there does something"""
    return ui_state.started and ui_state.has_longitudinal_control and near(self._personality_box, pos, margin)

  def tap_personality(self, pos, margin: float) -> bool:
    """takes a tap on the icon, or on the name in its place for a moment: sets the driving personality (the setting) after the
    one shown, in the order of the wheel's distance button and topview: relaxed, standard, aggressive. The wheel's button goes on
    from it, and a Toyota's bars on the dash follow (its carcontroller). Not on a car with its own cruise control"""
    if not self.on_personality(pos, margin):
      return False
    value = (self.shown_personality() - 1) % 3
    ui_state.params.put("LongitudinalPersonality", value)
    self._personality_tapped = (value, time.monotonic() + TAKE_S)
    return True

  def _draw_accel_personality(self, rect: rl.Rectangle) -> None:
    name = self.accel_personality_name()
    if name is None:
      return
    img = gui_app.texture(f"icons/accel_{name}.png")
    center = self._personality_center(rect)
    # on the same line as the icon. The picture is a little larger (194 x 128): its dark edge and round top looked smaller at the same size
    left, bottom = center.x - PERSONALITY_ICON_SIZE[0] / 2, center.y + PERSONALITY_ICON_SIZE[1] / 2
    self._accel_box = rl.Rectangle(left - ACCEL_GAP - img.width, bottom - img.height, img.width, img.height)
    rl.draw_texture_v(img, rl.Vector2(self._accel_box.x, self._accel_box.y), rl.WHITE)

  def _draw_personality(self, rect: rl.Rectangle) -> None:
    now = time.monotonic()
    index = self.shown_personality()
    if self._last_personality != index:  # show the name for a few seconds after a change (and when going onroad)
      self._personality_changed_t = now
      self._last_personality = index
    elapsed = now - self._personality_changed_t

    center = self._personality_center(rect)
    x, y = center.x, center.y
    width, height = PERSONALITY_ICON_SIZE
    self._personality_box = rl.Rectangle(x - width / 2, y - height / 2, width, height)

    text_opacity = max(0.0, min(1.0, 1.0 - (elapsed - PERSONALITY_TEXT_DURATION) / PERSONALITY_FADE_DURATION))
    image_opacity = max(0.0, min(1.0, (elapsed - PERSONALITY_TEXT_DURATION) / PERSONALITY_FADE_DURATION))

    if elapsed < PERSONALITY_TEXT_DURATION and text_opacity > 0:
      text = tr(PERSONALITY_NAMES[index])
      sz = measure_text_cached(self._font_bold, text, 40)
      rl.draw_text_ex(self._font_bold, text, rl.Vector2(x - sz.x / 2, y - sz.y / 2), 40, 0, rl.Color(255, 255, 255, int(255 * text_opacity)))
    if image_opacity > 0:
      img = gui_app.texture(PERSONALITY_IMAGES[index])
      rl.draw_texture_v(img, rl.Vector2(x - img.width / 2, y - img.height / 2), rl.Color(255, 255, 255, int(255 * image_opacity)))

  # ---------- the freeway ahead ----------

  def _freeway_box(self, rect: rl.Rectangle):
    return freeway_box(self.freeway, rect.x + FREEWAY_X, FREEWAY_SIZE, rect.width - 2 * FREEWAY_X, self._font_bold, self._font_semi_bold,
                       bottom=rect.y + rect.height - FREEWAY_BOTTOM)

  def _draw_freeway(self, rect: rl.Rectangle) -> None:
    if self.freeway and not self.hide_bottom_icons:
      draw_freeway_lines(*self._freeway_box(rect))

  # ---------- turn signals ----------

  def _draw_turn_signals(self, rect: rl.Rectangle) -> None:
    frame = int(time.monotonic() / TURN_SIGNAL_FRAME_TIME) % 2
    signal_img = gui_app.texture(f"images/tim_turn_signal_{frame + 1}.png", TURN_SIGNAL_SIZE, TURN_SIGNAL_SIZE)
    bsm_img = gui_app.texture("images/tim_turn_signal_1_red.png", TURN_SIGNAL_SIZE, TURN_SIGNAL_SIZE, keep_aspect_ratio=False)

    y = rect.y + ((rect.height - TURN_SIGNAL_SIZE) / 2 if (self.blind_spot_left or self.blind_spot_right) else 350)
    left_x = rect.x + rect.width / 2 - 50 - 360 * (2 if self.blind_spot_left else 0)
    right_x = rect.x + rect.width / 2 - 50 + 360 * (2 if self.blind_spot_right else 0)

    def draw(x: float, flip: bool, blind_spot: bool) -> None:
      img = bsm_img if blind_spot else signal_img
      src = rl.Rectangle(0, 0, -img.width if flip else img.width, img.height)
      rl.draw_texture_pro(img, src, rl.Rectangle(x, y, TURN_SIGNAL_SIZE, TURN_SIGNAL_SIZE), rl.Vector2(0, 0), 0, rl.WHITE)

    if self.turn_signal_left:
      draw(left_x, False, self.blind_spot_left)
    if self.turn_signal_right:
      draw(right_x, True, self.blind_spot_right)
