"""TOP: the road names on the navigation display map, as Google's: dark text with a white halo. navmapd draws them, not the UI:
for each picture it took one of the UI's frames 6 ms more (drawing in software, each name 9 times), and for a new name 20 to 28
ms (its font loaded again with all names' characters), on a comma 3, where a frame has 50 and took 30 to 40 already.

Each name is made into a picture once (map_text.cc, from the UI's font file) and kept."""
import math
from collections import OrderedDict
from importlib.resources import as_file, files

import numpy as np

from openpilot.common.swaglog import cloudlog
from openpilot.top.selfdrive.navigation import raster

FONT_FILE = "OpFont-SemiBold.otf"  # 16453 hanzi (all of Big5's), as the UI's other names (runtime_font.py)
FONT_SCALE = 1.242  # a font's height for a size, as the UI's (application.FONT_SCALE): a hanzi is about as wide as the size
HALO = 3.0 / 34  # of the size, all around
TEXT_COLOR, HALO_COLOR = (60, 64, 67), (255, 255, 255)
KEPT = 64  # names


class Lettering:
  def __init__(self, font_file: str = FONT_FILE):
    self._font_file = font_file
    self._font: bytes | None = None
    self._failed = False
    self._pictures: OrderedDict[tuple[str, float], np.ndarray] = OrderedDict()

  def _load(self) -> bytes | None:
    if self._font is None and not self._failed:
      try:
        with as_file(files("openpilot.selfdrive").joinpath("assets/fonts", self._font_file)) as path:
          font = path.read_bytes()
        if raster.text_width(font, 32.0, "a") <= 0:
          raise ValueError("not a font")
        self._font = font
      except (OSError, ValueError):  # a map without names, then
        self._failed = True
        cloudlog.exception(f"navigation display map: no names, {self._font_file} can't be read")
    return self._font

  def picture(self, text: str, size: float) -> np.ndarray | None:
    """the text at this size (as the UI's: FONT_SCALE) with its halo: packed RGBA, the colors times the alpha"""
    key = (text, size)
    if key in self._pictures:
      self._pictures.move_to_end(key)
      return self._pictures[key]
    font = self._load()
    if font is None:
      return None
    halo, line = max(1, round(size * HALO)), size * FONT_SCALE
    width, height = math.ceil(raster.text_width(font, line, text)) + 2 * (halo + 1), math.ceil(line) + 2 * (halo + 1)
    ink = raster.text_ink(font, line, text, halo + 1, width, height) / 255.0
    # white text at 8 places around it, each over the one before
    clear = np.ones((height + 2 * halo, width + 2 * halo))
    for dx, dy in ((0, 0), (1, 0), (2, 0), (0, 1), (2, 1), (0, 2), (1, 2), (2, 2)):
      clear[dy * halo:dy * halo + height, dx * halo:dx * halo + width] *= 1.0 - ink
    around = (1.0 - clear[halo:-halo, halo:-halo]) * (1.0 - ink)
    alpha = np.rint(255 * (around + ink))
    channels = [np.minimum(np.rint(around * h + ink * t), alpha) for h, t in zip(HALO_COLOR, TEXT_COLOR, strict=True)] + [alpha]
    picture = np.ascontiguousarray(np.stack(channels, axis=-1).astype(np.uint8)).view(np.uint32).reshape(height, width)
    self._pictures[key] = picture
    while len(self._pictures) > KEPT:
      self._pictures.popitem(last=False)
    return picture

  def draw(self, image: np.ndarray, text: str, x: float, y: float, size: float):
    """the text on an image (packed RGBA), its middle at (x, y)"""
    picture = self.picture(text, size)
    if picture is not None:
      rows, columns = picture.shape
      raster.lay(image, picture, round(x - columns / 2), round(y - rows / 2))
