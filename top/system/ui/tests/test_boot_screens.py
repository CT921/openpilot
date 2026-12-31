"""TOP: the boot screens (spinner.py): their texts fit the comma 3/3X's screen and the comma four's, in Chinese and before
openpilot is built too"""
import os
import subprocess
import sys
import tempfile
from importlib.resources import as_file
from pathlib import Path
from unittest.mock import patch

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.ui.lib import multilang as ml
from openpilot.system.ui.lib.application import FONT_DIR, OPFONT_WEIGHTS, FontWeight, font_path

# in a process of its own: the sizes are the screen's, taken when it's imported
FITS = """
import sys
from openpilot.system.ui.lib.multilang import multilang
multilang.show_language(sys.argv[1])
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.text_measure import measure_text_cached
gui_app.init_window("test")
from openpilot.system.ui import spinner as s
shown = s.Spinner()
for text in (*s.LAUNCH_TEXTS, "registering device", "registering device - serial: 1a2b3c4d, IMEI: 123456789012345",
             "registering device - serial: 1a2b3c4d, waiting for the modem"):
  shown.set_text(text)
  lines = shown._wrapped_lines
  height = s.TEXTURE_SIZE + s.WRAPPED_SPACING + len(lines) * s.LINE_HEIGHT
  width = max(measure_text_cached(gui_app.font(), line, s.FONT_SIZE).x for line in lines)
  assert height <= gui_app.height and width <= gui_app.width - s.MARGIN_H, (text, lines, width, height)
print("fits", gui_app.width)
"""


class TestBootScreens(OpenpilotTestCase):
  def test_texts_fit(self):
    for big, width in (("1", 2160), ("0", 536)):
      for language in ("en", "zh-CHT", "zh-CHS"):
        proc = subprocess.run([sys.executable, "-c", FITS, language], cwd=BASEDIR, capture_output=True, text=True, timeout=120,
                              env={**os.environ, "BIG": big})
        assert proc.returncode == 0 and f"fits {width}" in proc.stdout, (big, language, proc.stderr[-2000:])

  def test_fonts_not_downloaded_yet(self):
    # with only some of them there, raylib's stb_truetype asserted on the LFS pointers now and then: no boot or error screen
    with tempfile.TemporaryDirectory() as tmp:
      fonts = Path(tmp)
      (fonts / "Inter-Bold.ttf").write_text("version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 344152\n")
      (fonts / "Inter-Medium.ttf").write_bytes(bytes(4096))
      assert font_path(fonts, "Inter-Bold.ttf") == fonts / "OpFont-Bold.otf"
      assert font_path(fonts, "Inter-Medium.ttf") == fonts / "Inter-Medium.ttf"
      assert font_path(fonts, "unifont.otf") == fonts / "OpFont-Regular.otf"  # not there at all
    for name in {weight.value for weight in FontWeight}:
      with as_file(FONT_DIR) as fonts:
        assert (fonts / f"OpFont-{OPFONT_WEIGHTS.get(name, 'Regular')}.otf").stat().st_size > 100_000, name

  def test_language_before_the_build(self):
    # Params isn't there yet: the param's file
    with tempfile.TemporaryDirectory() as tmp:
      setting = Path(tmp) / "LanguageSetting"
      with patch.object(ml, "LANGUAGE_PARAM_FILE", str(setting)), patch.object(ml.multilang, "_params", None):
        assert ml.multilang.saved_language() == "en"
        for written, language in (("zh-CHT", "zh-CHT"), ("main_zh-CHS\n", "zh-CHS"), ("", "en"), ("klingon", "en")):
          setting.write_text(written)
          assert ml.multilang.saved_language() == language, written
        setting.write_bytes(b"\xff\xfe")
        assert ml.multilang.saved_language() == "en"
