import subprocess
import tempfile
from pathlib import Path
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system.hardware import tici_modem_service as svc

# AGNOS 20.8's /usr/comma/modem.py as it is (commaai/agnos-builder 65b6cbf), what the service runs on the device
AGNOS_20_8 = str(Path(__file__).parent / "agnos_20.8_modem.py.txt")
# what AGNOS's own services leave on a comma three: 20.8 SIM detection, 20.7 also ECM
NEVER = ('AT+QCFG="usbnet",1', 'AT+QCFG="qcautoconnect",1', "AT+QSIMDET=1,0", "AT+QSIMSTAT=1")


def settings(sent: list[str]) -> list[str]:
  """the modem settings changed, and resets"""
  return [c for c in sent if c.startswith(("AT+QCFG=", "AT+QSIMDET=", "AT+QSIMSTAT=", "AT+CFUN=")) and
          ("," in c or c.startswith("AT+QSIMSTAT="))]


class FakeEG25:
  """A comma three's EG25 behind its AT port. With SIM detection on, the SIM reads as removed. Settings read back as
  written (stored), SIM detection takes effect with a reset (active)"""

  def __init__(self, usbnet: str = "0", autoconnect: str = "0", simdet: str = "0,0", simstat: str = "0,1",
               takes_it: bool = True, resets_ok: bool = True, silent: tuple[str, ...] = ()):
    self.cfg = {'"usbnet"': usbnet, '"qcautoconnect"': autoconnect}
    self.simdet = self.active_simdet = simdet
    self.simstat = simstat
    self.takes_it = takes_it
    self.resets_ok = resets_ok  # AT+CFUN=1,1 refused, or never answered: no reset
    self.silent = set(silent)  # queries that get no answer
    self.port = True  # the AT port, gone while the modem resets
    self.sent: list[str] = []
    self.resets = 0

  def sim(self) -> bool:
    return self.active_simdet.split(",")[0] == "0"

  def __call__(self, cmd: str) -> list[str]:
    self.sent.append(cmd)
    if cmd in self.silent:
      return []
    if cmd.startswith("AT+QCFG="):
      key, _, value = cmd.removeprefix("AT+QCFG=").partition(",")
      if not value:
        return [f"+QCFG: {key},{self.cfg.get(key, '0')}"]
      if self.takes_it:
        self.cfg[key] = value
      return []
    if cmd == "AT+QSIMDET?":
      return [f"+QSIMDET: {self.simdet}"]
    if cmd.startswith("AT+QSIMDET=") and self.takes_it:
      self.simdet = cmd.removeprefix("AT+QSIMDET=")
    if cmd == "AT+QSIMSTAT?":
      return [f"+QSIMSTAT: {self.simstat}"]
    if cmd == "AT+QSIMSTAT=0" and self.takes_it:
      self.simstat = "0," + self.simstat.split(",")[1]
    if cmd == "AT+CFUN=1,1" and self.resets_ok:
      self.resets += 1
      self.port = False
      self.active_simdet = self.simdet
    answers = {
      "AT+CGMI": ["Quectel"], "AT+CGSN": ["867698046196591"], "AT+GMR": ["EG25GGBR07A08M2G"],
      "AT+QCCID": ["+QCCID: 89886920042507123456"] if self.sim() else [],
      "AT+CIMI": ["466920123456789"] if self.sim() else [],
    }
    return answers.get(cmd, [])


