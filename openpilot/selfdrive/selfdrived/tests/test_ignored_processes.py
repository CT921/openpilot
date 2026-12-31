"""loggerd ignored on a comma three with an NVMe (dropouts), not on a lite one. TOP (B-54): TOP's LITE units (O3 Lite) too"""
import os
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived import selfdrived
from openpilot.system.manager.process_config import managed_processes

DISPLAY_ONLY = {"freeway_traffic"}  # nothing drives by it


class TestIgnoredProcesses(OpenpilotTestCase):
  def _ignored(self, device: str, marker: bool, nvme: bool, lite_env: str | None = None) -> set[str]:
    env = {k: v for k, v in os.environ.items() if k != "LITE"} | ({"LITE": lite_env} if lite_env is not None else {})
    with mock.patch.object(selfdrived.os.path, "isfile", lambda p: marker and p == "/persist/comma/living-in-the-moment"), \
         mock.patch.object(selfdrived.os.path, "exists", lambda p: nvme and p == "/dev/nvme0n1"), \
         mock.patch.dict(selfdrived.os.environ, env, clear=True):
      return selfdrived.ignored_processes(device)

  def test_matrix(self):
    # (lite marker, NVMe node, LITE): loggerd ignored
    cases = {
      (False, True, None): True,    # a comma three
      (False, False, None): True,   # one whose NVMe dropped out (its node goes too): as before
      (True, True, None): True,     # a lite one with an NVMe
      (True, False, None): False,   # a lite one
      (False, False, "1"): False,   # TOP (B-54): an O3 Lite (LITE, no marker): its loggerd crashing went unseen
      (False, True, "1"): True,
    }
    for (marker, nvme, lite_env), ignored in cases.items():
      assert (self._ignored("tici", marker, nvme, lite_env) == {"loggerd", *DISPLAY_ONLY}) is ignored, (marker, nvme, lite_env)

  def test_display_only(self):
    # started again when it crashes, without openpilot going off for it. Its message isn't one selfdrived, or any that drives, waits for
    assert selfdrived.DISPLAY_ONLY_PROCESSES == DISPLAY_ONLY <= set(managed_processes)
    assert all(managed_processes[p].restart_if_crash for p in DISPLAY_ONLY)

  def test_other_devices(self):
    for device in ("tizi", "mici", "pc"):
      for marker in (False, True):
        for nvme in (False, True):
          assert self._ignored(device, marker, nvme) == DISPLAY_ONLY, (device, marker, nvme)
