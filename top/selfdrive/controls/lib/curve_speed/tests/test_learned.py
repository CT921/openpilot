"""TOP: the learned curve (StarPilot's LearnedCurve, a 2.0 m/s^2 prior)"""
import itertools
import json
import math

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.controls.lib.curve_speed import learned
from openpilot.top.selfdrive.controls.lib.curve_speed.learned import BOUNDARIES, BUCKET_COUNT, CALIBRATION_SAMPLES, CURVATURES, \
  HALF_LIFE_KM, KEYS, MAX_COMFORT, MIN_COMFORT, PRIOR, PRIOR_WEIGHT, LearnedCurve, bucket_index, monotone_fit

# curvatures every way across the buckets and past them, for what holds between the buckets' centers too
DENSE = tuple(1e-4 * (0.1 / 1e-4) ** (n / 4000) for n in range(4001)) + CURVATURES + BOUNDARIES


def unlearned_at(curve: LearnedCurve, k: float) -> bool:
  """k is an unlearned curvature: sharper than the buckets, or its bucket (bucket_index's) has learned nothing"""
  return k > CURVATURES[-1] or bucket_index(k) not in curve._buckets


def check_shape(curve: LearnedCurve) -> None:
  """what holds for any learned curve: unlearned curvatures at the prior at most, and a sharper curve never faster"""
  speeds = []
  for k in sorted(DENSE):
    a = curve.comfort(k)
    if unlearned_at(curve, k):
      assert a <= PRIOR + 1e-12, (k, a)
    speeds.append(math.sqrt(a / k))
  assert all(b <= a * (1 + 1e-12) for a, b in itertools.pairwise(speeds))


