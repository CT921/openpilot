"""TOP: hardware.h keeps the comma three (tici) in get_device_type()'s map.

Upstream dropped it (3b4077d31b). A merge that loses the line again builds an openpilot whose C++ processes abort on a
comma three, and a generic installer (tools/release/make_installer.py) that does the same, as installer.comma.ai's does.
"""
import os
import re
import unittest

from openpilot.common.basedir import BASEDIR

HARDWARE_H = os.path.join(BASEDIR, "openpilot", "common", "hardware", "comma", "hardware.h")
LOST = 'hardware.h lost the comma three\'s {"tici", TICI} line with a merge: put it back (see the TOP comment above it)'
ENTRY_RE = re.compile(r'\{\s*"(\w+)"\s*,\s*cereal::InitData::DeviceType::(\w+)\s*\}')


def parse_device_map(src: str) -> dict[str, str]:
  m = re.search(r"get_device_type\(\)\s*\{.*?device_map\s*=\s*\{(.*?)\};", src, re.S)
  assert m is not None, "get_device_type()'s device_map isn't in hardware.h any more"
  code = re.sub(r"/\*.*?\*/", "", re.sub(r"//[^\n]*", "", m.group(1)), flags=re.S)  # a commented-out line doesn't count
  return dict(ENTRY_RE.findall(code))


def device_map() -> dict[str, str]:
  with open(HARDWARE_H) as f:
    return parse_device_map(f.read())


class TestDeviceMap(unittest.TestCase):
  def test_comma_three_is_known(self):
    self.assertEqual(device_map().get("tici"), "TICI", LOST)

  def test_3x_and_four_are_known(self):
    entries = device_map()
    self.assertEqual(entries.get("tizi"), "TIZI")
    self.assertEqual(entries.get("mici"), "MICI")

  def test_commented_out_line_is_caught(self):
    # the check reads code, not comments: "// {"tici", ...}" is the line lost
    sample = """
static cereal::InitData::DeviceType get_device_type() {
  static const std::map<std::string, cereal::InitData::DeviceType> device_map = {
    // {"tici", cereal::InitData::DeviceType::TICI},
    /* {"mici", cereal::InitData::DeviceType::MICI}, */
    {"tizi", cereal::InitData::DeviceType::TIZI},  // {"tici", ...} in a trailing comment
  };
"""
    self.assertEqual(parse_device_map(sample), {"tizi": "TIZI"})


if __name__ == "__main__":
  unittest.main()
