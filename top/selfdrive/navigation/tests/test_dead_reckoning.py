"""TOP: without a fix (tunnels) the car's spot moves on along the route by its speed (dead_reckoning.py)"""
import unittest

import numpy as np

from openpilot.selfdrive.navigation.route import METERS_PER_DEGREE, local_meters
from openpilot.top.selfdrive.navigation.dead_reckoning import MAX_STEP, RouteDeadReckoning

EAST = METERS_PER_DEGREE  # meters per degree of longitude at the equator


def route_east(meters: float) -> np.ndarray:
  return np.array([[0.0, 0.0], [meters / 2 / EAST, 0.0], [meters / EAST, 0.0]])


def east_of(pose) -> float:
  return float(local_meters(pose[:2], [0.0, 0.0])[0])


class TestDeadReckoning(unittest.TestCase):
  def test_on_along_the_route(self):
    dr = RouteDeadReckoning()
    dr.set_route(route_east(2000))
    assert dr.estimate(20.0, 1.0) is None  # no fix yet
    pose = dr.fix(100 / EAST, 3e-5, 0.0)  # 3 m north of the route
    assert pose is not None and abs(east_of(pose) - 100) < 0.01 and abs(pose[2] - 90) < 1e-6
    for t in range(1, 11):
      pose = dr.estimate(20.0, float(t))
    assert pose is not None and abs(east_of(pose) - 300) < 0.01 and abs(pose[1]) < 1e-12  # on the route, headed east
    assert dr.estimating and abs(dr.travelled - 200) < 1e-9
    pose = dr.estimate(0.0, 11.0)  # stopped in the tunnel: there
    assert pose is not None and abs(east_of(pose) - 300) < 0.01
    pose = dr.estimate(20.0, 30.0)  # a gap: one step at most
    assert pose is not None and abs(east_of(pose) - 300 - 20 * MAX_STEP) < 0.01
    for t in range(31, 200):
      pose = dr.estimate(30.0, float(t))
    assert pose is not None and abs(east_of(pose) - 2000) < 0.01  # the route's end, no further

  def test_wheels_that_say_less(self):
    # a Prius v's vEgo is 5.6 % low: 3.1 km of tunnels were 190 m short. Learned from the fixes, whatever route they're on
    dr = RouteDeadReckoning()
    for t in range(200):
      dr.fix(0.0, 0.0, float(t), 21.12, 20.0)
    assert abs(dr.car_ratio.value - 1.056) < 1e-3
    dr.set_route(route_east(5000))
    dr.fix(100 / EAST, 0.0, 200.0, 21.12, 20.0)
    for t in range(201, 301):
      pose = dr.estimate(20.0, float(t))
    assert pose is not None and abs(east_of(pose) - 100 - 2112) < 3.0 and abs(dr.travelled - 2112) < 3.0
    # not over the time without a fix, nor by a fix without a speed
    ratio = dr.car_ratio.value
    dr.fix(2212 / EAST, 0.0, 300.5, 24.0, 20.0)
    dr.fix(2222 / EAST, 0.0, 301.0)
    dr.fix(2232 / EAST, 0.0, 301.5, 24.0, 20.0)
    assert dr.car_ratio.value == ratio

  def test_limits(self):
    dr = RouteDeadReckoning(max_distance=500)
    dr.set_route(route_east(5000))
    dr.fix(0.0, 0.0, 0.0)
    poses = [dr.estimate(100.0, float(t)) for t in range(1, 8)]
    assert all(p is not None for p in poses[:5]) and poses[5] is None and poses[6] is None  # 500 m, then nothing
    dr.fix(600 / EAST, 0.0, 10.0)  # a fix again: estimates again
    assert dr.estimate(10.0, 11.0) is not None

    dr.fix(1000 / EAST, 100 / EAST, 20.0)  # 100 m off the route: no estimate from there
    assert not dr.can_estimate and dr.estimate(10.0, 21.0) is None

    dr.set_route(None)
    assert dr.fix(0.0, 0.0, 30.0) is None and dr.estimate(10.0, 31.0) is None
    dr.set_route(route_east(1000))  # a new route: from its next fix
    assert dr.estimate(10.0, 32.0) is None

  def test_back_on_the_gps(self):
    for actual, estimated in ((350.0, 500.0), (650.0, 500.0)):  # the estimate ahead of the car, then behind it
      dr = RouteDeadReckoning()
      dr.set_route(route_east(3000))
      dr.fix(0.0, 0.0, 0.0)
      for t in range(1, 26):
        dr.estimate(20.0, float(t))
      assert dr.tracker is not None and abs(dr.tracker.progress - estimated) < 1e-6
      pose = dr.fix(actual / EAST, 0.0, 26.0)
      assert pose is not None and abs(east_of(pose) - actual) < 0.01, (actual, east_of(pose))
      assert not dr.estimating and dr.travelled == 0.0

  def test_speed_not_a_number(self):
    # TOP: navd hands it carState's vEgo as it is: a NaN stayed in the progress for good
    dr = RouteDeadReckoning()
    dr.set_route(route_east(2000))
    dr.fix(100 / EAST, 0.0, 0.0)
    for v in (float("nan"), float("inf")):
      pose = dr.estimate(v, 1.0)
      assert pose is not None and abs(east_of(pose) - 100) < 0.01 and dr.travelled == 0.0, v
    pose = dr.estimate(20.0, 2.0)
    assert pose is not None and abs(east_of(pose) - 120) < 0.01

  def test_back_on_the_gps_past_the_window(self):
    # the estimate far ahead of the car (the speed off, a stop in the tunnel it didn't see): the car is found behind the
    # window too, on the route, and the next tunnel is estimated from there. It stayed at the wrong spot, off the route
    dr = RouteDeadReckoning()
    dr.set_route(route_east(5000))
    dr.fix(0.0, 0.0, 0.0)
    for t in range(1, 101):
      dr.estimate(30.0, float(t))  # 3000 m estimated: the window is 250 m
    pose = dr.fix(1000 / EAST, 0.0, 101.0)
    assert pose is not None and abs(east_of(pose) - 1000) < 0.01 and dr.on_route and dr.can_estimate
    for t in range(102, 112):
      pose = dr.estimate(20.0, float(t))
    assert pose is not None and abs(east_of(pose) - 1200) < 0.01
    # off the route for real (left it in the tunnel): no estimate from there
    dr.fix(1500 / EAST, 0.01, 112.0)
    assert not dr.on_route and dr.estimate(20.0, 113.0) is None
