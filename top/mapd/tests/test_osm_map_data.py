"""TOP: liveMapDataTOP from mapd (v2)'s mapdOut, and only while it's the car's current position's"""
import math
from types import SimpleNamespace
from unittest import mock

from openpilot.cereal import custom, log
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd.live_map_data import osm_map_data
from openpilot.top.mapd.live_map_data.osm_map_data import OUTPUTS_SETTLE_S, POSITION_STALE_S, TW_LIMITS_GOVERNMENT_FIRST, TW_LIMITS_GOVERNMENT_ONLY, \
  TW_LIMITS_OSM_ONLY, OsmMapData
from openpilot.top.mapd.tw_limits import limits as tw_limits
from openpilot.top.mapd.tw_limits.cameras import Found, Spot
from openpilot.top.mapd.tw_limits.enforcement import KINDS, names_of


def location(valid: bool, lat: float = 25.03, lon: float = 121.56, gps_ok: bool | None = None, speed: float | None = None,
             speed_valid: bool = True):
  status = log.LiveLocationKalman.Status.valid if valid else log.LiveLocationKalman.Status.uninitialized
  llk = SimpleNamespace(status=status, gpsOK=valid if gps_ok is None else gps_ok,
                        positionGeodetic=SimpleNamespace(valid=valid, value=[lat, lon, 0.]),
                        calibratedOrientationNED=SimpleNamespace(valid=valid, value=[0., 0., 0.5]))
  if speed is not None:
    llk.velocityDevice = SimpleNamespace(valid=speed_valid, value=[speed, 0., 0.])
  return llk


def mapd_out(speed_limit: float = 13.9, road_name: str = "Zhongshan Rd", next_limit: float = 0., next_distance: float = 0.):
  return SimpleNamespace(speedLimit=speed_limit, roadName=road_name, nextSpeedLimit=next_limit,
                         nextSpeedLimitDistance=next_distance, tileLoaded=True, wayId=123456, waySelectionType="current",
                         roadLevel="none", roadLevelChosen=False)


class Now(dict):
  """SubMaster.recv_time of messages that just came"""
  def __getitem__(self, service):
    return osm_map_data.time.monotonic()


class FakeSM(dict):
  def __init__(self, llk, alive: bool = True, mapd: bool = True, pid: int = 4321, out=None, out_alive: bool = True,
               out_valid: bool = True, v_ego: float | None = None, fix: bool | None = None):
    """fix: the GPS has one, as the localizer has a position unless said"""
    processes = [SimpleNamespace(name="mapd_manager", running=True, pid=1234), SimpleNamespace(name="mapd", running=mapd, pid=pid)]
    super().__init__(liveLocationKalman=llk, managerState=SimpleNamespace(processes=processes),
                     mapdOut=mapd_out() if out is None else out, carState=SimpleNamespace(vEgo=v_ego or 0.))
    self.alive = {'liveLocationKalman': alive, 'managerState': True, 'mapdOut': out_alive, 'carState': v_ego is not None}
    self.valid = {'mapdOut': out_valid, 'carState': True, 'gpsLocation': False, 'gpsLocationExternal': True}
    fix = llk.positionGeodetic.valid if fix is None else fix
    self['gpsLocationExternal'] = SimpleNamespace(hasFix=fix, latitude=25., longitude=121.5, bearingDeg=0., horizontalAccuracy=3.,
                                                  speedAccuracy=0.5, speed=v_ego or 0.)
    self.recv_time, self.logMonoTime = Now(), dict.fromkeys(self.valid, id(self))


