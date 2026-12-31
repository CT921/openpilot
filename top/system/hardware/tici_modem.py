"""TOP: the comma three's IMEI, for registering.

A comma three registers with its IMEI: unlike a comma 3X/four it has no /persist/comma/dongle_id. AGNOS 20's
modem service publishes the IMEI in /dev/shm/modem only once it also has a SIM's ICCID, and the modem comes up
a while after boot, so registration waits for it, and without a SIM asks the modem itself. Not for long, the drive waits too:
one that comes up later than that every time never registered. Its IMEI is kept once it's there (keep_imei, from hardwared), and
the next start registers with that.
"""
import fcntl
import os
import time
from collections.abc import Callable

from openpilot.common.params import Params

AT_PORT = "/dev/modem_at0"
AT_LOCK = "/dev/shm/modem.lock"  # AGNOS's modem service and the LPA share the AT port through this
ASK_INTERVAL = 5.0
IMEI_PARAM = "TiciImei"
KEEP_TIMEOUT = 15 * 60.
KEEP_ASK_INTERVAL = 30.0  # the modem service needs the AT port as well


def valid_imei(s: str) -> bool:
  return s.isdigit() and 14 <= len(s) <= 17  # 3GPP TS 23.003


def at_query(port: str, cmd: str, timeout: float) -> list[str]:
  """cmd's answer, the lines before OK, within timeout however much else the port sends. TOP (B-83): AtClient waits up to
  its timeout for each line, so a port that keeps sending (unsolicited reports) never timed it out, with the AT lock held
  (the modem service waited too) and registration stuck at boot. RuntimeError for an error answer, TimeoutError"""
  from openpilot.common.serial import Serial

  deadline = time.monotonic() + timeout
  with Serial(port, baudrate=9600, timeout=0.1) as s:
    s.reset_input_buffer()
    s.write((cmd + "\r").encode("ascii"))
    s.flush()
    lines: list[str] = []
    buf = b""
    while time.monotonic() < deadline:
      buf += s.read(256)  # what came in 0.1 s: lines are split here, a read that ends mid line doesn't cut one in two
      *done, buf = buf.split(b"\n")
      for raw in done:
        line = raw.decode(errors="ignore").strip()
        if not line or line == cmd:  # blank, or the echo
          continue
        if line == "OK":
          return lines
        if line == "ERROR" or line.startswith("+CME ERROR"):
          raise RuntimeError(f"{cmd}: {line}")
        lines.append(line)
  raise TimeoutError(f"{cmd}: no answer in {timeout} s")


def imei_from_modem(timeout: float = 5.0) -> str:
  """AT+CGSN on the modem's AT port, holding its lock: at most timeout for the lock, as long for the answer. "" if
  there's no modem or it didn't answer."""
  if not os.path.exists(AT_PORT):
    return ""
  fd = None
  try:
    # TOP (B-83): in here, so a lock that can't be opened is "" as well (it raised, out of registration)
    fd = os.open(AT_LOCK, os.O_CREAT | os.O_RDWR, 0o666)
    deadline = time.monotonic() + timeout
    while True:
      try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        break
      except BlockingIOError:
        if time.monotonic() > deadline:
          return ""
        time.sleep(0.1)
    lines = at_query(AT_PORT, "AT+CGSN", timeout)
  except (OSError, RuntimeError, TimeoutError):
    return ""
  finally:
    if fd is not None:
      os.close(fd)
  return next((line for line in lines if valid_imei(line)), "")


def _imei_or_nothing(get: Callable[[], str]) -> str:
  # TOP (B-83): a read that fails (/dev/shm/modem half written, the modem gone) is no IMEI yet: it went out of registration
  try:
    return get() or ""
  except Exception:
    return ""


def kept_imei(params: Params, serial: str) -> str:
  """kept on the device with this serial number: not another's, whose params were copied here"""
  kept = params.get(IMEI_PARAM)
  if not isinstance(kept, dict) or not serial or kept.get("serial") != serial:
    return ""
  imei = str(kept.get("imei"))
  return imei if valid_imei(imei) else ""


def keep_imei(params: Params, published: Callable[[], str], serial: str) -> None:
  """A comma three that isn't registered: the IMEI for its next start, once the modem has it. In a thread of hardwared's.
  Asked at every start until it registers, which drops it: another modem's isn't kept"""
  imei = wait_for_imei(published, KEEP_TIMEOUT, ask_interval=KEEP_ASK_INTERVAL)
  if imei and imei != kept_imei(params, serial):
    params.put(IMEI_PARAM, {"serial": serial, "imei": imei}, block=True)


def wait_for_imei(published: Callable[[], str], timeout: float, ask: Callable[[], str] = imei_from_modem,
                  sleep: Callable[[float], None] = time.sleep, ask_interval: float = ASK_INTERVAL) -> str:
  """The IMEI the modem service published, else the modem's own answer, within timeout (an ask still going then takes
  at most 2 x imei_from_modem's). "" if neither came."""
  start = time.monotonic()
  next_ask = start
  while True:
    if valid_imei(imei := _imei_or_nothing(published)):
      return imei
    if time.monotonic() >= next_ask:
      if valid_imei(imei := _imei_or_nothing(ask)):
        return imei
      next_ask = time.monotonic() + ask_interval
    if time.monotonic() - start >= timeout:
      return ""
    sleep(1)
