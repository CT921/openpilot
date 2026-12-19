"""TOP: crash logs for the error log in TOP settings, at most MAX_LOGS of them"""
import os
import tempfile
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system import crash_log


class TestCrashLog(OpenpilotTestCase):
  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    d = self.tmp.name + "/"
    self.patches = [mock.patch.object(crash_log, "CRASHES_DIR", d), mock.patch.object(crash_log, "ERROR_LOG", d + "error.txt")]
    for p in self.patches:
      p.start()

  def teardown_method(self):
    for p in self.patches:
      p.stop()
    self.tmp.cleanup()

  def test_keeps_the_newest(self):
    d = crash_log.CRASHES_DIR
    for i in range(crash_log.MAX_LOGS + 10):
      with open(os.path.join(d, f"2026-01-01--00-00-{i:03d}.log"), "w") as f:
        f.write("old")
    crash_log.save_exception("Traceback: new")
    logs = sorted(f for f in os.listdir(d) if f.endswith(".log"))
    assert len(logs) == crash_log.MAX_LOGS
    assert "2026-01-01--00-00-000.log" not in logs and not logs[-1].startswith("2026-01-01")  # the new one stays
    assert open(crash_log.ERROR_LOG).read() == "Traceback: new"

  def test_never_raises(self):
    with mock.patch.object(crash_log, "CRASHES_DIR", "/proc/no/such/dir/"):
      crash_log.save_exception("x")
