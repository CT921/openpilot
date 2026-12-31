"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import time
from types import SimpleNamespace
from typing import Any
from unittest import mock

from openpilot.cereal import custom

from opendbc.car.car_helpers import interfaces
from opendbc.car.structs import car
from opendbc.car.toyota.values import CAR as TOYOTA
from openpilot.common.constants import CV
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET, VCruiseHelper
from openpilot.top.selfdrive.controls.lib.speed_limit.common import Mode
from openpilot.top.selfdrive.controls.lib.speed_limit import PCM_LONG_CONFIRM_SET_SPEED
from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_assist import SpeedLimitAssist, \
  PRE_ACTIVE_GUARD_PERIOD, ACTIVE_STATES, CRUISE_BUTTON_CONFIRM_HOLD
from openpilot.top.selfdrive.selfdrived.button_state_tracker import ButtonStateTracker
from openpilot.selfdrive.selfdrived.events import Events, EventName, speed_limit_pre_active_alert
from openpilot.common.test import OpenpilotTestCase

ButtonEvent = car.CarState.ButtonEvent
ButtonType = car.CarState.ButtonEvent.Type

SpeedLimitAssistState = custom.LongitudinalPlanTOP.SpeedLimit.AssistState

ALL_STATES = tuple(SpeedLimitAssistState.schema.enumerants.values())

SPEED_LIMITS = {
  'residential': 25 * CV.MPH_TO_MS,  # 25 mph
  'city': 35 * CV.MPH_TO_MS,         # 35 mph
  'highway': 65 * CV.MPH_TO_MS,      # 65 mph
  'freeway': 80 * CV.MPH_TO_MS,      # 80 mph
}


