"""TOP (B-15): with Smooth Stops, the low-speed override trusts a radar track the radar has had for 1 s, in radar time:
not radard's 20 Hz frames, which counted the last radarTracks again when it had stopped coming"""
import unittest
from typing import Any, cast

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.controls import radard
from openpilot.selfdrive.controls.radard import RadarD


class FakeParams:
  def __init__(self, smooth_stops: bool):
    self.smooth_stops = smooth_stops

  def get_bool(self, key, block=False):
    assert key == "SmoothStops"
    return self.smooth_stops


class FakeSM:
  """radard's SubMaster: modelV2 each frame (its poll), carState, radarTracks when the radar sends one"""
  def __init__(self, v_ego: float = 1.0):
    model = log.ModelDataV2.new_message()
    model.init('leadsV3', 2)  # no lead from the model: the low-speed override alone
    self.msgs = {'modelV2': model, 'carState': car.CarState.new_message(vEgo=v_ego), 'radarTracks': car.RadarData.new_message()}
    self.seen = {'modelV2': True}
    self.recv_frame = {'carState': 1}
    self.updated = {'radarTracks': False}
    self.logMonoTime = {'modelV2': 0, 'radarTracks': 0}

  def __getitem__(self, name):
    return self.msgs[name]

  def all_checks(self):
    return True


class TestLowSpeedLead(unittest.TestCase):
  def _run(self, seconds: float, radar_hz: float | None, smooth_stops: bool = True, stops_after: float | None = None,
           t0: float = 100.):
    """radard at 20 Hz for seconds, a stopped car 10 m ahead from the start, radarTracks at radar_hz (none after
    stops_after): the seconds into it the low-speed lead came, None if it didn't"""
    rd = RadarD()
    rd.params = cast(Any, FakeParams(smooth_stops))
    sm = FakeSM()
    rr = car.RadarData.new_message(points=[{'trackId': 7, 'dRel': 10., 'yRel': 0., 'vRel': -1.0}])
    next_radar = 0.
    for i in range(round(seconds / DT_MDL)):
      t = i * DT_MDL
      sm.updated['radarTracks'] = radar_hz is not None and t >= next_radar - 1e-9 and (stops_after is None or t < stops_after)
      if sm.updated['radarTracks']:
        assert radar_hz is not None
        sm.msgs['radarTracks'] = rr
        sm.logMonoTime['radarTracks'] = int((t0 + t) * 1e9)
        next_radar += 1. / radar_hz
      rd.update(cast(Any, sm), sm['radarTracks'])
      assert rd.radar_state is not None
      if rd.radar_state.leadOne.present:
        assert abs(rd.radar_state.leadOne.dRel - 10.) < 1e-3
        return t
    return None

  def test_trusted_after_a_second(self):
    # as before at 20 Hz: about 1 s
    t = self._run(3., 20.)
    assert t is not None and radard.LOW_SPEED_LEAD_MIN_AGE <= t <= radard.LOW_SPEED_LEAD_MIN_AGE + 0.1, t

  def test_slower_radar(self):
    # radar frames would have made it 2 s at 10 Hz
    t = self._run(3., 10.)
    assert t is not None and radard.LOW_SPEED_LEAD_MIN_AGE <= t <= radard.LOW_SPEED_LEAD_MIN_AGE + 0.15, t

  def test_radar_stopped(self):
    # TOP (B-15): radarTracks stopped coming 0.5 s in: its last message, repeated at 20 Hz, confirmed it a second in
    assert self._run(5., 20., stops_after=0.5) is None

  def test_smooth_stops_off(self):
    assert self._run(1., 20., smooth_stops=False) == 0.

  def test_never_seen_by_radar(self):
    assert radard.Track(1, 0., radard.KalmanParams(DT_MDL)).radar_age == 0.


if __name__ == "__main__":
  unittest.main()
