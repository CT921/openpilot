"""TOP: process conditions that follow toggles while manager runs"""
from unittest import mock

from opendbc.car.structs import car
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
    # processes TOP added after: liveMapDataTOP, the driving model's status, the map position stopped with them
    restarted = {name for name, p in managed_processes.items() if p.restart_if_crash}
    assert {"webrtcd", "fleetmanager", "mapd", "mapd_manager", "model_manager", "locationd_llk"} <= restarted, restarted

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
