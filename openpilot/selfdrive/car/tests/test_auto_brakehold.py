"""TOP: AleSato's automatic brakehold, panda's ALLOW_AEB (card.py) on the cars opendbc holds the brakes on"""
import unittest
from types import SimpleNamespace

from opendbc.car.toyota.values import ToyotaFlags as F
from openpilot.selfdrive.car.card import auto_brakehold_enabled


class FakeParams:
  def __init__(self, on: bool):
    self.on = on

  def get_bool(self, key, block=False):
    assert key == "AleSato_AutomaticBrakeHold"
    return self.on


def cp(flags: int, brand: str = "toyota"):
  return SimpleNamespace(brand=brand, flags=int(flags))


class TestAutoBrakehold(unittest.TestCase):
  def test_tss2_hybrids(self):
    assert auto_brakehold_enabled(FakeParams(True), cp(F.TSS2 | F.HYBRID))
    assert not auto_brakehold_enabled(FakeParams(False), cp(F.TSS2 | F.HYBRID))

  def test_not_other_cars(self):
    # a non-hybrid: panda would block the camera's AEB while stopped and carcontroller sends nothing in its place
    for flags in (F.TSS2, F.HYBRID, F.TSS2 | F.HYBRID | F.RADAR_ACC, F.TSS2 | F.HYBRID | F.SECOC):
      assert not auto_brakehold_enabled(FakeParams(True), cp(flags)), flags
    # flags are per brand: another brand's bits mean something else
    assert not auto_brakehold_enabled(FakeParams(True), cp(F.TSS2 | F.HYBRID, brand="honda"))


if __name__ == "__main__":
  unittest.main()
