"""TOP: mapd gets the car's position only while it's current, and old speed limits aren't published as valid"""
import json
import math
import os
import tempfile
from types import SimpleNamespace
from typing import Any
from unittest import mock

from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd.live_map_data import osm_map_data
from openpilot.top.mapd.live_map_data.osm_map_data import LOOPS_AFTER_RESET, MAPD_LOOP_PARAM, MAPD_OUTPUTS, POSITION_STALE_S, \
  OsmMapData


class FakeMemParams:
  """/dev/shm/params, and mapd's loop writing its outputs there (mapd_loop)"""
  def __init__(self, test, speed_limit: float = 13.9):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    self.dir = tmp.name
    self.mapd: dict[str, Any] = {"MapSpeedLimit": speed_limit}  # what mapd looked up
    self.values: dict[str, Any] = dict(self.mapd)
    self.puts: list[bytes] = []
    self.mapd_loop()

  def get(self, key, **kw):
    return self.values.get(key)

  def put(self, key, value, block=False):
    if key == "LastGPSPosition":
      self.puts.append(value)
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)
    if os.path.exists(path := self.get_param_path(key)):
      os.unlink(path)

  def get_param_path(self, key=""):
    return os.path.join(self.dir, key)

  def mapd_loop(self):
    # pfeiferj's PutParam: a temp file renamed over the param
    self.values.update(self.mapd)
    path = self.get_param_path(MAPD_LOOP_PARAM)
    with open(path + ".tmp", "w") as f:
      f.write("[]")
    os.replace(path + ".tmp", path)


def location(valid: bool, lat: float = 25.03, lon: float = 121.56, yaw: float = 0.5, gps_ok: bool | None = None,
             heading_known: bool = True):
  status = log.LiveLocationKalman.Status.valid if valid else log.LiveLocationKalman.Status.uninitialized
  return SimpleNamespace(status=status, gpsOK=valid if gps_ok is None else gps_ok,
                         positionGeodetic=SimpleNamespace(valid=valid, value=[lat, lon, 0.]),
                         calibratedOrientationNED=SimpleNamespace(valid=valid and heading_known, value=[0., 0., yaw]))


class FakeSM(dict):
  def __init__(self, llk, alive: bool = True, mapd: bool = True, pid: int = 4321):
    processes = [SimpleNamespace(name="mapd_manager", running=True, pid=1234), SimpleNamespace(name="mapd", running=mapd, pid=pid)]
    super().__init__(liveLocationKalman=llk, managerState=SimpleNamespace(processes=processes))
    self.alive = {'liveLocationKalman': alive, 'managerState': True}


