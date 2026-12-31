"""TOP: process conditions that follow toggles while manager runs"""
from pathlib import Path
from unittest import mock

from opendbc.car.structs import car
from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.manager import process_config
from openpilot.system.manager.process_config import fleetmanager, managed_processes


class TestProcessConfigTop(OpenpilotTestCase):
  def test_fleetmanager_follows_toggle(self):
    # M3: read on every manager loop (manager used to decide once at its start), onroad and offroad
    params = Params()
    CP = car.CarParams.new_message()
    for on in (True, False, True):
      params.put_bool("fleetmanager", on, block=True)
      for started in (False, True):
        assert fleetmanager(started, params, CP) == on
    assert managed_processes["fleetmanager"].should_run(False, params, CP)
    params.put_bool("fleetmanager", False, block=True)
    assert not managed_processes["fleetmanager"].should_run(False, params, CP)

  def test_restarted_after_a_crash(self):
    # F-31: a dead mapd stopped the map speed limits for the rest of the drive (restart_crashed backs off). B-76: and the
    # processes TOP added after: liveMapDataTOP, the driving model's status, the map position stopped with them. And ui:
    # C4's language change closes it to start again in the new language
    restarted = {name for name, p in managed_processes.items() if p.restart_if_crash}
    assert {"webrtcd", "fleetmanager", "mapd", "mapd_manager", "model_manager", "locationd_llk", "ui"} <= restarted, restarted

  def test_mapd_only_with_a_map_region(self):
    # F-40: the closed-source mapd ran with no maps to read
    params = Params()
    CP = car.CarParams.new_message()
    with mock.patch.object(process_config.os.path, "exists", return_value=True), \
         mock.patch.object(process_config.os, "access", return_value=True):
      for region, runs in ((False, False), (True, True)):
        params.put_bool("OsmLocal", region, block=True)
        assert process_config.mapd_ready(False, params, CP) == runs, region
        assert managed_processes["mapd"].should_run(True, params, CP) == runs, region
    with mock.patch.object(process_config.os, "access", return_value=False):  # no binary: still not run
      assert not process_config.mapd_ready(False, params, CP)

  def test_no_driving_model_reads_mapsd(self):
    # one that does needs it on the comma 3/3X too (process_config.mici_navigation)
    source = (Path(BASEDIR) / "openpilot/selfdrive/modeld/modeld.py").read_text()
    assert "VISION_STREAM_NARROW_ROAD" in source and "VISION_STREAM_MAP" not in source and "mapsd" not in source

  def test_navigation_panel_map(self):
    # navmapd draws the comma 3/3X panel's map with navigation on; not on the comma four (its UI has its own map)
    params = Params()
    CP = car.CarParams.new_message()
    params.put_bool("NavigationEnabled", True, block=True)
    with mock.patch.object(process_config, "big_ui_device", return_value=True):
      assert process_config.navigation_panel(True, params, CP) and not process_config.navigation_panel(False, params, CP)
      assert managed_processes["navmapd"].should_run(True, params, CP)
      params.put_bool("NavigationEnabled", False, block=True)
      assert not managed_processes["navmapd"].should_run(True, params, CP)
      params.put_bool("MapAlwaysOn", True, block=True)  # the map always on: navmapd without navigation too, not navd
      assert managed_processes["navmapd"].should_run(True, params, CP) and not managed_processes["navd"].should_run(True, params, CP)
      assert not managed_processes["navmapd"].should_run(False, params, CP)
      params.put_bool("MapAlwaysOn", False, block=True)
      params.put_bool("NavigationEnabled", True, block=True)
    with mock.patch.object(process_config, "big_ui_device", return_value=False):
      assert not managed_processes["navmapd"].should_run(True, params, CP)
    # mapsd's map is the comma four's panel, nobody's on the comma 3/3X: navmapd restarts there if it crashes, no map stands in
    params.put_bool("NavigationEnabled", True, block=True)
    for device, runs in (("tici", False), ("tizi", False), ("mici", True), ("pc", True)):
      with mock.patch.object(process_config.HARDWARE, "get_device_type", return_value=device):
        assert managed_processes["mapsd"].should_run(True, params, CP) == runs, device
        assert not managed_processes["mapsd"].should_run(False, params, CP)
        params.put_bool("NavigationEnabled", False, block=True)
        assert not managed_processes["mapsd"].should_run(True, params, CP)
        params.put_bool("NavigationEnabled", True, block=True)
    assert managed_processes["navmapd"].restart_if_crash
    for device, big in (("tici", True), ("tizi", True), ("mici", False)):
      process_config.big_ui_device.cache_clear()
      with mock.patch.object(process_config, "PC", False), mock.patch.object(process_config.HARDWARE, "get_device_type", return_value=device):
        assert process_config.big_ui_device() == big, device
    process_config.big_ui_device.cache_clear()
