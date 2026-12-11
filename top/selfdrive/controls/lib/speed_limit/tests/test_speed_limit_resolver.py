"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import random
import time

from openpilot.common.parameterized import parameterized

from openpilot.cereal import custom
from openpilot.top.selfdrive.controls.lib.speed_limit import LIMIT_MAX_MAP_DATA_AGE

from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_resolver import SpeedLimitResolver, ALL_SOURCES
from openpilot.top.selfdrive.controls.lib.speed_limit.common import Policy
from openpilot.common.test import OpenpilotTestCase

SpeedLimitSource = custom.LongitudinalPlanTOP.SpeedLimit.Source


def gps_now() -> float:
  return time.time()  # noqa: TID251 - GPS time is Unix time


def create_mock(properties, mocker):
  mock = mocker.MagicMock()
  for _property, value in properties.items():
    setattr(mock, _property, value)
  return mock


def setup_sm_mock(mocker):
  cruise_speed_limit = random.uniform(0, 120)
  live_map_data_limit = random.uniform(0, 120)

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
  sm_mock = mocker.MagicMock()
  sm_mock.__getitem__.side_effect = lambda key: {
    'carState': car_state,
    'liveMapDataTOP': live_map_data,
    'carStateTOP': car_state_top,
    'gpsLocation': gps_data,
  }[key]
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
    sm_mock = mocker.MagicMock()
    sm_mock.__getitem__.side_effect = lambda key: {'liveMapDataTOP': map_data, 'gpsLocation': gps, 'gpsLocationExternal': gps}[key]
    return sm_mock

  def test_limit_ahead_from_a_fresh_fix(self, resolver_class, mocker):
    # 25 m/s, 15 m/s 100 m ahead of a fix 1 s old: 75 m left, within the 200 m it takes at LIMIT_ADAPT_ACC
    resolver = resolver_class()
    resolver.v_ego = 25.
    resolver._get_from_map_data(self._map_sm(mocker, gps_now() - 1., ahead_distance=100.))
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
