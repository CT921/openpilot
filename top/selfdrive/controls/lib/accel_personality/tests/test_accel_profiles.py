"""TOP: the accel personality curves stay within their tables (F-19)"""
import unittest

import numpy as np

from openpilot.common.parameterized import parameterized
from openpilot.top.selfdrive.controls.lib.accel_personality.accel_profiles import (
  MAX_ACCEL_BREAKPOINTS, MAX_ACCEL_PROFILES, MIN_ACCEL_BREAKPOINTS, MIN_ACCEL_PROFILES, get_max_accel_hermite,
  get_min_accel_hermite)

CURVES = [(f"max_{mode}", get_max_accel_hermite, MAX_ACCEL_BREAKPOINTS, MAX_ACCEL_PROFILES[mode], mode) for mode in MAX_ACCEL_PROFILES] + \
         [(f"min_{mode}", get_min_accel_hermite, MIN_ACCEL_BREAKPOINTS, MIN_ACCEL_PROFILES[mode], mode) for mode in MIN_ACCEL_PROFILES]


class TestAccelProfiles(unittest.TestCase):
  @parameterized.expand(CURVES)
  def test_between_the_table_values(self, _name, curve, bp, values, mode):
    # the hermite slopes overshot the points: normal's min accel reached -1.49 m/s^2 at 27 m/s, the table says -1.2..-1.22
    for v_ego in np.arange(-1., bp[-1] + 5., 0.05):
      i = int(np.clip(np.searchsorted(bp, v_ego) - 1, 0, len(bp) - 2))
      lo, hi = min(values[i], values[i + 1]), max(values[i], values[i + 1])
      a = curve(float(v_ego), mode)
      assert lo - 1e-9 <= a <= hi + 1e-9, (mode, float(v_ego), a, lo, hi)

  @parameterized.expand(CURVES)
  def test_through_the_table_values(self, _name, curve, bp, values, mode):
    for v_ego, value in zip(bp, values, strict=True):
      assert abs(curve(v_ego, mode) - value) < 1e-9, (mode, v_ego)

  def test_still_a_curve(self):
    # between the points it isn't a straight line: what the hermite was for
    v = 9.5
    linear = np.interp(v, MAX_ACCEL_BREAKPOINTS, MAX_ACCEL_PROFILES["normal"])
    assert abs(get_max_accel_hermite(v, "normal") - linear) > 1e-3
