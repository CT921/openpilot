"""TOP: a start without the time: the clock at the checkout's commit (launch_chffrplus.sh's clock_floor) isn't taken for the time,
and the modem's GPS (qcomgpsd, comma 3X/four) gets it once it's known. On Dec 23 2026 a comma 3X got one 4 h behind, as exact
to a second: 26 minutes of driving without a fix, and none on two other drives started so"""
import datetime
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from openpilot.common import time_helpers
from openpilot.common.test import OpenpilotTestCase
from openpilot.system import timed
from openpilot.system.qcomgpsd import qcomgpsd

HOUR = 3600.


class TestClockAtFloor(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    folder = tempfile.TemporaryDirectory()
    self.addCleanup(folder.cleanup)
    self.file = Path(folder.name) / "clock_floor"
    self.now, self.uptime = 1_800_000_000., 20.
    self.ntp = Path(folder.name) / "synchronized"
    for name, value in (("CLOCK_FLOOR", self.file), ("NTP_SYNCHRONIZED", self.ntp), ("time", self), ("min_date", lambda: time_helpers.MIN_DATE)):
      patch = mock.patch.object(time_helpers, name, value)
      patch.start()
      self.addCleanup(patch.stop)

  CLOCK_REALTIME, CLOCK_BOOTTIME = 0, 7

  def clock_gettime(self, clock):
    return {self.CLOCK_REALTIME: self.now, self.CLOCK_BOOTTIME: self.uptime}[clock]

  def _later(self, seconds, clock_moved=0.):
    self.uptime += seconds
    self.now += seconds + clock_moved

  def test_until_its_set(self):
    self.file.write_text(f"{self.now:.0f} {self.uptime}\n")
    assert time_helpers.clock_at_floor() and not time_helpers.system_time_valid()
    self._later(3 * HOUR)  # as long as nothing sets it
    assert time_helpers.clock_at_floor() and not time_helpers.system_time_valid()
    self._later(1., 4 * HOUR + 22 * 60)  # NTP, or timed from the GPS
    assert not time_helpers.clock_at_floor() and time_helpers.system_time_valid()
    self._later(5 * HOUR)
    assert time_helpers.system_time_valid()

  def test_set_back(self):
    self.file.write_text(f"{self.now:.0f} {self.uptime}\n")
    self._later(5., -60.)
    assert not time_helpers.clock_at_floor()

  def test_right_as_it_is(self):
    # the time within 10 s of the floor's clock: nothing sets it, and it was taken for not known for the whole drive
    self.file.write_text(f"{self.now:.0f} {self.uptime}\n")
    self._later(60.)
    for diff, known in ((9., True), (-9., True), (11., False)):  # timed, by a GPS with a fix
      self.file.write_text(f"{self.now:.0f} {self.uptime}\n")
      now = datetime.datetime(2026, 12, 23, 12)
      with mock.patch.object(timed.datetime, "datetime", mock.Mock(now=lambda tz, now=now: now)), mock.patch.object(timed.subprocess, "run") as run:
        timed.set_time(now + datetime.timedelta(seconds=diff))
      assert time_helpers.system_time_valid() == known and run.called != known, diff  # one that sets the clock is told by it

  def test_right_by_ntp(self):
    self.ntp.touch()
    os.utime(self.ntp, (self.now - 1., self.now - 1.))  # before the floor: of the clock that was behind it
    self.file.write_text(f"{self.now:.0f} {self.uptime}\n")
    assert not time_helpers.system_time_valid()
    self._later(60.)
    assert not time_helpers.system_time_valid()
    os.utime(self.ntp, (self.now, self.now))
    assert time_helpers.system_time_valid()

  def test_no_floor(self):
    assert time_helpers.system_time_valid()  # the clock wasn't behind
    for odd in ("", "x y", "1", "1 2 3"):
      self.file.write_text(odd)
      assert not time_helpers.clock_at_floor() and time_helpers.system_time_valid(), odd


class Stop(Exception):
  pass


class TestQuectelTime(OpenpilotTestCase):
  def _patch(self, **values):
    for name, value in values.items():
      patch = mock.patch.object(qcomgpsd, name, value)
      patch.start()
      self.addCleanup(patch.stop)

  def _setup(self, valid):
    sent = []
    self._patch(send_recv=mock.Mock(), try_setup_logs=mock.Mock(), system_time_valid=lambda: valid,
                at_cmd=lambda cmd: sent.append(cmd) or "+QGPS: 1")
    return qcomgpsd.setup_quectel(mock.Mock()), sent

  def test_setup(self):
    known, sent = self._setup(True)
    times = [c for c in sent if "XTRATIME" in c]
    assert known is True and len(times) == 1
    told = datetime.datetime.strptime(times[0].split('"')[1], "%Y/%m/%d,%H:%M:%S").replace(tzinfo=datetime.UTC)
    assert abs((datetime.datetime.now(datetime.UTC) - told).total_seconds()) < 5  # UTC
    assert sent.index("AT+QGPSEND") < sent.index(times[0]) < sent.index("AT+QGPS=1")

  def test_setup_without_the_time(self):
    known, sent = self._setup(False)
    assert known is False and not [c for c in sent if "XTRATIME" in c] and "AT+QGPS=1" in sent

  def _main(self, valid, reports, setup=None):
    """main() over position reports (True a fix, False none), the time known from the reports in valid on: when it was set up"""
    state = SimpleNamespace(n=-1, clock=0.)
    setups = []

    def set_up(diag):
      setups.append(state.n)
      return setup(len(setups)) if setup else state.n >= valid

    def recv():
      state.n += 1
      state.clock += 1.
      if state.n >= len(reports):
        raise Stop
      inner = qcomgpsd.pack('<HHQ', 12, qcomgpsd.LOG_GNSS_POSITION_REPORT, 0)
      return qcomgpsd.DIAG_LOG_F, qcomgpsd.pack('<BH', 0, len(inner)) + inner

    def report(_):
      fix = reports[state.n]
      return {"u_PosSource": 2, "w_GpsWeekNumber": 2400, "q_GpsFixTimeMs": 0, "q_FltVdop": 2. if fix else 500.,
              "q_FltHeadingUncRad": 0., "q_FltHeadingRad": 0., "q_FltFinalPosAlt": 0.} | \
             {f"{k}[{i}]": 0. for k in ("q_FltVelEnuMps", "q_FltVelSigmaMps", "t_DblFinalPosLatLon") for i in range(3)}

    fake_time = SimpleNamespace(monotonic=lambda: state.clock, sleep=lambda s: None)
    self._patch(wait_for_modem=mock.Mock(), ModemDiag=lambda: SimpleNamespace(recv=recv), setup_quectel=set_up, gpio_init=mock.Mock(),
                gpio_set=mock.Mock(), dict_unpacker=lambda *a: (report, 0), system_time_valid=lambda: state.n >= valid, time=fake_time,
                messaging=SimpleNamespace(PubMaster=lambda s: mock.Mock(), new_message=qcomgpsd.messaging.new_message),
                signal=SimpleNamespace(signal=mock.Mock(), SIGINT=2, SIGTERM=15))
    with self.assertRaises(Stop):
      qcomgpsd.main()
    return setups

  def test_time_known_at_the_start(self):
    assert self._main(-1, [False] * 5) == [-1]

  def test_time_known_later(self):
    assert self._main(2, [False] * 6) == [-1, 2]  # once
    assert self._main(99, [False] * 6) == [-1]  # never known: left alone

  def test_not_after_a_fix(self):
    # a fix without it: the time comes from there (timed), the GPS isn't stopped for it
    assert self._main(3, [False, False, True, False, False, False]) == [-1]

  def test_tried_again(self):
    def setup(n):
      if n == 2:
        raise RuntimeError("AT command timeout")
      return n == 3
    setups = self._main(1, [False] * 30, setup)
    assert len(setups) == 3 and setups[:2] == [-1, 1] and 10 <= setups[2] - setups[1] <= 11
