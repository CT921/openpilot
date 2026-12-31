"""TOP: a download whose connection goes dead ends by itself (updated.py's GIT_STALL_ENV)"""
import os
import socket
import subprocess
import time
import unittest
from unittest import mock

from openpilot.system.updated import updated


class TestStall(unittest.TestCase):
  def setUp(self):
    # takes the connection, and never says anything: as a network that's gone
    self.server = socket.create_server(("127.0.0.1", 0))
    self.addCleanup(self.server.close)
    self.url = f"http://127.0.0.1:{self.server.getsockname()[1]}/openpilot.git"
    no_proxy = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    patcher = mock.patch.dict(os.environ, no_proxy, clear=True)
    patcher.start()
    self.addCleanup(patcher.stop)

  def test_given_up(self):
    with mock.patch.dict(updated.GIT_STALL_ENV, GIT_HTTP_LOW_SPEED_TIME="1"):
      for cmd in (["git", "ls-remote", self.url], ["git", "fetch", self.url, "TOP1001"]):
        start = time.monotonic()
        with self.assertRaises(subprocess.CalledProcessError) as e:
          updated.run(cmd, os.path.dirname(__file__))
        self.assertLess(time.monotonic() - start, 10.)
        self.assertIn("too slow", e.exception.output)

  def test_not_too_soon(self):
    # GitHub says nothing for some seconds while it packs what's fetched
    self.assertGreaterEqual(updated.GIT_STALL_S, 60)
    self.assertEqual(updated.run(["sh", "-c", "echo $GIT_HTTP_LOW_SPEED_LIMIT $GIT_HTTP_LOW_SPEED_TIME"]).split(), ["1", str(updated.GIT_STALL_S)])


if __name__ == "__main__":
  unittest.main()
