"""
TOP: the fixed speed camera ahead, to warn of (liveMapDataTOP.speedCamera): from ALERT_TIME before it until it's passed, and gone
then, as the warning apps do. Its limit isn't the road's: limits.py has that, with the cameras' where the signs say another.

區間測速 (the average speed over a stretch) is the same at its start; from there the average so far is told to its end, if the
data says where that is. Only from its start: a car that came onto the road in the middle of it wasn't timed from there.

A place where the police often put a mobile one (mobile.py) is warned of the same way, but not before a fixed one close behind it,
nor in 區間測速.

What else is fined for (enforcement.py: 闖紅燈, 車距...) has a CameraWatch of its own (liveMapDataTOP.enforcement), from later on: a town
has one at many crossings.
"""
from collections.abc import Callable, Iterable
from dataclasses import dataclass

KPH = 1 / 3.6

ALERT_TIME = 60.  # s before a camera at the car's speed: 1200 m at 72 km/h. Early, with the distance counted down on the screen
ALERT_MIN, ALERT_MAX = 300., 2000.  # m
TICKET_TIME, TICKET_MIN = 25., 250.  # s, m before a place for something else than the speed
PASSED_TIME, PASSED_MIN = 1., 8.  # s, m to it: passed, with the position's age and the pole's place
# m driven without finding it where the car is now: another road (the exit before it), not mapd's doubt for a moment
UNSEEN_M, SECTION_UNSEEN_M = 60., 300.
SAME_PLACE_M = 60.  # cameras this close are passed as one
MOBILE_BEFORE_FIXED_M = 500.  # a mobile one's place this close before a fixed one: only the fixed one, sooner
PASSED_KEEP_M = 1000.  # m a passed one isn't warned of again
LOST_RESET_S = 300.  # s without a position: another drive
AVERAGE_MIN_S = 5.  # s into a stretch before its average says anything


@dataclass(frozen=True)
class Spot:
  """a camera, for the cars one way along its road"""
  id: int
  limit: int  # km/h
  section: bool = False  # 區間測速: the start of its stretch
  length: float = 0.  # m of the stretch, 0 if it isn't known
  elevated: bool | None = None  # 國道1號's: the elevated road's or the one under it. None: no two of them
  mobile: bool = False  # only a place where there's often one. limit: 0 if it isn't known
  kinds: int = 0  # what else than the speed it's for (enforcement.KINDS): then it isn't a speed camera
  place: int = 0  # of kinds: the id of the first of those that are of one crossing (the lists have it up to 150 m apart). 0: alone


@dataclass(frozen=True)
class Found:
  spot: Spot
  distance: float  # m to it, below 0 behind


@dataclass
class Section:
  spot: Spot
  left: float
  start: float  # what was left when it began
  seconds: float = 0.
  unseen: float = 0.
  timed: bool = True  # how far the car is in it was known all the way

  @property
  def average(self) -> float:
    """m/s, 0 if it isn't known. As it's fined for: the way along the road over the time, not the car's speed over it, which may be
    5 % low (a Prius v's vEgo, by the GPS: 34.2 km/h for a stretch it took at 35.4)"""
    return max(self.start - self.left, 0.) / self.seconds if self.timed and self.seconds >= AVERAGE_MIN_S else 0.


def alert_distance(speed: float) -> float:
  return min(max(speed * ALERT_TIME, ALERT_MIN), ALERT_MAX)


def ticket_distance(speed: float) -> float:
  return min(max(speed * TICKET_TIME, TICKET_MIN), ALERT_MAX)


def passed_distance(speed: float) -> float:
  return max(speed * PASSED_TIME, PASSED_MIN)


def same_place(a: Found, b: Found) -> bool:
  return abs(a.distance - b.distance) <= SAME_PLACE_M or 0 < a.spot.place == b.spot.place