class TestTiciModemService(OpenpilotTestCase):
  """TOP: on a comma three, AGNOS 20.8's modem service runs without SIM detection, and what 20.7 left is undone"""

  def setup_method(self):
    self.cmds: list[list[str]] = []

  def _run(self, cmd, **kw):
    self.cmds.append(cmd[1:] if cmd[0] == "sudo" else cmd)
    rc = 1 if cmd[1:4] == ["ip", "rule", "del"] else 0  # until there are none
    return subprocess.CompletedProcess(cmd, rc, "", "")

  def _modem(self, mocker, eg25: FakeEG25):
    agnos = svc.load_agnos_modem(AGNOS_20_8)
    m = svc.make_modem(agnos)()
    mocker.patch.object(m, "_at", side_effect=eg25)
    mocker.patch.object(m, "_sync_ports", return_value=True)
    mocker.patch.object(m, "_publish_state")
    mocker.patch.object(m, "_read_param", return_value="")
    mocker.patch.object(agnos.subprocess, "run", side_effect=self._run)  # pppd, routes
    mocker.patch.object(svc.time, "sleep")
    mocker.patch.object(svc.os.path, "exists", side_effect=lambda p: eg25.port if p == agnos.AT_PORT else False)
    return agnos, m

  def test_runs_on_agnos_20_8(self):
    with open(AGNOS_20_8) as f:
      assert svc.check_agnos_modem(f.read()) == []

  def test_refuses_what_it_doesnt_filter(self):
    with open(AGNOS_20_8) as f:
      src = f.read()
    # AGNOS 20.7 set ECM in its own data setup
    ecm = "\nclass Later:\n  def _setup_data(self):\n    self._at('AT+QCFG=\"usbnet\",1')\n"
    assert svc.check_agnos_modem(src + ecm) == ["Later._setup_data sets 'AT+QCFG=\"usbnet\",1'"]
    assert svc.check_agnos_modem(src.replace("def _configure_modem", "def _configure_eg25")) == \
      ["no Modem._configure_modem", "Modem._configure_eg25 sets 'AT+QSIMDET=1,0'", "Modem._configure_eg25 sets 'AT+QSIMSTAT=1'"]
    assert svc.check_agnos_modem(src.replace('AT_PORT = "/dev/modem_at0"', 'AT_PORTS = ["/dev/modem_at0"]')) == ["no AT_PORT"]
    # TOP (M20): in any case, and put together from pieces
    lower = "\nclass Later:\n  def _setup_data(self):\n    self._at('at+qcfg=\"usbnet\",1')\n"
    assert svc.check_agnos_modem(src + lower) == ["Later._setup_data sets 'at+qcfg=\"usbnet\",1'"]
    pieces = "\nclass Later:\n  def _setup_data(self):\n    self._at('AT+QSIM' + 'DET=1,0')\n"
    assert svc.check_agnos_modem(src + pieces) == ["Later._setup_data sets 'AT+QSIMDET=1,0'"]
    fstring = "\nclass Later:\n  def _setup_data(self, on):\n    self._at(f'AT+QSIMDET={on},0')\n"
    assert svc.check_agnos_modem(src + fstring) == ["Later._setup_data sets 'AT+QSIMDET='"]
    assert svc.check_agnos_modem("class Modem(:") != []

  def test_idles_rather_than_run_it(self, mocker):
    idle = mocker.patch.object(svc, "_idle", side_effect=SystemExit)
    load = mocker.patch.object(svc, "load_agnos_modem")
    with tempfile.NamedTemporaryFile("w", suffix=".py") as bad:
      bad.write("class Modem:\n  pass\n")
      bad.flush()
      try:
        svc.main(bad.name)
      except SystemExit:
        pass
    assert idle.call_args[0][1][0] == "no Modem.__init__"
    load.assert_not_called()

  def test_undoes_agnos_20_7_and_connects(self, mocker):
    # what AGNOS 20.7's service left: ECM, auto-connect and SIM detection, so no SIM
    eg25 = FakeEG25(usbnet="1", autoconnect="1", simdet="1,0")
    agnos, m = self._modem(mocker, eg25)
    assert m._initialize() == agnos.State.INITIALIZING
    assert settings(eg25.sent) == ['AT+QCFG="usbnet",0', 'AT+QCFG="qcautoconnect",0', "AT+QSIMDET=0,0", "AT+CFUN=1,1"]
    eg25.port = True  # back after the reset
    assert m._initialize() == agnos.State.SEARCHING  # on to PPP, as AGNOS
    assert settings(eg25.sent)[4:] == []
    assert m.S["iccid"] == "89886920042507123456"
    assert 'AT+QNVW=5280,0,"0102000000000000"' in eg25.sent  # the rest of AGNOS's modem setup still goes
    assert not [c for c in eg25.sent if c in NEVER]

  def test_sim_detection_alone(self, mocker):
    # what AGNOS 20.8's own service leaves
    eg25 = FakeEG25(simdet="1,1")
    agnos, m = self._modem(mocker, eg25)
    assert m._initialize() == agnos.State.INITIALIZING
    assert settings(eg25.sent) == ["AT+QSIMDET=0,1", "AT+CFUN=1,1"]
    eg25.port = True
    assert m._initialize() == agnos.State.SEARCHING

  def test_clean_modem_isnt_reset(self, mocker):
    eg25 = FakeEG25()
    agnos, m = self._modem(mocker, eg25)
    assert m._initialize() == agnos.State.SEARCHING
    assert eg25.resets == 0
    assert not [c for c in eg25.sent if c in NEVER]
    assert eg25.simdet == "0,0"

  def test_undo_tried_a_few_times(self, mocker):
    # TOP (M20): read back after the reset and tried again, but a modem that doesn't take it isn't reset on every pass
    eg25 = FakeEG25(usbnet="1", simdet="1,0", takes_it=False)
    agnos, m = self._modem(mocker, eg25)
    for _ in range(svc.RESTORE_TRIES + 3):
      assert m._initialize() == agnos.State.INITIALIZING
      eg25.port = True
    assert eg25.resets == svc.RESTORE_TRIES

  def test_undo_retried_until_it_takes(self, mocker):
    # TOP (M20): a first try that didn't take (it used to be the only one)
    eg25 = FakeEG25(simdet="1,0", takes_it=False)
    agnos, m = self._modem(mocker, eg25)
    assert m._initialize() == agnos.State.INITIALIZING
    eg25.port = True
    eg25.takes_it = True
    assert m._initialize() == agnos.State.INITIALIZING
    eg25.port = True
    assert m._initialize() == agnos.State.SEARCHING
    assert eg25.resets == 2 and eg25.simdet == "0,0"

  def test_never_turns_settings_on(self, mocker):
    # TOP (M20): whatever AGNOS sends from wherever, in any case: never one of SETTINGS turned on
    agnos = svc.load_agnos_modem(AGNOS_20_8)
    eg25 = FakeEG25()
    mocker.patch.object(agnos.Modem, "_at", side_effect=lambda self, cmd: eg25(cmd), autospec=True)
    m = svc.make_modem(agnos)()
    for cmd in ('AT+QCFG="usbnet",1', 'at+qcfg="usbnet",1', 'AT+QCFG="qcautoconnect",1', "AT+QSIMDET=1,0", "at+qsimdet=1,1",
                "AT+QSIM" + "DET=1,0", "AT+QSIMSTAT=1", 'AT+QCFG="USBNET", 1'):
      assert m._at(cmd) == [], cmd
    assert eg25.sent == []
    # reading them, turning them off and everything else go to the modem
    for cmd in ('AT+QCFG="usbnet"', 'AT+QCFG="usbnet",0', 'AT+QCFG="qcautoconnect",0', "AT+QSIMDET?", "AT+QSIMDET=0,1",
                "AT+QSIMSTAT=0", "AT+CGSN"):
      m._at(cmd)
    assert len(eg25.sent) == 7

  def test_chained_commands(self):
    # TOP (F-36): one string, several commands: each one is looked at, "turn it off" in front doesn't let one through
    for cmd in ("AT+QSIMDET=0,0;+QSIMDET=1,0", "AT+QSIMSTAT=0;+QSIMSTAT=1", 'AT+QCFG="usbnet",0;+QCFG="usbnet",1',
                "AT+QSIMDET=0,0\rAT+QSIMDET=1,0", "AT+QSIMDET=0,0\nAT+QSIMSTAT=1", "AT+CGSN;+QSIMDET=1,0",
                "AT+QSIMDET=0,0,1", "AT+QSIMDET=0,2", "AT+QSIMSTAT=01", 'AT+QCFG="usbnet",0,1'):
      assert svc.sends_setting(cmd), cmd
    for cmd in ("AT+QSIMDET=0,0;+QSIMSTAT=0", 'AT+QCFG="usbnet",0;+QCFG="qcautoconnect",0', "AT+QSIMDET?;+QSIMSTAT?",
                "AT+QSIMDET=0,1\r", "AT+QSIMDET=?", "AT+CGSN;+CIMI", 'AT+QCFG="usbnet"'):
      assert not svc.sends_setting(cmd), cmd

  def test_at_restored_after_configure(self, mocker):
    eg25 = FakeEG25()
    _, m = self._modem(mocker, eg25)
    at = m._at
    m._configure_modem("EG25GGBR07A08M2G")
    assert m._at is at
    m._configure_modem("EC25")  # not an EG25: AGNOS's sends nothing
    assert not [c for c in eg25.sent if c in NEVER]

  def test_agnos_20_8_leaves(self, mocker):
    # TOP (B-84): AGNOS 20.8 turns on SIM detection and its reports: both undone, the reports without a reset
    eg25 = FakeEG25(simdet="1,0", simstat="1,1")
    agnos, m = self._modem(mocker, eg25)
    assert m._initialize() == agnos.State.INITIALIZING
    assert settings(eg25.sent) == ["AT+QSIMDET=0,0", "AT+QSIMSTAT=0", "AT+CFUN=1,1"]
    eg25.port = True
    assert m._initialize() == agnos.State.SEARCHING
    assert eg25.simstat == "0,1" and eg25.resets == 1

  def test_each_on_its_own(self, mocker):
    # TOP (B-84): auto-connect went only with usbnet, the SIM reports never: left on for good. Neither takes a reset
    for eg25, expected in ((FakeEG25(autoconnect="1"), ['AT+QCFG="qcautoconnect",0']), (FakeEG25(simstat="1,0"), ["AT+QSIMSTAT=0"])):
      agnos, m = self._modem(mocker, eg25)
      assert m._initialize() == agnos.State.INITIALIZING, expected  # read back on the next pass
      assert m._initialize() == agnos.State.SEARCHING, expected
      assert settings(eg25.sent) == expected and eg25.resets == 0, (expected, eg25.sent)

  def test_reset_not_seen(self, mocker):
    # TOP (B-82): AT+CFUN refused (or no answer): what was written read back as 0 on the next pass, and the modem ran
    # on with SIM detection (it takes a reset), never reset again: no SIM, the identity read retried for good
    eg25 = FakeEG25(simdet="1,0", resets_ok=False)
    agnos, m = self._modem(mocker, eg25)
    assert m._initialize() == agnos.State.INITIALIZING
    assert m._initialize() == agnos.State.INITIALIZING  # the reset again, not a read that says it's clean
    assert settings(eg25.sent) == ["AT+QSIMDET=0,0", "AT+CFUN=1,1", "AT+CFUN=1,1"]
    assert "AT+QSIMDET?" not in eg25.sent[eg25.sent.index("AT+CFUN=1,1"):]
    eg25.resets_ok = True
    assert m._initialize() == agnos.State.INITIALIZING
    eg25.port = True
    assert m._initialize() == agnos.State.SEARCHING
    assert eg25.resets == 1 and m.S["iccid"]

  def test_reset_never_seen(self, mocker):
    # a modem that never resets: RESTORE_TRIES tries in all, then on as AGNOS
    eg25 = FakeEG25(simdet="1,0", resets_ok=False)
    agnos, m = self._modem(mocker, eg25)
    for _ in range(svc.RESTORE_TRIES + 3):
      assert m._initialize() == agnos.State.INITIALIZING
    assert eg25.sent.count("AT+CFUN=1,1") == svc.RESTORE_TRIES

  def test_no_answer_isnt_clean(self, mocker):
    # TOP (B-84): usbnet that didn't answer was taken for off: on with ECM, its USB Ethernet with the default route
    eg25 = FakeEG25(usbnet="1", silent=('AT+QCFG="usbnet"',))
    agnos, m = self._modem(mocker, eg25)
    assert m._initialize() == agnos.State.INITIALIZING
    assert "AT+CGSN" not in eg25.sent and settings(eg25.sent) == []  # read again, not on
    eg25.silent.clear()
    assert m._initialize() == agnos.State.INITIALIZING
    assert settings(eg25.sent) == ['AT+QCFG="usbnet",0', "AT+CFUN=1,1"]

  def test_never_answers(self, mocker):
    # one that never answers: read again a few times, then on as AGNOS, and not held up on every pass after that
    eg25 = FakeEG25(silent=("AT+QSIMSTAT?",))
    agnos, m = self._modem(mocker, eg25)
    for _ in range(svc.UNKNOWN_TRIES):
      assert m._initialize() == agnos.State.INITIALIZING
    assert m._initialize() == agnos.State.SEARCHING
    assert eg25.resets == 0

  def test_tries_again_once_clean(self, mocker):
    # TOP (B-84): the tries were never reset: what was left a second time (once undone) got what the first time left
    eg25 = FakeEG25(simdet="1,0")
    agnos, m = self._modem(mocker, eg25)
    assert m._initialize() == agnos.State.INITIALIZING
    eg25.port = True
    assert m._initialize() == agnos.State.SEARCHING
    eg25.simdet = eg25.active_simdet = "1,0"  # left again
    eg25.takes_it = False
    for _ in range(svc.RESTORE_TRIES + 2):
      m._initialize()
      eg25.port = True
    assert eg25.resets == 1 + svc.RESTORE_TRIES

  def _passes(self, m, eg25, n: int) -> None:
    for _ in range(n):
      m._do_initializing()
      if not eg25.port:
        m._do_initializing()  # gone for the reset
        eg25.port = True

  def test_tries_again_after_the_modem_came_back(self, mocker):
    # TOP (B-84): a bad stretch that used the tries up left it for good. The modem back on USB by itself is a new start,
    # its coming back from our own reset isn't
    eg25 = FakeEG25(simdet="1,0", takes_it=False)
    agnos, m = self._modem(mocker, eg25)
    mocker.patch.object(svc.glob, "glob", side_effect=lambda p: ["/dev/ttyUSB2", "/dev/ttyUSB3"] if eg25.port else [])
    self._passes(m, eg25, svc.RESTORE_TRIES + 3)
    assert eg25.resets == svc.RESTORE_TRIES
    eg25.port = False  # off USB and back, by itself
    m._do_initializing()
    eg25.port, eg25.takes_it = True, True
    self._passes(m, eg25, 2)
    assert eg25.resets == svc.RESTORE_TRIES + 1 and eg25.simdet == "0,0"
    assert m._do_initializing() == agnos.State.SEARCHING

  def _main(self, mocker, run=None, init=None, load=None):
    idle = mocker.patch.object(svc, "_idle", side_effect=SystemExit)
    signals = mocker.patch.object(svc.signal, "signal")
    stopped = []

    class FakeModem:
      def __init__(self):
        self.running = True
        if init:
          raise init

      def run(self):
        if run:
          raise run

      def stop(self):
        stopped.append(True)

    mocker.patch.object(svc, "load_agnos_modem", side_effect=load)
    mocker.patch.object(svc, "make_modem", return_value=FakeModem)
    try:
      svc.main(AGNOS_20_8)
    except SystemExit:
      pass
    return idle, signals, stopped

  def test_doesnt_load_or_start(self, mocker):
    # TOP (B-85): it exited, systemd started it again, and so on, rather than leave the modem as it is
    for kw in ({"load": ImportError("no module named serial")}, {"init": OSError("no /dev/shm")}):
      idle, _, stopped = self._main(mocker, **kw)
      assert "it didn't start" in idle.call_args[0][1][0], kw
      assert stopped == []

  def test_run_fails(self, mocker):
    # TOP (B-85): no stop: pppd and its routes left
    idle, signals, stopped = self._main(mocker, run=RuntimeError("boom"))
    assert stopped == [True]
    assert "it failed: RuntimeError('boom')" in idle.call_args[0][1][0]
    assert signals.call_args_list[-2:] == [mock.call(svc.signal.SIGINT, svc.signal.SIG_DFL),
                                           mock.call(svc.signal.SIGTERM, svc.signal.SIG_DFL)]

  def test_runs_and_stops(self, mocker):
    idle, _, stopped = self._main(mocker)
    assert stopped == [True]
    idle.assert_not_called()
