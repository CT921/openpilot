"""TOP: the pitch TOP's downhill features read, without upstream locationd's offset (pitch_offset.py)"""
import math
import os
from types import SimpleNamespace

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.controls.lib import pitch_offset as PO
from openpilot.top.selfdrive.controls.lib.pitch_offset import PitchOffset, learn_now, top_pitch


class FakeParams:
  def __init__(self, kept: float | None = None, last_car: bytes | None = None):
    self.kept = kept
    self.last_car = last_car
    self.puts: list[float] = []

  def get(self, key):
    if key == "CarParamsPrevRoute":
      return self.last_car
    assert key == PO.PARAM
    return self.kept

  def remove(self, key):
    assert key == PO.PARAM
    self.kept = None

  def put(self, key, value):
    assert key == PO.PARAM
    self.kept = value
    self.puts.append(value)


def llk(pitch, gps=True, status=log.LiveLocationKalman.Status.valid, valid=True):
  return log.LiveLocationKalman.new_message(gpsOK=gps, status=status,
                                            calibratedOrientationNED={"value": [0.0, pitch, 0.0], "valid": valid})


def learn(lo: PitchOffset, calibrated: float, reference: float, seconds: float, t0: float = 0.0, **kw) -> float:
  n = int(round(seconds / PO.LLK_DT))
  for i in range(n):
    lo.learn(calibrated, llk(reference, **kw), t0 + i * PO.LLK_DT)
  return t0 + n * PO.LLK_DT


class TestPitchOffset(OpenpilotTestCase):
  def test_learns_the_offset(self):
    # the rlogs: the calibrated pitch ~0.03 more uphill than llk (GPS) whatever the grade; flat, then a -5% downhill
    lo = PitchOffset(FakeParams())
    t = learn(lo, 0.03, 0.0, 30.)
    assert abs(lo.offset - 0.03) < 1e-3
    learn(lo, math.asin(-0.05 + 0.03), math.asin(-0.05), 30., t)
    assert abs(math.sin(lo.corrected(math.asin(-0.05 + 0.03))) + 0.05) < 1e-3  # -2% read: -5% after

  def test_cold_learns_faster(self):
    cold = PitchOffset(FakeParams())
    warm = PitchOffset(FakeParams(kept=0.0))
    learn(cold, 0.03, 0.0, 10.)
    learn(warm, 0.03, 0.0, 10.)
    assert cold.offset > 0.025 and 0.01 < warm.offset < 0.02  # tau 5 s vs 20 s

  def test_only_with_a_gps_aided_llk(self):
    # no GPS, llk not valid (it reads 0 then, uninitialized), its orientation not valid: nothing learned
    for kw in ({"gps": False}, {"status": log.LiveLocationKalman.Status.uninitialized}, {"valid": False}):
      lo = PitchOffset(FakeParams(kept=0.02))
      learn(lo, 0.05, 0.0, 30., **kw)
      assert lo.offset == 0.02, kw
    lo = PitchOffset(FakeParams(kept=0.02))
    lo.learn(float("nan"), llk(0.0), 0.0)
    lo.learn(0.0, llk(float("nan")), 0.0)
    assert lo.offset == 0.02

  def test_outliers_and_limit(self):
    lo = PitchOffset(FakeParams(kept=0.0))
    learn(lo, 0.3, 0.0, 30.)  # a filter transient: not a sample
    assert lo.offset == 0.0
    learn(lo, 0.14, 0.0, 300.)  # beyond what an offset is: held at the limit
    assert lo.offset == PO.OFFSET_LIMIT

  def test_kept_for_the_next_drive(self):
    params = FakeParams()
    lo = PitchOffset(params)
    learn(lo, 0.03, 0.0, PO.SAVE_INTERVAL + 10., t0=1000.)
    assert params.kept is not None and len(params.puts) == 1 and abs(params.kept - lo.offset) < 0.01  # once a minute at most
    assert PitchOffset(params).offset == params.kept and not PitchOffset(params).cold
    for bad in (None, float("nan"), float("inf")):
      assert PitchOffset(FakeParams(kept=bad)).offset == 0.0
    assert PitchOffset(FakeParams(kept=0.5)).offset == PO.OFFSET_LIMIT
    # no change worth a write: none
    params = FakeParams(kept=0.03)
    learn(PitchOffset(params), 0.03, 0.0, 3 * PO.SAVE_INTERVAL, t0=1000.)
    assert params.puts == []

  def test_another_car(self):
    # kept from a drive in another car, taken for as long as there was no GPS
    prius, corolla = (car.CarParams(carFingerprint=name).to_bytes() for name in ("TOYOTA_PRIUS_V", "TOYOTA_COROLLA"))
    for last, kept in ((prius, True), (corolla, False), (None, True), (b"not one", True)):
      params = FakeParams(kept=0.03, last_car=last)
      lo = PitchOffset(params, "TOYOTA_PRIUS_V")
      assert (lo.offset == 0.03, lo.cold, params.kept is not None) == (kept, not kept, kept), last
    assert PitchOffset(FakeParams(last_car=corolla), "TOYOTA_PRIUS_V").cold  # none kept
    # controlsd says which car, and the settings' calibration reset drops it too
    assert "PitchOffset(self.params, self.CP.carFingerprint)" in open(os.path.join(BASEDIR, "openpilot/selfdrive/controls/controlsd.py")).read()
    for path in ("layouts/settings/device.py", "mici/layouts/settings/device/device_layout.py"):
      source = open(os.path.join(BASEDIR, "openpilot/selfdrive/ui", path)).read()
      assert source.count('remove("CalibrationParams")') == source.count('remove("PitchOffset")') == 1, path

  def test_corrected(self):
    lo = PitchOffset(FakeParams(kept=0.03))
    assert abs(lo.corrected(math.asin(0.03))) < 1e-9
    assert math.isnan(lo.corrected(float("nan")))
    assert PitchOffset(FakeParams()).corrected(-0.04) == -0.04  # nothing learned: as before


