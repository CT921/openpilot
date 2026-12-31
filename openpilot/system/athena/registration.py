#!/usr/bin/env python3
import time
import json
import jwt
from typing import cast
from pathlib import Path

from datetime import datetime, timedelta, UTC
from openpilot.common.api import api_get, get_key_pair
from openpilot.common.params import Params
from openpilot.common.spinner import Spinner
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.common.hardware import HARDWARE, PC
from openpilot.common.hardware.hw import Paths
from openpilot.common.swaglog import cloudlog
import os


UNREGISTERED_DONGLE_ID = "UnregisteredDevice"
# TOP: a comma three registers with its IMEI, and its modem comes up a while after boot (see top/system/hardware/tici_modem.py)
# On a retry (every start until it registers) the waits are short, so a comma three without a modem or a network
# doesn't hold up every drive
TICI_IMEI_TIMEOUT = 120.
TICI_IMEI_RETRY_TIMEOUT = 20.
# TOP: the server's answer isn't waited for without end (upstream's does). On any device: a start without internet gives up and
# remembers it (GAVE_UP), the next ones wait less. It wasn't kept: every one without internet waited the first one's time
# No try starts after it, and it isn't slept past; the last one has at least LAST_TRY_TIMEOUT to connect, and to answer
API_TIMEOUT = 60.
RETRY_API_TIMEOUT = 10.
TRY_TIMEOUT = 5.
LAST_TRY_TIMEOUT = 2.
GAVE_UP = "RegistrationGaveUp"

def is_registered_device() -> bool:
  dongle = Params().get("DongleId")
  return dongle not in (None, UNREGISTERED_DONGLE_ID)


def register(show_spinner=False) -> str | None:
  """
  All devices built since March 2024 come with all
  info stored in /persist/. This is kept around
  only for devices built before then.

  With a backend update to take serial number instead
  of dongle ID to some endpoints, this can be removed
  entirely.
  """
  params = Params()

  dongle_id: str | None = params.get("DongleId")
  # TOP: a comma three that couldn't register (no IMEI yet, e.g. AGNOS 20 before the USB hub fix) tries again every start
  tici = not PC and HARDWARE.get_device_type() == "tici"
  tici_again = tici and dongle_id == UNREGISTERED_DONGLE_ID
  retrying = tici_again or params.get_bool(GAVE_UP)
  if tici_again:
    dongle_id = None
  if dongle_id is None and Path(Paths.persist_root()+"/comma/dongle_id").is_file():
    # not all devices will have this; added early in comma 3X production (2/28/24)
    with open(Paths.persist_root()+"/comma/dongle_id") as f:
      dongle_id = f.read().strip()

  # Create registration token, in the future, this key will make JWTs directly
  jwt_algo, private_key, public_key = get_key_pair()

  if not public_key:
    dongle_id = UNREGISTERED_DONGLE_ID
    cloudlog.warning("missing public key")
  elif dongle_id is None:
    if show_spinner:
      spinner = Spinner()
      spinner.update("registering device")

    # LITE units have no modem (no IMEI), so they can't register
    if os.getenv("LITE"):
      if show_spinner:
        spinner.close()
      params.put("DongleId", UNREGISTERED_DONGLE_ID)
      return UNREGISTERED_DONGLE_ID

    # Block until we get the imei
    serial = HARDWARE.get_serial()
    start_time = time.monotonic()
    imei: str | None = None
    count = 0
    while imei is None:
      try:
        imei = HARDWARE.get_imei()
      except Exception:
        cloudlog.exception("Error getting imei, trying again...")
        count += 1
        if count > 10:
          # modem never answered, run unregistered instead of blocking boot
          if show_spinner:
            spinner.close()
          params.put("DongleId", UNREGISTERED_DONGLE_ID)
          return UNREGISTERED_DONGLE_ID
        time.sleep(1)

      if time.monotonic() - start_time > 60 and show_spinner:
        spinner.update(f"registering device - serial: {serial}, IMEI: {imei}")

    # TOP: get_imei() is "" until AGNOS 20's modem service has the IMEI and a SIM. never register a comma three without one.
    # The one an earlier start had, when the modem came up too late for it (tici_modem.py's keep_imei)
    if tici and not imei:
      from openpilot.top.system.hardware.tici_modem import kept_imei, wait_for_imei
      imei = kept_imei(params, serial)
    if tici and not imei:
      if show_spinner:
        spinner.update(f"registering device - serial: {serial}, waiting for the modem")
      imei = wait_for_imei(HARDWARE.get_imei, TICI_IMEI_RETRY_TIMEOUT if retrying else TICI_IMEI_TIMEOUT)
      if not imei:
        cloudlog.error("no IMEI from the modem, registering on the next start")
        if show_spinner:
          spinner.close()
        if not retrying:
          params.put("DongleId", UNREGISTERED_DONGLE_ID, block=True)
          set_offroad_alert("Offroad_UnregisteredHardware", True)
        return UNREGISTERED_DONGLE_ID

    backoff = 0
    deadline = time.monotonic() + (RETRY_API_TIMEOUT if retrying else API_TIMEOUT)
    while True:
      try:
        register_token = jwt.encode({'register': True, 'exp': datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)},
                                    cast(str, private_key), algorithm=jwt_algo)
        cloudlog.info("getting pilotauth")
        resp = api_get("v2/pilotauth/", method='POST', timeout=min(TRY_TIMEOUT, max(LAST_TRY_TIMEOUT, deadline - time.monotonic())),
                       imei=imei, imei2="", serial=serial, public_key=public_key, register_token=register_token)

        if resp.status_code in (402, 403):
          cloudlog.info(f"Unable to register device, got {resp.status_code}")
          dongle_id = UNREGISTERED_DONGLE_ID
        else:
          dongleauth = json.loads(resp.text)
          dongle_id = dongleauth["dongle_id"]
        break
      except NotImplementedError:
        # dependency issues with PyJWT will hang the registration test in backoff loop otherwise
        raise
      except Exception:
        cloudlog.exception("failed to authenticate")
        backoff = min(backoff + 1, 15)
        time.sleep(max(0., min(backoff, deadline - time.monotonic())))

      if time.monotonic() >= deadline:
        cloudlog.error("no answer from the server, registering on the next start")
        if show_spinner:
          spinner.close()
        params.put_bool(GAVE_UP, True, block=True)
        return UNREGISTERED_DONGLE_ID

    if show_spinner:
      spinner.close()

  if dongle_id:
    params.put("DongleId", dongle_id, block=True)
    params.remove(GAVE_UP)
    if tici and dongle_id != UNREGISTERED_DONGLE_ID:
      from openpilot.top.system.hardware.tici_modem import IMEI_PARAM
      params.remove(IMEI_PARAM)
    set_offroad_alert("Offroad_UnregisteredHardware", (dongle_id == UNREGISTERED_DONGLE_ID) and not PC)
  return dongle_id


if __name__ == "__main__":
  print(register())
