from typing import Any
from unittest import mock

import numpy as np

import openpilot.cereal.messaging as messaging
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib import longitudinal_planner
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.top.selfdrive.controls.lib.sng_lead import SETTLE_D_MAX, SETTLE_FRAMES


def make_sm(v_ego: float, standstill: bool, experimental_mode: bool, lead_d: float = 3.0, lead: bool = True,
            lead_v: float = 0.0, path: float | None = None, model_lead: tuple[float, float] | None = None):
  """lead_v: the lead's own speed; path: how far the model's path goes (at a standstill 1 m: a red light);
  model_lead: the model's own lead (prob, x)"""
  msgs = {s: messaging.new_message(s) for s in ('radarState', 'carState', 'carControl', 'controlsState', 'selfdriveState',
                                                 'vehicleParameters', 'modelV2', 'carStateTOP', 'liveMapDataTOP', 'gpsLocation')}
  lead_one = msgs['radarState'].radarState.leadOne
  lead_one.present = lead
  if lead:
    lead_one.dRel = lead_d
    lead_one.vRel = lead_v - v_ego
    lead_one.vLead = lead_v
    lead_one.modelProb = 1.0
  t_idxs = np.array(ModelConstants.T_IDXS)
  xs = max(v_ego, 0.1) * t_idxs if path is None else path * t_idxs / t_idxs[-1]
  msgs['modelV2'].modelV2.position.x = [float(x) for x in xs]
  msgs['modelV2'].modelV2.position.t = [float(t) for t in ModelConstants.T_IDXS]
  msgs['modelV2'].modelV2.meta.disengagePredictions.gasPressProbs = [1.0] * 6
  if model_lead is not None:
    lead_v3 = msgs['modelV2'].modelV2.init('leadsV3', 1)[0]
    lead_v3.prob = model_lead[0]
    lead_v3.x = [model_lead[1]] * 6
  msgs['carState'].carState.vEgo = v_ego
  msgs['carState'].carState.standstill = standstill
  msgs['carState'].carState.vCruise = 50.
  msgs['controlsState'].controlsState.longControlState = LongCtrlState.pid
  msgs['selfdriveState'].selfdriveState.experimentalMode = experimental_mode
  msgs['selfdriveState'].selfdriveState.enabled = True
  return {s: getattr(m, s) for s, m in msgs.items()}


class BlockingParams(Params):
  """the planner writes ExperimentalMode/SngExperimental without blocking (plannerd shouldn't wait on the disk); read
  back right after, a write may not have landed yet (CI, loaded: a 0.2 s wait wasn't always enough), so the tests'
  planner writes blocking"""
  def put_bool(self, key, val, block=False):
    super().put_bool(key, val, block=True)


