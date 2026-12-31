"""TOP: the speed camera ahead (top/mapd/tw_limits/cameras.py): warned of from some way before it, gone when it's passed or when the car
isn't coming to it any more; and the average over a stretch"""
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd.tw_limits import cameras
from openpilot.top.mapd.tw_limits.cameras import CameraWatch, Found, Spot, alert_distance, passed_distance, ticket_distance

CAMERA, SECTION = Spot(3, 60), Spot(5, 70, section=True, length=3000.)
MOBILE = Spot(9, 60, mobile=True)
DT = 0.2


class Drive:
  """along a road: cameras at their metres, the car at m"""
  def __init__(self, *spots: tuple[float, Spot], m: float = 0.):
    self.watch, self.spots, self.m = CameraWatch(), spots, m

  def step(self, speed: float | None = 20., found: str = "road", dt: float = DT, moved: float | None = None) -> CameraWatch:
    self.m += (speed or 0.) * dt if moved is None else moved
    spots = [Found(spot, at - self.m) for at, spot in self.spots if -300. - spot.length <= at - self.m <= cameras.ALERT_MAX]
    self.watch.update(dt, speed, {"road": spots, "other": [], "lost": None}[found])
    return self.watch

  def to(self, m: float, speed: float = 20., **kw) -> CameraWatch:
    while self.m < m - 1e-6:
      self.step(speed, **kw)
    return self.watch


