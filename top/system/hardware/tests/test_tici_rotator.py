import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from openpilot.common.test import OpenpilotTestCase

HERE = os.path.dirname(os.path.abspath(__file__))


@unittest.skipUnless(sys.platform.startswith("linux"), "the comma three's display shim is Linux only")
class TestTiciRotator(OpenpilotTestCase):
  """TOP: the comma three's display rotator, with msgq's SIGUSR2 held off its waits and the CPU to fall back on"""

  def test_shim(self):
    cc = os.environ.get("CC") or shutil.which("clang") or shutil.which("cc")
    if cc is None:
      self.skipTest("no C compiler")
    with tempfile.TemporaryDirectory() as tmp:
      binary = os.path.join(tmp, "test_tici_rotator")
      subprocess.run([cc, "-O2", "-Wall", "-Wextra", "-Werror", "-I", os.path.dirname(HERE), "-o", binary,
                      os.path.join(HERE, "test_tici_rotator.c"), "-ldl", "-lpthread"], check=True)
      out = subprocess.run([binary], check=True, capture_output=True, text=True).stdout
    for check in ("transforms ok", "raylib sequence ok", "errors and restarts ok", "passthrough ok", "hardware jobs ok",
                  "fallback ok", "settings ok", "extra rotation ok", "buffers ok", "querycap ok", "forks and signals ok"):
      self.assertIn(check, out)

  def test_library_builds(self):
    # launch_chffrplus.sh builds it like this on the device
    cc = os.environ.get("CC") or shutil.which("clang") or shutil.which("cc")
    if cc is None:
      self.skipTest("no C compiler")
    with tempfile.TemporaryDirectory() as tmp:
      lib = os.path.join(tmp, "tici_rotator.so")
      subprocess.run([cc, "-O2", "-fPIC", "-shared", "-Wall", "-Wextra", "-Werror", "-o", lib,
                      os.path.join(os.path.dirname(HERE), "tici_rotator.c"), "-ldl", "-lpthread"], check=True)
      env = {**os.environ, "LD_PRELOAD": lib}
      out = subprocess.run([sys.executable, "-c", "import fcntl, termios, os; print('ok')"], env=env, check=True,
                           capture_output=True, text=True).stdout
    self.assertEqual(out.strip(), "ok")
