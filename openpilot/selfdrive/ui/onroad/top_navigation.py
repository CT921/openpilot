"""TOP: navigation on the comma 3 / 3X driving screen, a panel on the right like the comma four's
(selfdrive/ui/mici/onroad/navigation.py): the next turn, its distance and road, the map, and the time and distance left.
Shown with navigation on (NavigationEnabled) and a destination set.

The map is navmapd's (Google Maps' style, top/selfdrive/navigation/display_map.py) with its road names
drawn here; without navmapd's frames, the model's map mapsd renders."""
import itertools
from collections.abc import Callable

import numpy as np
import raylib_nb as rl

from msgq.visionipc import VisionIpcClient
from openpilot.common.swaglog import cloudlog
from openpilot.cereal.visionipc import VisionStreamType
from openpilot.selfdrive.navigation.helpers import latest_gps_source
from openpilot.selfdrive.navigation.renderer import SIZE
from openpilot.selfdrive.ui.mici.onroad.navigation import MAP_COLORS, STALE_SECONDS, format_distance
from openpilot.selfdrive.ui.onroad.cameraview import CONNECTION_RETRY_INTERVAL
from openpilot.selfdrive.ui.onroad.road_level import C3_SIZE, RoadLevelSwitch
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import FontWeight, TextAlignment, TextAlignmentVertical, gui_app
from openpilot.system.ui.lib.runtime_font import RuntimeFont
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.lib.wrap_text import wrap_text
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.widgets import Widget
from openpilot.system.ui.widgets.label import UnifiedLabel, gui_label
from openpilot.top.selfdrive.navigation import display_map

PANEL_WIDTH = 620
PADDING = 24
HEADER_HEIGHT = 230
FOOTER_HEIGHT = 90
ARROW_SCALE = 3.4
ROAD_SIZE = 46
CURRENT_ROAD_SIZE = 64  # TOP: without a destination (the map always on), the road the car is on, in the header
WAITING_GPS_MAP_SIZE = 44  # its line instead without a fix: a line of the panel
LABEL_SIZE = display_map.LABEL_FONT_SIZE  # as navmapd spaces them
LABEL_HALO = LABEL_SIZE * 3.0 / 34  # 3 px at the 34 they were
LABEL_COLOR = rl.Color(60, 64, 67, 255)
HAZE = rl.Color(int(display_map.HAZE[0]), int(display_map.HAZE[1]), int(display_map.HAZE[2]), 255)
HAZE_CLEAR = rl.Color(HAZE.r, HAZE.g, HAZE.b, 0)
BACKGROUND = rl.Color(7, 13, 18, 255)
ACCENT = rl.Color(155, 230, 185, 255)
MUTED = rl.Color(162, 175, 185, 255)

WAITING_TEXT = tr_noop("Waiting for route")
GPS_TEXT = tr_noop("GPS fix")
ROUTE_TEXT = tr_noop("Route")
MAP_TEXT = tr_noop("Map")
ESTIMATE_TEXT = tr_noop("No GPS: estimated by car speed")  # TOP: navmapd's estimate in a tunnel
YES_TEXT = tr_noop("yes")
NO_TEXT = tr_noop("no")
# TOP: why the map isn't shown, not just "no" (a car park without GPS read as if there were no map)
MAP_WAITING_GPS_TEXT = tr_noop("waiting for GPS")
MAP_LOADING_TEXT = tr_noop("loading")
MAP_NONE_TEXT = tr_noop("no map source")
WAITING_GPS_MAP_TEXT = tr_noop("Waiting for GPS to update the map")  # the map always on without a fix: the last fix's map
WAITING_GPS_ROUTE_TEXT = tr_noop("Waiting for GPS to plan the route")  # with a destination
MAP_NONE_HINT = tr_noop("Enter your own Mapbox token on the navigation page (without comma prime), or download offline maps in the maps " +
                        "settings.")
STATUS_SIZE, HINT_SIZE = 40, 32
REMAINING_TEXT = tr_noop("{minutes} min · {distance}")


def ellipsize(text: str, max_width: float, width_of: Callable[[str], float]) -> str:
  """text cut at the end with ... to fit max_width (as top_hud.py's road name)"""
  if width_of(text) <= max_width:
    return text
  while text and width_of(text + "...") > max_width:
    text = text[:-1]
  return text + "..."


def navigation_shown(enabled: bool, destination_set: bool) -> bool:
  return enabled and destination_set


