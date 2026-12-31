"""
TOP: what's ahead on the freeway (freewayTrafficTOP: top/mapd/freeway_traffic), up to two lines on the driving screen of the comma
3/3X (top_hud.py) and the comma four (mici/onroad/top_hud.py): how far, what, and how fast it goes there or which lanes are blocked.
"""
import functools
from dataclasses import dataclass

import raylib_nb as rl

from openpilot.common.constants import CV
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.lib.text_measure import measure_text_cached

METER_TO_FOOT = 3.28084
METER_TO_MILE = 0.000621371
LINES = 2

RED = rl.Color(255, 92, 82, 255)
AMBER = rl.Color(255, 190, 61, 255)
WHITE = rl.Color(255, 255, 255, 255)
GREY = rl.Color(205, 212, 218, 255)
BACKGROUND = rl.Color(0, 0, 0, 165)

KINDS = {
  "closed": (tr_noop("Closed"), RED), "accident": (tr_noop("Accident"), RED), "disaster": (tr_noop("Disaster"), RED),
  "jam": (tr_noop("Jam"), RED), "slow": (tr_noop("Slow"), AMBER), "obstacle": (tr_noop("Debris"), AMBER),
  "breakdown": (tr_noop("Breakdown"), AMBER), "control": (tr_noop("Restrictions"), AMBER), "roadwork": (tr_noop("Roadworks"), AMBER),
  "exitJam": (tr_noop("Exit jam"), AMBER), "weather": (tr_noop("Bad weather"), AMBER), "other": (tr_noop("Incident"), AMBER),
}


def distance_text(d: float) -> str:
  """how far ahead, as the speed limit ahead's"""
  def round_to(distance: float, interval: int, threshold: int) -> int:
    base = int(distance / interval) * interval
    return base + interval if distance - base >= threshold else base

  if ui_state.is_metric:
    if d < 50:
      return tr("Near")
    if d >= 1000:
      return f"{d / 1000:.1f}" + tr("km")
    rounded = max(10, round_to(d, 10, 5)) if d < 200 else round_to(d, 100, 50)
    return f"{rounded}" + tr("m")
  ft = d * METER_TO_FOOT
  if ft < 100:
    return tr("Near")
  if ft >= 900:
    return f"{d * METER_TO_MILE:.1f}" + tr("mi")
  rounded = max(50, round_to(ft, 50, 25)) if ft < 500 else round_to(ft, 100, 50)
  return f"{rounded}" + tr("ft")


def countdown_text(d: float) -> str:
  """how far a speed camera ahead is: counted down to it, in steps small enough to see it come closer"""
  if ui_state.is_metric:
    return f"{int(d / 100) / 10:.1f}" + tr("km") if d >= 1000 else f"{int(d / 10) * 10}" + tr("m")
  ft = d * METER_TO_FOOT
  return f"{int(d * METER_TO_MILE * 10) / 10:.1f}" + tr("mi") if ft >= 1056 else f"{int(ft / 50) * 50}" + tr("ft")


@dataclass(frozen=True)
class Line:
  distance: str  # "" in it
  kind: str
  detail: str
  more: str  # left out where there's no room
  color: rl.Color


def lanes_text(lanes: str) -> str:
  """"1,2,RS": which lanes are blocked, from the inside"""
  parts = [p for p in lanes.split(",") if p]
  numbers = [p for p in parts if p.isdigit()]
  if numbers == [str(n + 1) for n in range(len(numbers))] and numbers:
    return tr("inside lane") if len(numbers) == 1 else tr("inside {} lanes").format(len(numbers))
  if numbers:
    return tr("lane {}").format(numbers[0]) if len(numbers) == 1 else tr("lanes {}").format(",".join(numbers))
  return tr("shoulder") if any(p in ("LS", "RS") for p in parts) else ""


def freeway_line(item) -> Line:
  text, color = KINDS[str(item.kind)]
  within = item.distance < 1. and item.length > 0.
  if within:  # how fast it goes there is on the speedometer
    detail, more = tr("{} more").format(distance_text(item.length)), lanes_text(item.lanes)
  else:
    kph = item.speed if ui_state.is_metric else item.speed * CV.KPH_TO_MPH
    speed = f"{round(kph)}" + (tr("km/h") if ui_state.is_metric else tr("mph")) if kph > 0. else ""
    detail = speed or lanes_text(item.lanes)
    more = tr("{} long").format(distance_text(item.length)) if speed and item.length >= 1000. else ""
  return Line("" if within else distance_text(item.distance), tr(text), detail, more, color)


def freeway_lines(sm) -> list[Line]:
  """the most important ones there's room for, the nearest first. None without a message that's still coming"""
  if not (sm.alive['freewayTrafficTOP'] and sm.valid['freewayTrafficTOP'] and sm.recv_frame['freewayTrafficTOP'] > 0):
    return []
  items = [i for i in sm['freewayTrafficTOP'].items if str(i.kind) in KINDS][:LINES]
  return [freeway_line(i) for i in sorted(items, key=lambda i: i.distance)]


@functools.cache
def row_sizes(size: int) -> tuple[int, int, int, int]:
  """(row height, room above and below them, left and right, between the words)"""
  return round(size * 1.34), max(round(size * 0.12), 2), round(size * 0.42), round(size * 0.36)


def freeway_box(lines: list[Line], x: float, size: int, max_width: float, bold: rl.Font, normal: rl.Font, top: float | None = None,
                bottom: float = 0.) -> tuple[rl.Rectangle, list[list[tuple[str, rl.Font, rl.Color]]], int]:
  """where they go (from top, or up to bottom), each one's words, those there's no room for left out, and their size: smaller only
  if not even how far and what fits"""
  smallest = round(size * 0.7)
  while (box := _box(lines, x, size, max_width, bold, normal, top, bottom))[0].width > max_width and size > smallest:
    size -= 1
  return *box, size


def _box(lines: list[Line], x: float, size: int, max_width: float, bold: rl.Font, normal: rl.Font, top: float | None,
         bottom: float) -> tuple[rl.Rectangle, list[list[tuple[str, rl.Font, rl.Color]]]]:
  row, pad_y, pad_x, gap = row_sizes(size)
  rows, width = [], 0.
  for line in lines:
    words = [(line.distance, bold, WHITE), (line.kind, bold, line.color), (line.detail, normal, WHITE), (line.more, normal, GREY)]
    words = [w for w in words if w[0]]

    def total(words) -> float:
      return sum(measure_text_cached(font, text, size).x for text, font, _ in words) + gap * (len(words) - 1) + 2 * pad_x
    while len(words) > 2 and total(words) > max_width:
      words.pop()
    rows.append(words)
    width = max(width, total(words))
  height = row * len(lines) + 2 * pad_y
  return rl.Rectangle(x, bottom - height if top is None else top, width, height), rows


def draw_freeway_lines(box: rl.Rectangle, rows: list[list[tuple[str, rl.Font, rl.Color]]], size: int) -> None:
  row, pad_y, pad_x, gap = row_sizes(size)
  rl.draw_rectangle_rounded(box, min(2 * size * 0.3 / box.height, 1.), 10, BACKGROUND)
  y = box.y + pad_y
  for words in rows:
    x = box.x + pad_x
    for text, font, color in words:
      measured = measure_text_cached(font, text, size)
      rl.draw_text_ex(font, text, rl.Vector2(x, y + (row - measured.y) / 2), size, 0, color)
      x += measured.x + gap
    y += row
