"""TOP: sng_e2e's lead driving off at a standstill (sng_lead.py)"""
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.controls.lib.sng_lead import D_MIN, FRAMES, GAIN, JUMP, V_MIN, SngLead


def crawl(sl: SngLead, d: float, v: float, frames: int, dt: float = 0.05) -> tuple[bool, float]:
  for _ in range(frames):
    d += v * dt
    if sl.driving_off(True, d, v):
      return True, d
  return False, d


class TestSngLead(OpenpilotTestCase):
  def test_not_started(self):
    assert not SngLead().driving_off(True, 20., 5.)

  def test_drives_off(self):
    sl = SngLead()
    sl.start(3.)
    off, d = crawl(sl, 3., 1.1, 100)
    assert off and max(3. + GAIN, D_MIN) < d < max(3. + GAIN, D_MIN) + FRAMES * 1.1 * 0.05 + 1e-6

  def test_gain_from_where_it_stopped(self):
    sl = SngLead()
    sl.start(6.)  # stopped 6 m back: 7.5 m before it's off
    off, d = crawl(sl, 6., 1.1, 100)
    assert off and d > 6. + GAIN

  def test_too_slow(self):
    sl = SngLead()
    sl.start(3.)
    assert not crawl(sl, 3., V_MIN * 0.9, 400)[0]

  def test_needs_frames_in_a_row(self):
    sl = SngLead()
    sl.start(4.)
    for d in (4.5, 5.0, 5.4):  # under 5.5 (4 + GAIN)
      assert not sl.driving_off(True, d, 1.)
    for _ in range(FRAMES - 1):
      assert not sl.driving_off(True, 5.6, 1.)
    assert not sl.driving_off(True, 5.6, 0.)  # slower for a frame: over again
    for _ in range(FRAMES - 1):
      assert not sl.driving_off(True, 5.6, 1.)
    assert sl.driving_off(True, 5.6, 1.)

  def test_a_jump_is_another_object(self):
    sl = SngLead()
    sl.start(3.)
    assert not sl.driving_off(True, 3. + JUMP + 0.1, 4.)  # a scooter in front of it
    assert not crawl(sl, 4.1, 1.1, 200)[0]  # nothing after it this standstill
    assert sl.d0 is None

  def test_lost(self):
    sl = SngLead()
    sl.start(3.)
    assert not sl.driving_off(False, 0., 0.)
    assert not crawl(sl, 3., 1.1, 200)[0]

  def test_stop(self):
    sl = SngLead()
    sl.start(3.)
    sl.stop()
    assert not crawl(sl, 3., 1.1, 200)[0]
