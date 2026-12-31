"""TOP: mapd_manager sends liveMapDataTOP at its rate in services.py, and does the rest once a second"""
import time
from unittest import mock

from openpilot.cereal.services import SERVICE_LIST
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import mapd_manager
from openpilot.top.mapd.road_level import VALID_S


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
  def _run(self, **side_effects):
    """3 s of the loop with these parts raising: what was called, and what was logged"""
    names = ("update_installed_version", "config_realtime_process", "make_mapd_root", "write_mapd_settings", "osm_update_required",
             "set_offroad_alert", "update_osm_db", "download", "settings_sync", "OsmMapData", "UpdateRunner", "RoadLevelChoice", "cloudlog", "messaging")
    mocks = {name: mock.MagicMock() for name in names}
    mocks["RoadLevelChoice"].return_value.poll.return_value = "elevated"
    parts = {"tick": mocks["OsmMapData"].return_value.tick, "road level": mocks["RoadLevelChoice"].return_value.poll,
             "alert": mocks["osm_update_required"], "maps": mocks["update_osm_db"], "download": mocks["download"].update,
             "settings": mocks["settings_sync"].update, "speed limit data": mocks["UpdateRunner"].return_value.update,
             "mapd's version": mocks["update_installed_version"], "mapd's messages": mocks["messaging"].SubMaster.return_value.update,
             "road level sent": mocks["messaging"].PubMaster.return_value.send}
    for name, error in side_effects.items():
      parts[name].side_effect = error
    with mock.patch.multiple(mapd_manager, Ratekeeper=FakeRatekeeper, mapd_progress=mock.MagicMock(),
                             mapd_settings_text=mock.MagicMock(), **mocks), self.assertRaises(Stop):
      mapd_manager.main_thread()
    logged = [c.args[0] for c in mocks["cloudlog"].exception.call_args_list]
    return {name: part.call_count for name, part in parts.items()}, logged

  def test_a_part_that_fails(self):
    # one that raises every time (a file it can't read, a value it doesn't expect) ended mapd_manager, which started again
    # and ended the same way: no road, limit or speed camera
    each = {"tick": 15, "road level": 15, "alert": 3, "maps": 3, "download": 3, "settings": 3, "speed limit data": 3,
            "mapd's version": 1, "mapd's messages": 3, "road level sent": 15}
    self.assertEqual(self._run(), (each, []))
    for name in each:
      calls, logged = self._run(**{name: ValueError("bad")})
      # mapd's version, written once: tried again until it is
      self.assertEqual(calls, each | {"road level": {"road level sent": 0}, "mapd's version": {"mapd's version": 3}}.get(name, {}), name)
      self.assertEqual(logged, [f"mapd_manager: {name.removesuffix(' sent')} failed"])  # once, not every time

  def test_a_road_level_not_sent(self):
    # the driver's choice is passed on once: one that couldn't be sent was gone
    params, pm, now = mock.Mock(), mock.Mock(), time.monotonic()
    params.get.return_value = {"level": "elevated", "t": now}
    road_level = mapd_manager.RoadLevelChoice(params)
    pm.send.side_effect = ValueError("bad")
    for _ in range(2):
      with self.assertRaises(ValueError):
        mapd_manager.pass_on_road_level(road_level, "either", pm)
    pm.send.side_effect = None
    for _ in range(2):
      mapd_manager.pass_on_road_level(road_level, "either", pm)
    self.assertEqual(pm.send.call_count, 3)  # sent, and not again
    # not for ever: the car may be on another road by then
    pm.send.side_effect = ValueError("bad")
    params.get.return_value = {"level": "surface", "t": now + 0.001}
    with mock.patch.object(mapd_manager.time, "monotonic", return_value=now + 1.), self.assertRaises(ValueError):
      mapd_manager.pass_on_road_level(road_level, "either", pm)
    with mock.patch.object(mapd_manager.time, "monotonic", return_value=now + VALID_S + 1.):
      mapd_manager.pass_on_road_level(road_level, "either", pm)
    self.assertEqual(pm.send.call_count, 4)

  def test_guard(self):
    guard = mapd_manager.Guard()
    with mock.patch.object(mapd_manager, "cloudlog") as log, mock.patch.object(mapd_manager.time, "monotonic") as now:
      for t, logged in ((100., 1), (100.2, 1), (100. + mapd_manager.GUARD_LOG_S, 2)):
        now.return_value = t
        self.assertIsNone(guard("part", int, "x"))
        self.assertEqual(log.exception.call_count, logged, t)
      self.assertIsNone(guard("other", int, "x"))
      self.assertEqual(log.exception.call_count, 3)
      self.assertEqual(guard("part", int, "7"), 7)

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
