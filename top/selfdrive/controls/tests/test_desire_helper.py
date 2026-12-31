"""TOP (B-10): nudgeless lane change waits for the driver braking or steering against it, and gives the other blinker its
own wait (and blind spot watch) when the driver switches sides. (B-12): ALKA's lane change speed where the car has ALKA,
and a blinker held from below the speed past it"""
from types import SimpleNamespace
from unittest import mock

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.common.test import OpenpilotTestCase
from opendbc.safety import ALTERNATIVE_EXPERIENCE
from openpilot.selfdrive.controls.lib import desire_helper
from openpilot.selfdrive.controls.lib.desire_helper import DesireHelper

LaneChangeState = log.LaneChangeState
LaneChangeDirection = log.LaneChangeDirection


class DesireHelperCase(OpenpilotTestCase):
  """nudgeless on, a DesireHelper on a fake clock"""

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
            right_blindspot: bool = False, v: float = 25.) -> list[int]:
    """seconds at 20 Hz at v m/s (25: above every lane change speed): the lane change state each frame"""
    states = []
    for _ in range(round(seconds / DT_MDL)):
      cs = car.CarState(vEgo=v, leftBlinker=left, rightBlinker=right, brakePressed=brake, steeringPressed=torque != 0.,
                        steeringTorque=torque, rightBlindspot=right_blindspot)
      self.dh.update(cs, True, 1.)
      states.append(self.dh.lane_change_state)
      self.t += DT_MDL
    return states

  def started_after(self, states: list[int]) -> float:
    """seconds into states the lane change started, inf if it didn't"""
    starting = [i for i, s in enumerate(states) if s == LaneChangeState.laneChangeStarting]
    return starting[0] * DT_MDL if starting else float('inf')


class TestNudgelessLaneChange(DesireHelperCase):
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


MPH = 0.44704


def alka_car(alka: bool = True, passive: bool = False):
  return SimpleNamespace(alternativeExperience=int(ALTERNATIVE_EXPERIENCE.ALKA) if alka else 0, passive=passive)


class TestLaneChangeSpeed(DesireHelperCase):
  """TOP (B-12)"""

  def test_blinker_on_while_braking(self):
    # above the speed, the brake pressed as the blinker comes on (ALKA steers on): it never started, however long the blinker was
    # on after it. Now it waits for the nudge, as one held from below the speed
    self.dh = DesireHelper(None)
    assert set(self.drive(0.5, left=True, brake=True)) == {LaneChangeState.off}
    assert set(self.drive(2., left=True)) == {LaneChangeState.preLaneChange}
    assert self.started_after(self.drive(0.2, left=True, torque=1.)) == 0.
    # the next blinker is one of its own
    self.drive(0.1)
    self.dh = DesireHelper(None)
    self.drive(0.5, left=True, brake=True)
    self.drive(0.1)
    assert 0.45 <= self.started_after(self.drive(1., left=True)) <= 0.55

  def test_alka_speed_where_the_car_has_it(self):
    # the dp_atl param was it on every car: 40 mph on one without ALKA, engaged
    Params().put_bool("dp_atl", True, block=True)
    for CP, starts in ((None, True), (alka_car(alka=False), True), (alka_car(passive=True), True), (alka_car(), False)):
      self.dh = DesireHelper(CP)
      states = self.drive(1., left=True, v=25 * MPH)
      assert (LaneChangeState.preLaneChange in states) is starts, CP
      self.drive(0.1)

  def test_blinker_held_past_the_speed(self):
    # it never started: the speed checked only as the blinker came on. Now it waits for the nudge (nudgeless on)
    for CP, below, above in ((alka_car(), 35 * MPH, 45 * MPH), (None, 15 * MPH, 25 * MPH)):
      self.dh = DesireHelper(CP)
      assert set(self.drive(1., left=True, v=below)) == {LaneChangeState.off}, CP
      states = self.drive(2., left=True, v=above)
      assert states[0] == LaneChangeState.preLaneChange and set(states) == {LaneChangeState.preLaneChange}, (CP, states[:5])
      assert self.started_after(self.drive(0.2, left=True, torque=1., v=above)) == 0., CP  # the nudge starts it
      self.drive(0.1)

  def test_blinker_held_slowing_and_speeding_up(self):
    # through a slowdown below the speed with the blinker still on: a nudge for the next one too
    self.dh = DesireHelper(None)
    self.drive(0.2, left=True)
    self.drive(1., left=True, v=10 * MPH)
    states = self.drive(2., left=True)
    assert set(states) == {LaneChangeState.preLaneChange}

  def test_blinker_on_above_the_speed_as_before(self):
    self.dh = DesireHelper(alka_car())
    assert 0.45 <= self.started_after(self.drive(1., left=True, v=45 * MPH)) <= 0.55

  def test_held_from_below_brake(self):
    # past the speed with the brake on: not until it's off, then for the nudge
    self.dh = DesireHelper(None)
    self.drive(0.5, left=True, v=10 * MPH)
    assert set(self.drive(0.5, left=True, brake=True)) == {LaneChangeState.off}
    assert set(self.drive(2., left=True)) == {LaneChangeState.preLaneChange}

