"""TOP: a process with restart_if_crash (webrtcd) that keeps crashing is restarted after 1, 2, 4... up to 60 s"""
from types import SimpleNamespace

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.manager.process import MAX_RESTART_DELAY, ManagerProcess, restart_crashed


class Crashing(ManagerProcess):
  name = "crashing"

  def __init__(self):
    self.restarts: list[float] = []
    vars(self).update(proc=SimpleNamespace(exitcode=1))  # a dead process: only its exit code is read
    self.now = 0.

  def start(self) -> None:
    pass

  def restart(self) -> None:
    self.restarts.append(self.now)


class TestRestartCrashed(OpenpilotTestCase):
  def _crash_every(self, p: Crashing, t0: float, until: float, step: float = 0.5) -> None:
    t = t0
    while t < until:
      p.now = t
      restart_crashed(p, now=t)
      t += step

  def test_backs_off(self):
    p = Crashing()
    self._crash_every(p, 1000., 1200.)  # dead again right after every restart
    gaps = [b - a for a, b in zip(p.restarts, p.restarts[1:], strict=False)]
    assert p.restarts[0] == 1000.  # the first crash: right away
    assert gaps[:7] == [0.5, 1., 2., 4., 8., 16., 32.], gaps
    assert max(gaps) == MAX_RESTART_DELAY

  def test_fresh_crash_after_a_long_run(self):
    p = Crashing()
    self._crash_every(p, 1000., 1010.)
    n = len(p.restarts)
    p.now = 2000.  # up for a long while, then a crash: right away again
    assert restart_crashed(p, now=2000.) and len(p.restarts) == n + 1 and p.restart_delay == 0.
