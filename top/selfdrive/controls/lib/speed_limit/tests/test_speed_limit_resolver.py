"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import random
import time
from types import SimpleNamespace
from typing import Any

from openpilot.common.parameterized import parameterized

from openpilot.cereal import custom
from openpilot.cereal.services import SERVICE_LIST
from openpilot.common.realtime import DT_MDL
from openpilot.top.selfdrive.controls.lib.speed_limit import LIMIT_LAST_MAX_DISTANCE, LIMIT_LAST_OTHER_ROAD_DISTANCE, \
  LIMIT_LAST_OTHER_ROAD_MESSAGES, LIMIT_MAX_MAP_DATA_AGE, LIMIT_MIN_SPEED

from unittest import mock

from openpilot.common.params import Params
from openpilot.top.selfdrive.controls.lib.speed_limit import helpers, speed_limit_resolver
from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_resolver import OFFSET_RANGE, SpeedLimitResolver, ALL_SOURCES
from openpilot.top.selfdrive.controls.lib.speed_limit.common import OffsetType, Policy
from openpilot.common.test import OpenpilotTestCase

SpeedLimitSource = custom.LongitudinalPlanTOP.SpeedLimit.Source
MAP_PERIOD = 1. / SERVICE_LIST['liveMapDataTOP'].frequency  # s between two liveMapDataTOP


def gps_now() -> float:
  return time.time()  # noqa: TID251 - GPS time is Unix time


def create_mock(properties, mocker):
  mock = mocker.MagicMock()
  for _property, value in properties.items():
    setattr(mock, _property, value)
  return mock


def setup_sm_mock(mocker):
  # m/s, within posted limits (TOP: a car limit past 151 km/h isn't one, MAX_SPEED_LIMIT; B-24: nor one under LIMIT_MIN_SPEED)
  cruise_speed_limit = random.uniform(LIMIT_MIN_SPEED, 40)
  live_map_data_limit = random.uniform(LIMIT_MIN_SPEED, 40)

  car_state = create_mock({
    'gasPressed': False,
    'brakePressed': False,
    'standstill': False,
  }, mocker)
  car_state_top = create_mock({
    'speedLimit': cruise_speed_limit,
  }, mocker)
  live_map_data = create_mock({
    'speedLimit': live_map_data_limit,
    'speedLimitValid': True,
    'speedLimitAhead': 0.,
    'speedLimitAheadValid': 0.,
    'speedLimitAheadDistance': 0.,
  }, mocker)
  gps_data = create_mock({
    'unixTimestampMillis': gps_now() * 1e3,  # GPS (Unix) time
    'hasFix': True,
  }, mocker)
  messages = {
    'carState': car_state,
    'liveMapDataTOP': live_map_data,
    'carStateTOP': car_state_top,
    'gpsLocation': gps_data,
  }
  sm_mock = mocker.MagicMock()
  sm_mock.__getitem__.side_effect = lambda key: messages[key]
  # TOP: real tables, as a SubMaster's: a MagicMock's own alive / valid answered yes for any service (and hid the
  # resolver's use of them from the tests that gave it a dict)
  sm_mock.alive = dict.fromkeys(messages, True)
  sm_mock.valid = dict.fromkeys(messages, True)
  return sm_mock


parametrized_policies = parameterized.expand(
  [
    (Policy.car_state_only, 'carStateTOP', SpeedLimitSource.car),
    (Policy.car_state_priority, 'carStateTOP', SpeedLimitSource.car),
    (Policy.map_data_only, 'liveMapDataTOP', SpeedLimitSource.map),
    (Policy.map_data_priority, 'liveMapDataTOP', SpeedLimitSource.map),
  ],
  names=["policy", "sm_key", "function_key"]
)


def resolver_class():
  return SpeedLimitResolver


