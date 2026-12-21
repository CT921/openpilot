"""TOP (B-55): dp_atl's engage and disengage sounds (Toyota TSS2 / SDSU) once per change of ATL on (ACC available, on
openpilot longitudinal), and LateralAllowed written only as it changes: on stock ACC it went the disengage way every frame"""
import unittest
from unittest import mock

from opendbc.car.structs import car
from opendbc.car.toyota.values import ToyotaFlags as F
from opendbc.safety import ALTERNATIVE_EXPERIENCE
from openpilot.cereal import log
from openpilot.selfdrive.car import car_events
from openpilot.selfdrive.car.car_events import CarEvents

EventName = log.OnroadEvent.EventName
ATL = (EventName.atlEngageSound, EventName.atlDisengageSound)


class FakeParams:
  writes: list[tuple[str, bool]] = []

  def get_bool(self, key, block=False):
    return False  # toyota_stock_long off

  def put_bool(self, key, value, block=False):
    FakeParams.writes.append((key, value))


class TestATLSounds(unittest.TestCase):
  def _drive(self, available: list[bool], op_long: bool = True, alka: bool = True, passive: bool = False,
             flags: int = F.TSS2):
    """CarEvents frame by frame, ACC available as given: the ATL events each frame, and the LateralAllowed writes"""
    FakeParams.writes = []
    CP = car.CarParams.new_message(brand="toyota", carFingerprint="TOYOTA_COROLLA_TSS2", flags=int(flags),
                                   openpilotLongitudinalControl=op_long, passive=passive,
                                   alternativeExperience=int(ALTERNATIVE_EXPERIENCE.ALKA) if alka else 0)
    with mock.patch.object(car_events, "Params", FakeParams):
      events = CarEvents(CP)
      CC = car.CarControl.new_message()
      out = []
      for a in available:
        CS = car.CarState.new_message(cruiseState={"available": a}, vEgo=20.)
        names = events.update(CS, CS, CC).names
        out.append([n for n in names if n in ATL])
    return out, FakeParams.writes

  def test_matrix(self):
    on, off = [EventName.atlEngageSound], [EventName.atlDisengageSound]
    cases = {
      # available frame by frame: (events each frame, LateralAllowed writes) on openpilot longitudinal
      "on at boot": ([True] * 5, [[]] * 5, [True]),
      "off at boot": ([False] * 5, [[]] * 5, [False]),
      "comes on": ([False, False, True, True, True], [[], [], on, [], []], [False, True]),
      "goes off": ([True, True, False, False], [[], [], off, []], [True, False]),
      "on, off, on": ([False, True, False, True], [[], on, off, on], [False, True, False, True]),
    }
    for name, (available, expected, writes) in cases.items():
      out, w = self._drive(available)
      assert out == expected, (name, out)
      assert w == [("LateralAllowed", v) for v in writes], (name, w)

  def test_stock_acc(self):
    # on stock ACC, available: the disengage sound and a LateralAllowed write on every frame
    for available in ([True] * 50, [False, True, True, False, True] * 10):
      out, w = self._drive(available, op_long=False)
      assert not any(out), out
      assert w == [("LateralAllowed", False)], w

  def test_not_where_alka_isnt(self):
    for case, (out, w) in (("no ALKA", self._drive([False, True, False], alka=False)),
                           ("passive", self._drive([False, True, False], passive=True)),
                           ("not TSS2 or SDSU", self._drive([False, True, False], flags=F.HYBRID))):
      assert not any(out) and w == [], case

  def test_sdsu(self):
    out, _ = self._drive([False, True, False], flags=F.SMART_DSU)
    assert out == [[], [EventName.atlEngageSound], [EventName.atlDisengageSound]]


if __name__ == "__main__":
  unittest.main()
