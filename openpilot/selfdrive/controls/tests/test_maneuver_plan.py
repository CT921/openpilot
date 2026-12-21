"""TOP: the lateral maneuver tool's plan steers only while the tool sends it"""
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.controlsd import maneuver_plan_active


class FakeSM:
  def __init__(self, valid, alive):
    self.valid = {'lateralManeuverPlan': valid}
    self.alive = {'lateralManeuverPlan': alive}


class TestManeuverPlan(OpenpilotTestCase):
  def test_sending(self):
    assert maneuver_plan_active(FakeSM(True, True))

  def test_stopped_tool(self):
    # its last message stays valid after it stops: not alive, the model steers again
    assert not maneuver_plan_active(FakeSM(True, False))

  def test_never_sent_or_invalid(self):
    assert not maneuver_plan_active(FakeSM(False, False))
    assert not maneuver_plan_active(FakeSM(False, True))
