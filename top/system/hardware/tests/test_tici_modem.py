from itertools import pairwise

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
