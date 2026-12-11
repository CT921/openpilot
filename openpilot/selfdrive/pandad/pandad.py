#!/usr/bin/env python3
# simple pandad wrapper that updates the panda first
import os
import signal
import subprocess

from panda import Panda, PandaDFU
from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.common.hardware import HARDWARE
from openpilot.common.swaglog import cloudlog


PANDA_WAIT_TIMEOUT = 5 if HARDWARE.get_device_type() == "tici" else 1


def panda_ready() -> bool:
  """Is the panda up and running the firmware we ship?"""
  try:
    # a healthy panda answers on SPI within ~200ms of reset
    # TOP: the comma three's internal panda is on USB, which takes longer to enumerate after a reset
    if not Panda.wait_for_panda(None, timeout=PANDA_WAIT_TIMEOUT):
      cloudlog.warning("no panda found")
      return False
    with Panda(cli=False) as p:
      if p.bootstub:
        cloudlog.warning(f"panda stuck in bootstub, version {p.get_version()}")
        return False
      if not p.up_to_date():
        cloudlog.warning(f"panda firmware out of date, version {p.get_version()}")
        return False
      return True
  except Exception:
    # e.g. SPI protocol mismatch with old firmware
    cloudlog.exception("pandad.panda_check_failed")
    return False


def flash_usb_pandas(force: bool = False) -> bool:
  """TOP: update the comma three's USB pandas from their bootstub, the way pandad did before #39089.

  With the car on, the GPIOs don't put the comma three's dos panda (F4, on USB) in the ST bootloader: in READY,
  TOP01130 (AGNOS 20.8) and TOP01120 both failed every retry with "panda didn't enter DFU" (the relay clicking
  at each reset), with the car off the same panda entered DFU. Its app jumps to the bootstub on request instead, which
  worked in READY, and the bootstub writes the new app. A bootstub that can't start the new app switches to
  the ST bootloader itself to rewrite both, which may hit the same problem with the car on. False when there's
  no USB panda, e.g. it doesn't come up at all. force: flash up-to-date pandas too ("Flash Panda" in settings).
  """
  serials = Panda.usb_list()
  if not serials:
    return False
  for serial in serials:
    with Panda(serial, cli=False) as p:
      if not force and not p.bootstub and p.up_to_date():
        continue
      cloudlog.warning(f"flashing panda {serial} over USB, version {p.get_version()}")
      p.flash()
      if p.bootstub:
        cloudlog.warning(f"panda {serial} not booting after flashing, recovering from its bootstub")
        assert p.recover(), "panda didn't enter DFU from its bootstub"
  return True


def flash_panda(force: bool = False) -> None:
  """Reflash bootstub + app from the ST bootloader. Works from any state the panda can be in."""
  cloudlog.warning("flashing panda")
  # TOP: keep through upstream merges, the comma three's dos panda can't enter DFU with the car on (see flash_usb_pandas)
  if HARDWARE.get_device_type() == "tici" and flash_usb_pandas(force):
    cloudlog.warning("done flashing panda")
    return
  HARDWARE.recover_internal_panda()
  assert Panda.wait_for_dfu(None, timeout=5), "panda didn't enter DFU"
  with PandaDFU(None) as dfu:
    dfu.recover()

  assert Panda.wait_for_panda(None, timeout=5), "panda didn't boot into bootstub"
  with Panda(cli=False) as p:
    p.flash()
  cloudlog.warning("done flashing panda")


# TOP: "Flash Panda" in settings (top/system/flash_panda.py) sets FLASH_REQUEST and stops ./pandad; this reflashes
# even an up-to-date panda and answers in FLASH_RESULT
FLASH_REQUEST = "PandaFlashRequest"
FLASH_RESULT = "PandaFlashResult"


def forced_flash(params) -> None:
  params.remove(FLASH_REQUEST)  # once, even if it fails: the button asks again
  try:
    flash_panda(force=True)
    assert panda_ready(), "panda not ready after flashing"
  except Exception as e:
    params.put(FLASH_RESULT, f"{type(e).__name__}: {e}")
    raise
  params.put(FLASH_RESULT, "ok")


def main() -> None:
  # signal pandad to close the relay and exit
  def signal_handler(signum, frame):
    cloudlog.info(f"Caught signal {signum}, exiting")
    nonlocal do_exit
    do_exit = True
    if process is not None:
      process.send_signal(signal.SIGINT)

  process = None
  do_exit = False
  signal.signal(signal.SIGINT, signal_handler)

  # check health for lost heartbeat
  try:
    for s in Panda.list():
      with Panda(s) as p:
        health = p.health()
        if p.is_internal() and health["heartbeat_lost"]:
          Params().put_bool("PandaHeartbeatLost", True, block=True)
          cloudlog.event("heartbeat lost", deviceState=health)
  except Exception:
    cloudlog.exception("pandad.uncaught_exception")

  params = Params()
  count = 0
  while not do_exit:
    try:
      cloudlog.event("pandad.flash_and_connect", count=count)
      count += 1

      HARDWARE.reset_internal_panda()
      if params.get_bool(FLASH_REQUEST):
        forced_flash(params)
      elif not panda_ready():
        flash_panda()
        assert panda_ready(), "panda not ready after flashing"

      # run real pandad
      os.environ['MANAGER_DAEMON'] = 'pandad'
      process = subprocess.Popen(["./pandad"], cwd=os.path.join(BASEDIR, "openpilot/selfdrive/pandad"))
      process.wait()
    except Exception:
      cloudlog.exception("pandad.uncaught_exception")


if __name__ == "__main__":
  main()
