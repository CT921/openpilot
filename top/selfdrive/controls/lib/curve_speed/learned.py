"""
TOP: the lateral acceleration the driver takes curves at, learned by curvature. From StarPilot's LearnedCurve
(openpilot/starpilot/curve_speed/learning.py, firestar5683 and StarPilot contributors, MIT: LICENSE here): 24 logarithmic
curvature buckets (radius 50-2000 m), each a weighted average of what was seen, blended with a prior by its weight,
between MIN_COMFORT and MAX_COMFORT.

TOP's prior is 2.0 m/s^2 for every curvature, what V-TSC and M-TSC took curves at before: nothing changes until it has
learned (StarPilot's rose from 1.5 to 2.9). TOP: what was learned only slows a curvature it wasn't learned for, never
takes it faster:
- StarPilot fitted the buckets to rise with curvature (a sharper curve not taken at less), so a gentle curve taken fast
  raised every sharper one, never driven that fast. The fit here only lowers a bucket (a gentler curve isn't taken at
  more than a sharper one the driver takes slower).
- between a learned bucket and an unlearned one, the curvatures nearer the unlearned one (its half, where bucket_index
  puts them) are at the prior at most: a knot at the halfway point, at the prior or under. Straight interpolation from a
  learned 2.6 took them up to 2.3. Sharper than the sharpest bucket (MAX_CURVATURE, a radius under 50 m: never learned),
  the prior at most too.
- a sharper curve isn't taken faster than a gentler one: sqrt(a / k) doesn't rise with k anywhere.

TOP: what was learned fades back to the prior with the distance driven (learning on) since its bucket last learned:
half its weight every HALF_LIFE_KM. A habit the driver keeps is learned again as fast; one from a season ago or another
driver's isn't kept for good, nor until someone resets it. Distance, not the clock: the device's clock can be wrong
until it syncs, and a car left parked doesn't forget. It's for what went stale, not the weather: a dry day's 2.6 is
2.49 after 100 km. Rain the same day is the driver's to reset or turn it off for (the settings say so).

A saved document that isn't one is refused whole, not partly read and later saved over.
"""
from bisect import bisect_left
from dataclasses import dataclass
import math
from typing import cast

BUCKET_COUNT = 24
MIN_CURVATURE = 0.0005  # 1/m: radius 2000 m
MAX_CURVATURE = 0.02  # radius 50 m; sharper ones count as this
GRID = tuple(MIN_CURVATURE * (MAX_CURVATURE / MIN_CURVATURE) ** (i / (BUCKET_COUNT - 1)) for i in range(BUCKET_COUNT))
KEYS = tuple(str(round(k, 6)) for k in GRID)
CURVATURES = tuple(float(key) for key in KEYS)
LOG_GRID = tuple(math.log(k) for k in GRID)
# where a bucket's curvatures end and the next one's start (bucket_index: the nearer center, in log)
BOUNDARIES = tuple(math.exp((LOG_GRID[i] + LOG_GRID[i + 1]) / 2) for i in range(BUCKET_COUNT - 1))

PRIOR = 2.0  # m/s^2, TOP: V-TSC's _A_LAT_REG_MAX and M-TSC's (mapd at MAPD_CURVE_LAT_A)
MIN_COMFORT = 1.2
# TOP: 2.6, a curve up to 14 % faster than before (StarPilot: 3.2, 26 %): learned on a dry day, taken on a wet one too
MAX_COMFORT = 2.6
# samples are the learner's, one a second in a curve (learner.SAMPLE_INTERVAL_S): StarPilot's came 20 a second, the prior
# weighed 5 s of curves and 5 s at 2.6 took every sharper curve 6 % faster
# samples a bucket weighs at most, against a new one and against the prior (600: confidence 0.86): it keeps following
# the driver, and fades from there (TOP: what it stored had no bound, 3000 samples still 2.47 after 1500 km)
HISTORY_WEIGHT = 600
PRIOR_WEIGHT = 100  # samples the prior weighs against a bucket's: 100 s of curves of that curvature for half of it
# TOP: what an unlearned bucket weighs in the fit (StarPilot: PRIOR_WEIGHT): learned buckets set it
FIT_PRIOR_WEIGHT = 1
CALIBRATION_SAMPLES = 200  # a bucket's samples for its share of progress
NUDGE_WEIGHT = 5  # samples a feedback (gas or brake while slowing down for a curve) weighs (StarPilot: 20, a second)
# TOP: km driven (learning on) for a bucket's weight to halve since it last learned. A bucket learned whole at 2.6
# (2.51): 2.45 after 200 km, 2.36 after 400, 2.26 after 600, 2.10 after 1000, 2.02 after 1500. One driven every 200 km
# with a minute of its curves stays at 2.33 (weight 120). A bucket under FORGOTTEN_WEIGHT is dropped
HALF_LIFE_KM = 200.
FORGOTTEN_WEIGHT = 0.5
REBUILD_KM = 1.  # km between the fits redone as it fades
SAVE_KM = 10.  # km between saves of the distance alone (what was learned is saved as it changes)
MAX_KM = 1e9
DOCUMENT_VERSION = 2  # 1: counts, no fading (read as learned at 0 km)


