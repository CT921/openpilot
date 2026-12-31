"""
TOP: where the car is on the route without a GPS fix (tunnels): the last fix's spot on the route, moved along the route
by the distance the wheels went since (carState.vEgo), times how much further the car goes than they say (CarRatio, learned
from the fixes: 3.1 km of 國道5號's tunnels were 190 m short, 19 m with it). For the display only, navd's instructions and navmapd's map:
mapsd's map for the driving model keeps to the GPS.

Up to MAX_DISTANCE without a fix (雪山隧道 is 12.9 km), and only from a fix on the route: past a turn off the route
while the GPS is gone (an exit in a tunnel), it's wrong until the GPS is back.
"""
import numpy as np

from openpilot.selfdrive.navigation.route import RouteTracker, local_meters, nearest_segment
from openpilot.top.selfdrive.car_ratio import CarRatio

MAX_DISTANCE = 15000.0  # meters along the route without a fix
ON_ROUTE = 25.0  # meters from the route at the last fix (navd's REROUTE_DISTANCE): else no estimate
MAX_STEP = 2.0  # seconds a single update may cover (the process stalled, or a gap in carState)
REACQUIRE_ERROR = 0.05  # back on the GPS: the estimate may be this far off (of the distance estimated), plus
REACQUIRE_MARGIN = 100.0  # meters


class RouteDeadReckoning:
  def __init__(self, max_distance: float = MAX_DISTANCE):
    self.max_distance = max_distance
    self.tracker: RouteTracker | None = None
    self.on_route = False  # the last fix was on the route
    self.travelled = 0.0  # meters estimated since the last fix
    self.last_time: float | None = None  # of the last fix or estimate, seconds
    self.estimating = False  # the last pose was an estimate
    self.car_ratio = CarRatio()

  def set_route(self, route: np.ndarray | None, tracker: RouteTracker | None = None) -> None:
    """A new route (or none): estimates start again from the next fix on it"""
    if tracker is None and route is not None and len(route) >= 2:
      tracker = RouteTracker(route)
    self.tracker = tracker
    self.on_route, self.travelled, self.last_time, self.estimating = False, 0.0, None, False

  def fix(self, longitude: float, latitude: float, t: float, speed: float | None = None, v_ego: float | None = None) -> \
      tuple[float, float, float] | None:
    """A GPS fix, its speed and the wheels': (longitude, latitude, bearing) of its spot on the route, None without a route"""
    self.car_ratio.learn(t, speed, v_ego)
    tracker = self.tracker
    if tracker is None:
      return None
    if self.travelled > 0:
      # the estimate ran ahead of the car, or behind it: find the car around it, also behind (the tracker only goes on)
      window = REACQUIRE_ERROR * self.travelled + REACQUIRE_MARGIN
      near = np.flatnonzero((tracker.distance[1:] >= tracker.progress - window) & (tracker.distance[:-1] <= tracker.progress + window))
      if len(near):
        point = local_meters([longitude, latitude], tracker.route[0])
        segment, along, _ = nearest_segment(tracker.path[near], tracker.path[near + 1], point)
        segment = near[segment]
        tracker.progress = tracker.distance[segment] + along * (tracker.distance[segment + 1] - tracker.distance[segment])
    pose = tracker.pose(tracker.project(longitude, latitude))
    if np.hypot(*local_meters([longitude, latitude], pose[:2])) > ON_ROUTE:
      # TOP: not near where it was (the estimate past the window, the car behind it: the tracker only goes on): found
      # on the whole route, as at the first fix. It stayed at the wrong spot, the fix off the route, and no estimate
      # in the next tunnel
      tracker.progress = -np.inf
      pose = tracker.pose(tracker.project(longitude, latitude))
    self.on_route = bool(np.hypot(*local_meters([longitude, latitude], pose[:2])) <= ON_ROUTE)
    self.travelled, self.last_time, self.estimating = 0.0, t, False
    return pose

  @property
  def can_estimate(self) -> bool:
    """a route, and the last fix on it"""
    return self.tracker is not None and self.on_route and self.last_time is not None

  def estimate(self, v_ego: float, t: float) -> tuple[float, float, float] | None:
    """No fix: (longitude, latitude, bearing) on the route as far along it as the car went since the last fix, or None
    (no route, the last fix off it, or MAX_DISTANCE estimated)"""
    tracker = self.tracker
    if tracker is None or not self.can_estimate or self.last_time is None:
      return None
    dt = min(max(t - self.last_time, 0.0), MAX_STEP)
    self.last_time, self.car_ratio.t = t, None  # not learned over the time without a fix
    v = float(v_ego) * self.car_ratio.value
    step = max(v, 0.0) * dt if np.isfinite(v) and np.isfinite(dt) else 0.0  # TOP: NaN stayed in the progress for good
    if self.travelled + step > self.max_distance:
      self.estimating = False
      return None
    self.travelled += step
    tracker.progress = min(tracker.progress + step, float(tracker.distance[-1]))
    self.estimating = True
    return tracker.pose(tracker.progress)
