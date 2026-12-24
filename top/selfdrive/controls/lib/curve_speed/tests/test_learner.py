"""TOP: learned turn speeds (CurveSpeedLearner): when it learns, the driver's feedback, what it gives V-TSC and M-TSC"""
import math
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.controls.lib.curve_speed import learner as L
from openpilot.top.selfdrive.controls.lib.curve_speed.learned import CURVATURES, PRIOR, PRIOR_WEIGHT, LearnedCurve, bucket_index
from openpilot.top.selfdrive.controls.lib.smart_cruise_control import map_controller

K = CURVATURES[bucket_index(0.01)]  # a bucket's curvature: what it learns there is what it gives there


class FakeParams:
  def __init__(self, enabled: bool = True, learned=None):
    self.values: dict[str, Any] = {L.PARAM_ENABLED: enabled}
    if learned is not None:
      self.values[L.PARAM_LEARNED] = learned
    self.puts: list[Any] = []

  def get(self, key, *a, **kw):
    return self.values.get(key)

  def get_bool(self, key, *a, **kw):
    return bool(self.values.get(key))

  def put(self, key, value, *a, **kw):
    self.values[key] = value
    self.puts.append(value)


class FakeSM(dict):
  alive: dict
  valid: dict
  logMonoTime: dict


class Drive:
  """plannerd's SubMaster, frame by frame (DT_MDL)"""
  def __init__(self):
    self.t = 100.
    self.v, self.k = 15., 0.
    self.long_active, self.gas, self.brake, self.blinker, self.lead, self.lead2 = False, False, False, False, False, False
    self.alive = dict.fromkeys(('carState', 'carControl', 'controlsState', 'radarState'), True)

  def sm(self) -> Any:
    sm = FakeSM({
      'carState': SimpleNamespace(vEgo=self.v, gasPressed=self.gas, brakePressed=self.brake, leftBlinker=self.blinker, rightBlinker=False),
      'carControl': SimpleNamespace(longActive=self.long_active),
      'controlsState': SimpleNamespace(curvature=self.k),
      'radarState': SimpleNamespace(leadOne=SimpleNamespace(present=self.lead), leadTwo=SimpleNamespace(present=self.lead2)),
    })
    sm.alive, sm.valid, sm.logMonoTime = self.alive, dict.fromkeys(self.alive, True), {'modelV2': int(self.t * 1e9)}
    return sm


