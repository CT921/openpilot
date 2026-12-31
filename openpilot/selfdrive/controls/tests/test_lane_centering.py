import math

import numpy as np

from openpilot.common.test import OpenpilotTestCase

import openpilot.cereal.messaging as messaging
from openpilot.cereal import log
from openpilot.selfdrive.controls.lib import lane_centering as lc
from openpilot.selfdrive.controls.lib.lane_centering import LaneCentering

X = np.linspace(0.0, 120.0, 33)
V = 20.0


def model(plan_y=0.0, left=-1.6, right=1.6, probs=(0.95, 0.95), lane_change=log.LaneChangeState.off, stds=(0.06, 0.06),
          edges=(-6.0, 6.0), edge_stds=(0.5, 0.5), curvature=0.0):
  """Lane of this curvature, lines at left/right (y right positive), plan parallel at plan_y, road edges at edges."""
  msg = messaging.new_message('modelV2')
  md = msg.modelV2
  lines = md.init('laneLines', 4)
  for line, y in zip(lines, (left - 3.2, left, right, right + 3.2), strict=True):
    line.x, line.y = X.tolist(), (y + curvature * X ** 2 / 2).tolist()
  md.laneLineProbs = [0.1, probs[0], probs[1], 0.1]
  md.laneLineStds = [0.3, stds[0], stds[1], 0.3]
  md.position.x, md.position.y = X.tolist(), (plan_y + curvature * X ** 2 / 2).tolist()
  road_edges = md.init('roadEdges', 2)
  for edge, y in zip(road_edges, edges, strict=True):
    edge.x, edge.y = X.tolist(), [y] * len(X)
  md.roadEdgeStds = list(edge_stds)
  md.meta.laneChangeState = lane_change
  return md


def settle(L, md, v=V, pressed=False, enabled=True, secs=3.0):
  for k in range(int(secs / 0.01)):
    out = L.update(enabled, md, k % 5 == 0, v, pressed)
  return out


def settle_full(L, md, model_curvature=0.0, measured=None, v=V, secs=3.0, lat_delay=0.4):
  """With the measured curvature (default: the car follows the command at once), the model's curvature, the delay."""
  out = 0.0
  for k in range(int(secs / 0.01)):
    curvature = model_curvature + out if measured is None else measured
    out = L.update(True, md, k % 5 == 0, v, False, curvature, model_curvature, lat_delay)
  return out


def proportional(offset, v=V):
  dist = v * lc.LOOKAHEAD_T
  return lc.WEIGHT * 2.0 * (abs(offset) - lc.DEADBAND) / dist ** 2

# the car 0.4 m left of the lane centre, the plan holding it there
OFF_CENTRE = {"plan_y": 0.0, "left": -1.2, "right": 2.0}