class CameraWatch:
  """the camera warned of, from one update to the next"""
  def __init__(self, reach: Callable[[float], float] = alert_distance):
    self.reach = reach
    self.reset()

  def reset(self) -> None:
    self.ahead: Found | None = None
    self.section: Section | None = None
    self.last_passed = 0  # the id of the camera passed last, 0 for none
    self._passed: dict[int, float] = {}  # id: m since
    self._unseen = 0.
    self._lost = 0.
    self._speed = 0.
    self._kinds = 0

  def update(self, dt: float, speed: float | None, found: Iterable[Found] | None, lost: bool = False) -> None:
    """speed: m/s, None if it isn't known. found: the cameras around on the road the car is on; None without a position (a tunnel):
    the one ahead, and the stretch, go on by the distance driven. lost: without a position, but found by that distance along the road"""
    lost = lost or found is None
    self._lost = self._lost + dt if found is None else 0.
    if self._lost > LOST_RESET_S:
      self.reset()
      return
    timed = speed is not None
    self._speed = speed = speed if speed is not None else self._speed
    moved = speed * dt
    near = {f.spot.id: f for f in found or ()}
    self._passed = {i: m + moved for i, m in self._passed.items() if m + moved <= PASSED_KEEP_M}  # places too, as -place
    self._update_section(dt, moved, timed, near, lost)
    self._update_ahead(speed, moved, near, found is not None and lost)

  @property
  def kinds(self) -> int:
    """what the place ahead is for: of all that are there"""
    return self._kinds if self.ahead is not None else 0

  def _update_ahead(self, speed: float, moved: float, near: dict[int, Found], by_distance: bool) -> None:
    if self.ahead is not None:
      seen = near.get(self.ahead.spot.id)
      self._unseen = 0. if seen is not None or by_distance else self._unseen + moved
      self.ahead = seen or Found(self.ahead.spot, self.ahead.distance - moved)
      if self.ahead.distance <= passed_distance(speed):
        self._pass(self.ahead, near)
      elif self._unseen > UNSEEN_M:
        self.ahead = None
    if self.ahead is None:
      reach = self.reach(speed)
      self.ahead = min((f for f in near.values() if passed_distance(speed) < f.distance <= reach and
                        f.spot.id not in self._passed and -f.spot.place not in self._passed and
                        not (f.spot.mobile and self._no_mobile(f, near))), key=lambda f: f.distance, default=None)
      self._unseen, self._kinds = 0., 0
    if self.ahead is not None:
      for f in (self.ahead, *near.values()):
        if same_place(f, self.ahead):
          self._kinds |= f.spot.kinds

  def _no_mobile(self, mobile: Found, near: dict[int, Found]) -> bool:
    """a mobile one's place that isn't warned of: in 區間測速, or with a fixed one there or close behind it"""
    return self.section is not None or \
      any(-SAME_PLACE_M <= f.distance - mobile.distance <= MOBILE_BEFORE_FIXED_M for f in near.values() if not f.spot.mobile)

  def _pass(self, camera: Found, near: dict[int, Found]) -> None:
    self.ahead = None
    if not camera.spot.mobile:
      self.last_passed = camera.spot.id
    self._passed[camera.spot.id] = 0.
    self._passed[-(camera.spot.place or camera.spot.id)] = 0.  # one alone, too: it may be of a place after the data was read again
    for f in near.values():
      if same_place(f, camera):
        self._passed[f.spot.id] = 0.
    if camera.spot.section and camera.spot.length > 0.:
      left = camera.spot.length + camera.distance
      self.section = Section(camera.spot, left, left)

  def _update_section(self, dt: float, moved: float, timed: bool, near: dict[int, Found], lost: bool) -> None:
    if self.section is None:
      return
    section = self.section
    section.seconds += dt
    seen = near.get(section.spot.id)
    section.timed = section.timed and (timed or seen is not None)
    if seen is not None:
      section.left, section.unseen = section.spot.length + seen.distance, 0.
    else:
      section.left -= moved
      section.unseen += 0. if lost else moved
    if section.left <= 0. or section.unseen > SECTION_UNSEEN_M:
      self.section = None
