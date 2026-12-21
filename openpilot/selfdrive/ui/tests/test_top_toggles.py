"""TOP: toggles read once when openpilot starts restart it when changed, so they don't wait for the next drive"""
from typing import cast

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings.top_common import DISENGAGED_ONLY, TOP_TOGGLES, apply_toggle


class FakeParams:
  def __init__(self):
    self.values: dict[str, bool] = {}
    self.removed: list[str] = []

  def put_bool(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.removed.append(key)


class TestTopToggles(OpenpilotTestCase):
  def test_restart_toggles_exist(self):
    assert DISENGAGED_ONLY <= {param for param, *_ in TOP_TOGGLES}

  def test_read_at_start_restart(self):
    # read once by card, controlsd, plannerd, modeld or radard (M14)
    for param in ("dp_atl", "LaneCentering", "sng_e2e", "ToyotaTune", "Dynamic_Follow", "SmoothStops", "NudgelessLaneChange",
                  "road_edge_detection", "topsng", "toyota_stock_long", "ReverseAccChange"):
      assert param in DISENGAGED_ONLY, param

  def test_apply_toggle_restarts(self):
    for param, *_ in TOP_TOGGLES:
      for state in (True, False):
        p = FakeParams()
        apply_toggle(cast(Params, p), param, state)
        assert p.values[param] == state
        assert p.values.get("OnroadCycleRequested", False) == (param in DISENGAGED_ONLY), param

  def test_nnff(self):
    p = FakeParams()
    apply_toggle(cast(Params, p), "NNFF", True)
    assert p.removed == ["LiveTorqueParameters", "LiveDelay"]
    assert p.values["DisableLateralLagLearning"] and p.values["OnroadCycleRequested"]