def panel_shown(navigation_enabled: bool, destination_set: bool, map_always_on: bool, map_shown: bool) -> bool:
  """TOP: the panel with navigation's destination; with the map always on (MapAlwaysOn), as last left instead (a double
  tap on the right third shows or hides it, a new destination shows it)"""
  return map_shown if map_always_on else navigation_shown(navigation_enabled, destination_set)


def in_map_tap_area(rect: rl.Rectangle, x: float) -> bool:
  """the right third of the driving screen: where the panel is (PANEL_WIDTH of its width), double tapped to show or hide it"""
  return x >= rect.x + rect.width * 2 / 3


NOTE_MAX_SIZE, NOTE_MIN_SIZE = 52, 30  # the estimate's note on the map: as big as fits in a line, within these


def note_size(width: float, measure: Callable[[int], float]) -> int:
  """the biggest font size (even, NOTE_MAX_SIZE at most) the note fits a line of `width` with; NOTE_MIN_SIZE else"""
  size = NOTE_MAX_SIZE
  while size > NOTE_MIN_SIZE and measure(size) > width:
    size -= 2
  return size


def estimate_shown(gps_source: str | None) -> bool:
  """navmapd's frames without a GPS fix are its estimate along the route by the car's speed (a tunnel)"""
  return gps_source is None


def split_rect(rect: rl.Rectangle, shown: bool) -> tuple[rl.Rectangle, rl.Rectangle | None]:
  """The camera's part of the screen and the panel's (None without the panel)"""
  if not shown or rect.width <= 2 * PANEL_WIDTH:
    return rect, None
  return (rl.Rectangle(rect.x, rect.y, rect.width - PANEL_WIDTH, rect.height),
          rl.Rectangle(rect.x + rect.width - PANEL_WIDTH, rect.y, PANEL_WIDTH, rect.height))


def arrow_points(modifier: str) -> list[tuple[float, float]]:
  """The maneuver arrow's polyline around its center (the comma four's shape): straight, or bent left / right"""
  flip = -1 if 'left' in modifier else 1
  if modifier in ('straight', ''):
    return [(0, 14), (0, -12), (-6, -5), (0, -12), (6, -5)]
  return [(-flip*9, 14), (-flip*9, -4), (-flip*2, -9), (flip*9, -9), (flip*3, -15), (flip*9, -9), (flip*3, -3)]


def map_target(area: rl.Rectangle) -> rl.Rectangle:
  """The map frame scaled into a square as wide as it fits, at the bottom of the area"""
  side = min(area.width, area.height)
  return rl.Rectangle(area.x + (area.width - side) / 2, area.y + area.height - side, side, side)


def display_target(area: rl.Rectangle, map_width: float = display_map.WIDTH, map_height: float = display_map.HEIGHT) -> \
    tuple[rl.Rectangle, float]:
  """navmapd's frame (of a map this many panel pixels) scaled to fit the area, at its bottom (the car is near the
  bottom), and the scale"""
  scale = min(area.width / map_width, area.height / map_height)
  width, height = map_width * scale, map_height * scale
  return rl.Rectangle(area.x + (area.width - width) / 2, area.y + area.height - height, width, height), scale


def screen_rect(target: rl.Rectangle, k: int) -> tuple[int, int, int, int, int]:
  """the target in the screen's pixels (k of them a UI pixel), and k"""
  return round(target.x * k), round(target.y * k), round(target.width * k), round(target.height * k), k


def screen_region(screen: np.ndarray, rect: tuple[int, int, int, int, int]) -> np.ndarray | None:
  """a copy of that part of rcpu's screen (premultiplied RGBA, rows bottom up), top down as blit takes it; none off it"""
  x, y, w, h, _ = rect
  rows, cols = screen.shape[:2]
  if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > cols or y + h > rows:
    return None
  return np.ascontiguousarray(screen[rows - y - h:rows - y, x:x + w][::-1])


def map_status(ready: bool, gps: bool, nav_map_state: str) -> str:
  """the map's status line: shown, else why not: no GPS fix to show it at, none of navmapd's sources opens, or loading"""
  if ready:
    return YES_TEXT
  if not gps:
    return MAP_WAITING_GPS_TEXT
  return MAP_NONE_TEXT if nav_map_state == display_map.MAP_STATE_NONE else MAP_LOADING_TEXT


