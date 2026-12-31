"""TOP: which GPS fixes navigation and its map take for where the car is (gps.py)"""
import inspect
import math
import re
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.navigation import mapsd
from openpilot.selfdrive.navigation.helpers import latest_gps_source
from openpilot.top.selfdrive.navigation import gps


class FakeSM(dict):
  def __init__(self, v_ego: float = 18., service: str = 'gpsLocationExternal', t: int = 1, alive: bool = True, valid: bool = True, **fix):
    super().__init__(carState=SimpleNamespace(vEgo=v_ego))
    for s in ('gpsLocation', 'gpsLocationExternal'):
      self[s] = SimpleNamespace(**{'hasFix': s == service, 'speed': 18., 'latitude': 25.05, 'longitude': 121.5, 'bearingDeg': 90.,
                                   'horizontalAccuracy': 0. if s == 'gpsLocation' else 3., 'verticalAccuracy': 1.5,
                                   'speedAccuracy': 0.5} | fix)
    self.alive, self.valid = {'carState': alive}, {'carState': valid, 'gpsLocation': True, 'gpsLocationExternal': True}
    self.recv_time, self.logMonoTime = dict.fromkeys(self.valid, time.monotonic()), dict.fromkeys(self.valid, t)
    self[{'gpsLocation': 'gpsLocationExternal', 'gpsLocationExternal': 'gpsLocation'}[service]].hasFix = False


class TestGps(OpenpilotTestCase):
  def usable(self, **kw) -> bool:
    sm = FakeSM(**kw)
    source = latest_gps_source(sm)
    assert source in (None, kw.get('service', 'gpsLocationExternal'))
    return source is not None

  def test_vague(self):
    for kw, want in (({}, True), ({'horizontalAccuracy': 49.}, True), ({'horizontalAccuracy': 51.}, False), ({'speedAccuracy': 5.1}, False),
                     ({'verticalAccuracy': 30.}, True)):  # u-blox's: m
      assert self.usable(**kw) == want, kw
    for kw, want in (({}, True), ({'verticalAccuracy': 9.9}, True), ({'verticalAccuracy': 10.1}, False), ({'speedAccuracy': 5.1}, False)):  # a VDOP
      assert self.usable(service='gpsLocation', **kw) == want, kw

  def test_not_a_number(self):
    # NaN is neither past a limit nor within it: it was a fix, and the map had nowhere to be
    for service, unused in (('gpsLocation', 'horizontalAccuracy'), ('gpsLocationExternal', 'verticalAccuracy')):
      for field in ('latitude', 'longitude', 'speed', 'bearingDeg', 'speedAccuracy', 'horizontalAccuracy', 'verticalAccuracy'):
        for value in (math.nan, math.inf, -math.inf):
          assert self.usable(service=service, **{field: value}) == (field == unused), (service, field, value)
    # the other receiver's then
    sm = FakeSM()
    sm['gpsLocation'].hasFix = True
    sm.logMonoTime['gpsLocationExternal'] = 2
    assert latest_gps_source(sm) == 'gpsLocationExternal'
    sm['gpsLocationExternal'].latitude = math.nan
    sm.logMonoTime['gpsLocationExternal'] = 3
    assert latest_gps_source(sm) == 'gpsLocation'

  def test_another_speed_than_the_cars(self):
    # 國道5號 (0000003f): 34 and 14 km/h at 65
    for v_ego, speed, want in ((18., 9.4, False), (18., 3.9, False), (18., 13.1, True), (18., 22.9, True), (18., 23.1, False), (0., 4.9, True),
                               (0., 5.1, False), (30., 23., True), (30., 22., False), (30., 37., True)):
      assert self.usable(v_ego=v_ego, speed=speed) == want, (v_ego, speed)
    # reversing, below 0 on some cars: as fast as the GPS has it (locationd's std::abs)
    for v_ego, speed, want in ((-4., 4., True), (-4., 9.1, False), (-24., 18.1, True), (-24., 17.9, False)):
      assert self.usable(v_ego=v_ego, speed=speed) == want, (v_ego, speed)
    # without a carState that's coming, or a valid one: not asked
    assert self.usable(speed=9., alive=False) and self.usable(speed=9., valid=False)

  def test_as_its_message_came(self):
    # qcomgpsd's come once a second: the car braked since. It's judged once, and the next one anew
    sm = FakeSM(service='gpsLocation', t=1)
    assert latest_gps_source(sm) == 'gpsLocation'
    sm['carState'].vEgo = 11.
    assert latest_gps_source(sm) == 'gpsLocation'
    sm.logMonoTime['gpsLocation'] = 2
    assert latest_gps_source(sm) is None
    sm['carState'].vEgo = 18.
    assert latest_gps_source(sm) is None
    sm.logMonoTime['gpsLocation'] = 3
    assert latest_gps_source(sm) == 'gpsLocation'
    # the other service's fix, with this one's left out
    sm.logMonoTime['gpsLocation'] = 4
    sm['gpsLocation'].speed, sm['gpsLocationExternal'].hasFix = 5., True
    assert latest_gps_source(sm) == 'gpsLocationExternal'

  def test_as_locationds(self):
    source = (Path(BASEDIR) / "top/selfdrive/locationd/locationd.cc").read_text()
    for name, value in (("GPS_POS_STD_THRESHOLD", gps.MAX_HORIZONTAL_ACCURACY), ("GPS_QCOM_VDOP_THRESHOLD", gps.MAX_VDOP),
                        ("GPS_VEL_STD_THRESHOLD", gps.MAX_SPEED_ACCURACY), ("GPS_CAR_SPEED_DIFF", gps.CAR_SPEED_DIFF),
                        ("GPS_CAR_SPEED_DIFF_SHARE", gps.CAR_SPEED_DIFF_SHARE)):
      found = re.search(rf"const (?:float|double) +{name} = ([\d.]+);", source)
      assert found is not None and float(found[1]) == value, name
    assert "this->car_speed = std::abs(log.getVEgo());" in source

  def test_the_models_map(self):
    # mapsd's too: black, not of another place
    sm = cast(Any, FakeSM(speed=9.))
    assert "'carState'" in inspect.getsource(mapsd.main)
    assert latest_gps_source(sm) is None
