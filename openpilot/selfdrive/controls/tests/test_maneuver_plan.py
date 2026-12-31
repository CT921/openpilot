"""TOP: the lateral maneuver tool's plan steers only while the tool sends it, and nothing's added to it"""
from collections import defaultdict
from typing import Any
from unittest import mock

import openpilot.cereal.messaging as messaging
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls import controlsd
from openpilot.selfdrive.controls.controlsd import maneuver_plan_active
from openpilot.selfdrive.controls.tests.test_lane_centering import OFF_CENTRE, V, model
from opendbc.car.car_helpers import interfaces
from opendbc.car.toyota.values import CAR as TOYOTA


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


class Messages(dict):
  """controlsd's SubMaster: every service there with its defaults, valid and alive"""
  def __init__(self, services, **kwargs):
    super().__init__({s: getattr(messaging.new_message(s, 0) if s == 'onroadEvents' else messaging.new_message(s), s) for s in services})
    self.valid, self.alive = dict.fromkeys(services, True), dict.fromkeys(services, True)
    self.updated, self.logMonoTime = dict.fromkeys(services, True), defaultdict(int)
    self.valid['lateralManeuverPlan'] = False

  def all_checks(self, services=None):
    return True


def centring_controls(enabled: bool) -> controlsd.Controls:
  """controlsd engaged at V with the model's plan off the lane's centre"""
  params = Params()
  CP = interfaces[TOYOTA.TOYOTA_RAV4].get_non_essential_params(TOYOTA.TOYOTA_RAV4)
  params.put("CarParams", CP.to_bytes(), block=True)
  params.put_bool("LaneCentering", enabled, block=True)
  with mock.patch.object(controlsd.messaging, "SubMaster", Messages), mock.patch.object(controlsd.messaging, "PubMaster"):
    controls = controlsd.Controls()
  sm: Any = controls.sm
  sm['carState'].vEgo = V
  sm['selfdriveState'].enabled = sm['selfdriveState'].active = True
  sm['vehicleParameters'].stiffnessFactor, sm['vehicleParameters'].steerRatio = 1., CP.steerRatio
  sm['modelV2'] = model(**OFF_CENTRE)
  return controls


class TestLaneCenteringOff(OpenpilotTestCase):
  def test_not_worked_out(self):
    # it was, for topControlsState's fields, with nothing of it steered
    controls = centring_controls(False)
    with mock.patch.object(controls.lane_centering, "update", side_effect=AssertionError):
      for _ in range(400):
        CC, _ = controls.state_control()
    assert CC.latActive and controls.desired_curvature == 0.0  # the model's: straight on
    assert controls.lane_centering.curvature == controls.lane_centering.offset == controls.lane_centering.weight == 0.0


class TestManeuverSteering(OpenpilotTestCase):
  def test_nothing_on_top_of_it(self):
    # the tool measures the car's answer to its plan, which goes on from the desired curvature it started at, lane centering's
    # correction in it. The correction faded over a second on top of that
    controls = centring_controls(True)
    sm: Any = controls.sm

    def drive(frames: int) -> float:
      for n in range(frames):
        sm.updated['modelV2'] = n % 5 == 0
        CC, _ = controls.state_control()
      assert CC.latActive
      return controls.desired_curvature
    before = drive(400)
    assert before * V ** 2 > 0.1  # m/s^2: the model's plan is straight on, this is lane centering's

    # the maneuver starts: its plan, nothing more, from its first frame on
    baseline = sm['lateralManeuverPlan'].desiredCurvature = before
    sm.valid['lateralManeuverPlan'] = True
    for _ in range(150):
      assert abs(drive(1) - baseline) < 1e-9 and controls.lane_centering.curvature == 0.
    # over: lane centering comes back as slowly as ever
    sm.valid['lateralManeuverPlan'] = False
    assert controls.lane_centering.curvature == 0. and 0. <= drive(5) < baseline and drive(400) * V ** 2 > 0.1
