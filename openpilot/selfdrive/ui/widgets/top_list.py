"""
Small list_view extensions for TOP's settings panels.
"""
from collections.abc import Callable

import raylib_nb as rl

from openpilot.system.ui.lib.application import gui_app, FontWeight, MouseEvent, MousePos
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets.list_view import ItemAction, ListItem, BUTTON_HEIGHT, RIGHT_ITEM_PADDING, _resolve_value

STEP_BUTTON_WIDTH = 150
VALUE_WIDTH = 260


class ValueStepAction(ItemAction):
  """[-] value [+] stepper, like the Qt OptionControl TOP used for the speed limit offset."""

  def __init__(self, get_value: Callable[[], int], set_value: Callable[[int], None], min_value: int, max_value: int,
               step: int = 1, label: str | Callable[[], str] = "", enabled: bool | Callable[[], bool] = True):
    super().__init__(width=STEP_BUTTON_WIDTH * 2 + VALUE_WIDTH + RIGHT_ITEM_PADDING * 2, enabled=enabled)
    self._get_value = get_value
    self._set_value = set_value
    self._min = min_value
    self._max = max_value
    self._step = step
    self._label = label
    self._font = gui_app.font(FontWeight.MEDIUM)

  def _button_rects(self, rect: rl.Rectangle) -> tuple[rl.Rectangle, rl.Rectangle, rl.Rectangle]:
    y = rect.y + (rect.height - BUTTON_HEIGHT) / 2
    minus = rl.Rectangle(rect.x, y, STEP_BUTTON_WIDTH, BUTTON_HEIGHT)
    value = rl.Rectangle(minus.x + STEP_BUTTON_WIDTH + RIGHT_ITEM_PADDING, y, VALUE_WIDTH, BUTTON_HEIGHT)
    plus = rl.Rectangle(value.x + VALUE_WIDTH + RIGHT_ITEM_PADDING, y, STEP_BUTTON_WIDTH, BUTTON_HEIGHT)
    return minus, value, plus

  def _render(self, rect: rl.Rectangle):
    minus, value_rect, plus = self._button_rects(rect)
    mouse = rl.get_mouse_position()
    value = self._get_value()
    for btn, text, usable in ((minus, "-", value > self._min), (plus, "+", value < self._max)):
      pressed = self.is_pressed and rl.check_collision_point_rec(mouse, btn)
      color = rl.Color(74, 74, 74, 255) if pressed else rl.Color(57, 57, 57, 255)
      if not (self.enabled and usable):
        color = rl.Color(color.r, color.g, color.b, 120)
      rl.draw_rectangle_rounded(btn, 1.0, 20, color)
      size = measure_text_cached(self._font, text, 60)
      rl.draw_text_ex(self._font, text, rl.Vector2(btn.x + (btn.width - size.x) / 2, btn.y + (btn.height - size.y) / 2), 60, 0, rl.WHITE)

    text = f"{value}{_resolve_value(self._label, '')}"
    size = measure_text_cached(self._font, text, 50)
    rl.draw_text_ex(self._font, text, rl.Vector2(value_rect.x + (value_rect.width - size.x) / 2,
                                                 value_rect.y + (value_rect.height - size.y) / 2), 50, 0, rl.WHITE)

  def _handle_mouse_release(self, mouse_pos: MousePos):
    if not self.enabled:
      return
    minus, _, plus = self._button_rects(self._rect)
    value = self._get_value()
    point = rl.Vector2(mouse_pos.x, mouse_pos.y)
    if rl.check_collision_point_rec(point, minus):
      self._set_value(max(self._min, value - self._step))
    elif rl.check_collision_point_rec(point, plus):
      self._set_value(min(self._max, value + self._step))


def value_step_item(title: str | Callable[[], str], description: str | Callable[[], str] | None,
                    get_value: Callable[[], int], set_value: Callable[[int], None], min_value: int, max_value: int,
                    step: int = 1, label: str | Callable[[], str] = "", enabled: bool | Callable[[], bool] = True) -> ListItem:
  action = ValueStepAction(get_value, set_value, min_value, max_value, step, label, enabled)
  return ListItem(title=title, description=description, action_item=action)


SLIDER_BUTTON, SLIDER_TRACK, SLIDER_VALUE, SLIDER_GAP = 110, 480, 160, 24
SLIDER_KNOB = 34  # radius
SLIDER_DRAG = 15  # px sideways: moving it, not the list


