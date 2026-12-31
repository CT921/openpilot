"""TOP (B-71): what the UI keeps from TOP's messages goes with the daemon that sends them: the steering wheel buttons
(the tap for personality and experimental mode) and the sidebar's Wi-Fi address (and the hotspot)"""
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui import ui_state as ui_state_mod
from openpilot.selfdrive.ui.layouts import sidebar


class FakeSM(dict):
  def __init__(self, alive: dict[str, bool], updated: dict[str, bool] | None = None, **msgs):
    super().__init__(**msgs)
    self.alive = alive
    self.updated = updated or {}


class TestStaleTop(OpenpilotTestCase):
  def _wheel(self, started: bool, alive: bool, wheel: bool = True) -> bool:
    ui = object.__new__(ui_state_mod.UIState)
    ui.started = started
    ui.sm = cast(Any, FakeSM({"carStateTOP": alive, "topControlsState": False}, carStateTOP=SimpleNamespace(steeringWheelCar=wheel),
                             topControlsState=SimpleNamespace(alkaActive=False)))
    ui._update_top()
    return ui.steering_wheel_car

  def test_steering_wheel_car(self):
    assert self._wheel(True, True)
    assert not self._wheel(True, True, wheel=False)
    assert not self._wheel(True, False)  # a stopped card's
    assert not self._wheel(False, True)  # offroad: the next car's isn't known yet

  def test_sidebar_wifi_ip(self):
    bar = object.__new__(sidebar.Sidebar)
    bar._wifi_ip = "192.168.43.1"
    sm = FakeSM({"deviceStateTOP": True}, {"deviceStateTOP": False, "deviceState": False})
    with mock.patch.object(sidebar, "ui_state", SimpleNamespace(sm=sm)):
      bar._update_state()
      assert bar._wifi_ip == "192.168.43.1"  # between its messages: as it was
      sm.alive["deviceStateTOP"] = False
      bar._update_state()
    assert bar._wifi_ip == ""  # its publisher stopped: its last address (the hotspot's) stayed
