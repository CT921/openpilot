"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import json
import math
import platform
import random
import time
from types import SimpleNamespace
from unittest import mock
from unittest.mock import MagicMock

from openpilot.cereal import custom
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.top.selfdrive.controls.lib.smart_cruise_control.map_controller import MAX_TARGET_VELOCITIES, R, SmartCruiseControlMap, \
  distance_to_point, parse_velocities
from openpilot.common.test import OpenpilotTestCase

MapState = VisionState = custom.LongitudinalPlanTOP.SmartCruiseControl.MapState


class TestSmartCruiseControlMap(OpenpilotTestCase):

  def setup_method(self):
    self.params = Params()
    self.mem_params = Params("/dev/shm/params") if platform.system() != "Darwin" else self.params
    self.reset_params()
    self.scc_m = SmartCruiseControlMap()
    self.sm = MagicMock()
    self.gps = SimpleNamespace(latitude=0.0, longitude=0.0, hasFix=True, unixTimestampMillis=time.time() * 1e3)  # noqa: TID251
    self.sm.__getitem__.return_value = self.gps
    # TOP: real tables, as a SubMaster's (a MagicMock's answer yes for anything)
    self.sm.alive = {'liveMapDataTOP': True}
    self.sm.valid = {'liveMapDataTOP': True}

  def reset_params(self):
    self.params.put_bool("SmartCruiseControlMap", True, block=True)

    self.params.put("MapTargetVelocities", "{}", block=True)

  def test_initial_state(self):
    assert self.scc_m.state == VisionState.disabled
    assert not self.scc_m.is_active
    assert self.scc_m.output_v_target == V_CRUISE_UNSET
    assert self.scc_m.output_a_target == 0.

  def test_system_disabled(self):
    self.params.put_bool("SmartCruiseControlMap", False, block=True)
    self.scc_m.enabled = self.params.get_bool("SmartCruiseControlMap")

    for _ in range(int(10. / DT_MDL)):
      self.scc_m.update(self.sm, True, False, 0., 0., 0.)
    assert self.scc_m.state == VisionState.disabled
    assert not self.scc_m.is_active

  def test_bad_target_velocities(self):
    # TOP (M10): whatever mapd left there, plannerd goes on with no map targets instead of crashing
    for raw in ("not json", "[1, 2]", '[{"latitude": 1.0}]', '[{"latitude": 1, "longitude": 2, "velocity": "fast"}]',
                '[{"latitude": 1, "longitude": 2, "velocity": NaN}]', '{"a": 1}', "null", "",
                '[{"latitude": 1, "longitude": 2, "velocity": 10}, {"latitude": 1, "longitude": 2, "velocity": -5}]'):
      self.mem_params.put("MapTargetVelocities", raw, block=True)
      self.scc_m.update(self.sm, True, False, 20., 0., 30.)
      assert self.scc_m.target_velocities == [], raw
    good = [{"latitude": 1.0, "longitude": 2.0, "velocity": 10.0}]
    self.mem_params.put("MapTargetVelocities", json.dumps(good), block=True)
    self.scc_m.update(self.sm, True, False, 20., 0., 30.)
    assert self.scc_m.target_velocities == good

  def test_points_that_arent_places(self):
    # TOP (B-33, B-34): an integer too big for a float raised OverflowError in isfinite (plannerd died); a point out of
    # range was wrapped by the trigonometry to another place; a list of any length was a distance per point each frame
    big = "1" + "0" * 400
    for raw in ('[{"latitude": ' + big + ', "longitude": 2, "velocity": 10}]',
                '[{"latitude": 1, "longitude": 2, "velocity": ' + big + '}]',
                '[{"latitude": 91, "longitude": 2, "velocity": 10}]', '[{"latitude": 1, "longitude": -181, "velocity": 10}]',
                json.dumps([{"latitude": 1.0, "longitude": 2.0, "velocity": 10.0}] * (MAX_TARGET_VELOCITIES + 1))):
      assert parse_velocities(raw) == [], raw[:60]
    edge = [{"latitude": 90.0, "longitude": -180.0, "velocity": 10.0}] * MAX_TARGET_VELOCITIES
    assert parse_velocities(json.dumps(edge)) == edge

  def test_distance_at_the_antipode(self):
    # TOP (B-34): rounding put a a hair over 1 for ~4% of antipodal pairs, and sqrt(1 - a) raised
    rnd = random.Random(0)
    for _ in range(2000):
      lat, lon = rnd.uniform(-90, 90), rnd.uniform(-180, 180)
      ax, ay, bx, by = (math.radians(x) for x in (lat, lon, -lat, lon - 180 if lon > 0 else lon + 180))
      assert abs(distance_to_point(ax, ay, bx, by) - math.pi * R) < 1.

  def test_off_reads_nothing(self):
    # TOP (M10): turned off, no param read or JSON parse every frame
    self.params.put_bool("SmartCruiseControlMap", False, block=True)
    self.scc_m.enabled = False
    self.scc_m.frame = 1  # not a params update frame
    with mock.patch.object(self.scc_m.mem_params, "get") as get:
      for _ in range(10):
        self.scc_m.update(self.sm, True, False, 20., 0., 30.)
    get.assert_not_called()

  def test_parsed_once(self):
    # TOP (M10): the same value isn't parsed again every frame
    self.mem_params.put("MapTargetVelocities", json.dumps([{"latitude": 1.0, "longitude": 2.0, "velocity": 10.0}]), block=True)
    with mock.patch("openpilot.top.selfdrive.controls.lib.smart_cruise_control.map_controller.json.loads", wraps=json.loads) as loads:
      for _ in range(10):
        self.scc_m.update(self.sm, True, False, 20., 0., 30.)
    assert loads.call_count == 1

  def test_disabled(self):
    for _ in range(int(10. / DT_MDL)):
      self.scc_m.update(self.sm, False, False, 0., 0., 0.)
    assert self.scc_m.state == VisionState.disabled

  def test_transition_disabled_to_enabled(self):
    for _ in range(int(10. / DT_MDL)):
      self.scc_m.update(self.sm, True, False, 0., 0., 0.)
    assert self.scc_m.state == VisionState.enabled

  def test_moderate_curve(self):
    # from sunnypilot #1816: `... / 2 * a` parsed as `(.../2)*a` instead of `.../(2*a)`, making max_d ~11x too small
    # so the moderate-curve branch never tripped. v_ego=25, a_ego=0, tv=24: max_d ~45 m vs ~4 m at a 40 m waypoint.
    waypoint_lon_deg = (40.0 / R) * (180.0 / math.pi)
    self.mem_params.put("MapTargetVelocities",
                        json.dumps([{"latitude": 0.0, "longitude": waypoint_lon_deg, "velocity": 24.0}]), block=True)

    self.scc_m.update(self.sm, True, False, 25.0, 0.0, 30.0)

    self.assertAlmostEqual(self.scc_m.v_target, 24.0, delta=24.0 * 1e-6)

  def test_position_only_while_gps_has_one(self):
    # TOP (F-08): without a fix, or with one GPS stopped sending (the last message stays), the position is an old one:
    # slowed down for a curve it was at, wherever the car is now
    waypoint_lon_deg = (40.0 / R) * (180.0 / math.pi)
    self.mem_params.put("MapTargetVelocities",
                        json.dumps([{"latitude": 0.0, "longitude": waypoint_lon_deg, "velocity": 15.0}]), block=True)
    now = time.time()  # noqa: TID251 - GPS time is Unix time
    for fix, age, turning in ((True, 0., True), (False, 0., False), (True, 11., False), (True, -11., False), (True, 9., True)):
      self.gps.hasFix, self.gps.unixTimestampMillis = fix, (now - age) * 1e3
      for _ in range(3):
        self.scc_m.update(self.sm, True, False, 25.0, 0.0, 30.0)
      assert (self.scc_m.state == MapState.turning) == turning, (fix, age, self.scc_m.state)
      assert self.scc_m.is_active == turning and (self.scc_m.output_v_target == V_CRUISE_UNSET) != turning, (fix, age)

  def test_only_with_current_map_data(self):
    # TOP (F-08): MapTargetVelocities is mapd's param, left as it was when mapd stopped (mapd_manager then marks its
    # map data invalid): its curves were slowed down for, wherever the car was, for the rest of the drive
    waypoint_lon_deg = (40.0 / R) * (180.0 / math.pi)
    self.mem_params.put("MapTargetVelocities",
                        json.dumps([{"latitude": 0.0, "longitude": waypoint_lon_deg, "velocity": 15.0}]), block=True)
    for alive, valid, turning in ((True, True, True), (False, True, False), (True, False, False), (True, True, True)):
      self.sm.alive, self.sm.valid = {'liveMapDataTOP': alive}, {'liveMapDataTOP': valid}
      for _ in range(3):
        self.scc_m.update(self.sm, True, False, 25.0, 0.0, 30.0)
      assert (self.scc_m.state == MapState.turning) == turning, (alive, valid, self.scc_m.state)
      assert (self.scc_m.output_v_target == V_CRUISE_UNSET) != turning, (alive, valid)

  def _drive(self, points: list[dict], frames: int = 3) -> None:
    self.mem_params.put("MapTargetVelocities", json.dumps(points), block=True)
    for _ in range(frames):
      self.scc_m.update(self.sm, True, False, 25.0, 0.0, 30.0)

  def test_zero_velocity_point_doesnt_hide_a_curve(self):
    # TOP (B-13): mapd leaves a straight point (curvature 0) as {0, 0, 0}. As the lowest one in reach it was the target, and
    # a v_target of 0 is none: the curve after it never turned. One at the car (the tests' car is at 0, 0, as mapd puts
    # them) and one at 20 m, each before a 15 m/s curve at 40 m
    curve = {"latitude": 0.0, "longitude": (40.0 / R) * (180.0 / math.pi), "velocity": 15.0}
    for zero in ({"latitude": 0.0, "longitude": 0.0, "velocity": 0.0},
                 {"latitude": 0.0, "longitude": (20.0 / R) * (180.0 / math.pi), "velocity": 0.0}):
      self.scc_m = SmartCruiseControlMap()
      self._drive([zero, curve])
      assert self.scc_m.target_velocities == [curve], zero
      assert self.scc_m.v_target == 15.0 and self.scc_m.state == MapState.turning and self.scc_m.is_active, zero
      assert self.scc_m.output_v_target == 15.0 and self.scc_m.output_a_target < 0., zero

  def test_only_zero_velocity_points(self):
    # straight road only: no target, no braking
    self._drive([{"latitude": 0.0, "longitude": 0.0, "velocity": 0.0},
                 {"latitude": 0.0, "longitude": (20.0 / R) * (180.0 / math.pi), "velocity": 0.0}])
    assert self.scc_m.target_velocities == []
    assert self.scc_m.state == MapState.enabled and not self.scc_m.is_active
    assert self.scc_m.output_v_target == V_CRUISE_UNSET and self.scc_m.output_a_target == 0.

  def test_negative_velocity_still_voids_the_list(self):
    # F-08 as it was: a negative velocity is a bad list, not a point to skip
    self._drive([{"latitude": 0.0, "longitude": (40.0 / R) * (180.0 / math.pi), "velocity": 15.0},
                 {"latitude": 0.0, "longitude": 0.0, "velocity": 0.0},
                 {"latitude": 0.0, "longitude": 0.0, "velocity": -1.0}])
    assert self.scc_m.target_velocities == [] and not self.scc_m.is_active

  # TODO-TOP: mock data from modelV2 to test other states

  def test_gps_service_plannerd_subscribed(self):
    # TOP (B-27): UbloxAvailable read apart from plannerd's: the GPS read from a service plannerd hadn't subscribed, a
    # KeyError every frame
    waypoint_lon_deg = (40.0 / R) * (180.0 / math.pi)
    self.mem_params.put("MapTargetVelocities",
                        json.dumps([{"latitude": 0.0, "longitude": waypoint_lon_deg, "velocity": 15.0}]), block=True)
    for preferred, subscribed in (('gpsLocationExternal', 'gpsLocation'), ('gpsLocation', 'gpsLocationExternal')):
      self.scc_m = SmartCruiseControlMap()
      self.scc_m.gps_location_service = preferred
      self.sm.services = ['modelV2', 'liveMapDataTOP', subscribed]
      self.sm.__getitem__.side_effect = lambda s, subscribed=subscribed: self.gps if s == subscribed else (_ for _ in ()).throw(KeyError(s))
      for _ in range(3):
        self.scc_m.update(self.sm, True, False, 25.0, 0.0, 30.0)
      assert self.scc_m.state == MapState.turning, (preferred, self.scc_m.state)
