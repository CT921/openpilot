"""TOP (B-01): the NaN or inf inputs controlsd replaces, logged without flooding the log"""
import time
from collections.abc import Callable

from openpilot.common.swaglog import cloudlog

LOG_PERIOD = 10.  # s


class NotFiniteLog:
  """A model putting out NaN for a while logged it every frame (100 Hz). Each kind logs its first one at once, then at
  most one every LOG_PERIOD, with how many there were since the last."""

  def __init__(self, clock: Callable[[], float] = time.monotonic, log: Callable[[str], None] = cloudlog.error):
    self.clock = clock
    self.log = log
    self.last_logged: dict[str, float] = {}
    self.count: dict[str, int] = {}

  def report(self, what: str, value: float) -> None:
    now = self.clock()
    count = self.count.get(what, 0) + 1
    last = self.last_logged.get(what)
    if last is None or now - last >= LOG_PERIOD:
      since = f" ({count} since the last log, {now - last:.0f} s ago)" if last is not None else ""
      self.log(f"{what} not finite: {value}{since}")
      self.last_logged[what] = now
      count = 0
    self.count[what] = count
