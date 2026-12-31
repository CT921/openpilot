"""TOP: what launch_env.sh tells an updater about this branch's AGNOS.

A comma three on a release from before the openpilot/ move (TOP01030 and older) switches branches in the settings with
that release's updated.py, which asks for the new branch's AGNOS by sourcing its launch_env.sh in the overlay it's
preparing, and flashes it in the background with its own agnos.py if it differs. That agnos.py can't flash this branch's
AGNOS on a comma three (see launch_env.sh): it has to be told the running one, and only it.
"""
import os
import subprocess
import tempfile
import unittest

from openpilot.common.basedir import BASEDIR
from openpilot.common.parameterized import parameterized

# exactly what updated.py's handle_agnos_update runs, in the overlay (OVERLAY_MERGED)
UPDATED_CMD = r"unset AGNOS_VERSION && source launch_env.sh && echo -n $AGNOS_VERSION"


def target_agnos() -> str:
  env = {k: v for k, v in os.environ.items() if k != "AGNOS_VERSION"}
  return subprocess.check_output(["bash", "-c", "source launch_env.sh && echo -n $AGNOS_VERSION"], cwd=BASEDIR, env=env,
                                 text=True)


def asked(model: str, installed: str, where: str) -> str:
  """the AGNOS updated.py gets, on a device with this model, running this layout, asking from where"""
  with tempfile.TemporaryDirectory() as t:
    data = os.path.join(t, "data")
    running = os.path.join(data, "openpilot")
    agnos_py = {"old": "system/hardware/tici/agnos.py", "new": "openpilot/common/hardware/comma/agnos.py"}[installed]
    os.makedirs(os.path.dirname(os.path.join(running, agnos_py)))
    open(os.path.join(running, agnos_py), "w").close()
    merged = os.path.join(data, "safe_staging", "merged")
    os.makedirs(merged)
    with open(os.path.join(t, "model"), "w") as f:
      f.write(model + "\0")
    with open(os.path.join(t, "VERSION"), "w") as f:
      f.write("16\n")

    with open(os.path.join(BASEDIR, "launch_env.sh")) as f:
      src = f.read()
    src = src.replace("/sys/firmware/devicetree/base/model", os.path.join(t, "model"))
    src = src.replace("/VERSION", os.path.join(t, "VERSION")).replace("/data/", data + "/").replace('"/data"', f'"{data}"')
    for d in (merged, running):
      with open(os.path.join(d, "launch_env.sh"), "w") as f:
        f.write(src)
    cwd = {"overlay": merged, "running": running}[where]
    env = {k: v for k, v in os.environ.items() if k != "AGNOS_VERSION"}
    return subprocess.check_output(["bash", "-c", UPDATED_CMD], cwd=cwd, env=env, text=True)


class TestLaunchEnv(unittest.TestCase):
  def test_old_updater_on_a_comma_three_gets_the_running_agnos(self):
    # no background flash: the update goes in, and this branch's launch changes AGNOS at boot
    self.assertEqual(asked("comma tici", "old", "overlay"), "16")

  @parameterized.expand([
    ("comma_3x", "comma tizi", "old", "overlay"),  # its agnos.py flashes a 3X right: the official manifest as it is
    ("comma_four", "comma mici", "old", "overlay"),
    ("new_updater", "comma tici", "new", "overlay"),  # TOP01120 on: agnos_tici.json through realpath, every partition
    ("launch", "comma tici", "old", "running"),  # launch_chffrplus.sh itself, after the update went in
  ])
  def test_everyone_else_gets_this_branchs_agnos(self, _, model, installed, where):
    self.assertEqual(asked(model, installed, where), target_agnos())

  def test_no_tici_manifest_beside_the_old_path(self):
    # an old updater would replace only abl/boot from it and take AGNOS 20's xbl: a boot loop on a comma three
    self.assertTrue(os.path.islink(os.path.join(BASEDIR, "system/hardware/tici/agnos.json")))
    self.assertFalse(os.path.lexists(os.path.join(BASEDIR, "system/hardware/tici/agnos_tici.json")))


if __name__ == "__main__":
  unittest.main()
