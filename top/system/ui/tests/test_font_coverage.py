"""TOP: every character the UI shows has a glyph in the font it's drawn with (a missing one is drawn as a box)"""
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.ui.lib.multilang import FONT_FALLBACK_LANGUAGES

ROOT = Path(BASEDIR) / "openpilot"
FONTS = ROOT / "selfdrive/assets/fonts"
TRANSLATIONS = ROOT / "selfdrive/ui/translations"
INTER = "Inter-Medium.ttf"  # FontWeight.NORMAL
OPFONT = "OpFont-Regular.otf"  # the fallback for those languages and for TOP's Chinese text
# TOP's alerts and HUD text, Traditional Chinese in every language (TOP_TEXT_SOURCES in application.py)
TOP_TEXT = ("selfdrive/selfdrived/events.py", "selfdrive/ui/onroad/top_hud.py")


def glyphs(name: str) -> set[int] | None:
  """None where the font is an LFS pointer (Inter is, unless LFS files were pulled; OpFont is a regular blob)"""
  path = FONTS / name
  if path.stat().st_size < 1024 and path.read_bytes().startswith(b"version https://git-lfs"):
    return None
  return set(TTFont(path).getBestCmap() or {})


def shown(text: str) -> set[str]:
  # emoji (U+1F000 on, with their variation selectors and joiners) are drawn as pictures where the UI shows them
  # (system/ui/lib/emoji.py), not from a font
  return {c for c in text if 126 < ord(c) < 0x1F000 and not c.isspace() and not 0xFE00 <= ord(c) <= 0xFE0F and c != "\u200d"}


class TestFontCoverage(OpenpilotTestCase):
  def setup_method(self):
    self.inter, self.opfont = glyphs(INTER), glyphs(OPFONT)
    if self.opfont is None:
      raise unittest.SkipTest(f"{OPFONT} is an LFS pointer here")

  def test_translations(self):
    for po in sorted(TRANSLATIONS.glob("app_*.po")):
      language = po.stem.removeprefix("app_")
      font = self.opfont if language in FONT_FALLBACK_LANGUAGES else self.inter
      if font is None:
        continue
      missing = sorted(c for c in shown(po.read_text(encoding="utf-8")) if ord(c) not in font)
      assert not missing, f"{po.name}: {''.join(missing)}"

  def test_top_text(self):
    # text with CJK in it is drawn with OpFont, the rest with Inter (font_fallback)
    opfont = self.opfont
    assert opfont is not None  # setup_method skips without it
    for src in TOP_TEXT:
      chars = shown((ROOT / src).read_text(encoding="utf-8"))
      missing = sorted(c for c in chars if ord(c) not in opfont or
                       (self.inter is not None and ord(c) < 0x2E80 and ord(c) not in self.inter))
      assert not missing, f"{src}: {''.join(missing)}"
