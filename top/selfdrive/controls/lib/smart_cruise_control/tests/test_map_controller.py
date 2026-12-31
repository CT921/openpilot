"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

TOP: M-TSC takes mapd (v2)'s curve speed, mapdOut.mapCurveSpeed (measured along the road)
"""
import json
import math
import time
from types import SimpleNamespace
from typing import Any
from unittest import mock
from unittest.mock import MagicMock

from openpilot.cereal import custom, log
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.top.selfdrive.controls.lib.smart_cruise_control import MIN_V
from openpilot.top.selfdrive.controls.lib.smart_cruise_control.map_controller import MAX_MAP_CURVE_SPEED, MIN_MAP_CURVE_SPEED, RISE_HOLD_S, \
  TARGET_ACCEL, SmartCruiseControlMap, curve_speed
from openpilot.common.test import OpenpilotTestCase

MapState = VisionState = custom.LongitudinalPlanTOP.SmartCruiseControl.MapState


def mapd_settings(lat_a) -> str:
  """mapdExtendedOut.settings: mapd's settings as JSON, a curve lateral acceleration for each personality"""
  values = lat_a if isinstance(lat_a, dict) else dict.fromkeys(("relaxed", "standard", "aggressive"), lat_a)
  return json.dumps({"personalities": {p: {"map_curve_target_lat_a": a, "map_curve_target_jerk": 0.6} for p, a in values.items()}})


