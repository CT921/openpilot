import ast
import inspect
import os
import re
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from openpilot.cereal import log
from openpilot.common.basedir import BASEDIR
from openpilot.selfdrive.pandad import pandad
from openpilot.top.system import flash_panda as flash_button
from openpilot.top.system.hardware import tici_panda


class FakePanda:
  def __init__(self, serial, bootstub=False, up_to_date=False, boots_after_flash=True, recovers=True, internal=True, untyped=False):
    self.serial = serial
    self.internal = internal
    self.untyped = untyped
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

  def is_internal(self):
    return self.internal

  def is_untyped_bootstub(self):
    return self.untyped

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

  def _flash(self, device_type, pandas, force=False, hub=True, behind_hub=(), dfu_on=("usb", "spi"), stuck=False):
    """hub: the comma three's USB hub is there; behind_hub: the pandas that show up once it's reset; dfu_on: where the
    panda's DFU shows up; stuck: only once the hub, there, is reset"""
    by_serial = {p.serial: p for p in pandas}
    dfu_panda = FakePanda("dfu")
    self.calls = []

    def reset_usb_hub():
      if hub:
        return False
      self.calls.append("reset hub")
      by_serial.update({p.serial: p for p in behind_hub})
      return True

    def reset_stuck_hub():
      self.calls.append("reset stuck hub")
      return stuck

    def shows_up():
      return not stuck or "reset stuck hub" in self.calls

    def wait_for_dfu(serial, timeout=None):
      self.calls.append("DFU on USB or SPI")
      return bool(dfu_on) and shows_up()

    def wait_for_dfu_on_usb(serial, timeout=None):
      self.calls.append("DFU on USB")
      return "usb" in dfu_on and shows_up()

    def make_panda(serial, cli=True):
      assert cli is False
      return by_serial[serial] if serial in by_serial else dfu_panda

    with mock.patch.object(pandad, "HARDWARE") as hw, mock.patch.object(pandad, "Panda") as panda_cls, \
         mock.patch.object(pandad, "PandaDFU") as dfu_cls, mock.patch.object(tici_panda, "TiciPanda") as tici_cls, \
         mock.patch.object(tici_panda, "reset_usb_hub", side_effect=reset_usb_hub) as hub_reset, \
         mock.patch.object(tici_panda.StuckHub, "reset", side_effect=reset_stuck_hub), \
         mock.patch.object(tici_panda, "wait_for_usb_panda", side_effect=lambda timeout: bool(by_serial)):
      hw.get_device_type.return_value = device_type
      panda_cls.side_effect = tici_cls.side_effect = make_panda
      tici_cls.wait_for_dfu.side_effect = wait_for_dfu_on_usb
      panda_cls.usb_list.side_effect = lambda: list(by_serial)
      panda_cls.spi_list.side_effect = lambda: ["dfu"]  # as DFU leaves it, in its bootstub
      panda_cls.wait_for_dfu.side_effect = wait_for_dfu
      try:
        pandad.flash_panda(force)
      finally:
        self.hw, self.panda_cls, self.dfu_cls, self.dfu_panda = hw, panda_cls, dfu_cls, dfu_panda
        self.tici_cls, self.hub_reset = tici_cls, hub_reset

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

  def test_only_its_own_usb_panda_flashed(self):
    # TOP: another panda on the USB-C port next to the internal one: "Flash Panda" flashed that one too
    for force in (False, True):
      for own_first in (False, True):
        with self.subTest(force=force, own_first=own_first):
          internal, aux = FakePanda("dos"), FakePanda("aux", internal=False)
          self._flash("tici", [internal, aux] if own_first else [aux, internal], force=force)
          self.assertEqual((internal.flashed, aux.flashed), (1, 0))
          self.assert_no_dfu()

  def test_no_usb_panda_goes_through_dfu(self):
    # e.g. a panda that doesn't come up on USB at all
    self._flash("tici", [])
    self.assert_dfu()
    self.assertEqual(self.calls, ["DFU on USB"])  # an SPI probe before its USB is up would keep it off USB

  def test_dfu_on_spi_only_after_usb(self):
    self._flash("tici", [], dfu_on=("spi",))
    self.assert_dfu()
    self.assertEqual(self.calls, ["DFU on USB", "DFU on USB or SPI"])
    with self.assertRaisesRegex(AssertionError, "didn't enter DFU"):
      self._flash("tici", [], dfu_on=())

  def test_stuck_hub_reset(self):
    # nothing of the panda, with the hub there: the hub too, then DFU again, not the panda alone again and again
    self._flash("tici", [], stuck=True)
    self.assertEqual(self.calls, ["DFU on USB", "DFU on USB or SPI", "reset stuck hub", "DFU on USB"])
    self.assertEqual((self.hw.recover_internal_panda.call_count, self.dfu_panda.flashed), (2, 1))
    self.dfu_cls.return_value.__enter__.return_value.recover.assert_called_once()
    # that didn't help
    with self.assertRaisesRegex(AssertionError, "didn't enter DFU"):
      self._flash("tici", [], dfu_on=(), stuck=True)
    self.assertEqual(self.calls, ["DFU on USB", "DFU on USB or SPI", "reset stuck hub"] + ["DFU on USB", "DFU on USB or SPI"])
    # done before, or no hub: once
    with self.assertRaisesRegex(AssertionError, "didn't enter DFU"):
      self._flash("tici", [], dfu_on=())
    self.assertEqual((self.calls, self.hw.recover_internal_panda.call_count), (["DFU on USB", "DFU on USB or SPI", "reset stuck hub"], 1))
    # the others' has no hub
    for device_type in ("tizi", "mici"):
      with self.assertRaisesRegex(AssertionError, "didn't enter DFU"):
        self._flash(device_type, [], dfu_on=())
      self.assertEqual((self.calls, self.hw.recover_internal_panda.call_count), (["DFU on USB or SPI"], 1))

  def test_missing_hub_reset_first(self):
    # the panda is behind it: DFU can't show up on USB either
    p, up_to_date = FakePanda("dos"), FakePanda("dos", up_to_date=True)
    self._flash("tici", [], hub=False, behind_hub=[p])
    self.assertEqual((p.flashed, self.calls), (1, ["reset hub"]))
    self.assert_no_dfu()
    self._flash("tici", [], hub=False, behind_hub=[up_to_date])  # nothing wrong with the panda
    self.assertEqual(up_to_date.flashed, 0)
    self.assert_no_dfu()

  def test_no_panda_behind_the_hub(self):
    # or a device without the hub, its panda elsewhere: DFU as before
    self._flash("tici", [], hub=False)
    self.assert_dfu()
    self.assertEqual(self.calls, ["reset hub", "DFU on USB"])

  def test_hub_left_alone_with_a_panda_there(self):
    self._flash("tici", [FakePanda("dos")], hub=False)
    self.assertEqual(self.calls, [])

  def test_other_devices_go_through_dfu(self):
    for device_type in ("tizi", "mici"):
      with self.subTest(device_type=device_type):
        p = FakePanda("usb")
        self._flash(device_type, [p])
        self.assertEqual(p.flashed, 0)
        self.panda_cls.usb_list.assert_not_called()
        self.assert_dfu()

  def test_other_devices_flash_as_upstream(self):
    # nothing of the comma three's on a comma 3X or four, whatever is on their USB port: upstream's steps and waits
    for device_type in ("tizi", "mici"):
      for force in (False, True):
        for hub in (False, True):
          with self.subTest(device_type=device_type, force=force, hub=hub):
            self._flash(device_type, [FakePanda("usb")], force=force, hub=hub)
            self.assertEqual([c for c in self.hw.mock_calls if c != mock.call.get_device_type()], [mock.call.recover_internal_panda()])
            self.assertEqual(self.panda_cls.mock_calls, [mock.call.wait_for_dfu(None, timeout=5), mock.call.spi_list(), mock.call("dfu", cli=False)])
            self.dfu_cls.assert_called_once_with(None)
            self.assertEqual((self.dfu_panda.flashed, self.dfu_panda.recovered), (1, 0))
            self.assertEqual(self.tici_cls.mock_calls, [])
            self.hub_reset.assert_not_called()

  def test_tici_panda_loaded_on_a_comma_three_only(self):
    # whatever is wrong with it, a comma 3X's and four's pandad starts, checks its panda and flashes it
    code = """
import sys
from unittest import mock
sys.modules["openpilot.top.system.hardware.tici_panda"] = None  # importing it raises
from openpilot.selfdrive.pandad import pandad
with mock.patch.object(pandad, "HARDWARE") as hw, mock.patch.object(pandad, "Panda") as panda, mock.patch.object(pandad, "PandaDFU"):
  hw.get_device_type.return_value = sys.argv[1]
  panda.return_value.__enter__.return_value.bootstub = False
  panda.return_value.__enter__.return_value.is_internal.return_value = False
  panda.usb_list.return_value = panda.spi_list.return_value = ["one", "two"]  # neither is known as its own
  if sys.argv[2] == "own":
    assert pandad.panda_ready()
  else:
    pandad.flash_panda()
"""
    for device_type in ("tizi", "mici", "tici"):
      for what in ("own", "flash"):
        with self.subTest(device_type=device_type, what=what):
          ran = subprocess.run([sys.executable, "-c", code, device_type, what], capture_output=True, text=True, cwd=BASEDIR,
                               env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)})
          self.assertEqual(ran.returncode != 0, device_type == "tici", ran.stderr)  # a comma three needs it
          self.assertEqual("tici_panda" in ran.stderr, device_type == "tici", ran.stderr)