class PercentSliderAction(ItemAction):
  """[-] ---o--- [+] 60%: dragged or tapped to any percent, the buttons a small step. Written when it's let go."""

  def __init__(self, get_value: Callable[[], int], set_value: Callable[[int], None], step: int):
    super().__init__(width=SLIDER_BUTTON * 2 + SLIDER_TRACK + SLIDER_VALUE + SLIDER_GAP * 3)
    self._get_value = get_value
    self._set_value = set_value
    self._step = step
    self._font = gui_app.font(FontWeight.MEDIUM)
    self._press: MousePos | None = None  # on the track
    self._dragged: int | None = None
    self._was_dragged = False

  def _parts(self, rect: rl.Rectangle) -> tuple[rl.Rectangle, rl.Rectangle, rl.Rectangle, rl.Rectangle]:
    y = rect.y + (rect.height - BUTTON_HEIGHT) / 2
    minus = rl.Rectangle(rect.x, y, SLIDER_BUTTON, BUTTON_HEIGHT)
    track = rl.Rectangle(minus.x + minus.width + SLIDER_GAP, y, SLIDER_TRACK, BUTTON_HEIGHT)
    plus = rl.Rectangle(track.x + track.width + SLIDER_GAP, y, SLIDER_BUTTON, BUTTON_HEIGHT)
    return minus, track, plus, rl.Rectangle(plus.x + plus.width + SLIDER_GAP, y, SLIDER_VALUE, BUTTON_HEIGHT)

  def _at(self, x: float) -> int:
    track = self._parts(self._rect)[1]
    return round(min(max((x - track.x - SLIDER_KNOB) / (track.width - 2 * SLIDER_KNOB), 0.), 1.) * 100)

  def _handle_mouse_press(self, mouse_pos: MousePos):
    self._was_dragged = False
    if self.enabled and rl.check_collision_point_rec(rl.Vector2(mouse_pos.x, mouse_pos.y), self._parts(self._rect)[1]):
      self._press, self._dragged = mouse_pos, None

  def _follow(self, event: MouseEvent):
    """the finger, once it moves the knob, wherever it goes: also when the list starts to scroll under it"""
    if self._press is None:
      return
    if not (event.left_down or event.left_released):  # its end was missed
      self._press = self._dragged = None
      return
    if self._dragged is None and abs(event.pos.x - self._press.x) > SLIDER_DRAG:
      self._dragged = self._get_value()
    if self._dragged is not None:
      self._dragged = self._at(event.pos.x)
    if event.left_released:
      if self._dragged is not None:
        self._set_value(self._dragged)
        self._was_dragged = True
      self._press = self._dragged = None

  def _update_state(self):
    for event in gui_app.mouse_events:
      if event.slot == 0 and not event.left_pressed:
        self._follow(event)

  def _handle_mouse_release(self, mouse_pos: MousePos):
    self._press = self._dragged = None
    if self._was_dragged:  # written already, wherever it was let go
      return
    minus, track, plus, _ = self._parts(self._rect)
    point = rl.Vector2(mouse_pos.x, mouse_pos.y)
    value = self._get_value()
    if rl.check_collision_point_rec(point, minus):
      self._set_value(max(value - self._step, 0))
    elif rl.check_collision_point_rec(point, plus):
      self._set_value(min(value + self._step, 100))
    elif rl.check_collision_point_rec(point, track):
      self._set_value(self._at(mouse_pos.x))

  def _text(self, rect: rl.Rectangle, text: str, size: int):
    measured = measure_text_cached(self._font, text, size)
    rl.draw_text_ex(self._font, text, rl.Vector2(rect.x + (rect.width - measured.x) / 2, rect.y + (rect.height - measured.y) / 2), size, 0, rl.WHITE)

  def _render(self, rect: rl.Rectangle):
    minus, track, plus, value_rect = self._parts(rect)
    value = self._dragged if self._dragged is not None else self._get_value()
    for button, text, usable in ((minus, "-", value > 0), (plus, "+", value < 100)):
      rl.draw_rectangle_rounded(button, 1.0, 20, rl.Color(57, 57, 57, 255 if usable else 120))
      self._text(button, text, 60)
    y, left, right = track.y + track.height / 2, track.x + SLIDER_KNOB, track.x + track.width - SLIDER_KNOB
    knob = left + (right - left) * value / 100
    rl.draw_rectangle_rounded(rl.Rectangle(left, y - 8, right - left, 16), 1.0, 10, rl.Color(74, 74, 74, 255))
    if value:
      rl.draw_rectangle_rounded(rl.Rectangle(left, y - 8, knob - left, 16), 1.0, 10, rl.Color(51, 171, 76, 255))
    rl.draw_circle_v(rl.Vector2(knob, y), SLIDER_KNOB, rl.WHITE)
    self._text(value_rect, f"{value}%", 50)


def percent_slider_item(title: str | Callable[[], str], description: str | Callable[[], str] | None, get_value: Callable[[], int],
                        set_value: Callable[[int], None], step: int, icon: str | None = None) -> ListItem:
  return ListItem(title=title, description=description, icon=icon, action_item=PercentSliderAction(get_value, set_value, step))
