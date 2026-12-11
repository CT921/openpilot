import re
import unittest
from unittest import mock

from openpilot.selfdrive.pandad import pandad
from openpilot.top.system import flash_panda as flash_button


class FakePanda:
  def __init__(self, serial, bootstub=False, up_to_date=False, boots_after_flash=True, recovers=True):
    self.serial = serial
    self.bootstub = bootstub
    self._up_to_date = up_to_date
    self._boots_after_flash = boots_after_flash
    self._recovers = recovers
    self.flashed = 0
    self.recovered = 0

  def __enter__(self):
    return self

  def __exit__(self, *args):
    pass

  def get_version(self):
    return "bootstub" if self.bootstub else "DEV-0e1eb455-DEBUG"

  def up_to_date(self):
    return self._up_to_date

  def flash(self):
    self.flashed += 1
    self.bootstub = not self._boots_after_flash
    self._up_to_date = self._boots_after_flash

  def recover(self):
    self.recovered += 1
    if self._recovers:
      self.bootstub = False
      self._up_to_date = True
    return self._recovers


class TestFlashPanda(unittest.TestCase):
  """TOP: the comma three's dos panda (F4, USB) doesn't enter DFU from the GPIOs with the car on, so it's updated from its bootstub"""

  def _flash(self, device_type, pandas, force=False):
    by_serial = {p.serial: p for p in pandas}
    dfu_panda = FakePanda(None)

    def make_panda(serial=None, cli=True):
      assert cli is False
      return by_serial[serial] if serial is not None else dfu_panda

    with mock.patch.object(pandad, "HARDWARE") as hw, mock.patch.object(pandad, "Panda") as panda_cls, \
         mock.patch.object(pandad, "PandaDFU") as dfu_cls:
      hw.get_device_type.return_value = device_type
      panda_cls.side_effect = make_panda
      panda_cls.usb_list.return_value = list(by_serial)
      panda_cls.wait_for_dfu.return_value = True
      panda_cls.wait_for_panda.return_value = True
      try:
        pandad.flash_panda(force)
      finally:
        self.hw, self.panda_cls, self.dfu_cls, self.dfu_panda = hw, panda_cls, dfu_cls, dfu_panda

  def assert_no_dfu(self):
    self.hw.recover_internal_panda.assert_not_called()
    self.panda_cls.wait_for_dfu.assert_not_called()
    self.dfu_cls.assert_not_called()

  def assert_dfu(self):
    self.hw.recover_internal_panda.assert_called_once()
    self.dfu_cls.return_value.__enter__.return_value.recover.assert_called_once()
    self.assertEqual(self.dfu_panda.flashed, 1)

  def test_out_of_date_usb_panda_flashed_from_bootstub(self):
    # the reported case: TOP01120's firmware on a comma three running TOP01130
    p = FakePanda("dos")
    self._flash("tici", [p])
    self.assertEqual((p.flashed, p.recovered), (1, 0))
    self.assertFalse(p.bootstub)
    self.assert_no_dfu()

  def test_panda_in_bootstub_flashed(self):
    p = FakePanda("dos", bootstub=True)
    self._flash("tici", [p])
    self.assertEqual((p.flashed, p.recovered), (1, 0))
    self.assert_no_dfu()

  def test_app_not_booting_recovered_from_bootstub(self):
    p = FakePanda("dos", boots_after_flash=False)
    self._flash("tici", [p])
    self.assertEqual((p.flashed, p.recovered), (1, 1))
    self.assertFalse(p.bootstub)
    self.assert_no_dfu()

  def test_recover_failing_raises(self):
    p = FakePanda("dos", boots_after_flash=False, recovers=False)
    with self.assertRaises(AssertionError):
      self._flash("tici", [p])
    self.assert_no_dfu()

  def test_up_to_date_usb_panda_left_alone(self):
    p = FakePanda("dos", up_to_date=True)
    self._flash("tici", [p])
    self.assertEqual((p.flashed, p.recovered), (0, 0))
    self.assert_no_dfu()

  def test_forced_flash_reflashes_an_up_to_date_panda(self):
    # "Flash Panda" in settings
    p = FakePanda("dos", up_to_date=True)
    self._flash("tici", [p], force=True)
    self.assertEqual((p.flashed, p.recovered), (1, 0))
    self.assert_no_dfu()

  def test_each_out_of_date_usb_panda_flashed(self):
    # an aux panda on the USB-C port next to the internal one
    internal, aux = FakePanda("dos"), FakePanda("aux", up_to_date=True)
    self._flash("tici", [internal, aux])
    self.assertEqual((internal.flashed, aux.flashed), (1, 0))
    self.assert_no_dfu()

  def test_no_usb_panda_goes_through_dfu(self):
    # e.g. a panda that doesn't come up on USB at all
    self._flash("tici", [])
    self.assert_dfu()

  def test_other_devices_go_through_dfu(self):
    for device_type in ("tizi", "mici"):
      with self.subTest(device_type=device_type):
        p = FakePanda("usb")
        self._flash(device_type, [p])
        self.assertEqual(p.flashed, 0)
        self.panda_cls.usb_list.assert_not_called()
        self.assert_dfu()


