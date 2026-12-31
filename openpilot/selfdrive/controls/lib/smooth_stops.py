"""
Smooth Stops -- ported to TOP from sunnypilot (MIT License).
Original concept and implementation by SpysyWeeb (github.com/SpysyWeeb).

The smooth landing is produced entirely in longcontrol, at control rate, by feathering
the brake all the way down to a *true* standstill and only then handing off to the
standstill hold clamp. Gated behind the SmoothStops toggle: disabled means stock
longcontrol behavior (and stock radard lead selection).

TOP port fixes vs. upstream:
  1. Settle exit debounce: a one-frame should_stop flicker while still rolling used to
     drop to the raw PID for a frame (unfeathered jump) and reset the entry-anchored
     taper + anti-creep latch. Settle now needs SETTLE_RELEASE_FRAMES of should_stop=False
     to exit.
  2. Toggle changes are deferred until the car is between stops (never mid-settle or
     mid-hold), so flipping the toggle can't abruptly switch control laws.
  3. Approach guard: the stop margin is also enforced on the final approach, before the
     plan says should_stop. should_stop needs v_ego < 0.3 m/s, so the settle's lead floor
     used to arm only once the margin was already gone (Prius v rlogs: 1.2 m/s at a 2.0 m
     gap with the driver braking; creeping at 0.35-0.7 m/s down to 1.4 m with no input).
     Soft 3.0 m target capped at a comfortable decel, hard 1.0 m floor uncapped.
  4. Lead hold: a (nearly) stopped lead inside LEAD_HOLD_GAP means stop, whatever the plan's
     own should_stop says. Prius v rlog 00000543--30 on a -3 deg downhill: stopped 2.3 m back,
     the lead crept ~0.6 m, the plan asked +0.15 for under a second, the hold released and the
     car rolled at 0.4-0.6 m/s (gravity + creep beat the plan's small brake requests) from 3.1
     to 2.0 m until the driver braked; should_stop needs v_ego < 0.3, so the settle never
     came back. Now the hold stays while such a lead is close, and a crawl toward it that isn't
     slowing settles (the settle's anti-creep ratchet is closed-loop on v_ego, so a downhill
     can't win).
  5. Downhill: the approach guard may brake up to APPROACH_DOWNHILL_CAP harder on a downhill (the long MPC also
     stops further back there). 00000543--30 stopped 2.3 m back on -4 deg with the guard at its 2.0 cap; replaying
     12 stops on -4 deg, the closest stop went 1.82 -> 2.56 m (with the MPC's +1.0 m) and no case ended inside
     2.5 m. Cost: the weakest-brake cases land firmer (felt -2.1 -> -2.5); flat roads are unchanged.
  6. The guard's soft target (APPROACH_MARGIN 3.0) and the lead hold zone (LEAD_HOLD_GAP 3.5) are separate. Replaying
     12 stops, the 3.0 target stops closer (median 3.69 -> 3.25 m) with slightly softer landings and less guard time;
     the hold keeps 3.5 m so 00000543--30's lead creeping from 2.4 to ~3.05 m still doesn't release the hold.
     The hard 1.0 m floor is unchanged: no post-release collision in a 162-case seg 30 stress sweep (as with 3.5).
  7. The lead hold's speed thresholds scale with the downhill grade. Flat, a lead moving off at 0.15 m/s releases the
     hold (the PCM takes 1-3 s to move the car after a release, so a brief early release can't roll it); on a
     downhill (gravity rolls the car at once) it ramps to 0.6 m/s by ~3.4 deg, as before. 0000054f--8 (flat): the
     0.6 m/s hold waited 0.9 s for the vision lead's speed to climb, the wheels then turned 1.85 s later with the
     lead 7 m ahead. Replaying 14 logged releases: 5 of 12 normal launches were delayed (up to +0.9 s), now none;
     00000543--30 (-3 deg) still holds until the lead really leaves.
"""
import numpy as np

from opendbc.car.interfaces import ACCEL_MIN
from openpilot.common.params import Params
from openpilot.common.realtime import DT_CTRL

PARAMS_UPDATE_PERIOD = 1.0     # s, how often the toggle is re-read

# --- handoff to the hold clamp ---
STANDSTILL_SPEED = 0.05        # m/s, arm the stopping/hold clamp once the car is essentially stopped
STANDSTILL_HOLD_SPEED = 0.15   # m/s, ceiling for trusting CS.standstill -- never arm the hold above this

