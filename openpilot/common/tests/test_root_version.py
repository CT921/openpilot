"""TOP: the root common/version.h installer.comma.ai reads for a comma four (tools/release/root_version.sh)"""
import os
import re
import subprocess
import tempfile
import unittest

from openpilot.common.basedir import BASEDIR

REPO = BASEDIR  # the repo root (openpilot/ is inside it)
SCRIPT = os.path.join(REPO, "tools", "release", "root_version.sh")
# build_release.sh leaves tools/release/ out of release branches: the script's tests are for the main branches
needs_script = unittest.skipUnless(os.path.isfile(SCRIPT), "tools/release/ isn't in release branches")


def comma_version(path: str) -> str:
  with open(path) as f:
    m = re.search(r'COMMA_VERSION "([^"]*)"', f.read())
  assert m, path
  return m.group(1)


def run(repo: str) -> subprocess.CompletedProcess:
  return subprocess.run(["bash", SCRIPT, repo], capture_output=True, text=True)


def make_repo(tmp: str, version: str, root_symlink: bool = False) -> str:
  os.makedirs(os.path.join(tmp, "openpilot", "common"))
  with open(os.path.join(tmp, "openpilot", "common", "version.h"), "w") as f:
    f.write(f'#define COMMA_VERSION "{version}"\n')
  if root_symlink:
    os.makedirs(os.path.join(tmp, "common"))
    os.symlink("../openpilot/common/version.h", os.path.join(tmp, "common", "version.h"))
  return tmp


class TestRootVersion(unittest.TestCase):
  def test_committed_matches_openpilot_version(self):
    # the branch itself is installed too (installer.comma.ai/<owner>/main-x.y.z): its root file has to be the plain
    # version of openpilot/common/version.h, as release builds write it
    root = os.path.join(REPO, "common", "version.h")
    assert os.path.isfile(root) and not os.path.islink(root)
    plain = comma_version(root)
    assert re.fullmatch(r"\d+\.\d+\.\d+", plain)
    assert comma_version(os.path.join(REPO, "openpilot", "common", "version.h")).startswith(plain + ".")
    with open(root) as f:
      assert f.read() == f'#define COMMA_VERSION "{plain}"\n'

  @needs_script
  def test_writes_plain_version(self):
    for version, plain in (("0.11.2.0 DEV. - 2026.12.05 (CH3 Model)", "0.11.2"), ("0.11.3.0 DEV._C3 - 2026.12.04", "0.11.3"),
                           ("0.11.3", "0.11.3"), ("1.0.0.1 DEV. - 2026.12.24 (Scarab Model)", "1.0.0"), ("1.2.3.4", "1.2.3")):
      with tempfile.TemporaryDirectory() as tmp:
        r = run(make_repo(tmp, version))
        assert r.returncode == 0 and r.stdout.strip() == plain, (version, r.stderr)
        with open(os.path.join(tmp, "common", "version.h")) as f:
          assert f.read() == f'#define COMMA_VERSION "{plain}"\n'

  @needs_script
  def test_replaces_upstream_symlink_without_touching_its_target(self):
    with tempfile.TemporaryDirectory() as tmp:
      make_repo(tmp, "0.11.3.0 DEV. - 2026.12.04 (CH3 Model)", root_symlink=True)
      assert run(tmp).returncode == 0
      assert not os.path.islink(os.path.join(tmp, "common", "version.h"))
      assert comma_version(os.path.join(tmp, "common", "version.h")) == "0.11.3"
      assert comma_version(os.path.join(tmp, "openpilot", "common", "version.h")) == "0.11.3.0 DEV. - 2026.12.04 (CH3 Model)"

  @needs_script
  def test_refuses_without_a_plain_version(self):
    for version in ("DEV", "0.11", "2025.11.26-0254", ""):
      with tempfile.TemporaryDirectory() as tmp:
        r = run(make_repo(tmp, version))
        assert r.returncode != 0 and not os.path.exists(os.path.join(tmp, "common", "version.h")), version
