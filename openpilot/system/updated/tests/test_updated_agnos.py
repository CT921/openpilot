"""TOP (B-72): updated's AGNOS step on a device that isn't a comma three, 3X or four"""
import os
import tempfile

from openpilot.common.hardware.comma import agnos
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.updated import updated


class TestUpdatedAgnos(OpenpilotTestCase):
  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.marker, self.model = os.path.join(self.tmp.name, "AGNOS"), os.path.join(self.tmp.name, "model")

  def teardown_method(self):
    self.tmp.cleanup()

  def _handle(self, mocker, model: str | None, installed: str = "20.6", wanted: str = "20.8"):
    """handle_agnos_update on a device with this model: what it flashed, and the consistent flags it set"""
    open(self.marker, "w").close()
    if model is not None:
      with open(self.model, "wb") as f:
        f.write(model.encode() + b"\0")
    mocker.patch.object(agnos, "AGNOS_MARKER", self.marker)
    mocker.patch.object(agnos, "DEVICE_MODEL", self.model)
    mocker.patch.object(updated.HARDWARE, "get_os_version", return_value=installed)
    mocker.patch.object(updated, "run", return_value=wanted)  # launch_env.sh's AGNOS_VERSION in the new checkout
    mocker.patch.object(agnos, "get_target_slot_number", return_value=1)
    flags = mocker.patch.object(updated, "set_consistent_flag")
    flash = mocker.patch.object(agnos, "flash_agnos_update")
    updated.handle_agnos_update()
    return flash, [c.args[0] for c in flags.call_args_list]

  @parameterized.expand([("",), ("comma",), ("comma tici extra",), ("comma five",), (None,)], names=("model",))
  def test_unknown_device_keeps_its_agnos(self, model, mocker):
    # agnos.py refused it with an exception, out of fetch_update on every try: finalize_update never ran
    flash, flags = self._handle(mocker, model)
    flash.assert_not_called()
    assert flags == []  # nothing in the way of finalize_update's consistent flag

  @parameterized.expand([("comma tici",), ("comma tizi",), ("comma mici",)], names=("model",))
  def test_known_device_flashes(self, model, mocker):
    flash, flags = self._handle(mocker, model)
    flash.assert_called_once()
    assert flags == [False]

  def test_same_version(self, mocker):
    flash, flags = self._handle(mocker, "comma five", installed="20.8")
    flash.assert_not_called()
    assert flags == []

  def test_agnos_still_refuses_it(self, mocker):
    # the updater's own flash (agnos.py) keeps refusing an unknown device
    self._handle(mocker, "comma five")
    with self.assertRaisesRegex(Exception, "unknown hardware"):
      agnos.check_hardware()
