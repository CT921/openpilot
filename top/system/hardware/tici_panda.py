"""TOP: the comma three's internal panda (dos: F4, on USB behind a hub), flashed by pandad.py. Only for the comma three:
here rather than in panda, which every device loads"""
import os
import time

from panda import Panda, PandaDFU
from panda.python.usb import PandaUsbHandle

from openpilot.common.gpio import gpio_init, gpio_set
from openpilot.common.hardware.comma.pins import GPIO
from openpilot.common.swaglog import cloudlog
from openpilot.common.utils import sudo_write

# the internal panda and the modem sit behind a USB hub, 1-1 on this root hub
USB_ROOT = "/sys/bus/usb/devices/usb1"
USB_HUB = "/sys/bus/usb/devices/1-1"
USB_TIMEOUT = 10  # s, for the panda (or its DFU) to show up on USB after a hub reset, on entering DFU, on leaving it

NO_HW_TYPE = b"\xff\x00\xc1\x3e\xde\xad\xd0\x0d"  # what a bootstub without the hw type request (0xc1, March 2023) answers


class TiciPanda(Panda):
  def is_untyped_bootstub(self) -> bool:
    """a bootstub from before August 2021 has its hw type neither in 0xc1 nor in bcdDevice: the first comma threes'"""
    return bool(self.bootstub and isinstance(self._handle, PandaUsbHandle) and self._handle.bootstub_hw_type is None and
                bytes(super().get_type() or b"").startswith(NO_HW_TYPE))

  def get_type(self):
    # flash() updates the app over USB from such a bootstub then, without DFU
    return self.HW_TYPE_DOS if self.is_untyped_bootstub() else super().get_type()

  @staticmethod
  def wait_for_dfu(dfu_serial: str | None, timeout: int | None = None) -> bool:
    """on USB alone, for recover() too. ST's bootloader stays on the first interface it hears from: Panda's looks on SPI as
    well, and before the panda's USB is up that keeps it off USB, "panda didn't enter DFU" (found by sunnypilot, which
    waits 3 s)"""
    end = None if timeout is None else time.monotonic() + timeout
    while True:
      dfu_list = PandaDFU.usb_list()
      if dfu_serial in dfu_list or (dfu_serial is None and dfu_list):
        return True
      if end is not None and time.monotonic() >= end:
        return False
      time.sleep(0.1)


def untyped_bootstub(serial: str) -> bool:
  """is this one in a bootstub that doesn't say its type"""
  try:
    with TiciPanda(serial, cli=False) as p:
      return p.is_untyped_bootstub()
  except Exception:
    cloudlog.exception(f"pandad: couldn't ask panda {serial} for its bootstub")
    return False


def wait_for_usb_panda(timeout: float) -> bool:
  end = time.monotonic() + timeout
  while not Panda.usb_list():
    if time.monotonic() >= end:
      return False
    time.sleep(0.1)
  return True


def reset_usb_hub() -> bool:
  """without its USB hub there's neither the panda nor its DFU on USB (nor the modem): reset the hub, and keep the root hub
  awake, asleep it can miss the hub showing up (as sunnypilot does). False with the hub there. It doesn't raise: DFU is
  still to be tried after it"""
  if os.path.exists(USB_HUB):
    return False
  cloudlog.warning("USB hub not found, resetting it")
  try:
    sudo_write("on", f"{USB_ROOT}/power/control")
  except OSError:
    # not there, or it doesn't take it: the hub may show up all the same
    cloudlog.exception("couldn't keep the USB root hub awake")
  _pulse_hub_reset()
  return True


def _pulse_hub_reset() -> None:
  gpio_init(GPIO.HUB_RST_N, True)
  gpio_set(GPIO.HUB_RST_N, False)
  time.sleep(0.2)
  gpio_set(GPIO.HUB_RST_N, True)


class StuckHub:
  """the hub is there, but neither the panda nor its DFU showed up: its port to the panda may be stuck, which resetting the
  panda again and again doesn't help. Only a reboot reset the hub then"""
  was_reset = False

  @classmethod
  def reset(cls) -> bool:
    """once for each start of pandad: the modem is behind it as well, and goes down with it"""
    if cls.was_reset or not os.path.exists(USB_HUB):
      return False
    cls.was_reset = True
    cloudlog.warning("no panda behind the USB hub, resetting the hub")
    _pulse_hub_reset()
    return True