def finite_number(value: object) -> bool:
  if type(value) not in (int, float):
    return False
  try:
    return math.isfinite(cast(float, value))
  except OverflowError:
    return False


def interpolate(x: float, xs: tuple[float, ...], ys: tuple[float, ...]) -> float:
  index = bisect_left(xs, x)
  if index == 0:
    return ys[0]
  if index == len(xs):
    return ys[-1]
  fraction = (x - xs[index - 1]) / (xs[index] - xs[index - 1])
  return ys[index - 1] * (1 - fraction) + ys[index] * fraction


def bucket_index(curvature: float) -> int:
  if not finite_number(curvature):
    raise ValueError("curvature must be finite")
  log_k = math.log(min(max(abs(curvature), MIN_CURVATURE), MAX_CURVATURE))
  return min(range(BUCKET_COUNT), key=lambda i: abs(LOG_GRID[i] - log_k))


def monotone_fit(values: list[float], weights: list[float]) -> tuple[float, ...]:
  """weighted pool-adjacent-violators: the closest fit that rises with curvature"""
  blocks: list[tuple[float, float, int]] = []
  for value, weight in zip(values, weights, strict=True):
    blocks.append((value, weight, 1))
    while len(blocks) >= 2 and blocks[-2][0] > blocks[-1][0]:
      right, left = blocks.pop(), blocks.pop()
      total = left[1] + right[1]
      blocks.append((left[0] * (left[1] / total) + right[0] * (right[1] / total), total, left[2] + right[2]))
  return tuple(mean for mean, _weight, size in blocks for _ in range(size))


@dataclass(frozen=True)
class Bucket:
  average: float
  weight: float  # samples, faded since at_km
  at_km: float  # the distance driven when it last learned