class TestLearnNow(OpenpilotTestCase):
  @staticmethod
  def sm(llk_t: float, dm_t: float, llk_updated: bool = True):
    return SimpleNamespace(updated={"liveLocationKalman": llk_updated, "deviceMotion": False},
                           logMonoTime={"liveLocationKalman": int(llk_t * 1e9), "deviceMotion": int(dm_t * 1e9)})

  def test_pitch_of_the_llk_moment(self):
    assert learn_now(self.sm(100.0, 99.97), True)
    assert learn_now(self.sm(100.0, 100.05), True)  # deviceMotion's a cycle ahead of llk
    assert not learn_now(self.sm(100.0, 100.0, llk_updated=False), True)  # one sample per llk

  def test_not_calibrated(self):
    # extrinsicsCalibration not calibrated yet: the pitch is in the wrong frame
    assert not learn_now(self.sm(100.0, 100.0), False)

  def test_device_motion_stopped(self):
    # locationd down, locationd_llk still up: the last pitch, frozen, isn't learned (nor kept in the param a minute on)
    assert not learn_now(self.sm(100.0, 100.0 - 2 * PO.POSE_MAX_AGE), True)
    assert not learn_now(self.sm(100.0, 0.0), True)  # none yet
    params = FakeParams()
    lo = PitchOffset(params)
    for i in range(int(120 / PO.LLK_DT)):  # deviceMotion's last at 100.0, llk on from 100.2 for two minutes
      t = 100.0 + 2 * PO.POSE_MAX_AGE + i * PO.LLK_DT
      if learn_now(self.sm(t, 100.0), True):
        lo.learn(0.03, llk(0.0), t)
    assert lo.offset == 0.0 and params.puts == []


class TestTopPitch(OpenpilotTestCase):
  def test_planner_source(self):
    top = SimpleNamespace(pitch=-0.05)
    # a SubMaster: controlsd's while it comes, else the calibrated one
    assert top_pitch(_SM({"topControlsState": top}, alive=True), -0.02) == -0.05
    assert top_pitch(_SM({"topControlsState": top}, alive=False), -0.02) == -0.02
    assert top_pitch(_SM({"topControlsState": SimpleNamespace(pitch=float("nan"))}, alive=True), -0.02) == -0.02
    # the maneuver tests' message dicts
    assert top_pitch({"topControlsState": top}, -0.02) == -0.05
    assert top_pitch({}, -0.02) == -0.02


class _SM(dict):
  def __init__(self, msgs, alive):
    super().__init__(msgs)
    self.alive = dict.fromkeys(msgs, alive)
