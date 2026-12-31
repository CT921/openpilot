"""TOP (B-75): the car list for the car model selector (AllCars → Cars) is kept when fingerprints.py fails or lists nothing"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from top.system.hardware.tests.test_launch_recovery import launch_function

OLD = "TOYOTA_PRIUS_V\nTOYOTA_RAV4_TSS2\n"
NEW = "TOYOTA_PRIUS_V\nTOYOTA_RAV4_TSS2\nTOYOTA_COROLLA_TSS2\n"
# what fingerprints.py does: lists the cars, or fails part way (after some of them), or lists none
FINGERPRINTS = {
  "ok": f"printf '{NEW}'",
  "fails": "printf 'TOYOTA_PRIUS_V\\n'; exit 1",
  "fails_at_once": "exit 1",
  "empty": "true",
}


class TestCarList(OpenpilotTestCase):
  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.root = Path(self.tmp.name)
    self.cars_dir = self.root / "openpilot/selfdrive/car/top_tmp"
    self.all_cars, self.cars = self.cars_dir / "AllCars", self.cars_dir / "Cars"
    shutil.copy(Path(BASEDIR) / "force_car_recognition.py", self.root)

  def teardown_method(self):
    self.tmp.cleanup()

  def _previous(self, all_cars: str | None = OLD, cars: str | None = OLD + "\n"):
    self.cars_dir.mkdir(parents=True, exist_ok=True)
    if all_cars is not None:
      self.all_cars.write_text(all_cars)
    if cars is not None:
      self.cars.write_text(cars)

  def _launch(self, fingerprints: str) -> str:
    """launch_chffrplus.sh's update_car_list, with python as on the device and fingerprints.py doing this"""
    bin_dir = self.root / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "python").write_text(f"""#!/bin/bash
if [ "$1" = ./opendbc_repo/opendbc/car/fingerprints.py ]; then {FINGERPRINTS[fingerprints]}; fi
[ "$1" = ./force_car_recognition.py ] && exec {sys.executable} "$@"
true
""")
    (bin_dir / "python").chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "DIR": str(self.root)}
    r = subprocess.run(["bash", "-c", launch_function("update_car_list") + "update_car_list\n"], cwd=self.root, env=env,
                       capture_output=True, text=True, timeout=30, check=True)
    assert not (self.cars_dir / "AllCars.tmp").exists()
    return r.stdout

  def _cars(self) -> list[str]:
    return [c for c in self.cars.read_text().splitlines() if c.strip()]

  def test_new_list(self):
    self._previous()
    self._launch("ok")
    assert self.all_cars.read_text() == NEW and self._cars() == NEW.split()

  def test_first_boot(self):
    self._launch("ok")
    assert self._cars() == NEW.split()

  def test_fingerprints_fails(self):
    # it emptied AllCars before it ran: Cars a blank line, the car model selector empty until a boot that got the list
    for fingerprints in ("fails", "fails_at_once", "empty"):
      self._previous()
      out = self._launch(fingerprints)
      assert self.all_cars.read_text() == OLD and self._cars() == OLD.split(), fingerprints
      assert "keeping the last one" in out

  def test_fingerprints_fails_first_boot(self):
    out = self._launch("fails")
    assert not self.all_cars.exists() and not self.cars.exists()
    assert "keeping the car list" in out  # force_car_recognition.py: no AllCars

  def _force(self) -> str:
    return subprocess.run([sys.executable, "force_car_recognition.py"], cwd=self.root, capture_output=True, text=True,
                          check=True, timeout=30).stdout

  def test_force_car_recognition_empty(self):
    # an AllCars left empty some other way (the UI wrote it in place too, or a power cut)
    for empty in ("", "\n", "  \n\n"):
      self._previous(all_cars=empty)
      assert "AllCars is empty" in self._force()
      assert self._cars() == OLD.split(), repr(empty)

  def test_force_car_recognition(self):
    self._previous(all_cars=NEW)
    self._force()
    assert self._cars() == NEW.split()

  def _ui(self, fingerprints: str) -> list[str]:
    """the car model selector's own fallback, when Cars isn't there (top_common.load_car_list)"""
    from openpilot.selfdrive.ui.layouts.settings import top_common
    run = subprocess.run

    def fake_run(args, cwd=None, stdout=None, **kw):
      if args[1].endswith("fingerprints.py"):
        assert stdout is not None
        out = {"ok": NEW, "fails": "TOYOTA_PRIUS_V\n", "fails_at_once": "", "empty": ""}[fingerprints]
        stdout.write(out)
        stdout.flush()
        if fingerprints.startswith("fails"):
          raise subprocess.CalledProcessError(1, args)
        return subprocess.CompletedProcess(args, 0)
      return run([sys.executable, "force_car_recognition.py"], cwd=self.root, check=True, capture_output=True, timeout=30)

    with mock.patch.multiple(top_common, CARS_DIR=str(self.cars_dir), CARS_FILE=str(self.cars),
                             ALL_CARS_FILE=str(self.all_cars)), mock.patch.object(top_common.subprocess, "run", fake_run):
      cars = top_common.load_car_list()
    assert not (self.cars_dir / "AllCars.tmp").exists()
    return cars

  def test_ui_fallback(self):
    assert self._ui("ok") == NEW.split() and self.all_cars.read_text() == NEW

  def test_ui_fallback_fails(self):
    # it wrote AllCars in place: a run that failed left it empty, and it was never written again (it was there)
    for fingerprints in ("fails", "fails_at_once", "empty"):
      assert self._ui(fingerprints) == [], fingerprints
      assert not self.all_cars.exists(), fingerprints
    assert self._ui("ok") == NEW.split()

  def test_ui_fallback_empty_all_cars(self):
    # an empty AllCars, from before: written again
    self._previous(all_cars="", cars=None)
    assert self._ui("ok") == NEW.split()
