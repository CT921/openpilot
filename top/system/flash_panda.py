#!/usr/bin/env python3
"""
TOP: "Flash Panda" in settings (run_flash_panda in openpilot/selfdrive/ui/layouts/settings/top_common.py).

Asks pandad.py to reflash the panda even if its firmware is up to date (PandaFlashRequest, the time by which it has to
take it), stops ./pandad so that pandad.py's loop gets to it, and waits for it to be taken (PandaFlashResult "taken")
and for its answer (PandaFlashResult). Exits 0 only when pandad.py reflashed the panda and it came back running the
firmware we ship.
"""
import subprocess
import sys
import time

from openpilot.common.params import Params

FLASH_REQUEST = "PandaFlashRequest"  # the same names as in openpilot/selfdrive/pandad/pandad.py
OFFROAD = "IsOffroad"
FLASH_RESULT = "PandaFlashResult"
TAKEN = "taken"  # FLASH_RESULT while pandad.py works on the request
# TOP (B-67): the request is the time.monotonic() (CLOCK_MONOTONIC, the same in every process) by which pandad.py has
# to take it, and it drops one past that. Removing it when the wait ran out raced with pandad.py having just read it:
# the button said it failed and the flash went on
TAKE_TIMEOUT = 60.  # s for pandad.py to take it: at the top of its loop once ./pandad stopped
TAKE_GRACE = 2.  # s more for TAKEN to show up: pandad.py takes it before the time only
TIMEOUT = 120.  # s from TAKEN to the answer: pandad.py waits for the panda, flashes it (a few seconds over USB), checks it
IGNITION_WAIT = 1.  # s for a pandaStates (10 Hz)


def flash_allowed(offroad: bool, ignition: bool) -> bool:
  """the settings' Flash Panda button: with the car off (TOP, F-11). Offroad alone isn't that: forced offroad, or
  before onroad starts, the car can be on, even driving, and the flash takes the panda off the car"""
  return offroad and not ignition


def stop_pandad() -> bool:
  """SIGINT to ./pandad (pandad.py's child): it closes the relay and exits, pandad.py loops and sees the request."""
  result = subprocess.run(["pkill", "-INT", "-f", "^./pandad$"], capture_output=True, text=True)
  return result.returncode == 0


def read_ignition(wait: float = IGNITION_WAIT) -> bool | None:
  """TOP (B-67): the ignition as pandad publishes it (pandaStates, as the UI has it), None when it publishes none within
  wait: ./pandad isn't running and there's nothing to stop, pandad.py checks the panda itself before flashing"""
  import openpilot.cereal.messaging as messaging
  from openpilot.cereal import log

  sm = messaging.SubMaster(["pandaStates"])
  deadline = time.monotonic() + wait
  while time.monotonic() < deadline:
    sm.update(100)
    if sm.updated["pandaStates"]:
      states = [s for s in sm["pandaStates"] if s.pandaType != log.PandaState.PandaType.unknown]
      if states:
        return any(s.ignitionLine or s.ignitionCan for s in states)
  return None


def wait_for_result(params, deadline: float, skip: tuple[str, ...] = ()) -> str | None:
  while time.monotonic() < deadline:
    result = params.get(FLASH_RESULT)
    if result and result not in skip:
      return result
    time.sleep(0.5)
  return None


def trigger_panda_flash(params=None, timeout: float = TIMEOUT, take_timeout: float = TAKE_TIMEOUT) -> bool:
  params = params or Params()
  # TOP (F-11): only with the car off. Stopping ./pandad alone drops the relay (no steering, no CAN), so it's checked
  # here, before that, and again in pandad.py. TOP (B-67): the ignition too, it was offroad only: forced offroad, the
  # car started after the button, the dialog still open
  if not flash_allowed(params.get_bool(OFFROAD), bool(read_ignition())):
    print("Not flashing the panda with the car on")
    return False
  params.remove(FLASH_RESULT)
  take_by = time.monotonic() + take_timeout
  params.put(FLASH_REQUEST, take_by)
  print("Asked pandad to reflash the panda")
  if stop_pandad():
    print("Stopped ./pandad")
  else:
    print("./pandad isn't running, pandad.py takes the request when it gets to the panda")

  result = wait_for_result(params, take_by + TAKE_GRACE)
  if result is None:
    if params.get(FLASH_REQUEST) == take_by:
      params.remove(FLASH_REQUEST)  # tidying up: past its time pandad.py drops it anyway
    print(f"pandad didn't take the request in {take_timeout:.0f} s")
    return False
  if result == TAKEN:
    result = wait_for_result(params, time.monotonic() + timeout, skip=(TAKEN,))
    if result is None:
      print(f"pandad took the request, no answer in {timeout:.0f} s")
      return False

  if result == "ok":
    print("Panda reflashed")
    return True
  print(f"Flashing failed: {result}")
  return False


if __name__ == "__main__":
  sys.exit(0 if trigger_panda_flash() else 1)
