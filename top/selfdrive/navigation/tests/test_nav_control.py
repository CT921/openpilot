"""TOP: navigation for driving (nav_control.py): N-TSC's speeds and the navigation turns' desire, only on a fresh
instruction and a GPS fix now"""
import math
import unittest
from types import SimpleNamespace

from openpilot.cereal import log
from openpilot.common.constants import CV
from openpilot.top.selfdrive.navigation import nav_control
from openpilot.top.selfdrive.navigation.nav_control import INSTRUCTION_MAX_AGE, Maneuver, NavTurnDesire, current_maneuver, turn_speed, \
  within_turn_window

NOW = 1000.0


class FakeSM(dict):
  def __init__(self, maneuver_type='turn', modifier='left', distance=40.0, v_ego=8.0, blinker='left', fix=True, age=0.5):
    super().__init__()
    self['navInstruction'] = SimpleNamespace(maneuverType=maneuver_type, maneuverModifier=modifier, maneuverDistance=distance)
    self['gpsLocationExternal'] = SimpleNamespace(hasFix=fix, latitude=25.05, longitude=121.5, bearingDeg=0.0, speed=v_ego,
                                                  horizontalAccuracy=3.0, speedAccuracy=0.5)
    self['gpsLocation'] = SimpleNamespace(hasFix=False)
    self['carState'] = SimpleNamespace(vEgo=v_ego, standstill=v_ego == 0, leftBlinker=blinker == 'left', rightBlinker=blinker == 'right',
                                       leftBlindspot=False, rightBlindspot=False)
    self['carControl'] = SimpleNamespace(latActive=True)
    self['longitudinalPlan'] = SimpleNamespace(shouldStop=False)
    self.valid = {'carState': True, 'navInstruction': True, 'gpsLocationExternal': True, 'gpsLocation': False, 'longitudinalPlan': True}
    self.alive = {'carState': True}
    self.logMonoTime = {'gpsLocationExternal': 1, 'gpsLocation': 0}
    # latest_gps_source judges the fix by the real clock, the instruction is judged by NOW here
    import time
    self.recv_time = {'navInstruction': NOW - age, 'gpsLocationExternal': time.monotonic(), 'gpsLocation': 0.0}


class TestManeuver(unittest.TestCase):
  def test_fresh_only(self):
    m = current_maneuver(FakeSM(distance=100.0, age=0.5), v_ego=10.0, now=NOW)
    assert m == Maneuver('turn', 'left', 95.0)  # less the 5 m driven since navd sent it
    assert current_maneuver(FakeSM(fix=False), 10.0, NOW) is None  # no GPS fix now: navd's estimate, a tunnel
    assert current_maneuver(FakeSM(age=INSTRUCTION_MAX_AGE + 0.1), 10.0, NOW) is None  # navd stopped
    sm = FakeSM()
    sm.valid['navInstruction'] = False  # no route
    assert current_maneuver(sm, 10.0, NOW) is None
    assert current_maneuver(FakeSM(distance=math.nan), 10.0, NOW) is None

  def test_turn_speeds(self):
    def kph(m: Maneuver) -> float:
      v = turn_speed(m)
      assert v is not None, m
      return v / CV.KPH_TO_MS
    # at the maneuver (within the settling distance): its own speed
    assert abs(kph(Maneuver('turn', 'left', 15.0)) - 23) < 1e-6 and abs(kph(Maneuver('end of road', 'right', 0.0)) - 23) < 1e-6
    assert abs(kph(Maneuver('turn', 'sharp left', 5.0)) - 16) < 1e-6
    assert abs(kph(Maneuver('turn', 'uturn', 5.0)) - 8) < 1e-6 and abs(kph(Maneuver('continue', 'uturn', 5.0)) - 8) < 1e-6
    assert abs(kph(Maneuver('roundabout', 'right', 5.0)) - 19) < 1e-6 and abs(kph(Maneuver('rotary', 'straight', 0.0)) - 19) < 1e-6
    # further: the braking curve, 0.75 m/s^2 to an ordinary turn from 20 m before it, 0.45 to the others from 8 m
    v = turn_speed(Maneuver('turn', 'right', 120.0))
    assert v is not None and abs(v ** 2 - ((23 * CV.KPH_TO_MS) ** 2 + 2 * 0.75 * 100)) < 1e-6
    v = turn_speed(Maneuver('turn', 'uturn', 108.0))
    assert v is not None and abs(v ** 2 - ((8 * CV.KPH_TO_MS) ** 2 + 2 * 0.45 * 100)) < 1e-6
    # past it: its speed until PASSED_DISTANCE past (navd moves on there), then none (it was held driving out of it)
    assert abs(kph(Maneuver('turn', 'uturn', -nav_control.PASSED_DISTANCE)) - 8) < 1e-6
    assert turn_speed(Maneuver('turn', 'uturn', -nav_control.PASSED_DISTANCE - 0.1)) is None
    assert turn_speed(Maneuver('roundabout', 'right', -30.0)) is None
    # driven at speed: none
    for m in (Maneuver('turn', 'slight left', 50.0), Maneuver('turn', 'straight', 50.0), Maneuver('fork', 'left', 50.0),
              Maneuver('off ramp', 'right', 50.0), Maneuver('merge', 'left', 50.0), Maneuver('arrive', 'right', 50.0),
              Maneuver('new name', 'left', 50.0)):
      assert turn_speed(m) is None, m

  def test_window(self):
    assert within_turn_window(5.0, 35.0) and not within_turn_window(5.0, 36.0)  # slow: 35 m
    assert within_turn_window(12.0, 72.0) and not within_turn_window(12.0, 73.0)  # 6 s
    assert within_turn_window(20.0, 90.0) and not within_turn_window(20.0, 91.0) and not within_turn_window(5.0, -1.0)


