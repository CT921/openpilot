"""TOP: the longitudinal maneuver tests (selfdrive/test/longitudinal_maneuvers, CI only: they need acados) hand the planner
a dict of messages, not a SubMaster. LongitudinalPlannerTOP takes the same dict here, without acados: a SubMaster-only
use on its path (sm.alive, sm.valid) broke all those tests once (122f4c3, F-15). Also with what they never send: a car
speed limit, a GPS fix with map limits."""
import ast
import importlib.util
import math
import time
from types import SimpleNamespace
from typing import Any

from opendbc.car.honda.interface import CarInterface
from opendbc.car.honda.values import CAR
from opendbc.car.structs import car
from openpilot.cereal import custom, log
from openpilot.common.constants import CV
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.cruise import V_CRUISE_MAX
from openpilot.top.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlannerTOP, LongitudinalPlanSource, set_speed_kph

SpeedLimitSource = custom.LongitudinalPlanTOP.SpeedLimit.Source
MANEUVER = "openpilot.selfdrive.test.longitudinal_maneuvers.maneuver"


def maneuver_services() -> set[str]:
  """The services the maneuver tests' _make_messages() returns, read from its source (importing it needs acados)"""
  spec = importlib.util.find_spec(MANEUVER)
  assert spec is not None and spec.origin is not None
  tree = ast.parse(open(spec.origin).read())
  make = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "_make_messages")
  returned = next(node.value for node in ast.walk(make) if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict))
  return {key.value for key in returned.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)}


def messages(car_limit: float = 0., fix: bool = False, map_limit: float = 0., enabled: bool = False) -> dict:
  """As the maneuver tests make them, but for the limits and the fix"""
  gps = log.GpsLocationData(hasFix=fix, unixTimestampMillis=int(time.time() * 1e3) if fix else 0)  # noqa: TID251 - GPS time
  return {
    'radarState': log.RadarState(),
    'modelV2': log.ModelDataV2(),
    'carState': car.CarState(vEgo=20., vCruise=100.),
    'controlsState': log.ControlsState(),
    'selfdriveState': log.SelfdriveState(),
    'vehicleParameters': log.VehicleParameters(),
    'carControl': car.CarControl(enabled=enabled, orientationNED=[0., 0., 0.]),
    'topControlsState': custom.TopControlsState(pitch=0.),
    'carStateTOP': custom.CarStateTOP(speedLimit=car_limit),
    'liveMapDataTOP': custom.LiveMapDataTOP(speedLimit=map_limit, speedLimitValid=map_limit > 0.),
    'gpsLocation': gps,
    'gpsLocationExternal': gps,
  }


class TestPlannerMessages(OpenpilotTestCase):
  def test_same_services_as_the_maneuver_tests(self):
    assert set(messages()) == maneuver_services()

  def test_dict_of_messages(self):
    CP = CarInterface.get_non_essential_params(CAR.HONDA_CIVIC)  # as the maneuver tests
    cases = ((0., False, 0.), (25., False, 0.), (float("nan"), False, 0.), (0., True, 20.), (25., True, 20.))
    for car_limit, fix, map_limit in cases:
      for enabled in (False, True):
        planner = LongitudinalPlannerTOP(CP)
        sm: Any = messages(car_limit, fix, map_limit, enabled)  # a dict where a SubMaster is declared, as the maneuver tests do
        for _ in range(3):
          v_target, a_target = planner.update_targets(sm, 20., 0., 30.)
        case = (car_limit, fix, map_limit, enabled)
        assert math.isfinite(v_target) and math.isfinite(a_target), case
        assert planner.resolver.limit_solutions[SpeedLimitSource.car] == (car_limit if car_limit > 0. else 0.), case
        assert planner.resolver.limit_solutions[SpeedLimitSource.map] == map_limit, case

  def test_engage_forgets_the_last_limit(self):
    # TOP (F-06): a limit seen before openpilot engaged isn't kept into the engagement; one lost while engaged is
    planner = LongitudinalPlannerTOP(CarInterface.get_non_essential_params(CAR.HONDA_CIVIC))

    def update(car_limit: float, enabled: bool) -> float:
      sm: Any = messages(car_limit=car_limit, enabled=enabled)
      planner.update_targets(sm, 20., 0., 30.)
      return planner.resolver.speed_limit_last

    assert update(25., False) == 25.  # disengaged, a limit
    assert update(0., False) == 25.   # kept while disengaged too (up to LIMIT_LAST_MAX_DISTANCE)
    assert update(0., True) == 0.     # engaged: not the one from before
    assert update(30., True) == 30.
    assert update(0., True) == 30.    # lost while engaged: kept


