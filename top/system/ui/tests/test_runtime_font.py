"""TOP: road names, with the rarer hanzi of Taiwan's (碇 of 石碇, 垵), are drawn from one font (runtime_font.py)"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from fontTools.ttLib import TTFont

from openpilot.system.ui.lib import runtime_font
from openpilot.system.ui.lib.application import FONT_DIR
from openpilot.system.ui.lib.runtime_font import NameFont, RuntimeFont, SharedRuntimeFont, name_font

ROAD_FONT = "OpFont-SemiBold.otf"
HANZI = range(0x4E00, 0xA000)


def cmap(name: str) -> dict[int, str]:
  return TTFont(Path(str(FONT_DIR.joinpath(name)))).getBestCmap() or {}


def big5_hanzi() -> set[int]:
  chars = set()
  for lead in range(0xA4, 0xFA):
    for trail in (*range(0x40, 0x7F), *range(0xA1, 0xFF)):
      char = bytes([lead, trail]).decode("big5", "ignore")
      if len(char) == 1 and ord(char) in HANZI:
        chars.add(ord(char))
  return chars


class TestRoadFont(unittest.TestCase):
  """OpFont-SemiBold.otf as TOP filled it (top/system/ui/make_opfont.py): dragonpilot's own doesn't pass"""
  def test_taiwans_names(self):
    have = cmap(ROAD_FONT)
    names = "石碇 莿桐 廍子路 橫湳路 湳雅街 井垵 瓦硐 艋舺大道 瑪鋉路 茄苳路 茄萣 公舘路 鯤鯓路 南崗三路 鰲峰路 沂水街"
    assert not {c for c in names if c != " " and ord(c) not in have}
    big5 = big5_hanzi()
    assert len(big5) > 13000 and not big5 - set(have)
    assert sum(c in HANZI for c in have) > 16000

  def test_same_character_under_another_number(self):
    # 陸 as U+F9D3, in the government's data (中興陸橋), and the dot as typed in Taiwan
    have = cmap(ROAD_FONT)
    assert have[0xF9D3] == have[ord("陸")] and have[0x2027] == have[ord("・")]

  def test_same_design(self):
    # the ones added are as the others: as wide, as heavy, on the same line, and the UI's other weights' are in it
    font = TTFont(Path(str(FONT_DIR.joinpath(ROAD_FONT))))
    have, metrics = font.getBestCmap() or {}, font["hmtx"].metrics
    assert {metrics[have[ord(c)]][0] for c in "中山路國道碇莿廍湳鯤垵"} == {992}
    assert set(cmap("OpFont-Bold.otf")) <= set(have)
    assert (font["hhea"].ascent, font["hhea"].descent) == (969, -242)


class TestRuntimeFont(unittest.TestCase):
  def test_loads_the_texts_characters(self):
    loaded = []

    def load(path, size, codepoints, count):
      loaded.append((Path(path).name, codepoints))
      return SimpleNamespace(texture=SimpleNamespace(id=7))

    font = RuntimeFont()
    fallback = cast(Any, object())  # the app's font, unused: it loads
    with mock.patch.multiple(runtime_font.rl, load_font_ex=load, set_texture_filter=lambda *a: None, unload_font=lambda f: None):
      assert font.get("石碇", fallback=fallback) is not fallback
    assert [name for name, _ in loaded] == [ROAD_FONT]
    assert loaded[0][1] == sorted(set(runtime_font.ASCII) | {ord("石"), ord("碇")})

  def test_kept_between_texts(self):
    # TOP: the whole font was loaded again, on the UI thread, whenever the text changed: a road name flickering at a
    # junction every few frames. Kept with the characters of the texts before it
    loaded, unloaded = [], []

    def load(path, size, codepoints, count):
      loaded.append(set(codepoints))
      return SimpleNamespace(texture=SimpleNamespace(id=len(loaded)))

    font = RuntimeFont()
    fallback = cast(Any, object())
    with mock.patch.multiple(runtime_font.rl, load_font_ex=load, set_texture_filter=lambda *a: None, unload_font=unloaded.append):
      for _ in range(10):  # back and forth at a junction, a rare hanzi's road in between
        a, b, c = font.get("中山路", fallback), font.get("民族路", fallback), font.get("石碇", fallback)
      assert len(loaded) == 3 and len(unloaded) == 2 and a is b is c
      assert {ord(ch) for ch in "中山民族路石碇"} <= loaded[2]
      font.get("中山", fallback)  # characters it has: none loaded
      assert len(loaded) == 3
      with mock.patch.object(runtime_font, "MAX_CODEPOINTS", len(loaded[2])):
        font.get("中正路", fallback)  # past MAX_CODEPOINTS: loaded with its own only
      assert len(loaded) == 4 and loaded[3] == set(runtime_font.ASCII) | {ord(ch) for ch in "中正路"}
      font.get("民族路", fallback)  # none of the ones let go are taken for loaded
      assert len(loaded) == 5
      font._unload()
      assert len(unloaded) == 5

  def test_slow_load_logged(self):
    # how long a load takes on the device's UI thread, from its logs: one longer than a frame is logged
    clock = iter([0., 0.005, 10., 10.050, 11., 11.050, 21., 21.030])
    font = RuntimeFont()
    with mock.patch.multiple(runtime_font.rl, load_font_ex=lambda *a: SimpleNamespace(texture=SimpleNamespace(id=1)),
                             set_texture_filter=lambda *a: None, unload_font=lambda f: None), \
         mock.patch.object(runtime_font.time, "monotonic", lambda: next(clock)), mock.patch.object(runtime_font, "cloudlog") as log:
      font.get("中山路", cast(Any, None))  # 5 ms: not logged
      assert log.warning.call_count == 0
      font.get("民族路", cast(Any, None))  # 50 ms
      assert log.warning.call_count == 1 and "50 ms" in log.warning.call_args[0][0]
      font.get("中正路", cast(Any, None))  # 50 ms again, a second later: once SLOW_LOG_S at most
      assert log.warning.call_count == 1
      font.get("光復路", cast(Any, None))
      assert log.warning.call_count == 2 and "(2 past 16 ms)" in log.warning.call_args[0][0]

  def test_not_loaded(self):
    # no file, or raylib couldn't load it: the app's font
    fallback, unloaded = cast(Any, object()), []
    with tempfile.TemporaryDirectory() as d, mock.patch.object(runtime_font, "FONT_DIR", Path(d)):
      assert RuntimeFont().get("石碇", fallback) is fallback
    with mock.patch.multiple(runtime_font.rl, load_font_ex=lambda *a: SimpleNamespace(texture=SimpleNamespace(id=0)), unload_font=unloaded.append):
      font = RuntimeFont()
      assert font.get("石碇", fallback) is fallback and font.get("中山路", fallback) is fallback and not unloaded

  def test_a_font_of_its_own_for_each_name(self):
    # TOP: a new road's name loaded some 130 characters again, twice (the HUD's and the panel's): the UI's frame 14 to 23 ms late (C3)
    loaded, unloaded = [], []

    def load(path, size, codepoints, count):
      loaded.append((Path(path).name, codepoints))
      assert count == len(codepoints)
      return SimpleNamespace(texture=SimpleNamespace(id=len(loaded)))

    font, fallback = NameFont(), cast(Any, object())
    with mock.patch.multiple(runtime_font.rl, load_font_ex=load, set_texture_filter=lambda *a: None, unload_font=unloaded.append):
      first = font.get("中山北路", fallback)
      assert loaded == [(ROAD_FONT, sorted({ord(c) for c in "中山北路."}))]  # and it may be cut at the end: "中山..."
      for _ in range(10):  # back and forth at a junction, the panel's and the HUD's
        assert font.get("中山北路", fallback) is first and font.get("Main St", fallback) is not first
      assert len(loaded) == 2 and not unloaded
      assert font.get("中山北路", fallback) is first
      other = font.get("Main St", fallback)
      assert font.get("中山北路", fallback) is first
      kept = [font.get(c, fallback) for c in "一二三四五六七"]
      assert len(loaded) == 9 and font.get("中山北路", fallback) is first  # the one used longest ago went
      assert unloaded == [other] and all(font.get(c, fallback) is f for c, f in zip("一二三四五六七", kept, strict=True)) and len(loaded) == 9
      font._unload()
      assert len(unloaded) == 9
    # not loaded: the app's font, and not tried again each frame
    none = mock.Mock(return_value=SimpleNamespace(texture=SimpleNamespace(id=0)))
    with mock.patch.multiple(runtime_font.rl, load_font_ex=none, unload_font=unloaded.append):
      font = NameFont()
      assert font.get("石碇", fallback) is fallback and font.get("石碇", fallback) is fallback
      assert none.call_count == 1
      for c in "一二三四五六七八九":
        assert font.get(c, fallback) is fallback
      font._unload()
      assert len(unloaded) == 9
    assert name_font() is name_font()

  def test_shared_in_one_frame(self):
    # a list of Wi-Fi networks: raylib draws at the frame's end, a font unloaded in it would leave the names before it
    # without their texture
    loaded, unloaded = [], []

    def load(path, size, codepoints, count):
      loaded.append(set(codepoints))
      return SimpleNamespace(texture=SimpleNamespace(id=len(loaded)))

    font, fallback = SharedRuntimeFont(), cast(Any, object())
    with mock.patch.multiple(runtime_font.rl, load_font_ex=load, set_texture_filter=lambda *a: None, unload_font=unloaded.append):
      first = font.get_in(1, "陳家", fallback)
      second = font.get_in(1, "林媽媽咖啡", fallback)
      assert first is not second and not unloaded
      for frame in range(2, 5):  # the frames after: nothing more to load
        assert font.get_in(frame, "陳家", fallback) is font.get_in(frame, "林媽媽咖啡", fallback) is second
      assert len(loaded) == 2 and unloaded == [first]
      font.get_in(5, "王記", fallback)
      font.close()
      assert len(unloaded) == len(loaded) == 3


if __name__ == "__main__":
  unittest.main()