# --- the settle feather: a controlled deceleration to a true stop ---
STOP_KISS_DECEL = 0.12    # m/s^2, residual decel right at the stop
MIN_ENTRY_SPEED = 0.1     # m/s, floor on the latched entry speed (guards the taper division)
STOP_GAP_MARGIN = 3.0     # m, settle brakes to stop at least this far behind the lead
MIN_GAP_BUDGET = 0.15     # m, floor on the gap budget -- only guards the division
PROGRESS_EPS = 0.02       # m/s, speed drop (vs the running minimum) that counts as "still slowing"
ANTI_CREEP_RATE = 0.50    # m/s^2 added per second the car is NOT slowing (kills creep / held creep)
LEAD_CREEP_SPEED = 0.3    # m/s, a lead moving faster than this sets the pace -- ratchet stands down
URGENT_GAP = 2.0          # m, inside this gap budget the ratchet escalates faster
URGENT_RATE_MULT = 4.0    # ratchet-rate multiplier at gap -> 0, ramped in linearly from 1x at URGENT_GAP
SETTLE_JERK = 2.5         # m/s^3, smoothness of the settle pressure itself (plan braking is never feathered)
HOLD_RELEASE_FRAMES = 10  # frames of should_stop=False required to release the hold (0.1 s)
SETTLE_RELEASE_FRAMES = 5 # frames of should_stop=False required to leave settle while rolling (0.05 s)

# --- approach guard: the stop margin, enforced while still rolling (fix #3) ---
# The plan's start speed (v_desired) integrates its own a_target, so when the car under-delivers the brake request
# (TSS-P PCM at 2-4 m/s) the MPC believes the car is slower than it is and eases off; at crawl speed the hybrid's
# creep torque beats the plan's small requests and the car rolls on above should_stop's 0.3 m/s. The guard closes the
# loop on v_ego and the lead's dRel at control rate, with two levels so ordinary stops stay smooth:
#   soft: aim to stop APPROACH_MARGIN back (the same as the settle's STOP_GAP_MARGIN), asking at most a
#         speed-dependent comfortable decel for it
#   hard: keep STOP_HARD_MARGIN whatever it takes
APPROACH_MAX_SPEED = 6.0      # m/s, only the final approach; above this the MPC / FCW own collision avoidance
APPROACH_MARGIN = 3.0         # m, soft target behind the lead (fix #6)
APPROACH_COMFORT_BP = [0.5, 2.0]  # m/s
APPROACH_COMFORT_V = [0.6, 2.0]   # m/s^2, most braking the soft margin may ask for: firm while still rolling, gentle
                                  # near standstill, where the PCM over-delivers (~1.3x below 1 m/s) and a late stab jolts
APPROACH_DOWNHILL_BP = [0.02, 0.06]  # sin(grade): ~1.1 deg .. ~3.4 deg downhill
APPROACH_DOWNHILL_CAP = 0.5          # m/s^2 added to the cap above 2 m/s on a downhill (fix #5)
STOP_HARD_MARGIN = 1.0        # m, hard floor behind the lead
APPROACH_DELAY = 0.4          # s, PCM response lookahead: closing distance covered before the extra braking builds
APPROACH_JERK = 2.5           # m/s^3, onset / release rate while the soft margin is in charge
APPROACH_HARD_JERK = 5.0      # m/s^3, onset / release rate once the hard floor is in charge

# --- lead hold (fix #4) ---
LEAD_HOLD_GAP = 3.5           # m, lead hold zone; wider than APPROACH_MARGIN so a lead's small creep doesn't release (fix #6)
LEAD_HOLD_SPEED = 0.5         # m/s, while crawling: a lead slower than this inside LEAD_HOLD_GAP means stop (downhill)
LEAD_RELEASE_SPEED = 0.6      # m/s, while held: keep holding until the lead is faster than this (or past LEAD_HOLD_GAP).
                              # Downhill value; 00000543--30's 0.6 m creep on -3 deg peaked at 0.29
LEAD_HOLD_SPEED_FLAT = 0.1    # m/s, the same on a flat road / uphill: only a parked lead (vLeadK reads +-0.08) (fix #7)
LEAD_RELEASE_SPEED_FLAT = 0.15  # m/s, flat / uphill release: a lead that is moving off. Both ramp to the downhill values
                                # over APPROACH_DOWNHILL_BP
LEAD_STOP_MAX_SPEED = 1.0     # m/s, crawl speeds only; above this the approach guard owns the approach
LEAD_STOP_NOT_SLOWING = -0.2  # m/s^2, a crawl with aEgo above this isn't slowing (creep / downhill): settle it, latched.
                              # An ordinary approach is still braking here and stays with the approach guard

