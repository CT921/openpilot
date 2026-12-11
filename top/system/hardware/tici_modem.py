"""TOP: the comma three's IMEI, for registering.

A comma three registers with its IMEI: unlike a comma 3X/four it has no /persist/comma/dongle_id. AGNOS 20's
modem service publishes the IMEI in /dev/shm/modem only once it also has a SIM's ICCID, and the modem comes up
a while after boot, so registration waits for it, and without a SIM asks the modem itself.
"""
import fcntl
import os
import time
from collections.abc import Callable

AT_PORT = "/dev/modem_at0"
AT_LOCK = "/dev/shm/modem.lock"  # AGNOS's modem service and the LPA share the AT port through this
ASK_INTERVAL = 5.0


def valid_imei(s: str) -> bool:
  return s.isdigit() and 14 <= len(s) <= 17  # 3GPP TS 23.003


def imei_from_modem(timeout: float = 5.0) -> str:
  """AT+CGSN on the modem's AT port, holding its lock. "" if there's no modem or it didn't answer."""
  if not os.path.exists(AT_PORT):
    return ""
  from openpilot.common.esim.lpa import AtClient

  fd = os.open(AT_LOCK, os.O_CREAT | os.O_RDWR, 0o666)
  try:
    deadline = time.monotonic() + timeout
    while True:
      try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        break
      except BlockingIOError:
        if time.monotonic() > deadline:
          return ""
        time.sleep(0.1)
    client = AtClient(AT_PORT, 9600, timeout)
    try:
      lines = client.query("AT+CGSN")
    finally:
      client.close()
  except (OSError, RuntimeError, TimeoutError):
    return ""
  finally:
    os.close(fd)
  return next((line for line in lines if valid_imei(line)), "")


def wait_for_imei(published: Callable[[], str], timeout: float, ask: Callable[[], str] = imei_from_modem,
                  sleep: Callable[[float], None] = time.sleep) -> str:
  """The IMEI the modem service published, else the modem's own answer, within timeout. "" if neither came."""
  start = time.monotonic()
  next_ask = start
  while True:
    if valid_imei(imei := published() or ""):
      return imei
    if time.monotonic() >= next_ask:
      if valid_imei(imei := ask()):
        return imei
      next_ask = time.monotonic() + ASK_INTERVAL
    if time.monotonic() - start >= timeout:
      return ""
    sleep(1)