class TestNavTurnDesire(unittest.TestCase):
  def desire(self, sm, enabled=True, turn=None, current=log.Desire.none):
    turn = turn or NavTurnDesire()
    return turn.update(sm, current, enabled, now=NOW)

  def test_turns(self):
    assert self.desire(FakeSM(modifier='left', blinker='left')) == log.Desire.turnLeft
    assert self.desire(FakeSM(modifier='sharp right', blinker='right')) == log.Desire.turnRight
    assert self.desire(FakeSM(maneuver_type='end of road', modifier='right', blinker='right')) == log.Desire.turnRight

  def test_not(self):
    none = log.Desire.none
    assert self.desire(FakeSM(), enabled=False) == none
    assert self.desire(FakeSM(blinker='right')) == none  # the other blinker
    assert self.desire(FakeSM(blinker='')) == none  # no blinker
    assert self.desire(FakeSM(modifier='slight left')) == none and self.desire(FakeSM(maneuver_type='fork')) == none
    assert self.desire(FakeSM(v_ego=15.0)) == none  # 54 km/h
    assert self.desire(FakeSM(distance=120.0)) == none  # too far yet
    assert self.desire(FakeSM(fix=False)) == none  # no GPS fix
    sm = FakeSM()
    sm['carState'].leftBlindspot = True
    assert self.desire(sm) == none
    sm = FakeSM()
    sm['carControl'].latActive = False
    assert self.desire(sm) == none
    # DesireHelper's own (a lane change) goes first
    assert self.desire(FakeSM(), current=log.Desire.laneChangeLeft) == log.Desire.laneChangeLeft

  def test_waits_for_a_stop(self):
    turn = NavTurnDesire()
    sm = FakeSM(distance=40.0)
    sm['longitudinalPlan'].shouldStop = True  # a red light before the turn
    assert self.desire(sm, turn=turn) == log.Desire.none
    sm['longitudinalPlan'].shouldStop = False  # still stopping
    assert self.desire(sm, turn=turn) == log.Desire.none
    stopped = FakeSM(distance=30.0, v_ego=0.0)
    assert self.desire(stopped, turn=turn) == log.Desire.none
    assert self.desire(FakeSM(distance=30.0, v_ego=2.0), turn=turn) == log.Desire.turnLeft  # off again: the turn


class TestModeld(unittest.TestCase):
  def test_desire_goes_through_it(self):
    # modeld is too heavy to run here: its source asks NavTurnDesire for the desire, before the model's input is made
    from openpilot.common.basedir import BASEDIR
    with open(f"{BASEDIR}/openpilot/selfdrive/modeld/modeld.py") as f:
      source = f.read()
    call = source.index("desire = nav_turn.update(sm, desire, nav_turn_enabled)")
    assert source.index("desire = DH.desire") < call < source.index("vec_desire[desire] = 1")
    assert '"navInstruction", "gpsLocation", "gpsLocationExternal", "longitudinalPlan"' in source
    assert 'ignore_alive=nav_services, ignore_avg_freq=nav_services, ignore_valid=nav_services' in source


if __name__ == "__main__":
  unittest.main()