class TestOwnPanda(unittest.TestCase):
  """TOP: the comma 3X's and four's own panda is on SPI, the comma three's on USB; another one on the USB port isn't it"""

  def _run(self, device_type, usb, spi, func, timeout=0.):
    """usb, spi: {serial: is it a comma device's own type, None in a bootstub that doesn't say}"""
    opened = []

    def make_panda(serial, cli=True):
      opened.append(serial)
      internal = {**usb, **spi}[serial]
      return FakePanda(serial, up_to_date=True, internal=internal is True, untyped=internal is None)

    with mock.patch.object(pandad, "HARDWARE") as hw, mock.patch.object(pandad, "Panda", side_effect=make_panda) as panda_cls, \
         mock.patch.object(tici_panda, "TiciPanda", side_effect=make_panda), mock.patch.object(pandad, "PANDA_WAIT_TIMEOUT", timeout):
      hw.get_device_type.return_value = device_type
      panda_cls.usb_list.side_effect = lambda: list(usb)
      panda_cls.spi_list.side_effect = lambda: list(spi)
      result = func()
    return result, opened, panda_cls

  def wait(self, device_type, usb, spi, **kw):
    return self._run(device_type, usb, spi, lambda: pandad.wait_for_own_panda(0.), **kw)[0]

  def test_on_spi(self):
    for device_type in ("tizi", "mici"):
      self.assertEqual(self.wait(device_type, {"aux": False}, {"own": True}), "own")
      self.assertEqual(self.wait(device_type, {"own type too": True}, {"own": True}), "own")  # another comma three's, on a cable
      self.assertIsNone(self.wait(device_type, {"aux": False}, {}))  # not up yet: not the other one meanwhile

  def test_on_usb(self):
    self.assertEqual(self.wait("tici", {"own": True}, {}), "own")
    self.assertEqual(self.wait("tici", {"aux": False, "own": True}, {}), "own")
    self.assertEqual(self.wait("tici", {"aux": False, "aux2": False}, {}), "aux")
    self.assertIsNone(self.wait("tici", {}, {}))
    self.assertEqual(self.wait("pc", {"red": False}, {}), "red")
    # in one of the first bootstubs, which don't say their type
    self.assertEqual(self.wait("tici", {"own": None}, {}), "own")
    self.assertEqual(self.wait("tici", {"aux": False, "own": None}, {}), "own")
    self.assertEqual(self.wait("tici", {"aux": None, "own": True}, {}), "own")
    self.assertEqual(self.wait("pc", {"red": False, "grey": None}, {}), "red")  # only the comma three's

  def test_waits(self):
    start = time.monotonic()
    self.assertIsNone(self._run("tizi", {"aux": False}, {}, lambda: pandad.wait_for_own_panda(0.3))[0])
    self.assertGreaterEqual(time.monotonic() - start, 0.3)

  def test_the_one_checked(self):
    # panda_ready and panda_ignition ask the device's own, by its serial
    ready, opened, _ = self._run("tizi", {"aux": False}, {"own": True}, pandad.panda_ready)
    self.assertEqual((ready, opened), (True, ["own"]))
    _, opened, _ = self._run("mici", {"aux": False}, {"own": True}, pandad.panda_ignition)
    self.assertEqual(opened, ["own"])
    ready, opened, _ = self._run("tizi", {"aux": False}, {}, pandad.panda_ready)
    self.assertEqual((ready, opened), (False, []))


