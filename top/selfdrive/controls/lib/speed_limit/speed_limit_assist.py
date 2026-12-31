"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

from opendbc.car.structs import car
from openpilot.cereal import custom, log
from openpilot.common.params import Params
from openpilot.common.constants import CV
from openpilot.common.realtime import DT_MDL
from openpilot.top import PARAMS_UPDATE_PERIOD
from openpilot.selfdrive.controls.lib.drive_helpers import CONTROL_N
from openpilot.selfdrive.selfdrived.events import Events
from openpilot.top.selfdrive.controls.lib.speed_limit import PCM_LONG_CONFIRM_SET_SPEED, CONFIRM_SPEED_THRESHOLD
from openpilot.top.selfdrive.controls.lib.speed_limit.common import Mode
from openpilot.top.selfdrive.controls.lib.speed_limit.helpers import compare_cluster_target
from openpilot.selfdrive.modeld.constants import ModelConstants

ButtonType = car.CarState.ButtonEvent.Type
EventName = log.OnroadEvent.EventName
SpeedLimitAssistState = custom.LongitudinalPlanTOP.SpeedLimit.AssistState
SpeedLimitSource = custom.LongitudinalPlanTOP.SpeedLimit.Source

ACTIVE_STATES = (SpeedLimitAssistState.active, SpeedLimitAssistState.adapting)
ENABLED_STATES = (SpeedLimitAssistState.preActive, SpeedLimitAssistState.pending, *ACTIVE_STATES)

DISABLED_GUARD_PERIOD = 0.5  # secs.
PRE_ACTIVE_GUARD_PERIOD = 15  # secs. Time to wait after activation before considering temp deactivation signal.
RELEASE_TOGGLE_GAP = 1.  # s without selfdriveStateTOP (100 Hz): selfdrived started again, its release bits from 0
SPEED_LIMIT_CHANGED_HOLD_PERIOD = 1  # secs. Time to wait after speed limit change before switching to preActive.

LIMIT_MIN_ACC = -1.5  # m/s^2 Maximum deceleration allowed for limit controllers to provide.
LIMIT_MAX_ACC = 1.0   # m/s^2 Maximum acceleration allowed for limit controllers to provide while active.
LIMIT_SPEED_OFFSET_TH = -1.  # m/s Maximum offset between speed limit and current speed for adapting state.
V_CRUISE_UNSET = 255

CRUISE_BUTTONS_PLUS = (ButtonType.accelCruise, ButtonType.resumeCruise)
CRUISE_BUTTONS_MINUS = (ButtonType.decelCruise, ButtonType.setCruise)
CRUISE_BUTTON_CONFIRM_HOLD = 0.5  # secs.