class TestSetSpeedsThatArentOnes(OpenpilotTestCase):
  """TOP (B-23, B-28): a set speed that's unset (255), unknown (-1), NaN or inf"""

  def test_close_follow_terms_logged(self):
    # the long MPC's lead ease, a-change relief and danger zone start, in longitudinalPlanTOP for rlogs
    class SM(dict):
      def all_checks(self, service_list=None):
        return True

    class PM:
      def __init__(self):
        self.sent: list = []

      def send(self, name, msg):
        self.sent.append((name, msg))

    planner = LongitudinalPlannerTOP(CarInterface.get_non_essential_params(CAR.HONDA_CIVIC))
    sm: Any = SM(messages())
    planner.update_targets(sm, 20., 0., 30.)
    pm: Any = PM()
    planner.publish_longitudinal_plan_top(sm, pm, SimpleNamespace(lead_ease=0.5, close_relief=0.55, lead_danger_factor=0.825))
    planner.publish_longitudinal_plan_top(sm, pm)  # without the MPC: left at 0
    (name, eased), (_, without) = pm.sent
    assert name == 'longitudinalPlanTOP'
    plan = eased.longitudinalPlanTOP
    assert math.isclose(plan.leadEase, 0.5, rel_tol=1e-6) and math.isclose(plan.closeRelief, 0.55, rel_tol=1e-6)
    assert math.isclose(plan.leadDangerFactor, 0.825, rel_tol=1e-6)
    assert without.longitudinalPlanTOP.leadEase == 0. and without.longitudinalPlanTOP.leadDangerFactor == 0.

  def test_set_speed_kph(self):
    assert set_speed_kph(100.) == 100. and set_speed_kph(0.) == 0.
    assert set_speed_kph(200.) == V_CRUISE_MAX  # capped, as before
    for v in (255., 300., -1., -5., math.nan, math.inf, -math.inf):
      assert set_speed_kph(v) is None, v

  def test_cluster_speed_doesnt_crash_the_planner(self):
    # B-23: min(NaN, 145) is NaN, and SLA's round() raised on it (on -inf too): plannerd crashed every frame, SLA off too
    CP = CarInterface.get_non_essential_params(CAR.HONDA_CIVIC)
    for cluster in (math.nan, -math.inf, math.inf, -1., 255.):
      for enabled in (False, True):
        planner = LongitudinalPlannerTOP(CP)
        sm: Any = messages(car_limit=25., enabled=enabled)
        sm['carState'] = car.CarState(vEgo=20., vCruise=100., vCruiseCluster=cluster)
        for _ in range(3):
          v_target, a_target = planner.update_targets(sm, 20., 0., 30.)
        assert math.isfinite(v_target) and math.isfinite(a_target), (cluster, enabled)
        assert planner.sla.v_cruise_cluster == V_CRUISE_MAX * CV.KPH_TO_MS, (cluster, enabled)  # as an unset one

  def test_nan_cruise_doesnt_keep_the_lead(self):
    # B-28: min() keeps a NaN it meets first (cruise's), so SCC/SLA never led and their braking was lost
    planner = LongitudinalPlannerTOP(CarInterface.get_non_essential_params(CAR.HONDA_CIVIC))
    sm: Any = messages(enabled=True)
    v_target, _ = planner.update_targets(sm, 20., 0., math.nan)
    assert planner.source == LongitudinalPlanSource.cruise and v_target == V_CRUISE_MAX * CV.KPH_TO_MS  # as unset

    sla_update = planner.sla.update

    def sla_with_a_target(*args, **kwargs):
      sla_update(*args, **kwargs)
      planner.sla.output_v_target = 15.

    planner.sla.update = sla_with_a_target  # type: ignore[method-assign]
    v_target, _ = planner.update_targets(sm, 20., 0., math.nan)
    assert planner.source == LongitudinalPlanSource.speedLimitAssist and v_target == 15.

  def test_a_nan_target_never_leads(self):
    planner = LongitudinalPlannerTOP(CarInterface.get_non_essential_params(CAR.HONDA_CIVIC))
    sm: Any = messages(enabled=True)
    sla_update = planner.sla.update

    def sla_with_a_nan_target(*args, **kwargs):
      sla_update(*args, **kwargs)
      planner.sla.output_v_target = math.nan

    planner.sla.update = sla_with_a_nan_target  # type: ignore[method-assign]
    v_target, _ = planner.update_targets(sm, 20., 0., 30.)
    assert planner.source == LongitudinalPlanSource.cruise and v_target == 30.