class TestOsmMapData(OpenpilotTestCase):
  def _data(self):
    data = OsmMapData()
    self.pm = mock.MagicMock()
    vars(data).update(pm=self.pm)
    self.out = mapd_out()
    return data

  def _tick(self, data, t: float, valid: bool, alive: bool = True, mapd: bool = True, pid: int = 4321, out_alive: bool = True,
            out_valid: bool = True, **llk):
    vars(data).update(sm=FakeSM(location(valid, **llk), alive, mapd, pid, self.out, out_alive and mapd, out_valid))
    with mock.patch.object(osm_map_data.time, "monotonic", return_value=t):
      data.update_location()
    data.publish()
    return self.pm.send.call_args[0][1]

  def _ready(self, data, t: float, **kw):
    """from a reset (mapd started, the position back) at t - OUTPUTS_SETTLE_S: current once that's passed"""
    for dt, current in ((OUTPUTS_SETTLE_S, False), (0.1, False), (0., True)):
      msg = self._tick(data, t - dt, True, **kw)
      assert msg.liveMapDataTOP.speedLimitValid == current, dt
    return msg

  def _settled(self, data, t: float, **kw):
    """as _ready, without its check that a limit's then valid"""
    for dt in (OUTPUTS_SETTLE_S, 0.1, 0.):
      msg = self._tick(data, t - dt, True, **kw)
    return msg

  def test_a_tick_that_fails_sends_nothing(self):
    # mapd_manager logs it and goes on. The place before as if it were now would keep its limit and camera; not sent, what reads it
    # drops them by the message's age
    data = self._data()
    self._ready(data, 100.)
    sent, sm = self.pm.send.call_count, mock.Mock()
    for failing in ("sm", "update_location"):
      with mock.patch.object(data, "sm", sm), mock.patch.object(data, "update_location", side_effect=ValueError("bad")) as update:
        if failing == "sm":
          sm.update.side_effect = ValueError("bad")
        with self.assertRaises(ValueError):
          data.tick()
        sm.update.side_effect = None
        assert update.called == (failing == "update_location") and self.pm.send.call_count == sent
    assert self._tick(data, 100.2, True).liveMapDataTOP.speedLimitValid

  def test_limit_and_name_from_mapd_out(self):
    data = self._data()
    msg = self._ready(data, 100.)
    lmd = msg.liveMapDataTOP
    assert msg.valid and lmd.speedLimitValid and abs(lmd.speedLimit - 13.9) < 1e-6 and lmd.roadName == "Zhongshan Rd"
    self.out.speedLimit = 0.  # a road without one
    msg = self._tick(data, 101., True)
    assert msg.valid and not msg.liveMapDataTOP.speedLimitValid and msg.liveMapDataTOP.roadName == "Zhongshan Rd"

  def test_only_while_position_current(self):
    data = self._data()
    self._ready(data, 100.)
    # a short loss: still the position from a moment ago
    assert self._tick(data, 100. + POSITION_STALE_S - 1., False).liveMapDataTOP.speedLimitValid
    # lost for longer: not valid
    for t in (100. + POSITION_STALE_S + 0.1, 200.):
      msg = self._tick(data, t, False)
      assert not msg.valid and not msg.liveMapDataTOP.speedLimitValid, t
    # back: mapd still has the old road until it read the GPS again, current again after OUTPUTS_SETTLE_S
    assert self._ready(data, 203.).liveMapDataTOP.speedLimitValid

  def test_taiwans_data_fails(self):
    # it raises on every tick: mapd's road and OSM's limit go on, no camera, and they say they aren't known
    data = self._data()
    self._ready(data, 100., speed=10.)
    data.cameras_known = True
    data.camera_watch.last_passed = 7
    with mock.patch.object(data.tw_limits, "update", side_effect=ValueError("bad")), mock.patch.object(osm_map_data, "cloudlog") as log:
      data.heading = 0.
      for i in range(1, 6):
        llk = location(True, speed=10.)
        llk.velocityNED = SimpleNamespace(valid=True, value=[10., 0., 0.])
        vars(data).update(sm=FakeSM(llk, out=self.out))
        with mock.patch.object(osm_map_data.time, "monotonic", return_value=100. + 0.2 * i):
          data.update_location()
        data.publish()
        lmd = self.pm.send.call_args[0][1].liveMapDataTOP
        assert lmd.speedLimitValid and abs(lmd.speedLimit - 13.9) < 1e-6 and str(lmd.speedLimitSource) == "osm" and lmd.roadName == "Zhongshan Rd"
        assert not lmd.speedCamera.known and not lmd.speedCamera.ahead and lmd.speedCamera.passedId == 0 and not lmd.enforcement.ahead
    assert log.exception.call_count == 1

  def test_speed_only_from_a_localizer_sending(self):
    data = self._data()
    self._ready(data, 100., speed=10.)
    assert data.speed == 10.
    self._tick(data, 100.2, True, alive=False, speed=0.)  # its last message, not the car's speed now
    assert data.speed is None

  def test_only_while_mapd_runs(self):
    # TOP (F-06, F-08): SubMaster keeps mapd's last message when it stops or crashes: not valid then
    data = self._data()
    self._ready(data, 100.)
    msg = self._tick(data, 101., True, mapd=False)
    assert not msg.valid and not msg.liveMapDataTOP.speedLimitValid
    self._ready(data, 104.)
    sm = FakeSM(location(True), out=self.out)
    sm["managerState"] = SimpleNamespace(processes=[])  # none received yet: not known to run
    vars(data).update(sm=sm)
    data.publish()
    assert not self.pm.send.call_args[0][1].valid

  def test_mapd_not_sending(self):
    # running, but no mapdOut for a while (SubMaster's alive) or one it says isn't valid: not current
    data = self._data()
    self._ready(data, 100.)
    for kw in ({"out_alive": False}, {"out_valid": False}):
      msg = self._tick(data, 101., True, **kw)
      assert not msg.valid and not msg.liveMapDataTOP.speedLimitValid and msg.liveMapDataTOP.roadName == "", kw
    assert self._tick(data, 102., True).liveMapDataTOP.speedLimitValid

  def test_new_mapd_settles(self):
    # TOP (B-08): another mapd (another pid, also restarted between two ticks): its first messages, or the last of the
    # one before (SubMaster), aren't the position's yet
    data = self._data()
    self._ready(data, 100.)
    self._ready(data, 103., pid=5555)
    for t, valid in ((104., False), (104.5, False), (105., True)):
      assert self._tick(data, t, True, pid=6666).liveMapDataTOP.speedLimitValid == valid, t
    # a new drive: the position comes back after it was stale, the same mapd
    for t in (200., 300.):
      self._tick(data, t, False, pid=6666)
    assert self._ready(data, 302., pid=6666).liveMapDataTOP.speedLimitValid

  def test_saved_position_isnt_current(self):
    data = self._data()
    data.last_position = osm_map_data.Coordinate(25.0, 121.5)
    assert not self._tick(data, 100., False).liveMapDataTOP.speedLimitValid

  def test_localizer_not_sending(self):
    # TOP (F-39): SubMaster keeps the last message once the localizer stops: its valid position isn't current
    data = self._data()
    self._ready(data, 100.)
    for t in (100. + POSITION_STALE_S + 0.1, 200.):
      msg = self._tick(data, t, True, alive=False)
      assert not msg.valid and not msg.liveMapDataTOP.speedLimitValid, t

  def test_manager_not_sending(self):
    # TOP (B-30): SubMaster keeps the last managerState: a hung manager's mapd looked running forever
    data = self._data()
    self._ready(data, 100.)
    vars(data).update(sm=FakeSM(location(True), out=self.out))
    data.sm.alive['managerState'] = False
    data.publish()
    msg = self.pm.send.call_args[0][1]
    assert not msg.valid and not msg.liveMapDataTOP.speedLimitValid

  def test_road_name_only_while_current(self):
    # TOP (B-31): as the limits: with the GPS lost, mapd still has the last road, and it stayed on the HUD
    data = self._data()
    assert self._ready(data, 100.).liveMapDataTOP.roadName == "Zhongshan Rd"
    for t in (101., 103., 100. + POSITION_STALE_S - 0.1):
      assert self._tick(data, t, False).liveMapDataTOP.roadName == "Zhongshan Rd", t
    for t in (100. + POSITION_STALE_S + 0.1, 120.):
      assert self._tick(data, t, False).liveMapDataTOP.roadName == "", t

  def test_speed_limit_not_a_number(self):
    # TOP (B-33): what isn't a finite number is none
    data = self._data()
    self._ready(data, 100.)
    for value in (math.nan, math.inf, -math.inf, -5.):
      self.out.speedLimit = value
      msg = self._tick(data, 101., True)
      assert msg.liveMapDataTOP.speedLimit == 0. and not msg.liveMapDataTOP.speedLimitValid, value
    assert osm_map_data.finite_number(10 ** 400) is None and osm_map_data.finite_number(25) == 25.
    assert osm_map_data.finite_number(True) is None

  def test_needs_gps(self):
    # TOP (B-38): a position locationd calls valid but has no recent fix for (dead reckoning) isn't current
    data = self._data()
    for t in (100., 100. + OUTPUTS_SETTLE_S, 100. + POSITION_STALE_S + 0.1):
      assert not self._tick(data, t, True, gps_ok=False).liveMapDataTOP.speedLimitValid, t

  def test_position_that_isnt_a_place(self):
    data = self._data()
    for lat, lon in ((math.nan, 121.56), (25.03, math.inf), (91., 121.56), (25.03, -181.)):
      for t in (100., 100. + OUTPUTS_SETTLE_S):
        assert not self._tick(data, t, True, lat=lat, lon=lon).liveMapDataTOP.speedLimitValid, (lat, lon)

  def test_limit_ahead_from_mapd(self):
    # TOP (F-44): what isn't a limit at a distance ahead is none, not a crash nor a limit starting here
    data = self._data()
    for limit, distance in ((0., 300.), (-5., 300.), (math.nan, 300.), (math.inf, 300.), (22.2, 0.), (22.2, -10.),
                            (22.2, math.nan), (22.2, math.inf)):
      self.out.nextSpeedLimit, self.out.nextSpeedLimitDistance = limit, distance
      vars(data).update(sm=FakeSM(location(True), out=self.out))
      assert data.get_next_speed_limit_and_distance() == (0., 0.), (limit, distance)
      data.publish()  # and the message goes out
    self.out.nextSpeedLimit, self.out.nextSpeedLimitDistance = 22.2, 450.
    msg = self._ready(data, 100.)
    assert data.get_next_speed_limit_and_distance() == (22.2, 450.)
    assert msg.liveMapDataTOP.speedLimitAheadValid and msg.liveMapDataTOP.speedLimitAheadDistance == 450.
    msg = self._tick(data, 100. + POSITION_STALE_S + 0.1, False)
    assert not msg.liveMapDataTOP.speedLimitAheadValid

  def test_limit_past_any_posted_one(self):
    # TOP (F-51): 255 km/h let a unit mistake through (km/h read as mph); posted limits reach 150 km/h
    data = self._data()
    self._ready(data, 100.)
    for kph, valid in ((130., True), (150., True), (93. * 1.609344, True), (152., False), (100. * 1.609344, False),
                       (255., False)):
      self.out.speedLimit = kph / 3.6
      assert self._tick(data, 101., True).liveMapDataTOP.speedLimitValid == valid, kph

  def test_writes_no_params(self):
    # mapd v1 read the position from LastGPSPosition (/dev/shm/params), written here; v2 reads the GPS itself
    data = self._data()
    with mock.patch.object(data, "params") as params:
      self._ready(data, 100.)
    params.put.assert_not_called()
    assert not hasattr(data, "mem_params")

  def test_held_while_stopped(self):
    # TOP (B-43 for mapd v2): stopped or creeping, mapd's way and direction come from the GPS bearing, noise then (the
    # road crossing's limit at a junction's light). Held at the last ones from moving, until it moves on or creeps
    # HOLD_MAX_DISTANCE
    data = self._data()
    self.out = mapd_out(15., "中豐路", 60 / 3.6, 120.)
    self._ready(data, 100., speed=10.)
    self.out = mapd_out(25., "民族路", 0., 0.)  # stopped at the light: mapd took the road crossing
    msg = self._tick(data, 100.1, True, speed=0.3)
    assert (msg.liveMapDataTOP.speedLimit, msg.liveMapDataTOP.roadName) == (15., "中豐路")
    assert abs(msg.liveMapDataTOP.speedLimitAhead - 60 / 3.6) < 1e-4  # a Float32 in the message
    for n in range(100):  # 10 s creeping at 0.3 m/s: 3 m
      msg = self._tick(data, 100.2 + 0.1 * n, True, speed=0.3)
    assert msg.liveMapDataTOP.speedLimit == 15.
    msg = self._tick(data, 110.3, True, speed=5.)  # moving on: mapd's own
    assert (msg.liveMapDataTOP.speedLimit, msg.liveMapDataTOP.roadName) == (25., "民族路")
    # a queue: past HOLD_MAX_DISTANCE crept, mapd's own again
    msg = self._tick(data, 110.4, True, speed=1.5)
    self.out = mapd_out(15., "中豐路")
    assert self._tick(data, 110.5, True, speed=1.5).liveMapDataTOP.speedLimit == 25.
    for n in range(int(osm_map_data.HOLD_MAX_DISTANCE / 0.15) + 1):
      msg = self._tick(data, 110.6 + 0.1 * n, True, speed=1.5)
    assert msg.liveMapDataTOP.speedLimit == 15.
    # no speed from the localizer: mapd's own
    data = self._data()
    self._ready(data, 300., speed=10.)
    self.out = mapd_out(15., "中豐路")
    assert self._tick(data, 300.1, True).liveMapDataTOP.speedLimit == 15.

  def test_none_until_moving_at_a_start(self):
    # a drive starting stopped (or the GPS back after a tunnel): mapd's first road is the stopped GPS bearing's, noise
    # (0000005d: the opposite carriageway, 12 s). None of it until moving, or HOLD_MAX_DISTANCE crept
    data = self._data()
    self.out = mapd_out(25., "羅斯福路六段", 40 / 3.6, 80.)
    msg = self._settled(data, 200., speed=0.)
    live = msg.liveMapDataTOP
    assert (live.speedLimit, live.speedLimitValid, live.roadName, live.roadKnown) == (0., False, "", False)
    assert (live.speedLimitAhead, live.speedLimitAheadValid) == (0., False)
    for n in range(50):  # 5 s creeping at 0.5 m/s: 2.5 m
      assert self._tick(data, 200.1 + 0.1 * n, True, speed=0.5).liveMapDataTOP.speedLimit == 0.
    live = self._tick(data, 205.2, True, speed=4.).liveMapDataTOP  # moving: mapd's, its bearing now the car's
    assert (live.speedLimit, live.roadName, live.roadKnown) == (25., "羅斯福路六段", True)
    assert abs(live.speedLimitAhead - 40 / 3.6) < 1e-4
    # a queue from the start: past HOLD_MAX_DISTANCE crept, mapd's
    data = self._data()
    self.out = mapd_out(25., "羅斯福路六段")
    assert self._settled(data, 300., speed=1.5).liveMapDataTOP.speedLimit == 0.
    t = 300.
    while data.slow_distance < osm_map_data.HOLD_MAX_DISTANCE:
      t += 0.1
      msg = self._tick(data, t, True, speed=1.5)
    assert msg.liveMapDataTOP.speedLimit == 25.
    # the GPS lost (a tunnel) and back stopped: nothing held from before it, none until moving
    data = self._data()
    self._ready(data, 400., speed=10.)
    self._tick(data, 401., False, speed=0.)
    assert data.held is not None
    self._tick(data, 401. + osm_map_data.POSITION_STALE_S + 0.1, False, speed=0.)
    assert data.held is None
    msg = self._settled(data, 410., speed=0.)
    assert (msg.liveMapDataTOP.speedLimit, msg.liveMapDataTOP.roadKnown) == (0., False)

  def test_held_at_mapd_managers_rate(self):
    # mapd_manager ticks 5 times a second
    data = self._data()
    self.out = mapd_out(15., "中豐路")
    self._ready(data, 100., speed=10.)
    self.out = mapd_out(25., "民族路")
    limits = [self._tick(data, 100. + 0.2 * n, True, speed=1.5).liveMapDataTOP.speedLimit for n in range(1, 80)]
    assert abs(limits.index(25.) - osm_map_data.HOLD_MAX_DISTANCE / 1.5 / 0.2) <= 1.5
    # ticks a second apart and later are counted too (0 < dt < 1 skipped them: never released)
    data = self._data()
    self.out = mapd_out(15., "中豐路")
    self._ready(data, 100., speed=10.)
    self.out = mapd_out(25., "民族路")
    t, msgs = 100., []
    for _ in range(int(osm_map_data.HOLD_MAX_DISTANCE / 1.5) + 2):  # 1.5 m/s, a tick a second (one 1.6 s late)
      t += 1.6 if not msgs else 1.0
      msgs.append(self._tick(data, t, True, speed=1.5).liveMapDataTOP.speedLimit)
    released = math.ceil((osm_map_data.HOLD_MAX_DISTANCE - 1.5 * 1.6) / 1.5)  # the tick the crept distance passes it
    assert msgs.index(25.) == released and set(msgs[:released]) == {15.} and set(msgs[released:]) == {25.}
    # a speed that isn't valid, or none: mapd's own meanwhile, what's held kept (not mapd's then) and the creeping too
    data = self._data()
    self.out = mapd_out(15., "中豐路")
    self._ready(data, 200., speed=10.)
    self._tick(data, 201., True, speed=0.5)
    self.out = mapd_out(25., "民族路")
    assert self._tick(data, 202., True, speed=0.5).liveMapDataTOP.speedLimit == 15.
    assert self._tick(data, 203., True, speed=10., speed_valid=False).liveMapDataTOP.speedLimit == 25.
    assert self._tick(data, 204., True).liveMapDataTOP.speedLimit == 25.
    assert self._tick(data, 205., True, speed=0.5).liveMapDataTOP.speedLimit == 15.  # held as before, 1 m crept
    # nor is what was crept reset: past HOLD_MAX_DISTANCE with it, released
    t = 205.
    while data.slow_distance < osm_map_data.HOLD_MAX_DISTANCE - 1.:
      t += 1.
      assert self._tick(data, t, True, speed=1.5).liveMapDataTOP.speedLimit == 15.
    self._tick(data, t + 1., True)
    assert self._tick(data, t + 2., True, speed=1.5).liveMapDataTOP.speedLimit == 25.

  def test_road_known(self):
    # mapd has the car on a road, with a limit or without one (the resolver drops the map's last limit on another road)
    data = self._data()
    assert self._ready(data, 100.).liveMapDataTOP.roadKnown
    self.out.speedLimit = 0.
    assert self._tick(data, 101., True).liveMapDataTOP.roadKnown
    for field, value in (("tileLoaded", False), ("wayId", 0), ("waySelectionType", "fail")):
      setattr(self.out, field, value)
      assert not self._tick(data, 102., True).liveMapDataTOP.roadKnown, field
      self.out = mapd_out(speed_limit=0.)
    for kw in ({"out_alive": False}, {"out_valid": False}, {"mapd": False}):  # not current: none
      assert not self._tick(data, 103., True, **kw).liveMapDataTOP.roadKnown, kw
    assert not self._tick(data, 103. + POSITION_STALE_S + 0.1, False).liveMapDataTOP.roadKnown

  def test_past_the_maps_edge(self):
    # mapd keeps its last road where there's no map file: that road's limit went on for as long as the car drove there
    data = self._data()
    self.out = mapd_out(next_limit=10., next_distance=100.)
    assert self._ready(data, 100.).liveMapDataTOP.speedLimitValid
    self.out.tileLoaded = False
    live = self._tick(data, 101., True).liveMapDataTOP
    assert (live.speedLimit, live.speedLimitValid, live.speedLimitAheadValid, live.roadKnown) == (0., False, False, False)
    self.out = mapd_out()  # maps without way ids (mapd v1's): their limits all the same
    self.out.wayId = 0
    assert self._tick(data, 102., True).liveMapDataTOP.speedLimitValid

  def test_road_level_as_sent(self):
    # what mapd_manager takes the driver's choice by: what's shown
    data = self._data()
    assert data.road_level == "none"
    self.out.roadLevel = "either"
    assert str(self._ready(data, 100.).liveMapDataTOP.roadLevel) == data.road_level == "either"
    self._tick(data, 101., True, out_alive=False)
    assert data.road_level == "none"


