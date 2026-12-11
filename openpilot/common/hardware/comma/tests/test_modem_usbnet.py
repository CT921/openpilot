from openpilot.common.test import OpenpilotTestCase
from openpilot.common.hardware.comma import modem
from openpilot.common.hardware.comma.modem import Modem, State

QUERIES = ('AT+QCFG="usbnet"', "AT+QSIMDET?")


class FakeModem(Modem):
  """the AT channel of an EG25 whose "usbnet" is `usbnet` and whose SIM detection (AT+QSIMDET) is `simdet`"""

  def __init__(self, usbnet: str | None, simdet: str | None = "0,0", takes_it: bool = True):
    super().__init__()
    self.usbnet = usbnet
    self.simdet = simdet
    self.takes_it = takes_it
    self.sent: list[str] = []

  def _at(self, cmd):
    self.sent.append(cmd)
    if cmd == 'AT+QCFG="usbnet"':
      return [] if self.usbnet is None else [f'+QCFG: "usbnet",{self.usbnet}']
    if cmd == "AT+QSIMDET?":
      return [] if self.simdet is None else [f"+QSIMDET: {self.simdet}"]
    if self.takes_it and cmd.startswith('AT+QCFG="usbnet",'):
      self.usbnet = cmd.split(",")[-1]
    if self.takes_it and cmd.startswith("AT+QSIMDET="):
      self.simdet = cmd.split("=", 1)[1]
    return []

  def changes(self) -> list[str]:
    return [c for c in self.sent if c not in QUERIES]


class TestModemUsbnet(OpenpilotTestCase):
  """TOP: AGNOS 20 leaves a comma three's EG25 in ECM mode with SIM detection on, this branch undoes both"""

  def _env(self, mocker, tici: bool):
    mocker.patch.object(modem.os, "environ", {"TICI_HW": "1"} if tici else {})

  def test_ecm_goes_back_to_qmi(self, mocker):
    self._env(mocker, tici=True)
    m = FakeModem("1")
    assert not m._restore_tici_modem()
    assert m.changes() == ['AT+QCFG="usbnet",0', 'AT+QCFG="qcautoconnect",0', "AT+CFUN=1,1"]
    assert m.usbnet == "0"

  def test_sim_detect_goes_off(self, mocker):
    # what a comma three came back from AGNOS 20.7 with: QMI, but every SIM read +CME ERROR: 13
    self._env(mocker, tici=True)
    m = FakeModem("0", simdet="1,0")
    assert not m._restore_tici_modem()
    assert m.changes() == ["AT+QSIMDET=0,0", "AT+CFUN=1,1"]
    assert m.simdet == "0,0"

  def test_both_in_one_reset(self, mocker):
    self._env(mocker, tici=True)
    m = FakeModem("1", simdet="1,1")
    assert not m._restore_tici_modem()
    assert m.changes() == ['AT+QCFG="usbnet",0', 'AT+QCFG="qcautoconnect",0', "AT+QSIMDET=0,1", "AT+CFUN=1,1"]

  def test_nothing_to_undo(self, mocker):
    self._env(mocker, tici=True)
    m = FakeModem("0")
    assert m._restore_tici_modem()
    assert m.changes() == []

  def test_tried_once(self, mocker):
    # a modem that doesn't take it isn't reset on every pass
    self._env(mocker, tici=True)
    m = FakeModem("1", simdet="1,0", takes_it=False)
    assert not m._restore_tici_modem()
    sent = len(m.sent)
    assert m._restore_tici_modem()
    assert len(m.sent) == sent

  def test_unknown_or_not_tici(self, mocker):
    self._env(mocker, tici=True)
    m = FakeModem(None, simdet=None)  # no answer: not ready, or a modem without them
    assert m._restore_tici_modem()
    assert m.changes() == []
    self._env(mocker, tici=False)
    m = FakeModem("1", simdet="1,0")  # the comma 3X/four: not ours to change
    assert m._restore_tici_modem()
    assert m.sent == []

  def test_not_ready_is_asked_again(self, mocker):
    # an unanswered query doesn't use up the one try
    self._env(mocker, tici=True)
    m = FakeModem(None, simdet=None)
    assert m._restore_tici_modem()
    m.usbnet, m.simdet = "0", "1,0"
    assert not m._restore_tici_modem()
    assert "AT+QSIMDET=0,0" in m.sent

  def test_before_the_identity_read(self, mocker):
    # without a SIM the identity read never finishes, so the undo has to come first
    self._env(mocker, tici=True)
    mocker.patch.object(modem.os.path, "exists", return_value=True)
    mocker.patch.object(modem.subprocess, "run")
    m = FakeModem("0", simdet="1,0")
    mocker.patch.object(m, "_init_at_channel", return_value=True)
    read_identity = mocker.patch.object(m, "_read_identity")
    assert m._do_initializing() == State.INITIALIZING
    read_identity.assert_not_called()
    assert "AT+CFUN=1,1" in m.sent

  def test_tici_never_turns_sim_detect_on(self, mocker):
    self._env(mocker, tici=True)
    m = FakeModem("0")
    m._configure_modem("EG25GGBR07A08M2G")
    assert not [c for c in m.sent if c.startswith(("AT+QSIMDET=1", "AT+QSIMSTAT=1"))]