class FakeParams:
  def __init__(self, offroad: bool = True):
    self.values = {"IsOffroad": offroad}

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
      self.assertIsNotNone(params.get(pandad.FLASH_REQUEST))
      with mock.patch.object(pandad, "flash_panda", side_effect=flash_error) as flash, \
           mock.patch.object(pandad, "panda_ready", return_value=ready), mock.patch.object(pandad, "panda_ignition", return_value=False):
        try:
          self.assertTrue(pandad.take_flash_request(params))
          pandad.forced_flash(params)
        except Exception:
          pass  # pandad.py logs it and loops
        flash.assert_called_once_with(force=True)
      pandad_ran.append(True)
      return True

    with mock.patch.object(flash_button, "stop_pandad", side_effect=pandad_loop), \
         mock.patch.object(flash_button, "read_ignition", return_value=False):
      ok = flash_button.trigger_panda_flash(params, timeout=2.)
    self.assertEqual(pandad_ran, [True])
    self.assertIsNone(params.get(pandad.FLASH_REQUEST))  # taken once, even when flashing fails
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
    with mock.patch.object(flash_button, "stop_pandad", return_value=False), mock.patch.object(flash_button, "TAKE_GRACE", 0.1), \
         mock.patch.object(flash_button, "read_ignition", return_value=None):
      self.assertFalse(flash_button.trigger_panda_flash(params, take_timeout=0.4))
    self.assertIsNone(params.get(pandad.FLASH_REQUEST))  # withdrawn

  def test_taken_late_not_flashed(self):
    # TOP (B-67): the button removed the request when its wait ran out, racing with pandad.py having just read it: the
    # button said it failed and the flash went on. pandad.py now drops one past its time, and the button waits for it
    # to be taken until a little after that
    params = FakeParams()
    read = []

    def pandad_reads():  # pandad.py reads the request now and gets to it after the button's wait ran out
      read.append(params.get(pandad.FLASH_REQUEST))
      return True

    with mock.patch.object(flash_button, "stop_pandad", side_effect=pandad_reads), mock.patch.object(flash_button, "TAKE_GRACE", 0.1), \
         mock.patch.object(flash_button, "read_ignition", return_value=False):
      self.assertFalse(flash_button.trigger_panda_flash(params, take_timeout=0.3))
    params.put(pandad.FLASH_REQUEST, read[0])  # what pandad.py had read, before the button tidied it up
    with mock.patch.object(pandad, "flash_panda") as flash:
      self.assertFalse(pandad.take_flash_request(params) and pandad.forced_flash(params))
    flash.assert_not_called()
    self.assertIsNone(params.get(pandad.FLASH_REQUEST))
    self.assertNotEqual(params.get(pandad.FLASH_RESULT), pandad.FLASH_TAKEN)

  def test_taken_waits_for_the_answer(self):
    # once taken, the flash has its own time, past the time to take it
    params = FakeParams()

    def pandad_loop():
      def run():
        self.assertTrue(pandad.take_flash_request(params))
        time.sleep(0.8)  # past take_timeout + TAKE_GRACE
        with mock.patch.object(pandad, "flash_panda"), mock.patch.object(pandad, "panda_ready", return_value=True), \
             mock.patch.object(pandad, "panda_ignition", return_value=False):
          pandad.forced_flash(params)
      threading.Thread(target=run, daemon=True).start()
      return True

    with mock.patch.object(flash_button, "stop_pandad", side_effect=pandad_loop), mock.patch.object(flash_button, "TAKE_GRACE", 0.1), \
         mock.patch.object(flash_button, "read_ignition", return_value=False):
      self.assertTrue(flash_button.trigger_panda_flash(params, take_timeout=0.3, timeout=5.))
    self.assertEqual(params.get(pandad.FLASH_RESULT), "ok")

  def test_take_flash_request(self):
    params = FakeParams()
    self.assertFalse(pandad.take_flash_request(params))  # none
    params.put(pandad.FLASH_REQUEST, time.monotonic() + 10.)
    self.assertTrue(pandad.take_flash_request(params))
    self.assertIsNone(params.get(pandad.FLASH_REQUEST))
    self.assertEqual(params.get(pandad.FLASH_RESULT), pandad.FLASH_TAKEN)
    params.remove(pandad.FLASH_RESULT)
    for stale in (time.monotonic() - 1., True):  # past its time, or the old BOOL request
      params.put(pandad.FLASH_REQUEST, stale)
      self.assertFalse(pandad.take_flash_request(params))
      self.assertIsNone(params.get(pandad.FLASH_REQUEST))
    src = inspect.getsource(pandad.main)
    self.assertIn("take_flash_request(params) and forced_flash(params)", src)

  def test_refused_with_the_ignition_on_before_stopping_pandad(self):
    # TOP (B-67): it checked offroad only before stopping ./pandad: forced offroad, or the car started with the dialog
    # open, pandad.py refused only after ./pandad was stopped
    params = FakeParams()
    with mock.patch.object(flash_button, "stop_pandad") as stop, mock.patch.object(flash_button, "read_ignition", return_value=True):
      self.assertFalse(flash_button.trigger_panda_flash(params, take_timeout=0.3))
    stop.assert_not_called()
    self.assertIsNone(params.get(pandad.FLASH_REQUEST))

  def test_read_ignition(self):
    def states(*items):
      return [mock.MagicMock(pandaType=t, ignitionLine=line, ignitionCan=can) for t, line, can in items]
    PandaType = log.PandaState.PandaType
    cases = ((states((PandaType.dos, False, False)), False), (states((PandaType.dos, True, False)), True),
             (states((PandaType.tres, False, True)), True), (states((PandaType.unknown, True, True)), None), (None, None))
    for panda_states, ignition in cases:
      sm = mock.MagicMock()
      sm.updated = {"pandaStates": panda_states is not None}
      sm.__getitem__.return_value = panda_states
      with mock.patch("openpilot.cereal.messaging.SubMaster", return_value=sm):
        self.assertEqual(flash_button.read_ignition(wait=0.2), ignition, panda_states)

  def test_forced_flash_returns_flashed(self):
    params = FakeParams()
    params.put(pandad.FLASH_REQUEST, time.monotonic() + 10.)
    with mock.patch.object(pandad, "flash_panda") as flash, mock.patch.object(pandad, "panda_ready", return_value=True), \
         mock.patch.object(pandad, "panda_ignition", return_value=None):  # can't tell (bootstub): IsOffroad decides
      self.assertTrue(pandad.forced_flash(params))
    flash.assert_called_once_with(force=True)

  def test_refused_with_the_car_on(self):
    # TOP (F-11): offroad (forced, or before onroad starts) with the ignition on, or started since the button
    params = FakeParams()
    params.put(pandad.FLASH_REQUEST, time.monotonic() + 10.)
    with mock.patch.object(pandad, "flash_panda") as flash, mock.patch.object(pandad, "panda_ignition", return_value=True):
      self.assertFalse(pandad.forced_flash(params))
    flash.assert_not_called()
    self.assertIsNone(params.get(pandad.FLASH_REQUEST))
    self.assertEqual(params.get(pandad.FLASH_RESULT), "refused: ignition on")

  def test_panda_ignition(self):
    def panda(bootstub=False, line=False, can=False):
      p = mock.MagicMock(bootstub=bootstub)
      p.__enter__.return_value = p
      p.health.return_value = {"ignition_line": line, "ignition_can": can}
      return p
    with mock.patch.object(pandad, "Panda") as panda_cls, mock.patch.object(pandad, "wait_for_own_panda") as wait:
      wait.return_value = "own"
      for kw, ignition in (({}, False), ({"line": True}, True), ({"can": True}, True), ({"bootstub": True}, None)):
        panda_cls.return_value = panda(**kw)
        self.assertEqual(pandad.panda_ignition(), ignition, kw)
      wait.return_value = None
      self.assertIsNone(pandad.panda_ignition())
      wait.side_effect = RuntimeError("usb")
      self.assertIsNone(pandad.panda_ignition())

  def test_stale_request_dropped_at_start(self):
    # TOP (F-11): a request left from before pandad.py started would flash at the next start, maybe with the car on
    params = FakeParams()
    params.put(pandad.FLASH_REQUEST, time.monotonic() + 10.)
    pandad.drop_stale_flash_request(params)
    self.assertIsNone(params.get(pandad.FLASH_REQUEST))
    src = inspect.getsource(pandad.main)
    self.assertLess(src.index("drop_stale_flash_request(params)"), src.index("while not do_exit"))

  def test_button_needs_the_car_off(self):
    # TOP (F-11): offroad isn't the car off: forced offroad, or before onroad starts, it can be on, even driving
    assert flash_button.flash_allowed(offroad=True, ignition=False)
    assert not flash_button.flash_allowed(offroad=True, ignition=True)
    assert not flash_button.flash_allowed(offroad=False, ignition=False)
    assert not flash_button.flash_allowed(offroad=False, ignition=True)

  def test_refused_onroad(self):
    # TOP (F-11): with the car on (ALKA may be steering without openpilot engaged) the button doesn't stop ./pandad...
    params = FakeParams(offroad=False)
    with mock.patch.object(flash_button, "stop_pandad") as stop, mock.patch.object(flash_button, "read_ignition", return_value=False):
      self.assertFalse(flash_button.trigger_panda_flash(params, take_timeout=0.3))
    stop.assert_not_called()
    self.assertIsNone(params.get(pandad.FLASH_REQUEST))
    # ...and pandad.py doesn't flash on a request made some other way
    params.put(pandad.FLASH_REQUEST, time.monotonic() + 10.)
    with mock.patch.object(pandad, "flash_panda") as flash:
      self.assertFalse(pandad.take_flash_request(params) and pandad.forced_flash(params))
    flash.assert_not_called()
    self.assertIsNone(params.get(pandad.FLASH_REQUEST))  # taken, not left for later
    self.assertEqual(params.get(pandad.FLASH_RESULT), "refused: onroad")

  def test_same_params_on_both_sides(self):
    self.assertEqual((flash_button.FLASH_REQUEST, flash_button.FLASH_RESULT, flash_button.TAKEN),
                     (pandad.FLASH_REQUEST, pandad.FLASH_RESULT, pandad.FLASH_TAKEN))

  def test_stops_only_pandads_child(self):
    with mock.patch.object(flash_button.subprocess, "run") as run:
      run.return_value.returncode = 0
      self.assertTrue(flash_button.stop_pandad())
    pattern = run.call_args.args[0][-1]
    self.assertIsNotNone(re.search(pattern, "./pandad"))  # pandad.py starts it as ["./pandad"]
    for other in ("python3 -m openpilot.selfdrive.pandad.pandad", "openpilot.selfdrive.pandad.pandad", "./pandad_test"):
      self.assertIsNone(re.search(pattern, other), other)



