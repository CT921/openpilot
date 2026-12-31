"""TOP: the pitch TOP's downhill features read, without upstream locationd's offset.

controlsd's calibrated pitch (deviceMotion through extrinsicsCalibration, also carControl.orientationNED) read the
road ~0.02-0.035 rad more uphill than it was, steadily: GPS climb rate over speed and locationd_llk (GPS aided) agreed
with each other, and the calibrated pitch stayed above both by a near constant (sd 0.002 within a segment), moving or
stopped, on a comma three and a 3X (six rlogs, Dec 2026). A real -5% downhill read -2%, under the long MPC's downhill
follow/stop adds (they start at 2-3%), and the stops on the 3X's drive read +1.5-3.7% uphill (llk ~0).

The offset is learned here against locationd_llk while it has GPS (gpsOK, valid), as a mean over OFFSET_TAU, and
kept in the PitchOffset param for the next drive; only from a pitch with the extrinsics calibrated and a deviceMotion
of the llk's moment (learn_now). Without llk (no GPS, not running) the last offset stays; not in another car
(drop_another_cars) nor once the calibration is reset (the settings remove the param), it's learned again. Upstream's
own uses of the pitch (carControl.orientationNED, the planner's coast accel) are left as they are.
"""
import math
from typing import Any, Protocol

import numpy as np

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog

PARAM = "PitchOffset"
OFFSET_TAU = 20.0       # s of usable llk samples the offset averages over
OFFSET_TAU_COLD = 5.0   # without a kept offset, for the first COLD_S of samples
COLD_S = 20.0
OFFSET_LIMIT = 0.08     # rad: an offset beyond this isn't a filter offset
SAMPLE_LIMIT = 0.15     # rad: a sample this far off is a filter transient, not taken
SAVE_INTERVAL = 60.0    # s between param writes
SAVE_DELTA = 0.002      # rad of change worth a write
LLK_DT = 0.05           # llk's period (20 Hz)
POSE_MAX_AGE = 0.1      # s: the deviceMotion a pitch came from, at most this far from the llk it's learned against


def llk_pitch(llk) -> float | None:
  """locationd_llk's calibrated pitch, when it has GPS and is valid"""
  ori = llk.calibratedOrientationNED
  if not (llk.gpsOK and llk.status == log.LiveLocationKalman.Status.valid and ori.valid and len(ori.value) > 1):
    return None
  pitch = float(ori.value[1])
  return pitch if math.isfinite(pitch) else None


def learn_now(sm, calib_valid: bool) -> bool:
  """a new llk, and controlsd's pitch worth learning against it: the extrinsics calibrated (calib_valid; before, the
  pitch is in the wrong frame) and from a deviceMotion of the llk's moment. deviceMotion stopped (locationd down, llk
  still up) would teach its last pitch, frozen, and keep it in the param"""
  if not sm.updated["liveLocationKalman"] or not calib_valid:
    return False
  return abs(sm.logMonoTime["liveLocationKalman"] - sm.logMonoTime["deviceMotion"]) <= POSE_MAX_AGE * 1e9


def top_pitch(sm, fallback: float) -> float:
  """the planner's pitch for TOP's downhill features: controlsd's (topControlsState.pitch) while it comes, else
  fallback, the calibrated one (the maneuver tests hand the planner a dict without topControlsState)"""
  alive = getattr(sm, "alive", None)
  if alive is None:
    if "topControlsState" not in sm:
      return fallback
  elif not alive.get("topControlsState", False):
    return fallback
  pitch = float(sm["topControlsState"].pitch)
  return pitch if math.isfinite(pitch) else fallback


class ParamsLike(Protocol):
  def get(self, key: str, /) -> Any: ...
  def put(self, key: str, dat: Any, /) -> Any: ...
  def remove(self, key: str, /) -> Any: ...


def kept_offset(params: ParamsLike) -> float | None:
  try:
    kept = params.get(PARAM)
  except Exception:
    return None
  if isinstance(kept, bool) or not isinstance(kept, (int, float)) or not math.isfinite(kept):
    return None
  return float(np.clip(kept, -OFFSET_LIMIT, OFFSET_LIMIT))


def drop_another_cars(params: ParamsLike, fingerprint: str) -> None:
  """the offset kept from a drive in another car model isn't this one's: without GPS it was taken for as long as there
  was none. As paramsd and torqued do with theirs, by the last drive's CarParams (card writes them before CarParams)"""
  last = params.get("CarParamsPrevRoute")
  if last is None or params.get(PARAM) is None:
    return
  try:
    with car.CarParams.from_bytes(last) as last_CP:
      same = last_CP.carFingerprint == fingerprint
  except Exception:
    cloudlog.exception("pitch offset: the last drive's CarParams can't be read")
    return
  if not same:
    cloudlog.warning("pitch offset: another car, learned again")
    params.remove(PARAM)


class PitchOffset:
  def __init__(self, params: ParamsLike | None = None, fingerprint: str | None = None):
    """fingerprint: the car's, to drop another car's offset"""
    self.params: ParamsLike = params if params is not None else Params()
    if fingerprint is not None:
      drop_another_cars(self.params, fingerprint)
    kept = kept_offset(self.params)
    self.cold = kept is None  # nothing kept from a drive before: learned faster at first
    self.offset = 0.0 if kept is None else kept
    self.saved = self.offset
    self.learned_s = 0.0
    self.last_save: float | None = None  # the first write a SAVE_INTERVAL into learning, not an unsettled offset

  def learn(self, pitch: float, llk, now: float) -> None:
    """a new llk message: pitch is controlsd's calibrated pitch at the same time"""
    reference = llk_pitch(llk)
    if reference is None or not math.isfinite(pitch):
      return
    if self.last_save is None:
      self.last_save = now
    sample = math.sin(pitch) - math.sin(reference)
    if abs(sample) > SAMPLE_LIMIT:
      return
    tau = OFFSET_TAU_COLD if self.cold and self.learned_s < COLD_S else OFFSET_TAU
    self.offset += (sample - self.offset) * LLK_DT / (tau + LLK_DT)
    self.offset = float(np.clip(self.offset, -OFFSET_LIMIT, OFFSET_LIMIT))
    self.learned_s += LLK_DT
    if abs(self.offset - self.saved) > SAVE_DELTA and now - self.last_save > SAVE_INTERVAL:
      self.params.put(PARAM, self.offset)
      self.saved, self.last_save = self.offset, now

  def corrected(self, pitch: float) -> float:
    """the calibrated pitch without the offset (rad, downhill negative)"""
    if not math.isfinite(pitch):
      return pitch
    return math.asin(float(np.clip(math.sin(pitch) - self.offset, -1.0, 1.0)))
