"""TOP: 高架 / 平面 on the driving screen's map (C3, C3X, C4), where a viaduct is over the road, or an expressway beside its
side road: which of the two the map has the car on, one box over the other as the roads are. The GPS can't tell them
apart: a tap on the other one takes the driver's word for it (top/mapd/road_level.py). Not there elsewhere, and nothing to
turn off after: the choice ends with that road."""
import time

import raylib_nb as rl

from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import FontWeight, TextAlignment, gui_app
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets.label import gui_label
from openpilot.top.mapd.road_level import EITHER, ELEVATED, LEVELS, NONE, SURFACE, choose

LEVEL_TEXTS = {ELEVATED: tr_noop("Elevated"), SURFACE: tr_noop("Surface")}
TAKE_S = 2.0  # what was tapped is shown for this long, until mapd has it
MIN_FONT_SIZE = 14
# RoadLevelSwitch's, of one of its two boxes: about 1.5 x 0.8 cm on C3 / C3X, for a finger while driving, and clear of the
# car in the map's middle. C4's map is small
C3_SIZE = {"width": 230, "height": 128, "margin": 18, "font_size": 64}
C4_SIZE = {"width": 78, "height": 44, "margin": 6, "font_size": 24}

BACKGROUND = rl.Color(42, 46, 52, 255)  # not see-through: the map's road names under it were read with its own words
TAKEN = rl.Color(255, 255, 255, 255)  # the map's own
CHOSEN = rl.Color(155, 230, 185, 255)  # the driver's
TEXT, TEXT_TAKEN = rl.Color(255, 255, 255, 200), rl.Color(7, 13, 18, 255)


def road_level(sm) -> tuple[str, bool]:
  """(liveMapDataTOP's roadLevel, whether the driver chose it), none from a mapd_manager that isn't sending"""
  if not sm.alive['liveMapDataTOP'] or sm.recv_frame['liveMapDataTOP'] <= 0:
    return NONE, False
  data = sm['liveMapDataTOP']
  return str(data.roadLevel), bool(data.roadLevelChosen)


class RoadLevelSwitch:
  def __init__(self, width: int, height: int, margin: int, font_size: int):
    """width and height: of one of the two boxes"""
    self._width, self._height, self._margin, self._font_size = width, height, margin, font_size
    self._boxes: dict[str, rl.Rectangle] = {}  # as drawn, none while it isn't
    self._tapped: tuple[str, float] | None = None

  @property
  def shown(self) -> bool:
    return bool(self._boxes)

  @property
  def right(self) -> float:
    """where the map's left edge is clear of it"""
    return self._margin + self._width

  def hide(self) -> None:
    self._boxes = {}

  def _shown(self) -> tuple[str, bool]:
    level, chosen = road_level(ui_state.sm)
    if self._tapped is not None:
      if level == NONE or level == self._tapped[0] or time.monotonic() >= self._tapped[1]:
        self._tapped = None
      else:
        return self._tapped[0], True
    return level, chosen

  def draw(self, area: rl.Rectangle) -> None:
    """in the map's bottom left corner: the car is in its middle"""
    level, chosen = self._shown()
    self.hide()
    if level not in (*LEVELS, EITHER):
      return
    x = area.x + self._margin
    y = area.y + area.height - self._margin - len(LEVELS) * self._height
    rl.draw_rectangle_rounded(rl.Rectangle(x, y, self._width, len(LEVELS) * self._height), 0.2, 8, BACKGROUND)
    for i, name in enumerate(LEVELS):
      box = rl.Rectangle(x, y + i * self._height, self._width, self._height)
      inset = max(self._margin / 3, 2)
      color = TEXT
      if name == level:
        color = TEXT_TAKEN
        self._fill(box, inset, CHOSEN if chosen else TAKEN)
      elif level == EITHER:  # neither lit looked like neither could be tapped: each a button, framed
        color = TAKEN
        self._fill(box, inset, TAKEN)
        self._fill(box, inset + max(self._margin / 4.5, 2), BACKGROUND)
      text = tr(LEVEL_TEXTS[name])
      gui_label(box, text, self._text_size(text), color, FontWeight.BOLD, alignment=TextAlignment.CENTER)
      self._boxes[name] = box

  @staticmethod
  def _fill(box: rl.Rectangle, inset: float, color: rl.Color) -> None:
    rl.draw_rectangle_rounded(rl.Rectangle(box.x + inset, box.y + inset, box.width - 2 * inset, box.height - 2 * inset), 0.3, 8, color)

  def _text_size(self, text: str) -> int:
    font, size = gui_app.font(FontWeight.BOLD), self._font_size
    while size > MIN_FONT_SIZE and measure_text_cached(font, text, size).x > self._width - 2 * self._margin:
      size -= 2
    return size

  def tap(self, pos) -> bool:
    """takes a tap on it: the level tapped is the driver's choice"""
    for level, box in self._boxes.items():
      if box.x <= pos.x < box.x + box.width and box.y <= pos.y < box.y + box.height:
        choose(ui_state.params, level)
        self._tapped = (level, time.monotonic() + TAKE_S)
        return True
    return False