def read_smooth_stops_params(params: Params) -> bool:
  return bool(params.get_bool("SmoothStops"))


class SmoothStopController:
  """
  Owns the final approach to a stop, inside longcontrol (control rate, true v_ego).

  Stock: the moment should_stop goes true the state machine jumps to `stopping` and ramps
  the command toward stopAccel while the car is usually still rolling -> headbang.
  Here the car stays in a closed-loop settle feather until it's actually stopped:

    want_settle()  -- debounced "keep settling" (should_stop with exit hysteresis).
    settle()       -- entry-anchored taper down to the kiss, lead-aware floor, latched
                      anti-creep ratchet. Never softer than the plan's a_target.
    want_hold()    -- request the hold clamp only once v_ego <= STANDSTILL_SPEED.
    arm_hold()     -- fresh release debounce on every entry into `stopping`.
    hold_release() -- debounced hold exit.
    approach_guard() -- before settle: soft APPROACH_MARGIN (comfort-capped), hard STOP_HARD_MARGIN.
    lead_wants_stop() -- a (nearly) stopped lead inside LEAD_HOLD_GAP: keep the hold / settle a crawl that isn't slowing.
  """
  def __init__(self, params: Params | None = None):
    self.params = params if params is not None else Params()
    self.frame = 0
    self.enabled = read_smooth_stops_params(self.params)
    self._requested = self.enabled
    self._no_stop_frames = 0
    self._settling = False
    self._no_settle_frames = 0
    self.guarding = False
    self._guard_out: float | None = None
    self._lead_stop = False
    self.reset()

  @property
  def settling(self) -> bool:
    return self._settling

  def update_params(self, can_apply: bool = True) -> None:
    if self.frame % int(PARAMS_UPDATE_PERIOD / DT_CTRL) == 0:
      self._requested = read_smooth_stops_params(self.params)
    self.frame += 1
    # only switch control laws between stops (fix #2)
    if can_apply and self.enabled != self._requested:
      self.enabled = self._requested
      self.reset()

  def reset(self, keep_guard: bool = False) -> None:
    self._v_min = float("inf")
    self._stall_s = 0.0
    self._creep_decel = 0.0
    self._entry_v = 0.0
    self._entry_decel = 0.0
    self._settling = False
    self._no_settle_frames = 0
    if not keep_guard:
      self.guarding = False
      self._guard_out = None
      self._lead_stop = False

  def want_settle(self, should_stop: bool) -> bool:
    # fix #1: debounce the settle exit while rolling
    if should_stop:
      self._settling = True
      self._no_settle_frames = 0
    elif self._settling:
      self._no_settle_frames += 1
      if self._no_settle_frames >= SETTLE_RELEASE_FRAMES:
        self._settling = False
    return self._settling

  def want_hold(self, should_stop: bool, v_ego: float, standstill: bool) -> bool:
    return bool(should_stop and (v_ego <= STANDSTILL_SPEED or (standstill and v_ego <= STANDSTILL_HOLD_SPEED)))

  def arm_hold(self) -> None:
    self._no_stop_frames = 0

  def hold_release(self, should_stop: bool) -> bool:
    # NOT cleared by reset(): reset() runs every frame while holding
    if should_stop:
      self._no_stop_frames = 0
    else:
      self._no_stop_frames += 1
    return self._no_stop_frames >= HOLD_RELEASE_FRAMES

  def settle(self, a_target: float, v_ego: float, lead_distance: float, has_lead: bool, last_output: float,
             lead_speed: float = 0.0) -> float:
    # the settle's own lead floor takes over from the approach guard
    self.guarding = False
    self._guard_out = None
    # entry-anchored taper: fade the braking level we entered with down to the kiss as v -> 0
    if self._entry_v <= 0.0:
      self._entry_v = max(v_ego, MIN_ENTRY_SPEED)
      self._entry_decel = max(-last_output, STOP_KISS_DECEL)
    landing = STOP_KISS_DECEL + (self._entry_decel - STOP_KISS_DECEL) * min(v_ego / self._entry_v, 1.0)
    a_settle = -landing

    # lead-aware floor: brake hard enough to stop STOP_GAP_MARGIN short of the lead
    creep_rate = ANTI_CREEP_RATE
    if has_lead and lead_distance > 0.0:
      gap = max(lead_distance - STOP_GAP_MARGIN, MIN_GAP_BUDGET)
      a_settle = min(a_settle, -(v_ego * v_ego) / (2.0 * gap))
      urgency = max(0.0, min(1.0, 1.0 - gap / URGENT_GAP))
      creep_rate = ANTI_CREEP_RATE * (1.0 + urgency * (URGENT_RATE_MULT - 1.0))

    # anti-creep: latched ratchet while the car is NOT slowing. Latched (never released until
  # reset()) -- releasing on each sliver of progress limit-cycles against creep torque.
    if v_ego < self._v_min - PROGRESS_EPS:
      self._v_min = v_ego
      self._stall_s = 0.0
    elif not (has_lead and lead_speed > max(LEAD_CREEP_SPEED, v_ego)):  # stand down only for a lead pulling away
      self._stall_s += DT_CTRL
    self._creep_decel = max(self._creep_decel, creep_rate * self._stall_s)
    a_settle -= self._creep_decel

    a_settle = max(a_settle, ACCEL_MIN)

    # feather only the settle pressure
    step = SETTLE_JERK * DT_CTRL
    a_settle = min(max(a_settle, last_output - step), last_output + step)

    # never brake softer than the plan -- it owns collision avoidance
    return min(a_settle, a_target)

  def lead_wants_stop(self, v_ego: float, a_ego: float, lead_distance: float, has_lead: bool, lead_speed: float,
                      holding: bool, pitch: float = 0.0) -> bool:
    # fix #4: a (nearly) stopped lead inside the hold zone means stop
    # fix #7: "nearly stopped" is grade-dependent -- only a downhill rolls the car the moment the hold lets go
    downhill = -np.sin(pitch)
    release_speed = float(np.interp(downhill, APPROACH_DOWNHILL_BP, [LEAD_RELEASE_SPEED_FLAT, LEAD_RELEASE_SPEED]))
    hold_speed = float(np.interp(downhill, APPROACH_DOWNHILL_BP, [LEAD_HOLD_SPEED_FLAT, LEAD_HOLD_SPEED]))
    if not (self.enabled and has_lead and 0.0 < lead_distance < LEAD_HOLD_GAP) or lead_speed >= release_speed:
      self._lead_stop = False
      return False
    if holding:
      return True
    # rolling: only a crawl that isn't slowing (creep / downhill); latched until stopped or the lead leaves
    if v_ego < LEAD_STOP_MAX_SPEED and lead_speed < hold_speed and a_ego > LEAD_STOP_NOT_SLOWING:
      self._lead_stop = True
    return self._lead_stop

  @staticmethod
  def _closing_decel(closing: float, lead_distance: float, margin: float) -> float:
    # constant decel that brings the closing speed to 0 by `margin` behind the lead
    gap = max(lead_distance - margin - closing * APPROACH_DELAY, MIN_GAP_BUDGET)
    return -(closing * closing) / (2.0 * gap)

  def approach_guard(self, a_cmd: float, v_ego: float, lead_distance: float, has_lead: bool, last_output: float,
                     lead_speed: float = 0.0, pitch: float = 0.0) -> float:
    # fix #3: the settle's lead floor, applied while still rolling in pid. Only ever adds braking.
    prev = self._guard_out
    a_out = a_cmd
    jerk = APPROACH_JERK
    closing = v_ego - max(lead_speed, 0.0)
    if has_lead and lead_distance > 0.0 and v_ego <= APPROACH_MAX_SPEED and closing > 0.0:
      downhill = float(np.interp(-np.sin(pitch), APPROACH_DOWNHILL_BP, [0.0, APPROACH_DOWNHILL_CAP]))
      comfort = float(np.interp(v_ego, APPROACH_COMFORT_BP, [APPROACH_COMFORT_V[0], APPROACH_COMFORT_V[1] + downhill]))
      a_soft = max(self._closing_decel(closing, lead_distance, APPROACH_MARGIN), -comfort)
      a_hard = self._closing_decel(closing, lead_distance, STOP_HARD_MARGIN)
      a_need = max(min(a_soft, a_hard), ACCEL_MIN)
      if a_hard < a_soft:
        jerk = APPROACH_HARD_JERK
      if a_need < a_cmd:
        a_out = max(a_need, min(a_cmd, last_output) - jerk * DT_CTRL)

    # release is rate-limited too, so the brake doesn't snap back to the plan's softer request
    if prev is not None and a_out > prev:
      a_out = min(a_out, prev + jerk * DT_CTRL)

    self.guarding = a_out < a_cmd
    self._guard_out = a_out if self.guarding else None
    return a_out