class TestCurveSpeedLearner(OpenpilotTestCase):
  def setup_method(self):
    self._new()

  def _new(self):
    """a new learner and drive (OpenpilotTestCase moves setup_method away: it isn't there to call again)"""
    self.params: Any = FakeParams()
    self.learner = L.CurveSpeedLearner(self.params)
    self.drive = Drive()

  def _run(self, seconds: float, controlling: bool = False, **kw):
    for key, value in kw.items():
      setattr(self.drive, key, value)
    for _ in range(round(seconds / 0.05)):
      self.drive.t += 0.05
      self.learner.update(self.drive.sm(), controlling)

  def _curve(self, lat_accel: float, v: float = 15.) -> dict[str, Any]:
    return {"v": v, "k": lat_accel / v ** 2}

  def test_off_is_before(self):
    self.params.values[L.PARAM_ENABLED] = False
    self.learner = L.CurveSpeedLearner(self.params)
    self._run(30., **self._curve(2.6))
    assert self.learner.curve.revision == 0 and self.learner.comfort(K) == PRIOR
    self.params.values[L.PARAM_ENABLED] = True  # read every PARAMS_UPDATE_PERIOD
    self._run(1.)
    assert self.learner.enabled
    self.learner.curve.observe(K, 2.8)
    assert self.learner.comfort(K) > PRIOR

  def test_learns_the_drivers_curves(self):
    # the driver controls the speed (openpilot not): after the settling, a sample a second in the curve (not 20: they're
    # the same curve), 1/(1 + PRIOR_WEIGHT) of the way from the prior for the first
    lat = 2.6
    self._run(L.LEAD_CLEAR_S + L.TRAINING_SETTLE_S - 0.1, **self._curve(lat, v=math.sqrt(lat / K)))
    assert self.learner.curve.revision == 0
    self._run(0.2)
    assert self.learner.curve.revision == 1
    self._run(9.9)
    assert 9 <= self.learner.curve.revision <= 11
    assert PRIOR < self.learner.comfort(K) <= PRIOR + (lat - PRIOR) * 11 / (11 + PRIOR_WEIGHT)
    # ALKA alone, the gas pressed: the driver's speed too
    before = self.learner.curve.revision
    self._run(5., long_active=True, gas=True)
    assert 4 <= self.learner.curve.revision - before <= 6

  def test_not_learned(self):
    curve = self._curve(2.6)
    cases: tuple[tuple[str, dict[str, Any]], ...] = (
      ("openpilot's speed", {"long_active": True}), ("a car ahead", {"lead": True}), ("a blinker", {"blinker": True}),
      ("slow", {"v": 4.5, "k": 1.5 / 4.5 ** 2}), ("no curve", {"k": 1.0 / 225}), ("a second car ahead", {"lead2": True}),
      ("a junction's turn, sharper than the learned ones", {"v": 8., "k": 0.025}),
      ("a curvature measured wrong (5 m/s^2)", {"v": 20., "k": 5. / 400}))
    for name, kw in cases:
      self._new()
      self._run(10., **{**curve, **kw})
      assert self.learner.curve.revision == 0, name

  def test_waits_after_a_car_ahead_and_turn_control(self):
    curve = self._curve(2.6)
    self._run(5., lead=True, **curve)
    self._run(L.LEAD_CLEAR_S + L.TRAINING_SETTLE_S - 0.2, lead=False)
    assert self.learner.curve.revision == 0
    self._run(1.)
    assert self.learner.curve.revision > 0
    # V-TSC/M-TSC slowed the car down: that speed was theirs, not learned for TRAINING_QUIET_S after
    self._new()
    self._run(3., controlling=True, long_active=True, **curve)
    self._run(0.5, controlling=False)  # it let go (the curve's end), then the driver drives
    self._run(L.TRAINING_QUIET_S - 0.7, long_active=False)
    assert self.learner.curve.revision == 0
    self._run(L.TRAINING_SETTLE_S + 0.5)
    assert self.learner.curve.revision > 0

  def test_gas_while_turn_control_slows_down(self):
    # wants faster: the most of the next OVERRIDE_WATCH_S, here 2.5 in the curve
    self._run(2., controlling=True, long_active=True, **self._curve(2.0, v=math.sqrt(2.0 / K)))
    self._run(0.1, controlling=False, gas=True)
    self._run(3., gas=False, **self._curve(2.5, v=math.sqrt(2.5 / K)))
    assert self.learner.curve.revision == 0  # still watching
    self._run(L.OVERRIDE_WATCH_S, **self._curve(0.5))
    assert self.learner.curve.revision == 1 and self.learner.comfort(K) > PRIOR

  def test_gas_not_faster_no_feedback(self):
    # TOP: the gas pressed and the curve not taken faster than what was learned (keeping the speed, a gentle part): no
    # step up. Each press was NUDGE over what was learned, whatever the car did: a ratchet
    for lat in (0.5, 1.9, 2.0):
      self._new()
      self._run(2., controlling=True, long_active=True, **self._curve(2.0, v=math.sqrt(2.0 / K)))
      self._run(0.1, controlling=False, gas=True, **self._curve(lat, v=math.sqrt(lat / K)))
      self._run(0.5, gas=False, **self._curve(0.5))
      assert self.learner.curve.revision == 0, lat
    # taken faster: that
    self._new()
    self._run(2., controlling=True, long_active=True, **self._curve(2.0, v=math.sqrt(2.0 / K)))
    self._run(0.1, controlling=False, gas=True, **self._curve(2.3, v=math.sqrt(2.3 / K)))
    self._run(0.5, gas=False, **self._curve(0.5))
    assert self.learner.curve.revision == 1 and abs(self.learner.curve._buckets[bucket_index(K)].average - 2.3) < 1e-9

  def test_brake_or_disengage_in_the_curve(self):
    for kw in ({"brake": True, "long_active": False}, {"long_active": False}):
      self._new()
      self._run(2., controlling=True, long_active=True, **self._curve(2.0, v=math.sqrt(2.0 / K)))
      self._run(0.05, controlling=False, **kw)
      assert self.learner.curve.revision == 1, kw
      assert self.learner.curve._buckets[bucket_index(K)].average == PRIOR - L.NUDGE, kw
      self._run(1., **kw)
      assert self.learner.curve.revision == 1, kw  # once
    # not out of a curve
    self._new()
    self._run(2., controlling=True, long_active=True, **self._curve(0.5))
    self._run(0.05, controlling=False, brake=True)
    assert self.learner.curve.revision == 0

  def test_feedback_from_sample_frames_only(self):
    # the gas and brake feedback took any frame: a spike (2.6-4 m/s^2 and more) a whole nudge, a junction's turn into the
    # sharpest bucket. Now from frames a sample could be from: none of these nudges
    slow = self._curve(2.0, v=math.sqrt(2.0 / K))
    cases: tuple[tuple[str, dict[str, Any]], ...] = (
      ("a junction's turn", {"v": 7., "k": 0.04}), ("a spike", {"v": 20., "k": 5. / 400}), ("a second car", {"lead2": True}),
      ("a spike under MAX_SAMPLE_ACCEL", {"v": 20., "k": 3.9 / 400}), ("past MAX_COMFORT", {"v": 20., "k": 2.7 / 400}),
      ("a car ahead", {"lead": True}), ("a blinker", {"blinker": True}))
    for name, kw in cases:
      for pedal in ({"brake": True, "long_active": False}, {"long_active": False}):
        self._new()
        self._run(2., controlling=True, long_active=True, **slow)
        self._run(0.05, controlling=False, **{**kw, **pedal})
        self._run(L.OVERRIDE_WATCH_S + 1., **self._curve(0.5))  # out of the curve (2.6-4 m/s^2 driven on is a sample)
        assert self.learner.curve.revision == 0, (name, pedal)
      # the gas: the most of the next seconds, of the frames a sample could be from
      self._new()
      self._run(2., controlling=True, long_active=True, **slow)
      self._run(0.1, controlling=False, gas=True, **kw)
      self._run(3., gas=False)
      self._run(L.OVERRIDE_WATCH_S, **self._curve(0.5), lead=False, lead2=False, blinker=False)
      assert self.learner.curve.revision == 0, name
    # a spike in the middle of a gas feedback isn't its most
    self._new()
    self._run(2., controlling=True, long_active=True, **slow)
    self._run(0.1, controlling=False, gas=True, **self._curve(2.4, v=math.sqrt(2.4 / K)))
    self._run(0.05, gas=False, v=20., k=5. / 400)
    self._run(0.05, v=20., k=3.9 / 400)  # 2.6-4 m/s^2: not taken as 2.6 either
    self._run(1., **self._curve(2.4, v=math.sqrt(2.4 / K)))
    self._run(L.OVERRIDE_WATCH_S, **self._curve(0.5))
    assert self.learner.curve.revision == 1 and abs(self.learner.curve._buckets[bucket_index(K)].average - 2.4) < 1e-9

  def test_fades_with_the_distance_driven(self):
    # what was learned fades with the km driven with it on (learned.HALF_LIFE_KM), counted from vEgo, saved every SAVE_KM
    self._run(100., v=30., k=0.)
    assert abs(self.learner.curve.driven_km - 3.) < 0.01 and not self.learner.curve.dirty
    self._run(300.)
    assert abs(self.learner.curve.driven_km - 12.) < 0.01
    saved, valid = LearnedCurve.load(self.params.values[L.PARAM_LEARNED])
    assert valid and saved.driven_km >= 10.
    self.drive.alive['controlsState'] = False  # nothing counted while it can't learn
    self._run(10.)
    assert abs(self.learner.curve.driven_km - 12.) < 0.01
    self.drive.alive['controlsState'] = True
    self._run(0.05)
    self.drive.t += 60.  # nor over a gap in the frames (the speed then isn't known)
    self._run(0.05)
    assert abs(self.learner.curve.driven_km - 12.) < 0.01
    self.params.values[L.PARAM_ENABLED] = False  # nor while it's off (read every PARAMS_UPDATE_PERIOD)
    self.drive.alive['controlsState'] = True
    self._run(5.)
    off_at = self.learner.curve.driven_km
    self._run(10.)
    assert self.learner.curve.driven_km == off_at

  def test_sample_bias(self):
    # samples from IN_CURVE_ACCEL up only: a driver at 1.5 +- 0.4 m/s^2 learned as 1.70 (learner.py's numbers), still
    # slower than before; at 2.0 +- 0.4 as 2.04
    from statistics import NormalDist
    for mean, learned_as in ((1.5, 1.70), (2.0, 2.04)):
      self._new()
      lats = [NormalDist(mean, 0.4).inv_cdf((n + 0.5) / 300) for n in range(300)]
      for lat in lats:
        self._run(1., **self._curve(max(lat, 0.05), v=math.sqrt(max(lat, 0.05) / K)))
      bucket = self.learner.curve._buckets[bucket_index(K)]
      taken = [lat for lat in lats if lat >= L.IN_CURVE_ACCEL]
      assert abs(bucket.average - sum(taken) / len(taken)) < 0.02 and abs(bucket.average - learned_as) < 0.02, (mean, bucket.average)
    assert self.learner.comfort(K) > PRIOR  # 2.04, a little faster than before
    self._new()
    for lat in [NormalDist(1.5, 0.4).inv_cdf((n + 0.5) / 300) for n in range(300)]:
      self._run(1., **self._curve(max(lat, 0.05), v=math.sqrt(max(lat, 0.05) / K)))
    assert self.learner.comfort(K) < PRIOR

  def test_saved(self):
    # every PERSIST_S while it learned something since
    self._run(L.PERSIST_S + 3., **self._curve(2.6))
    assert len(self.params.puts) == 1
    saved, valid = LearnedCurve.load(self.params.values[L.PARAM_LEARNED])
    assert valid and saved.progress > 0
    self._run(L.PERSIST_S, **self._curve(0.5))  # what it learned after that save
    assert len(self.params.puts) == 2
    self._run(2 * L.PERSIST_S)  # nothing new: not saved again
    assert len(self.params.puts) == 2
    self._run(5., **self._curve(2.6))
    self.params.values[L.PARAM_ENABLED] = False  # turned off: saved then (read every PARAMS_UPDATE_PERIOD), kept
    self._run(4.)
    assert len(self.params.puts) == 3 and LearnedCurve.load(self.params.values[L.PARAM_LEARNED])[0].revision == 0
    assert not self.learner.curve.dirty

  def test_save_fails(self):
    # the disk: logged, plannerd goes on, tried again at the next save
    with mock.patch.object(self.params, "put", side_effect=OSError("full")), mock.patch.object(L, "cloudlog") as log:
      self._run(L.PERSIST_S + 3., **self._curve(2.6))
    assert log.exception.call_count == 1 and self.learner.curve.dirty and self.params.puts == []
    self._run(L.PERSIST_S, **self._curve(0.5))  # out of the curve: nothing learned after the save
    assert len(self.params.puts) == 1 and not self.learner.curve.dirty

  def test_loaded(self):
    curve = LearnedCurve()
    for _ in range(500):
      curve.observe(K, 2.6)
    learner = L.CurveSpeedLearner(cast(Any, FakeParams(learned=curve.document())))
    assert abs(learner.comfort(K) - curve.comfort(K)) < 1e-12 and learner.learning
    off = L.CurveSpeedLearner(cast(Any, FakeParams(enabled=False, learned=curve.document())))
    assert off.comfort(K) == PRIOR and curve.comfort(K) > PRIOR  # off: as before, what it learned kept
    progress = L.learned_progress(curve.document())
    assert progress is not None and abs(progress - curve.progress) < 1e-12
    assert L.learned_progress(None) == 0. and L.learned_progress({"version": 9}) is None

  def test_saved_document_not_one(self):
    # not learned from nor saved over (it could be fixed by hand): reset from the settings
    self.params = cast(Any, FakeParams(learned={"version": 1, "buckets": {"x": 1}}))
    self.learner = L.CurveSpeedLearner(self.params)
    self._run(L.PERSIST_S + 1., **self._curve(2.6))
    assert not self.learner.learning and self.learner.comfort(K) == PRIOR and self.params.puts == []
    self.learner.curve.observe(K, 2.6)
    self.learner.save()
    assert self.params.puts == []
    with mock.patch.object(self.params, "get", side_effect=RuntimeError):
      assert not L.CurveSpeedLearner(self.params).valid

  def test_gaps_and_missing_inputs(self):
    curve = self._curve(2.6)
    self._run(L.TRAINING_SETTLE_S - 0.5, **curve)
    self.drive.t += 5.  # a gap: the settling starts again
    self._run(L.TRAINING_SETTLE_S - 0.5)
    assert self.learner.curve.revision == 0
    self.drive.alive['controlsState'] = False
    self._run(5.)
    assert self.learner.curve.revision == 0
    self.drive.alive['controlsState'] = True
    for k in (math.nan, 0.5):  # not a number, a 2 m radius
      self._new()
      self._run(5., v=15., k=k)
      assert self.learner.curve.revision == 0, k

  def test_maneuver_tests_dict(self):
    self.learner.update({'carState': None}, False)
    assert self.learner.curve.revision == 0


class TestTurnControlSpeeds(OpenpilotTestCase):
  def test_map_speed_from_mapd(self):
    # mapd's speed is at MAPD_CURVE_LAT_A: the same at 2.0, sqrt(comfort / 2.0) times it at another
    assert map_controller.learned_speed(15., lambda k: PRIOR) == 15.
    assert abs(map_controller.learned_speed(15., lambda k: 2.42) - 15. * math.sqrt(1.21)) < 1e-9
    seen = []
    map_controller.learned_speed(10., lambda k: seen.append(k) or 2.)
    assert abs(seen[0] - 2.0 / 100.) < 1e-12  # the curvature the speed stands for
    assert map_controller.learned_speed(0., lambda k: 3.) == 0.
    assert L.curvature_of(0., 2.) == 0. and L.curvature_of(math.inf, 2.) == 0.

  def test_vision_speed(self):
    from openpilot.top.selfdrive.controls.lib.smart_cruise_control.vision_controller import SmartCruiseControlVision
    assert SmartCruiseControlVision().comfort(0.01) == 2.0  # as before without the learner
    assert SmartCruiseControlVision(lambda k: 2.5).comfort(0.01) == 2.5
