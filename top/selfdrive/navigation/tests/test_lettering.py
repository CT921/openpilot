"""TOP: the road names on the navigation display map (lettering.py, map_text.cc)"""
import inspect
import re
from importlib.resources import as_file, files
from unittest import mock

import numpy as np
from fontTools.ttLib import TTFont

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.ui.lib import application
from openpilot.top.selfdrive.navigation import display_map as dm
from openpilot.top.selfdrive.navigation import lettering, raster
from openpilot.top.selfdrive.navigation.lettering import HALO, HALO_COLOR, TEXT_COLOR, Lettering

NAMES = ("羅斯福路五段", "中山北路", "Main St", "石碇", "台64線 (八里新店)")


def channels(picture: np.ndarray) -> np.ndarray:
  return picture.view(np.uint8).reshape(*picture.shape, 4).astype(int)


class TestLettering(OpenpilotTestCase):
  def test_as_the_font_says(self):
    with as_file(files("openpilot.selfdrive").joinpath("assets/fonts", lettering.FONT_FILE)) as path:
      file, font = path.read_bytes(), TTFont(path)
    letters, advances, head = font.getBestCmap() or {}, font["hmtx"].metrics, font["hhea"]
    for size in (46.0, 46 * dm.PANEL_WIDTH / dm.WIDTH):
      for text in NAMES:
        width = sum(advances[letters[ord(c)]][0] for c in text) * size / (head.ascent - head.descent)
        assert abs(raster.text_width(file, size, text) - width) < 0.01, text
    # one letter after the other, each where the widths before it put it
    both, first = (raster.text_ink(file, 46.0, text, 4, 120, 54) for text in ("中山", "中"))
    second = raster.text_ink(file, 46.0, "山", 4 + round(raster.text_width(file, 46.0, "中")), 160, 160)[:54]
    assert (both[:, :40] == first[:, :40]).all() and first.max() == 255 and not first[:, 45:].any() and second.any() and both[:, 45:].any()
    # a letter it lacks takes a place, and nothing is drawn there; no text: nothing
    assert 0xE000 not in letters and not raster.text_ink(file, 46.0, "\ue000", 4, 60, 60).any()
    assert raster.text_width(file, 46.0, "") == 0 and not raster.text_ink(file, 46.0, "", 4, 60, 60).any()
    # what doesn't fit is cut off
    whole = raster.text_ink(file, 46.0, "中山", 4, 120, 54)
    for width, height in ((30, 54), (120, 20), (1, 1)):
      assert (raster.text_ink(file, 46.0, "中山", 4, width, height) == whole[:height, :width]).all()

  def test_as_big_as_the_uis(self):
    # C3 and C3X's panel draws the road the car is on: a size is the same there, and what the names are kept apart by. The UI's from its
    # source: the tests run with C4's (BIG_UI is off)
    scale = re.search(r"^FONT_SCALE = ([\d.]+) if BIG_UI ", inspect.getsource(application), re.MULTILINE)
    assert scale is not None and float(scale[1]) == lettering.FONT_SCALE
    picture = Lettering().picture("中山北路", 46.0)
    assert picture is not None and abs(picture.shape[1] - 2 * (round(46 * HALO) + 1) - 4 * dm.LABEL_CHAR[0]) < 6

  def test_dark_with_a_white_halo(self):
    letters = Lettering()
    for size in (46.0, 49.9):
      for text in NAMES:
        picture = letters.picture(text, size)
        assert picture is not None
        pixels, halo = channels(picture), 4  # 3 at the 34 they were
        assert round(size * HALO) == halo
        alpha = pixels[..., 3]
        assert (pixels[..., :3] <= alpha[..., None]).all()  # the colors times the alpha
        assert (pixels[alpha == 255][:, :3].max(axis=0) == HALO_COLOR).all() and (pixels[alpha == 255][:, :3].min(axis=0) == TEXT_COLOR).all()
        # all of it is in the picture, and white is around all that's dark
        assert not alpha[0].any() and not alpha[-1].any() and not alpha[:, 0].any() and not alpha[:, -1].any()
        rows, columns = ((alpha == 255) & (pixels[..., 0] == TEXT_COLOR[0])).nonzero()
        for dy, dx in ((-halo, 0), (halo, 0), (0, -halo), (0, halo), (halo, halo), (-halo, -halo)):
          assert (alpha[rows + dy, columns + dx] == 255).all()

  def test_laid_over_the_map(self):
    rng = np.random.default_rng(1)
    letters = Lettering()
    picture = letters.picture("中山北路", 46.0)
    assert picture is not None
    height, width = picture.shape
    over = channels(picture)
    # in it, over each edge and corner, and beside it
    for x, y in ((40, 30), (-20, 30), (250, 30), (40, -25), (40, 130), (-20, -25), (290, 140), (-width, 10), (300, 10), (10, 160), (10, -height)):
      image = rng.integers(0, 1 << 32, (160, 300), dtype=np.uint32) | np.uint32(0xFF000000)
      room = np.zeros((160 + 2 * height, 300 + 2 * width, 4), dtype=int)
      room[height:-height, width:-width] = channels(image)
      place = room[y + height:y + 2 * height, x + width:x + 2 * width]
      place[:] = over + np.rint(place * (255 - over[..., 3:]) / 255).astype(int)
      raster.lay(image, picture, x, y)
      assert np.abs(channels(image) - room[height:-height, width:-width]).max() <= 1, (x, y)
    # its middle where it's drawn
    image = np.zeros((160, 300), dtype=np.uint32)
    letters.draw(image, "中山北路", 150.0, 80.0, 46.0)
    rows, columns = image.nonzero()
    assert abs((rows.min() + rows.max()) / 2 - 80) < 4 and abs((columns.min() + columns.max()) / 2 - 150) < 2

  def test_made_once(self):
    letters = Lettering()
    with mock.patch.object(raster, 'text_ink', wraps=raster.text_ink) as made, mock.patch.object(lettering, 'KEPT', 3):
      for _ in range(5):
        assert letters.picture("中山北路", 46.0) is letters.picture("中山北路", 46.0)
      assert made.call_count == 1
      letters.picture("中山北路", 50.0)  # another size
      for text in ("一", "二"):
        letters.picture(text, 46.0)
        letters.picture("中山北路", 46.0)
      assert made.call_count == 4 and len(letters._pictures) == 3
      letters.picture("一", 46.0)  # still there: the least used of them went, at the other size
      assert made.call_count == 4

  def test_out_of_memory(self):
    # that frame is lost, not navmapd (as map_fill's)
    with mock.patch.object(raster, '_lib') as lib:
      lib.return_value.map_text.return_value = -1
      with self.assertRaises(MemoryError):
        raster.text_ink(b'', 46.0, "a", 4, 60, 60)

  def test_no_font(self):
    # the map without names, and said once
    view = dm.DisplayMap(lettering=Lettering("none.otf"))
    view.set_scene(dm.Scene.from_tiles({(0, 0, 0): dm.TileFeatures(lines=[(dm.PRIMARY, np.array([(0.5, 0.49999), (0.5, 0.50001)]), 0, '中山北路')])}))
    with mock.patch.object(lettering, 'cloudlog') as log:
      frames = [view.render(0.0, 0.0, 0.0, 0.5) for _ in range(3)]
      assert frames[0].labels and log.exception.call_count == 1
      with as_file(files("openpilot.selfdrive").joinpath("assets/fonts/OpFont-OFL.txt")) as path:
        assert raster.text_width(path.read_bytes(), 46.0, "a") < 0
      assert Lettering("OpFont-OFL.txt").picture("a", 46.0) is None and log.exception.call_count == 2
