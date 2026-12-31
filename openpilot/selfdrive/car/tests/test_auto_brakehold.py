"""TOP: AleSato's automatic brakehold, panda's ALLOW_AEB (card.py) on the cars opendbc holds the brakes on"""
import unittest
from types import SimpleNamespace

from opendbc.car.structs import car
from opendbc.car.toyota.values import ToyotaFlags as F
from openpilot.cereal import custom, log
from openpilot.selfdrive.car.car_events import CarEvents
from openpilot.selfdrive.car.card import auto_brakehold_enabled
from openpilot.selfdrive.selfdrived.events import EVENTS, ET, Alert

EventName = log.OnroadEvent.EventName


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


  def test_downhill_reminder(self):
    # the hold's alert while it holds; in its place, stopped on a downhill too steep for it (opendbc carstate's
    # brakeholdSlopeBlocked), the reminder that it doesn't: the driver keeps the brakes on
    CP = car.CarParams.new_message(brand="toyota", carFingerprint="TOYOTA_COROLLA_TSS2", flags=int(F.TSS2 | F.HYBRID | F.AUTO_BRAKE_HOLD))
    events = CarEvents(CP)
    CS = car.CarState.new_message(standstill=True)
    CC = car.CarControl.new_message()
    # (True, True) never comes from opendbc (one or the other, the hold kept through the stop: its tests): if it did, the
    # brakes are held, and the reminder that they aren't would be wrong
    for governor, slope, expected in ((True, False, {EventName.automaticBrakehold}), (False, True, {EventName.automaticBrakeholdSlope}),
                                      (False, False, set()), (True, True, {EventName.automaticBrakehold})):
      CS_TOP = custom.CarStateTOP.new_message(brakeholdGovernor=governor, brakeholdSlopeBlocked=slope)
      names = set(events.update(CS, CS, CC, CS_TOP).names) & {EventName.automaticBrakehold, EventName.automaticBrakeholdSlope}
      self.assertEqual(expected, names, f"{governor=} {slope=}")

  def test_downhill_reminder_alert(self):
    # shown while stopped (disengaged too: PERMANENT), without a sound
    alert, hold = EVENTS[EventName.automaticBrakeholdSlope][ET.PERMANENT], EVENTS[EventName.automaticBrakehold][ET.PERMANENT]
    assert isinstance(alert, Alert) and isinstance(hold, Alert)
    self.assertIn("3°", alert.alert_text_2)
    self.assertEqual(log.SelfdriveState.AudibleAlert.none, alert.audible_alert)
    self.assertNotEqual(log.SelfdriveState.AudibleAlert.none, hold.audible_alert)  # the hold's own keeps its sound


if __name__ == "__main__":
  unittest.main()
