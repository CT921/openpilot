"""TOP: the Toyota drive mode button sets the acceleration personality on Toyotas only"""
import time
from types import SimpleNamespace

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.controls.lib.accel_personality.accel_controller import AccelController, AccelPersonality


class TestToyotaDriveMode(OpenpilotTestCase):
  def setup_method(self):
    # params writes are asynchronous unless blocking: on disk before the controller reads them
    self.params = Params()
    self.params.put_bool("ToyotaDriveMode", True, block=True)
    self.params.put("AccelPersonality", int(AccelPersonality.eco), block=True)

  def saved_personality(self, expected: int, timeout: float = 2.) -> int:
    # the controller's own write is asynchronous
    deadline = time.monotonic() + timeout
    while (value := self.params.get("AccelPersonality")) != expected and time.monotonic() < deadline:
      time.sleep(0.01)
    return value

  def test_toyota_follows_the_button(self):
    controller = AccelController("toyota")
    controller.update(SimpleNamespace(accelProfile=int(AccelPersonality.sport)))
    assert controller.personality == AccelPersonality.sport
    assert self.saved_personality(int(AccelPersonality.sport)) == int(AccelPersonality.sport)

  def test_other_brands_keep_their_personality(self):
    # carStateTOP.accelProfile stays at its default, 0 (sport), where no carstate fills it
    controller = AccelController("honda")
    for _ in range(25):
      controller.update(SimpleNamespace(accelProfile=0))
    assert controller.personality == AccelPersonality.eco
    assert self.saved_personality(int(AccelPersonality.sport), timeout=0.3) == int(AccelPersonality.eco)  # nothing saved

  def test_toggle_off(self):
    self.params.put_bool("ToyotaDriveMode", False, block=True)
    controller = AccelController("toyota")
    for _ in range(25):
      controller.update(SimpleNamespace(accelProfile=int(AccelPersonality.sport)))
    assert controller.personality == AccelPersonality.eco

  def test_values_that_are_no_personality(self):
    # TOP (B-17): accelProfile is a UInt8: 4..255 were used (max and min from different curves) and saved, and the
    # param's personality was never read again over it
    controller = AccelController("toyota")
    for value in (4, 7, 255):
      for _ in range(25):
        controller.update(SimpleNamespace(accelProfile=value))
      assert controller.personality == AccelPersonality.eco, value  # the param's
    assert self.saved_personality(4, timeout=0.3) == int(AccelPersonality.eco)  # nothing saved
    controller.update(SimpleNamespace(accelProfile=int(AccelPersonality.sport)))  # a real one still goes through
    assert controller.personality == AccelPersonality.sport

  def test_param_that_is_no_personality(self):
    self.params.put("AccelPersonality", 9, block=True)
    controller = AccelController("honda")
    for _ in range(25):
      controller.update()
    assert controller.personality == AccelPersonality.stock