M_PER_DEG = tw_limits.M_PER_DEG


class TestTwLimits(OpenpilotTestCase):
  """TOP: Taiwan's limits (top/mapd/tw_limits) on the road mapd has the car on, instead of OSM's"""
  ROAD = {"line": [[[0, 24900000, 121200000], [20000, round((24.9 + 20000 / M_PER_DEG) * 1e6), 121200000]]],
          "up": [[1000, 60, 0], [3000, 50, 0]], "down": [[9000, 70, 0]]}

  def _data(self, source: int = TW_LIMITS_GOVERNMENT_FIRST, cameras=()):
    data = OsmMapData()
    self.pm, self.out = mock.MagicMock(), mapd_out(40 / 3.6)  # OSM's limit
    data.tw_limits.load({"built": "2026-12-23", "provincial": {"routes": {"台3": self.ROAD}}, "cameras": {"list": [list(c) for c in cameras]}})
    vars(data).update(pm=self.pm, params=mock.MagicMock(get=lambda key, **kw: source if key == "TwLimitsSource" else None))
    refresh = mock.patch.object(data.tw_limits, "refresh")
    refresh.start()
    self.addCleanup(refresh.stop)
    vars(self.out).update(wayRef="3", highwayClass="primary", wayName="中豐路")
    return data

  def _at(self, data, t: float, m: float, north: float = 15., known: bool = True, **sm):
    """on the road, m along it, north m/s (south below 0). known: the localizer has a speed"""
    llk = location(True, 24.9 + m / M_PER_DEG, 121.2, speed=abs(north), speed_valid=known)
    llk.velocityNED = SimpleNamespace(valid=known, value=[north, 0.1, 0.])
    vars(data).update(sm=FakeSM(llk, out=self.out, **sm))
    with mock.patch.object(osm_map_data.time, "monotonic", return_value=t):
      data.update_location()
    data.publish()
    return self.pm.send.call_args[0][1].liveMapDataTOP

  def _start(self, data, t: float, m: float, **kw):
    for dt in (OUTPUTS_SETTLE_S, 0.2):
      self._at(data, t - dt, m, **kw)
    return self._at(data, t, m, **kw)

  def _kph(self, live):
    return round(live.speedLimit * 3.6), str(live.speedLimitSource), (round(live.speedLimitAhead * 3.6), round(live.speedLimitAheadDistance))

  def test_government_first(self):
    data = self._data()
    self.out.nextSpeedLimit, self.out.nextSpeedLimitDistance = 30 / 3.6, 200.  # OSM's, on this road: not used
    live = self._start(data, 100., 2500.)
    assert self._kph(live) == (60, "sign", (50, 500)) and live.speedLimitValid and live.speedLimitAheadValid and live.roadName == "Zhongshan Rd"
    live = self._at(data, 100.2, 3003.)
    assert self._kph(live) == (50, "sign", (0, 0)) and not live.speedLimitAheadValid
    # another road, without the government's: OSM's, both
    self.out.wayRef = ""
    assert self._kph(self._at(data, 100.4, 3006.)) == (40, "osm", (30, 200))
    self.out.speedLimit = 0.
    assert self._kph(self._at(data, 100.6, 3009.)) == (0, "none", (30, 200))

  def test_which_of_a_signs_two_ahead(self):
    # OSM's next limit is only for which of the government's it will be
    data = self._data()
    next(s for s in data.tw_limits.roads["台3"].segments[True] if s.limit == 50).other = 40
    self.out.speedLimit, self.out.nextSpeedLimit, self.out.nextSpeedLimitDistance = 60 / 3.6, 40 / 3.6, 300.
    assert self._kph(self._start(data, 100., 2700.)) == (60, "sign", (40, 300))
    for wrong in (math.nan, 0., -5.):  # mapd has none
      self.out.nextSpeedLimitDistance = wrong
      assert self._kph(self._at(data, 100.2, 2703.)) == (60, "sign", (50, 297)), wrong
    self.out.nextSpeedLimitDistance = 295.
    with mock.patch.object(osm_map_data, "Way", wraps=osm_map_data.Way) as way:
      assert self._kph(self._at(data, 100.4, 2705.))[2] == (40, 295) and way.call_args[0][4] == (40 / 3.6, 295.)
      self.out.nextSpeedLimit = 0.
      self._at(data, 100.6, 2708.)
      assert way.call_args[0][4] == osm_map_data.NONE_AHEAD

  def test_direction(self):
    data = self._data()
    assert self._kph(self._start(data, 100., 6000., north=-15.))[0] == 70

  def test_only_one(self):
    data = self._data(TW_LIMITS_GOVERNMENT_ONLY)
    self.out.nextSpeedLimit, self.out.nextSpeedLimitDistance = 30 / 3.6, 200.
    assert self._kph(self._start(data, 100., 2500.)) == (60, "sign", (50, 500))
    self.out.wayRef = ""
    live = self._at(data, 100.2, 2503.)
    assert self._kph(live) == (0, "none", (0, 0)) and not live.speedLimitValid and live.roadKnown
    # and OSM's elsewhere than in Taiwan
    data.last_position = osm_map_data.Coordinate(35., 139.)
    assert data.osm_limits
    data = self._data(TW_LIMITS_OSM_ONLY)
    self.out.nextSpeedLimit, self.out.nextSpeedLimitDistance = 30 / 3.6, 200.
    assert self._kph(self._start(data, 100., 2500.)) == (40, "osm", (30, 200))

  def _no_road(self):
    """mapd has none where the GPS is"""
    vars(self.out).update(wayId=0, wayRef="", highwayClass="unknown", wayName="", roadName="", waySelectionType="fail", speedLimit=0.)

  def _other_road(self):
    """mapd has it on the street that crosses, by the GPS 20 m aside"""
    vars(self.out).update(wayId=7, wayRef="", highwayClass="tertiary", wayName="金華街", roadName="金華街", waySelectionType="current", speedLimit=30 / 3.6)

  def test_gps_aside_of_the_road(self):
    # 0000005b, 羅斯福路 between tall buildings: the GPS 20 to 40 m aside, mapd on a crossing street for 6 s and then on no road for 26 s,
    # and no limit
    for source, limits in ((TW_LIMITS_GOVERNMENT_FIRST, ((60, "sign", (50, 340)), (50, "sign", (0, 0)))),
                           (TW_LIMITS_GOVERNMENT_ONLY, ((60, "sign", (50, 340)), (50, "sign", (0, 0)))),
                           (TW_LIMITS_OSM_ONLY, ((0, "none", (0, 0)), (0, "none", (0, 0))))):
      data = self._data(source)
      self._start(data, 100., 2600.)
      self._other_road()
      for n in range(1, 20):
        live = self._at(data, 100. + 0.2 * n, 2600. + 3 * n)
      assert self._kph(live) == ((0, "none", (0, 0)) if source == TW_LIMITS_GOVERNMENT_ONLY else (30, "osm", (0, 0))) and live.roadName == "金華街"
      self._no_road()
      live = self._at(data, 104., 2660.)
      assert self._kph(live) == limits[0] and live.speedLimitValid == (limits[0][0] > 0), source
      # the road isn't mapd's, nor its name known: only its limits, and nothing to say of the GPS
      assert not live.roadKnown and live.roadName == "" and not live.goesOn and not live.placeKnown
      for n in range(1, 146):
        live = self._at(data, 104. + 0.2 * n, 2660. + 3 * n)
      assert self._kph(live) == limits[1], source
      # 500 m since it was known, that's all
      assert self._kph(self._at(data, 133.2, 3098.))[0] == limits[1][0]
      assert self._kph(self._at(data, 133.4, 3101.)) == (0, "none", (0, 0)) and data.numbered is None

  def _aside(self):
    data = self._data()
    self._start(data, 100., 3500.)
    self._no_road()
    assert self._kph(self._at(data, 100.2, 3503.)) == (50, "sign", (0, 0))
    return data

  def test_not_on_the_road_any_more(self):
    data = self._aside()
    assert self._kph(self._at(data, 100.4, 3506., north=-15.))[0] == 0  # turned back
    assert self._kph(self._at(data, 100.6, 3509.))[0] == 0  # and not again before mapd has it on the road
    data = self._aside()
    assert self._kph(self._at(data, 100.4, 3606.))[0] == 0  # not where it would be on it
    # mapd without its maps can't tell
    data = self._aside()
    self.out.tileLoaded = False
    assert self._kph(self._at(data, 100.4, 3506.))[0] == 0
    self.out.tileLoaded = True
    assert self._kph(self._at(data, 100.6, 3509.))[0] == 50
    # a position gone, or this process held up
    data = self._aside()
    llk = location(False, speed=15.)
    vars(data).update(sm=FakeSM(llk, out=self.out))
    with mock.patch.object(osm_map_data.time, "monotonic", return_value=100.4):
      data.update_location()
    assert data.numbered is None and self._kph(self._at(data, 100.6, 3509.))[0] == 0
    data = self._aside()
    assert self._kph(self._at(data, 102.9, 3543.))[0] == 0
    # without the localizer's speed what was driven isn't known
    data = self._aside()
    self._at(data, 100.4, 3506., known=False)
    assert self._kph(self._at(data, 100.6, 3509.))[0] == 0

  def test_on_another_road_for_longer(self):
    for driven, limit in ((96, 50), (105, 0)):
      data = self._data()
      self._start(data, 100., 3500.)
      self._other_road()
      for n in range(1, driven // 3 + 1):
        self._at(data, 100. + 0.2 * n, 3500. + 3 * n)
      self._no_road()
      t = 100. + 0.2 * (driven // 3 + 1)
      assert self._kph(self._at(data, t, 3503. + driven))[0] == limit, driven
      # mapd on the road again: from there
      vars(self.out).update(wayId=1, wayRef="3", highwayClass="primary", waySelectionType="current")
      assert self._kph(self._at(data, t + 0.2, 3506. + driven))[0] == 50
      self._no_road()
      assert self._kph(self._at(data, t + 0.4, 3509. + driven))[0] == 50

  def test_not_known_isnt_off_the_other_road(self):
    # on another road for 60 m, then mapd can't tell for driven m: they count as on that one, and don't make OTHER_ROAD_MAX_M longer
    for pause in ({"tileLoaded": False}, {"alive": False}):
      for driven, limit in ((30, 50), (60, 0)):
        data = self._data()
        self._start(data, 100., 3500.)
        self._other_road()
        t, m = 100., 3500.
        for n in range((60 + driven) // 3):
          if n == 20:
            self.out.tileLoaded = pause.get("tileLoaded", True)
          t, m = t + 0.2, m + 3.
          live = self._at(data, t, m, out_alive=n < 20 or pause.get("alive", True))
        assert not live.speedLimitValid
        self.out.tileLoaded = True
        self._no_road()
        assert self._kph(self._at(data, t + 0.2, m + 3.))[0] == limit, (pause, driven)
      # not after mapd had it on none: then it's the numbered road it goes along
      data = self._aside()
      self.out.tileLoaded = False
      t, m = 100.2, 3503.
      for _ in range(50):
        t, m = t + 0.2, m + 3.
        self._at(data, t, m)
      self.out.tileLoaded = True
      assert self._kph(self._at(data, t + 0.2, m + 3.))[0] == 50

  def test_new_data_beside_the_road(self):
    # an update of the data while the car's beside the road: the new one's limits, and none if the road isn't in it any more
    for up, limit in (([[1000, 60, 0], [3000, 40, 0]], 40), (None, 0)):
      data = self._aside()
      routes = {"台3": {**self.ROAD, "up": up}} if up is not None else {}
      new = tw_limits.TwLimits()
      new.load({"built": "2026-12-31", "provincial": {"routes": routes}, "cameras": {"list": []}})
      with mock.patch.object(data.tw_limits, "refresh", side_effect=lambda data=data, new=new: data.tw_limits._take(new)):
        assert self._kph(self._at(data, 101.2, 3518.))[0] == limit
      assert (data.numbered is None) == (limit == 0) and (data.numbered is None or data.numbered.road is new.roads["台3"])

  def test_stopped_aside_of_the_road(self):
    # held as from moving, with the GPS' noise for a heading
    data = self._aside()
    for n in range(1, 100):
      live = self._at(data, 100.2 + 0.2 * n, 3503., north=0.01 * (-1) ** n)
    assert self._kph(live) == (50, "sign", (0, 0))
    assert self._kph(self._at(data, 120.2, 3504.))[0] == 50

  def _camera_drive(self, source: int = TW_LIMITS_GOVERNMENT_FIRST, m: float = 1000.):
    """on 台3 at m, 15 m/s, a stretch from 2 km to 4 km ahead"""
    where = round((24.9 + 2000 / M_PER_DEG) * 1e6), 121200000
    data = self._data(source, cameras=[(*where, 60, 0, "台3", 2000, 4000, "台3線2K至4K(區間測速)")])
    live = self._start(data, 100., m)
    self.t, self.m = 100., m
    return data, live

  def _drive_to(self, data, m: float, **kw):
    while self.m < m:
      self.t, self.m = self.t + 0.2, self.m + 3.
      live = self._at(data, self.t, self.m, **kw)
    return live

  def test_speed_camera(self):
    # whatever the limits are: the one ahead with its limit and how far it is, then the stretch
    for source in (TW_LIMITS_GOVERNMENT_FIRST, TW_LIMITS_GOVERNMENT_ONLY, TW_LIMITS_OSM_ONLY):
      data, live = self._camera_drive(source)
      camera = live.speedCamera
      assert camera.known and not camera.ahead and camera.passedId == 0 and not camera.inStretch  # 1 km before: not yet, at this speed
      live = self._drive_to(data, 1700.)
      camera = live.speedCamera
      assert camera.ahead and camera.average and round(camera.limit * 3.6) == 60 and abs(camera.distance - 300.) < 4. and camera.id > 0
      assert round(live.speedLimit * 3.6) == (40 if source == TW_LIMITS_OSM_ONLY else 60)
      camera_id = camera.id
      camera = self._drive_to(data, 2500.).speedCamera
      assert not camera.ahead and camera.passedId == camera_id and camera.inStretch and round(camera.stretchLimit * 3.6) == 60
      assert abs(camera.stretchLeft - 1500.) < 6. and abs(camera.stretchAverage - 15.) < 0.1 and camera.stretchLength == 2000.
      camera = self._drive_to(data, 4010.).speedCamera
      assert camera.known and not camera.inStretch and not camera.ahead and camera.stretchLeft == 0.

  def test_speed_camera_without_a_position(self):
    # a tunnel: the stretch goes on, with the localizer's speed if it has one
    data, _ = self._camera_drive()
    self._drive_to(data, 2100.)
    for _ in range(100):
      self.t += 0.2
      llk = location(False, speed=15.)
      llk.velocityNED = SimpleNamespace(valid=False, value=[0., 0., 0.])
      vars(data).update(sm=FakeSM(llk, out=self.out))
      with mock.patch.object(osm_map_data.time, "monotonic", return_value=self.t):
        data.update_location()
    data.publish()
    camera = self.pm.send.call_args[0][1].liveMapDataTOP.speedCamera
    assert camera.known and camera.inStretch and abs(camera.stretchLeft - 1600.) < 25. and abs(camera.stretchAverage - 15.) < 0.1

  def test_speed_cameras_known(self):
    # in Taiwan, with data of them, and maps to say which road the car is on; mapd without its map for a moment changes nothing
    data, live = self._camera_drive()
    assert live.speedCamera.known
    self.out.tileLoaded = False
    assert self._at(data, 105., 1500.).speedCamera.known
    assert not self._at(data, 100. + osm_map_data.CAMERAS_KNOWN_S + 1., 1500.).speedCamera.known
    self.out.tileLoaded = True
    assert self._at(data, 112., 1500.).speedCamera.known
    assert not self._start(self._data(), 100., 1500.).speedCamera.known
    data, _ = self._camera_drive()
    self._at(data, 101., 1500.)
    vars(data).update(sm=FakeSM(location(True, 35., 139., speed=15.), out=self.out))
    with mock.patch.object(osm_map_data.time, "monotonic", return_value=101.2):
      data.update_location()
    data.publish()
    assert not self.pm.send.call_args[0][1].liveMapDataTOP.speedCamera.known

  def test_street_camera(self):
    lat, lon = round((24.9 + 1000 / M_PER_DEG) * 1e6), 121200000
    data = self._data(cameras=[(lat, lon, 50, 0, "", 0, 0, "中豐路100號前")])
    self.out.wayRef = ""
    self.out.nextSpeedLimit, self.out.nextSpeedLimitDistance = 30 / 3.6, 200.
    assert self._kph(self._start(data, 100., 990.)) == (50, "camera", (30, 200))  # what's ahead is OSM's still

  def test_a_stretchs_average_with_late_ticks(self):
    # mapd_manager held up for 4 s (a download, the logs): the car's 60 m on, over 4 s, not over the 2.5 a tick's time was cut to
    data, _ = self._camera_drive()
    self._drive_to(data, 2100.)
    for _ in range(20):
      self.t, self.m = self.t + 4., self.m + 60.
      camera = self._at(data, self.t, self.m).speedCamera
      assert camera.inStretch and abs(camera.stretchAverage - 15.) < 0.3, camera.stretchAverage

  def test_a_street_camera_beside_the_street(self):
    # its place in the lists 36 m off the street (中興橋's): from far on, till it's passed. It went 90 m before it
    lat, lon = round((24.9 + 2000 / M_PER_DEG) * 1e6), round((121.2 + 36 / (M_PER_DEG * math.cos(math.radians(24.9)))) * 1e6)
    data = self._data(cameras=[(lat, lon, 50, 0, "", 0, 0, "中豐路100號前")])
    self.out.wayRef = ""
    self._start(data, 100., 1500.)
    self.t, self.m = 100., 1500.
    left = []
    while self.m < 2100.:
      camera = self._drive_to(data, self.m + 3.).speedCamera
      if camera.ahead:
        left.append(camera.distance)
    assert len(left) > 100 and min(left) < 20. and camera.passedId > 0

  def test_road_not_known(self):
    # mapd has no road, or not one of this position yet: no limit, not the nearest road's
    for before in (self._no_road, self._other_road):
      data = self._data()
      before()
      self._start(data, 100., 2500.)
      self._no_road()
      for n in range(1, 20):
        assert self._kph(self._at(data, 100. + 0.2 * n, 2500. + 3 * n)) == (0, "none", (0, 0))
    data = self._data()
    live = self._at(data, 100., 2500.)  # OUTPUTS_SETTLE_S
    assert not live.speedLimitValid and self._kph(live)[1] == "none"

  def test_stopped(self):
    # held as it was moving (HOLD_BELOW_SPEED), its source too; the heading of a stopped GPS isn't taken
    data = self._data()
    self._start(data, 100., 2500.)
    self.out.speedLimit = 20 / 3.6
    self.out.wayRef = "9"
    for n in range(10):
      assert self._kph(self._at(data, 100.2 + 0.2 * n, 2503., north=-0.5))[:2] == (60, "sign")
      assert data.heading is not None and abs(data.heading) < 5.
    self.out.wayRef = "3"
    assert self._kph(self._at(data, 103., 2506., north=5.))[:2] == (60, "sign") and data.heading is not None and abs(data.heading) < 5.

  def test_road_level(self):
    # mapd's, as it comes, at a stop too; none while mapd's outputs aren't this position's
    data = self._data()
    live = self._start(data, 100., 2500.)
    assert str(live.roadLevel) == "none" and not live.roadLevelChosen
    for level, chosen in (("surface", False), ("elevated", True), ("either", False)):
      vars(self.out).update(roadLevel=level, roadLevelChosen=chosen)
      for north in (15., 0.):
        live = self._at(data, 100.2, 2503., north=north)
        assert (str(live.roadLevel), live.roadLevelChosen) == (level, chosen)
    vars(data).update(sm=FakeSM(location(True, speed=10.), mapd=False, out=self.out))
    data.publish()
    assert str(self.pm.send.call_args[0][1].liveMapDataTOP.roadLevel) == "none"

  def test_chosen_at_a_stop(self):
    # at a red light on 台3 (60), the driver says the viaduct, a road without the government's limit: OSM's 80 there at once
    data = self._data()
    vars(self.out).update(roadLevel="surface")
    self._start(data, 100., 2500.)
    assert self._kph(self._at(data, 101., 2500., north=0.))[:2] == (60, "sign")
    vars(self.out).update(wayId=77, wayRef="", wayName="高架", roadName="高架", speedLimit=80 / 3.6, highwayClass="trunk")
    assert self._kph(self._at(data, 101.2, 2500., north=0.))[:2] == (60, "sign")  # mapd's own change isn't taken at a stop
    vars(self.out).update(roadLevel="elevated", roadLevelChosen=True)
    live = self._at(data, 101.4, 2500., north=0.)
    assert self._kph(live)[:2] == (80, "osm") and live.roadName == "高架" and live.roadKnown
    self.out.speedLimit = 30 / 3.6  # held from then on
    assert self._kph(self._at(data, 101.6, 2500., north=0.))[:2] == (80, "osm")
    # and back
    vars(self.out).update(wayId=123456, wayRef="3", wayName="中豐路", roadName="中豐路", highwayClass="primary", roadLevel="surface")
    assert self._kph(self._at(data, 101.8, 2500., north=0.))[:2] == (60, "sign")
    # chosen, but mapd has no road
    vars(self.out).update(wayId=0, waySelectionType="fail", wayRef="", speedLimit=0.)
    assert self._kph(self._at(data, 102., 2500., north=0.))[:2] == (60, "sign")

  def test_no_speed(self):
    # no way to tell which way it goes: OSM's
    data = self._data()
    assert self._kph(self._start(data, 100., 2500., known=False))[:2] == (40, "osm")

  def test_position_lost(self):
    # a tunnel: the way it goes after it isn't known until it moves on
    data = self._data()
    self._start(data, 100., 2500.)
    vars(data).update(sm=FakeSM(location(False), out=self.out))
    with mock.patch.object(osm_map_data.time, "monotonic", return_value=100. + POSITION_STALE_S + 1.):
      data.update_location()
    assert data.heading is None and data.tw_limit.limit == 0.

  def test_mobile_cameras(self):
    # a place where there's often one, and the setting
    for on in (True, False):
      data = self._data()
      data.params.get_bool = lambda key, on=on: {"MobileCameraWarning": on, "EnforcementWarning": True}[key]
      data.tw_limits.roads["台3"].spots[True] = [(4000., Spot(9, 60, mobile=True))]
      data.tw_limits.has_cameras = True
      for n in range(11):
        self._at(data, 100. + 0.2 * n, 3300. + 3. * n)
      message = custom.LiveMapDataTOP.new_message().speedCamera
      data.fill_speed_camera(message)
      assert (message.ahead, message.mobile, message.passedId) == (on, on, 0)
      assert not on or (abs(message.distance - 670.) < 1. and round(message.limit * 3.6) == 60)

  def _lost(self, data, seconds: float, speed: float | None = None, v_ego: float | None = None, speed_valid: bool = True):
    """what's told after that long without a position"""
    for _ in range(round(seconds / 0.2)):
      self.t += 0.2
      llk = location(False, speed=speed, speed_valid=speed_valid)
      llk.velocityNED = SimpleNamespace(valid=False, value=[0., 0., 0.])
      vars(data).update(sm=FakeSM(llk, out=self.out, v_ego=v_ego))
      with mock.patch.object(osm_map_data.time, "monotonic", return_value=self.t):
        data.update_location()
    data.publish()
    return self.pm.send.call_args[0][1].liveMapDataTOP

  def test_what_else_is_fined_for(self):
    # with the speed camera, each by itself; the setting
    for on in (True, False):
      data, _ = self._camera_drive()
      data.params.get_bool = lambda key, on=on: {"MobileCameraWarning": True, "EnforcementWarning": on}[key]
      red, close = KINDS["redLight"], KINDS["distance"]
      data.tw_limits.roads["台3"].spots[True] += [(1850., Spot(91, 0, kinds=red | close)), (1880., Spot(93, 0, kinds=KINDS["other"]))]
      live = self._drive_to(data, 1460.)
      assert not live.enforcement.ahead and live.speedCamera.ahead, on  # 25 s, 375 m
      live = self._drive_to(data, 1599.)
      camera, ticket = live.speedCamera, live.enforcement
      assert camera.ahead and abs(camera.distance - 401.) < 4., on
      assert (ticket.ahead, [str(kind) for kind in ticket.kinds]) == ((True, ["redLight", "distance", "other"]) if on else (False, [])), on
      if on:
        assert ticket.id == 91 and abs(ticket.distance - 251.) < 4.
        assert not self._drive_to(data, 1890.).enforcement.ahead
        data.ticket_watch.ahead = Found(Spot(95, 0, kinds=red, place=91), 100.)  # another corner of the same crossing: the same one
        data.publish()
        assert self.pm.send.call_args[0][1].liveMapDataTOP.enforcement.id == 91

  def test_every_kind_has_its_name(self):
    message = custom.LiveMapDataTOP.new_message().enforcement
    message.kinds = names_of(sum(KINDS.values()) & ~KINDS["speed"])
    assert len(message.kinds) == len(KINDS) - 1

  def _without_a_position(self, data, after: float):
    self.t += after
    llk = location(False, speed=15.)
    llk.velocityNED = SimpleNamespace(valid=False, value=[0., 0., 0.])
    vars(data).update(sm=FakeSM(llk, out=self.out))
    with mock.patch.object(osm_map_data.time, "monotonic", return_value=self.t):
      data.update_location()
    data.publish()
    return self.pm.send.call_args[0][1].liveMapDataTOP.speedCamera

  def test_not_running_for_a_while(self):
    # this process held up: nothing is sent while it is, and nothing it sends after is of where the car was before
    for held, m, north in ((4., 1660., 15.), (6., 1690., 15.), (30., 1900., 15.), (30., 2050., 15.), (120., 6000., 15.), (120., 6000., 0.)):
      data, _ = self._camera_drive()
      data.tw_limits.roads["台3"].spots[True].append((1900., Spot(91, 0, kinds=KINDS["redLight"])))
      live = self._drive_to(data, 1600.)
      assert live.speedCamera.ahead and live.enforcement.ahead
      sent = self.pm.send.call_count
      self.t, self.m = self.t + held, m
      for n in range(10):
        live = self._at(data, self.t, self.m, north=north)
        camera = live.speedCamera
        assert self.pm.send.call_count == sent + n + 1 and not camera.inStretch, (held, m, n)
        assert not camera.ahead or (self.m < 2000. and abs(camera.distance - (2000. - self.m)) < 4.), (held, m, n, camera)
        assert not live.enforcement.ahead or abs(live.enforcement.distance - (1900. - self.m)) < 4., (held, m, n)
        self.t, self.m = self.t + 0.2, self.m + north * 0.2
      assert camera.ahead == (m < 2000.) and (held > POSITION_STALE_S or camera.passedId == 0)
      # and the limits: as those of one that started here
      other = self._start(self._data(TW_LIMITS_GOVERNMENT_FIRST), 500., self.m, north=north)
      assert (live.speedLimit, live.roadName, live.speedLimitValid) == (other.speedLimit, other.roadName, other.speedLimitValid), (held, m)
    # without a position, in a tunnel: not by where it was
    data, _ = self._camera_drive()
    self._drive_to(data, 1690.)
    camera = self._without_a_position(data, 30.)
    assert not camera.ahead and not camera.inStretch and not self._without_a_position(data, 0.2).ahead

  def test_mapd_stopped(self):
    # the message is invalid then, as in a tunnel, but what's in it isn't what it was: with a position and no road, the camera goes after
    # 60 m, and that they're known after CAMERAS_KNOWN_S
    data, _ = self._camera_drive()
    live = self._drive_to(data, 1600.)
    assert live.speedCamera.ahead and live.speedCamera.known
    drive = []
    for _ in range(60):
      live = self._drive_to(data, self.m + 1., mapd=False, out_alive=False)
      assert not self.pm.send.call_args[0][1].valid
      drive.append((self.m - 1600., live.speedCamera))
    assert max(m for m, camera in drive if camera.ahead) <= 63. and max(m for m, camera in drive if camera.known) <= 15. * osm_map_data.CAMERAS_KNOWN_S + 3.

  def test_in_a_tunnel(self):
    # the cameras after the last position too, by the distance driven: 雪山隧道's. The car's speed when the localizer has none
    def drive():
      data, _ = self._camera_drive()
      data.tw_limits.roads["台3"].spots[True] = [(3100., Spot(91, 0, kinds=KINDS["distance"])), (3100., Spot(93, 90)), (5000., Spot(95, 80, mobile=True)),
                                                (20900., Spot(97, 90))]
      self._drive_to(data, 1400.)
      return data
    nan = float("nan")
    for speed, v_ego in ((15., None), (99., 15.), (None, 15.), (nan, 15.)):
      data = drive()
      live = self._lost(data, 90., speed, v_ego)  # 1350 m
      camera, ticket = live.speedCamera, live.enforcement
      assert camera.known and camera.ahead and camera.id == 93 and abs(camera.distance - 350.) < 10., (speed, v_ego, camera.distance)
      assert ticket.ahead and [str(kind) for kind in ticket.kinds] == ["distance"] and abs(ticket.distance - 350.) < 10., (speed, v_ego)
      live = self._lost(data, 40., speed, v_ego)
      assert not live.speedCamera.ahead and live.speedCamera.passedId == 93 and not live.enforcement.ahead, (speed, v_ego)
      live = self._lost(data, 90., speed, v_ego)
      assert live.speedCamera.ahead and live.speedCamera.mobile, (speed, v_ego)
    # not a mobile one's place without the setting, nor for ever, nor stopped with no speed known
    data = drive()
    data.params.get_bool = lambda key: key == "EnforcementWarning"
    assert not self._lost(data, 220., 15.).speedCamera.ahead
    assert not any(self._lost(data, 100., 15.).speedCamera.ahead for _ in range(9)) and data.lost_m > tw_limits.LOST_MAX
    data = drive()
    assert not self._lost(data, 300.).speedCamera.ahead and data.lost_m == 0.
    # nor by a speed the localizer says it doesn't know, with carState gone
    data = drive()
    assert not self._lost(data, 90., 15., speed_valid=False).speedCamera.ahead and data.lost_m == 0.
    # on no road mapd knows before it: for a moment, at a tunnel's mouth, or since long, another road
    for left, ahead in ((1600., True), (1800., False)):
      data = drive()
      self.out.waySelectionType = "fail"
      self._drive_to(data, left)
      live = self._lost(data, (2750. - left) / 15., 15.)
      assert live.speedCamera.ahead == ahead and (not ahead or abs(live.speedCamera.distance - 350.) < 10.), (left, live.speedCamera.distance)

  def _reckoned(self, data, m: float, v: float = 15., aside: float = 0., alive: bool = True, **sm):
    """without a position: the localizer reckons it at m, going by the wheels' speed v"""
    llk = location(False, 24.9 + m / M_PER_DEG, 121.2 + aside / M_PER_DEG, speed=v)
    llk.velocityNED = SimpleNamespace(valid=False, value=[v, 0., 0.])
    self.t += 0.2
    vars(data).update(sm=FakeSM(llk, alive, out=self.out, v_ego=v, **sm))
    with mock.patch.object(osm_map_data.time, "monotonic", return_value=self.t):
      data.update_location()
    data.publish()
    msg = self.pm.send.call_args[0][1]
    return msg.valid, msg.liveMapDataTOP

  def _tunnel(self, data, until: float, **kw):
    """on through it to there: what's told on the way"""
    out = []
    while self.m < until:
      self.m += 3.
      out.append((self.m, *self._reckoned(data, self.m, **kw)))
    return out

  def _to_the_tunnel(self, source: int = TW_LIMITS_GOVERNMENT_FIRST, m: float = 2000.):
    data = self._data(source)
    self.t, self.m = 100., m - 30.
    self.out.roadName = "中豐路"
    self._start(data, self.t, self.m)
    self._drive_to(data, m)
    return data

  def test_the_roads_limits_in_a_tunnel(self):
    # at once and all through it, whatever mapd says by the GPS without a good fix: another road, none, its limits; and mapd stopped
    others: list[tuple[dict, dict]] = [
      ({}, {}), ({"wayRef": "北32", "roadName": "北32", "speedLimit": 30 / 3.6}, {}), ({"waySelectionType": "fail", "wayId": 0}, {}),
      ({"nextSpeedLimit": 20 / 3.6, "nextSpeedLimitDistance": 50.}, {}), ({"tileLoaded": False}, {}), ({}, {"mapd": False, "out_alive": False}),
    ]
    for out, sm in others:
      data = self._to_the_tunnel()
      vars(self.out).update(out)
      for m, valid, live in self._tunnel(data, 5000., **sm):
        assert valid and live.goesOn and live.speedLimitValid and live.roadKnown and live.roadName == "中豐路", (out, m)
        assert self._kph(live)[:2] == (60 if m < 3000. else 50, "sign"), (out, m)
        assert live.speedLimitAheadValid == (m < 3000.) and (m >= 3000. or abs(live.speedLimitAheadDistance - (3000. - m)) < 5.), (out, m)
      assert str(live.roadLevel) == "none"
      # out of it: on until mapd has its road by the position
      vars(self.out).update(vars(mapd_out(40 / 3.6, "中豐路二段")), wayRef="3")
      told = [self._at(data, self.t + 0.2 * n, self.m + 3. * n) for n in range(1, 12)]
      assert [live.goesOn for live in told] == [True] * 5 + [False] * 6 if not sm else told[-1].goesOn is False, out
      assert all(live.speedLimitValid and self._kph(live)[0] == 50 for live in told) and told[-1].roadName == "中豐路二段", out

  def test_the_place_in_a_tunnel(self):
    # for the map: where the distance driven has the car on the road's line, from the GPS's last fix to its first. OSM's limits only: too
    def off(live, m) -> float:
      return math.hypot((live.placeLatitude - 24.9) * M_PER_DEG - m, (live.placeLongitude - 121.2) * M_PER_DEG)
    for source in (TW_LIMITS_GOVERNMENT_FIRST, TW_LIMITS_OSM_ONLY):
      for north, bearing in ((15., 0.), (-15., 180.)):
        data = self._data(source)
        self.out.wayName = "彭山隧道"
        self.t, self.m = 100., 4000. if north > 0. else 8500.
        assert not self._start(data, self.t, self.m, north=north).placeKnown
        for n in range(1, 11):  # mapd still has the road, the localizer a position for 2 s more
          live = self._at(data, self.t + 0.2 * n, self.m + north * 0.2 * n, north=north, fix=False)
          assert live.placeKnown and off(live, self.m + north * 0.2 * n) < 4. and abs(live.placeBearing - bearing) < 1e-3, (source, north, n)
        self.t, self.m = self.t + 2., self.m + north * 2.
        for n in range(1, 600):
          valid, live = self._reckoned(data, self.m + north * 0.2 * n, v=15.)
          assert live.placeKnown and off(live, self.m + north * 0.2 * n) < 10. and live.goesOn == valid == (source != TW_LIMITS_OSM_ONLY), (source, north, n)
        live = self._at(data, self.t + 0.2, self.m + north * 120., north=north)
        assert not live.placeKnown, (source, north)
    # not on a street, that has car parks; on an expressway
    for highway, known in (("primary", False), ("trunk", True), ("motorway", True)):
      data = self._data()
      self.out.highwayClass, self.out.wayName, self.out.wayRef = highway, "", "台3" if highway == "motorway" else "3"
      self.t, self.m = 100., 1970.
      self._start(data, self.t, self.m)
      self._drive_to(data, 2000.)
      assert self._tunnel(data, 2300.)[-1][2].placeKnown == known and data.lost_limit is not None, highway
      # nor once it's off that road, or Taiwan's data fails
      with mock.patch.object(data, "update_cameras", side_effect=ValueError("bad")), mock.patch.object(osm_map_data, "cloudlog"):
        assert not self._reckoned(data, self.m)[1].placeKnown, highway
      assert not [self._reckoned(data, self.m, aside=3. * n)[1].placeKnown for n in range(100)][-1], highway

  def test_a_tunnel_has_no_exits(self):
    # that mapd has by its name: on by the distance driven, wherever the localizer drifts. Else it's off the road
    for name, goes_on in (("彭山隧道", True), ("中豐路", False)):
      data = self._data()
      self.t, self.m, self.out.wayName = 100., 1970., name
      self._start(data, self.t, self.m)
      self._drive_to(data, 2000.)
      told = [self._reckoned(data, self.m, aside=3. * n)[1] for n in range(300)]
      assert told[-1].goesOn == goes_on and (not goes_on or self._kph(told[-1])[:2] == (60, "sign")), name

  def test_into_a_tunnel(self):
    # mapd has no road as soon as the GPS has no fix, the localizer goes on for 2 s: no gap. With a fix it's no road mapd knows, and the limit
    # is of the numbered road the car goes along still (test_gps_aside_of_the_road)
    for fix, goes_on in ((False, True), (True, False)):
      data = self._to_the_tunnel()
      self.out.waySelectionType, self.out.speedLimit = "fail", 0.
      for n in range(1, 11):
        live = self._at(data, self.t + 0.2 * n, self.m + 3. * n, fix=fix)
        assert live.goesOn == live.roadKnown == goes_on and live.roadName == "中豐路", (fix, n)
        assert live.speedLimitValid and self._kph(live)[:2] == (60, "sign")
      self.t, self.m = self.t + 2., self.m + 30.
      assert all(live.goesOn for _, _, live in self._tunnel(data, 2500.)), fix

  def test_the_localizer_back_from_a_tunnel(self):
    # it drifted: 250 m from where the GPS has the car, not at once valid (its status), and jumps there
    data = self._to_the_tunnel()
    while self.m < 4500.:
      self.m += 3.
      assert self._reckoned(data, self.m - 0.1 * (self.m - 2000.), aside=0.)[1].goesOn
    for off in (-250., -250., 0., 0.):
      llk = location(False, 24.9 + (self.m + off) / M_PER_DEG, 121.2, gps_ok=True, speed=15.)
      self.t, self.m = self.t + 0.2, self.m + 3.
      vars(data).update(sm=FakeSM(llk, out=self.out, v_ego=15., fix=True))
      with mock.patch.object(osm_map_data.time, "monotonic", return_value=self.t):
        data.update_location()
      data.publish()
      assert self.pm.send.call_args[0][1].liveMapDataTOP.goesOn, off

  def test_a_tunnels_name(self):
    # isn't the next one's: the road's from before it, if it had one
    for before, inside, told in (("中豐路", "石碇隧道", "中豐路"), ("石碇隧道", "石碇隧道", "石碇隧道"), ("", "石碇隧道", "石碇隧道"), ("中豐路", "", "中豐路"),
                                 ("中豐路", "中山路", "中山路")):
      data = self._data()
      self.t, self.m, self.out.roadName = 100., 1500., before
      self._start(data, self.t, self.m)
      self._drive_to(data, 1600.)
      self.out.roadName = inside
      assert self._drive_to(data, 1700.).roadName == inside
      assert self._tunnel(data, 2000.)[-1][2].roadName == told, (before, inside)
    # nor one road's another one's
    data.tw_limits.roads["台4"] = tw_limits.Road("台4", self.ROAD, tw_limits.SIGN_REACH, "sign")
    vars(self.out).update(wayRef="4", roadName="")
    assert self._start(data, self.t + 10., self.m).speedLimitValid
    self.t += 10.
    live = self._tunnel(data, 2300.)[-1][2]
    assert live.goesOn and live.roadName == ""

  def test_off_the_road_without_a_position(self):
    # an exit in the tunnel, or no tunnel but a GPS that's gone: until there's a position again, back on it or not
    data = self._to_the_tunnel()
    assert self._tunnel(data, 2300.)[-1][2].goesOn
    told = [self._reckoned(data, self.m, aside=3. * n)[1].goesOn for n in range(60)]
    assert all(told[:20]) and not any(told[40:])  # 60 m, 120 m into the street
    for n in range(100):
      valid, live = self._reckoned(data, self.m + 3. * n)
      assert not valid and not live.goesOn and not live.speedLimitValid and live.roadName == "" and not live.roadKnown, n
    self._start(data, self.t + 2., self.m)
    self.t += 2.
    assert self._reckoned(data, self.m)[1].goesOn
    # another drive: not where the last one was, before mapd has a road
    self._reckoned(data, self.m, alive=False)
    assert not self._reckoned(data, self.m)[1].goesOn
    self.t += 60.
    assert not any(self._at(data, self.t + 0.2 * n, self.m).goesOn for n in range(10))

  def test_another_road_before_the_tunnel(self):
    # on no road mapd knows with a position: for a moment, at its mouth, or since long
    for left, goes_on in ((2200., True), (2400., False)):
      data = self._to_the_tunnel()
      self.out.waySelectionType = "fail"
      assert not self._drive_to(data, left).goesOn
      told = self._tunnel(data, left + 500.)
      assert all(live.goesOn == goes_on and (not goes_on or self._kph(live)[:2] == (60 if m < 3000. else 50, "sign")) for m, _, live in told), left

  def test_taiwans_data_fails_in_a_tunnel(self):
    # none of it goes on then, not the last one either
    data = self._to_the_tunnel()
    assert self._tunnel(data, 2300.)[-1][2].goesOn
    for name in ("update_cameras", "update_lost_limit"):
      with mock.patch.object(data, name, side_effect=ValueError("bad")), mock.patch.object(osm_map_data, "cloudlog"):
        valid, live = self._reckoned(data, self.m)
        assert not valid and not live.goesOn and not live.speedLimitValid, name
      assert self._reckoned(data, self.m)[1].goesOn

  def test_no_limit_to_go_on(self):
    # OSM's only: nothing of the government's; and where that has none: what mapd had while it's fresh, then the road's name alone
    data = self._to_the_tunnel(TW_LIMITS_OSM_ONLY)
    told = self._tunnel(data, 2300.)
    assert not any(live.goesOn for _, _, live in told) and self._kph(told[0][2])[:2] == (40, "osm") and not told[-1][2].speedLimitValid
    data = self._to_the_tunnel(m=600.)  # the first sign is at 1000
    for m, valid, live in self._tunnel(data, 1100.):
      if m <= 600. + 15. * (POSITION_STALE_S - 0.4):
        assert not valid and not live.goesOn and self._kph(live)[:2] == (40, "osm") and live.roadKnown, m
      elif m > 600. + 15. * (POSITION_STALE_S + 0.4):
        assert valid and live.goesOn and live.speedLimitValid == (m >= 1000.) and live.roadName == "中豐路" and live.roadKnown, m
        assert m >= 1000. or (self._kph(live)[2][0] == 60 and live.speedLimitAheadValid), m
    # nor on a street without a number
    data = self._data()
    vars(self.out).update(wayRef="", highwayClass="tertiary")
    self.t, self.m = 100., 1500.
    self._start(data, self.t, self.m)
    assert not any(live.goesOn for _, _, live in self._tunnel(data, 1800.))

  def test_stopped_without_a_position(self):
    # a GPS gone for a moment at a stop: what's held from moving, as with one
    data = self._to_the_tunnel()
    self.out.roadLevel = "surface"
    live = self._at(data, self.t + 0.2, self.m, north=0.)
    self.t += 0.2
    assert live.speedLimitValid and str(live.roadLevel) == "surface"
    held = self._reckoned(data, self.m, v=0.)[1]
    assert not held.goesOn and (held.speedLimit, held.roadName, str(held.roadLevel)) == (live.speedLimit, live.roadName, "surface")
    # and long: the road's
    for _ in range(40):
      valid, live = self._reckoned(data, self.m, v=0.)
    assert valid and live.goesOn and self._kph(live)[0] == 60 and str(live.roadLevel) == "none"

  def test_the_cars_speed_without_gps(self):
    # wheels 5 % slow (a Prius v's vEgo): learned with GPS, and the way through a tunnel is the car's, not theirs
    def drive(v_ego, mps=20., seconds=120):
      data, _ = self._camera_drive()
      for n in range(seconds * 5):
        self._at(data, self.t + 0.2 * n, 1000., north=mps, v_ego=v_ego)
      return data
    data = drive(19.)
    assert abs(data.car_ratio.value - 20. / 19.) < 0.002
    sm = FakeSM(location(False), v_ego=19.)
    vars(data).update(sm=sm, localizer_valid=False, speed=None)
    speed = data.camera_speed()
    assert speed is not None and abs(speed - 20.) < 0.05
    # stopped, or without carState, as ever
    sm['carState'].vEgo = 0.
    assert data.camera_speed() == 0.
    sm.alive['carState'] = False
    assert data.camera_speed() is None
    # at most that far off (snow, a wrong tyre size); not learned slowly, where the localizer's is a little low itself, nor without either
    assert abs(drive(15.5).car_ratio.value - 1.1) < 0.005 and abs(drive(28.).car_ratio.value - 0.9) < 0.005
    assert drive(14., mps=15.).car_ratio.value == drive(None).car_ratio.value == drive(19., seconds=0).car_ratio.value == 1.
    data = drive(19., seconds=30)
    ratio = data.car_ratio.value
    assert 1. < ratio < 20. / 19.
    self._at(data, self.t + 40., 1000., north=20., v_ego=19., known=False)  # and not over a time without
    self._at(data, self.t + 90., 1000., north=20., v_ego=19.)
    assert data.car_ratio.value == ratio

  def test_settings_once_a_second(self):
    data = self._data()
    with mock.patch.object(data.tw_limits, "refresh") as refresh:
      for n in range(11):
        self._at(data, 100. + 0.2 * n, 2500.)
    assert refresh.call_count == 3  # 100, 101, 102