class TestCameraWatch(OpenpilotTestCase):
  def test_how_far(self):
    # a minute before it, whatever the speed; not nearer than 300 m, nor further than 2 km
    assert [round(alert_distance(kph / 3.6)) for kph in (0, 15, 50, 72, 110, 130)] == [300, 300, 833, 1200, 1833, 2000]
    assert [round(passed_distance(kph / 3.6)) for kph in (0, 20, 72, 110)] == [8, 8, 20, 31]

  def test_what_else_is_fined_for(self):
    # from later on; what it's for is all that's there, one written a little off too, and not the next one's
    assert [round(ticket_distance(kph / 3.6)) for kph in (0, 36, 50, 72, 110, 400)] == [250, 250, 347, 500, 764, 2000]
    drive = Drive((2000., Spot(3, 0, kinds=2)), (2040., Spot(5, 0, kinds=4)), (2200., Spot(7, 0, kinds=8)))
    drive.watch = CameraWatch(ticket_distance)
    assert drive.to(1490.).ahead is None and drive.watch.kinds == 0
    watch = drive.to(1510.)
    assert watch.ahead is not None and watch.ahead.spot.id == 3 and watch.kinds == 6
    watch = drive.to(1970.)
    assert watch.ahead is not None and watch.kinds == 6
    watch = drive.to(1990.)
    assert watch.ahead is not None and watch.ahead.spot.id == 7 and watch.kinds == 8 and watch.last_passed == 3
    assert drive.to(2190.).ahead is None and drive.watch.kinds == 0

  def test_the_same_crossing(self):
    # its other corner, 110 m on: passed with the first, seen then or only later. Another crossing there isn't
    for place, seen_from, told in ((3, 0., False), (3, 2050., False), (0, 0., True), (0, 2050., True)):
      watch = CameraWatch(ticket_distance)
      first, second, after = Spot(3, 0, kinds=2, place=place), Spot(5, 0, kinds=4, place=place), []
      for m in range(1000, 2400, 4):
        found = [Found(first, 2000. - m)] + ([Found(second, 2110. - m)] if m >= seen_from else [])
        watch.update(DT, 20., found)
        assert watch.ahead is None or m >= 1980 or watch.kinds == (6 if place and not seen_from else 2), (place, m)
        if m > 2000 and watch.ahead is not None:
          after.append(m)
      assert bool(after) == told, (place, seen_from)
    # one alone that has another corner after the data was read again: that's of the same place, with the first one's id
    for place, told in ((3, False), (0, True)):
      drive = Drive((2000., Spot(3, 0, kinds=2)))
      drive.watch = CameraWatch(ticket_distance)
      assert drive.to(2004.).last_passed == 3
      drive.spots = ((2110., Spot(5, 0, kinds=4, place=place)),)
      assert (drive.to(2050.).ahead is not None) == told, place

  def test_by_the_distance_driven(self):
    # without a position, on its road: the ones ahead are found by the distance driven, the stretch goes on, and it doesn't end by itself
    drive = Drive((1000., SECTION), (5000., CAMERA))
    drive.to(1100.)
    near = [Found(CAMERA, 5000. - drive.m)]
    watch = drive.watch
    for _ in range(4 * 60 * 5):  # four minutes, longer than LOST_RESET_S
      drive.m += 15. * DT
      near = [Found(spot, at - drive.m) for at, spot in drive.spots if at - drive.m <= cameras.ALERT_MAX and at - drive.m > -300. - spot.length]
      watch.update(DT, 15., near if drive.m < 4400. else [], lost=True)
      if 3500. < drive.m < 3900.:
        assert watch.section is not None and abs(watch.section.left - (4000. - drive.m)) < 1.
    assert drive.m > 4600. and watch.ahead is not None and watch.ahead.spot is CAMERA and abs(watch.ahead.distance - (5000. - drive.m)) < 1.
    assert watch.section is None

  def test_until_passed(self):
    for speed in (6., 20., 30.):
      drive = Drive((2000., CAMERA))
      watch = drive.to(2000. - alert_distance(speed) - speed * DT, speed)
      assert watch.ahead is None
      watch = drive.step(speed)
      watch = drive.step(speed)
      assert watch.ahead is not None and watch.ahead.spot is CAMERA and abs(watch.ahead.distance - (2000. - drive.m)) < 1e-6
      watch = drive.to(2000. - passed_distance(speed) - 2 * speed * DT, speed)
      assert watch.ahead is not None and watch.last_passed == 0
      watch = drive.to(2000., speed)
      assert watch.ahead is None and watch.last_passed == CAMERA.id and watch.section is None
      while drive.m < 2600.:  # and not again
        assert drive.step(speed).ahead is None
      assert drive.watch.last_passed == CAMERA.id

  def test_stopped_before_it(self):
    drive = Drive((1000., CAMERA))
    drive.to(700.)
    for _ in range(3000):  # ten minutes at a light
      watch = drive.step(0.)
    assert watch.ahead is not None and abs(watch.ahead.distance - 300.) < 5.
    # nor is one that far taken at that speed, from a start there
    drive = Drive((1000., CAMERA), m=600.)
    assert drive.step(0.).ahead is None and drive.step(10.).ahead is not None

  def test_faster(self):
    # its reach is more at a higher speed, and one taken isn't let go when the car slows down
    drive = Drive((1000., CAMERA), m=300.)
    assert drive.step(10.).ahead is None and drive.step(25.).ahead is not None and drive.step(3.).ahead is not None

  def test_left_the_road(self):
    # the exit before it: gone without a word, after UNSEEN_M. mapd's doubt for a moment isn't
    drive = Drive((1000., CAMERA))
    drive.to(700.)
    watch = drive.to(750., found="other")
    assert watch.ahead is not None and abs(watch.ahead.distance - 250.) < 5.
    assert drive.step().ahead is not None
    watch = drive.to(700. + 60. + 70., found="other")
    assert watch.ahead is None and watch.last_passed == 0

  def test_not_found_where_it_is(self):
    # lost at the camera itself: it's passed all the same
    drive = Drive((1000., CAMERA))
    drive.to(955.)
    watch = drive.to(1000., found="other")
    assert watch.ahead is None and watch.last_passed == CAMERA.id

  def test_position_jumps(self):
    # over it, and back before it: not warned of twice
    drive = Drive((1000., CAMERA))
    drive.to(900.)
    assert drive.step(moved=150.).last_passed == CAMERA.id
    assert drive.step(moved=-120.).ahead is None
    # again after PASSED_KEEP_M, another round of the block
    drive.to(1100.)
    drive.spots = ((3000., CAMERA),)
    assert drive.to(2800.).ahead is not None

  def test_turned_round(self):
    drive = Drive((1000., CAMERA))
    drive.to(500.)
    assert drive.watch.ahead is not None
    for _ in range(500):
      drive.step(moved=-4.)
    assert drive.watch.ahead is None and drive.watch.last_passed == 0

  def test_nearest_first(self):
    drive = Drive((1300., Spot(9, 50)), (1000., CAMERA))
    assert (drive.to(700.).ahead or Found(SECTION, 0.)).spot is CAMERA
    watch = drive.to(1000.)
    assert watch.ahead is not None and watch.ahead.spot.id == 9 and watch.last_passed == CAMERA.id  # the next, at once

  def test_two_at_one_place(self):
    drive = Drive((1000., CAMERA), (1040., Spot(9, 60)))
    while drive.m < 1400.:
      watch = drive.step()
      assert watch.ahead is None or watch.ahead.spot is CAMERA
    assert watch.last_passed == CAMERA.id

  def test_a_stretch(self):
    drive = Drive((1000., SECTION))
    watch = drive.to(900.)
    assert watch.ahead is not None and watch.ahead.spot.section and watch.section is None
    watch = drive.to(1000.)
    assert watch.ahead is None and watch.section is not None and watch.section.average == 0.  # too early to say
    watch = drive.to(2000.)
    assert watch.section is not None and abs(watch.section.average - 20.) < 0.1 and abs(watch.section.left - 2000.) < 5.
    watch = drive.to(3000., 10.)
    assert watch.section is not None and abs(watch.section.average - 2000. / 150.) < 0.2
    for _ in range(300):  # a minute in a queue counts
      watch = drive.step(0.)
    assert watch.section is not None and abs(watch.section.average - 2000. / 210.) < 0.2 and abs(watch.section.left - 1000.) < 5.
    assert drive.to(3990.).section is not None and drive.to(4001.).section is None
    # the stretch isn't known to its end: passed as any other
    drive = Drive((1000., Spot(7, 70, section=True)))
    while drive.watch.last_passed == 0:
      assert drive.step().section is None
    assert drive.watch.section is None and drive.watch.last_passed == 7

  def test_left_of_a_stretch(self):
    # by where the car is, from the first moment, whatever the speed says
    drive = Drive((1000., SECTION))
    while drive.watch.section is None:
      drive.step(20.)
    assert abs(drive.watch.section.left - (4000. - drive.m)) < 1e-6
    for _ in range(200):
      watch = drive.step(20., moved=4.4)
      assert watch.section is not None and abs(watch.section.left - (4000. - drive.m)) < 1e-6
    # its average too, as it's fined for: 22 m/s along the road. It was the speed's, which a car's can be 5 % low
    assert abs(watch.section.average - 22.) < 0.1
    for _ in range(100):  # the speed isn't known, where the car is is
      watch = drive.step(None, moved=4.4)
    assert watch.section is not None and abs(watch.section.average - 22.) < 0.1
    # without a position, by the speed; right again with one
    for _ in range(100):
      watch = drive.step(20., found="lost", moved=4.4)
    assert watch.section is not None and 21. < watch.section.average < 21.8
    watch = drive.step(20., moved=4.4)
    assert watch.section is not None and abs(watch.section.average - 22.) < 0.1
    # neither: not known any more
    drive.step(None, found="lost", moved=4.4)
    watch = drive.step(20., moved=4.4)
    assert watch.section is not None and watch.section.average == 0.

  def test_into_the_middle_of_a_stretch(self):
    # from a ramp: not timed from its start, no average
    drive = Drive((1000., SECTION), m=2000.)
    assert drive.to(3500.).section is None and drive.watch.last_passed == 0

  def test_a_camera_in_a_stretch(self):
    drive = Drive((1000., SECTION), (2500., CAMERA))
    watch = drive.to(2200.)
    assert watch.ahead is not None and watch.section is not None
    watch = drive.to(2500.)
    assert watch.ahead is None and watch.last_passed == CAMERA.id and watch.section is not None and watch.section.spot is SECTION

  def test_out_of_a_stretch(self):
    # its exit: gone after a while. mapd on the road under it for a moment, not
    drive = Drive((1000., SECTION))
    drive.to(1500.)
    assert drive.to(1700., found="other").section is not None and drive.step().section is not None
    assert drive.to(2100., found="other").section is None

  def test_a_mobile_one(self):
    # as the others, but none of the passed ones
    drive = Drive((2000., MOBILE))
    ahead = drive.to(1000.).ahead
    assert ahead is not None and ahead.spot is MOBILE
    watch = drive.to(2100.)
    assert watch.ahead is None and watch.last_passed == 0 and drive.to(2200.).ahead is None

  def test_a_mobile_one_near_a_fixed_one(self):
    for mobile, warned in ((1950., False), (1500., False), (1490., True), (2050., False), (2100., True)):
      drive, seen = Drive((2000., CAMERA), (mobile, MOBILE)), []
      while drive.m < 2200.:
        ahead = drive.step().ahead
        if ahead is not None and ahead.spot not in seen:
          seen.append(ahead.spot)
      assert CAMERA in seen and (MOBILE in seen) == warned, mobile
      assert drive.watch.last_passed == CAMERA.id

  def test_a_mobile_one_in_a_stretch(self):
    drive = Drive((1000., SECTION), (2000., MOBILE), (5000., MOBILE))
    while drive.to(drive.m + 4.).section is None:
      pass
    while drive.watch.section is not None:
      assert drive.watch.ahead is None
      drive.step()
    drive.step()
    assert drive.watch.ahead is not None and drive.watch.ahead.spot is MOBILE

  def test_a_tunnel(self):
    # no position: the stretch goes on by the distance driven, to its end
    drive = Drive((1000., SECTION))
    drive.to(1200.)
    watch = drive.to(3900., found="lost")
    assert watch.section is not None and abs(watch.section.left - 100.) < 10. and abs(watch.section.average - 20.) < 0.1
    assert drive.to(4100., found="lost").section is None
    # nor the speed: by the last one, and no average that isn't one
    drive = Drive((1000., SECTION))
    drive.to(1200.)
    for _ in range(50):
      watch = drive.step(None, found="lost")
    assert watch.section is not None and abs(watch.section.left - 2600.) < 10. and watch.section.average == 0.

  def test_another_drive(self):
    # parked in a stretch, or before a camera
    drive = Drive((1000., SECTION))
    drive.to(1200.)
    for _ in range(int(cameras.LOST_RESET_S / DT) + 5):
      watch = drive.step(0., found="lost")
    assert watch.section is None and watch.ahead is None and watch.last_passed == 0