class TestSpeedLimitResolverValidation(OpenpilotTestCase):

  @parameterized.expand(list(Policy), names=["policy"])
  def test_initial_state(self, resolver_class, policy):
    resolver = resolver_class()
    resolver.policy = policy
    for source in ALL_SOURCES:
      if source in resolver.limit_solutions:
        assert resolver.limit_solutions[source] == 0.
        assert resolver.distance_solutions[source] == 0.

  @parametrized_policies
  def test_resolver(self, resolver_class, policy, sm_key, function_key, mocker):
    resolver = resolver_class()
    resolver.policy = policy
    sm_mock = setup_sm_mock(mocker)
    source_speed_limit = sm_mock[sm_key].speedLimit

    # Assert the resolver
    resolver.update(source_speed_limit, sm_mock)
    assert resolver.speed_limit == source_speed_limit
    assert resolver.source == ALL_SOURCES[function_key]

  def test_resolver_combined(self, resolver_class, mocker):
    resolver = resolver_class()
    resolver.policy = Policy.combined
    sm_mock = setup_sm_mock(mocker)
    socket_to_source = {'carStateTOP': SpeedLimitSource.car, 'liveMapDataTOP': SpeedLimitSource.map}
    minimum_key, minimum_speed_limit = min(
      ((key, sm_mock[key].speedLimit) for key in
       socket_to_source.keys()), key=lambda x: x[1])

    # Assert the resolver
    resolver.update(minimum_speed_limit, sm_mock)
    assert resolver.speed_limit == minimum_speed_limit
    assert resolver.source == socket_to_source[minimum_key]

  @parametrized_policies
  def test_parser(self, resolver_class, policy, sm_key, function_key, mocker):
    resolver = resolver_class()
    resolver.policy = policy
    sm_mock = setup_sm_mock(mocker)
    source_speed_limit = sm_mock[sm_key].speedLimit

    # Assert the parsing
    resolver.update(source_speed_limit, sm_mock)
    assert resolver.limit_solutions[ALL_SOURCES[function_key]] == source_speed_limit
    assert resolver.distance_solutions[ALL_SOURCES[function_key]] == 0.

  @parameterized.expand(list(Policy), names=["policy"])
  def test_resolve_interaction_in_update(self, resolver_class, policy, mocker):
    v_ego = 50
    resolver = resolver_class()
    resolver.policy = policy

    sm_mock = setup_sm_mock(mocker)
    resolver.update(v_ego, sm_mock)

    # After resolution
    assert resolver.speed_limit is not None
    assert resolver.distance is not None
    assert resolver.source is not None

  @parameterized.expand(list(Policy), names=["policy"])
  def test_old_map_data_ignored(self, resolver_class, policy, mocker):
    resolver = resolver_class()
    resolver.policy = policy
    sm_mock = mocker.MagicMock()
    sm_mock['gpsLocation'].unixTimestampMillis = (gps_now() - 2 * LIMIT_MAX_MAP_DATA_AGE) * 1e3
    resolver._get_from_map_data(sm_mock)
    assert resolver.limit_solutions[SpeedLimitSource.map] == 0.
    assert resolver.distance_solutions[SpeedLimitSource.map] == 0.

  # TOP: the fix's GPS (Unix) time against the clock, not time since boot
  @staticmethod
  def _map_sm(mocker, fix_time: float, has_fix: bool = True, ahead_distance: float = 0.):
    map_data = create_mock({'speedLimit': 25., 'speedLimitValid': True, 'speedLimitAhead': 15., 'speedLimitAheadValid': True,
                            'speedLimitAheadDistance': ahead_distance}, mocker)
    gps = create_mock({'unixTimestampMillis': fix_time * 1e3, 'hasFix': has_fix}, mocker)
    messages = {'liveMapDataTOP': map_data, 'gpsLocation': gps, 'gpsLocationExternal': gps}
    sm_mock = mocker.MagicMock()
    sm_mock.__getitem__.side_effect = lambda key: messages[key]
    sm_mock.alive = dict.fromkeys(messages, True)  # real tables, as setup_sm_mock
    sm_mock.valid = dict.fromkeys(messages, True)
    return sm_mock

  def test_negative_offset_floor(self, resolver_class):
    # TOP: -30 km/h on a 50 zone would have been 20, -30 % or more on a slow limit 0 or less: the cruise law braked to a stop
    resolver = resolver_class()
    for limit, offset, final in ((50 / 3.6, -30 / 3.6, LIMIT_MIN_SPEED), (20 / 3.6, -30 / 3.6, 20 / 3.6),
                                 (5 / 3.6, -10 / 3.6, 5 / 3.6), (50 / 3.6, 10 / 3.6, 60 / 3.6), (50 / 3.6, -10 / 3.6, 40 / 3.6)):
      resolver.speed_limit, resolver.speed_limit_offset = limit, offset
      resolver.update_speed_limit_states()
      assert abs(resolver.speed_limit_final - final) < 1e-6, (limit * 3.6, offset * 3.6, resolver.speed_limit_final * 3.6)

  def test_limit_ahead_from_a_fresh_fix(self, resolver_class, mocker):
    # 25 m/s, 15 m/s 100 m ahead in map data 1 s old: 75 m left, within the 200 m it takes at LIMIT_ADAPT_ACC. TOP (B-25):
    # counted down by the map data's age, not the GPS fix's
    resolver = resolver_class()
    resolver.v_ego = 25.
    sm_mock = self._map_sm(mocker, gps_now(), ahead_distance=100.)
    sm_mock.logMonoTime = {'modelV2': 10 * 10**9, 'liveMapDataTOP': 9 * 10**9}
    resolver._get_from_map_data(sm_mock)
    assert resolver.limit_solutions[SpeedLimitSource.map] == 15.
    assert 74. < resolver.distance_solutions[SpeedLimitSource.map] <= 75.

  def test_limit_ahead_too_far(self, resolver_class, mocker):
    resolver = resolver_class()
    resolver.v_ego = 25.
    resolver._get_from_map_data(self._map_sm(mocker, gps_now() - 1., ahead_distance=1000.))
    assert resolver.limit_solutions[SpeedLimitSource.map] == 25.
    assert resolver.distance_solutions[SpeedLimitSource.map] == 0.

  def test_map_data_without_a_fix_or_time_ignored(self, resolver_class, mocker):
    resolver = resolver_class()
    resolver.v_ego = 25.
    for fix_time, has_fix in ((gps_now(), False), (gps_now() + 2 * LIMIT_MAX_MAP_DATA_AGE, True),
                              (time.monotonic(), True)):  # no fix, the clock off, a time since boot
      resolver._get_from_map_data(self._map_sm(mocker, fix_time, has_fix))
      assert resolver.limit_solutions[SpeedLimitSource.map] == 0., (fix_time, has_fix)

  def test_car_limit_only_while_current_and_a_limit(self, resolver_class, mocker):
    # TOP (F-15): a stopped card's last limit stayed; NaN, a negative or a unit mistake went on to the planner
    resolver = resolver_class()
    for alive, limit, used in ((True, 25., 25.), (False, 25., 0.), (True, float("nan"), 0.), (True, float("inf"), 0.),
                               (True, -5., 0.), (True, 152 / 3.6, 0.), (True, 150 / 3.6, 150 / 3.6)):
      sm_mock = setup_sm_mock(mocker)
      sm_mock['carStateTOP'].speedLimit = limit
      sm_mock.alive = {'carStateTOP': alive}
      resolver._get_from_car_state(sm_mock)
      assert resolver.limit_solutions[SpeedLimitSource.car] == used, (alive, limit)

  def test_messages_without_a_submaster(self, resolver_class):
    # the longitudinal maneuver tests (selfdrive/test/longitudinal_maneuvers) give the planner a dict of messages, not a
    # SubMaster: its messages count as current, with a limit or a GPS fix too (theirs have neither; one broke them all)
    for car_limit, fix, map_limit in ((0., False, 0.), (25., False, 0.), (float("nan"), False, 0.), (0., True, 20.), (25., True, 20.)):
      resolver = resolver_class()
      gps = SimpleNamespace(hasFix=fix, unixTimestampMillis=gps_now() * 1e3 if fix else 0)
      sm = {'carStateTOP': SimpleNamespace(speedLimit=car_limit),
            'liveMapDataTOP': SimpleNamespace(speedLimit=map_limit, speedLimitValid=map_limit > 0., speedLimitAhead=0.,
                                              speedLimitAheadValid=False, speedLimitAheadDistance=0.),
            resolver._gps_location_service: gps}
      resolver.update(20., sm)
      assert resolver.limit_solutions[SpeedLimitSource.car] == (car_limit if car_limit > 0. else 0.), car_limit
      assert resolver.limit_solutions[SpeedLimitSource.map] == map_limit, (fix, map_limit)

  def test_map_data_not_coming_or_invalid_ignored(self, resolver_class, mocker):
    # TOP (M23): map data that stopped coming, or that mapd_manager marked invalid (an old position), gives no limit
    resolver = resolver_class()
    resolver.v_ego = 25.
    for alive, valid in ((True, True), (False, True), (True, False)):
      sm_mock = self._map_sm(mocker, gps_now() - 1., ahead_distance=1000.)
      sm_mock.alive = {'liveMapDataTOP': alive}
      sm_mock.valid = {'liveMapDataTOP': valid}
      resolver._get_from_map_data(sm_mock)
      assert resolver.limit_solutions[SpeedLimitSource.map] == (25. if alive and valid else 0.), (alive, valid)

  @staticmethod
  def _drive(resolver, limit: float, v_ego: float, distance: float) -> None:
    """distance m at v_ego with limit (0: none) from the sources"""
    resolver.v_ego = v_ego
    for _ in range(round(distance / (v_ego * DT_MDL)) if v_ego > 0. else 200):
      resolver.speed_limit = limit
      resolver.update_speed_limit_states()

  def test_last_limit_bridges_a_short_gap(self, resolver_class):
    resolver = resolver_class()
    self._drive(resolver, 50 / 3.6, 15., 100.)
    self._drive(resolver, 0., 15., LIMIT_LAST_MAX_DISTANCE - 50.)  # an overpass, a sign the car stopped showing
    assert resolver.speed_limit_last_valid
    assert resolver.speed_limit_last == resolver.speed_limit_final_last == 50 / 3.6

  def test_last_limit_dropped_after_a_while_without_one(self, resolver_class):
    # TOP (F-06): it stayed for the rest of the drive, so a 30 zone's limit held the set speed down on the road after it
    for v_ego in (8., 15., 30.):
      resolver = resolver_class()
      self._drive(resolver, 30 / 3.6, v_ego, 100.)
      self._drive(resolver, 0., v_ego, LIMIT_LAST_MAX_DISTANCE + 2 * v_ego * DT_MDL)
      assert not resolver.speed_limit_last_valid, v_ego
      assert resolver.speed_limit_last == resolver.speed_limit_final_last == 0., v_ego

  def test_last_limit_kept_while_stopped(self, resolver_class):
    resolver = resolver_class()
    self._drive(resolver, 50 / 3.6, 15., 100.)
    self._drive(resolver, 0., 15., LIMIT_LAST_MAX_DISTANCE - 50.)
    self._drive(resolver, 0., 0., 0.)  # 10 s at a red light
    self._drive(resolver, 0., -0.1, 0.)  # v_ego a little below 0 doesn't take distance back
    self._drive(resolver, 0., 15., 40.)
    assert resolver.speed_limit_last_valid

  def test_new_limit_starts_the_distance_again(self, resolver_class):
    resolver = resolver_class()
    self._drive(resolver, 50 / 3.6, 15., 100.)
    self._drive(resolver, 0., 15., LIMIT_LAST_MAX_DISTANCE - 50.)
    self._drive(resolver, 70 / 3.6, 15., 15.)
    self._drive(resolver, 0., 15., LIMIT_LAST_MAX_DISTANCE - 50.)
    assert resolver.speed_limit_last == 70 / 3.6

  def test_settings_it_cant_use(self, resolver_class):
    # TOP (F-15): an unknown policy or offset type raised in plannerd (KeyError, NotImplementedError) on every frame
    params = Params()
    for policy, offset_type, offset, expected_offset in ((9, 7, 500, OFFSET_RANGE[1]), (-1, -1, -500, OFFSET_RANGE[0])):
      params.put("SpeedLimitPolicy", policy, block=True)
      params.put("SpeedLimitOffsetType", offset_type, block=True)
      params.put("SpeedLimitValueOffset", offset, block=True)
      resolver = resolver_class()
      assert (resolver.policy, resolver.offset_type, resolver.offset_value) == (Policy.map_data_priority, OffsetType.off, expected_offset)
      resolver.speed_limit = 20.
      assert resolver._get_speed_limit_offset() == 0
      resolver.limit_solutions = dict.fromkeys(ALL_SOURCES, 0.) | {SpeedLimitSource.car: 20.}
      assert resolver._get_source_solution_according_to_policy() == SpeedLimitSource.car
    # logged once per value, not every time it's read
    with mock.patch.object(speed_limit_resolver.cloudlog, "warning") as warning:
      resolver = resolver_class()
      for _ in range(3):
        resolver.frame = 0
        resolver.update_params()
    assert warning.call_count == 3, warning.call_args_list  # policy, offset type, offset: one line each
    # read again while driving, the same way
    resolver.frame = 0
    params.put("SpeedLimitPolicy", int(Policy.combined), block=True)
    params.put("SpeedLimitOffsetType", int(OffsetType.fixed), block=True)
    params.put("SpeedLimitValueOffset", 5, block=True)
    with mock.patch.object(speed_limit_resolver.cloudlog, "warning") as warning:
      resolver.update_params()
    assert (resolver.policy, resolver.offset_type, resolver.offset_value) == (Policy.combined, OffsetType.fixed, 5)
    assert warning.call_count == 0  # settings it can use: nothing logged