class LearnedCurve:
  def __init__(self):
    self._buckets: dict[int, Bucket] = {}
    self.driven_km = 0.  # with learning on, all told (saved)
    self.revision = 0
    self.saved_revision = 0
    self._built_km = 0.
    self._saved_km = 0.
    self._xs: tuple[float, ...] = CURVATURES
    self._ys: tuple[float, ...] = (PRIOR,) * BUCKET_COUNT

  @classmethod
  def load(cls, document: object) -> tuple['LearnedCurve', bool]:
    """(the curve, whether the document was one): none (nothing learned yet) is; anything else that isn't a version-2
    (or version-1) document of valid buckets isn't, and nothing of it is taken"""
    curve = cls()
    if document is None:
      return curve, True
    if not isinstance(document, dict) or type(document.get("version")) is not int or not isinstance(document.get("buckets"), dict) \
       or len(document["buckets"]) > BUCKET_COUNT:
      return curve, False
    version = document["version"]
    if version == 2:
      fields, driven = {"average", "weight", "at_km"}, document.get("driven_km")
      if set(document) != {"version", "driven_km", "buckets"} or not finite_number(driven) or not 0. <= cast(float, driven) <= MAX_KM:
        return curve, False
    elif version == 1:
      fields, driven = {"average", "count"}, 0.
      if set(document) != {"version", "buckets"}:
        return curve, False
    else:
      return curve, False
    driven = float(cast(float, driven))
    buckets: dict[int, Bucket] = {}
    for key, value in document["buckets"].items():
      if key not in KEYS or not isinstance(value, dict) or set(value) != fields:
        return curve, False
      average = value["average"]
      if version == 2:
        weight, at_km = value["weight"], value["at_km"]
      else:  # counts had no bound: HISTORY_WEIGHT at most, as stored now
        weight, at_km = value["count"], 0.
        if type(weight) is not int:
          return curve, False
        weight = min(weight, HISTORY_WEIGHT)
      if not finite_number(average) or not 0. <= average <= 10. or not finite_number(weight) or not 0. < weight <= HISTORY_WEIGHT \
         or not finite_number(at_km) or not 0. <= at_km <= driven:
        return curve, False
      buckets[KEYS.index(key)] = Bucket(float(average), float(weight), float(at_km))
    curve._buckets, curve.driven_km = buckets, driven
    curve._built_km = curve._saved_km = driven
    curve._rebuild()
    return curve, True

  def document(self) -> dict:
    return {"version": DOCUMENT_VERSION, "driven_km": self.driven_km,
            "buckets": {KEYS[i]: {"average": b.average, "weight": b.weight, "at_km": b.at_km} for i, b in sorted(self._buckets.items())}}

  @property
  def dirty(self) -> bool:
    return self.revision != self.saved_revision

  def _weight(self, bucket: Bucket) -> float:
    """its weight faded to now: half every HALF_LIFE_KM driven since it last learned"""
    return bucket.weight * 0.5 ** ((self.driven_km - bucket.at_km) / HALF_LIFE_KM)

  @property
  def progress(self) -> float:
    """% learned: each bucket's share up to CALIBRATION_SAMPLES (it fades as they do)"""
    return 100. * sum(min(self._weight(b) / CALIBRATION_SAMPLES, 1.) for b in self._buckets.values()) / BUCKET_COUNT

  def comfort(self, curvature: float) -> float:
    """m/s^2 to take a curve of this curvature at"""
    if not finite_number(curvature):
      raise ValueError("curvature must be finite")
    k = abs(curvature)
    if k > CURVATURES[-1]:  # sharper than any bucket: never learned
      return min(self._ys[-1], PRIOR)
    return interpolate(k, self._xs, self._ys)

  def observe(self, curvature: float, lateral_acceleration: float) -> None:
    """the driver took a curve of this curvature at this lateral acceleration (taken as MAX_COMFORT at most: a bucket's
    average stays one a saved document can have)"""
    if not finite_number(lateral_acceleration):
      raise ValueError("sample must be finite")
    self._record(curvature, min(lateral_acceleration, MAX_COMFORT), 1)

  def nudge(self, curvature: float, lateral_acceleration: float) -> None:
    """feedback: the driver wanted this one, weighs NUDGE_WEIGHT samples"""
    if not finite_number(lateral_acceleration):
      raise ValueError("sample must be finite")
    self._record(curvature, min(max(lateral_acceleration, MIN_COMFORT), MAX_COMFORT), NUDGE_WEIGHT)

  def advance(self, km: float) -> None:
    """driven km more with learning on: what was learned fades (the fit redone every REBUILD_KM, saved every SAVE_KM)"""
    if not finite_number(km) or km <= 0.:
      return
    self.driven_km = min(self.driven_km + km, MAX_KM)
    if self.driven_km - self._built_km >= REBUILD_KM:
      self._rebuild()
    if self.driven_km - self._saved_km >= SAVE_KM:
      self._saved_km = self.driven_km
      self.revision += 1

  def _record(self, curvature: float, sample: float, weight: int) -> None:
    index = bucket_index(curvature)
    if not finite_number(sample) or sample < 0:
      raise ValueError("sample must be finite and not negative")
    old = self._buckets.get(index)
    old_weight = self._weight(old) if old is not None else 0.
    average = old.average if old is not None else sample
    history = min(old_weight, HISTORY_WEIGHT)
    total = history + weight
    self._buckets[index] = Bucket(average * (history / total) + sample * (weight / total), min(old_weight + weight, HISTORY_WEIGHT),
                                  self.driven_km)
    self.revision += 1
    self._rebuild()

  def _rebuild(self) -> None:
    self._built_km = self.driven_km
    for index, bucket in list(self._buckets.items()):
      if self._weight(bucket) < FORGOTTEN_WEIGHT:
        del self._buckets[index]  # faded back to the prior
    values, weights, learned = [], [], []
    for i in range(BUCKET_COUNT):
      bucket = self._buckets.get(i)
      weight = self._weight(bucket) if bucket is not None else 0.
      average = bucket.average if bucket is not None else PRIOR
      confidence = weight / (weight + PRIOR_WEIGHT)
      values.append(min(max(confidence * average + (1 - confidence) * PRIOR, MIN_COMFORT), MAX_COMFORT))
      weights.append(weight + FIT_PRIOR_WEIGHT)
      learned.append(bucket is not None)
    # TOP: the fit to rise with curvature only lowers a bucket (one over a sharper one the driver takes slower), never
    # raises one over what it learned (a sharper curve under a gentler one taken fast: StarPilot's raised it, and every
    # unlearned sharper one with it)
    fit = [min(fitted, value) for fitted, value in zip(monotone_fit(values, weights), values, strict=True)]
    xs: list[float] = []
    ys: list[float] = []
    for i in range(BUCKET_COUNT):
      if i > 0 and learned[i] != learned[i - 1]:
        # halfway to an unlearned bucket (its curvatures from there on): the prior at most
        boundary = BOUNDARIES[i - 1]
        fraction = (boundary - CURVATURES[i - 1]) / (CURVATURES[i] - CURVATURES[i - 1])
        xs.append(boundary)
        ys.append(min(fit[i - 1] * (1 - fraction) + fit[i] * fraction, PRIOR))
      xs.append(CURVATURES[i])
      ys.append(fit[i])
    # nor is a sharper curve taken faster than a gentler one: sqrt(a / k) doesn't rise with k (between knots either:
    # a straight line from a to at most a * k2 / k1 keeps a / k from rising)
    for j in range(1, len(ys)):
      ys[j] = min(ys[j], ys[j - 1] * xs[j] / xs[j - 1])
    self._xs, self._ys = tuple(xs), tuple(ys)
