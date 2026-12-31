"""TOP: how much faster the car goes than its wheels say (vEgo), for where there's no GPS: a Prius v's 5.6 % at any speed (3 trips, by the
GPS's speed and by its positions), 700 m of 雪山隧道"""
import math

MIN_SPEED = 15.  # m/s it's learned from on: slower, the localizer's speed is a few % low itself
TC = 30.  # s of it, about
MAX_OFF = 0.1  # at most this far off 1
MAX_STEP = 2.5  # s between two speeds that count as one stretch


class CarRatio:
  def __init__(self):
    self.value = 1.
    self.t: float | None = None  # when it was learned last, None after a time without a speed of either

  def learn(self, t: float, speed: float | None, car: float | None) -> None:
    """speed: m/s, the localizer's or the GPS's; car: vEgo. None for one that isn't known now"""
    if speed is None or car is None or not math.isfinite(speed) or not math.isfinite(car) or car < MIN_SPEED:
      self.t = None
      return
    if self.t is not None:
      dt = min(max(t - self.t, 0.), MAX_STEP)
      ratio = min(max(speed / car, 1. - MAX_OFF), 1. + MAX_OFF)
      self.value += (ratio - self.value) * dt / (TC + dt)
    self.t = t