def draw_note(text: str, area: rl.Rectangle, font: rl.Font | None = None):
  """a line on top of the map, black and rounded, as big as fits to read at a glance (the tunnel's estimate, the map
  always on's). With a font (a road name of any characters), drawn in it"""
  measure_font = font or gui_app.font(FontWeight.BOLD)
  size = note_size(area.width - 48, lambda s: measure_text_cached(measure_font, text, s).x)
  note = rl.Rectangle(area.x + 8, area.y + 8, area.width - 16, size + 24)
  rl.draw_rectangle_rounded(note, 0.3, 8, rl.Color(0, 0, 0, 190))
  if font is None:
    gui_label(note, text, size, rl.WHITE, FontWeight.BOLD, alignment=TextAlignment.CENTER)
  else:
    width = measure_text_cached(font, text, size).x
    rl.draw_text_ex(font, text, rl.Vector2(note.x + (note.width - width) / 2, note.y + 12), size, 0, rl.WHITE)


def current_road_name(sm) -> str:
  """mapd's road name (liveMapDataTOP), as the HUD's (top_state.py); none from a mapd that isn't sending"""
  return str(sm['liveMapDataTOP'].roadName) if sm.alive['liveMapDataTOP'] and sm.recv_frame['liveMapDataTOP'] > 0 else ""


def label_font_key(labels: list[tuple[float, float, str]]) -> str:
  """the characters of all labels: one runtime font for them"""
  return ''.join(sorted({c for _, _, text in labels for c in text}))


