import subprocess
import tempfile
from pathlib import Path

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system.hardware import tici_modem_service as svc

# AGNOS 20.8's /usr/comma/modem.py as it is (commaai/agnos-builder 65b6cbf), what the service runs on the device
AGNOS_20_8 = str(Path(__file__).parent / "agnos_20.8_modem.py.txt")
# what AGNOS's own services leave on a comma three: 20.8 SIM detection, 20.7 also ECM
NEVER = ('AT+QCFG="usbnet",1', 'AT+QCFG="qcautoconnect",1', "AT+QSIMDET=1,0", "AT+QSIMSTAT=1")


def settings(sent: list[str]) -> list[str]:
  """the modem settings changed, and resets"""
  return [c for c in sent if c.startswith(("AT+QCFG=", "AT+QSIMDET=", "AT+QSIMSTAT=", "AT+CFUN=")) and "," in c]


class FakeEG25:
  """A comma three's EG25 behind its AT port. With SIM detection on, the SIM reads as removed"""

  def __init__(self, usbnet: str = "0", autoconnect: str = "0", simdet: str = "0,0", takes_it: bool = True):
    self.cfg = {'"usbnet"': usbnet, '"qcautoconnect"': autoconnect}
    self.simdet = simdet
    self.takes_it = takes_it
    self.port = True  # the AT port, gone while the modem resets
    self.sent: list[str] = []
    self.resets = 0

  def sim(self) -> bool:
    return self.simdet.split(",")[0] == "0"

  def __call__(self, cmd: str) -> list[str]:
    self.sent.append(cmd)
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
    if cmd == "AT+CFUN=1,1":
      self.resets += 1
      self.port = False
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