class TestOsmMapData(OpenpilotTestCase):
  def _data(self):
    data = OsmMapData()
    self.mem = FakeMemParams(self)
    self.pm = mock.MagicMock()
    vars(data).update(mem_params=self.mem, pm=self.pm)
    return data

  def _tick(self, data, t: float, valid: bool, alive: bool = True, mapd: bool = True, pid: int = 4321, **llk):
    vars(data).update(sm=FakeSM(location(valid, **llk), alive, mapd, pid))
    with mock.patch.object(osm_map_data.time, "monotonic", return_value=t):
      data.update_location()
    data.publish()
    if mapd:
      self.mem.mapd_loop()  # mapd's loop, a second, until the next tick
    return self.pm.send.call_args[0][1]

  def _ready(self, data, t: float, **kw):
    """from a reset (mapd started, the position back): current once mapd has written LOOPS_AFTER_RESET loops since"""
    for i in range(LOOPS_AFTER_RESET, -1, -1):
      msg = self._tick(data, t - i, True, **kw)
      assert msg.liveMapDataTOP.speedLimitValid == (i == 0), i
    return msg

  def test_position_and_limit_only_while_current(self):
    data = self._data()
    msg = self._ready(data, 100.)
    assert len(self.mem.puts) == 3 and msg.valid and msg.liveMapDataTOP.speedLimitValid
    # a short loss: still the position from a moment ago
    msg = self._tick(data, 100. + POSITION_STALE_S - 1., False)
    assert len(self.mem.puts) == 4 and msg.liveMapDataTOP.speedLimitValid
    # lost for longer: not written for mapd, its speed limit not valid
    for t in (100. + POSITION_STALE_S + 0.1, 200.):
      msg = self._tick(data, t, False)
      assert len(self.mem.puts) == 4 and not msg.valid and not msg.liveMapDataTOP.speedLimitValid
    # back: what mapd wrote meanwhile was for the old position, current again once it looked up the new one
    msg = self._ready(data, 203.)
    assert len(self.mem.puts) == 7 and msg.liveMapDataTOP.speedLimitValid

  def test_only_while_mapd_runs(self):
    # TOP (F-06, F-08): mapd's limits are params it leaves as they were when it stops or crashes: not valid then
    data = self._data()
    self._ready(data, 100.)
    msg = self._tick(data, 101., True, mapd=False)
    assert not msg.valid and not msg.liveMapDataTOP.speedLimitValid
    self._ready(data, 104.)
    sm = FakeSM(location(True))
    sm["managerState"] = SimpleNamespace(processes=[])  # none received yet: not known to run
    vars(data).update(sm=sm)
    data.publish()
    assert not self.pm.send.call_args[0][1].valid

  def test_saved_position_isnt_current(self):
    # the position saved from an earlier drive isn't where the car is
    data = self._data()
    data.last_position = osm_map_data.Coordinate(25.0, 121.5)
    msg = self._tick(data, 100., False)
    assert self.mem.puts == [] and not msg.liveMapDataTOP.speedLimitValid

  def test_localizer_not_sending(self):
    # TOP (F-39): SubMaster keeps the last message once the localizer stops: its valid position isn't current
    data = self._data()
    self._ready(data, 100.)
    for t in (100. + POSITION_STALE_S + 0.1, 200.):
      msg = self._tick(data, t, True, alive=False)
      assert len(self.mem.puts) == 3 and not msg.valid and not msg.liveMapDataTOP.speedLimitValid, t

  def test_manager_not_sending(self):
    # TOP (B-30): SubMaster keeps the last managerState: a hung manager's mapd looked running forever
    data = self._data()
    self._ready(data, 100.)
    vars(data).update(sm=FakeSM(location(True)))
    data.sm.alive['managerState'] = False
    data.publish()
    msg = self.pm.send.call_args[0][1]
    assert not msg.valid and not msg.liveMapDataTOP.speedLimitValid

  def test_road_name_only_while_current(self):
    # TOP (B-31): as the limits: with the GPS lost, mapd went on writing the last road's name (no new position to look
    # up), and it stayed on the HUD
    data = self._data()
    self.mem.mapd["RoadName"] = "Zhongshan Rd"
    msg = self._ready(data, 100.)
    assert msg.liveMapDataTOP.roadName == "Zhongshan Rd"
    for t in (101., 103., 100. + POSITION_STALE_S - 0.1):
      assert self._tick(data, t, False).liveMapDataTOP.roadName == "Zhongshan Rd", t
    for t in (100. + POSITION_STALE_S + 0.1, 120.):
      msg = self._tick(data, t, False)
      assert self.mem.values["RoadName"] == "Zhongshan Rd" and msg.liveMapDataTOP.roadName == "", t

  def test_speed_limit_not_a_float(self):
    # TOP (B-33): an integer too big for a float (400 digits) raised OverflowError: publish died
    data = self._data()
    self.mem.mapd["MapSpeedLimit"] = 10 ** 400
    for t in range(100, 100 + LOOPS_AFTER_RESET + 2):
      msg = self._tick(data, float(t), True)
      assert msg.liveMapDataTOP.speedLimit == 0. and not msg.liveMapDataTOP.speedLimitValid
    assert osm_map_data.finite_number(10 ** 400) is None and osm_map_data.finite_number(25) == 25.

  def test_needs_gps(self):
    # TOP (B-38): a position locationd calls valid but has no recent fix for (dead reckoning) isn't sent to mapd
    data = self._data()
    for t in (100., 100. + POSITION_STALE_S + 0.1):
      msg = self._tick(data, t, True, gps_ok=False)
      assert self.mem.puts == [] and not msg.liveMapDataTOP.speedLimitValid, t

  def test_bearing_only_when_known(self):
    # TOP (B-43): parked since the start, locationd's heading is any: the position goes without it
    data = self._data()
    self._tick(data, 100., True, heading_known=False)
    assert json.loads(self.mem.puts[-1]) == {"latitude": 25.03, "longitude": 121.56}
    self._tick(data, 101., True)
    assert abs(json.loads(self.mem.puts[-1])["bearing"] - math.degrees(0.5)) < 1e-9

  def test_old_outputs_removed(self):
    # TOP (B-08): mapd's outputs are in /dev/shm/params, never cleared by manager: when mapd stops, starts again, or the
    # position comes back (a new drive), they're an old position's. Removed, valid again after mapd's loops
    data = self._data()
    self.mem.values.update(dict.fromkeys(MAPD_OUTPUTS, "old"), MapSpeedLimit=22.2)
    msg = self._tick(data, 100., True)
    assert not set(MAPD_OUTPUTS) & set(self.mem.values.keys() - self.mem.mapd.keys()), self.mem.values
    assert not msg.liveMapDataTOP.speedLimitValid
    for t, valid in ((101., False), (102., True)):
      assert self._tick(data, t, True).liveMapDataTOP.speedLimitValid == valid, t
    # mapd crashes: removed, not valid; another mapd (another pid) starts: not valid until it wrote its loops
    self.mem.values["MapTargetVelocities"] = "old"
    msg = self._tick(data, 104., True, mapd=False)
    assert "MapTargetVelocities" not in self.mem.values and not msg.liveMapDataTOP.speedLimitValid
    self._ready(data, 107., pid=5555)
    # restarted between two ticks (a new pid only): the same
    for t, valid in ((108., False), (109., False), (110., True)):
      assert self._tick(data, t, True, pid=6666).liveMapDataTOP.speedLimitValid == valid, t
    # a new drive: mapd ran on with the last drive's position, the localizer starts: an old drive's until mapd's loops
    for t in (200., 300.):
      self._tick(data, t, False)
    msg = self._ready(data, 302., pid=6666)
    assert msg.liveMapDataTOP.speedLimitValid

  def test_mapd_not_writing(self):
    # a mapd that doesn't get through its loop (no new writes): its outputs aren't current
    data = self._data()
    for t in (100., 101., 102., 103.):
      vars(data).update(sm=FakeSM(location(True)))
      with mock.patch.object(osm_map_data.time, "monotonic", return_value=t):
        data.update_location()
      data.publish()
      assert not self.pm.send.call_args[0][1].liveMapDataTOP.speedLimitValid

  def test_position_that_isnt_a_place(self):
    data = self._data()
    for lat, lon in ((math.nan, 121.56), (25.03, math.inf), (91., 121.56), (25.03, -181.)):
      msg = self._tick(data, 100., True, lat=lat, lon=lon)
      assert self.mem.puts == [] and not msg.liveMapDataTOP.speedLimitValid, (lat, lon)
    # a heading that isn't a number, or isn't one in degrees (inf after the conversion), is left out; the position still goes
    for t, yaw in ((101., math.nan), (101.5, 1e308)):
      self._tick(data, t, True, yaw=yaw)
      assert json.loads(self.mem.puts[-1]) == {"latitude": 25.03, "longitude": 121.56}, yaw
    self._tick(data, 102., True)
    assert abs(json.loads(self.mem.puts[-1])["bearing"] - math.degrees(0.5)) < 1e-9

  def test_limit_ahead_from_mapd(self):
    # TOP (F-44): whatever mapd left in NextMapSpeedLimit: what isn't a limit at a place is none, not a crash
    data = self._data()
    data.last_position = osm_map_data.Coordinate(25.03, 121.56)
    for section in (None, [], "x", 5, {}, {"speedlimit": "x", "latitude": 25.04, "longitude": 121.56},
                    {"speedlimit": True, "latitude": 25.04, "longitude": 121.56}, {"speedlimit": 22.2},
                    {"speedlimit": 22.2, "latitude": 0, "longitude": 0}, {"speedlimit": 22.2, "latitude": "25", "longitude": 121.56},
                    {"speedlimit": math.nan, "latitude": 25.04, "longitude": 121.56}, {"speedlimit": -5, "latitude": 25.04, "longitude": 121.56},
                    {"speedlimit": 22.2, "latitude": 95., "longitude": 121.56}):
      self.mem.values["NextMapSpeedLimit"] = section
      assert data.get_next_speed_limit_and_distance() == (0., 0.), section
      data.publish()  # and the message goes out
    self.mem.values["NextMapSpeedLimit"] = {"speedlimit": 22.2, "latitude": 25.04, "longitude": 121.56}
    limit, distance = data.get_next_speed_limit_and_distance()
    assert limit == 22.2 and 1100. < distance < 1125., distance  # 0.01 degrees of latitude
    data.last_position = None  # no position: nothing to measure from
    assert data.get_next_speed_limit_and_distance() == (0., 0.)
    # one coordinate 0 is a place: on the equator, on the prime meridian
    data.last_position = osm_map_data.Coordinate(0.01, 32.5)
    self.mem.values["NextMapSpeedLimit"] = {"speedlimit": 22.2, "latitude": 0., "longitude": 32.5}
    limit, distance = data.get_next_speed_limit_and_distance()
    assert limit == 22.2 and 1100. < distance < 1125., distance
    data.last_position = osm_map_data.Coordinate(51.47, 0.01)
    self.mem.values["NextMapSpeedLimit"] = {"speedlimit": 13.9, "latitude": 51.48, "longitude": 0}
    assert data.get_next_speed_limit_and_distance()[0] == 13.9

  def test_limit_past_any_posted_one(self):
    # TOP (F-51): 255 km/h let a unit mistake through (km/h read as mph); posted limits reach 150 km/h
    data = self._data()
    self._ready(data, 100.)
    for kph, valid in ((130., True), (150., True), (93. * 1.609344, True), (152., False), (100. * 1.609344, False),
                       (255., False)):
      self.mem.mapd["MapSpeedLimit"] = kph / 3.6
      self.mem.mapd_loop()
      msg = self._tick(data, 101., True)
      assert msg.liveMapDataTOP.speedLimitValid == valid, kph
