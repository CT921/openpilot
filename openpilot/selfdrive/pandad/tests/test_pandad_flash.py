import ast
import inspect
import os
import re
import threading
import time
import unittest
from unittest import mock

from openpilot.cereal import log
from openpilot.common.basedir import BASEDIR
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
    with mock.patch.object(pandad, "Panda") as panda_cls:
      panda_cls.wait_for_panda.return_value = True
      for kw, ignition in (({}, False), ({"line": True}, True), ({"can": True}, True), ({"bootstub": True}, None)):
        panda_cls.return_value = panda(**kw)
        self.assertEqual(pandad.panda_ignition(), ignition, kw)
      panda_cls.wait_for_panda.return_value = False
      self.assertIsNone(pandad.panda_ignition())
      panda_cls.wait_for_panda.side_effect = RuntimeError("usb")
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
    thread = mock.MagicMock(side_effect=lambda target, daemon: mock.MagicMock(start=target))
    return {"ui_state": ui_state, "flash_allowed": flash_button.flash_allowed, "run_flash_panda": lambda: flashed,
            "time": mock.MagicMock(sleep=sleep), "threading": mock.MagicMock(Thread=thread), "tr": lambda t: t,
            "gui_app": gui_app, "BigDialog": lambda *a: ("BigDialog", a)}, pushed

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