class TestSngE2E(OpenpilotTestCase):
  def _drive_stop_and_go(self, planner: LongitudinalPlanner, experimental_param: bool = False) -> list[bool]:
    """approach a stopped lead, stand still behind it, drive off; the planner's sng experimental mode at each phase end"""
    return [planner_state for planner_state, _ in self._drive_stop_and_go_with_param(planner, experimental_param)]

  def _drive_stop_and_go_with_param(self, planner: LongitudinalPlanner, experimental_param: bool = False) -> list[tuple[bool, bool]]:
    """as _drive_stop_and_go, with the ExperimentalMode param at each phase end (selfdrived's view: read back)"""
    params = Params()
    states = []
    for v_ego, standstill in ((5.0, False), (0.0, True), (2.0, False)):
      for _ in range(2 * planner.STANDSTILL_TRANSIT_FRAMES):
        planner.update(make_sm(v_ego, standstill, params.get_bool("ExperimentalMode")))
      states.append((planner.sng_experimental, params.get_bool("ExperimentalMode")))
    return states

  def _planner(self, experimental_mode: bool) -> LongitudinalPlanner:
    from opendbc.car.toyota.interface import CarInterface
    from opendbc.car.toyota.values import CAR
    params = Params()
    params.put_bool("sng_e2e", True, block=True)
    params.put_bool("ExperimentalMode", experimental_mode, block=True)
    with mock.patch.object(longitudinal_planner, "Params", BlockingParams):  # its writes at the start too
      return LongitudinalPlanner(CarInterface.get_non_essential_params(CAR.TOYOTA_PRIUS_V))

  def test_temporary_experimental_mode_from_chill(self):
    # TOP drives in chill by default: sng_e2e plans in experimental mode at a standstill and goes back after
    assert self._drive_stop_and_go(self._planner(False)) == [False, True, False]

  def test_experimental_mode_shows_from_chill(self):
    # TOP: sng_e2e turns ExperimentalMode on at the standstill and back off when it leaves, as in TOP01130: it shows,
    # and selfdrived takes it as experimental mode (12/12 kept it in the planner: nothing else saw it)
    states = self._drive_stop_and_go_with_param(self._planner(False))
    assert states == [(False, False), (True, True), (False, False)]
    assert not Params().get_bool("SngExperimental")

  def test_on_from_before_is_off_after_the_standstill(self):
    # ExperimentalMode already on (00000019--86382eabe2: on from the start of the drive): the drive after the standstill
    # is in ACC, as in TOP01130. 12/12 left it on, and the whole drive was in experimental mode
    states = self._drive_stop_and_go_with_param(self._planner(True), True)
    assert [param for _, param in states] == [True, True, False]
    assert not Params().get_bool("SngExperimental")

  def test_left_on_goes_back_off(self):
    # one sng_e2e left on (plannerd restarted, or the power went with it on) is off again when the planner starts;
    # one not marked as sng's stays until sng_e2e's next standstill ends
    params = Params()
    for marked in (True, False):
      params.put_bool("SngExperimental", marked, block=True)
      self._planner(True)
      assert params.get_bool("ExperimentalMode") == (not marked) and not params.get_bool("SngExperimental")

  def stand(self, planner: LongitudinalPlanner, **kwargs) -> None:
    for _ in range(2 * planner.STANDSTILL_TRANSIT_FRAMES):
      planner.update(make_sm(0.0, True, Params().get_bool("ExperimentalMode"), **kwargs))

  def test_scooter_ahead_of_the_lead_keeps_it(self):
    # standing behind a lead, a scooter rides past up to the waiting box (8-12 m, 15 km/h): until 12/17 a lead
    # driving off, back to ACC, which drove up behind it at the red light. It jumped from the lead (3 m): not the lead
    planner = self._planner(False)
    self.stand(planner)
    assert planner.sng_experimental
    for d in (8., 10., 12.):
      self.stand(planner, lead_d=d, lead_v=15. / 3.6)
      assert planner.sng_experimental and Params().get_bool("ExperimentalMode"), d
    # nor anything after it this standstill (another jump, to 6 m driving off): the model decides; driving off ends it
    self.stand(planner, lead_d=6., lead_v=10. / 3.6)
    assert planner.sng_experimental
    for _ in range(2 * planner.STANDSTILL_TRANSIT_FRAMES):
      planner.update(make_sm(2.0, False, True, lead_d=8., lead_v=3.))
    assert not planner.sng_experimental and not Params().get_bool("ExperimentalMode")

  def test_lead_crawling_off_goes_back_to_acc(self):
    # 00000023--26/--27/--30: the lead we stopped behind (3 m) crawling off at 4 km/h; the model held the car until the
    # driver pressed the gas with the lead 9-10 m ahead. Followed without a jump, it's the lead: ACC from 5 m
    planner = self._planner(False)
    self.stand(planner)
    assert planner.sng_experimental
    v = 4. / 3.6
    d = 3.
    off_at = None
    for _ in range(80):
      d += v * 0.05
      planner.update(make_sm(0.0, True, True, lead_d=d, lead_v=v))
      if not planner.sng_experimental:
        off_at = d
        break
    assert off_at is not None and 5. < off_at < 5.5, off_at
    assert not Params().get_bool("ExperimentalMode") and not planner.experimental_mode_active_by_standstill
    # stays off at the rest of the standstill, and the next standstill starts over
    for _ in range(2 * planner.STANDSTILL_TRANSIT_FRAMES):
      planner.update(make_sm(0.0, True, False, lead_d=6., lead_v=v))
    assert not planner.sng_experimental

  def test_lead_lost_then_driving_off_keeps_it(self):
    # the lead lost (a frame without one) and one driving off after: not followed since the standstill, the model decides
    planner = self._planner(False)
    self.stand(planner)
    planner.update(make_sm(0.0, True, True, lead=False))
    d = 3.
    for _ in range(80):
      d += 0.1
      planner.update(make_sm(0.0, True, True, lead_d=d, lead_v=2.))
    assert planner.sng_experimental

  def test_red_light_kept_until_green(self):
    # first at a red light (no lead, the model's path 1 m): a scooter riding into the path (until 12/17 the red light
    # was put out, and ACC drove up behind it) keeps it; the path going long with nothing ahead (a green light) for
    # GREEN_EXIT_FRAMES is ACC's: standing still the model's accel stays under should_stop's 0.1 (00000042--27)
    planner = self._planner(False)
    self.stand(planner, lead=False)
    assert planner.sng_experimental and planner.experimental_mode_active_by_traffic_light
    self.stand(planner, lead_d=7., lead_v=15. / 3.6, path=20.)
    assert planner.sng_experimental
    for _ in range(longitudinal_planner.GREEN_EXIT_FRAMES - 1):
      planner.update(make_sm(0.0, True, True, lead=False, path=60.))
    assert planner.sng_experimental
    planner.update(make_sm(0.0, True, True, lead=False, path=60.))
    assert not planner.sng_experimental and not Params().get_bool("ExperimentalMode")
    assert not planner.experimental_mode_active_by_traffic_light
    # the rest of the standstill stays in ACC, and the car driving off ends it as usual
    self.stand(planner, lead=False)
    assert not planner.sng_experimental
    for _ in range(2 * planner.STANDSTILL_TRANSIT_FRAMES):
      planner.update(make_sm(2.0, False, False, lead=False))
    assert not planner.sng_experimental and not Params().get_bool("ExperimentalMode")

  def test_green_with_something_near_keeps_it(self):
    # a long path with a lead within GREEN_EXIT_LEAD_MIN_D, the model's (one the radar doesn't see) or the radar's, or a
    # path short of the green's: the model decides
    near = longitudinal_planner.GREEN_EXIT_LEAD_MIN_D - 3.
    cases: tuple[dict[str, Any], ...] = ({'lead': False, 'path': 60., 'model_lead': (0.9, near)}, {'lead_d': near, 'path': 60.},
                                         {'lead': False, 'path': 30.})
    for kw in cases:
      planner = self._planner(False)
      self.stand(planner, lead=False)
      for _ in range(4 * longitudinal_planner.GREEN_EXIT_FRAMES):
        planner.update(make_sm(0.0, True, True, **kw))
      assert planner.sng_experimental, kw

  def test_green_with_a_lead_far_ahead(self):
    # 00000046--34: stopped 21-24 m behind a car (the model's lead 0.8, the radar's at 21-23 m); at the green the path
    # went 47-52 m and the model held until the driver pressed the gas 4.1 s later. A lead past GREEN_EXIT_LEAD_MIN_D is
    # ACC's to follow; an unsure one of the model's anywhere doesn't count either (00000042--27: 0.3-0.4 at 34-36 m)
    far = longitudinal_planner.GREEN_EXIT_LEAD_MIN_D + 7.
    cases: tuple[dict[str, Any], ...] = ({'lead_d': far, 'path': 50., 'model_lead': (0.8, far + 1.)},
                                         {'lead': False, 'path': 50., 'model_lead': (0.4, 8.)})
    for kw in cases:
      planner = self._planner(False)
      self.stand(planner, lead=False)
      for _ in range(longitudinal_planner.GREEN_EXIT_FRAMES + 1):
        planner.update(make_sm(0.0, True, True, **kw))
      assert not planner.sng_experimental, kw

  def test_lead_stopping_in_front_then_driving_off(self):
    # 00000042--28/--29: at a red light with no lead, a scooter stopped 3.5 m ahead during the red and crawled off at
    # the green; the model held until the driver pressed the gas. Standing there SETTLE_FRAMES it's followed. Riding
    # off on the red (the model's path short: on to the waiting box) it isn't ACC's; once the path is past the red
    # light's for ADOPTED_GREEN_FRAMES (the green) it is
    planner = self._planner(False)
    self.stand(planner, lead=False)
    assert planner.experimental_mode_active_by_traffic_light and planner.red_seen
    for _ in range(SETTLE_FRAMES):
      planner.update(make_sm(0.0, True, True, lead_d=3.5, path=3.))
    assert planner.sng_lead.d0 == 3.5 and planner.sng_lead.adopted
    v, d = 4. / 3.6, 3.5
    for _ in range(40):  # 2.2 m on, at 4 km/h, the path still the red light's
      d += v * 0.05
      planner.update(make_sm(0.0, True, True, lead_d=d, lead_v=v, path=3.))
    assert planner.sng_experimental
    off_after = None
    for i in range(20):  # the green: the path past the red light's, short of the lead-free 35 m
      d += v * 0.05
      planner.update(make_sm(0.0, True, True, lead_d=d, lead_v=v, path=30.))
      if not planner.sng_experimental:
        off_after = i + 1
        break
    assert off_after == longitudinal_planner.ADOPTED_GREEN_FRAMES, off_after
    assert not Params().get_bool("ExperimentalMode")

  def test_adopted_lead_needs_a_red_light_first(self):
    # no red light read this standstill (the model's path past the lead the whole time), a scooter squeezes in front of
    # the lead and stands there: followed, but its driving off, even with the path long after, isn't a red light gone
    # green: the model decides
    planner = self._planner(False)
    self.stand(planner, path=4.)
    assert planner.experimental_mode_active_by_standstill and not planner.red_seen
    for _ in range(SETTLE_FRAMES + 1):
      planner.update(make_sm(0.0, True, True, lead_d=1.5, path=4.))
    assert planner.sng_lead.adopted and not planner.red_seen
    d = 1.5
    for _ in range(80):
      d += 1.5 * 0.05
      planner.update(make_sm(0.0, True, True, lead_d=d, lead_v=1.5, path=30.))
    assert planner.sng_experimental

  def test_lead_riding_past_or_standing_far_keeps_it(self):
    # a scooter riding up to the waiting box (never standing still), or one standing past SETTLE_D_MAX (a queue past
    # the intersection may move on our red): not followed, the model decides
    planner = self._planner(False)
    self.stand(planner, lead=False)
    d = 4.
    for _ in range(3 * SETTLE_FRAMES):
      d += 15. / 3.6 * 0.05
      planner.update(make_sm(0.0, True, True, lead_d=min(d, 9.), lead_v=15. / 3.6, path=3.))
    assert planner.sng_experimental and planner.sng_lead.d0 is None
    far = SETTLE_D_MAX + 2.
    for _ in range(2 * SETTLE_FRAMES):
      planner.update(make_sm(0.0, True, True, lead_d=far, path=3.))
    for _ in range(40):
      far += 2. * 0.05
      planner.update(make_sm(0.0, True, True, lead_d=far, lead_v=2., path=3.))
    assert planner.sng_experimental and planner.sng_lead.d0 is None

  def test_plans_in_experimental_mode(self):
    # the model's accel (with upstream's boost) is a candidate only in experimental mode: also while sng_e2e's is on
    planner = self._planner(False)
    for sng_experimental in (False, True):
      planner.sng_experimental = sng_experimental
      with mock.patch.object(planner.accel_boost, "update", wraps=planner.accel_boost.update) as boost:
        planner.update(make_sm(5.0, False, False, lead_d=50.))
      assert boost.called == sng_experimental
