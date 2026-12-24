from opendbc.car.structs import car
from openpilot.cereal import custom
from openpilot.common.params import Params
from openpilot.common.realtime import DT_CTRL
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib.longcontrol import LongControl, LongCtrlState, long_control_state_trans, \
                                                         START_STOP_CONFIRM_TIME, START_WINDOW_SPEED, START_WINDOW_TIME, \
                                                         STANDSTILL_DECEL_RATE


class TestLongControlStateTransition(OpenpilotTestCase):

  def test_stay_stopped(self):
    active = True
    current_state = LongCtrlState.stopping
    next_state = long_control_state_trans(active, current_state,
                             should_stop=True, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(active, current_state,
                             should_stop=False, brake_pressed=True, cruise_standstill=False)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=True)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.pid
    active = False
    next_state = long_control_state_trans(active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.off

  def test_engage(self):
    active = True
    current_state = LongCtrlState.off
    next_state = long_control_state_trans(active, current_state,
                             should_stop=True, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(active, current_state,
                             should_stop=False, brake_pressed=True, cruise_standstill=False)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=True)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.pid


class TestStartDebounce(OpenpilotTestCase):
  """TOP: ToyotaTune start debounce -- a should_stop flicker right after leaving the hold must not re-enter it"""

  def _loc(self, toyota_tune=True, smooth=False):
    params = Params()
    params.put_bool("ToyotaTune", toyota_tune)
    params.put_bool("SmoothStops", smooth)
    CP = car.CarParams.new_message()
    CP.longitudinalTuning.kiBP = [0.]
    CP.longitudinalTuning.kiV = [0.]
    CP.stopAccel = -2.0
    return LongControl(CP)

  def _run(self, loc, should_stop, frames, a_target=0.2, v_ego=0.0):
    CS = car.CarState.new_message(vEgo=v_ego, aEgo=0., standstill=v_ego < 0.01)
    out = 0.
    for _ in range(frames):
      out = loc.update(True, CS, a_target, should_stop, (-3.5, 2.0))
    return out

  def _start(self, loc, release_frames=1):
    self._run(loc, True, 200)
    assert loc.long_control_state == LongCtrlState.stopping
    self._run(loc, False, release_frames)
    assert loc.long_control_state == LongCtrlState.pid

  def test_flicker_after_start_stays_in_pid(self):
    for smooth in (False, True):
      loc = self._loc(smooth=smooth)
      self._start(loc, release_frames=10 if smooth else 1)
      # Prius v rlog pattern: 0.3 s / 0.3 s / 0.2 s should_stop bursts between short releases
      for burst in (30, 29, 20, 5):
        out = self._run(loc, True, burst)
        assert loc.long_control_state == LongCtrlState.pid, smooth
        assert abs(out - 0.2) < 1e-6  # the plan's positive request survives the burst
        self._run(loc, False, 10)

  def test_persistent_stop_reenters_hold(self):
    loc = self._loc()
    self._start(loc)
    confirm = int(START_STOP_CONFIRM_TIME / DT_CTRL)
    self._run(loc, True, confirm - 1)
    assert loc.long_control_state == LongCtrlState.pid
    self._run(loc, True, 1)
    assert loc.long_control_state == LongCtrlState.stopping

  def test_no_debounce_without_toyota_tune(self):
    loc = self._loc(toyota_tune=False)
    self._start(loc)
    self._run(loc, True, 1)
    assert loc.long_control_state == LongCtrlState.stopping

  def test_window_ends_once_rolling(self):
    loc = self._loc()
    self._start(loc)
    self._run(loc, False, 1, v_ego=START_WINDOW_SPEED + 0.5)
    self._run(loc, True, 1, v_ego=START_WINDOW_SPEED + 0.5)
    assert loc.long_control_state == LongCtrlState.stopping

  def test_window_ends_after_timeout(self):
    loc = self._loc()
    self._start(loc)
    self._run(loc, False, int(START_WINDOW_TIME / DT_CTRL) + 1)
    self._run(loc, True, 1)
    assert loc.long_control_state == LongCtrlState.stopping


class TestStandstillHold(OpenpilotTestCase):
  """TOP: at standstill the hold ramps at least STANDSTILL_DECEL_RATE. Corolla TSS2 hybrid rlog 00000030--5: the
  0.03 m/s^2/s stopping rate held -0.39..-0.6 for 7 s after the wheels read 0 and the creep moved the car 0.3-0.8 m"""

  def _loc(self, rate):
    params = Params()
    params.put_bool("ToyotaTune", False)
    params.put_bool("SmoothStops", False)
    CP = car.CarParams.new_message()
    CP.longitudinalTuning.kiBP = [0.]
    CP.longitudinalTuning.kiV = [0.]
    CP.stopAccel = -2.0
    loc = LongControl(CP, custom.CarParamsTOP.new_message(stoppingDecelRate=rate))
    loc.long_control_state = LongCtrlState.stopping
    loc.last_output_accel = -0.39  # the hold the 00000030--5 stop started from
    return loc

  def _run(self, loc, standstill, seconds):
    CS = car.CarState.new_message(vEgo=0.0 if standstill else 0.1, aEgo=0., standstill=standstill)
    out = 0.
    for _ in range(round(seconds / DT_CTRL)):
      out = loc.update(True, CS, -0.05, True, (-3.5, 2.0))
    return out

  def test_rolling_keeps_the_car_rate(self):
    out = self._run(self._loc(0.03), False, 1.0)
    assert abs(out - (-0.39 - 0.03)) < 1e-3

  def test_standstill_firms_up_fast(self):
    loc = self._loc(0.03)
    assert self._run(loc, True, 0.25) <= -0.6  # 00000030--5's creep only stopped at ~-0.6
    assert self._run(loc, True, 1.5) <= loc.CP.stopAccel  # 1.75 s in all
    assert self._run(loc, True, 5.0) >= loc.CP.stopAccel - STANDSTILL_DECEL_RATE * DT_CTRL

  def test_faster_car_rate_is_kept(self):
    out = self._run(self._loc(2.0), True, 0.5)
    assert abs(out - (-0.39 - 2.0 * 0.5)) < 1e-3


class TestSmoothStopsApproachGuard(OpenpilotTestCase):
  """TOP: Smooth Stops guards the stop margin on the approach, before should_stop arms the settle:
  a soft APPROACH_MARGIN capped at a speed-dependent comfortable decel, and a hard STOP_HARD_MARGIN floor"""

  def _loc(self, smooth=True):
    params = Params()
    params.put_bool("ToyotaTune", True)
    params.put_bool("SmoothStops", smooth)
    CP = car.CarParams.new_message()
    CP.longitudinalTuning.kiBP = [0.]
    CP.longitudinalTuning.kiV = [0.]
    CP.stopAccel = -2.0
    return LongControl(CP)

  def _step(self, loc, v_ego, a_target, lead_distance, has_lead=True, lead_speed=0.0, frames=1, pitch=0.0):
    CS = car.CarState.new_message(vEgo=v_ego, aEgo=a_target, standstill=False)
    out = 0.
    for _ in range(frames):
      out = loc.update(True, CS, a_target, False, (-3.5, 2.0), lead_distance, has_lead, lead_speed, pitch)
    return out

  def test_soft_margin_is_comfort_capped(self):
    # Prius v rlog, 0.6 s before the driver braked: 2.37 m/s at a 4.0 m gap, plan only asking -1.5.
    # The soft margin wants far more, but asks no more than the comfort cap at this speed (2.0 m/s^2).
    loc = self._loc()
    out = self._step(loc, 2.37, -1.5, 4.0, frames=100)
    assert loc.long_control_state == LongCtrlState.pid
    assert -2.0 - 1e-6 <= out < -1.95

  def test_downhill_raises_comfort_cap(self):
    # same approach on a -4 deg downhill (00000543--30): the cap above 2 m/s goes 2.0 -> 2.5; a mild slope barely moves it
    loc = self._loc()
    out = self._step(loc, 2.37, -1.5, 4.0, frames=100, pitch=-0.07)
    assert -2.5 - 1e-6 <= out < -2.45
    loc = self._loc()
    out = self._step(loc, 2.37, -1.5, 4.0, frames=100, pitch=-0.01)
    assert -2.0 - 1e-6 <= out < -1.95
    loc = self._loc()
    out = self._step(loc, 2.37, -1.5, 4.0, frames=100, pitch=0.07)  # uphill: unchanged
    assert -2.0 - 1e-6 <= out < -1.95

  def test_hard_margin_brakes_as_hard_as_needed(self):
    loc = self._loc()
    out = self._step(loc, 2.37, -1.5, 2.0, frames=100)
    assert out < -3.4

  def test_gentle_near_standstill(self):
    # slowing at 0.45 m/s close to the lead (still braking, so the lead hold leaves it to the guard): gently
    loc = self._loc()
    out = self._step(loc, 0.45, -0.3, 3.2, frames=100)
    assert -0.61 < out < -0.55
    # creeping at 0.45 m/s just outside the lead hold (Prius v rlog 00000533--1): aim APPROACH_MARGIN back
    loc = self._loc()
    out = self._step(loc, 0.45, -0.1, 3.6, frames=100)
    assert -0.3 < out < -0.2

  def test_guard_onset_is_rate_limited(self):
    loc = self._loc()
    self._step(loc, 2.37, -1.5, 30.0, frames=10)  # far lead: no guard yet
    out = self._step(loc, 2.37, -1.5, 4.0)  # lead suddenly close (e.g. radar glitch)
    assert -1.5 - 0.03 < out < -1.5

  def test_guard_release_is_rate_limited(self):
    loc = self._loc()
    braking = self._step(loc, 2.37, -1.5, 4.0, frames=100)
    assert braking < -1.95
    out = self._step(loc, 2.37, -1.5, 4.0, has_lead=False)  # lead lost (radar dropout)
    assert braking < out <= braking + 0.026
    out = self._step(loc, 2.37, -1.5, 4.0, has_lead=False, frames=100)
    assert abs(out - -1.5) < 1e-6  # back on the plan once released

  def test_guard_never_softer_than_plan(self):
    loc = self._loc()
    out = self._step(loc, 2.0, -3.0, 20.0, frames=50)
    assert abs(out - -3.0) < 1e-6

  def test_guard_inactive_cases(self):
    cases = [
      {'smooth': False, 'v_ego': 2.37, 'lead_distance': 4.0},                      # toggle off: stock
      {'smooth': True, 'v_ego': 2.37, 'lead_distance': 4.0, 'has_lead': False},    # no lead
      {'smooth': True, 'v_ego': 8.0, 'lead_distance': 10.0},                       # above the final-approach speed
      {'smooth': True, 'v_ego': 2.37, 'lead_distance': 4.0, 'lead_speed': 2.0},    # lead nearly as fast: room to match it
      {'smooth': True, 'v_ego': 2.0, 'lead_distance': 4.0, 'lead_speed': 2.5},     # lead pulling away
      {'smooth': True, 'v_ego': 2.0, 'lead_distance': 12.0},                       # plenty of room
    ]
    for c in cases:
      loc = self._loc(smooth=c.pop('smooth'))
      out = self._step(loc, c.pop('v_ego'), -1.0, c.pop('lead_distance'), frames=50, **c)
      assert abs(out - -1.0) < 1e-6, c


class TestSmoothStopsLeadHold(OpenpilotTestCase):
  """TOP: a (nearly) stopped lead inside the hold zone means stop: keep the hold, settle a crawl toward it.
  Prius v rlog 00000543--30: held 2.3-3.1 m behind a lead that crept ~0.6 m on a -3 deg downhill; the plan asked +0.15
  for under a second, the hold released and the car rolled at 0.4-0.6 m/s toward the stopped lead until the driver braked.
  "Nearly stopped" scales with the downhill grade (fix #7): flat, only a parked lead holds, so launches aren't delayed
  (0000054f--8: the downhill-sized threshold held a flat launch 0.9 s while the lead drove off)."""
  DOWNHILL = -0.07  # rad, ~-4 deg (00000543--30)

  def _loc(self, smooth=True):
    params = Params()
    params.put_bool("ToyotaTune", True)
    params.put_bool("SmoothStops", smooth)
    CP = car.CarParams.new_message()
    CP.longitudinalTuning.kiBP = [0.]
    CP.longitudinalTuning.kiV = [0.]
    CP.stopAccel = -2.0
    return LongControl(CP)

  def _step(self, loc, v_ego, a_target, should_stop, lead_distance, has_lead=True, lead_speed=0.0, frames=1, a_ego=0., pitch=0.):
    CS = car.CarState.new_message(vEgo=v_ego, aEgo=a_ego, standstill=v_ego < 0.01)
    out = 0.
    for _ in range(frames):
      out = loc.update(True, CS, a_target, should_stop, (-3.5, 2.0), lead_distance, has_lead, lead_speed, pitch)
    return out

  def _held(self, smooth=True, pitch=0.):
    loc = self._loc(smooth)
    self._step(loc, 0.0, -0.5, True, 2.5, frames=50, pitch=pitch)
    assert loc.long_control_state == LongCtrlState.stopping
    return loc

  def test_hold_kept_for_creeping_close_lead_downhill(self):
    loc = self._held(pitch=self.DOWNHILL)
    # the plan wants to go, the lead barely moved: on a downhill the hold stays
    self._step(loc, 0.0, 0.15, False, 3.1, lead_speed=0.3, frames=200, pitch=self.DOWNHILL)
    assert loc.long_control_state == LongCtrlState.stopping

  def test_flat_launch_is_not_held(self):
    # flat: a lead moving off at 0.3 m/s releases the hold as soon as the plan wants to go (0000054f--8)
    loc = self._held()
    self._step(loc, 0.0, 0.2, False, 3.1, lead_speed=0.3, frames=20)
    assert loc.long_control_state == LongCtrlState.pid

  def test_flat_parked_lead_keeps_hold(self):
    # flat: a parked lead (vLeadK noise) still keeps the hold through a plan flicker
    loc = self._held()
    self._step(loc, 0.0, 0.15, False, 3.1, lead_speed=0.05, frames=200)
    assert loc.long_control_state == LongCtrlState.stopping

  def test_mild_downhill_ramps_release_speed(self):
    # -2 deg (sin 0.035): the release speed is between the flat 0.15 and the downhill 0.6 (~0.32 m/s)
    for lead_speed, state in ((0.25, LongCtrlState.stopping), (0.45, LongCtrlState.pid)):
      loc = self._held(pitch=-0.035)
      self._step(loc, 0.0, 0.2, False, 3.1, lead_speed=lead_speed, frames=20, pitch=-0.035)
      assert loc.long_control_state == state, lead_speed

  def test_hold_released_once_the_lead_leaves(self):
    for pitch in (0., self.DOWNHILL):
      for kw in ({'lead_distance': 3.1, 'lead_speed': 1.2}, {'lead_distance': 4.0, 'lead_speed': 0.3}):
        loc = self._held(pitch=pitch)
        self._step(loc, 0.0, 0.3, False, frames=20, pitch=pitch, **kw)
        assert loc.long_control_state == LongCtrlState.pid, (pitch, kw)

  def test_crawl_toward_stopped_lead_settles(self):
    # flat: a parked lead (00000533--1 creep); downhill: a lead that reads 0.2 m/s (00000543--30)
    for lead_speed, pitch in ((0.0, 0.), (0.2, self.DOWNHILL)):
      loc = self._loc()
      self._step(loc, 2.0, -0.5, False, 20.0, frames=20, pitch=pitch)
      assert loc.long_control_state == LongCtrlState.pid and not loc.smooth.settling
      # rolling at 0.5 m/s toward a lead 2.9 m ahead; the plan only asks -0.1 and the car isn't slowing
      out = self._step(loc, 0.5, -0.1, False, 2.9, lead_speed=lead_speed, frames=100, pitch=pitch)
      assert loc.smooth.settling, (lead_speed, pitch)
      assert out < -1.0  # closed loop on v_ego: the anti-creep ratchet keeps escalating while the car doesn't slow

  def test_flat_crawl_behind_moving_lead_stays_with_the_guard(self):
    # flat: following a lead that is itself creeping at 0.2 m/s is the approach guard's job, not a settle
    loc = self._loc()
    self._step(loc, 2.0, -0.5, False, 20.0, frames=20)
    self._step(loc, 0.4, -0.1, False, 3.2, lead_speed=0.2, frames=50)
    assert not loc.smooth.settling

  def test_hold_zone_is_wider_than_soft_target(self):
    # the lead hold zone (3.5 m) is wider than the guard's soft target (3.0 m): a crawl 3.2 m back still settles
    loc = self._loc()
    self._step(loc, 2.0, -0.5, False, 20.0, frames=20)
    self._step(loc, 0.45, -0.1, False, 3.2, frames=20)
    assert loc.smooth.settling

  def test_braking_approach_stays_with_the_guard(self):
    # an ordinary approach is still slowing at this point: no settle, the approach guard's gentler landing stays
    loc = self._loc()
    self._step(loc, 2.0, -0.5, False, 20.0, frames=20, pitch=self.DOWNHILL)
    self._step(loc, 0.8, -0.8, False, 3.3, lead_speed=0.1, frames=50, a_ego=-0.9, pitch=self.DOWNHILL)
    assert not loc.smooth.settling

  def test_crawl_settle_is_latched(self):
    # once a crawl is caught, the settle's braking (car now slowing) must not hand it straight back
    loc = self._loc()
    self._step(loc, 2.0, -0.5, False, 20.0, frames=20, pitch=self.DOWNHILL)
    self._step(loc, 0.6, -0.1, False, 2.9, lead_speed=0.2, frames=20, a_ego=0.2, pitch=self.DOWNHILL)
    assert loc.smooth.settling
    self._step(loc, 0.5, -0.1, False, 2.9, lead_speed=0.2, frames=50, a_ego=-0.8, pitch=self.DOWNHILL)
    assert loc.smooth.settling

  def test_lead_hold_inactive_cases(self):
    for kw in ({'smooth': False}, {'has_lead': False}):
      smooth = kw.pop('smooth', True)
      loc = self._held(smooth)
      self._step(loc, 0.0, 0.15, False, 3.1, lead_speed=0.3, frames=20, **kw)
      assert loc.long_control_state == LongCtrlState.pid, (smooth, kw)
    loc = self._loc()
    self._step(loc, 1.5, -0.1, False, 3.1, lead_speed=0.2, frames=50)  # above crawl speed: the approach guard's job
    assert not loc.smooth.settling
