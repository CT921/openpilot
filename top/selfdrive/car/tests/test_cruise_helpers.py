"""TOP (B-49): experimental mode toggles from the wheel only on the distance button held DISTANCE_LONG_PRESS frames"""
from openpilot.cereal import custom
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.car.cruise_helpers import DISTANCE_LONG_PRESS, CruiseHelper, EventName
from opendbc.car.structs import car


class Events:
  def __init__(self):
    self.names: list = []

  def add(self, name) -> None:
    self.names.append(name)


def car_state(pressed: bool | None = None, available: bool = True):
  events = [] if pressed is None else [{"type": "gapAdjustCruise", "pressed": pressed}]
  return car.CarState.new_message(buttonEvents=events, cruiseState={"available": available})


class BlockingParams(Params):
  """the helper's writes are asynchronous (put_bool's default): selfdrived reads the mode back a cycle later, these
  tests on the next frame, which read the old value before the write landed (CI with the real Params)"""
  def put_bool(self, key, val, block=False):
    super().put_bool(key, val, block=True)


class Selfdrive(CruiseHelper):
  """selfdrived's part: the mode read back from the param, a release clearing the switch latch"""
  def __init__(self, via_wheel: bool = True):
    CP = car.CarParams.new_message(openpilotLongitudinalControl=True)
    super().__init__(CP, custom.CarParamsTOP.new_message(experimentalModeViaWheel=via_wheel))
    self.params = BlockingParams()
    self.events = Events()
    self.personality_changes = 0

  def frame(self, pressed: bool | None = None, available: bool = True) -> None:
    CS = car_state(pressed, available)
    self.update(CS, self.events, self.params.get_bool("ExperimentalMode"))
    if pressed is False:
      if not self.experimental_mode_switched:
        self.personality_changes += 1
      self.experimental_mode_switched = False

  def press(self, frames: int) -> None:
    self.frame(True)
    for _ in range(frames - 1):
      self.frame()
    self.frame(False)
    for _ in range(5):
      self.frame()


class TestCruiseHelper(OpenpilotTestCase):
  def setup_method(self):
    self.params = Params()
    self.params.put_bool("ExperimentalMode", False, block=True)
    self.params.put_bool("sng_e2e", False, block=True)
    self.params.put_bool("SngExperimental", False, block=True)

  def toggles(self, helper: Selfdrive) -> int:
    return helper.events.names.count(EventName.experimentalModeSwitched)

  def test_short_presses_dont_toggle(self):
    # the 151st short press toggled experimental mode (presses were counted, not cleared on release)
    helper = Selfdrive()
    for _ in range(200):
      helper.press(10)
    assert self.toggles(helper) == 0 and not self.params.get_bool("ExperimentalMode")
    assert helper.personality_changes == 200

  def test_long_press_toggles_once(self):
    helper = Selfdrive()
    helper.press(DISTANCE_LONG_PRESS - 2)
    assert self.toggles(helper) == 0 and helper.personality_changes == 1
    helper.press(3 * DISTANCE_LONG_PRESS)  # held on: once
    assert self.toggles(helper) == 1 and self.params.get_bool("ExperimentalMode") and helper.personality_changes == 1
    helper.press(DISTANCE_LONG_PRESS + 5)
    assert self.toggles(helper) == 2 and not self.params.get_bool("ExperimentalMode") and helper.personality_changes == 1

  def test_long_press_with_sng_e2e(self):
    # sng_e2e turns experimental mode on at a standstill and off when it ends: elsewhere a long press toggles it
    self.params.put_bool("sng_e2e", True, block=True)
    helper = Selfdrive()
    helper.press(DISTANCE_LONG_PRESS + 5)
    assert self.toggles(helper) == 1 and self.params.get_bool("ExperimentalMode")

  def test_long_press_while_sng_experimental(self):
    # its own experimental mode on (its standstill): the long press is taken (no personality change), nothing toggled
    self.params.put_bool("sng_e2e", True, block=True)
    self.params.put_bool("SngExperimental", True, block=True)
    self.params.put_bool("ExperimentalMode", True, block=True)
    helper = Selfdrive()
    helper.press(DISTANCE_LONG_PRESS + 5)
    assert self.toggles(helper) == 0 and self.params.get_bool("ExperimentalMode") and helper.personality_changes == 0
    self.params.put_bool("SngExperimental", False, block=True)  # the standstill ended (and sng turned it off)
    self.params.put_bool("ExperimentalMode", False, block=True)
    helper.press(DISTANCE_LONG_PRESS + 5)
    assert self.toggles(helper) == 1 and self.params.get_bool("ExperimentalMode")

  def test_not_via_wheel(self):
    # CarParamsTOP.experimentalModeViaWheel was stored and never read
    helper = Selfdrive(via_wheel=False)
    helper.press(DISTANCE_LONG_PRESS + 5)
    assert self.toggles(helper) == 0 and not self.params.get_bool("ExperimentalMode") and helper.personality_changes == 1

  def test_release_while_cruise_unavailable(self):
    # the release went unseen and the count went on later, as if held: a toggle nobody asked for
    helper = Selfdrive()
    helper.frame(True)
    for _ in range(10):
      helper.frame()
    helper.frame(False, available=False)
    for _ in range(2 * DISTANCE_LONG_PRESS):
      helper.frame()
    assert self.toggles(helper) == 0 and not self.params.get_bool("ExperimentalMode")
