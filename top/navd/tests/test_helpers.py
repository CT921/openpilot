"""TOP: a stored position is read back, or None when it's missing or malformed (mapd_manager used to crash on it)"""
from typing import cast

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.navd.helpers import Coordinate, coordinate_from_param


class FakeParams:
  def __init__(self, value):
    self.value = value

  def get(self, key, block=False, return_default=False):
    return self.value


def fake_params(value) -> Params:
  return cast(Params, FakeParams(value))


class TestCoordinateFromParam(OpenpilotTestCase):
  def test_valid(self):
    for value in ('{"latitude": 25.03, "longitude": 121.56}', b'{"latitude": 25.03, "longitude": 121.56}',
                  {"latitude": 25.03, "longitude": 121.56}):
      assert coordinate_from_param("LastGPSPositionLLK", fake_params(value)) == Coordinate(25.03, 121.56), value

  def test_malformed(self):
    for value in (None, "", "{", "[1, 2]", "7", '{"latitude": 1}', '{"latitude": "x", "longitude": 2}',
                  '{"latitude": 200, "longitude": 2}', '{"latitude": NaN, "longitude": 2}', {"latitude": None, "longitude": 1},
                  '{"latitude": 1' + "0" * 400 + ', "longitude": 2}'):  # TOP (B-33): an int too big for a float
      assert coordinate_from_param("LastGPSPositionLLK", fake_params(value)) is None, value
