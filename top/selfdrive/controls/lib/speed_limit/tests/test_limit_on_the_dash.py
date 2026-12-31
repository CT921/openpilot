"""TOP: a limit is a speed on the dash. SLA held a Prius v (its dash 9 % over the car's speed) at 76 in a 70 zone, and was at 69
passing a 60 sign, 66 at the end of its 170 m (C3X log)"""
import collections
import math
import time
from typing import Any, cast

from opendbc.car.car_helpers import interfaces
from opendbc.car.structs import car
from opendbc.car.toyota.values import CAR
from openpilot.cereal import custom, log
from openpilot.common.constants import CV
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.top.selfdrive.controls.lib.speed_limit import DASH_RATIO_MAX, DASH_RATIO_MIN_SPEED, DASH_RATIO_RC
from openpilot.top.selfdrive.controls.lib.speed_limit.common import Mode, Policy
from openpilot.selfdrive.selfdrived.events import Events
from openpilot.top.selfdrive.controls.lib.speed_limit.helpers import DashRatio
from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_assist import SpeedLimitAssist, SpeedLimitAssistState

PRIUS_V_DASH = 1.09
KPH = CV.KPH_TO_MS


def drive(limits, v0: float, duration: float, dash: float):
  """the planner on a road with limits [(from m, km/h), ...], the set speed at the max SLA needs, nobody ahead, from v0 (km/h
  on the dash): [(m, km/h on the dash, m/s^2), ...]. The car does what it's asked 0.2 s later, over 0.35 s"""
  CP = interfaces[CAR.TOYOTA_PRIUS_V].get_non_essential_params(CAR.TOYOTA_PRIUS_V)
  CP.openpilotLongitudinalControl = CP.pcmCruise = True
  x, v, a = 0., v0 / dash * KPH, 0.
  planner = LongitudinalPlanner(CP, init_v=v)
  asked = collections.deque([0.] * 4)
  out = []
  for i in range(round(duration / DT_MDL)):
    if i % 4 == 0:  # 5 Hz
      here = [limit for start, limit in limits if start <= x][-1]
      ahead = next(((start - x, limit) for start, limit in limits if start > x), None)
      map_data = custom.LiveMapDataTOP(speedLimitValid=True, speedLimit=here * KPH, roadKnown=True, roadName="road")
      if ahead is not None:
        map_data.speedLimitAheadValid, map_data.speedLimitAheadDistance, map_data.speedLimitAhead = True, ahead[0], ahead[1] * KPH
    model = log.ModelDataV2()
    model.action.desiredAcceleration = 1.
    model.meta.disengagePredictions.gasPressProbs = [1.] * 6
    model.init('leadsV3', len(ModelConstants.LEAD_T_OFFSETS))
    gps = log.GpsLocationData(hasFix=True, unixTimestampMillis=int(time.time() * 1e3))  # noqa: TID251 - GPS time is Unix time
    planner.update({
      'radarState': log.RadarState(), 'modelV2': model, 'vehicleParameters': log.VehicleParameters(),
      'carState': car.CarState(vEgo=v, vEgoCluster=v * dash, aEgo=a, vCruise=120. / dash, vCruiseCluster=120.),
      'controlsState': log.ControlsState(longControlState='pid'), 'selfdriveState': log.SelfdriveState(personality=1, enabled=True),
      'carControl': car.CarControl(enabled=True, longActive=True, orientationNED=[0., 0., 0.]), 'topControlsState': custom.TopControlsState(),
      'carStateTOP': custom.CarStateTOP(), 'liveMapDataTOP': map_data, 'gpsLocation': gps, 'gpsLocationExternal': log.GpsLocationData()})
    asked.append(float(planner.output_a_target))
    a += (asked.popleft() - a) * DT_MDL / 0.35
    v = float(max(v + a * DT_MDL, 0.))
    x += v * DT_MDL
    out.append((x, v * dash * CV.MS_TO_KPH, a))
  return out


