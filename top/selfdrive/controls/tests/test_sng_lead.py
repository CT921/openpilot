"""TOP: sng_e2e's lead driving off at a standstill (sng_lead.py)"""
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.controls.lib.sng_lead import D_MIN, FRAMES, GAIN, JUMP, SETTLE_D_MAX, SETTLE_FRAMES, SETTLE_V, \
                                                            V_MIN, SngLead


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
    assert not sl.adopted  # the one we stopped behind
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
    assert not crawl(sl, 4.1, 1.1, 200)[0]  # not followed while it moves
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

  def test_one_stopping_in_front_is_followed(self):
    # 00000042--28/--29: nothing ahead at the red light, a scooter stopped 3.5 m ahead, then crawled off at the green
    sl = SngLead()
    sl.watch()
    for _ in range(SETTLE_FRAMES - 1):
      assert not sl.driving_off(True, 3.5, 0.02)
    assert sl.d0 is None
    assert not sl.driving_off(True, 3.5, 0.02)
    assert sl.d0 == 3.5 and sl.adopted
    off, d = crawl(sl, 3.5, 1.1, 100)
    assert off and max(3.5 + GAIN, D_MIN) < d < max(3.5 + GAIN, D_MIN) + FRAMES * 1.1 * 0.05 + 1e-6

  def test_after_a_jump_one_stopping_is_followed(self):
    sl = SngLead()
    sl.start(6.)
    assert not sl.driving_off(True, 3., 0.)  # a scooter squeezed in front of it
    assert not sl.adopted
    for _ in range(SETTLE_FRAMES):
      sl.driving_off(True, 3., 0.)
    assert sl.d0 == 3. and sl.adopted

  def test_not_followed_unless_standing_close(self):
    for d, v in ((4., SETTLE_V * 1.1), (SETTLE_D_MAX, 0.), (4., -SETTLE_V * 1.1)):  # riding, too far, backing
      sl = SngLead()
      sl.watch()
      for _ in range(3 * SETTLE_FRAMES):
        sl.driving_off(True, d, v)
      assert sl.d0 is None, (d, v)

  def test_standing_must_be_one_object(self):
    sl = SngLead()
    sl.watch()
    for i in range(SETTLE_FRAMES - 1):
      sl.driving_off(True, 4. if i % 2 else 4. + JUMP + 0.1, 0.)  # two objects taking turns: never followed
    for _ in range(SETTLE_FRAMES - 1):
      sl.driving_off(True, 4., 0.)
    assert sl.d0 is None
    sl.driving_off(False, 0., 0.)  # lost: starts over
    for _ in range(SETTLE_FRAMES - 1):
      sl.driving_off(True, 4., 0.)
    assert sl.d0 is None
    sl.driving_off(True, 4., 0.)
    assert sl.d0 == 4.

  def test_no_watch_outside_a_standstill(self):
    sl = SngLead()
    for _ in range(2 * SETTLE_FRAMES):
      sl.driving_off(True, 4., 0.)
    assert sl.d0 is None
    sl.watch()
    sl.stop()
    for _ in range(2 * SETTLE_FRAMES):
      sl.driving_off(True, 4., 0.)
    assert sl.d0 is None