class TestLearnedCurve(OpenpilotTestCase):
  def test_prior_is_before(self):
    # nothing learned: V-TSC's and M-TSC's 2.0 for every curve, as before
    curve = LearnedCurve()
    for k in (0., 1e-5, 0.0005, 0.003, 0.01, 0.02, 0.05, -0.01):
      assert curve.comfort(k) == PRIOR == 2.0, k
    assert curve.progress == 0. and not curve.dirty

  def test_observations_move_their_bucket(self):
    curve = LearnedCurve()
    for _ in range(100):
      curve.observe(0.01, 2.6)
    # confidence 100 / (100 + PRIOR_WEIGHT): halfway from the prior, a little under it pooled with the unlearned sharper
    # buckets (at the prior, weighing FIT_PRIOR_WEIGHT each)
    i = bucket_index(0.01)
    sharper = BUCKET_COUNT - 1 - i
    pooled = ((2.0 + 2.6) / 2 * (100 + learned.FIT_PRIOR_WEIGHT) + 2.0 * sharper * learned.FIT_PRIOR_WEIGHT) / \
             (100 + learned.FIT_PRIOR_WEIGHT + sharper * learned.FIT_PRIOR_WEIGHT)
    # and no faster than the unlearned gentler curvatures next to it (at 2.0 to the halfway point): 2.0 * k / k_boundary
    assert pooled > 2.28 and abs(curve.comfort(CURVATURES[i]) - min(pooled, 2.0 * CURVATURES[i] / BOUNDARIES[i - 1])) < 1e-9
    assert curve.comfort(CURVATURES[i]) > 2.15
    for k in CURVATURES[i + 1:] + CURVATURES[:i] + (0.05,):
      assert curve.comfort(k) == 2.0, k  # the others: as before (StarPilot's took every sharper one to the pooled value)
    check_shape(curve)
    assert curve.dirty and curve.revision == 100

  def test_gentle_curve_doesnt_raise_sharp_ones(self):
    # a radius-1000 m curve taken at 2.6: every sharper curve was taken 6 % faster after 5 s of it, 12 % after 30 s
    curve = LearnedCurve()
    i = bucket_index(0.001)
    for _ in range(2000):
      curve.observe(0.001, 2.6)
    # as fast as the unlearned gentler curvatures next to it at most (at the prior): sqrt(a / k) doesn't rise with k
    assert abs(curve.comfort(CURVATURES[i]) - 2.0 * CURVATURES[i] / BOUNDARIES[i - 1]) < 1e-9
    for j in range(i + 1, BUCKET_COUNT):
      assert curve.comfort(CURVATURES[j]) == 2.0, j
    check_shape(curve)

  def test_unlearned_curvatures_not_faster(self):
    # between a learned bucket's center and an unlearned one's, straight interpolation took the unlearned half up: a
    # bucket learned whole gave its halfway point 4.5 % more speed, all the gentle side learned 7.2 %, and past the
    # sharpest bucket (radius under 50 m, never learned) its 2.6, 13.4 %. Any curvature an unlearned bucket has: the prior
    # at most; one learned: under MAX_COMFORT; never faster where sharper
    def learn(*buckets, value=2.6, times=3000):
      curve = LearnedCurve()
      for i in buckets:
        for _ in range(times):
          curve.observe(CURVATURES[i], value)
      return curve
    cases = [learn(10), learn(*range(12)), learn(BUCKET_COUNT - 1), learn(*range(12, BUCKET_COUNT)), learn(*range(0, BUCKET_COUNT, 2)),
             learn(*range(BUCKET_COUNT)), learn(5, 6, value=1.2), learn(0), learn(10, times=1)]
    mixed = learn(*range(8, 16))
    for _ in range(3000):
      mixed.observe(CURVATURES[12], 1.3)
    for curve in [*cases, mixed]:
      check_shape(curve)
    whole = cases[-4]
    assert whole.comfort(CURVATURES[-1]) > 2.5 and whole.comfort(0.03) == PRIOR  # past the buckets: the prior at most
    assert cases[1].comfort(BOUNDARIES[11] * 1.001) <= PRIOR and cases[1].comfort(CURVATURES[11]) > 2.5

  def test_fit_only_slows(self):
    # a gentle curve taken faster than a sharp one: the gentle one isn't taken faster than that sharp one (pooled down),
    # the sharp one isn't raised, and no bucket is over what it learned or, unlearned, over the prior
    curve = LearnedCurve()
    gentle, sharp = bucket_index(0.002), bucket_index(0.01)
    for _ in range(500):
      curve.observe(0.002, 2.6)
      curve.observe(0.01, 1.6)
    blended = {gentle: 2.0 + (2.6 - 2.0) * 500 / (500 + PRIOR_WEIGHT), sharp: 2.0 + (1.6 - 2.0) * 500 / (500 + PRIOR_WEIGHT)}
    assert abs(curve.comfort(CURVATURES[sharp]) - blended[sharp]) < 1e-9
    assert curve.comfort(CURVATURES[gentle]) < blended[gentle] - 0.3
    for j, k in enumerate(CURVATURES):
      assert curve.comfort(k) <= blended.get(j, PRIOR) + 1e-12, j
    assert monotone_fit([3., 1., 2.], [1, 1, 2]) == (2., 2., 2.)

  def test_sharper_not_faster(self):
    # learned slow on a gentle curve, fast on the next sharper one: its speed sqrt(a / k) isn't over the gentler one's
    curve = LearnedCurve()
    for _ in range(2000):
      curve.observe(CURVATURES[10], 1.2)
      curve.observe(CURVATURES[11], 2.6)
    ks = [CURVATURES[0] * (CURVATURES[-1] / CURVATURES[0]) ** (n / 2000) for n in range(2001)]
    speeds = [math.sqrt(curve.comfort(k) / k) for k in ks]
    assert all(b <= a + 1e-9 for a, b in itertools.pairwise(speeds))
    assert curve.comfort(CURVATURES[11]) < 2.0  # as fast as the gentler curve's at most

  def test_bounds(self):
    assert MAX_COMFORT == 2.6  # a curve 14 % faster than before at most (StarPilot's 3.2: 26 %)
    curve = LearnedCurve()
    for _ in range(5000):
      curve.observe(0.01, 9.)
      curve.observe(0.001, 0.2)
    assert curve.comfort(0.01) <= MAX_COMFORT and curve.comfort(0.001) >= MIN_COMFORT
    # a sample past MAX_COMFORT (a curvature measured wrong: 1000 m/s^2) is MAX_COMFORT: what's saved reads back
    curve.observe(0.01, 1000.)
    assert all(b["average"] <= MAX_COMFORT for b in curve.document()["buckets"].values())
    assert LearnedCurve.load(json.loads(json.dumps(curve.document())))[1]
    for bad in (math.nan, math.inf, -1.):
      with self.assertRaises(ValueError):
        curve.observe(0.01, bad)
    with self.assertRaises(ValueError):
      curve.comfort(math.nan)

  def test_keeps_following(self):
    # the history weighs HISTORY_WEIGHT at most: years of one habit don't hold a new one back forever
    curve = LearnedCurve()
    for _ in range(20000):
      curve.observe(0.01, 1.6)
    for _ in range(3000):
      curve.observe(0.01, 2.6)
    assert curve._buckets[bucket_index(0.01)].average > 2.55

  def test_nudge(self):
    curve = LearnedCurve()
    curve.nudge(0.01, 2.5)
    i = bucket_index(0.01)
    w = learned.NUDGE_WEIGHT
    assert abs(curve.comfort(0.0005) - 2.0) < 1e-9
    value = 2.0 + (2.5 - 2.0) * w / (w + PRIOR_WEIGHT)
    assert 2.01 < curve.comfort(CURVATURES[i]) < value < 2.03  # pooled with the sharper unlearned buckets; 5 s of curves
    curve.nudge(0.01, 99.)  # bounded
    assert curve.comfort(0.01) <= MAX_COMFORT

  def test_fades_with_the_distance(self):
    # a bucket not learned again fades back to the prior with the distance driven: half its weight every HALF_LIFE_KM
    # (the gentler ones learned too: one alone is as fast as the unlearned gentler curvatures next to it at most)
    curve = LearnedCurve()
    i, j = bucket_index(0.01), bucket_index(0.005)
    for _ in range(600):
      for b in range(i + 1):
        curve.observe(CURVATURES[b], 2.6)
    learned_k = curve.comfort(CURVATURES[i])
    assert learned_k > 2.4
    curve.saved_revision = curve.revision
    curve.advance(HALF_LIFE_KM)
    assert abs(curve._weight(curve._buckets[i]) - 300.) < 1e-6 and PRIOR < curve.comfort(CURVATURES[i]) < learned_k
    assert curve.dirty  # the distance is saved (every SAVE_KM)
    for _ in range(300):  # learned again: its weight from what's left, not from what it was
      curve.observe(0.005, 2.6)
    assert abs(curve._weight(curve._buckets[j]) - 600.) < 1e-6
    curve.advance(20 * HALF_LIFE_KM)
    assert not curve._buckets and curve.progress == 0.  # forgotten
    for k in DENSE:
      assert curve.comfort(k) == PRIOR, k
    for bad in (0., -1., math.nan):
      curve.advance(bad)
    assert curve.driven_km == 21 * HALF_LIFE_KM

  def test_weight_bounded_and_fading(self):
    # what it stores weighs HISTORY_WEIGHT at most (it had no bound: 3000 samples were still 2.47 after 1500 km), and fades
    # as learned.py says: a bucket learned whole at 2.6 is 2.51, then 2.49, 2.45, 2.36, 2.26, 2.10, 2.02
    curve = LearnedCurve()
    for _ in range(3000):
      for b in range(BUCKET_COUNT):  # every bucket: none pooled with an unlearned one
        curve.observe(CURVATURES[b], 2.6)
    assert all(b.weight == learned.HISTORY_WEIGHT for b in curve._buckets.values())
    assert curve.document()["buckets"][KEYS[10]]["weight"] == learned.HISTORY_WEIGHT
    driven = 0.
    for km, expected in ((0., 2.514), (100., 2.486), (200., 2.450), (400., 2.360), (600., 2.257), (1000., 2.095), (1500., 2.019)):
      curve.advance(km - driven)
      driven = km
      weight = learned.HISTORY_WEIGHT * 0.5 ** (km / HALF_LIFE_KM)
      assert abs(curve.comfort(CURVATURES[10]) - (2. + 0.6 * weight / (weight + PRIOR_WEIGHT))) < 1e-9, km
      assert abs(curve.comfort(CURVATURES[10]) - expected) < 0.0005, (km, curve.comfort(CURVATURES[10]))
    # a version-1 count past it: read as HISTORY_WEIGHT; a version-2 weight past it isn't a document
    old, valid = LearnedCurve.load({"version": 1, "buckets": {KEYS[3]: {"average": 2.4, "count": 3000}}})
    assert valid and old._buckets[3].weight == learned.HISTORY_WEIGHT
    assert not LearnedCurve.load({"version": 2, "driven_km": 0., "buckets": {KEYS[3]: {"average": 2.4, "weight": 601., "at_km": 0.}}})[1]

  def test_fades_a_little_at_a_time(self):
    curve = LearnedCurve()
    for _ in range(600):
      for b in range(bucket_index(0.01) + 1):
        curve.observe(CURVATURES[b], 2.6)
    before = curve.comfort(0.01)
    for _ in range(int(learned.REBUILD_KM / 0.01) - 1):
      curve.advance(0.01)  # a frame's distance at a time
    assert curve.comfort(0.01) == before  # the fit redone every REBUILD_KM, not every frame
    curve.advance(0.02)
    assert curve.comfort(0.01) < before

  def test_progress(self):
    curve = LearnedCurve()
    for _ in range(CALIBRATION_SAMPLES * 2):
      curve.observe(0.01, 2.)
    assert abs(curve.progress - 100. / BUCKET_COUNT) < 1e-9

  def test_document_round_trip(self):
    curve = LearnedCurve()
    for k, a in ((0.001, 1.7), (0.01, 2.4), (0.02, 2.8)):
      for _ in range(50):
        curve.observe(k, a)
    curve.advance(123.)
    doc = json.loads(json.dumps(curve.document()))
    back, valid = LearnedCurve.load(doc)
    assert valid and not back.dirty and back.driven_km == 123. and doc["version"] == 2
    for k in DENSE:
      assert abs(back.comfort(k) - curve.comfort(k)) < 1e-12
    assert LearnedCurve.load(None)[1] is True  # nothing saved yet
    # version 1 (counts, no distance): learned at 0 km
    old, valid = LearnedCurve.load({"version": 1, "buckets": {KEYS[19]: {"average": 2.4, "count": 300}}})
    assert valid and old.driven_km == 0. and old._buckets[19].weight == 300. and old.comfort(CURVATURES[19]) > PRIOR

  def test_not_a_document(self):
    good = {"version": 1, "buckets": {KEYS[5]: {"average": 2.1, "count": 10}}}
    assert LearnedCurve.load(good)[1]
    bad = [
      [], "x", {}, {"version": 2, "buckets": {}}, {"version": True, "buckets": {}}, {"version": 1},
      {"version": 1, "buckets": [], "x": 1}, {"version": 1, "buckets": {"0.123": {"average": 2., "count": 1}}},
      {"version": 1, "buckets": {KEYS[0]: {"average": 2., "count": 0}}},
      {"version": 1, "buckets": {KEYS[0]: {"average": 2., "count": True}}},
      {"version": 1, "buckets": {KEYS[0]: {"average": 2., "count": 1.5}}},
      {"version": 1, "buckets": {KEYS[0]: {"average": math.nan, "count": 1}}},
      {"version": 1, "buckets": {KEYS[0]: {"average": -1., "count": 1}}},
      {"version": 1, "buckets": {KEYS[0]: {"average": 2., "count": 1, "x": 0}}},
      {"version": 2, "driven_km": -1., "buckets": {}}, {"version": 2, "driven_km": math.inf, "buckets": {}},
      {"version": 2, "driven_km": 5., "buckets": {KEYS[0]: {"average": 2., "weight": 1., "at_km": 6.}}},
      {"version": 2, "driven_km": 5., "buckets": {KEYS[0]: {"average": 2., "weight": 0., "at_km": 1.}}},
      {"version": 2, "driven_km": 5., "buckets": {KEYS[0]: {"average": 2., "weight": 1., "at_km": -1.}}},
      {"version": 2, "driven_km": 5., "buckets": {KEYS[0]: {"average": 2., "count": 1}}},
      {"version": 3, "driven_km": 5., "buckets": {}},
    ]
    assert LearnedCurve.load({"version": 2, "driven_km": 5, "buckets": {KEYS[0]: {"average": 2., "weight": 1.5, "at_km": 5.}}})[1]
    for doc in bad:
      curve, valid = LearnedCurve.load(doc)
      assert not valid and curve.comfort(0.01) == PRIOR, doc