class TestLaneCentering(OpenpilotTestCase):
  def test_plan_left_of_centre_steers_right_and_the_integral_adds(self):
    L = LaneCentering()
    out = settle(L, model(plan_y=-0.3), secs=1.0)
    assert out > 0.0
    assert np.isclose(L.offset, -0.3)
    later = settle(L, model(plan_y=-0.3), secs=4.0)
    assert later > proportional(0.3) * 1.3  # the offset persisted: the integral has added to it
    assert later * V ** 2 <= lc.MAX_LAT_ACCEL + 1e-9


  def test_centred_plan_does_nothing(self):
    assert settle(LaneCentering(), model(plan_y=0.0)) == 0.0


  def test_capped_and_faded_in(self):
    L = LaneCentering()
    md = model(plan_y=-1.5)
    first = L.update(True, md, True, V, False)
    assert 0.0 < first * V ** 2 <= lc.MAX_LAT_JERK * 0.01 + 1e-9
    assert np.isclose(settle(L, md) * V ** 2, lc.MAX_LAT_ACCEL)


  def test_off_in_lane_change_override_faint_lines_and_low_speed(self):
    assert settle(LaneCentering(), model(plan_y=-0.6, lane_change=log.LaneChangeState.laneChangeStarting)) == 0.0
    assert settle(LaneCentering(), model(plan_y=-0.6), pressed=True) == 0.0
    assert settle(LaneCentering(), model(plan_y=-0.6), enabled=False) == 0.0
    assert settle(LaneCentering(), model(plan_y=-0.6, probs=(0.4, 0.45))) == 0.0
    assert settle(LaneCentering(), model(plan_y=-0.6), v=5.0) == 0.0
    # both lines clear but far too wide apart (a split): leave it to the model
    assert settle(LaneCentering(), model(plan_y=-0.6, left=-2.6, right=2.6)) == 0.0


  def test_override_fades_out_and_clears_the_integral(self):
    L = LaneCentering()
    on = settle(L, model(plan_y=-0.6))
    after = L.update(True, model(plan_y=-0.6), True, V, True)
    assert 0.0 < after < on
    assert L.integral == 0.0


  def test_integral_leaks_away_once_the_plan_is_centred(self):
    L = LaneCentering()
    settle(L, model(plan_y=-0.4), secs=6.0)
    held = L.integral
    assert held > 0.0
    settle(L, model(plan_y=0.0), secs=lc.LEAK_T + lc.PROPORTIONAL_TC)  # the smoothed proportional part adds for ~1 s
    assert 0.0 <= L.integral < held * 0.45


  def test_one_line_opens_up_centre_stays_half_a_lane_from_the_other(self):
    L = LaneCentering()
    settle(L, model(plan_y=0.0, left=-1.6, right=1.6), secs=20.0)  # learns a 3.2 m lane
    assert np.isclose(L.lane_width, 3.2, atol=0.01)
    # right line fades and moves out (a turn bay); the plan drifts toward the left line
    out = settle(L, model(plan_y=-0.3, left=-1.6, right=2.6, probs=(0.95, 0.4)))
    assert np.isclose(L.offset, -0.3, atol=1e-6)  # centre still 1.6 m from the left line
    assert out > 0.0


  def test_not_in_alleys_and_slow_streets(self):
    # 40 km/h: below the 45-60 km/h ramp
    assert settle(LaneCentering(), model(plan_y=-0.6), v=40 / 3.6) == 0.0
    # a narrow street lane (2.5 m): learned, then left to the model
    L = LaneCentering()
    out = settle(L, model(plan_y=-0.4, left=-1.25, right=1.25), secs=20.0)
    assert L.lane_width < 2.6 and out == 0.0


  def test_unsure_lane_lines_count_less(self):
    sure = settle(LaneCentering(), model(plan_y=-0.3), secs=1.0)
    assert sure > 0.0
    assert settle(LaneCentering(), model(plan_y=-0.3, stds=(0.35, 0.35)), secs=1.0) == 0.0




  def test_limits_change_nothing_while_the_car_isnt_heading_back(self):
    plain = settle(LaneCentering(), model(**OFF_CENTRE), secs=1.0)
    L = LaneCentering()
    assert np.isclose(settle_full(L, model(**OFF_CENTRE), secs=1.0), plain)
    assert L.recovery == 1.0 and L.edge == 1.0 and not L.held


  def test_held_wheel_stops_the_integral(self):
    # the model asks for 0.2 m/s^2 to the right, the command for more, the wheel stays straight
    held = LaneCentering()
    settle_full(held, model(**OFF_CENTRE), model_curvature=0.2 / V ** 2, measured=0.0, secs=3.0)
    turning = LaneCentering()
    settle_full(turning, model(**OFF_CENTRE), model_curvature=0.2 / V ** 2, secs=3.0)
    assert held.held and not turning.held
    assert turning.integral > 0.0 and held.integral < 0.05 * turning.integral  # one step before the first command


  def test_no_more_push_when_the_car_already_heads_back(self):
    L = LaneCentering()
    settle_full(L, model(**OFF_CENTRE), measured=0.0, secs=2.0)
    full = L.target
    # already turning right at 0.6 m/s^2: its path crosses the centre within the next 1.5 s
    L = LaneCentering()
    settle_full(L, model(**OFF_CENTRE), model_curvature=0.6 / V ** 2, measured=0.6 / V ** 2, secs=2.0)
    assert full > 0.0 and L.recovery < 0.5 and L.target < 0.5 * full


  def test_not_toward_a_road_edge_the_body_is_already_close_to(self):
    # a barrier 0.35 m from the car's right side (body half width 0.95), 0.7 m inside the lane: some
    barrier = dict(OFF_CENTRE, edges=(-6.0, 1.3), edge_stds=(0.5, 0.1))
    L = LaneCentering()
    out = settle_full(L, model(**barrier), secs=3.0)
    assert L.edge < 1.0 and out < settle_full(LaneCentering(), model(**OFF_CENTRE), secs=3.0)
    # right at it: nothing toward it at all
    L = LaneCentering()
    assert settle_full(L, model(**dict(OFF_CENTRE, edges=(-6.0, 1.1), edge_stds=(0.5, 0.1))), secs=3.0) == 0.0 and L.edge == 0.0
    # the same edge but the model unsure of it, or on the other side: no limit
    L = LaneCentering()
    settle_full(L, model(**dict(OFF_CENTRE, edges=(-6.0, 1.1), edge_stds=(0.5, 0.5))), secs=1.0)
    assert L.edge == 1.0
    L = LaneCentering()
    settle_full(L, model(**dict(OFF_CENTRE, edges=(-1.1, 6.0), edge_stds=(0.1, 0.5))), secs=1.0)
    assert L.edge == 1.0


  def test_proportional_part_follows_the_offset_smoothly(self):
    L = LaneCentering()
    settle(L, model(plan_y=-0.3), secs=lc.PROPORTIONAL_TC)
    assert 0.55 * proportional(0.3) < L.proportional < 0.7 * proportional(0.3)  # 1 - 1/e after one time constant
    # the offset flips +-0.1 m every model frame (lane lines far out jump): the correction hardly moves
    L = LaneCentering()
    for k in range(300):
      L.update(True, model(plan_y=0.1 if (k // 5) % 2 else -0.1), k % 5 == 0, V, False)
    assert abs(L.curvature) * V ** 2 < 0.01


class TestGoingRoundSomething(OpenpilotTestCase):
  """The model moves over for a truck, a parked car: the correction lets go instead of pulling the car back"""
  def driven(self, usual=0.0, curvature=0.0, secs=20.0):
    L = LaneCentering()
    settle(L, model(plan_y=usual, curvature=curvature), secs=secs)
    return L

  def test_lets_go_either_way_and_centres_again_afterwards(self):
    for side in (1.0, -1.0):
      L = self.driven()
      for _ in range(3):
        settle(L, model(plan_y=0.6 * side), secs=1.0)
        assert L.kept == 0.0 and L.curvature == 0.0
      settle(L, model(plan_y=0.0), secs=0.5)
      assert L.kept == 1.0
      assert abs(L.curvature) * V ** 2 < 0.02  # nothing piled up meanwhile: no swing past the centre
      # not off for good: half as far off is within what it corrects
      assert settle(L, model(plan_y=-0.15), secs=2.0) > 0.0

  def test_the_integral_lets_go_too_and_is_back_afterwards(self):
    # a model usually left of the centre, held off by the integral, goes round something on its left
    L = self.driven(usual=-0.3)
    held = L.integral
    assert held * V ** 2 > 0.05 and L.curvature > 0.0
    settle(L, model(plan_y=0.4), secs=2.0)
    assert L.kept == 0.0 and L.curvature == 0.0
    assert 0.5 * held < L.integral < held
    assert settle(L, model(plan_y=-0.3), secs=2.0) > 0.5 * held

  def test_a_model_that_stays_off_centre_is_centred_after_a_while(self):
    L = self.driven()
    assert settle(L, model(plan_y=-0.5), secs=5.0) == 0.0
    assert settle(L, model(plan_y=-0.5), secs=40.0) * V ** 2 > 0.2

  def test_a_slow_drift_is_corrected_all_along(self):
    L = self.driven()
    for k in range(1, 41):  # 0.4 m over 40 s
      settle(L, model(plan_y=-0.01 * k), secs=1.0)
      assert L.kept == 1.0
    assert L.curvature > 0.0

  def test_cutting_a_curve_is_no_reason_to_let_go(self):
    for side in (1.0, -1.0):
      bend = side * 0.5 / V ** 2  # 0.5 m/s^2: 1 m sideways by the aim point
      L = self.driven(curvature=bend)
      assert settle(L, model(plan_y=0.9 * side, curvature=bend), secs=0.5) * side < 0.0 and L.kept == 1.0
      # nor is running wide by a share of the bend
      L = self.driven(curvature=bend)
      assert settle(L, model(plan_y=-0.4 * side, curvature=bend), secs=0.5) * side > 0.0 and L.kept == 1.0
      # to the outside it isn't cutting: more than the curve explains lets go, though not for long in a curve this sharp
      L = self.driven(curvature=bend)
      settle(L, model(plan_y=-0.8 * side, curvature=bend), secs=0.5)
      assert L.kept < 0.1 and not L.around
      # going round something as a curve begins: from there on it counts as cutting it
      L = self.driven()
      settle(L, model(plan_y=0.6 * side), secs=1.0)
      assert L.around
      settle(L, model(plan_y=0.6 * side, curvature=bend), secs=0.1)
      assert not L.around and L.kept == 1.0

  def test_a_nearly_straight_road_is_no_curve(self):
    for side in (1.0, -1.0):
      bend = side * 0.1 / V ** 2  # 0.2 m by the aim point
      L = self.driven(curvature=bend)
      settle(L, model(plan_y=0.6 * side, curvature=bend), secs=2.0)
      assert L.kept == 0.0 and L.curvature == 0.0

  def test_not_held_as_going_round_something_right_after_a_curve(self):
    bend = 0.6 / V ** 2
    L = self.driven(curvature=bend)
    settle(L, model(plan_y=-0.35), secs=1.0)
    assert not L.around and 0.0 < L.kept < 1.0
    settle(L, model(plan_y=-0.35), secs=1.5)
    assert L.around and L.kept == 0.0

  def test_drifting_with_a_line_that_opens_up_is_corrected(self):
    # both lines still clear, the right one 0.7 m out: within a normal lane's width, wider than this one
    L = self.driven()
    assert settle(L, model(plan_y=-0.3, right=2.3), secs=0.5) > 0.0 and L.kept == 1.0

  def test_the_usual_offset_is_learned_anew_after_a_break(self):
    # after an override, a lane change, a stretch without lines or a slow one the lane may be another
    for pause in ({"pressed": True}, {"md": model(lane_change=log.LaneChangeState.laneChangeStarting)}, {"enabled": False},
                  {"md": model(probs=(0.1, 0.1)), "secs": 1.5}, {"v": 5.0, "secs": 1.5}):
      L = self.driven()
      settle(L, model(plan_y=0.6), secs=0.5)
      assert L.around
      settle(L, **{"md": model(), "secs": 0.2, **pause})
      assert L.usual is None and not L.around
      assert settle(L, model(plan_y=-0.5), secs=1.0) > 0.0 and L.kept == 1.0
    # half a second without lines isn't a break, however often
    L = self.driven()
    for _ in range(4):
      settle(L, model(), secs=0.5)
      settle(L, model(probs=(0.1, 0.1)), secs=0.5)
    settle(L, model(plan_y=-0.6), secs=1.0)
    assert L.kept == 0.0

  def test_no_road_edge_limit_on_a_correction_that_let_go(self):
    # the integral would push toward a barrier on the right, but it has let go
    L = LaneCentering()
    settle_full(L, model(**OFF_CENTRE), secs=5.0)
    assert L.integral > 0.0
    settle_full(L, model(**dict(OFF_CENTRE, plan_y=0.9, edges=(-6.0, 1.1), edge_stds=(0.5, 0.1))), secs=2.0)
    assert L.kept == 0.0 and L.edge == 1.0 and L.curvature == 0.0

  def test_one_frame_of_the_plan_does_next_to_nothing(self):
    # it lets go at once, that's what a car swerving needs: held back by the jerk limit, and not held on to afterwards
    for jump in (-1.2, -0.7, 0.7, 1.2):
      steady, L = self.driven(usual=0.1), self.driven(usual=0.1)
      worst, after = 0.0, []
      for i in range(200):
        a, b = (each.update(True, model(plan_y=y), i % 5 == 0, V, False) for each, y in ((steady, 0.1), (L, 0.1 + jump if i < 5 else 0.1)))
        worst = max(worst, abs(a - b))
        after.append(L.around)
      assert worst * V ** 2 < 0.03, (jump, worst * V ** 2)  # m/s^2: 5 % of its cap
      assert not any(after[10:]) and abs(a - b) * V ** 2 < 0.01, jump  # 2 s later none of it

  def test_capped_all_along(self):
    rng = np.random.default_rng(1)
    for _ in range(20):
      L = self.driven(usual=float(rng.uniform(-0.3, 0.3)), secs=5.0)
      settle(L, model(plan_y=float(rng.uniform(-1.2, 1.2)), curvature=float(rng.uniform(-1.0, 1.0)) / V ** 2), secs=2.0)
      assert 0.0 <= L.kept <= 1.0 and abs(L.curvature) * V ** 2 <= lc.MAX_LAT_ACCEL + 1e-9


class TestLaneCenteringNotFinite(OpenpilotTestCase):
  """TOP (B-01): a NaN in the lane lines or the inputs stayed in the correction for the rest of the drive"""
  def test_nan_lane_line_gives_no_correction_and_centres_again(self):
    md = model(**OFF_CENTRE)
    md.laneLines[1].y = [float('nan')] * len(X)
    L = LaneCentering()
    for k in range(300):
      out = L.update(True, md, k % 5 == 0, V, False, 0.0, 0.0, 0.4)
      assert out == 0.0
    assert settle_full(L, model(**OFF_CENTRE), secs=3.0) != 0.0

  def test_nan_measured_or_model_curvature(self):
    L = LaneCentering()
    for k in range(300):
      out = L.update(True, model(**OFF_CENTRE), k % 5 == 0, V, False, float('nan'), float('nan'), float('inf'))
      assert math.isfinite(out)
    assert out != 0.0

  def test_a_nan_in_its_state_starts_it_over(self):
    L = LaneCentering()
    settle_full(L, model(**OFF_CENTRE), secs=3.0)
    L.lane_width = 3.0  # learned, not the initial 3.2
    L.integral = float('nan')
    assert L.update(True, model(**OFF_CENTRE), True, V, False, 0.0, 0.0, 0.4) == 0.0
    assert L.integral == 0.0 and L.curvature == 0.0
    assert abs(L.lane_width - 3.0) < 0.01  # kept, but for this frame's learning
    assert settle_full(L, model(**OFF_CENTRE), secs=3.0) != 0.0