class TestSpeedLimitResolverNotLimits(OpenpilotTestCase):
  """TOP (B-24): a limit or a distance from the map or the car that isn't one is none"""

  @staticmethod
  def _map_sm(mocker, limit: float = 25., ahead: float = 15., distance: float = 50.):
    map_data = create_mock({'speedLimit': limit, 'speedLimitValid': True, 'speedLimitAhead': ahead, 'speedLimitAheadValid': True,
                            'speedLimitAheadDistance': distance}, mocker)
    gps = create_mock({'unixTimestampMillis': gps_now() * 1e3, 'hasFix': True}, mocker)
    messages = {'liveMapDataTOP': map_data, 'gpsLocation': gps, 'gpsLocationExternal': gps,
                'carStateTOP': create_mock({'speedLimit': 0.}, mocker)}
    sm_mock = mocker.MagicMock()
    sm_mock.__getitem__.side_effect = lambda key: messages[key]
    sm_mock.alive = dict.fromkeys(messages, True)
    sm_mock.valid = dict.fromkeys(messages, True)
    return sm_mock

  def test_map_limit_that_isnt_one(self, mocker):
    # inf went on to SLA (round() raised: plannerd crashed every frame); NaN, 0.1 m/s and 5 m/s (18 km/h) aren't ones either
    for limit in (float("inf"), float("nan"), 0.1, 5., -5., 152 / 3.6):
      resolver = SpeedLimitResolver()
      resolver.v_ego = 20.
      resolver._get_from_map_data(self._map_sm(mocker, limit=limit, ahead=0.))
      assert resolver.limit_solutions[SpeedLimitSource.map] == 0., limit
      resolver.policy = Policy.map_data_only
      resolver.update(20., self._map_sm(mocker, limit=limit, ahead=0.))
      assert resolver.speed_limit == 0. and resolver.speed_limit_final_last == 0., limit

  def test_map_limit_ahead_that_isnt_one(self, mocker):
    # the limit ahead the same: not taken at any distance
    for ahead in (float("inf"), float("nan"), 0.1, 5.):
      resolver = SpeedLimitResolver()
      resolver.v_ego = 25.
      resolver._get_from_map_data(self._map_sm(mocker, ahead=ahead, distance=50.))
      assert resolver.limit_solutions[SpeedLimitSource.map] == 25., ahead

  def test_distance_that_isnt_one(self, mocker):
    # max(0., NaN) is 0: the 15 m/s ahead was taken as here, as a negative distance was
    for distance in (float("nan"), -5., float("inf"), -float("inf")):
      resolver = SpeedLimitResolver()
      resolver.v_ego = 25.
      resolver._get_from_map_data(self._map_sm(mocker, distance=distance))
      assert resolver.limit_solutions[SpeedLimitSource.map] == 25., distance
      assert resolver.distance_solutions[SpeedLimitSource.map] == 0., distance

  def test_map_values_that_are_ones_unchanged(self, mocker):
    resolver = SpeedLimitResolver()
    resolver.v_ego = 25.
    resolver._get_from_map_data(self._map_sm(mocker, distance=50.))  # 15 m/s 50 m ahead, within the 200 m to adapt
    assert resolver.limit_solutions[SpeedLimitSource.map] == 15.
    assert 49. < resolver.distance_solutions[SpeedLimitSource.map] <= 50.
    resolver._get_from_map_data(self._map_sm(mocker, distance=0.))  # at the sign
    assert resolver.limit_solutions[SpeedLimitSource.map] == 15. and resolver.distance_solutions[SpeedLimitSource.map] == 0.

  def test_car_limit_valid_and_in_range(self, mocker):
    # a carStateTOP decoded from bad CAN (valid false), 0.1 m/s or 5 m/s isn't one; 30 km/h (8.333 m/s) is
    for valid, limit, used in ((True, 25., 25.), (False, 25., 0.), (True, 0.1, 0.), (True, 5., 0.), (True, 30 / 3.6, 30 / 3.6),
                               (True, LIMIT_MIN_SPEED, LIMIT_MIN_SPEED)):
      resolver = SpeedLimitResolver()
      sm_mock = setup_sm_mock(mocker)
      sm_mock['carStateTOP'].speedLimit = limit
      sm_mock.valid = {'carStateTOP': valid}
      resolver._get_from_car_state(sm_mock)
      assert resolver.limit_solutions[SpeedLimitSource.car] == used, (valid, limit)



