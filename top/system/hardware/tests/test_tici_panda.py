"""TOP: the comma three's internal panda (dos, F4, on USB behind a hub): its first bootstubs, DFU, the hub"""
import struct
import tempfile
import unittest
from unittest import mock

from panda import McuType, Panda, PandaDFU
from panda.python.usb import PandaUsbHandle
from openpilot.common.hardware.comma import hardware as comma_hardware
from openpilot.common.hardware.comma.hardware import HardwareComma
from openpilot.selfdrive.pandad import pandad
from openpilot.top.system.hardware import tici_panda
from openpilot.top.system.hardware.tici_panda import TiciPanda

SERIAL = "0123456789abcdef01234567"


class FakeBootstub:
  """a bootstub's flasher (panda/board/flasher.h) at the libusb handle"""
  def __init__(self, hw_type: bytes | None = None):
    self.hw_type = hw_type
    self.erased: list[int] = []
    self.written = b""
    self.requests: list[int] = []

  def controlRead(self, request_type, request, value, index, length, timeout=0):
    if request == 0xc1 and self.hw_type is not None:
      return self.hw_type
    if request == 0xd6:
      return b"v1.7.3-12345678-RELEASE"
    return struct.pack("4s4sI", bytes([0xff, 0xff if request == 0xb0 else 0, request, request ^ 0xff]), b"\xde\xad\xd0\x0d", 0)

  def controlWrite(self, request_type, request, value, index, data, timeout=0):
    self.requests.append(request)
    if request == 0xb2:
      self.erased.append(value)

  def bulkWrite(self, endpoint, data, timeout=0):
    self.written += data

  def close(self):
    pass


def make_panda(hw_type: bytes | None = None, bcd_hw_type: bytes | None = None, bootstub: bool = True, cls: type[Panda] = TiciPanda):
  p = cls.__new__(cls)
  bootstub_handle = FakeBootstub(hw_type)
  p._handle = PandaUsbHandle(bootstub_handle, bootstub_hw_type=bcd_hw_type)
  p._handle_open = True
  p._context = None
  p._serial = p._connect_serial = SERIAL
  p.bootstub = bootstub
  return p, bootstub_handle


class TestFirstBootstubs(unittest.TestCase):
  CODE = b"\x01\x02\x03\x04" * 0x4000  # 64 kB

  def _flash(self, p: Panda):
    with mock.patch.object(Panda, "up_to_date", return_value=False), mock.patch("os.path.isfile", return_value=True):
      p.flash(code=self.CODE, reconnect=False)

  def test_untyped(self):
    p, _ = make_panda()
    self.assertTrue(p.is_untyped_bootstub())
    self.assertEqual((p.get_type(), p.get_mcu_type(), p.is_internal()), (Panda.HW_TYPE_DOS, McuType.F4, True))
    self.assertEqual(p.get_dfu_serial(), PandaDFU.st_serial_to_dfu_serial(SERIAL, McuType.F4))

  def test_others_keep_their_type(self):
    for hw_type in Panda.SUPPORTED_DEVICES:
      for p, _ in (make_panda(hw_type), make_panda(hw_type, bootstub=False), make_panda(bcd_hw_type=hw_type)):  # bcdDevice: August 2021 on
        with self.subTest(hw_type=hw_type, bootstub=p.bootstub):
          self.assertFalse(p.is_untyped_bootstub())
          self.assertEqual(p.get_type(), hw_type)
    for p, _ in (make_panda(bcd_hw_type=b"\x08"), make_panda(bootstub=False)):  # a type we don't have, an app always says its own
      self.assertFalse(p.is_untyped_bootstub())
      self.assertNotIn(p.get_type(), Panda.SUPPORTED_DEVICES)

  def test_flashed_over_usb(self):
    p, bootstub = make_panda()
    self._flash(p)
    self.assertEqual(bootstub.erased, [1, 2, 3, 4])  # the app's sectors, 0 is the bootstub
    self.assertEqual(bootstub.written[:len(self.CODE)], self.CODE)
    self.assertNotIn(0xd1, bootstub.requests)  # no DFU, already in the bootstub

  def test_only_with_tici_panda(self):
    # elsewhere it can be a white, grey or black panda's
    with self.assertRaisesRegex(AssertionError, "Unknown HW"):
      self._flash(make_panda(cls=Panda)[0])


class TestDfuOnUsb(unittest.TestCase):
  """ST's bootloader stays on the first interface it hears from: SPI isn't looked at while the panda is to show up on USB"""

  def test_wait_for_dfu(self):
    with mock.patch.object(PandaDFU, "spi_list") as spi_list, mock.patch.object(PandaDFU, "list") as both:
      for dfu_serial, seen, found in ((None, ["dfu"], True), ("dfu", ["dfu"], True), ("dfu", ["other"], False), (None, [], False)):
        with self.subTest(dfu_serial=dfu_serial, seen=seen), mock.patch.object(PandaDFU, "usb_list", return_value=seen):
          self.assertEqual(TiciPanda.wait_for_dfu(dfu_serial, timeout=0), found)
      with mock.patch.object(PandaDFU, "usb_list", side_effect=[[], [], ["dfu"]]):  # it takes a moment
        self.assertTrue(TiciPanda.wait_for_dfu(None, timeout=5))
      spi_list.assert_not_called()
      both.assert_not_called()

  def test_recover(self):
    p, _ = make_panda(Panda.HW_TYPE_DOS)
    with mock.patch.object(Panda, "reset") as reset, mock.patch.object(PandaDFU, "usb_list", return_value=[]) as usb_list, \
         mock.patch.object(PandaDFU, "spi_list") as spi_list:
      self.assertFalse(p.recover(timeout=0))
    self.assertEqual(reset.call_args_list, [mock.call(enter_bootstub=True), mock.call(enter_bootloader=True)])
    usb_list.assert_called()
    spi_list.assert_not_called()


