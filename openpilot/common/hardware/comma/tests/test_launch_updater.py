"""TOP: which updater launch_chffrplus.sh's agnos_update puts on the screen for an AGNOS change"""
import os
import re
import stat
import subprocess
import tempfile
import unittest

from openpilot.common.basedir import BASEDIR
from openpilot.common.parameterized import parameterized


def agnos_update_source() -> str:
  with open(os.path.join(BASEDIR, "launch_chffrplus.sh")) as f:
    m = re.search(r"^function agnos_update \{\n.*?^\}\n", f.read(), re.S | re.M)
  assert m
  return m.group(0)


def write_exe(path: str, body: str) -> None:
  os.makedirs(os.path.dirname(path), exist_ok=True)
  with open(path, "w") as f:
    f.write("#!/bin/bash\n" + body)
  os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


def run(tici: bool, installed: str, target: str, agnos_updater: bool, weston: bool = False) -> str:
  with tempfile.TemporaryDirectory() as t:
    log = os.path.join(t, "log")
    record = f'echo "$0 preload=$LD_PRELOAD $*" >> {log}\n'
    usr_updater = os.path.join(t, "usr_comma_updater")
    if agnos_updater:
      write_exe(usr_updater, record)
    for name in ("updater", "updater_weston"):
      write_exe(os.path.join(t, "op", "openpilot/common/hardware/comma", name), record)
    for src in ("openpilot/common/hardware/comma/tici_rotator.c", "top/system/hardware/tici_rotator.c"):
      os.makedirs(os.path.dirname(os.path.join(t, "op", src)), exist_ok=True)
      open(os.path.join(t, "op", src), "w").close()
    bin_dir = os.path.join(t, "bin")
    write_exe(os.path.join(bin_dir, "systemctl"), f"exit {0 if weston else 3}\n")
    write_exe(os.path.join(bin_dir, "sleep"), "exit 0\n")
    write_exe(os.path.join(bin_dir, "pgrep"), "exit 1\n")
    write_exe(os.path.join(bin_dir, "clang"), 'while [ $# -gt 0 ]; do [ "$1" = -o ] && touch "$2"; shift; done\n')
    with open(os.path.join(t, "VERSION"), "w") as f:
      f.write(installed)

    script = agnos_update_source().replace("/usr/comma/updater", usr_updater).replace("/VERSION", os.path.join(t, "VERSION"))
    script = script.replace("/tmp/tici_rotator.so", os.path.join(t, "tici_rotator.so"))
    script += f'function agnos_flash {{ echo "agnos_flash" >> {log}; }}\nagnos_update\n'
    env: dict[str, str] = {k: v for k, v in os.environ.items() if k != "TICI_HW"}
    env.update(PATH=f"{bin_dir}:{os.environ['PATH']}", DIR=os.path.join(t, "op"), AGNOS_VERSION=target,
               AGNOS_PY="agnos.py", MANIFEST="agnos.json", LD_PRELOAD="")
    if tici:
      env["TICI_HW"] = "1"
    subprocess.run(["bash", "-c", script], check=True, env=env, capture_output=True, text=True)
    with open(log) as f:
      return f.read().replace(t, "")


class TestLaunchUpdater(unittest.TestCase):
  @parameterized.expand([
    # a comma four coming from sunnypilot (AGNOS 18.4): this branch's updater, as upstream, not AGNOS 18.4's
    ("18.4", "19.9", True, "/op/openpilot/common/hardware/comma/updater"),
    ("18.4", "20.8", True, "/op/openpilot/common/hardware/comma/updater"),
    ("19.9", "20.8", True, "/op/openpilot/common/hardware/comma/updater"),
    # from AGNOS 20 to 19.9: AGNOS's own, the 19.9 updater (pyray) can't run on raylib_nb
    ("20.8", "19.9", True, "/usr_comma_updater"),
    ("20.8", "19.9", False, "/op/openpilot/common/hardware/comma/updater"),
    ("20.6", "20.8", True, "/op/openpilot/common/hardware/comma/updater"),
  ])
  def test_3x_and_four(self, installed, target, agnos_updater, expected):
    log = run(False, installed, target, agnos_updater).splitlines()
    assert log[0].split()[0] == expected and log[0].split()[1] == "preload=", log
    assert log[0].endswith("agnos.py agnos.json") and log[-1] == "agnos_flash"

  def test_three(self):
    # AGNOS's, with the CPU rotator from AGNOS 20
    log = run(True, "20.8", "20.8", True).splitlines()
    assert log[0].startswith("/usr_comma_updater preload=/tici_rotator.so ")
    log = run(True, "19.9", "20.8", True).splitlines()
    assert log[0].startswith("/usr_comma_updater preload= ")
    # weston's where AGNOS has none, else the headless flash only
    log = run(True, "12.8", "19.9", False, weston=True).splitlines()
    assert log[0].startswith("/op/openpilot/common/hardware/comma/updater_weston ")
    assert run(True, "12.8", "19.9", False, weston=False).splitlines() == ["agnos_flash"]
