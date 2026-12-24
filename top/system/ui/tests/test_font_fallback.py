from types import SimpleNamespace
from unittest.mock import patch

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.ui.lib import application
from openpilot.system.ui.lib.application import font_fallback, gui_app


def fake_font(texture_id: int):
  return SimpleNamespace(texture=SimpleNamespace(id=texture_id))


class TestFontFallback(OpenpilotTestCase):
  """TOP: only the app's Inter fonts switch to OpFont, a RuntimeFont (road names) keeps its own glyphs. A text with letters
  OpFont's atlas lacks (a Wi-Fi network's name) goes to the runtime font"""

  def setup_method(self):
    self.inter, self.runtime, self.opfont, self.shared = fake_font(1), fake_font(2), fake_font(3), fake_font(4)
    application.lacks_letters.cache_clear()
    self.patches = [patch.dict(gui_app._opfont_weight_by_texture, {1: "SemiBold"}, clear=True),
                    patch.object(gui_app, "fallback_font", return_value=self.opfont),
                    patch.object(gui_app, "runtime_font", return_value=self.shared),
                    patch.object(application, "fallback_chars", return_value=frozenset("忠孝東路 的")),
                    patch.object(application.multilang, "requires_font_fallback", return_value=False)]
    for p in self.patches:
      p.start()

  def teardown_method(self):
    for p in self.patches:
      p.stop()
    application.lacks_letters.cache_clear()

  def test_inter_with_chinese_uses_opfont(self):
    assert font_fallback(self.inter, "忠孝東路") is self.opfont

  def test_inter_ascii_unchanged(self):
    assert font_fallback(self.inter, "Main St") is self.inter

  def test_runtime_font_unchanged(self):
    assert font_fallback(self.runtime, "忠孝東路") is self.runtime
    assert font_fallback(self.runtime, "陳家的 Wi-Fi") is self.runtime

  def test_letters_the_atlas_lacks(self):
    # Wi-Fi networks' names came out as "?": the atlas has the characters of the UI's own texts
    assert font_fallback(self.inter, "陳家的 Wi-Fi") is self.shared
    with patch.object(application.multilang, "requires_font_fallback", return_value=True):
      assert font_fallback(self.inter, "陳家的 Wi-Fi") is self.shared
      assert font_fallback(self.inter, "Café") is self.shared  # é isn't in it either
      assert font_fallback(self.inter, "東路的 \ue000\ue000 ★") is self.opfont  # emoji's placeholders, symbols
      assert font_fallback(self.inter, "Main St") is font_fallback(self.inter) is self.opfont
    assert font_fallback(self.inter, "Café") is self.inter  # Inter has it


class TestAtlas(OpenpilotTestCase):
  def test_has_the_uis_own_texts(self):
    # so that only texts known at runtime take the runtime font
    for language in application.FONT_FALLBACK_LANGUAGES:
      po = application.TRANSLATIONS_DIR.joinpath(f"app_{language}.po").read_text(encoding="utf-8")
      assert not application.lacks_letters(language, po), language
    assert application.lacks_letters("zh-CHT", "陳媽媽咖啡廳")
