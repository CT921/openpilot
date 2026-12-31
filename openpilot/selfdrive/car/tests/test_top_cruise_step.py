"""TOP (F-18): where openpilot sets the cruise speed (not Toyota, whose car sets its own steps), a short press steps 1
and a long one 5 km/h, as upstream; ReverseAccChange swaps them. The 5 was 10 km/h in metric (the long press, or the
short one with ReverseAccChange on, its default)"""
from opendbc.car.structs import car
from openpilot.common.constants import CV
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.cruise import CRUISE_LONG_PRESS, IMPERIAL_INCREMENT, V_CRUISE_INITIAL, VCruiseHelper

ButtonEvent = car.CarState.ButtonEvent
ButtonType = car.CarState.ButtonEvent.Type
START_KPH = 50.


class TestCruiseStep(OpenpilotTestCase):
  def _step(self, is_metric: bool, reverse_acc: bool, long_press: bool, button=ButtonType.accelCruise, start: float = START_KPH) -> float:
    helper = VCruiseHelper(car.CarParams(pcmCruise=False))
    helper.initialize_v_cruise(car.CarState(vEgo=V_CRUISE_INITIAL * CV.KPH_TO_MS), V_CRUISE_INITIAL)
    helper.v_cruise_kph = start

    def update(events):
      CS = car.CarState(cruiseState={"available": True})
      CS.buttonEvents = events
      helper.update_v_cruise(CS, enabled=True, is_metric=is_metric, reverse_acc=reverse_acc)

    update([ButtonEvent(type=button, pressed=True)])
    for _ in range(CRUISE_LONG_PRESS if long_press else 0):  # held: the long press steps at CRUISE_LONG_PRESS frames
      update([])
    update([ButtonEvent(type=button, pressed=False)])
    return round(helper.v_cruise_kph - start, 3)

  def test_metric(self):
    for reverse_acc, short, long in ((False, 1., 5.), (True, 5., 1.)):
      assert self._step(True, reverse_acc, False) == short, reverse_acc
      assert self._step(True, reverse_acc, True) == long, reverse_acc
      assert self._step(True, reverse_acc, False, ButtonType.decelCruise) == -short, reverse_acc

  def test_imperial(self):
    # unchanged: 1 mph and 5 mph. 50 km/h isn't on a 5 mph step: the 5 mph press goes to the next one (as upstream)
    mph5 = 5 * IMPERIAL_INCREMENT
    up_to_5 = round((START_KPH // mph5 + 1) * mph5 - START_KPH, 3)
    for reverse_acc, short, long in ((False, round(IMPERIAL_INCREMENT, 3), up_to_5), (True, up_to_5, round(IMPERIAL_INCREMENT, 3))):
      assert self._step(False, reverse_acc, False) == short, reverse_acc
      assert self._step(False, reverse_acc, True) == long, reverse_acc

  def test_metric_off_a_step(self):
    # the 5 km/h press from 52 goes to the next 5 up (55) or down (50), as upstream's long press; the 1 km/h one doesn't round
    for reverse_acc, five_is_long in ((False, True), (True, False)):
      assert self._step(True, reverse_acc, five_is_long, start=52.) == 3., reverse_acc
      assert self._step(True, reverse_acc, five_is_long, ButtonType.decelCruise, start=52.) == -2., reverse_acc
      assert self._step(True, reverse_acc, not five_is_long, start=52.) == 1., reverse_acc

  def test_car_sets_the_speed(self):
    # pcmCruise (Toyota): the car sets the speed and its steps, ReverseAccChange only reaches it as a flag (opendbc)
    for reverse_acc in (False, True):
      helper = VCruiseHelper(car.CarParams(pcmCruise=True))
      for pressed in (True, False):
        CS = car.CarState(cruiseState={"available": True, "speed": 20., "speedCluster": 20.})
        CS.buttonEvents = [ButtonEvent(type=ButtonType.accelCruise, pressed=pressed)]
        helper.update_v_cruise(CS, enabled=True, is_metric=True, reverse_acc=reverse_acc)
      assert helper.v_cruise_kph == 20. * CV.MS_TO_KPH, reverse_acc