def ui_function(path: str, cls: str, name: str, namespace: dict):
  """a settings method out of its file (it imports raylib), run against the given names"""
  tree = ast.parse(open(os.path.join(BASEDIR, path)).read())
  klass = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
  func = next(n for n in klass.body if isinstance(n, ast.FunctionDef) and n.name == name)
  module = ast.Module(body=[func], type_ignores=[])
  exec(compile(module, path, "exec"), namespace)
  return namespace[name]


class FakeUIState:
  def __init__(self, ignition=False):
    self.ignition = ignition
    self.params = FakeParams()

  def is_offroad(self):
    return True


class TestFlashPandaSettings(unittest.TestCase):
  """TOP (B-67): the settings check the car is off again on confirming and before rebooting"""

  def names(self, ui_state, flashed=True, ignition_after_sleeps=None):
    sleeps = []

    def sleep(t):
      sleeps.append(t)
      if ignition_after_sleeps is not None and len(sleeps) >= ignition_after_sleeps:
        ui_state.ignition = True  # the car started while it waited

    pushed = []
    gui_app = mock.MagicMock()
    gui_app.push_widget.side_effect = pushed.append
    thread = mock.MagicMock(side_effect=lambda target, daemon, name=None: mock.MagicMock(start=target))
    return {"ui_state": ui_state, "flash_allowed": flash_button.flash_allowed, "run_flash_panda": lambda: flashed,
            "time": mock.MagicMock(sleep=sleep), "threading": mock.MagicMock(Thread=thread), "tr": lambda t: t,
            "FLASH_PANDA_THREAD": "flash_panda", "gui_app": gui_app, "BigDialog": lambda *a: ("BigDialog", a)}, pushed

  def tici(self, ui_state, **kw):
    names, _ = self.names(ui_state, **kw)
    flash = ui_function("openpilot/selfdrive/ui/layouts/settings/device.py", "DeviceLayout", "_flash_panda", names)
    me = mock.MagicMock(_params=ui_state.params)
    flash(me)
    return ui_state.params.get_bool("DoReboot"), me._flash_status

  def mici(self, ui_state, **kw):
    names, pushed = self.names(ui_state, **kw)
    start = ui_function("openpilot/selfdrive/ui/mici/layouts/settings/device/device_layout.py", "DeviceLayoutMici",
                        "_start_flash_panda", names)
    me = mock.MagicMock()
    start(me)
    return ui_state.params.get_bool("DoReboot"), me._flash_status, pushed

  def test_tici_reboots_with_the_car_off(self):
    self.assertEqual(self.tici(FakeUIState()), (True, "Rebooting..."))

  def test_tici_no_reboot_once_started(self):
    # it rebooted unconditionally after a few seconds: started meanwhile, it rebooted while driving
    for sleeps in (1, 2):  # while it showed "Flashed!", or "Rebooting..."
      self.assertEqual(self.tici(FakeUIState(), ignition_after_sleeps=sleeps), (False, ""), sleeps)

  def test_mici_rechecks_on_confirming(self):
    # the slide checked engaged only: forced offroad isn't engaged, the car started with it open
    rebooted, status, pushed = self.mici(FakeUIState(ignition=True))
    self.assertFalse(rebooted)
    self.assertEqual(len(pushed), 1)
    self.assertNotIsInstance(status, str)  # no flash started

  def test_mici_reboots_with_the_car_off(self):
    self.assertEqual(self.mici(FakeUIState())[:2], (True, "flashed, rebooting..."))

  def test_mici_no_reboot_once_started(self):
    self.assertEqual(self.mici(FakeUIState(), ignition_after_sleeps=1)[:2], (False, ""))

  def test_failed_flash_no_reboot(self):
    self.assertFalse(self.tici(FakeUIState(), flashed=False)[0])
    self.assertFalse(self.mici(FakeUIState(), flashed=False)[0])


if __name__ == "__main__":
  unittest.main()