class TestUsbHub(unittest.TestCase):
  AWAKE = mock.call.write("on", "/sys/bus/usb/devices/usb1/power/control")
  PULSE = [mock.call.init(30, True), mock.call.set(30, False), mock.call.sleep(0.2), mock.call.set(30, True)]

  def _reset(self, hub: bool, write_error: Exception | None = None, reset=tici_panda.reset_usb_hub):
    calls = mock.Mock()
    calls.write.side_effect = write_error
    with mock.patch.object(tici_panda.os.path, "exists", side_effect=lambda p: hub and p == tici_panda.USB_HUB), \
         mock.patch.object(tici_panda, "sudo_write", calls.write), \
         mock.patch.object(tici_panda, "gpio_init", calls.init), mock.patch.object(tici_panda, "gpio_set", calls.set), \
         mock.patch.object(tici_panda.time, "sleep", calls.sleep):
      return reset(), calls.mock_calls

  def test_there(self):
    self.assertEqual(self._reset(hub=True), (False, []))

  def test_missing(self):
    # no root hub or none of its power management, or a write it doesn't take: still reset, and DFU tried after it
    for error in (None, FileNotFoundError(2, "No such file or directory"), PermissionError(13, "Permission denied"), OSError(5, "Input/output error")):
      with self.subTest(error=error):
        self.assertEqual(self._reset(hub=False, write_error=error), (True, [self.AWAKE] + self.PULSE))

  def test_stuck(self):
    with mock.patch.object(tici_panda.StuckHub, "was_reset", False):
      self.assertEqual(self._reset(hub=False, reset=tici_panda.StuckHub.reset), (False, []))  # reset_usb_hub's
      self.assertEqual(self._reset(hub=True, reset=tici_panda.StuckHub.reset), (True, self.PULSE))
      # the modem is behind it as well: not every 7 s
      self.assertEqual(self._reset(hub=True, reset=tici_panda.StuckHub.reset), (False, []))

  def test_flash_reaches_dfu_without_the_root_hubs_file(self):
    # sudo_write itself, with the root hub there but not its power directory: it raised past DFU, on every try
    with tempfile.TemporaryDirectory() as root, mock.patch.object(pandad, "HARDWARE") as hw, mock.patch.object(tici_panda, "USB_ROOT", root), \
         mock.patch.object(tici_panda, "USB_HUB", f"{root}/1-1"), mock.patch.object(tici_panda, "USB_TIMEOUT", 0), \
         mock.patch.object(tici_panda, "gpio_init"), mock.patch.object(tici_panda, "gpio_set"), \
         mock.patch.object(Panda, "usb_list", return_value=[]), mock.patch.object(PandaDFU, "usb_list", return_value=["dfu"]), \
         mock.patch.object(pandad, "PandaDFU") as dfu, mock.patch.object(pandad, "wait_for_own_panda", return_value=None):
      hw.get_device_type.return_value = "tici"
      with self.assertRaisesRegex(AssertionError, "didn't boot into bootstub"):  # as far as there's a panda here
        pandad.flash_panda()
      hw.recover_internal_panda.assert_called_once()
      dfu.return_value.__enter__.return_value.recover.assert_called_once()

  def test_hardware_setup(self):
    # hardwared starts with it: a missing file mustn't stop it, and other devices' root hub is left as it is
    for device_type, error in (("tici", None), ("tici", FileNotFoundError(2, "No such file or directory")), ("tizi", None), ("mici", None)):
      def write(val, path, error=error):
        if error is not None and "usb1" in path:
          raise error

      with self.subTest(device_type=device_type, error=error), mock.patch.object(HardwareComma, "get_device_type", return_value=device_type), \
           mock.patch.object(HardwareComma, "amplifier", None), mock.patch.object(comma_hardware, "sudo_write", side_effect=write) as sudo_write, \
           mock.patch.object(comma_hardware, "affine_irq"), mock.patch.object(comma_hardware, "gpio_init"), \
           mock.patch.object(comma_hardware, "gpio_set"), mock.patch.object(comma_hardware, "subprocess") as subprocess:
        HardwareComma().initialize_hardware()
        self.assertEqual(self.AWAKE.args in [c.args for c in sudo_write.call_args_list], device_type == "tici")
        subprocess.check_output.assert_called_once_with(["pgrep", "-f", "spi0"], encoding="utf8")  # the last of it, after the root hub

  def test_untyped_bootstub(self):
    for untyped in (True, False):
      with mock.patch.object(tici_panda, "TiciPanda") as panda_cls:
        panda_cls.return_value.__enter__.return_value.is_untyped_bootstub.return_value = untyped
        self.assertEqual(tici_panda.untyped_bootstub(SERIAL), untyped)
        panda_cls.assert_called_once_with(SERIAL, cli=False)
    with mock.patch.object(tici_panda, "TiciPanda", side_effect=Exception("gone")):
      self.assertFalse(tici_panda.untyped_bootstub(SERIAL))

  def test_wait_for_usb_panda(self):
    with mock.patch.object(Panda, "usb_list", side_effect=[[], ["dos"]]):
      self.assertTrue(tici_panda.wait_for_usb_panda(5))
    with mock.patch.object(Panda, "usb_list", return_value=[]):
      self.assertFalse(tici_panda.wait_for_usb_panda(0))
