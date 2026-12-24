import math

from openpilot.common.realtime import DT_CTRL
from openpilot.top.selfdrive.controls.lib.not_finite_log import LOG_PERIOD, NotFiniteLog


class TestNotFiniteLog:
  def _log(self):
    self.t = 0.
    self.lines: list[str] = []
    return NotFiniteLog(clock=lambda: self.t, log=self.lines.append)

  def test_a_nan_every_frame_logs_every_period(self):
    log = self._log()
    for frame in range(int(25. / DT_CTRL)):  # 25 s at 100 Hz: it was 2500 lines
      self.t = frame * DT_CTRL
      log.report("desired curvature", math.nan)
    assert len(self.lines) == 3  # 0, 10 and 20 s
    assert self.lines[0] == "desired curvature not finite: nan"
    assert self.lines[1].startswith(f"desired curvature not finite: nan ({int(LOG_PERIOD / DT_CTRL)} since the last log")

  def test_each_kind_logs_its_first_at_once(self):
    log = self._log()
    log.report("desired curvature", math.nan)
    self.t = 1.
    log.report("lane centering correction", math.inf)
    log.report("desired curvature", math.nan)
    assert self.lines == ["desired curvature not finite: nan", "lane centering correction not finite: inf"]

  def test_a_later_one_logs_again(self):
    log = self._log()
    log.report("desired curvature", math.nan)
    self.t = LOG_PERIOD + 5.
    log.report("desired curvature", math.nan)
    assert len(self.lines) == 2 and "(1 since the last log, 15 s ago)" in self.lines[1]