class FakeSM(dict):
  """messages by name, with a SubMaster's message times and services"""
  def __init__(self, messages, logMonoTime=None, services=None):
    super().__init__(messages)
    self.logMonoTime = logMonoTime or {}
    self.services = services if services is not None else list(messages)


class TestSpeedLimitResolverReview(OpenpilotTestCase):
  """TOP (B-18, B-25, B-26, B-27)"""

  @staticmethod
  def _sm(limit: float, ahead: float, distance: float, map_age: float = 0., gps: str = 'gpsLocation', t: float = 100.):
    map_data = SimpleNamespace(speedLimit=limit, speedLimitValid=limit > 0., speedLimitAhead=ahead, speedLimitAheadValid=ahead > 0.,
                               speedLimitAheadDistance=distance)
    fix = SimpleNamespace(unixTimestampMillis=gps_now() * 1e3, hasFix=True)
    return FakeSM({'liveMapDataTOP': map_data, gps: fix, 'carStateTOP': SimpleNamespace(speedLimit=0.)},
                  logMonoTime={'modelV2': int(t * 1e9), 'liveMapDataTOP': int((t - map_age) * 1e9)})

  def _map_limit(self, v_ego: float, limit: float, ahead: float, distance: float, **kw) -> tuple[float, float]:
    resolver = SpeedLimitResolver()
    resolver.v_ego = v_ego
    resolver._get_from_map_data(self._sm(limit, ahead, distance, **kw))
    return resolver.limit_solutions[SpeedLimitSource.map], resolver.distance_solutions[SpeedLimitSource.map]

  def test_higher_limit_ahead_not_taken(self):
    # B-18: at 80 km/h in a 50 zone, a 70 10 m ahead was taken (it's under the speed): the target went up in the 50
    assert self._map_limit(80 / 3.6, 50 / 3.6, 70 / 3.6, 10.) == (50 / 3.6, 0.)

  def test_lower_limit_ahead_from_the_limit_here(self):
    # B-18: at 45 km/h in a 90 zone a 50 ahead wasn't taken until the car (heading for 90) was over 50. From 90 it takes
    # ~216 m at LIMIT_ADAPT_ACC
    limit, ahead = 90 / 3.6, 50 / 3.6
    assert self._map_limit(45 / 3.6, limit, ahead, 150.) == (ahead, 150.)
    assert self._map_limit(45 / 3.6, limit, ahead, 300.) == (limit, 0.)
    # faster than the limit here: from its own speed, as before
    assert self._map_limit(100 / 3.6, limit, ahead, 260.)[0] == ahead

  def test_limit_ahead_without_one_here(self):
    # none here: by the speed, as before (the higher one not under it, the lower one from it)
    assert self._map_limit(25., 0., 15., 100.) == (15., 100.)
    assert self._map_limit(10., 0., 15., 10.) == (0., 0.)

  def test_map_data_age(self):
    # B-25: the distance ahead counted down by the map data's age; data older than MAP_DATA_MAX_MSG_AGE isn't used (SubMaster
    # took it for 10 s: ~300 m at 30 m/s)
    assert self._map_limit(25., 25., 15., 100., map_age=1.) == (15., 75.)
    assert self._map_limit(25., 25., 15., 100., map_age=speed_limit_resolver.MAP_DATA_MAX_MSG_AGE + 0.5) == (0., 0.)
    assert self._map_limit(25., 25., 15., 100., map_age=-0.05) == (15., 100.)  # sent after this frame's modelV2: not further

  def test_last_limit_by_the_time_that_passed(self):
    # B-26: modelV2 at 10 Hz: the last limit went after 1000 m, two frames for one of DT_MDL
    v_ego, t = 25., 100.
    resolver = SpeedLimitResolver()
    resolver.policy = Policy.map_data_only
    resolver.update(v_ego, self._sm(50 / 3.6, 0., 0., t=t))
    assert resolver.speed_limit_last == 50 / 3.6
    steps = 0
    while resolver.speed_limit_last_valid and steps < 1000:
      t += 0.1
      resolver.update(v_ego, self._sm(0., 0., 0., t=t))
      steps += 1
    assert abs(steps * 0.1 * v_ego - LIMIT_LAST_MAX_DISTANCE) <= 2 * v_ego * 0.1, steps

  def test_frame_dt(self):
    resolver = SpeedLimitResolver()
    assert resolver._frame_dt(FakeSM({}, {'modelV2': 10**9})) == DT_MDL  # the first: nothing to go by
    assert abs(resolver._frame_dt(FakeSM({}, {'modelV2': 10**9 + 10**8})) - 0.1) < 1e-9
    assert resolver._frame_dt(FakeSM({}, {'modelV2': 10**9})) == DT_MDL  # backwards
    assert resolver._frame_dt(FakeSM({}, {'modelV2': 100 * 10**9})) == speed_limit_resolver.MAX_FRAME_DT
    assert resolver._frame_dt({}) == DT_MDL  # the maneuvers' dict

  def test_gps_service_plannerd_subscribed(self):
    # B-27: plannerd and the resolver read UbloxAvailable apart: the resolver read a service plannerd hadn't subscribed,
    # a KeyError every frame
    for preferred, subscribed in (('gpsLocationExternal', 'gpsLocation'), ('gpsLocation', 'gpsLocationExternal')):
      resolver = SpeedLimitResolver()
      resolver._gps_location_service = preferred
      resolver.v_ego = 20.
      resolver._get_from_map_data(self._sm(25., 0., 0., gps=subscribed))
      assert resolver.limit_solutions[SpeedLimitSource.map] == 25., (preferred, subscribed)
    assert helpers.gps_service(FakeSM({}, services=['gpsLocation', 'gpsLocationExternal']), 'gpsLocationExternal') == 'gpsLocationExternal'
    assert helpers.gps_service({}, 'gpsLocation') == 'gpsLocation'  # not a SubMaster: as asked


