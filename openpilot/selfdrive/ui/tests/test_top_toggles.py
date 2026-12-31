"""TOP: toggles read once when openpilot starts restart it when changed, so they don't wait for the next drive"""
from typing import cast

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings.top_common import DISENGAGED_ONLY, NAVIGATION_TOGGLE, TOP_TOGGLES, apply_toggle, opview_locked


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

  def test_navigation_turns_opview_on(self):
    # destinations come from the phone through opview (topview): navigation on turns it on, off leaves it as it is
    assert NAVIGATION_TOGGLE[0] == "NavigationEnabled" and "NavigationEnabled" not in {param for param, *_ in TOP_TOGGLES}  # the maps panel's
    assert "8082/nav" in NAVIGATION_TOGGLE[2] and "5001" not in NAVIGATION_TOGGLE[2]
    p = FakeParams()
    apply_toggle(cast(Params, p), "NavigationEnabled", True)
    assert p.values == {"NavigationEnabled": True, "dp_dev_opview": True}  # no restart
    p = FakeParams()
    apply_toggle(cast(Params, p), "NavigationEnabled", False)
    assert p.values == {"NavigationEnabled": False}
    assert opview_locked(True) and not opview_locked(False)
