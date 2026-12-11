#!/usr/bin/env python3
"""
TOP: "Flash Panda" in settings (run_flash_panda in openpilot/selfdrive/ui/layouts/settings/top_common.py).

Asks pandad.py to reflash the panda even if its firmware is up to date (PandaFlashRequest), stops ./pandad so that
pandad.py's loop gets to it, and waits for its answer (PandaFlashResult). Exits 0 only when pandad.py reflashed the
panda and it came back running the firmware we ship.
"""
import subprocess
import sys
import time

from openpilot.common.params import Params

FLASH_REQUEST = "PandaFlashRequest"  # the same names as in openpilot/selfdrive/pandad/pandad.py
FLASH_RESULT = "PandaFlashResult"
TIMEOUT = 120.  # s: pandad.py waits for the panda, flashes it (a few seconds over USB) and checks it


def stop_pandad() -> bool:
  """SIGINT to ./pandad (pandad.py's child): it closes the relay and exits, pandad.py loops and sees the request."""
  result = subprocess.run(["pkill", "-INT", "-f", "^./pandad$"], capture_output=True, text=True)
  return result.returncode == 0


def trigger_panda_flash(params=None, timeout: float = TIMEOUT) -> bool:
  params = params or Params()
  params.remove(FLASH_RESULT)
  params.put_bool(FLASH_REQUEST, True)
  print("Asked pandad to reflash the panda")
  if stop_pandad():
    print("Stopped ./pandad")
  else:
    print("./pandad isn't running, pandad.py takes the request when it gets to the panda")

  deadline = time.monotonic() + timeout
  while time.monotonic() < deadline:
    result = params.get(FLASH_RESULT)
    if result:
      if result == "ok":
        print("Panda reflashed")
        return True
      print(f"Flashing failed: {result}")
      return False
    time.sleep(0.5)

  params.remove(FLASH_REQUEST)
  print(f"No answer from pandad in {timeout:.0f} s")
  return False


if __name__ == "__main__":
  sys.exit(0 if trigger_panda_flash() else 1)
