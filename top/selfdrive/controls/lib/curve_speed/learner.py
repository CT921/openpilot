"""
TOP: learned turn speeds (CurveSpeedLearning). In plannerd, every frame (modelV2's): learns the lateral acceleration the
driver takes curves at, and gives V-TSC and M-TSC theirs by curvature (comfort). As StarPilot's curve speed runtime
(openpilot/starpilot/curve_speed/runtime.py, MIT: LICENSE here):

- while the driver controls the speed (openpilot not, Lateral Controls Always On steering alone, or the gas or brake
  pressed), above CRUISING_SPEED, with no lead car for LEAD_CLEAR_S and no blinker, TRAINING_SETTLE_S into it, and in a
  curve (IN_CURVE_ACCEL): what the car does (controlsd's curvature from the steering angle, at vEgo) is a sample, one
  every SAMPLE_INTERVAL_S (a curve's frames are much the same one, not 20 a second). Not for TRAINING_QUIET_S after V-TSC
  or M-TSC slowed the car down: that speed was theirs. TOP: nor a turn sharper than the learned ones (a junction's,
  learned.MAX_CURVATURE), a second car ahead (radar's leadTwo), or past MAX_SAMPLE_ACCEL (a curvature that isn't one)
- feedback while V-TSC or M-TSC leads the plan: the gas pressed is the driver wanting faster, the most lateral
  acceleration of the next OVERRIDE_WATCH_S taken if it's over what was learned there (TOP: StarPilot took NUDGE over
  what was learned without it, every gas press a step up whatever the car then did); the brake pressed or openpilot's speed
  control dropped in a curve, NUDGE under it. TOP: from frames a sample could be from only (no junction's turn, no car
  ahead or second car, no blinker), and none past MAX_COMFORT (a spike, 2.6-4 m/s^2, was taken as 2.6 at a feedback's
  5 samples; a curve the driver took that fast is learned from its samples, as 2.6)
- the distance driven with it on fades what was learned (learned.HALF_LIFE_KM)

Off, or with a saved document that isn't one, it learns nothing and gives PRIOR (2.0 m/s^2, as before). The learned
curve is saved every PERSIST_S while it changed (CurveSpeedLearned; a failed write is tried again then, plannerd goes on),
and reset from the settings offroad only (plannerd runs onroad: it reads the reset at the next drive).

Only curves with IN_CURVE_ACCEL or more are samples, so a bucket's average is of the faster ones, over what the driver
does (taken as it is, test_learner's test_sample_bias): for one who takes a curvature at 1.5 +- 0.4 m/s^2 it's 1.70 (a
curve 6.6 % faster than the driver's own, 8 % slower than before; the settings say so), at 1.8 1.88, at 2.0 2.04, at 2.2 2.21. By tenths well
under the prior, slower than before all the same; by a few hundredths (1 % of the speed) from it up. Not corrected: that
needs each bucket's spread too, and a lower threshold takes curves a speed limit slowed down (slower than the driver's
own, the other way)
"""
import math

from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.common.swaglog import cloudlog
from openpilot.top import PARAMS_UPDATE_PERIOD
from openpilot.top.selfdrive.controls.lib.curve_speed.learned import MAX_COMFORT, MAX_CURVATURE as LEARNED_MAX_CURVATURE, \
  PRIOR, LearnedCurve, finite_number

PARAM_ENABLED = "CurveSpeedLearning"
PARAM_LEARNED = "CurveSpeedLearned"

CRUISING_SPEED = 5.  # m/s
IN_CURVE_ACCEL = 1.3  # m/s^2: a curve, not a lane's drift or a bend taken gently
MAX_SAMPLE_ACCEL = 4.  # m/s^2: past it, a curvature measured wrong (a car on a road doesn't), not a sample
SAMPLE_INTERVAL_S = 1.
LEAD_CLEAR_S = 1.
TRAINING_SETTLE_S = 2.
TRAINING_QUIET_S = 5.
OVERRIDE_WATCH_S = 6.
NUDGE = 0.15  # m/s^2
PERSIST_S = 30.
MAX_CURVATURE = 0.1  # 1/m: past it (a 10 m radius) a measured curvature isn't a drive's


def learned_progress(document: object) -> float | None:
  """% learned of a saved document (settings), None if it isn't one"""
  curve, valid = LearnedCurve.load(document)
  return curve.progress if valid else None


