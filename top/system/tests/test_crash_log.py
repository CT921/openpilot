"""TOP: crash logs for the error log in TOP settings, at most MAX_LOGS of them"""
import os
import tempfile
from datetime import datetime
from pathlib import Path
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

  def _old_logs(self, n: int, day: str = "2026-01-01") -> list[str]:
    # as written before (B-77): the second alone
    names = [f"{day}--00-{i // 60:02d}-{i % 60:02d}.log" for i in range(n)]
    for name in names:
      with open(os.path.join(crash_log.CRASHES_DIR, name), "w") as f:
        f.write("old")
    return names

  def _logs(self) -> list[str]:
    return sorted(f for f in os.listdir(crash_log.CRASHES_DIR) if f.endswith(".log"))

  def test_keeps_the_newest(self):
    old = self._old_logs(crash_log.MAX_LOGS + 10)
    crash_log.save_exception("Traceback: new")
    logs = self._logs()
    assert len(logs) == crash_log.MAX_LOGS
    assert not set(old[:11]) & set(logs) and set(old[11:]) <= set(logs)
    new = [f for f in logs if f not in old]
    assert len(new) == 1 and new[0].endswith(f"--{os.getpid()}.log")
    assert Path(crash_log.CRASHES_DIR, new[0]).read_text() == "Traceback: new"
    assert Path(crash_log.ERROR_LOG).read_text() == "Traceback: new"

  def test_same_second(self):
    # TOP (B-77): one file a second, opened with "w": processes that crashed in the same second (a common cause) left one
    now = datetime(2026, 12, 19, 10, 0, 0, 500000)
    with mock.patch.object(crash_log, "datetime", mock.Mock(now=mock.Mock(return_value=now))):
      for pid in (101, 102, 102):
        with mock.patch.object(crash_log.os, "getpid", return_value=pid):
          crash_log.save_exception(f"Traceback: {pid}")
    logs = self._logs()
    assert logs == ["2026-12-19--10-00-00-500000--101.log", "2026-12-19--10-00-00-500000--102-1.log",
                    "2026-12-19--10-00-00-500000--102.log"], logs
    assert sorted(Path(crash_log.CRASHES_DIR, f).read_text() for f in logs) == \
           ["Traceback: 101", "Traceback: 102", "Traceback: 102"]

  def test_clock_went_back(self):
    # TOP (B-77): the log just written had the oldest name, and was the one pruned
    self._old_logs(crash_log.MAX_LOGS, day="2027-06-01")
    now = datetime(2020, 1, 1, 0, 0, 0)
    with mock.patch.object(crash_log, "datetime", mock.Mock(now=mock.Mock(return_value=now))):
      crash_log.save_exception("Traceback: after the clock went back")
    logs = self._logs()
    assert len(logs) == crash_log.MAX_LOGS
    assert logs[0].startswith("2020-01-01--00-00-00-000000--")
    assert "2027-06-01--00-00-00.log" not in logs  # the oldest of the others went instead

  def test_only_its_own_logs(self):
    # TOP (B-77): everything in the folder that ended in .log was pruned
    d = crash_log.CRASHES_DIR
    others = ["notes.log", "0000-other.log", "2026-01-01--00-00-059.log"]
    for name in others:
      with open(os.path.join(d, name), "w") as f:
        f.write("not a crash log")
    self._old_logs(crash_log.MAX_LOGS + 5)
    crash_log.save_exception("Traceback: new")
    logs = self._logs()
    assert set(others) <= set(logs) and len(logs) == crash_log.MAX_LOGS + len(others)

  def test_new_and_old_names_by_time(self):
    d = crash_log.CRASHES_DIR
    names = ["2026-01-01--00-00-05.log", "2026-01-01--00-00-05-000001--9.log", "2026-01-01--00-00-05-000002--10.log",
             "2026-01-01--00-00-05-000002--10-1.log", "2026-01-01--00-00-06.log"]
    for name in reversed(names):
      open(os.path.join(d, name), "w").close()
    crash_log.prune(keep=2)
    assert self._logs() == sorted(names[3:])

  def test_error_txt_in_one_step(self):
    # TOP (B-77): written in place, a reader (the UI) or a second writer saw it part written
    replaced = []
    real = crash_log.os.replace
    def replace(src, dst):
      replaced.append((src, dst, Path(src).read_text()))
      real(src, dst)
    with mock.patch.object(crash_log.os, "replace", replace):
      crash_log.save_exception("Traceback: whole")
    assert replaced == [(f"{crash_log.ERROR_LOG}.{os.getpid()}.tmp", crash_log.ERROR_LOG, "Traceback: whole")]
    assert not [f for f in os.listdir(crash_log.CRASHES_DIR) if f.endswith(".tmp")]

  def test_never_raises(self):
    with mock.patch.object(crash_log, "CRASHES_DIR", "/proc/no/such/dir/"):
      crash_log.save_exception("x")
