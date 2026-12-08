import numpy as np

from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.values import CAR
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.controls.lib.longitudinal_planner import get_cruise_accel

CP = CarInterface.get_non_essential_params(CAR.TOYOTA_PRIUS_V)


def cruise_accel(v_cruise, v_ego, v_pred, a_cruise_prev, a_target_prev):
  return get_cruise_accel(False, v_cruise, v_ego, v_pred, a_cruise_prev, a_target_prev, 0., CP, DT_MDL, 0., True,
                          max_accel_cruise=1.0, min_accel_cruise=-0.5)


class TestCruiseAccel:
  def test_speed_error_uses_predicted_speed(self):
    # upstream c06483b: the actual v_ego no longer drives the speed error
    assert cruise_accel(25., 24.5, 25., 0., 0.) == 0.
    assert cruise_accel(25., 25.5, 25., 0., 0.) == 0.

  def test_v_ego_ripple_not_echoed(self):
    # Prius v rlogs: ~1.3 Hz speed ripple at a 93 km/h set speed went straight into aTarget with the raw v_ego
    t = np.arange(0, 10, DT_MDL)
    a = 0.
    out = []
    for v in 25.8 + 0.05 * np.sin(2 * np.pi * 1.3 * t):
      a = cruise_accel(25.8, v, 25.8, a, a)
      out.append(a)
    assert np.ptp(out) == 0.

  def test_no_delay_when_lowering_set_speed(self):
    # upstream 2ab952d: when the plan output is already below the cruise accel, the cruise accel drops right to it
    j = float(np.interp(25., [0., 10.0, 25., 40.], [1.6, 1.2, 0.8, 0.6])) * DT_MDL
    assert abs(cruise_accel(24.7, 25., 25., 1.0, -0.5) - (-0.3)) < 1e-6
    # without a lower plan output it still ramps at the jerk limit
    assert abs(cruise_accel(24.7, 25., 25., 1.0, 1.0) - (1.0 - j)) < 1e-6
