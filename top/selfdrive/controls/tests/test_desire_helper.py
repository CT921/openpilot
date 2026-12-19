"""TOP (B-10): nudgeless lane change waits for the driver braking or steering against it, and gives the other blinker its
own wait (and blind spot watch) when the driver switches sides"""
from unittest import mock

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib import desire_helper
from openpilot.selfdrive.controls.lib.desire_helper import DesireHelper

LaneChangeState = log.LaneChangeState
LaneChangeDirection = log.LaneChangeDirection


class TestNudgelessLaneChange(OpenpilotTestCase):
  def setUp(self):
    params = Params()
    params.put_bool("NudgelessLaneChange", True, block=True)
    params.put_bool("dp_atl", False, block=True)
    self.t = 0.
    patcher = mock.patch.object(desire_helper.time, "monotonic", side_effect=lambda: self.t)
    patcher.start()
    self.addCleanup(patcher.stop)
    self.dh = DesireHelper()

  def drive(self, seconds: float, left: bool = False, right: bool = False, brake: bool = False, torque: float = 0.,
            right_blindspot: bool = False) -> list[int]:
    """seconds at 20 Hz at 25 m/s: the lane change state each frame"""
    states = []
    for _ in range(round(seconds / DT_MDL)):
      cs = car.CarState(vEgo=25., leftBlinker=left, rightBlinker=right, brakePressed=brake, steeringPressed=torque != 0.,
                        steeringTorque=torque, rightBlindspot=right_blindspot)
      self.dh.update(cs, True, 1.)
      states.append(self.dh.lane_change_state)
      self.t += DT_MDL
    return states

  def started_after(self, states: list[int]) -> float:
    """seconds into states the lane change started, inf if it didn't"""
    starting = [i for i, s in enumerate(states) if s == LaneChangeState.laneChangeStarting]
    return starting[0] * DT_MDL if starting else float('inf')

  def test_starts_on_its_own(self):
    states = self.drive(1., left=True)
    assert 0.45 <= self.started_after(states) <= 0.55
    assert self.dh.lane_change_direction == LaneChangeDirection.left

  def test_brake_holds_it_back(self):
    # it went at 0.5 s with the brake on: the brake was checked only before preLaneChange
    self.drive(0.2, left=True)
    assert LaneChangeState.laneChangeStarting not in self.drive(2., left=True, brake=True)
    assert 0.45 <= self.started_after(self.drive(1., left=True)) <= 0.55  # its own wait after the brake

  def test_steering_against_holds_it_back(self):
    # the desire went against the driver steering the other way
    self.drive(0.2, left=True)
    assert LaneChangeState.laneChangeStarting not in self.drive(2., left=True, torque=-1.)
    assert 0.45 <= self.started_after(self.drive(1., left=True)) <= 0.55

  def test_steering_toward_it_starts_it(self):
    # the nudge, as upstream: at once
    self.drive(0.1, left=True)
    assert self.started_after(self.drive(0.2, left=True, torque=1.)) == 0.

  def test_other_side_waits_its_own_time(self):
    # 0.45 s of the left blinker, then the right one with no frame without one: it went right 0.05 s later
    self.drive(0.45, left=True)
    states = self.drive(1., right=True)
    assert 0.45 <= self.started_after(states) <= 0.55
    assert self.dh.lane_change_direction == LaneChangeDirection.right

  def test_other_side_blind_spot_watched(self):
    # the right blind spot only seen after the switch holds it back as long as it's there, and the wait starts after it
    self.drive(0.45, left=True)
    assert LaneChangeState.laneChangeStarting not in self.drive(0.3, right=True, right_blindspot=True)
    assert 0.45 <= self.started_after(self.drive(1., right=True)) <= 0.55