class FakeParams:
  def __init__(self):
    self.values = {}

  def get(self, key, block=False):
    return self.values.get(key)

  def get_bool(self, key, block=False):
    return bool(self.values.get(key))

  def put(self, key, value, block=False):
    self.values[key] = value

  def put_bool(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


class TestFlashPandaButton(unittest.TestCase):
  """TOP: "Flash Panda" in settings (top/system/flash_panda.py) asks pandad.py to reflash and waits for its answer"""

  def _press(self, flash_error=None, ready=True):
    params = FakeParams()
    pandad_ran = []

    def pandad_loop():
      # ./pandad stopped: pandad.py's loop sees the request
      self.assertTrue(params.get_bool(pandad.FLASH_REQUEST))
      with mock.patch.object(pandad, "flash_panda", side_effect=flash_error) as flash, \
           mock.patch.object(pandad, "panda_ready", return_value=ready):
        try:
          pandad.forced_flash(params)
        except Exception:
          pass  # pandad.py logs it and loops
        flash.assert_called_once_with(force=True)
      pandad_ran.append(True)
      return True

    with mock.patch.object(flash_button, "stop_pandad", side_effect=pandad_loop):
      ok = flash_button.trigger_panda_flash(params, timeout=2.)
    self.assertEqual(pandad_ran, [True])
    self.assertFalse(params.get_bool(pandad.FLASH_REQUEST))  # taken once, even when flashing fails
    return ok, params.values.get(pandad.FLASH_RESULT)

  def test_reflashed(self):
    self.assertEqual(self._press(), (True, "ok"))

  def test_flashing_fails(self):
    ok, result = self._press(flash_error=AssertionError("panda didn't enter DFU"))
    self.assertFalse(ok)
    self.assertIn("didn't enter DFU", result)

  def test_not_ready_after_flashing(self):
    ok, result = self._press(ready=False)
    self.assertFalse(ok)
    self.assertIn("not ready", result)

  def test_no_answer(self):
    # the old button said "Flashed!" when it couldn't find pandad
    params = FakeParams()
    with mock.patch.object(flash_button, "stop_pandad", return_value=False):
      self.assertFalse(flash_button.trigger_panda_flash(params, timeout=0.6))
    self.assertFalse(params.get_bool(pandad.FLASH_REQUEST))  # withdrawn

  def test_same_params_on_both_sides(self):
    self.assertEqual((flash_button.FLASH_REQUEST, flash_button.FLASH_RESULT), (pandad.FLASH_REQUEST, pandad.FLASH_RESULT))

  def test_stops_only_pandads_child(self):
    with mock.patch.object(flash_button.subprocess, "run") as run:
      run.return_value.returncode = 0
      self.assertTrue(flash_button.stop_pandad())
    pattern = run.call_args.args[0][-1]
    self.assertIsNotNone(re.search(pattern, "./pandad"))  # pandad.py starts it as ["./pandad"]
    for other in ("python3 -m openpilot.selfdrive.pandad.pandad", "openpilot.selfdrive.pandad.pandad", "./pandad_test"):
      self.assertIsNone(re.search(pattern, other), other)


if __name__ == "__main__":
  unittest.main()