class CurveSpeedLearner:
  def __init__(self, params: Params | None = None):
    self.params = params or Params()
    self.enabled = self.params.get_bool(PARAM_ENABLED)
    self.frame = -1
    self.curve = LearnedCurve()
    self.valid = True
    self._load()
    self.reset_drive()

  def _load(self) -> None:
    try:
      document = self.params.get(PARAM_LEARNED)
    except Exception:
      cloudlog.exception("curve speed: couldn't read what was learned")
      document = {}  # not a document: nothing learned or saved over it
    self.curve, self.valid = LearnedCurve.load(document)
    if not self.valid:
      cloudlog.warning("curve speed: the saved learned curve isn't one, not learning until it's reset")

  def reset_drive(self) -> None:
    self.t: float | None = None
    self.last_save_t: float | None = None
    self.last_lead_t: float | None = None
    self.train_since: float | None = None
    self.last_sample_t: float | None = None
    self.quiet_until = 0.
    self.watch_until = 0.
    self.watch_curvature = 0.
    self.watch_peak = 0.
    self.nudged = False
    self.was_controlling = False
    self.was_gas = self.was_brake = self.was_long_active = False

  @property
  def learning(self) -> bool:
    return self.enabled and self.valid

  def comfort(self, curvature: float) -> float:
    """m/s^2 to take a curve of this curvature at: learned while on, PRIOR otherwise"""
    if not self.learning or not finite_number(curvature):
      return PRIOR
    return self.curve.comfort(curvature)

  def update_params(self) -> None:
    if self.frame % int(PARAMS_UPDATE_PERIOD / DT_MDL) == 0:
      enabled = self.params.get_bool(PARAM_ENABLED)
      if self.enabled and not enabled:
        self.save()  # what it learned before it was turned off
      self.enabled = enabled

  def save(self) -> None:
    """what was learned, if it changed; a failed write (the disk) is logged and tried again at the next save"""
    if self.valid and self.curve.dirty:
      revision = self.curve.revision
      try:
        self.params.put(PARAM_LEARNED, self.curve.document())
      except Exception:
        cloudlog.exception("curve speed: couldn't save what was learned")
        return
      self.curve.saved_revision = revision

  def update(self, sm, controlling: bool) -> None:
    """controlling: V-TSC or M-TSC led the plan this frame (and openpilot controls the speed)"""
    self.frame += 1
    self.update_params()
    if not hasattr(sm, "alive"):  # the longitudinal maneuver tests' dict of messages: nothing to learn from
      return
    services = ('carState', 'carControl', 'controlsState', 'radarState')
    t_ns = sm.logMonoTime['modelV2']
    if not self.learning or not t_ns or not all(sm.alive[s] and sm.valid[s] for s in services):
      self.reset_drive()  # learned from again once it's all there, after the settling
      return
    now = t_ns * 1e-9
    dt = now - self.t if self.t is not None else 0.
    if self.t is not None and not 0. < dt < 1.:
      self.reset_drive()  # a gap or time going back: not one drive's frames
      dt = 0.
    self.t = now
    if self.last_save_t is None:
      self.last_save_t = now

    cs = sm['carState']
    v = float(cs.vEgo)
    curvature = abs(float(sm['controlsState'].curvature))
    if not (finite_number(v) and finite_number(curvature) and 0. <= v < 100. and curvature <= MAX_CURVATURE):
      self.reset_drive()
      return
    self.curve.advance(v * dt / 1000.)  # km: what was learned fades with the distance
    lat_accel = curvature * v ** 2
    in_curve = lat_accel >= IN_CURVE_ACCEL
    gas, brake = bool(cs.gasPressed), bool(cs.brakePressed)
    long_active = bool(sm['carControl'].longActive)
    blinker = bool(cs.leftBlinker or cs.rightBlinker)
    radar = sm['radarState']
    if radar.leadOne.present or radar.leadTwo.present or self.last_lead_t is None:
      self.last_lead_t = now

    # what a sample (or a feedback) can be from: not a junction's turn, a spike, a car ahead or a blinker
    sample_ok = (curvature <= LEARNED_MAX_CURVATURE and lat_accel <= MAX_SAMPLE_ACCEL and now - self.last_lead_t >= LEAD_CLEAR_S
                 and not blinker)
    self._feedback(now, curvature, lat_accel, in_curve, gas, brake, long_active, sample_ok and lat_accel <= MAX_COMFORT)
    if controlling:
      self.quiet_until = now + TRAINING_QUIET_S

    manual = not long_active or gas or brake
    trainable = manual and v > CRUISING_SPEED and sample_ok and now >= self.quiet_until and not controlling
    if trainable:
      if self.train_since is None:
        self.train_since = now
      if now - self.train_since >= TRAINING_SETTLE_S and in_curve and \
         (self.last_sample_t is None or now - self.last_sample_t >= SAMPLE_INTERVAL_S):
        self.curve.observe(curvature, lat_accel)
        self.last_sample_t = now
    else:
      self.train_since = None

    self.was_controlling = controlling
    self.was_gas, self.was_brake, self.was_long_active = gas, brake, long_active
    if now - self.last_save_t >= PERSIST_S:
      self.save()
      self.last_save_t = now

  def _feedback(self, now: float, curvature: float, lat_accel: float, in_curve: bool, gas: bool, brake: bool,
                long_active: bool, sample_ok: bool) -> None:
    """sample_ok: this frame could be a sample (update), and isn't past MAX_COMFORT: only those are taken"""
    if self.watch_until:
      if sample_ok and lat_accel > self.watch_peak:
        self.watch_peak, self.watch_curvature = lat_accel, curvature
      if not (now < self.watch_until and (gas or brake or in_curve)):
        # the most the driver took after the gas, if it's over what was learned there: a press the curve wasn't taken
        # faster after (keeping the speed, a gentle part) says nothing of it
        if self.watch_curvature > 0. and self.watch_peak > self.curve.comfort(self.watch_curvature):
          self.curve.nudge(self.watch_curvature, self.watch_peak)
        self.watch_until = 0.
    if self.was_controlling and not self.nudged:
      if gas and not self.was_gas:
        if sample_ok:  # not for a junction's turn, a spike, a car ahead or a blinker: none watched
          self.watch_until, self.watch_curvature, self.watch_peak = now + OVERRIDE_WATCH_S, curvature, lat_accel
        self.nudged = True
      elif ((brake and not self.was_brake) or (self.was_long_active and not long_active)) and in_curve and sample_ok:
        self.curve.nudge(curvature, self.curve.comfort(curvature) - NUDGE)
        self.nudged = True
    if not self.was_controlling and not self.watch_until:
      self.nudged = False


def curvature_of(speed: float, lat_accel: float) -> float:
  """the curvature a curve speed stands for at a lateral acceleration (M-TSC: mapd's speeds at MAPD_CURVE_LAT_A)"""
  return lat_accel / speed ** 2 if speed > 0. and math.isfinite(speed) else 0.
