import numpy as np

from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.values import CAR
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.controls.lib.longitudinal_planner import get_cruise_accel

CP = CarInterface.get_non_essential_params(CAR.TOYOTA_PRIUS_V)


def cruise_accel(e2e, v_cruise, v_ego, v_pred, a_cruise_prev, a_target_prev):
  return get_cruise_accel(e2e, v_cruise, v_ego, a_cruise_prev, 0., CP, DT_MDL, 0., True, max_accel_cruise=1.0,
                          min_accel_cruise=-0.5, a_target_prev=a_target_prev, v_pred=v_pred)


class TestCruiseAccel:
  def test_speed_error_uses_predicted_speed(self):
    # upstream #39589, and TOP applies it to chill too: the actual v_ego no longer drives the speed error
    for e2e in (False, True):
      assert cruise_accel(e2e, 25., 24.5, 25., 0., 0.) == 0.
      assert cruise_accel(e2e, 25., 25.5, 25., 0., 0.) == 0.

  def test_chill_v_ego_ripple_not_echoed(self):
    # Prius v rlogs (chill, no lead, 93 km/h): ~1.3 Hz speed ripple went straight into aTarget with the raw v_ego
    t = np.arange(0, 10, DT_MDL)
    a = 0.
    out = []
    for v in 25.8 + 0.05 * np.sin(2 * np.pi * 1.3 * t):
      a = cruise_accel(False, 25.8, v, 25.8, a, a)
      out.append(a)
    assert np.ptp(out) == 0.

  def test_experimental_unchanged(self):
    # Experimental mode used to get the predicted speed as v_ego; with e2e the limits that read v_ego are skipped,
    # so passing it as v_pred gives the same result
    for v_cruise, v_pred, a_prev in ((27., 25., 0.2), (23., 25., -0.1), (25., 25., 0.)):
      old = get_cruise_accel(True, v_cruise, v_pred, a_prev, 0., CP, DT_MDL, 0., True, max_accel_cruise=1.0,
                             min_accel_cruise=-0.5, a_target_prev=a_prev)
      assert cruise_accel(True, v_cruise, v_pred + 0.7, v_pred, a_prev, a_prev) == old

  def test_no_delay_when_lowering_set_speed(self):
    # upstream #39127: when the plan output is already below the cruise accel, the cruise accel drops right to it
    j = float(np.interp(25., [0., 10.0, 25., 40.], [1.6, 1.2, 0.8, 0.6])) * DT_MDL
    assert abs(cruise_accel(False, 24.7, 25., 25., 1.0, -0.5) - (-0.3)) < 1e-6
    assert abs(cruise_accel(False, 24.7, 25., 25., 1.0, 1.0) - (1.0 - j)) < 1e-6
