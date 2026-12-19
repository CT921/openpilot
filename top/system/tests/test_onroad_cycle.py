"""TOP (F-17): an onroad cycle (a setting that needs openpilot restarted) waits while openpilot steers"""
import unittest
from types import SimpleNamespace

from openpilot.top.system.onroad_cycle import REQUEST, openpilot_steering, take_onroad_cycle_request


class FakeParams:
  def __init__(self, requested: bool):
    self.values = {REQUEST: requested}

  def get_bool(self, key, block=False):
    return bool(self.values.get(key))

  def put_bool(self, key, value, block=False):
    self.values[key] = value


class FakeSM(dict):
  def __init__(self, engaged=False, alka=False, alive=True):
    super().__init__(selfdriveState=SimpleNamespace(enabled=engaged), topControlsState=SimpleNamespace(alkaActive=alka))
    self.alive = {"selfdriveState": alive, "topControlsState": alive}


class TestOnroadCycle(unittest.TestCase):
  def test_waits_while_openpilot_steers(self):
    # ALKA steers without openpilot engaged: upstream's toggles only lock while engaged
    params = FakeParams(True)
    for sm in (FakeSM(engaged=True), FakeSM(alka=True), FakeSM(engaged=True, alka=True)):
      assert not take_onroad_cycle_request(params, sm)
      assert params.values[REQUEST], "the request waits"
    assert take_onroad_cycle_request(params, FakeSM())
    assert not params.values[REQUEST]
    assert not take_onroad_cycle_request(params, FakeSM())  # taken once

  def test_no_request(self):
    params = FakeParams(False)
    assert not take_onroad_cycle_request(params, FakeSM())
    assert not params.values[REQUEST]

  def test_messages_that_stopped_coming(self):
    # offroad selfdrived and controlsd are gone: their last messages don't hold the request forever
    assert not openpilot_steering(FakeSM(engaged=True, alka=True, alive=False))
    params = FakeParams(True)
    assert take_onroad_cycle_request(params, FakeSM(engaged=True, alka=True, alive=False))


if __name__ == "__main__":
  unittest.main()
