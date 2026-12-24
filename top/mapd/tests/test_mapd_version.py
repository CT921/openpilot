"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import os
import shutil
import tempfile
from typing import cast
from unittest import mock

from openpilot.common.params import Params

from openpilot.top import get_file_hash
from openpilot.top.mapd import MAPD_PATH
from openpilot.top.mapd.mapd_installer import MAPD_SHA256, VERSION, update_installed_version
from openpilot.top.mapd import update_version
from openpilot.top.mapd.update_version import MAPD_HASH_PATH
from openpilot.common.test import OpenpilotTestCase


class FakeParams:
  def __init__(self):
    self.values = {"MapdVersion": "old"}

  def put(self, key, value):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


class TestMapdVersion(OpenpilotTestCase):
  def test_compare_versions(self):
    mapd_hash = get_file_hash(MAPD_PATH)

    with open(MAPD_HASH_PATH) as f:
      current_hash = f.read().strip()

    assert current_hash == mapd_hash, "Run top/mapd/update_version.py to update the current mapd version and hash"
    assert MAPD_SHA256 == mapd_hash, "Run top/mapd/update_version.py to update the current mapd version and hash"

  def test_version_only_for_the_bundled_mapd(self):
    # TOP (M22): MapdVersion only once the binary is there, runs and is the one TOP ships
    params = FakeParams()
    assert update_installed_version(VERSION, cast(Params, params))
    assert params.values["MapdVersion"] == VERSION
    with tempfile.TemporaryDirectory() as d:
      path = os.path.join(d, "mapd")
      for setup in ("missing", "not executable", "other binary"):
        if setup == "not executable":
          shutil.copy(MAPD_PATH, path)
          os.chmod(path, 0o644)
        elif setup == "other binary":
          with open(path, "wb") as f:
            f.write(b"not mapd")
          os.chmod(path, 0o755)
        params = FakeParams()
        assert not update_installed_version(VERSION, cast(Params, params), path), setup
        assert "MapdVersion" not in params.values, setup

  def _installer(self, d: str, src: str) -> tuple[str, str]:
    installer, hash_path = os.path.join(d, "mapd_installer.py"), os.path.join(d, "mapd_hash")
    with open(installer, "w") as f:
      f.write(src)
    with open(hash_path, "w") as f:
      f.write("old")
    return installer, hash_path

  def test_update_writes_both(self):
    with tempfile.TemporaryDirectory() as d:
      installer, hash_path = self._installer(d, 'VERSION = "v1.0"\nMAPD_SHA256 = "abc"\n')
      os.chmod(installer, 0o755)  # mapd_installer.py has a shebang: it stays executable (ruff's EXE001 otherwise)
      update_version.update("v2.0", installer, hash_path)
      with open(installer) as f, open(hash_path) as h:
        assert f.read() == f'VERSION = "v2.0"\nMAPD_SHA256 = "{MAPD_SHA256}"\n' and h.read() == MAPD_SHA256
      assert os.stat(installer).st_mode & 0o777 == 0o755

  def test_update_finds_both_lines_here(self):
    # the script on this mapd_installer.py: both lines found, the same values give the same file
    with open(update_version.MAPD_VERSION_PATH) as f:
      src = f.read()
    assert update_version.new_installer_source(src, MAPD_SHA256, VERSION) == src
    assert update_version.get_current_mapd_version(update_version.MAPD_VERSION_PATH) == VERSION

  def test_update_all_or_nothing(self):
    # TOP (B-37): the hash file was written first, then a missing line in mapd_installer.py left the two disagreeing,
    # and the script still exited 0
    for src in ('MAPD_SHA256 = "abc"\n', 'VERSION = "v1.0"\n', ""):
      with tempfile.TemporaryDirectory() as d:
        installer, hash_path = self._installer(d, src)
        try:
          update_version.update("v2.0", installer, hash_path)
          raise AssertionError(src)
        except update_version.UpdateError:
          pass
        with open(installer) as f, open(hash_path) as h:
          assert f.read() == src and h.read() == "old", src
        assert sorted(os.listdir(d)) == ["mapd_hash", "mapd_installer.py"], src

  def test_exit_code(self):
    # TOP (B-37): a failure exits non-zero (it was 0, and a script calling it went on)
    with mock.patch.object(update_version, "update", side_effect=update_version.UpdateError("x")), \
         mock.patch.object(update_version, "get_current_mapd_version", return_value="v1"):
      assert update_version.main(["--new_ver", "v2"]) == 1
    with mock.patch.object(update_version, "get_current_mapd_version", side_effect=OSError("gone")):
      assert update_version.main(["--new_ver", "v2"]) == 1
    with mock.patch.object(update_version, "update") as update, \
         mock.patch.object(update_version, "get_current_mapd_version", return_value="v1"):
      assert update_version.main(["--new_ver", "v2"]) == 0 and update.call_count == 1
    assert update_version.main([]) == 0