class TestSpeedLimitAssist(OpenpilotTestCase):

  def setup_method(self):
    self.params = Params()
    self.reset_custom_params()
    self.events = Events()
    CI = self._setup_platform(TOYOTA.TOYOTA_RAV4_TSS2)
    self.sla = SpeedLimitAssist(CI.CP)
    self.sla.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)
    self.pcm_long_max_set_speed = PCM_LONG_CONFIRM_SET_SPEED[self.sla.is_metric]
    self.speed_conv = CV.MS_TO_KPH if self.sla.is_metric else CV.MS_TO_MPH

  def teardown_method(self):
    self.reset_state()

  def _setup_platform(self, car_name):
    CarInterface = interfaces[car_name]
    CP = CarInterface.get_non_essential_params(car_name)
    CI = CarInterface(CP)
    return CI

  def reset_custom_params(self):
    self.params.put("SpeedLimitMode", int(Mode.assist), block=True)
    self.params.put_bool("IsMetric", False, block=True)
    self.params.put("SpeedLimitOffsetType", 0, block=True)
    self.params.put("SpeedLimitValueOffset", 0, block=True)

  def reset_state(self):
    self.sla.state = SpeedLimitAssistState.disabled
    self.sla.frame = -1
    self.sla._speed_limit = 0.
    self.sla.speed_limit_prev = 0.
    self.sla._distance = 0.
    self.events.clear()

  def initialize_active_state(self, initialize_v_cruise):
    self.sla.state = SpeedLimitAssistState.active
    self.sla.v_cruise_cluster = initialize_v_cruise
    self.sla.v_cruise_cluster_prev = initialize_v_cruise
    self.sla.prev_v_cruise_cluster_conv = round(initialize_v_cruise * self.speed_conv)

  def test_initial_state(self):
    assert self.sla.state == SpeedLimitAssistState.disabled
    assert not self.sla.is_enabled
    assert not self.sla.is_active
    assert V_CRUISE_UNSET == self.sla.get_v_target_from_control()

  def test_disabled(self):
    self.params.put("SpeedLimitMode", int(Mode.off), block=True)
    for _ in range(int(10. / DT_MDL)):
      self.sla.update(True, False, SPEED_LIMITS['city'], 0, SPEED_LIMITS['highway'], SPEED_LIMITS['city'], SPEED_LIMITS['city'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.disabled

  def test_transition_disabled_to_preactive(self):
    for _ in range(int(3. / DT_MDL)):
      self.sla.update(True, False, SPEED_LIMITS['city'], 0, SPEED_LIMITS['highway'], SPEED_LIMITS['city'], SPEED_LIMITS['city'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.preActive
    assert self.sla.is_enabled and not self.sla.is_active
    # TOP (H5): no target before the driver confirms, the car doesn't slow down to the limit yet
    assert self.sla.pcm_op_long
    assert self.sla.get_v_target_from_control() == V_CRUISE_UNSET

  def test_transition_disabled_to_pending_no_speed_limit_not_max_initial_set_speed(self):
    for _ in range(int(3. / DT_MDL)):
      self.sla.update(True, False, SPEED_LIMITS['highway'], 0, SPEED_LIMITS['city'], 0, 0, False, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.pending
    assert self.sla.is_enabled and not self.sla.is_active

  def test_preactive_to_active_with_max_speed_confirmation(self):
    self.sla.state = SpeedLimitAssistState.preActive
    self.sla.update(True, False, SPEED_LIMITS['city'], 0, self.pcm_long_max_set_speed, SPEED_LIMITS['highway'],
                    SPEED_LIMITS['highway'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.active
    assert self.sla.is_enabled and self.sla.is_active
    assert self.sla.output_v_target == SPEED_LIMITS['highway']
    assert self.sla.get_v_target_from_control() == SPEED_LIMITS['highway']  # confirmed: now the target

  def test_preactive_timeout_to_inactive(self):
    self.sla.state = SpeedLimitAssistState.preActive
    self.sla.update(True, False, SPEED_LIMITS['city'], 0, SPEED_LIMITS['highway'], SPEED_LIMITS['city'], SPEED_LIMITS['city'], True, 0, self.events)

    for _ in range(int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)):
      self.sla.update(True, False, SPEED_LIMITS['city'], 0, SPEED_LIMITS['highway'], SPEED_LIMITS['city'], SPEED_LIMITS['city'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.inactive

  def test_preactive_to_pending_no_speed_limit(self):
    self.sla.state = SpeedLimitAssistState.preActive
    self.sla.update(True, False, SPEED_LIMITS['highway'], 0, self.pcm_long_max_set_speed, 0, 0, False, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.pending
    assert self.sla.is_enabled and not self.sla.is_active

  def test_pending_to_active_when_speed_limit_available(self):
    self.sla.state = SpeedLimitAssistState.pending
    self.sla.v_cruise_cluster_prev = self.pcm_long_max_set_speed
    self.sla.prev_v_cruise_cluster_conv = round(self.pcm_long_max_set_speed * self.speed_conv)

    self.sla.update(True, False, SPEED_LIMITS['highway'], 0, self.pcm_long_max_set_speed,
                    SPEED_LIMITS['highway'], SPEED_LIMITS['highway'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.active

  def test_pending_to_adapting_when_below_speed_limit(self):
    self.sla.state = SpeedLimitAssistState.pending
    self.sla.v_cruise_cluster_prev = self.pcm_long_max_set_speed
    self.sla.prev_v_cruise_cluster_conv = round(self.pcm_long_max_set_speed * self.speed_conv)

    self.sla.update(True, False, SPEED_LIMITS['highway'] + 5, 0, self.pcm_long_max_set_speed,
                    SPEED_LIMITS['highway'], SPEED_LIMITS['highway'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.adapting
    assert self.sla.is_enabled and self.sla.is_active

  def test_active_to_adapting_transition(self):
    self.initialize_active_state(self.pcm_long_max_set_speed)

    self.sla.update(True, False, SPEED_LIMITS['highway'] + 2, 0, self.pcm_long_max_set_speed, SPEED_LIMITS['highway'],
                    SPEED_LIMITS['highway'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.adapting

  def test_adapting_to_active_transition(self):
    self.sla.state = SpeedLimitAssistState.adapting
    self.sla.v_cruise_cluster_prev = self.pcm_long_max_set_speed
    self.sla.prev_v_cruise_cluster_conv = round(self.pcm_long_max_set_speed * self.speed_conv)

    self.sla.update(True, False, SPEED_LIMITS['city'], 0, self.pcm_long_max_set_speed, SPEED_LIMITS['highway'],
                    SPEED_LIMITS['highway'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.active

  def test_manual_cruise_change_detection(self):
    self.sla.state = SpeedLimitAssistState.active
    expected_cruise = SPEED_LIMITS['highway']
    self.sla.v_cruise_cluster_prev = expected_cruise

    different_cruise = SPEED_LIMITS['highway'] - 5
    self.sla.update(True, False, SPEED_LIMITS['city'], 0, different_cruise, SPEED_LIMITS['city'], SPEED_LIMITS['city'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.inactive

  # TODO-TOP: test lower CST cases
  def test_rapid_speed_limit_changes(self):
    self.initialize_active_state(self.pcm_long_max_set_speed)
    speed_limits = [SPEED_LIMITS['highway'], SPEED_LIMITS['freeway']]

    for _, speed_limit in enumerate(speed_limits):
      self.sla.update(True, False, speed_limit, 0, self.pcm_long_max_set_speed, speed_limit, speed_limit, True, 0, self.events)
    assert self.sla.state in ACTIVE_STATES

  def test_invalid_speed_limits_handling(self):
    self.initialize_active_state(self.pcm_long_max_set_speed)

    invalid_limits = [-10, 0, 200 * CV.MPH_TO_MS]

    for invalid_limit in invalid_limits:
      self.sla.update(True, False, SPEED_LIMITS['city'], 0, self.pcm_long_max_set_speed, invalid_limit, SPEED_LIMITS['city'], True, 0, self.events)
      assert isinstance(self.sla.output_v_target, (int, float))
      assert self.sla.output_v_target == V_CRUISE_UNSET or self.sla.output_v_target > 0

  def test_stale_data_handling(self):
    self.initialize_active_state(self.pcm_long_max_set_speed)
    old_speed_limit = SPEED_LIMITS['city']

    self.sla.update(True, False, SPEED_LIMITS['city'], 0, self.pcm_long_max_set_speed, 0, old_speed_limit, True, 0, self.events)
    assert self.sla.state in ACTIVE_STATES
    assert self.sla.output_v_target == old_speed_limit

  def test_distance_based_adapting(self):
    self.sla.state = SpeedLimitAssistState.adapting
    self.sla.v_cruise_cluster_prev = self.pcm_long_max_set_speed
    self.sla.prev_v_cruise_cluster_conv = round(self.pcm_long_max_set_speed * self.speed_conv)

    distance = 100.0
    current_speed = SPEED_LIMITS['freeway']
    target_speed = SPEED_LIMITS['highway']

    self.sla.update(True, False, current_speed, 0, self.pcm_long_max_set_speed, target_speed, target_speed, True, distance, self.events)
    assert self.sla.state == SpeedLimitAssistState.adapting
    assert self.sla.output_v_target == target_speed  # TODO-TOP: assert expected accel, need to enable self.acceleration_solutions

  def test_long_disengaged_to_disabled(self):
    self.initialize_active_state(self.pcm_long_max_set_speed)

    self.sla.update(False, False, SPEED_LIMITS['city'], 0, self.pcm_long_max_set_speed, SPEED_LIMITS['city'],
                    SPEED_LIMITS['city'], True, 0, self.events)
    assert self.sla.state == SpeedLimitAssistState.disabled
    assert self.sla.output_v_target == V_CRUISE_UNSET

  def test_maintain_states_with_no_changes(self):
    """Test that states are maintained when no significant changes occur"""
    test_states = [
      SpeedLimitAssistState.preActive,
      SpeedLimitAssistState.pending,
      SpeedLimitAssistState.active,
      SpeedLimitAssistState.adapting
    ]

    for state in test_states:
      self.sla.state = state

      initial_state = state

      self.sla.update(True, False, SPEED_LIMITS['city'], 0, self.pcm_long_max_set_speed, SPEED_LIMITS['city'], SPEED_LIMITS['city'], True, 0, self.events)

      assert self.sla.state in ALL_STATES  # Sanity check

      if initial_state == SpeedLimitAssistState.preActive:
        assert self.sla.state in [SpeedLimitAssistState.preActive, SpeedLimitAssistState.active]
      elif initial_state in ACTIVE_STATES:
        assert self.sla.state in ACTIVE_STATES


class TestButtonStateTrackerSLAIntegration(OpenpilotTestCase):
  # from sunnypilot #1893: selfdrived (100 Hz) folds button events into a release-toggle bitmask, plannerd (20 Hz) XORs it

  def setup_method(self):
    self.tracker = ButtonStateTracker()
    self.params = Params()
    self.params.put("SpeedLimitMode", int(Mode.assist), block=True)
    self.params.put_bool("IsMetric", False, block=True)
    self.params.put("SpeedLimitOffsetType", 0, block=True)
    self.params.put("SpeedLimitValueOffset", 0, block=True)

    CarInterface = interfaces[TOYOTA.TOYOTA_RAV4_TSS2]
    CP = CarInterface.get_non_essential_params(TOYOTA.TOYOTA_RAV4_TSS2)
    CP.openpilotLongitudinalControl = True
    self.sla = SpeedLimitAssist(CP)
    # TOP (F-07): releases count while preActive (waiting for the confirmation), after a first message to compare with
    self.sla.state = SpeedLimitAssistState.preActive
    self.sla.update_buttons(self.tracker.release_toggle)

  def _make_cs(self, events=None) -> car.CarState:
    CS = car.CarState()
    CS.buttonEvents = events or []
    return CS

  def _run_ctrl_frames(self, frames: list[car.CarState]) -> None:
    for cs in frames:
      self.tracker.update(cs)

  def test_button_confirm_via_tracker(self) -> None:
    self._run_ctrl_frames([
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=True)]),
      self._make_cs(),
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=False)]),
      self._make_cs(),
      self._make_cs(),
    ])
    self.sla.update_buttons(self.tracker.release_toggle)
    assert self.sla._get_button_release(req_plus=True, req_minus=False)

  def test_rapid_press_release_between_polls(self) -> None:
    self.sla.update_buttons(self.tracker.release_toggle)

    self._run_ctrl_frames([
      self._make_cs([ButtonEvent(type=ButtonType.decelCruise, pressed=True)]),
      self._make_cs([ButtonEvent(type=ButtonType.decelCruise, pressed=False)]),
      self._make_cs(),
      self._make_cs(),
      self._make_cs(),
    ])
    self.sla.update_buttons(self.tracker.release_toggle)
    assert self.sla._get_button_release(req_plus=False, req_minus=True)

  def test_multiple_releases_between_polls(self) -> None:
    self.sla.update_buttons(self.tracker.release_toggle)

    self._run_ctrl_frames([
      self._make_cs([
        ButtonEvent(type=ButtonType.accelCruise, pressed=True),
        ButtonEvent(type=ButtonType.decelCruise, pressed=True),
      ]),
      self._make_cs([
        ButtonEvent(type=ButtonType.accelCruise, pressed=False),
        ButtonEvent(type=ButtonType.decelCruise, pressed=False),
      ]),
    ])
    self.sla.update_buttons(self.tracker.release_toggle)
    assert self.sla._get_button_release(req_plus=True, req_minus=False)
    assert self.sla._get_button_release(req_plus=False, req_minus=True)

  def test_selfdrived_restart_is_not_a_release(self) -> None:
    # TOP: selfdrived started again, its release bits from 0 after a gap in its messages: the bits set before aren't releases
    self._run_ctrl_frames([
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=True)]),
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=False)]),
    ])
    self.sla._release_toggle_prev = None
    self.sla.update_buttons(self.tracker.release_toggle, 100.)
    assert self.tracker.release_toggle != 0
    self.sla.update_buttons(0, 103.)  # the new selfdrived's first message
    assert not self.sla._get_button_release(req_plus=True, req_minus=False)
    # no gap: the same bits going back to 0 are a release
    self.sla._release_toggle_prev = None
    self.sla.update_buttons(self.tracker.release_toggle, 200.)
    self.sla.update_buttons(0, 200.01)
    assert self.sla._get_button_release(req_plus=True, req_minus=False)

  def test_no_false_positive_same_toggle(self) -> None:
    self.sla.update_buttons(self.tracker.release_toggle)
    self.sla.update_buttons(self.tracker.release_toggle)
    assert not self.sla._get_button_release(req_plus=True, req_minus=False)
    assert not self.sla._get_button_release(req_plus=False, req_minus=True)

  def test_button_confirm_expires(self) -> None:
    # TOP (B-26): after CRUISE_BUTTON_CONFIRM_HOLD of the planner's time, not the clock's
    self._run_ctrl_frames([
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=True)]),
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=False)]),
    ])
    self.sla.update_buttons(self.tracker.release_toggle)
    for _ in range(round(CRUISE_BUTTON_CONFIRM_HOLD / DT_MDL) + 1):
      self.sla._expire_holds(DT_MDL)
    assert not self.sla._get_button_release(req_plus=True, req_minus=False)

  def test_button_confirm_kept_while_the_planner_stalls(self) -> None:
    # TOP (B-26): released while modelV2 stalled over 0.5 s, it expired by the clock before the planner ran again
    self._release_plus()
    time.sleep(CRUISE_BUTTON_CONFIRM_HOLD + 0.1)  # no planner frame meanwhile
    assert self.sla._get_button_release(req_plus=True, req_minus=False)

  def _release_plus(self) -> None:
    self._run_ctrl_frames([
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=True)]),
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=False)]),
    ])
    self.sla.update_buttons(self.tracker.release_toggle)

  def test_release_before_pre_active(self) -> None:
    # TOP (F-07): setting the speed by hand just before a limit came confirmed it, within 0.5 s of preActive starting
    for state in (SpeedLimitAssistState.inactive, SpeedLimitAssistState.active, SpeedLimitAssistState.disabled):
      self.sla.state = state
      self._release_plus()
      self.sla.state = SpeedLimitAssistState.preActive
      assert not self.sla._get_button_release(req_plus=True, req_minus=False), state
    self._release_plus()  # and one while preActive still does
    assert self.sla._get_button_release(req_plus=True, req_minus=False)

  def test_first_message(self) -> None:
    # bits already flipped in the first message are releases from before (plannerd started mid-drive)
    self._run_ctrl_frames([
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=True)]),
      self._make_cs([ButtonEvent(type=ButtonType.accelCruise, pressed=False)]),
    ])
    self.sla._release_toggle_prev = None  # nothing received yet
    self.sla.update_buttons(self.tracker.release_toggle)
    assert not self.sla._get_button_release(req_plus=True, req_minus=False)

  def test_none_held_over_into_pre_active(self) -> None:
    # held from an earlier preActive (the 0.5 s it's kept): cleared when the next one starts
    self._release_plus()
    events = Events()

    def enter(state_prev, limit=20.):
      self.sla.state = state_prev
      with mock.patch.object(self.sla, "update_state_machine_pcm_op_long", side_effect=self._enter_pre_active), \
           mock.patch.object(self.sla, "update_state_machine_non_pcm_long", side_effect=self._enter_pre_active):
        self.sla.update(True, False, 20., 0., 30., limit, limit, True, 0., events)

    self.sla.speed_limit_prev = 20.
    enter(SpeedLimitAssistState.preActive)  # staying in it, the same limit, keeps it
    assert self.sla._plus_hold > 0.
    enter(SpeedLimitAssistState.inactive)
    assert self.sla._plus_hold == 0. and not self.sla._get_button_release(req_plus=True, req_minus=False)

  def test_none_held_over_into_the_next_limit(self):
    # TOP (F-07): a + meant for the last limit confirmed the next one, the limit changing while preActive
    self._release_plus()
    self.sla.speed_limit_prev = 20.
    with mock.patch.object(self.sla, "update_state_machine_pcm_op_long", side_effect=self._enter_pre_active), \
         mock.patch.object(self.sla, "update_state_machine_non_pcm_long", side_effect=self._enter_pre_active):
      self.sla.update(True, False, 20., 0., 30., 25., 25., True, 0., Events())
    assert self.sla._plus_hold == 0. and not self.sla._get_button_release(req_plus=True, req_minus=False)

  def test_as_long_to_confirm_the_next_limit(self) -> None:
    # another limit while the last one waits to be confirmed: what was left of that one's 15 s, a second here, was all it had
    for make in (lambda: self.sla, non_pcm_sla):
      sla = make()
      sla.state, sla.long_enabled_prev, sla.enabled = SpeedLimitAssistState.preActive, True, True
      sla.pre_active_timer, sla.speed_limit_prev = int(1. / DT_MDL), SPEED_LIMITS['city']
      cluster = SPEED_LIMITS['highway']
      sla.update_calculations(cluster)
      sla.prev_v_cruise_cluster_conv = sla.v_cruise_cluster_conv
      limit = SPEED_LIMITS['residential']
      frames = 0
      while sla.state == SpeedLimitAssistState.preActive and frames < 1000:
        sla.update(True, False, cluster, 0., cluster, limit, limit, True, 0., Events())
        frames += 1
      assert abs(frames * DT_MDL - PRE_ACTIVE_GUARD_PERIOD) < 0.2 and sla.state == SpeedLimitAssistState.inactive, frames

  def test_limit_change_with_the_state_machine(self) -> None:
    # TOP (F-07): as it runs, nothing mocked, without PCM cruise (openpilot sets the speed, the presses confirm): a +
    # held for the 20 limit confirmed the 25 one that came while preActive. Clearing after the state machine was too late
    CarInterface = interfaces[TOYOTA.TOYOTA_RAV4_TSS2]
    CP = CarInterface.get_non_essential_params(TOYOTA.TOYOTA_RAV4_TSS2)
    CP.openpilotLongitudinalControl = True
    CP.pcmCruise = False
    cluster = 15 * CV.MPH_TO_MS
    for limit_mph, confirmed in ((25, False), (20, True)):  # the limit changed / the same (the + confirms it)
      sla = SpeedLimitAssist(CP)
      assert not sla.pcm_op_long
      sla.enabled, sla.is_metric = True, False
      sla.state = SpeedLimitAssistState.preActive
      sla.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)
      sla.long_enabled_prev = True
      sla.speed_limit_prev = 20 * CV.MPH_TO_MS
      sla.v_cruise_cluster_prev, sla.prev_v_cruise_cluster_conv = cluster, 15
      sla._plus_hold = CRUISE_BUTTON_CONFIRM_HOLD  # a + released, for the 20 limit
      sla.update(True, False, 6., 0., cluster, limit_mph * CV.MPH_TO_MS, limit_mph * CV.MPH_TO_MS, True, 0., Events())
      assert (sla.state in ACTIVE_STATES) == confirmed, (limit_mph, sla.state)

  def _enter_pre_active(self) -> tuple[bool, bool]:
    self.sla.state = SpeedLimitAssistState.preActive
    return True, False


