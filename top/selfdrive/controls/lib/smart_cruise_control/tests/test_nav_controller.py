"""TOP: N-TSC (nav_controller.py), the cruise speed lowered for the navigation route's turns"""
import time
import unittest
from types import SimpleNamespace
from typing import Any, cast

from openpilot.common.constants import CV
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.top import PARAMS_UPDATE_PERIOD
from openpilot.top.selfdrive.controls.lib.smart_cruise_control.nav_controller import TARGET_ACCEL, NavState, SmartCruiseControlNav


class FakeParams:
  def __init__(self, on=True):
    self.on = on

  def get_bool(self, key):
    assert key == "SmartCruiseControlNav"
    return self.on


class _FakeSM(dict):
  def __init__(self, modifier='left', distance=120.0, fix=True):
    super().__init__()
    self['navInstruction'] = SimpleNamespace(maneuverType='turn', maneuverModifier=modifier, maneuverDistance=distance)
    self['gpsLocationExternal'] = SimpleNamespace(hasFix=fix, latitude=25., longitude=121.5, bearingDeg=0., speed=10., horizontalAccuracy=3., speedAccuracy=0.5)
    self['gpsLocation'] = SimpleNamespace(hasFix=False)
    self.valid = {'navInstruction': True, 'gpsLocationExternal': True, 'gpsLocation': False}
    self.alive = {'carState': False}
    self.logMonoTime = {'gpsLocationExternal': 1, 'gpsLocation': 0}
    now = time.monotonic()
    self.recv_time = {'navInstruction': now, 'gpsLocationExternal': now, 'gpsLocation': 0.0}



def FakeSM(**kwargs) -> Any:  # a SubMaster's stand-in
  return _FakeSM(**kwargs)


class TestSmartCruiseControlNav(unittest.TestCase):
  def test_slows_for_a_turn(self):
    params = FakeParams()
    nav = SmartCruiseControlNav(cast(Any, params))
    v_cruise = 25.
    nav.update(FakeSM(), True, False, 15., 0., v_cruise)
    nav.update(FakeSM(), True, False, 15., 0., v_cruise)
    assert nav.state == NavState.turning and nav.is_enabled and nav.is_active
    expected = ((23 * CV.KPH_TO_MS) ** 2 + 2 * 0.75 * 100) ** 0.5  # 120 m less the 20 m settle
    assert abs(nav.output_v_target - expected) < 0.05 and nav.output_a_target == TARGET_ACCEL
    # the driver's gas: overriding, nothing asked
    nav.update(FakeSM(), True, True, 15., 0., v_cruise)
    assert nav.state == NavState.overriding and nav.is_enabled and not nav.is_active and nav.output_v_target == V_CRUISE_UNSET
    nav.update(FakeSM(), True, False, 15., 0., v_cruise)
    assert nav.state == NavState.turning
    # no GPS fix (a tunnel): no maneuver, back to waiting
    nav.update(FakeSM(fix=False), True, False, 15., 0., v_cruise)
    assert nav.state == NavState.enabled and not nav.is_active and nav.output_a_target == 0.
    # far from it: above the set speed, nothing to do
    nav.update(FakeSM(distance=1000.), True, False, 15., 0., v_cruise)
    assert nav.state == NavState.enabled
    # a slight turn: none either
    nav.update(FakeSM(modifier='slight left'), True, False, 15., 0., v_cruise)
    assert nav.state == NavState.enabled
    # disengaged: disabled
    nav.update(FakeSM(), False, False, 15., 0., v_cruise)
    assert nav.state == NavState.disabled and not nav.is_enabled

  def test_under_m_tscs_floor(self):
    # unlike M-TSC (MIN_V, 20 km/h) a U-turn's 8 km/h is asked for
    nav = SmartCruiseControlNav(cast(Any, FakeParams()))
    for _ in range(2):
      nav.update(FakeSM(modifier='uturn', distance=5.), True, False, 5., 0., 20.)
    assert abs(nav.output_v_target - 8 * CV.KPH_TO_MS) < 1e-6

  def test_at_the_turns_speed_by_the_turn(self):
    # closed loop: the planner's cruise law (its jerk limits, the speed it predicts) and a car that takes lag s to brake. At the
    # turn it's no faster than the turn's speed, given the distance TARGET_ACCEL needs for it; the settle distances take up the rest
    from openpilot.common.filter_simple import FirstOrderFilter
    from openpilot.selfdrive.controls.lib.longitudinal_planner import get_cruise_accel
    CP = SimpleNamespace(steerRatio=17., wheelbase=2.78)

    def at_the_turn(modifier: str, v: float, distance: float, lag: float) -> float:
      nav, sm, v_cruise = SmartCruiseControlNav(cast(Any, FakeParams())), FakeSM(modifier=modifier, distance=distance), v
      predicted, now, sent, a, a_cruise, output = FirstOrderFilter(v, 2., DT_MDL), 0., 0., 0., 0., 0.
      while distance > 0. and now < 120.:
        if now - sent >= 1.:  # navd's, once a second
          sm['navInstruction'].maneuverDistance, sent = distance, now
        predicted.update(v)
        sm.recv_time['navInstruction'] = sm.recv_time['gpsLocationExternal'] = time.monotonic() - (now - sent)
        nav.update(sm, True, False, predicted.x, a, v_cruise)
        last = output
        output = a_cruise = get_cruise_accel(False, min(v_cruise, nav.output_v_target), v, a_cruise, 0., CP, DT_MDL, 2., True,
                                             min_accel_cruise=min(-0.5, nav.output_a_target), a_target_prev=last, v_pred=predicted.x)
        predicted.x += DT_MDL * (output + last) / 2.
        a += (output - a) * DT_MDL / (lag + DT_MDL)
        v = max(v + a * DT_MDL, 0.)
        distance, now = distance - v * DT_MDL, now + DT_MDL
      return v * CV.MS_TO_KPH

    for modifier, kph in (('uturn', 8.), ('sharp left', 16.), ('right', 23.)):
      for v_kph, distance in ((40., 200.), (60., 200.), (80., 400.)):
        for lag in (0.3, 0.6):
          v = at_the_turn(modifier, v_kph * CV.KPH_TO_MS, distance, lag)
          assert kph - 2.5 < v < kph + 0.5, (modifier, v_kph, distance, lag, v)

  def test_off(self):
    params = FakeParams(on=False)
    nav = SmartCruiseControlNav(cast(Any, params))
    for _ in range(3):
      nav.update(FakeSM(), True, False, 15., 0., 25.)
    assert nav.state == NavState.disabled and nav.output_v_target == V_CRUISE_UNSET
    # turned on: read every PARAMS_UPDATE_PERIOD
    params.on = True
    period = int(PARAMS_UPDATE_PERIOD / DT_MDL)
    for _ in range(period - 3):
      nav.update(FakeSM(), True, False, 15., 0., 25.)
    assert nav.state == NavState.disabled
    for _ in range(3):
      nav.update(FakeSM(), True, False, 15., 0., 25.)
    assert nav.is_active


if __name__ == "__main__":
  unittest.main()
