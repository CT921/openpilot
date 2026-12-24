"""TOP: liveMapDataTOP from mapd (v2)'s mapdOut, and only while it's the car's current position's"""
import math
from types import SimpleNamespace
from unittest import mock

from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd.live_map_data import osm_map_data
from openpilot.top.mapd.live_map_data.osm_map_data import OUTPUTS_SETTLE_S, POSITION_STALE_S, TW_LIMITS_GOVERNMENT_FIRST, TW_LIMITS_GOVERNMENT_ONLY, \
  TW_LIMITS_OSM_ONLY, OsmMapData
from openpilot.top.mapd.tw_limits import limits as tw_limits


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


class FakeSM(dict):
  def __init__(self, llk, alive: bool = True, mapd: bool = True, pid: int = 4321, out=None, out_alive: bool = True,
               out_valid: bool = True):
    processes = [SimpleNamespace(name="mapd_manager", running=True, pid=1234), SimpleNamespace(name="mapd", running=mapd, pid=pid)]
    super().__init__(liveLocationKalman=llk, managerState=SimpleNamespace(processes=processes),
                     mapdOut=mapd_out() if out is None else out)
    self.alive = {'liveLocationKalman': alive, 'managerState': True, 'mapdOut': out_alive}
    self.valid = {'mapdOut': out_valid}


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

  def _at(self, data, t: float, m: float, north: float = 15., known: bool = True):
    """on the road, m along it, north m/s (south below 0). known: the localizer has a speed"""
    llk = location(True, 24.9 + m / M_PER_DEG, 121.2, speed=abs(north), speed_valid=known)
    llk.velocityNED = SimpleNamespace(valid=known, value=[north, 0.1, 0.])
    vars(data).update(sm=FakeSM(llk, out=self.out))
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

  def test_street_camera(self):
    lat, lon = round((24.9 + 1000 / M_PER_DEG) * 1e6), 121200000
    data = self._data(cameras=[(lat, lon, 50, 0, "", 0, 0, "中豐路100號前")])
    self.out.wayRef = ""
    self.out.nextSpeedLimit, self.out.nextSpeedLimitDistance = 30 / 3.6, 200.
    assert self._kph(self._start(data, 100., 990.)) == (50, "camera", (30, 200))  # what's ahead is OSM's still

  def test_road_not_known(self):
    # mapd has no road, or not one of this position yet: no limit, not the nearest road's
    data = self._data()
    self._start(data, 100., 2500.)
    self.out.waySelectionType = "fail"
    self.out.speedLimit = 0.
    assert self._kph(self._at(data, 100.2, 2503.)) == (0, "none", (0, 0))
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

  def test_settings_once_a_second(self):
    data = self._data()
    with mock.patch.object(data.tw_limits, "refresh") as refresh:
      for n in range(11):
        self._at(data, 100. + 0.2 * n, 2500.)
    assert refresh.call_count == 3  # 100, 101, 102