class TestLimitOnTheDash(OpenpilotTestCase):
  def setup_method(self):
    params = Params()
    params.put("SpeedLimitMode", int(Mode.assist), block=True)
    params.put("SpeedLimitPolicy", int(Policy.map_data_priority), block=True)
    params.put("SpeedLimitOffsetType", 0, block=True)
    params.put_bool("IsMetric", True, block=True)

  def test_lower_limit_for_a_camera(self):
    for dash in (1., PRIUS_V_DASH):
      log_ = drive([(0., 70.), (400., 60.), (570., 70.)], 70., 34., dash)
      before = [v for x, v, _ in log_ if 100. < x < 250.]
      assert 68. < min(before) and max(before) < 71., (dash, min(before), max(before))
      zone = [v for x, v, _ in log_ if 400. <= x < 570.]
      assert zone[0] < 62. and max(zone) < 62., (dash, zone[0])  # at the sign, and all through
      assert all(v < 60.5 for x, v, _ in log_ if 425. < x < 570.) and min(zone) > 58., dash
      assert min(a for *_, a in log_) > -0.8, dash  # nor braking hard for it

  def test_starts_by_the_cars_own_speed(self):
    # 70 to 60 on the dash is 64.2 to 55 km/h: 2.55 s at 1 m/s^2, 2.5 s earlier, at 17.8 m/s: 87 m before the sign (99 m by
    # the limits themselves)
    planner = LongitudinalPlanner(interfaces[CAR.TOYOTA_PRIUS_V].get_non_essential_params(CAR.TOYOTA_PRIUS_V))
    gps = log.GpsLocationData(hasFix=True, unixTimestampMillis=int(time.time() * 1e3))  # noqa: TID251 - GPS time is Unix time
    v = 70. * KPH / PRIUS_V_DASH
    for distance, starts in ((93., False), (81., True)):
      map_data = custom.LiveMapDataTOP(speedLimitValid=True, speedLimit=70. * KPH, speedLimitAheadValid=True, speedLimitAhead=60. * KPH,
                                       speedLimitAheadDistance=distance)
      sm = {'carState': car.CarState(vEgo=v, vEgoCluster=v * PRIUS_V_DASH, vCruise=110., vCruiseCluster=120.), 'carControl': car.CarControl(enabled=True),
            'carStateTOP': custom.CarStateTOP(), 'liveMapDataTOP': map_data, 'gpsLocation': gps, 'gpsLocationExternal': gps,
            'modelV2': log.ModelDataV2(), 'controlsState': log.ControlsState(), 'topControlsState': custom.TopControlsState()}
      planner.update_targets(cast(Any, sm), v, 0., 110. * KPH)
      assert (planner.resolver.speed_limit < 65. * KPH) == starts, distance

  def test_adapts_to_the_dash(self):
    # at 57.6 km/h, 62.8 on the dash, to 60 (55): 0.7 m/s over is active, more than 1 m/s adapting, by the dash too
    sla = SpeedLimitAssist(interfaces[CAR.TOYOTA_PRIUS_V].get_non_essential_params(CAR.TOYOTA_PRIUS_V))
    sla.pcm_op_long, sla.state, limit = True, SpeedLimitAssistState.active, 60. * KPH

    def update(v, distance=0.):
      sla.update(True, False, v, 0., 120. * KPH, limit, limit, True, distance, Events(), dash_ratio=PRIUS_V_DASH)
      return sla.state
    sla.speed_limit_prev = limit
    sla.v_cruise_cluster_conv = sla.prev_v_cruise_cluster_conv = 120
    v_limit = limit / PRIUS_V_DASH
    assert update(v_limit + 0.7) == SpeedLimitAssistState.active and abs(sla.output_v_target - v_limit) < 1e-6
    assert update(v_limit + 1.2, 40.) == SpeedLimitAssistState.adapting
    assert sla.output_a_request is not None and abs(sla.output_a_request - (v_limit ** 2 - (v_limit + 1.2) ** 2) / 80.) < 1e-6

  def test_dash_ratio(self):
    ratio = DashRatio()
    assert ratio.update(0., 0., DT_MDL) == 1. and ratio.update(DASH_RATIO_MIN_SPEED - 1., 20., DT_MDL) == 1.  # not known yet
    assert abs(ratio.update(20., 20. * PRIUS_V_DASH, DT_MDL) - PRIUS_V_DASH) < 1e-6  # at once
    for _ in range(int(DASH_RATIO_RC / DT_MDL)):
      ratio.update(20., 20. * PRIUS_V_DASH, DT_MDL)
    for _ in range(20):  # the dash's steps don't move it much, once it's known
      ratio.update(20., 20. * PRIUS_V_DASH + 0.28, DT_MDL)
    assert abs(ratio.ratio - PRIUS_V_DASH) < 0.007
    # one off at the start (whole km/h at 30 km/h) is one of them, not where it starts from
    ratio = DashRatio()
    ratio.update(8.3, 8.3 * PRIUS_V_DASH + 0.28, DT_MDL)
    for _ in range(int(1. / DT_MDL)):
      ratio.update(20., 20. * PRIUS_V_DASH, DT_MDL)
    assert abs(ratio.ratio - PRIUS_V_DASH) < 0.002
    known = ratio.ratio
    for v, cluster in ((0., 0.), (3., 5.), (20., 0.), (20., math.nan), (math.inf, 20.)):  # stopped, or a dash speed that isn't one
      assert ratio.update(v, cluster, DT_MDL) == known, (v, cluster)
    for _ in range(2000):
      ratio.update(20., 40., DT_MDL)
    assert abs(ratio.ratio - DASH_RATIO_MAX) < 1e-3
    for _ in range(2000):
      ratio.update(20., 18., DT_MDL)  # a dash under the car's speed: never over the limit by either
    assert abs(ratio.ratio - 1.) < 1e-3