def non_pcm_sla() -> SpeedLimitAssist:
  """without PCM cruise: openpilot sets the speed, the cruise buttons confirm"""
  CarInterface = interfaces[TOYOTA.TOYOTA_RAV4_TSS2]
  CP = CarInterface.get_non_essential_params(TOYOTA.TOYOTA_RAV4_TSS2)
  CP.openpilotLongitudinalControl = True
  CP.pcmCruise = False
  sla = SpeedLimitAssist(CP)
  assert not sla.pcm_op_long
  return sla


class TestSpeedLimitAssistReview(OpenpilotTestCase):
  """TOP (B-19, B-20, B-21, B-22, B-26), imperial: CONFIRM_SPEED_THRESHOLD 50 mph, PCM's max set speed 70 / 80 mph"""

  def setup_method(self):
    self.params = Params()
    self.params.put("SpeedLimitMode", int(Mode.assist), block=True)
    self.params.put_bool("IsMetric", False, block=True)
    self.params.put("SpeedLimitOffsetType", 0, block=True)
    self.params.put("SpeedLimitValueOffset", 0, block=True)
    self.events = Events()

  def _pcm_sla(self) -> SpeedLimitAssist:
    CarInterface = interfaces[TOYOTA.TOYOTA_RAV4_TSS2]
    sla = SpeedLimitAssist(CarInterface(CarInterface.get_non_essential_params(TOYOTA.TOYOTA_RAV4_TSS2)).CP)
    assert sla.pcm_op_long
    return sla

  def _active(self, sla, state, cluster_mph: float, limit_mph: float) -> None:
    sla.state = state
    sla.long_enabled_prev = True
    sla.v_cruise_cluster_prev = cluster_mph * CV.MPH_TO_MS
    sla.prev_v_cruise_cluster_conv = round(cluster_mph)
    sla.speed_limit_prev = limit_mph * CV.MPH_TO_MS

  def _update(self, sla, cluster_mph: float, limit_mph: float, last_mph: float, has: bool | None = None, v_mph: float = 40.,
              dt: float = DT_MDL) -> None:
    self.events.clear()
    sla.update(True, False, v_mph * CV.MPH_TO_MS, 0., cluster_mph * CV.MPH_TO_MS, limit_mph * CV.MPH_TO_MS,
               last_mph * CV.MPH_TO_MS, last_mph > 0. if has is None else has, 0., self.events, dt=dt)

  def test_pcm_limit_gone(self):
    # B-19: active (or adapting) with the limit gone stayed there: no target, but its accel (-v_ego / 2.8 s) floored the
    # cruise braking (B-02), and adapting toward 0 it never left
    for state in (SpeedLimitAssistState.active, SpeedLimitAssistState.adapting):
      sla = self._pcm_sla()
      self._active(sla, state, 80, 65)
      self._update(sla, 80, 0, 0)
      assert sla.state == SpeedLimitAssistState.pending, state
      assert sla.output_a_request is None and sla.output_v_target == V_CRUISE_UNSET, state
      self._update(sla, 80, 65, 65)  # one back, the max set speed still set: active again
      assert sla.state in ACTIVE_STATES, state

  def test_non_pcm_limit_gone(self):
    # B-19: waiting for one, as at the start (inactive without PCM cruise), the next one confirmed again
    sla = non_pcm_sla()
    self._active(sla, SpeedLimitAssistState.active, 65, 65)
    self._update(sla, 65, 0, 0)
    assert sla.state == SpeedLimitAssistState.inactive and sla.output_a_request is None
    sla = non_pcm_sla()
    self._active(sla, SpeedLimitAssistState.preActive, 65, 65)
    sla.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)
    self._update(sla, 65, 0, 0)
    assert sla.state == SpeedLimitAssistState.inactive

  def test_non_pcm_nothing_to_confirm(self):
    # B-19: preActive with the limit gone: a - (the cluster over a target of 0) confirmed it, active with a limit of 0
    sla = non_pcm_sla()
    sla.state = SpeedLimitAssistState.preActive
    sla._minus_hold = CRUISE_BUTTON_CONFIRM_HOLD
    sla._has_speed_limit, sla._speed_limit_final_last, sla.v_cruise_cluster = True, 0., 65 * CV.MPH_TO_MS
    assert not sla._update_non_pcm_long_confirmed_state()
    sla._has_speed_limit = False
    assert not sla._update_non_pcm_long_confirmed_state()

  def test_cruise_helper_not_set_to_no_limit(self):
    # B-19: SLA active with no limit set the speed to v_cruise_min (0): the planner braked toward it
    for set_speed in (VCruiseHelper.update_speed_limit_assist_v_cruise_non_pcm,):
      helper = VCruiseHelper(car.CarParams())
      helper.v_cruise_kph = 100.
      helper.sla_state, helper.prev_sla_state = SpeedLimitAssistState.active, SpeedLimitAssistState.preActive
      helper.has_speed_limit, helper.speed_limit_final_last_kph = True, 0.
      set_speed(helper)
      assert helper.v_cruise_kph == 100.
      helper.prev_sla_state, helper.speed_limit_final_last_kph = SpeedLimitAssistState.preActive, 50.
      set_speed(helper)
      assert helper.v_cruise_kph == 50.

  def test_set_speed_without_plannerd(self):
    # without PCM cruise: plannerd's last message stayed once it stopped, active with its limit or asking to confirm one
    # (a press then only confirms, the set speed stays): none of it then
    plan = custom.LongitudinalPlanTOP.new_message()
    plan.speedLimit.resolver.speedLimitValid = True
    plan.speedLimit.resolver.speedLimitFinalLast = 50. * CV.KPH_TO_MS
    helper = VCruiseHelper(car.CarParams())
    helper.v_cruise_kph = helper.v_cruise_cluster_kph = 100.
    for state, alive in ((SpeedLimitAssistState.preActive, True), (SpeedLimitAssistState.preActive, False), (SpeedLimitAssistState.active, False)):
      plan.speedLimit.assist.state = state
      helper.update_speed_limit_assist(True, plan.as_reader(), alive)
      helper.prev_sla_state = helper.sla_state
      assert helper.update_speed_limit_assist_pre_active_confirmed(ButtonType.decelCruise) == alive, state
      helper.update_speed_limit_assist_v_cruise_non_pcm()
      assert helper.v_cruise_kph == 100. and helper.has_speed_limit == alive, state
    helper.update_speed_limit_assist(True, plan.as_reader(), True)  # it's back, active: its limit
    helper.update_speed_limit_assist_v_cruise_non_pcm()
    assert abs(helper.v_cruise_kph - 50.) < 0.1

  def test_pcm_set_speed_is_the_cars(self):
    # B-50: on a PCM car SLA wrote the limit to v_cruise, and update_v_cruise put the car's set speed back the same frame:
    # it stays the car's (SLA reaches the planner as its own target), steady, frame after frame
    helper = VCruiseHelper(car.CarParams(pcmCruise=True))
    assert not hasattr(helper, "update_speed_limit_assist_v_cruise_pcm")
    CS = SimpleNamespace(cruiseState=SimpleNamespace(available=True, speed=100 * CV.KPH_TO_MS, speedCluster=100 * CV.KPH_TO_MS))
    helper.sla_state, helper.has_speed_limit, helper.speed_limit_final_last_kph = SpeedLimitAssistState.active, True, 50.
    for _ in range(10):
      helper.update_v_cruise(CS, True, True, False)
      assert abs(helper.v_cruise_kph - 100.) < 1e-3 and abs(helper.v_cruise_cluster_kph - 100.) < 1e-3, \
        (helper.v_cruise_kph, helper.v_cruise_cluster_kph)
    helper.update_v_cruise(SimpleNamespace(cruiseState=SimpleNamespace(available=False)), True, True, False)  # cruise unavailable
    assert helper.v_cruise_kph == V_CRUISE_UNSET

  def test_gap_isnt_a_change(self):
    # B-20: the limit gone for a while (the resolver's last one bridging it) was a change, and its return another: active
    # went to preActive and let its target go, back and forth with a flickering sign
    sla = self._pcm_sla()
    self._active(sla, SpeedLimitAssistState.active, 80, 65)
    for limit in (0, 65, 0, 65):
      self._update(sla, 80, limit, 65)
      assert sla.state in ACTIVE_STATES and sla.output_v_target == 65 * CV.MPH_TO_MS, limit
      assert EventName.speedLimitActive not in self.events.names, limit  # nor said again when it's back
    self._update(sla, 80, 0, 65)
    self._update(sla, 80, 35, 35)  # another one after a gap
    assert sla.state in ACTIVE_STATES and EventName.speedLimitChanged in self.events.names
    # inactive without PCM cruise asked to confirm a limit that wasn't there
    sla = non_pcm_sla()
    self._active(sla, SpeedLimitAssistState.inactive, 70, 65)
    self._update(sla, 70, 0, 65)
    assert sla.state == SpeedLimitAssistState.inactive

  def test_new_limit_after_the_last_was_dropped(self):
    # B-20: none at all, then one: a change (asked to confirm when inactive)
    sla = non_pcm_sla()
    self._active(sla, SpeedLimitAssistState.inactive, 70, 65)
    self._update(sla, 70, 0, 0)
    self._update(sla, 70, 65, 65)
    assert sla.state == SpeedLimitAssistState.preActive

  def test_non_pcm_set_to_the_target(self):
    # B-21: SLA (cruise.py) set the speed to a new limit itself: taken for the driver's, inactive for a frame, then
    # active again, the events sent again
    sla = non_pcm_sla()
    self._active(sla, SpeedLimitAssistState.active, 55, 55)
    self._update(sla, 55, 65, 65)  # over the threshold: changed without asking
    assert sla.state == SpeedLimitAssistState.active
    self._update(sla, 65, 65, 65)  # cruise.py set it
    assert sla.state == SpeedLimitAssistState.active
    assert EventName.speedLimitActive not in self.events.names
    self._update(sla, 70, 65, 65)  # the driver's
    assert sla.state == SpeedLimitAssistState.inactive

  def test_pcm_confirmed_at_or_over(self):
    # the set speed had to be the target and nothing else (120 km/h, 130 from a limit of 80): 125, a press too many, ended SLA
    # for the rest of the engagement
    self.params.put_bool("IsMetric", True, block=True)
    mph = 1.609344
    for limit in (50, 70, 80, 110):
      for cluster, confirms in ((100, False), (119, False), (120, True), (125, True), (130, True), (145, True)):
        for state in (SpeedLimitAssistState.preActive, SpeedLimitAssistState.pending):
          sla = self._pcm_sla()
          self._active(sla, state, cluster / mph, limit / mph)
          sla.prev_v_cruise_cluster_conv, sla.pre_active_timer = cluster, 100
          self._update(sla, cluster / mph, limit / mph, limit / mph)
          assert (sla.state in ACTIVE_STATES) == confirms, (limit, cluster, state, sla.state)
    sla = self._pcm_sla()
    self._active(sla, SpeedLimitAssistState.active, 120 / mph, 70 / mph)
    sla.prev_v_cruise_cluster_conv = 120
    for cluster in (125, 130, 145, 120):
      self._update(sla, cluster / mph, 70 / mph, 70 / mph)
      assert sla.state in ACTIVE_STATES and abs(sla.output_v_target - 70 * CV.KPH_TO_MS) < 1e-3, cluster
    self._update(sla, 119 / mph, 70 / mph, 70 / mph)  # under it: the driver ends SLA
    assert sla.state == SpeedLimitAssistState.inactive

  def test_pcm_alert(self):
    CP = car.CarParams(openpilotLongitudinalControl=True, pcmCruise=True)
    for limit in (13., 30.):
      plan = custom.LongitudinalPlanTOP()
      plan.speedLimit.resolver.speedLimitFinalLast = limit
      for metric, text in ((True, "120 km/h 以上"), (False, "70 mph 以上")):
        sm: Any = {'longitudinalPlanTOP': plan}
        assert text in speed_limit_pre_active_alert(CP, car.CarState(), sm, metric, 0, 0).alert_text_2, limit

  def test_pcm_not_asked_again(self):
    # what the set speed confirms already isn't asked for at each new limit: preActive for a frame, its alert flashing, and the
    # target let go
    sla = self._pcm_sla()
    self._active(sla, SpeedLimitAssistState.active, 80, 65)
    for limit in (45, 35, 65, 25):
      for state in (SpeedLimitAssistState.active, SpeedLimitAssistState.adapting):
        sla.state = state
        self._update(sla, 80, limit, limit)
        assert sla.state in ACTIVE_STATES and sla.output_v_target == limit * CV.MPH_TO_MS, (limit, state)
        assert EventName.speedLimitPreActive not in self.events.names, (limit, state)
        assert (EventName.speedLimitChanged in self.events.names) == (state == SpeedLimitAssistState.active), (limit, state)

  def test_timers_by_the_time_that_passed(self):
    # B-26: modelV2 at 10 Hz: preActive asked for 30 s, PRE_ACTIVE_GUARD_PERIOD counted in frames of DT_MDL
    sla = self._pcm_sla()
    self._active(sla, SpeedLimitAssistState.preActive, 65, 65)
    sla.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)
    updates = 0
    while sla.state == SpeedLimitAssistState.preActive and updates < 1000:
      self._update(sla, 65, 65, 65, dt=0.1)
      updates += 1
    assert sla.state == SpeedLimitAssistState.inactive
    assert abs(updates * 0.1 - PRE_ACTIVE_GUARD_PERIOD) <= 0.2, updates

  def test_holds_by_the_time_that_passed(self):
    # B-26: a release is held for CRUISE_BUTTON_CONFIRM_HOLD of the planner's time
    sla = non_pcm_sla()
    sla._plus_hold = CRUISE_BUTTON_CONFIRM_HOLD
    sla._expire_holds(0.3)
    assert sla._plus_hold > 0.
    sla._expire_holds(0.3)
    assert not sla._get_button_release(req_plus=True, req_minus=False)
    # by update(): a release with no limit to confirm is gone by the next one
    self._active(sla, SpeedLimitAssistState.inactive, 65, 0)
    sla._plus_hold = CRUISE_BUTTON_CONFIRM_HOLD
    for _ in range(2):
      self._update(sla, 65, 0, 0, dt=0.3)
    assert sla.state == SpeedLimitAssistState.inactive, sla.state
    assert not sla._get_button_release(req_plus=True, req_minus=False)