class SpeedLimitAssist:
  _speed_limit_final_last: float
  _distance: float
  v_ego: float
  a_ego: float
  v_offset: float

  def __init__(self, CP):
    self.params = Params()
    self.CP = CP
    self.frame = -1
    self.long_engaged_timer = 0
    self.pre_active_timer = 0
    self.is_metric = self.params.get_bool("IsMetric")
    self.enabled = self.params.get("SpeedLimitMode", return_default=True) == Mode.assist
    self.long_enabled = False
    self.long_enabled_prev = False
    self.dt = DT_MDL  # TOP (B-26): s since the last update
    self.is_enabled = False
    self.is_active = False
    self.output_v_target = V_CRUISE_UNSET
    self.output_a_target = 0.
    self.v_ego = 0.
    self.a_ego = 0.
    self.v_offset = 0.
    self.target_set_speed_conv = 0
    self.prev_target_set_speed_conv = 0
    self.v_cruise_cluster = 0.
    self.v_cruise_cluster_prev = 0.
    self.v_cruise_cluster_conv = 0
    self.prev_v_cruise_cluster_conv = 0
    self._has_speed_limit = False
    self._speed_limit = 0.
    self._speed_limit_final_last = 0.
    self.dash_ratio = 1.  # TOP: the dash's speed, the limits', over the car's own (helpers.DashRatio)
    self.speed_limit_prev = 0.
    self.speed_limit_final_last_conv = 0
    self.prev_speed_limit_final_last_conv = 0
    self._distance = 0.
    self.state = SpeedLimitAssistState.disabled
    self._state_prev = SpeedLimitAssistState.disabled
    self.pcm_op_long = CP.openpilotLongitudinalControl and CP.pcmCruise

    self._plus_hold = 0.
    self._minus_hold = 0.
    self._release_toggle_prev: int | None = None  # None until the first message
    self._release_toggle_t: float | None = None

    # TOP (B-02): the braking SLA asks for while adapting or active (output_a_request), from these
    self.output_a_request: float | None = None
    # Solution functions mapped to respective states
    self.acceleration_solutions = {
      SpeedLimitAssistState.disabled: self.get_current_acceleration_as_target,
      SpeedLimitAssistState.inactive: self.get_current_acceleration_as_target,
      SpeedLimitAssistState.preActive: self.get_current_acceleration_as_target,
      SpeedLimitAssistState.pending: self.get_current_acceleration_as_target,
      SpeedLimitAssistState.adapting: self.get_adapting_state_target_acceleration,
      SpeedLimitAssistState.active: self.get_active_state_target_acceleration,
    }

  @property
  def speed_limit_changed(self) -> bool:
    # TOP (B-20): a limit that isn't the last one seen (speed_limit_prev, kept through a gap while the resolver's last
    # bridges it). A gap was a change (0 != 50), and the limit back after it one more: active went to preActive, its
    # target let go (255), and back, every time a sign or the map flickered; inactive asked to confirm a limit that wasn't
    # there. The first limit, or a new one after the last was dropped (speed_limit_prev 0), is a change
    return self._has_speed_limit and self._speed_limit > 0. and bool(self._speed_limit != self.speed_limit_prev)

  @property
  def v_cruise_cluster_changed(self) -> bool:
    return bool(self.v_cruise_cluster_conv != self.prev_v_cruise_cluster_conv)

  @property
  def target_set_speed_confirmed(self) -> bool:
    if self.pcm_op_long:
      return bool(self.v_cruise_cluster_conv >= self.target_set_speed_conv)  # TOP: PCM_LONG_CONFIRM_SET_SPEED or over
    return bool(self.v_cruise_cluster_conv == self.target_set_speed_conv)

  def get_v_target_from_control(self) -> float:
    # TOP (H5): only once active, on PCM cars too: preActive waits for the driver to confirm (the set speed to the max),
    # and the planner slowed down to the limit before that
    if self._has_speed_limit and self.is_active:
      return self.v_limit

    # Fallback
    return V_CRUISE_UNSET

  # the planner's start accel when SLA leads: the current one (sunnypilot's); its braking is output_a_request
  def get_a_target_from_control(self) -> float:
    return self.a_ego

  def get_a_request_from_control(self) -> float | None:
    """TOP (B-02): the planner floored SLA's braking at its own last output, so -0.5 (stock), never the -1.0 the
    resolver starts adapting with (LIMIT_ADAPT_ACC): from 25 m/s to a 15 m/s limit 200 m ahead it got there at
    20.6 m/s. SLA asks for its adapting/active accel instead, for the planner's decel floor (A_TOP_TARGET_MIN at most)."""
    if self.is_active:
      return float(self.acceleration_solutions[self.state]())
    return None

  @property
  def v_limit(self) -> float:
    """TOP: the car's own speed with the limit on the dash"""
    return self._speed_limit_final_last / self.dash_ratio

  def update_params(self) -> None:
    if self.frame % int(PARAMS_UPDATE_PERIOD / DT_MDL) == 0:
      self.is_metric = self.params.get_bool("IsMetric")
      self.enabled = self.params.get("SpeedLimitMode", return_default=True) == Mode.assist

  def _cluster_changed_by_driver(self) -> bool:
    """TOP (B-21, B-22): the driver changed the set speed, ending the session. Not when it's now the target: SLA set it
    itself (without PCM cruise, cruise.py sets it to a new limit: inactive for a frame, then active again, the events
    sent again), or the driver set it to one that confirms too (with PCM cruise, any from PCM_LONG_CONFIRM_SET_SPEED up)"""
    return self.v_cruise_cluster_changed and not self.target_set_speed_confirmed

  def update_buttons(self, release_toggle: int, t: float | None = None) -> None:
    """release_toggle: selfdriveStateTOP.buttonsReleaseToggle, a bit per ButtonEvent.Type that flips on each release.
    TOP (F-07): only a release while preActive (waiting for the driver to confirm) confirms. One before it (setting the
    speed by hand just before a limit came) did within 0.5 s of preActive starting, and the first message only gives
    the bits to compare with: what's already flipped there (plannerd started mid-drive) are releases from before"""
    # TOP: t, the message's time (s). After a gap in them selfdrived started again, its bits from 0: the ones set before
    # read as releases, and could confirm preActive. Taken as a first message
    gap = t is not None and self._release_toggle_t is not None and t - self._release_toggle_t > RELEASE_TOGGLE_GAP
    self._release_toggle_t = t
    prev = None if gap else self._release_toggle_prev
    self._release_toggle_prev = release_toggle
    if prev is None or self.state != SpeedLimitAssistState.preActive:
      return
    released = prev ^ release_toggle
    if not released:
      return
    # TOP (B-26): held for CRUISE_BUTTON_CONFIRM_HOLD of the planner's time (_expire_holds), not the clock's: one
    # released while modelV2 stalled over 0.5 s expired before the planner ran again, the confirmation lost
    if any((released >> b) & 1 for b in CRUISE_BUTTONS_PLUS):
      self._plus_hold = CRUISE_BUTTON_CONFIRM_HOLD
    if any((released >> b) & 1 for b in CRUISE_BUTTONS_MINUS):
      self._minus_hold = CRUISE_BUTTON_CONFIRM_HOLD

  def _get_button_release(self, req_plus: bool, req_minus: bool) -> bool:
    if req_plus and self._plus_hold > 0.:
      self._plus_hold = 0.
      return True
    elif req_minus and self._minus_hold > 0.:
      self._minus_hold = 0.
      return True
    return False

  def _expire_holds(self, dt: float) -> None:
    """TOP (B-26): dt s of the planner's time went by"""
    self._plus_hold = max(0., self._plus_hold - dt)
    self._minus_hold = max(0., self._minus_hold - dt)

  def update_calculations(self, v_cruise_cluster: float) -> None:
    speed_conv = CV.MS_TO_KPH if self.is_metric else CV.MS_TO_MPH
    self.v_cruise_cluster = v_cruise_cluster

    # Update current velocity offset (error)
    self.v_offset = self.v_limit - self.v_ego

    self.speed_limit_final_last_conv = round(self._speed_limit_final_last * speed_conv)
    self.v_cruise_cluster_conv = round(self.v_cruise_cluster * speed_conv)

    self.target_set_speed_conv = round(PCM_LONG_CONFIRM_SET_SPEED[self.is_metric] * speed_conv) if self.pcm_op_long else \
                                 self.speed_limit_final_last_conv

  @property
  def apply_confirm_speed_threshold(self) -> bool:
    # below CST: always require user confirmation
    if self.v_cruise_cluster_conv < CONFIRM_SPEED_THRESHOLD[self.is_metric]:
      return True

    # at/above CST:
    # - new speed limit >= CST: auto change
    # - new speed limit < CST: user confirmation required
    return bool(self.speed_limit_final_last_conv < CONFIRM_SPEED_THRESHOLD[self.is_metric])

  def get_current_acceleration_as_target(self) -> float:
    return self.a_ego

  def get_adapting_state_target_acceleration(self) -> float:
    if self._distance > 0:
      return (self.v_limit ** 2 - self.v_ego ** 2) / (2. * self._distance)

    return self.v_offset / float(ModelConstants.T_IDXS[CONTROL_N])

  def get_active_state_target_acceleration(self) -> float:
    return self.v_offset / float(ModelConstants.T_IDXS[CONTROL_N])

  def _update_confirmed_state(self):
    if self._has_speed_limit:
      # same as sunnypilot: confirmed above the limit goes straight to adapting (the PCM-long shortcut to active
      # only went through active for one frame before the active state switched to adapting anyway)
      if self.v_offset < LIMIT_SPEED_OFFSET_TH:
        self.state = SpeedLimitAssistState.adapting
      else:
        self.state = SpeedLimitAssistState.active
    else:
      self.state = SpeedLimitAssistState.pending

  def _update_non_pcm_long_confirmed_state(self) -> bool:
    # TOP (B-19): nothing to confirm without a limit. The target was then 0: a - released (the cluster over 0) confirmed
    # it, active with a limit of 0, and cruise.py set the set speed to its minimum
    if not self._has_speed_limit or self._speed_limit_final_last <= 0.:
      return False
    if self.target_set_speed_confirmed:
      return True

    if self.state != SpeedLimitAssistState.preActive:
      return False

    req_plus, req_minus = compare_cluster_target(self.v_cruise_cluster, self._speed_limit_final_last, self.is_metric)

    return self._get_button_release(req_plus, req_minus)

  def _count_down_timers(self) -> None:
    """TOP (B-26): the timers are in frames of DT_MDL; dt s passed. One frame a frame: with modelV2 at 10 Hz preActive
    asked for 30 s, not PRE_ACTIVE_GUARD_PERIOD"""
    frames = self.dt / DT_MDL
    self.long_engaged_timer = max(0, self.long_engaged_timer - frames)
    self.pre_active_timer = max(0, self.pre_active_timer - frames)

  def update_state_machine_pcm_op_long(self):
    self._count_down_timers()

    # ACTIVE, ADAPTING, PENDING, PRE_ACTIVE, INACTIVE
    if self.state != SpeedLimitAssistState.disabled:
      if not self.long_enabled or not self.enabled:
        self.state = SpeedLimitAssistState.disabled

      else:
        # ACTIVE
        if self.state == SpeedLimitAssistState.active:
          if self._cluster_changed_by_driver():
            self.state = SpeedLimitAssistState.inactive
          elif not self._has_speed_limit:
            # TOP (B-19): the limit gone (and the last one dropped): back to waiting for one, as at the start. Active
            # stayed with a target of 0: no target, but its accel (-v_ego / 2.8 s) floored the cruise braking (B-02)
            self.state = SpeedLimitAssistState.pending
          # TOP: what the set speed confirms already isn't asked for: preActive for a frame, its alert flashing, the target let go
          elif self.speed_limit_changed and self.apply_confirm_speed_threshold and not self.target_set_speed_confirmed:
            self.state = SpeedLimitAssistState.preActive
            self.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)
          elif self.v_offset < LIMIT_SPEED_OFFSET_TH:
            self.state = SpeedLimitAssistState.adapting

        # ADAPTING
        elif self.state == SpeedLimitAssistState.adapting:
          if self._cluster_changed_by_driver():
            self.state = SpeedLimitAssistState.inactive
          elif not self._has_speed_limit:
            self.state = SpeedLimitAssistState.pending  # TOP (B-19): adapting to a limit of 0 it never left
          elif self.speed_limit_changed and self.apply_confirm_speed_threshold and not self.target_set_speed_confirmed:
            self.state = SpeedLimitAssistState.preActive
            self.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)
          elif self.v_offset >= LIMIT_SPEED_OFFSET_TH:
            self.state = SpeedLimitAssistState.active

        # PENDING
        elif self.state == SpeedLimitAssistState.pending:
          if self.target_set_speed_confirmed:
            self._update_confirmed_state()
          elif self.speed_limit_changed:
            self.state = SpeedLimitAssistState.preActive
            self.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)

        # PRE_ACTIVE
        elif self.state == SpeedLimitAssistState.preActive:
          if self.target_set_speed_confirmed:
            self._update_confirmed_state()
          elif self.pre_active_timer <= 0:
            # Timeout - session ended
            self.state = SpeedLimitAssistState.inactive

        # INACTIVE
        elif self.state == SpeedLimitAssistState.inactive:
          # TOP (B-22a, kept by choice): with PCM cruise, inactive (the driver set another speed, or preActive timed out)
          # lasts until openpilot long disengages, as sunnypilot: a new limit doesn't ask again, unlike without PCM
          pass

    # DISABLED
    elif self.state == SpeedLimitAssistState.disabled:
      if self.long_enabled and self.enabled:
        # start or reset preActive timer if initially enabled or manual set speed change detected
        if not self.long_enabled_prev or self.v_cruise_cluster_changed:
          self.long_engaged_timer = int(DISABLED_GUARD_PERIOD / DT_MDL)

        elif self.long_engaged_timer <= 0:
          if self.target_set_speed_confirmed:
            self._update_confirmed_state()
          elif self._has_speed_limit:
            self.state = SpeedLimitAssistState.preActive
            self.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)
          else:
            self.state = SpeedLimitAssistState.pending

    enabled = self.state in ENABLED_STATES
    active = self.state in ACTIVE_STATES

    return enabled, active

  def update_state_machine_non_pcm_long(self):
    self._count_down_timers()

    # ACTIVE, ADAPTING, PENDING, PRE_ACTIVE, INACTIVE
    if self.state != SpeedLimitAssistState.disabled:
      if not self.long_enabled or not self.enabled:
        self.state = SpeedLimitAssistState.disabled

      else:
        # ACTIVE
        if self.state == SpeedLimitAssistState.active:
          if self._cluster_changed_by_driver():
            self.state = SpeedLimitAssistState.inactive

          elif not self._has_speed_limit:
            # TOP (B-19): the limit gone (and the last one dropped): waiting for one, as at the start (inactive without
            # PCM cruise), the next one confirmed again
            self.state = SpeedLimitAssistState.inactive

          elif self.speed_limit_changed and self.apply_confirm_speed_threshold:
            self.state = SpeedLimitAssistState.preActive
            self.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)

        # PRE_ACTIVE
        elif self.state == SpeedLimitAssistState.preActive:
          if not self._has_speed_limit:
            self.state = SpeedLimitAssistState.inactive  # TOP (B-19): the limit it asked about is gone
          elif self._update_non_pcm_long_confirmed_state():
            self.state = SpeedLimitAssistState.active
          elif self.pre_active_timer <= 0:
            # Timeout - session ended
            self.state = SpeedLimitAssistState.inactive

        # INACTIVE
        elif self.state == SpeedLimitAssistState.inactive:
          if self.speed_limit_changed:
            self.state = SpeedLimitAssistState.preActive
            self.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)
          elif self._update_non_pcm_long_confirmed_state():
            self.state = SpeedLimitAssistState.active

    # DISABLED
    elif self.state == SpeedLimitAssistState.disabled:
      if self.long_enabled and self.enabled:
        # start or reset preActive timer if initially enabled or manual set speed change detected
        if not self.long_enabled_prev or self.v_cruise_cluster_changed:
          self.long_engaged_timer = int(DISABLED_GUARD_PERIOD / DT_MDL)

        elif self.long_engaged_timer <= 0:
          if self._update_non_pcm_long_confirmed_state():
            self.state = SpeedLimitAssistState.active
          elif self._has_speed_limit:
            self.state = SpeedLimitAssistState.preActive
            self.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)
          else:
            self.state = SpeedLimitAssistState.inactive

    enabled = self.state in ENABLED_STATES
    active = self.state in ACTIVE_STATES

    return enabled, active

  def update_events(self, events: Events) -> None:
    if self.state == SpeedLimitAssistState.preActive:
      events.add(EventName.speedLimitPreActive)

    if self.state == SpeedLimitAssistState.pending and self._state_prev != SpeedLimitAssistState.pending:
      events.add(EventName.speedLimitPending)

    if self.is_active:
      if self._state_prev not in ACTIVE_STATES:
        events.add(EventName.speedLimitActive)

      # only notify if we acquire a valid speed limit
      # do not check has_speed_limit here
      elif self._speed_limit != self.speed_limit_prev:
        if self.speed_limit_prev <= 0:
          events.add(EventName.speedLimitActive)
        elif self.speed_limit_prev > 0 and self._speed_limit > 0:
          events.add(EventName.speedLimitChanged)

  def update(self, long_enabled: bool, long_override: bool, v_ego: float, a_ego: float, v_cruise_cluster: float, speed_limit: float,
             speed_limit_final_last: float, has_speed_limit: bool, distance: float, events: Events, dt: float = DT_MDL,
             dash_ratio: float = 1.) -> None:
    self.long_enabled = long_enabled
    self.dash_ratio = dash_ratio
    self.dt = dt  # TOP (B-26): s since the last update
    self.v_ego = v_ego
    self.a_ego = a_ego

    self._has_speed_limit = has_speed_limit
    self._speed_limit = speed_limit
    self._speed_limit_final_last = speed_limit_final_last
    self._distance = distance

    self.update_params()
    self.update_calculations(v_cruise_cluster)

    # TOP (F-07): the limit preActive waits to confirm changed: presses held for the last one don't confirm this one (a +
    # meant for the last limit confirmed the next). Before the state machine, which takes them this same frame
    # And the driver has as long to confirm it as the one before: it was what was left of that one's time
    if self.state == SpeedLimitAssistState.preActive and self.speed_limit_changed:
      self._plus_hold = self._minus_hold = 0.
      self.pre_active_timer = int(PRE_ACTIVE_GUARD_PERIOD / DT_MDL)

    self._state_prev = self.state
    if self.pcm_op_long:
      self.is_enabled, self.is_active = self.update_state_machine_pcm_op_long()
    else:
      self.is_enabled, self.is_active = self.update_state_machine_non_pcm_long()

    self.update_events(events)

    # TOP (F-07): a confirmation starts with preActive, none held over from before it
    if self.state == SpeedLimitAssistState.preActive and self._state_prev != SpeedLimitAssistState.preActive:
      self._plus_hold = self._minus_hold = 0.

    # Update change tracking variables
    # TOP (B-20): the last limit seen, through a gap (see speed_limit_changed); none once the last one was dropped
    if self._speed_limit > 0.:
      self.speed_limit_prev = self._speed_limit
    elif not self._has_speed_limit:
      self.speed_limit_prev = 0.
    self.v_cruise_cluster_prev = self.v_cruise_cluster
    self.long_enabled_prev = self.long_enabled
    self.prev_target_set_speed_conv = self.target_set_speed_conv
    self.prev_v_cruise_cluster_conv = self.v_cruise_cluster_conv
    self.prev_speed_limit_final_last_conv = self.speed_limit_final_last_conv

    self.output_v_target = self.get_v_target_from_control()
    self.output_a_target = self.get_a_target_from_control()
    self.output_a_request = self.get_a_request_from_control()
    self._expire_holds(self.dt)

    self.frame += 1
