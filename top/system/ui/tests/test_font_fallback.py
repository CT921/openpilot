from types import SimpleNamespace
from unittest.mock import patch

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.ui.lib import application
from openpilot.system.ui.lib.application import font_fallback, gui_app


def fake_font(texture_id: int):
  return SimpleNamespace(texture=SimpleNamespace(id=texture_id))


class TestFontFallback(OpenpilotTestCase):
  """TOP: only the app's Inter fonts switch to OpFont, a RuntimeFont (road names) keeps its own glyphs"""

  def setup_method(self):
    self.inter, self.runtime, self.opfont = fake_font(1), fake_font(2), fake_font(3)
    self.patches = [patch.dict(gui_app._opfont_weight_by_texture, {1: "SemiBold"}, clear=True),
                    patch.object(gui_app, "fallback_font", return_value=self.opfont),
                    patch.object(application.multilang, "requires_font_fallback", return_value=False)]
    for p in self.patches:
      p.start()

  def teardown_method(self):
    for p in self.patches:
      p.stop()

  def test_inter_with_chinese_uses_opfont(self):
    assert font_fallback(self.inter, "忠孝東路") is self.opfont

  def test_inter_ascii_unchanged(self):
    assert font_fallback(self.inter, "Main St") is self.inter

  def test_runtime_font_unchanged(self):
    assert font_fallback(self.runtime, "忠孝東路") is self.runtime
