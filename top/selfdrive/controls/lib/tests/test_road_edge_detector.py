"""TOP: road edge detection (nudgeless lane change kept off a road edge)"""
import math

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.controls.lib.road_edge_detector import RoadEdgeDetector

CLEAR = ([0.9, 0.9], [0.9, 0.9, 0.9, 0.9])  # stds high (no edge), near lanes seen


class TestRoadEdgeDetector(OpenpilotTestCase):
  def test_clear_road(self):
    red = RoadEdgeDetector(True)
    red.update(*CLEAR)
    assert not red.left_edge_detected and not red.right_edge_detected

  def test_edge(self):
    red = RoadEdgeDetector(True)
    red.update([0.1, 0.9], [0.1, 0.9, 0.9, 0.9])
    assert red.left_edge_detected and not red.right_edge_detected

  def test_not_finite_is_both_edges(self):
    # a model output that isn't a number: both edges, not none (every comparison with NaN is False)
    for i, j in ((0, None), (1, None), (None, 0), (None, 3)):
      for bad in (math.nan, math.inf, -math.inf):
        stds, probs = list(CLEAR[0]), list(CLEAR[1])
        if i is not None:
          stds[i] = bad
        if j is not None:
          probs[j] = bad
        red = RoadEdgeDetector(True)
        red.update(stds, probs)
        assert red.left_edge_detected and red.right_edge_detected, (i, j, bad)
        red.update(*CLEAR)  # numbers again: back to what they say
        assert not red.left_edge_detected and not red.right_edge_detected

  def test_unused_lanes_not_checked(self):
    # the far lane lines (1, 2) aren't read: a NaN there doesn't block
    red = RoadEdgeDetector(True)
    red.update([0.9, 0.9], [0.9, math.nan, math.nan, 0.9])
    assert not red.left_edge_detected and not red.right_edge_detected

  def test_disabled(self):
    red = RoadEdgeDetector(False)
    red.update([math.nan, math.nan], [math.nan] * 4)
    assert not red.left_edge_detected and not red.right_edge_detected