class TopNavigationPanel(Widget):
  def __init__(self):
    super().__init__()
    self._client = VisionIpcClient('mapsd', VisionStreamType.VISION_STREAM_MAP, True)
    self._last_connect = 0.0
    self._frame_time = 0.0
    self._texture = None
    self._display_client = VisionIpcClient('navmapd', VisionStreamType.VISION_STREAM_MAP, True)
    self._display_last_connect = 0.0
    self._display_time = 0.0
    self._display_texture = None
    self._labels: list[tuple[float, float, str]] = []
    self._haze: tuple[float, float] | None = None
    self._label_font = RuntimeFont("OpFont-SemiBold.otf")
    # Mapbox's road names: Chinese ones aren't in the UI's fonts (made with the translations' characters): a font with
    # the name's characters, as mapd's road name (top_hud.py)
    self._road_font = RuntimeFont("OpFont-SemiBold.otf")
    self._remaining_label = UnifiedLabel('', 44, FontWeight.BOLD, rl.WHITE, scroll=True)
    # TOP: the map, its haze and road names as drawn, kept until navmapd's next frame (5 a second, the UI draws 20):
    # the UI draws in software, and drawing them each frame (the frame scaled up, each name 9 times for its halo) kept
    # its core busy (20 fps fell to 15 while driving, C3X)
    self._map_copy: tuple[tuple, np.ndarray] | None = None
    self._map_copy_failed = False
    self._full_texture = None  # TOP: navmapd's whole-panel frames (the map always on without a route)
    self._display_full = False
    self.road_level = RoadLevelSwitch(**C3_SIZE)  # on the map; taps: augmented_road_view.py

  def _update_state(self):
    self._update_display()
    self._update_model_map()

  def _update_display(self):
    """navmapd's frames: RGBA, then the road labels"""
    if not self._display_client.is_connected():
      if rl.get_time() - self._display_last_connect < CONNECTION_RETRY_INTERVAL:
        return
      self._display_last_connect = rl.get_time()
      if not self._display_client.connect(False) or not self._display_client.num_buffers:
        return
      self._unload_display_texture()
      self._display_texture, self._full_texture = (
        rl.load_texture_from_image(rl.Image(None, w, h, 1, rl.PixelFormat.PIXELFORMAT_UNCOMPRESSED_R8G8B8A8))
        for w, h in ((display_map.FRAME_WIDTH, display_map.FRAME_HEIGHT), (display_map.FULL_FRAME_WIDTH, display_map.FULL_FRAME_HEIGHT)))
      for texture in (self._display_texture, self._full_texture):
        rl.set_texture_filter(texture, rl.TextureFilter.TEXTURE_FILTER_BILINEAR)
    frame = self._display_client.recv(timeout_ms=0)
    if frame is None or self._display_texture is None or self._full_texture is None:
      return
    data = np.frombuffer(frame.data, dtype=np.uint8)
    if len(data) < display_map.FRAME_BYTES + display_map.LABEL_BYTES:
      return
    # TOP: a frame of the route's panel, or of the whole panel (the map always on without a route): told after its pixels
    self._labels, self._haze, full = display_map.unpack_frame(data[display_map.FRAME_BYTES:display_map.FRAME_BYTES + display_map.LABEL_BYTES])
    if full:
      rl.update_texture(self._full_texture, data[:display_map.FULL_FRAME_BYTES])
    else:
      rl.update_texture(self._display_texture, data[:display_map.FRAME_BYTES])
    self._display_full = full
    self._display_time = rl.get_time()
    self._map_copy = None

  def _update_model_map(self):
    if not self._client.is_connected():
      if rl.get_time() - self._last_connect < CONNECTION_RETRY_INTERVAL:
        return
      self._last_connect = rl.get_time()
      if not self._client.connect(False) or not self._client.num_buffers:
        return
      self._unload_texture()
      self._texture = rl.load_texture_from_image(rl.Image(None, SIZE, SIZE, 1, rl.PixelFormat.PIXELFORMAT_UNCOMPRESSED_R8G8B8))
      rl.set_texture_filter(self._texture, rl.TextureFilter.TEXTURE_FILTER_BILINEAR)
    frame = self._client.recv(timeout_ms=0)
    if frame is not None and self._texture is not None:
      gray = np.frombuffer(frame.data, dtype=np.uint8, count=SIZE * SIZE)
      rl.update_texture(self._texture, MAP_COLORS[gray])
      # without a usable map, mapsd publishes black frames with a zero timestamp
      self._frame_time = rl.get_time() if self._client.timestamp_sof else 0.0

  @property
  def destination_expected(self) -> bool:
    """navigation on with a destination: its route is what's shown (or waited for), not the map always on's"""
    return ui_state.navigation_enabled and ui_state.nav_destination_set

  @property
  def routing(self) -> bool:
    return ui_state.sm.valid['navInstruction'] and ui_state.sm.alive['navInstruction']

  @property
  def map_ready(self) -> bool:
    return (self.display_ready and not self._display_full) or (self._texture is not None and 0 <= rl.get_time() - self._frame_time < STALE_SECONDS)

  @property
  def display_ready(self) -> bool:
    return self._display_texture is not None and self._display_time > 0 and 0 <= rl.get_time() - self._display_time < STALE_SECONDS

  def _draw_haze(self, target: rl.Rectangle, scale: float):
    """far ahead the map fades into a pale haze, as Google's (drawn here: free for the GPU, slow for navmapd)"""
    if self._haze is None:
      return
    thick, clear = (min(max(row * scale, 0.0), target.height) for row in self._haze)
    x, y, width = int(target.x), int(target.y), int(round(target.width))
    if thick > 0:
      rl.draw_rectangle(x, y, width, int(round(thick)), HAZE)
    if clear > thick:
      rl.draw_rectangle_gradient_v(x, y + int(round(thick)), width, int(round(clear - thick)), HAZE, HAZE_CLEAR)

  def _draw_labels(self, target: rl.Rectangle, scale: float):
    """the road names on navmapd's map: dark text with a white halo, as Google's"""
    if not self._labels:
      return
    fallback = gui_app.font(FontWeight.SEMI_BOLD)
    key = label_font_key(self._labels)
    font = fallback if key.isascii() else self._label_font.get(key, fallback)
    size = LABEL_SIZE * scale
    halo = LABEL_HALO * scale
    for x, y, text in self._labels:
      width = measure_text_cached(font, text, round(size)).x
      origin = rl.Vector2(target.x + x * scale - width / 2, target.y + y * scale - size / 2)
      for dx, dy in ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
        rl.draw_text_ex(font, text, rl.Vector2(origin.x + dx * halo, origin.y + dy * halo), size, 0, rl.WHITE)
      rl.draw_text_ex(font, text, origin, size, 0, LABEL_COLOR)

  def _draw_arrow(self, x: float, y: float, modifier: str):
    points = [rl.Vector2(x + ARROW_SCALE * px, y + ARROW_SCALE * py) for px, py in arrow_points(modifier)]
    for a, b in itertools.pairwise(points):
      rl.draw_line_ex(a, b, 16, ACCENT)
    for point in points:
      rl.draw_circle_v(point, 8, ACCENT)

  def _draw_road(self, text: str, area: rl.Rectangle, size: int = ROAD_SIZE):
    if not text:
      return
    fallback = gui_app.font(FontWeight.SEMI_BOLD)
    font = fallback if text.isascii() else self._road_font.get(text, fallback)
    text = ellipsize(text, area.width, lambda t: measure_text_cached(font, t, size).x)
    rl.draw_text_ex(font, text, rl.Vector2(area.x, area.y), size, 0, rl.WHITE)

  def _draw_estimate_note(self, area: rl.Rectangle):
    """the map shows navmapd's estimate (no fix, a tunnel): said on top of it"""
    draw_note(tr(ESTIMATE_TEXT), area)

  def _render_full(self, rect: rl.Rectangle):
    """TOP: the map always on without a route: the map on the whole panel, on it what's said in the header otherwise, as
    the tunnel's note: waiting for a fix (the map the last one's) or for the destination's route, else the road the car is on"""
    rl.draw_rectangle_rec(rect, BACKGROUND)
    texture = self._full_texture
    if texture is None:  # shown with it only (_render)
      return
    target, scale = display_target(rect, display_map.FULL_WIDTH, display_map.FULL_HEIGHT)
    if not self._draw_map_copy(target):
      rl.draw_texture_pro(texture, rl.Rectangle(0, 0, display_map.FULL_FRAME_WIDTH, display_map.FULL_FRAME_HEIGHT), target,
                          rl.Vector2(0, 0), 0, rl.WHITE)
      self._draw_haze(target, scale)
      self._draw_labels(target, scale)
      self._keep_map_copy(target)
    if latest_gps_source(ui_state.sm) is None:
      draw_note(tr(WAITING_GPS_ROUTE_TEXT if self.destination_expected else WAITING_GPS_MAP_TEXT), rect)
    elif self.destination_expected:
      draw_note(tr(WAITING_TEXT), rect)
    elif road := current_road_name(ui_state.sm):  # a name of any characters: the runtime font's
      fallback = gui_app.font(FontWeight.BOLD)
      draw_note(road, rect, fallback if road.isascii() else self._road_font.get(road, fallback))
    self.road_level.draw(rect)

  def _draw_status(self, area: rl.Rectangle):
    """What the map is waiting for, in its place"""
    gps = latest_gps_source(ui_state.sm) is not None
    statuses = [(GPS_TEXT, YES_TEXT if gps else NO_TEXT)]
    if self.destination_expected:  # TOP: the map always on, no destination: no route to wait for
      statuses.append((ROUTE_TEXT, YES_TEXT if self.routing else NO_TEXT))
    status = map_status(self.map_ready, gps, ui_state.nav_map_state)
    statuses.append((MAP_TEXT, status))
    for i, (name, value) in enumerate(statuses):
      gui_label(rl.Rectangle(area.x + 16, area.y + 20 + i * 56, area.width - 32, 50), f'{tr(name)}: {tr(value)}', STATUS_SIZE,
                ACCENT if value == YES_TEXT else MUTED, FontWeight.MEDIUM, alignment_vertical=TextAlignmentVertical.TOP)
    if status == MAP_NONE_TEXT:  # what to do about it, under the lines
      font = gui_app.font(FontWeight.NORMAL)
      y = area.y + 20 + len(statuses) * 56 + 12
      for line in wrap_text(font, tr(MAP_NONE_HINT), HINT_SIZE, area.width - 32):
        gui_label(rl.Rectangle(area.x + 16, y, area.width - 32, HINT_SIZE + 8), line, HINT_SIZE, MUTED, FontWeight.NORMAL,
                  alignment_vertical=TextAlignmentVertical.TOP)
        y += HINT_SIZE + 10

  def _render(self, rect: rl.Rectangle):
    # TOP: navmapd's whole-panel frames, without a route: with a destination too, until its route comes. Taken for the route's
    # there, their road names were drawn on that one's map, still black: no fix (no route) and it stayed so
    if self._display_full and self.display_ready and self._full_texture is not None and not (self.destination_expected and self.routing):
      self._render_full(rect)
      return
    rl.draw_rectangle_rec(rect, BACKGROUND)
    x, y, width = rect.x + PADDING, rect.y + PADDING, rect.width - 2 * PADDING
    instruction = ui_state.sm['navInstruction']
    if self.routing:
      self._draw_arrow(x + 60, y + 60, instruction.maneuverModifier)
      gui_label(rl.Rectangle(x + 140, y + 10, width - 140, 100), format_distance(max(0, instruction.maneuverDistance)), 84, rl.WHITE,
                FontWeight.BOLD, alignment_vertical=TextAlignmentVertical.TOP)
      self._draw_road(instruction.maneuverPrimaryText or instruction.maneuverSecondaryText, rl.Rectangle(x, y + 140, width, 60))
    elif self.destination_expected:
      gui_label(rl.Rectangle(x, y + 30, width, 60), tr(WAITING_TEXT), 50, rl.WHITE, FontWeight.BOLD,
                alignment_vertical=TextAlignmentVertical.TOP)
    elif latest_gps_source(ui_state.sm) is None:  # TOP: the map always on without a fix: the map is where the last one was
      gui_label(rl.Rectangle(x, y + 80, width, 60), tr(WAITING_GPS_MAP_TEXT), WAITING_GPS_MAP_SIZE, MUTED, FontWeight.BOLD,
                alignment_vertical=TextAlignmentVertical.TOP)
    else:  # TOP: the map always on, no destination: the road the car is on (mapd's)
      self._draw_road(current_road_name(ui_state.sm), rl.Rectangle(x, y + 70, width, CURRENT_ROAD_SIZE + 10), CURRENT_ROAD_SIZE)

    area = rl.Rectangle(x, rect.y + HEADER_HEIGHT, width, rect.height - HEADER_HEIGHT - FOOTER_HEIGHT)
    rl.draw_rectangle_rec(area, rl.BLACK)
    if self.display_ready and not self._display_full and self._display_texture is not None:
      target, scale = display_target(area)
      if not self._draw_map_copy(target):
        rl.draw_texture_pro(self._display_texture, rl.Rectangle(0, 0, display_map.FRAME_WIDTH, display_map.FRAME_HEIGHT), target,
                            rl.Vector2(0, 0), 0, rl.WHITE)
        self._draw_haze(target, scale)
        self._draw_labels(target, scale)
        self._keep_map_copy(target)
      if self.destination_expected and estimate_shown(latest_gps_source(ui_state.sm)):  # the map always on's says so above
        self._draw_estimate_note(area)
    elif self._texture is not None and self.map_ready:
      rl.draw_texture_pro(self._texture, rl.Rectangle(0, 0, SIZE, SIZE), map_target(area), rl.Vector2(0, 0), 0, rl.WHITE)
    else:
      self._draw_status(area)
    self.road_level.draw(area)

    if self.routing:
      minutes = max(1, round(max(0, instruction.timeRemaining) / 60))
      self._remaining_label.set_text(tr(REMAINING_TEXT).format(minutes=minutes, distance=format_distance(max(0, instruction.distanceRemaining))))
      self._remaining_label.render(rl.Rectangle(x, rect.y + rect.height - FOOTER_HEIGHT + 18, width, 56))

  def _unload_texture(self):
    if self._texture:
      rl.unload_texture(self._texture)
      self._texture = None

  def _keep_map_copy(self, target: rl.Rectangle):
    """what was just drawn of navmapd's frame, read back from rcpu's screen (as hud_renderer's text shadows), for the
    frames until its next. Not readable (no software renderer): drawn each frame, as before"""
    self._map_copy = None
    if self._map_copy_failed:
      return
    try:
      rl.cpu.target_raylib()  # what raylib drew so far is on the screen
      screen = rl.cpu.screen()
      key = screen_rect(target, screen.shape[1] // gui_app.width)
      region = screen_region(screen, key)
    except (AttributeError, RuntimeError, TypeError, ValueError) as e:
      self._map_copy_failed = True
      cloudlog.warning(f"navigation panel: map not kept between navmapd's frames ({type(e).__name__})")
      return
    if region is not None:
      self._map_copy = (key, region)

  def _draw_map_copy(self, target: rl.Rectangle) -> bool:
    """the map, haze and names as drawn for navmapd's frame, if kept for this place"""
    if self._map_copy is None:
      return False
    key, region = self._map_copy
    x, y, w, h, k = key
    if key != screen_rect(target, k):
      return False
    try:
      rl.cpu.target_raylib()
      rl.cpu.blit(region, w, h, w * 4, False, rl.Rectangle(0, 0, w, h), rl.Rectangle(x / k, y / k, w / k, h / k), rl.Vector2(0, 0),
                  0.0, rl.WHITE, False)
    except (AttributeError, RuntimeError, TypeError, ValueError) as e:
      self._map_copy, self._map_copy_failed = None, True
      cloudlog.warning(f"navigation panel: map not kept between navmapd's frames ({type(e).__name__})")
      return False
    return True

  def _unload_display_texture(self):
    self._map_copy = None
    if self._display_texture:
      rl.unload_texture(self._display_texture)
      self._display_texture = None
    if self._full_texture:
      rl.unload_texture(self._full_texture)
      self._full_texture = None

  def close(self):
    self._unload_texture()
    self._unload_display_texture()
