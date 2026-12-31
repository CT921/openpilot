"""
TOP: draw text with characters the prebuilt font atlases don't have (road names from mapd).

The UI fonts are loaded with the characters of the translations (and TOP's own text) only. RuntimeFont loads
the glyphs a given text needs from a TTF/OTF on the fly, on the UI thread. TOP: it keeps them, with the characters
of the texts before it (up to MAX_CODEPOINTS): a name it had, or one of characters it had, is drawn with no load.
It loaded the whole font again whenever the text changed: a road name flickering at a junction loaded it every
few frames.

One font for all of them: OpFont-SemiBold.otf has 16453 hanzi (all of Big5's), the other weights 6316, enough for the UI's
own text (top/system/ui/make_opfont.py). Also for the UI's texts only known at runtime (SharedRuntimeFont).
"""
import time
from collections import OrderedDict
from functools import cache
from importlib.resources import as_file

import raylib_nb as rl
from openpilot.common.swaglog import cloudlog
from openpilot.system.ui.lib.application import FONT_DIR

ASCII = range(32, 127)
MAX_CODEPOINTS = 1024  # characters kept loaded: past them, it's loaded with the text's own again
SLOW_LOAD_S = 0.016  # a load on the UI thread longer than a frame (60 fps) is logged: how long, on the device
SLOW_LOG_S = 10.  # once this often at most (a road name a few frames each, every one new)


class RuntimeFont:
  def __init__(self, font_file: str = "OpFont-SemiBold.otf", size: int = 64):
    self._font_file = font_file
    self._size = size
    self._text: str | None = None
    self._font: rl.Font | None = None
    self._have: frozenset[int] = frozenset()  # the characters it has
    self._slow_logged_at: float | None = None
    self._slow_since = 0  # slow loads not logged since

  def get(self, text: str, fallback: rl.Font) -> rl.Font:
    """A font with all characters of `text` (plus ASCII), `fallback` if the font file can't be loaded."""
    if text != self._text:
      self._text = text
      needed = frozenset(ASCII) | {ord(c) for c in text}
      if self._font is None or not needed <= self._have:
        wanted = needed | self._have if len(needed | self._have) <= MAX_CODEPOINTS else needed
        self._unload()
        self._font, self._have = self._load(sorted(wanted)), wanted
    return self._font if self._font is not None else fallback

  def _load(self, codepoints: list[int]) -> rl.Font | None:
    with as_file(FONT_DIR.joinpath(self._font_file)) as path:
      if path.exists():
        start = time.monotonic()
        font = rl.load_font_ex(path.as_posix(), self._size, codepoints, len(codepoints))
        now = time.monotonic()
        took = now - start
        if took > SLOW_LOAD_S:
          self._slow_since += 1
          if self._slow_logged_at is None or now - self._slow_logged_at >= SLOW_LOG_S:
            cloudlog.warning(f"runtime font: {self._font_file}, {len(codepoints)} characters loaded in {took * 1000:.0f} ms " +
                             f"({self._slow_since} past {SLOW_LOAD_S * 1000:.0f} ms)")
            self._slow_logged_at, self._slow_since = now, 0
        if font.texture.id != 0:
          rl.set_texture_filter(font.texture, rl.TextureFilter.TEXTURE_FILTER_BILINEAR)
          return font
    return None

  def _unload(self):
    font, self._font, self._have = self._font, None, frozenset()
    if font is not None:
      rl.unload_font(font)

  def __del__(self):
    try:
      self._unload()
    except Exception:
      pass


class NameFont(RuntimeFont):
  """For the names of the road the car is on and of the one it turns into (name_font), one or two in a frame. Each has a small font of
  its own, the last KEPT are kept. A new road's name loaded all names' characters again, twice (the HUD's and the panel's): one
  frame of the UI's 14 to 23 ms late (C3)"""
  KEPT = 8

  def __init__(self):
    super().__init__()
    self._fonts: OrderedDict[frozenset[int], rl.Font | None] = OrderedDict()

  def get(self, text: str, fallback: rl.Font) -> rl.Font:
    needed = frozenset(map(ord, text + "..."))  # it may be cut at the end
    if needed in self._fonts:
      self._fonts.move_to_end(needed)
    else:
      self._fonts[needed] = self._load(sorted(needed))
      while len(self._fonts) > self.KEPT:
        font = self._fonts.popitem(last=False)[1]
        if font is not None:
          rl.unload_font(font)
    font = self._fonts[needed]
    return font if font is not None else fallback

  def _unload(self):
    while self._fonts:
      font = self._fonts.popitem()[1]
      if font is not None:
        rl.unload_font(font)


@cache
def name_font() -> NameFont:
  return NameFont()


class SharedRuntimeFont(RuntimeFont):
  """One for all the UI's texts with characters their atlas lacks, as Wi-Fi networks' names (application.font_fallback).
  Many are drawn in a frame, and raylib draws at its end: a font let go in one is unloaded in a later one."""

  def __init__(self):
    super().__init__()
    self._frame = 0
    self._let_go: list[tuple[int, rl.Font]] = []  # (the frame it was let go in, the font)

  def get_in(self, frame: int, text: str, fallback: rl.Font) -> rl.Font:
    self._frame = frame
    while self._let_go and self._let_go[0][0] != frame:
      rl.unload_font(self._let_go.pop(0)[1])
    return self.get(text, fallback)

  def _unload(self):
    font, self._font, self._have = self._font, None, frozenset()
    if font is not None:
      self._let_go.append((self._frame, font))

  def close(self):
    self._unload()
    while self._let_go:
      rl.unload_font(self._let_go.pop()[1])

  def __del__(self):  # close() before the window's
    pass
