import os
import tempfile
from itertools import pairwise

import openpilot.common.esim.lpa as lpa
import openpilot.common.serial as serial
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system.hardware import tici_modem
from openpilot.top.system.hardware.tici_modem import valid_imei, wait_for_imei

IMEI = "861536030196001"


class TestTiciModem(OpenpilotTestCase):
  """TOP: a comma three registers with its modem's IMEI, which comes up a while after boot"""

  def setup_method(self):
    self.t = 0.

  def _sleep(self, dt: float) -> None:
    self.t += dt

  def _wait(self, mocker, published, ask, timeout: float = 120.) -> str:
    mocker.patch.object(tici_modem.time, "monotonic", side_effect=lambda: self.t)
    return wait_for_imei(published, timeout, ask=ask, sleep=self._sleep)

  def test_valid_imei(self):
    assert valid_imei(IMEI)
    assert not valid_imei("")
    assert not valid_imei("OK")
    assert not valid_imei("12345")

  def test_published(self, mocker):
    asked: list[float] = []

    def ask() -> str:
      asked.append(self.t)
      return ""
    assert self._wait(mocker, lambda: IMEI, ask) == IMEI
    assert not asked

  def test_published_later(self, mocker):
    # AGNOS 20's modem service publishes the IMEI once the modem is up, with a SIM
    def published() -> str:
      return IMEI if self.t >= 30 else ""
    assert self._wait(mocker, published, lambda: "") == IMEI
    assert 30 <= self.t < 32

  def test_no_sim_asks_the_modem(self, mocker):
    # without a SIM the service never publishes it: the modem's own answer to AT+CGSN
    asks: list[float] = []

    def ask() -> str:
      asks.append(self.t)
      return IMEI if self.t >= 12 else ""
    assert self._wait(mocker, lambda: "", ask) == IMEI
    assert len(asks) >= 3
    assert all(b - a >= tici_modem.ASK_INTERVAL for a, b in pairwise(asks))

  def test_gives_up(self, mocker):
    assert self._wait(mocker, lambda: "", lambda: "", timeout=20.) == ""
    assert 20 <= self.t <= 21

  def test_no_modem(self, mocker):
    mocker.patch.object(tici_modem.os.path, "exists", return_value=False)
    assert tici_modem.imei_from_modem() == ""

  def test_published_raises(self, mocker):
    # TOP (B-83): out of registration
    def published() -> str:
      raise ValueError("half written")
    assert self._wait(mocker, published, lambda: IMEI) == IMEI

  def test_ask_raises(self, mocker):
    def ask() -> str:
      raise OSError("modem gone")
    assert self._wait(mocker, lambda: "", ask, timeout=20.) == ""
    assert 20 <= self.t <= 21


class FakePort:
  """The modem's AT port, on a fake clock: what it sends after AT+CGSN, then (if `forever`) that line without end"""

  def __init__(self, clock: list[float], answer: list[bytes], forever: bytes = b""):
    self.clock, self.answer, self.forever = clock, list(answer), forever
    self.written: list[bytes] = []
    self.closed = False
    self.pending = b""

  def __call__(self, port, baudrate=9600, timeout=None, **kw):  # as the Serial class
    self.timeout = timeout
    return self

  def __enter__(self):
    return self

  def __exit__(self, *a):
    self.close()

  def _next(self) -> bytes:
    self.clock[0] += 0.05
    if self.clock[0] > 60:
      raise AssertionError("still reading after 60 s")
    if self.answer:
      return self.answer.pop(0)
    if self.forever:
      return self.forever
    self.clock[0] += self.timeout or 0
    return b""

  def read(self, size=1):
    return self._next()

  def readline(self):
    # as a serial port's: one line, or what came before the timeout
    while b"\n" not in self.pending:
      chunk = self._next()
      if not chunk:
        line, self.pending = self.pending, b""
        return line
      self.pending += chunk
    line, _, self.pending = self.pending.partition(b"\n")
    return line + b"\n"

  def write(self, data):
    self.written.append(data)
    return len(data)

  def flush(self):
    pass

  def reset_input_buffer(self):
    pass

  def close(self):
    self.closed = True


class TestImeiFromModem(OpenpilotTestCase):
  """TOP (B-83): asking the modem itself, within its timeout whatever the port does"""

  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.clock = [0.]

  def teardown_method(self):
    self.tmp.cleanup()

  def _ask(self, mocker, port: FakePort, lock: str | None = None, timeout: float = 5.) -> str:
    mocker.patch.object(tici_modem.os.path, "exists", return_value=True)
    mocker.patch.object(tici_modem, "AT_LOCK", lock or os.path.join(self.tmp.name, "modem.lock"))
    mocker.patch.object(tici_modem.time, "monotonic", side_effect=lambda: self.clock[0])
    mocker.patch.object(serial, "Serial", port)
    mocker.patch.object(lpa, "Serial", port)  # what it used before
    return tici_modem.imei_from_modem(timeout)

  def test_answer(self, mocker):
    port = FakePort(self.clock, [f"\r\n{IMEI}\r\n\r\nOK\r\n".encode()])
    assert self._ask(mocker, port) == IMEI
    assert port.written == [b"AT+CGSN\r"] and port.closed

  def test_answer_in_pieces(self, mocker):
    # reports in front of it, and the IMEI cut in two between reads
    port = FakePort(self.clock, [b"+QIND: SMS DONE\r\n\r\n" + IMEI[:8].encode(), IMEI[8:].encode() + b"\r\n", b"\r\nOK\r\n"])
    assert self._ask(mocker, port) == IMEI

  def test_error(self, mocker):
    assert self._ask(mocker, FakePort(self.clock, [b"\r\n+CME ERROR: 10\r\n"])) == ""

  def test_silent(self, mocker):
    assert self._ask(mocker, FakePort(self.clock, [])) == ""
    assert self.clock[0] <= 5.5

  def test_reports_without_end(self, mocker):
    # TOP (B-83): each line came within the read timeout, so it never timed out, with the AT lock held
    port = FakePort(self.clock, [], forever=b"+QIND: \"csq\",20,99\r\n")
    assert self._ask(mocker, port, timeout=5.) == ""
    assert self.clock[0] <= 5.5 and port.closed

  def test_lock_cant_be_opened(self, mocker):
    # TOP (B-83): os.open raised, out of registration, for "" if there's no modem
    assert self._ask(mocker, FakePort(self.clock, []), lock="/proc/no/such/dir/modem.lock") == ""
