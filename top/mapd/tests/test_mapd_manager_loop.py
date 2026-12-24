"""TOP: mapd_manager sends liveMapDataTOP at its rate in services.py, and does the rest once a second"""
from unittest import mock

from openpilot.cereal.services import SERVICE_LIST
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import mapd_manager


class Stop(Exception):
  pass


class FakeRatekeeper:
  """frames without waiting: 3 s of them, then Stop"""
  rate = 0.

  def __init__(self, rate, print_delay_threshold=None):
    FakeRatekeeper.rate = rate
    self.frame = 0

  def keep_time(self):
    self.frame += 1
    if self.frame >= 3 * self.rate:
      raise Stop


class TestMapdManagerLoop(OpenpilotTestCase):
  def test_rates(self):
    names = ("update_installed_version", "config_realtime_process", "make_mapd_root", "write_mapd_settings", "osm_update_required",
             "set_offroad_alert", "update_osm_db", "download", "settings_sync", "OsmMapData", "UpdateRunner", "RoadLevelChoice")
    mocks = {name: mock.MagicMock() for name in names}
    mocks["RoadLevelChoice"].return_value.poll.side_effect = [None, None, "elevated", *[None] * 12]
    messaging = mock.MagicMock()
    with mock.patch.multiple(mapd_manager, Ratekeeper=FakeRatekeeper, messaging=messaging, mapd_progress=mock.MagicMock(),
                             mapd_settings_text=mock.MagicMock(), **mocks), self.assertRaises(Stop):
      mapd_manager.main_thread()
    assert FakeRatekeeper.rate == SERVICE_LIST['liveMapDataTOP'].frequency == 5.
    assert mocks["OsmMapData"].return_value.tick.call_count == 3 * 5
    for name in ("osm_update_required", "set_offroad_alert", "update_osm_db"):
      assert mocks[name].call_count == 3, name
    assert mocks["download"].update.call_count == 3 and mocks["settings_sync"].update.call_count == 3
    assert mocks["UpdateRunner"].return_value.update.call_count == 3
    assert messaging.SubMaster.return_value.update.call_count == 3  # mapdExtendedOut (1 Hz)
    # the driver's road level: looked for at 5 Hz, sent once
    assert mocks["RoadLevelChoice"].return_value.poll.call_count == 3 * 5
    (service, msg), = [c.args for c in messaging.PubMaster.return_value.send.call_args_list]
    assert service == "mapdIn" and str(msg.mapdIn.type) == "setRoadLevel" and msg.mapdIn.str == "elevated"