class TestSpeedLimitResolverRoadChange(OpenpilotTestCase):
  """TOP: the map's last limit went on for 500 m on any road after it: on an untagged street after a 70 road, the 70.
  Dropped once the map has the car on another road without a limit (LIMIT_LAST_OTHER_ROAD_DISTANCE); kept on the same
  road (a stretch missing from the map) and without the map's road, as before"""

  def setup_method(self):
    self._new()

  def _new(self):
    self.resolver = SpeedLimitResolver()
    self.resolver.policy = Policy.map_data_only
    self.t = 100.

  def _drive(self, limit: float, road: str | None, distance: float, v_ego: float = 15., car_limit: float = 0.,
             has_fix: bool = True, map_period: float | None = None, goes_on: bool = False) -> None:
    """distance m at v_ego, the map giving limit (0: none) on road (None: no road found): a new map message every frame,
    or every map_period s (MAP_PERIOD: liveMapDataTOP's) from the first frame"""
    sent = None
    for _ in range(max(1, round(distance / (v_ego * 0.05))) if v_ego > 0. else 100):
      self.t += 0.05
      if sent is None or map_period is None or self.t - sent >= map_period - 1e-6:
        sent = self.t
      map_data = SimpleNamespace(speedLimit=limit, speedLimitValid=limit > 0., speedLimitAhead=0., speedLimitAheadValid=False,
                                 speedLimitAheadDistance=0., roadName=road or "", roadKnown=road is not None, goesOn=goes_on)
      fix = SimpleNamespace(unixTimestampMillis=gps_now() * 1e3, hasFix=has_fix)
      sm: Any = FakeSM({'liveMapDataTOP': map_data, 'gpsLocation': fix, 'carStateTOP': SimpleNamespace(speedLimit=car_limit)},
                       logMonoTime={'modelV2': int(self.t * 1e9), 'liveMapDataTOP': int(sent * 1e9)})
      self.resolver.update(v_ego, sm)

  def test_in_a_tunnel(self):
    # without a fix: the limits of the road that goes on (goesOn), as far as they're told, and no others
    self._drive(80 / 3.6, "蔣渭水高速公路", 100.)
    self._drive(80 / 3.6, "蔣渭水高速公路", 3 * LIMIT_LAST_MAX_DISTANCE, has_fix=False, goes_on=True)
    assert self.resolver.speed_limit == self.resolver.speed_limit_last == 80 / 3.6 and self.resolver.last_map_road == "蔣渭水高速公路"
    self._drive(70 / 3.6, "蔣渭水高速公路", 10., has_fix=False, goes_on=True)
    assert self.resolver.speed_limit == 70 / 3.6
    self._drive(50 / 3.6, "北32", 10., has_fix=False)
    assert self.resolver.speed_limit == 0. and self.resolver.speed_limit_last == 70 / 3.6

  def test_same_road_bridged(self):
    self._drive(50 / 3.6, "中豐路", 100.)
    self._drive(0., "中豐路", LIMIT_LAST_MAX_DISTANCE - 50.)  # a stretch the map has no limit for
    assert self.resolver.speed_limit_last == 50 / 3.6

  def test_another_road_drops_it(self):
    self._drive(70 / 3.6, "中豐路", 100.)
    self._drive(0., "民族路", LIMIT_LAST_OTHER_ROAD_DISTANCE - 5.)
    assert self.resolver.speed_limit_last == 70 / 3.6  # not at once
    self._drive(0., "民族路", 10.)
    assert not self.resolver.speed_limit_last_valid and self.resolver.speed_limit_final_last == 0.
    assert self.resolver.last_map_road is None
    self._drive(50 / 3.6, "民族路", 10.)  # its own limit later
    assert self.resolver.speed_limit_last == 50 / 3.6 and self.resolver.last_map_road == "民族路"

  def test_a_road_crossed_for_a_moment(self):
    # at a junction mapd can take the road crossing for a moment: kept, and the distance on it starts again
    self._drive(50 / 3.6, "中豐路", 100.)
    for _ in range(3):
      self._drive(0., "民族路", LIMIT_LAST_OTHER_ROAD_DISTANCE - 10.)
      self._drive(0., "中豐路", 15.)
    assert self.resolver.speed_limit_last == 50 / 3.6

  def test_one_map_message_on_the_road_crossing(self):
    # less than a second on the road crossing at a junction is 30 m and more past 30 m/s. Dropped only once
    # LIMIT_LAST_OTHER_ROAD_MESSAGES messages, one after another, and LIMIT_LAST_OTHER_ROAD_DISTANCE on it
    for v in (38., 41.):
      self._new()
      self._drive(70 / 3.6, "中豐路", 300., v_ego=v, map_period=MAP_PERIOD)
      self._drive(0., "民族路", v * 0.8, v_ego=v, map_period=MAP_PERIOD)
      assert self.resolver.other_road_distance >= LIMIT_LAST_OTHER_ROAD_DISTANCE
      assert self.resolver.other_road_messages == LIMIT_LAST_OTHER_ROAD_MESSAGES - 1
      self._drive(0., "中豐路", v, v_ego=v, map_period=MAP_PERIOD)
      assert self.resolver.speed_limit_last == 70 / 3.6, v
      self._drive(0., "民族路", 1.2 * v, v_ego=v, map_period=MAP_PERIOD)  # more than a second: it's on that road
      assert not self.resolver.speed_limit_last_valid, v
    # slow, the messages but not yet the distance: kept until it's driven
    self._new()
    self._drive(50 / 3.6, "中豐路", 100., v_ego=10., map_period=MAP_PERIOD)
    self._drive(0., "民族路", 15., v_ego=10., map_period=MAP_PERIOD)
    assert self.resolver.other_road_messages >= LIMIT_LAST_OTHER_ROAD_MESSAGES and self.resolver.speed_limit_last == 50 / 3.6
    self._drive(0., "民族路", 20., v_ego=10., map_period=MAP_PERIOD)
    assert not self.resolver.speed_limit_last_valid

  def test_the_messages_are_about_a_second(self):
    # at another rate LIMIT_LAST_OTHER_ROAD_MESSAGES has to change too
    assert 0.8 <= LIMIT_LAST_OTHER_ROAD_MESSAGES * MAP_PERIOD <= 1.2

  def test_sections_are_one_road(self):
    for before, after in (("中正路一段", "中正路二段"), ("中豐路山頂段", "中豐路"), ("台1線", "台1線")):
      self._new()
      self._drive(50 / 3.6, before, 100.)
      self._drive(0., after, 200.)
      assert self.resolver.speed_limit_last == 50 / 3.6, (before, after)
    assert [speed_limit_resolver.road_of(n) for n in ("中正路一段", " 中豐路山頂段 ", "光復南路", "台1線", "Main St", "段", "")] == \
      ["中正路", "中豐路", "光復南路", "台1線", "Main St", "段", ""]
    assert speed_limit_resolver.road_of(None) == "" and speed_limit_resolver.road_of(mock.MagicMock()) == ""

  def test_without_the_maps_road(self):
    # no road found (no tile, none matched), or no map data: as before, bridged for LIMIT_LAST_MAX_DISTANCE
    self._drive(50 / 3.6, "中豐路", 100.)
    self._drive(0., None, LIMIT_LAST_MAX_DISTANCE - 50.)
    assert self.resolver.speed_limit_last == 50 / 3.6
    self._drive(0., None, 60.)
    assert not self.resolver.speed_limit_last_valid

  def test_map_data_lost_on_another_road(self):
    # the road from the map only while its data is used: without a fix (a tunnel) the last road it had isn't this one
    self._drive(50 / 3.6, "中豐路", 100.)
    self._drive(0., "民族路", LIMIT_LAST_OTHER_ROAD_DISTANCE - 10.)
    self._drive(0., "民族路", 200., has_fix=False)
    assert self.resolver.speed_limit_last == 50 / 3.6 and self.resolver.map_road is None

  def test_unnamed_roads(self):
    # mapd's name is the way's name, else its ref: none for either, the same (unknown) road
    self._drive(50 / 3.6, "", 100.)
    self._drive(0., "", 200.)
    assert self.resolver.speed_limit_last == 50 / 3.6
    self._drive(0., "民族路", LIMIT_LAST_OTHER_ROAD_DISTANCE + 5.)
    assert not self.resolver.speed_limit_last_valid

  def test_stopped_on_another_road(self):
    # by distance: at a red light just past the turn it stays until the car drives on
    self._drive(50 / 3.6, "中豐路", 100.)
    self._drive(0., "民族路", 10.)
    self._drive(0., "民族路", 0., v_ego=0.)
    assert self.resolver.speed_limit_last == 50 / 3.6
    self._drive(0., "民族路", LIMIT_LAST_OTHER_ROAD_DISTANCE)
    assert not self.resolver.speed_limit_last_valid

  def test_the_cars_limit_kept(self):
    # the car's last limit (its sign recognition) isn't the map's road's
    self.resolver.policy = Policy.car_state_only
    self._drive(0., "中豐路", 50., car_limit=60 / 3.6)
    self._drive(0., "民族路", 200.)
    assert self.resolver.speed_limit_last == 60 / 3.6 and self.resolver.last_map_road is None

  def test_engaging_forgets_the_road(self):
    self._drive(50 / 3.6, "中豐路", 100.)
    self.resolver.forget_last()
    assert self.resolver.last_map_road is None and self.resolver.other_road_distance == 0.