class TestSmartCruiseControlMap(OpenpilotTestCase):

  def setup_method(self):
    self.params = Params()
    self.params.put_bool("SmartCruiseControlMap", True, block=True)
    self.scc_m = SmartCruiseControlMap()
    self.gps = SimpleNamespace(latitude=25.03, longitude=121.56, hasFix=True, unixTimestampMillis=time.time() * 1e3)  # noqa: TID251
    self.out = SimpleNamespace(mapCurveSpeed=0., tileLoaded=True, waySelectionType="current", wayId=123)  # mapd's mapdOut
    self.live = SimpleNamespace(roadKnown=True, goesOn=False)  # mapd_manager's liveMapDataTOP
    self.ext = SimpleNamespace(settings=mapd_settings(2.0))  # mapd's mapdExtendedOut: it runs with TOP's settings
    self.sm = MagicMock()
    self.sm.__getitem__.side_effect = lambda s: {'mapdOut': self.out, 'mapdExtendedOut': self.ext, 'liveMapDataTOP': self.live}.get(s, self.gps)
    # TOP: real tables, as a SubMaster's (a MagicMock's answer yes for anything)
    self.sm.alive = {'liveMapDataTOP': True, 'mapdOut': True, 'mapdExtendedOut': True}
    self.sm.valid = {'liveMapDataTOP': True, 'mapdOut': True, 'mapdExtendedOut': True}
    self.sm.seen = {'mapdExtendedOut': True}
    self.sm.logMonoTime = {'mapdExtendedOut': 1}

  def _run(self, frames: int = 3, v_ego: float = 25., v_cruise: float = 30., long_enabled: bool = True, long_override: bool = False):
    for _ in range(frames):
      self.scc_m.update(self.sm, long_enabled, long_override, v_ego, 0., v_cruise)

  def test_initial_state(self):
    assert self.scc_m.state == VisionState.disabled
    assert not self.scc_m.is_active
    assert self.scc_m.output_v_target == V_CRUISE_UNSET
    assert self.scc_m.output_a_target == 0.

  def test_system_disabled(self):
    self.params.put_bool("SmartCruiseControlMap", False, block=True)
    self.scc_m.enabled = self.params.get_bool("SmartCruiseControlMap")
    self.out.mapCurveSpeed = 15.
    self._run(int(10. / DT_MDL))
    assert self.scc_m.state == VisionState.disabled and not self.scc_m.is_active

  def test_disabled(self):
    self._run(int(10. / DT_MDL), v_ego=0., v_cruise=0., long_enabled=False)
    assert self.scc_m.state == VisionState.disabled

  def test_transition_disabled_to_enabled(self):
    self._run(int(10. / DT_MDL), v_ego=0., v_cruise=0.)
    assert self.scc_m.state == VisionState.enabled

  def test_slows_down_to_mapds_curve_speed(self):
    self._run()
    assert self.scc_m.state == MapState.enabled and self.scc_m.output_v_target == V_CRUISE_UNSET
    self.out.mapCurveSpeed = 15.  # a curve within the distance it takes to slow down to it
    self._run()
    assert self.scc_m.state == MapState.turning and self.scc_m.is_active
    assert self.scc_m.output_v_target == 15. and self.scc_m.output_a_target == TARGET_ACCEL
    self.out.mapCurveSpeed = 0.  # past it: once it's been so RISE_HOLD_S
    self._run(int(RISE_HOLD_S / DT_MDL) - 1)
    assert self.scc_m.state == MapState.turning and self.scc_m.output_v_target == 15.
    self._run(2)
    assert self.scc_m.state == MapState.enabled and self.scc_m.output_v_target == V_CRUISE_UNSET
    assert self.scc_m.output_a_target == 0.

  def test_lowest_of_the_last_second(self):
    # TOP: mapd's speed going up and down around the set speed took turning on and off, the target with it: a lower one
    # at once, a higher one (or none) once it's been so RISE_HOLD_S
    self.out.mapCurveSpeed = 20.
    self._run(v_cruise=25.)
    hold = int(RISE_HOLD_S / DT_MDL)
    for n in range(3 * hold):  # 20 and 26 by turns (over the set speed and under it)
      self.out.mapCurveSpeed = 26. if n % 2 else 20.
      self._run(1, v_cruise=25.)
      assert self.scc_m.state == MapState.turning and self.scc_m.output_v_target == 20., n
    self.out.mapCurveSpeed = 18.  # lower: at once
    self._run(1, v_cruise=25.)
    assert self.scc_m.output_v_target == 18.
    self.out.mapCurveSpeed = 22.
    self._run(hold - 1, v_cruise=25.)
    assert self.scc_m.output_v_target == 18.
    self._run(2, v_cruise=25.)
    assert self.scc_m.output_v_target == 22.
    # no data it can tell (mapd stopped): none at once, not held
    self.sm.alive['mapdOut'] = False
    self._run(1, v_cruise=25.)
    assert self.scc_m.state == MapState.enabled and self.scc_m.output_v_target == V_CRUISE_UNSET

  def test_only_on_a_road_of_the_map(self):
    # TOP: at a start mapd has no road until the car moves; past the downloaded maps' edge it keeps the last one, with its
    # curves. liveMapDataTOP has no limit then either
    for field, value in (("tileLoaded", False), ("waySelectionType", "fail")):
      self.out.mapCurveSpeed = 15.
      self._run()
      assert self.scc_m.is_active and self.scc_m.output_v_target == 15.
      with mock.patch.object(self.out, field, value):
        self._run(1)
        assert not self.scc_m.is_active and self.scc_m.output_v_target == V_CRUISE_UNSET, field
    for kind in ("current", "predicted", "possible", "extended"):
      self.out.waySelectionType = kind
      self._run()
      assert self.scc_m.is_active, kind
    # waited for, the car stopped (OsmMapData.waiting): no limit of a road mapd has by then, nor its curves
    self.live.roadKnown = False
    self._run(1)
    assert not self.scc_m.is_active and self.scc_m.output_v_target == V_CRUISE_UNSET
    self.out.wayId = 0  # maps mapd v1 made: their ways have no ids, and the road is never known
    self._run()
    assert self.scc_m.is_active

  def test_not_in_a_tunnel(self):
    # the road goes on there without a position, but mapd is where a GPS with a bad fix has it: on 北32 between 國道5號's 石碇隧道 and 南港隧道
    self.out.mapCurveSpeed = 8.
    for way in (123, 0):
      self.out.wayId, self.live.goesOn = way, False
      self._run()
      assert self.scc_m.is_active and self.scc_m.output_v_target == 8.
      self.live.goesOn = True
      self._run(1)
      assert not self.scc_m.is_active and self.scc_m.output_v_target == V_CRUISE_UNSET, way

  def test_learned_turn_speeds(self):
    # TOP (CurveSpeedLearning): mapd's speed (at MAPD_CURVE_LAT_A) at the learned lateral acceleration for its curvature
    seen = []
    self.scc_m = SmartCruiseControlMap(lambda k: seen.append(k) or 2.42)
    self.out.mapCurveSpeed = 15.
    self._run()
    assert abs(self.scc_m.output_v_target - 15. * 1.1) < 1e-9 and abs(seen[-1] - 2.0 / 225.) < 1e-12

  def test_floor_and_set_speed(self):
    # not under MIN_V; a curve over the set speed isn't one to slow down for. One a little over the speed (mapd counts
    # them up to 10 mph over it) holds the speed under it
    self.out.mapCurveSpeed = 3.
    self._run()
    assert self.scc_m.is_active and self.scc_m.output_v_target == MIN_V
    self.out.mapCurveSpeed = 31.
    self._run(int(RISE_HOLD_S / DT_MDL) + 1, v_cruise=30.)  # higher: once it's been so RISE_HOLD_S
    assert not self.scc_m.is_active and self.scc_m.output_v_target == V_CRUISE_UNSET
    self.out.mapCurveSpeed = 27.
    self._run(v_ego=25., v_cruise=30.)
    assert self.scc_m.is_active and self.scc_m.output_v_target == 27.

  def test_overriding(self):
    self.out.mapCurveSpeed = 15.
    self._run(long_override=True)
    assert self.scc_m.state == MapState.overriding and not self.scc_m.is_active
    self._run()
    assert self.scc_m.state == MapState.turning

  def test_not_a_speed(self):
    # TOP: nor under MIN_MAP_CURVE_SPEED (a junction's corner on mapd's predicted way: braked to 20 km/h)
    for value in (math.nan, math.inf, -math.inf, -5., 0., True, "15", None, 0.3, MIN_MAP_CURVE_SPEED - 0.01,
                  MAX_MAP_CURVE_SPEED + 0.01, 1e30):
      assert curve_speed(SimpleNamespace(mapCurveSpeed=value)) == 0., value
      self.out.mapCurveSpeed = value
      self._run()
      assert not self.scc_m.is_active and self.scc_m.output_v_target == V_CRUISE_UNSET, value
    assert curve_speed(SimpleNamespace(mapCurveSpeed=12)) == 12.
    assert curve_speed(SimpleNamespace(mapCurveSpeed=MIN_MAP_CURVE_SPEED)) == MIN_MAP_CURVE_SPEED  # a hairpin's: 4.5
    assert curve_speed(SimpleNamespace(mapCurveSpeed=MAX_MAP_CURVE_SPEED)) == MAX_MAP_CURVE_SPEED
    out = log.Event.new_message().init('mapdOut')
    out.mapCurveSpeed = 13.5
    assert curve_speed(out) == 13.5

  def test_only_while_mapd_sends(self):
    # SubMaster keeps mapd's last mapdOut once it stops (or one it says isn't valid): an old road's curve
    # TOP: and after mapdOut stopped (mapd restarted), the settings from a mapdExtendedOut that came after it only: the
    # last mapd's (2.0, alive 10 s more) aren't the new one's, which can start with its own
    self.out.mapCurveSpeed = 15.
    cases = ((True, True, False, True), (False, True, False, False), (True, False, False, False), (True, True, False, False),
             (True, True, True, True))
    for alive, valid, new_settings, turning in cases:
      self.sm.alive = {'liveMapDataTOP': True, 'mapdOut': alive, 'mapdExtendedOut': True}
      self.sm.valid = {'liveMapDataTOP': True, 'mapdOut': valid, 'mapdExtendedOut': True}
      self.sm.logMonoTime['mapdExtendedOut'] += int(new_settings)
      self._run()
      assert (self.scc_m.state == MapState.turning) == turning, (alive, valid, new_settings)
    # the new mapd's own: not TOP's until it's asked to read them (mapd_manager), then taken
    self.sm.alive['mapdOut'] = False
    self._run()
    self.sm.alive['mapdOut'] = True
    self.ext.settings = mapd_settings(2.4)
    self.sm.logMonoTime['mapdExtendedOut'] += 1
    self._run()
    assert self.scc_m.state != MapState.turning
    self.ext.settings = mapd_settings(2.0)
    self.sm.logMonoTime['mapdExtendedOut'] += 1
    self._run()
    assert self.scc_m.state == MapState.turning

  def test_only_with_current_map_data(self):
    # TOP (F-08): not while mapd_manager says the map data isn't the car's position's (mapd stopped, an old position)
    self.out.mapCurveSpeed = 15.
    for alive, valid, turning in ((True, True, True), (False, True, False), (True, False, False), (True, True, True)):
      self.sm.alive = {'liveMapDataTOP': alive, 'mapdOut': True, 'mapdExtendedOut': True}
      self.sm.valid = {'liveMapDataTOP': valid, 'mapdOut': True, 'mapdExtendedOut': True}
      self._run()
      assert (self.scc_m.state == MapState.turning) == turning, (alive, valid, self.scc_m.state)
      assert (self.scc_m.output_v_target == V_CRUISE_UNSET) != turning, (alive, valid)

  def test_only_while_gps_has_one(self):
    # TOP (F-08): without a fix, or with one GPS stopped sending (the last message stays), mapd's position is an old one
    self.out.mapCurveSpeed = 15.
    now = time.time()  # noqa: TID251 - GPS time is Unix time
    for fix, age, turning in ((True, 0., True), (False, 0., False), (True, 11., False), (True, -11., False), (True, 9., True)):
      self.gps.hasFix, self.gps.unixTimestampMillis = fix, (now - age) * 1e3
      self._run()
      assert (self.scc_m.state == MapState.turning) == turning, (fix, age, self.scc_m.state)
      assert self.scc_m.is_active == turning and (self.scc_m.output_v_target == V_CRUISE_UNSET) != turning, (fix, age)

  def test_gps_service_plannerd_subscribed(self):
    # TOP (B-27): UbloxAvailable read apart from plannerd's: the GPS read from a service plannerd hadn't subscribed, a
    # KeyError every frame
    self.out.mapCurveSpeed = 15.
    for preferred, subscribed in (('gpsLocationExternal', 'gpsLocation'), ('gpsLocation', 'gpsLocationExternal')):
      self.scc_m = SmartCruiseControlMap()
      self.scc_m.gps_location_service = preferred
      self.sm.services = ['modelV2', 'liveMapDataTOP', 'mapdOut', subscribed]
      self.sm.__getitem__.side_effect = lambda s, subscribed=subscribed: self.gps if s == subscribed else \
        {'mapdOut': self.out, 'mapdExtendedOut': self.ext, 'liveMapDataTOP': self.live}[s]
      self._run()
      assert self.scc_m.state == MapState.turning, (preferred, self.scc_m.state)

  def test_mapd_settings_not_tops(self):
    # mapd started with its own settings (aggressive's 2.4: a curve 9.5 % faster), or they can't be told: no curve speed
    # from it until mapdExtendedOut shows TOP's 2.0 for every personality
    self.out.mapCurveSpeed = 15.
    cases = ((mapd_settings(2.0), True, True, True), (mapd_settings(2.4), True, True, False),
             (mapd_settings({"relaxed": 2.0, "standard": 2.0, "aggressive": 2.4}), True, True, False),
             ("", True, True, False), ("{", True, True, False), (mapd_settings(2.0), False, True, False),
             (mapd_settings(2.0), True, False, False), (mapd_settings(2.0), True, True, True))
    for n, (settings, alive, seen, turning) in enumerate(cases):
      self.ext.settings = settings
      self.sm.alive['mapdExtendedOut'], self.sm.seen['mapdExtendedOut'] = alive, seen
      self.sm.logMonoTime['mapdExtendedOut'] = n + 2  # a new one
      self._run()
      assert (self.scc_m.state == MapState.turning) == turning, (settings, alive, seen, self.scc_m.state)
      assert (self.scc_m.output_v_target == V_CRUISE_UNSET) != turning, (settings, alive, seen)
    # read once a message: the same one isn't parsed again every frame
    self.ext.settings = mapd_settings(2.4)
    self._run()
    assert self.scc_m.state == MapState.turning  # still the last message's
    self.sm.logMonoTime['mapdExtendedOut'] += 1
    self._run()
    assert self.scc_m.state != MapState.turning

  def test_off_reads_nothing(self):
    # TOP (M10): turned off, nothing read every frame
    self.params.put_bool("SmartCruiseControlMap", False, block=True)
    self.scc_m.enabled = False
    self.scc_m.frame = 1  # not a params update frame
    self.out.mapCurveSpeed = 15.
    self._run(10)
    self.sm.__getitem__.assert_not_called()

  def test_on_again(self):
    # turned off in a curve, on again on a straight: it braked to the old curve's speed for a second
    self.out.mapCurveSpeed = 12.
    self._run(v_cruise=25.)
    assert self.scc_m.output_v_target == 12.
    self.params.put_bool("SmartCruiseControlMap", False, block=True)
    self.scc_m.enabled, self.scc_m.frame = False, 1  # not a params update frame
    self._run(5, v_cruise=25.)
    assert self.scc_m.state == MapState.disabled and self.scc_m.output_v_target == V_CRUISE_UNSET
    self.out.mapCurveSpeed = 0.
    self.scc_m.enabled, self.scc_m.frame = True, 1
    for _ in range(5):
      self._run(1, v_cruise=25.)
      assert self.scc_m.output_v_target == V_CRUISE_UNSET and self.scc_m.state != MapState.turning

  def test_maneuver_tests_dict(self):
    # the longitudinal maneuver tests hand the planner a dict of messages: no map there, or theirs
    msgs: Any = {'gpsLocation': self.gps, 'gpsLocationExternal': self.gps}
    self.scc_m.update(msgs, True, False, 25., 0., 30.)
    assert not self.scc_m.is_active and self.scc_m.v_target == 0.
    msgs['mapdOut'] = SimpleNamespace(mapCurveSpeed=15.)
    for _ in range(3):
      self.scc_m.update(msgs, True, False, 25., 0., 30.)
    assert self.scc_m.is_active and self.scc_m.output_v_target == 15.
