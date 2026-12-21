"""TOP: data older mapd versions left in the OSM folder (db, v*) is found and removed; the maps in offline/ stay"""
import hashlib
import json
import os
import tempfile
from pathlib import Path
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import mapd_installer, mapd_manager


class FakeParams:
  def __init__(self, **values):
    self.values = values

  def get(self, key, *a, **kw):
    return self.values.get(key)

  def get_bool(self, key, *a, **kw):
    return bool(self.values.get(key))

  def put(self, key, value, *a, **kw):
    self.values[key] = value

  def put_bool(self, key, value, *a, **kw):
    self.values[key] = value

  def remove(self, key, *a, **kw):
    self.values.pop(key, None)


class TestMapdCleanup(OpenpilotTestCase):
  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.root = Path(self.tmp.name)
    self.mapd = self.root / "mapd"
    self.mapd.write_text("binary")
    self.mapd.chmod(0o755)
    # the one TOP ships, as far as mapd_ok() goes (B-32)
    self.patches = [mock.patch.object(mapd_manager.Paths, "mapd_root", return_value=str(self.root)),
                    mock.patch.object(mapd_manager, "MAPD_PATH", str(self.mapd)),
                    mock.patch.object(mapd_installer, "MAPD_SHA256", hashlib.sha256(b"binary").hexdigest()),
                    mock.patch.object(mapd_manager, "download", mapd_manager.MapDownload())]
    mapd_installer._hash_cache.clear()
    for p in self.patches:
      p.start()
    (self.root / "offline" / "12").mkdir(parents=True)
    (self.root / "offline" / "12" / "tile").write_text("map")

  def teardown_method(self):
    for p in self.patches:
      p.stop()
    self.tmp.cleanup()

  def test_mapd_root_with_its_parents(self):
    # TOP: a PC's ~/.comma/media/0 isn't there: mkdir raised FileNotFoundError, uncaught, mapd_manager crashed over and over
    root = self.root / "home" / ".comma" / "media" / "0" / "osm"
    with mock.patch.object(mapd_manager.Paths, "mapd_root", return_value=str(root)):
      mapd_manager.make_mapd_root()
      assert root.is_dir()
      mapd_manager.make_mapd_root()  # there already
    blocked = self.root / "offline" / "12" / "tile" / "osm"  # a file where a parent has to be
    with mock.patch.object(mapd_manager.Paths, "mapd_root", return_value=str(blocked)), \
         mock.patch.object(mapd_manager.cloudlog, "exception") as log:
      mapd_manager.make_mapd_root()
    log.assert_called_once()

  def test_nothing_old(self):
    assert mapd_manager.get_files_for_cleanup() == [] and not mapd_manager.osm_update_required()

  def test_old_versions_removed(self):
    # "v*" is a pattern: os.path.exists on it never matched, so these were never cleaned up
    for d in ("v1.9.0/x", "db/y"):
      (self.root / d).mkdir(parents=True)
      (self.root / d / "data").write_text("old")
    assert mapd_manager.osm_update_required()
    mapd_manager.cleanup_old_osm_data(mapd_manager.get_files_for_cleanup())
    assert sorted(os.listdir(self.root)) == ["mapd", "offline"]
    assert (self.root / "offline" / "12" / "tile").read_text() == "map"
    assert not mapd_manager.osm_update_required()

  def test_missing_binary(self):
    self.mapd.unlink()
    assert mapd_manager.osm_update_required()

  def test_binary_path_never_removed(self):
    # TOP (F-74): a missing binary added its path to the cleanup: a directory there was removed with all in it
    self.mapd.unlink()
    self.mapd.mkdir()
    (self.mapd / "keep").write_text("x")
    assert str(self.mapd) not in mapd_manager.get_files_for_cleanup()
    mapd_manager.cleanup_old_osm_data(mapd_manager.get_files_for_cleanup())
    assert (self.mapd / "keep").read_text() == "x"

  def test_binary_not_ours(self):
    # TOP (B-32): the alert goes by mapd_ok(): a binary there but not runnable, or another one, passed isfile
    assert not mapd_manager.osm_update_required()
    self.mapd.chmod(0o644)
    assert mapd_manager.osm_update_required()
    self.mapd.chmod(0o755)
    self.mapd.write_text("another")
    assert mapd_manager.osm_update_required()

  def test_hash_once_per_file(self):
    # TOP (B-32): read every second for the alert, the binary is hashed again only when it changed
    real = mapd_installer.mapd_sha256
    with mock.patch.object(mapd_installer, "mapd_sha256", side_effect=real) as sha:
      for _ in range(3):
        assert mapd_installer.mapd_ok(str(self.mapd))
      assert sha.call_count == 1
      self.mapd.write_text("changed")
      assert not mapd_installer.mapd_ok(str(self.mapd)) and sha.call_count == 2

  def test_cleanup_lists_the_top_level(self):
    # TOP (B-36): every file under an old db was listed first (minutes for its tiles), then stat'ed after its folder went
    for d in ("v1.9.0/a/b", "db/c"):
      (self.root / d).mkdir(parents=True)
      (self.root / d / "tile").write_text("old")
    assert sorted(mapd_manager.get_files_for_cleanup()) == [str(self.root / "db"), str(self.root / "v1.9.0")]
    mapd_manager.cleanup_old_osm_data(mapd_manager.get_files_for_cleanup())
    assert sorted(os.listdir(self.root)) == ["mapd", "offline"]

  def _update_db(self, **values):
    # TOP (B-29): asked, then sent once mapd (pid 7) has run MAPD_SETTLE_S
    store = FakeParams(OsmDbUpdatesCheck=True, **values)
    mem = FakeParams()
    mapd_manager.download = mapd_manager.MapDownload()
    with mock.patch.object(mapd_manager, "params", store), mock.patch.object(mapd_manager, "mem_params", mem):
      mapd_manager.update_osm_db()
      mapd_manager.download.update(7, 0.)
      mapd_manager.download.update(7, mapd_manager.MAPD_SETTLE_S)
    return store.values, mem.values

  def test_update_db_state_only_in_the_us(self):
    # TOP (B-35): a state left from before a switch to another country (cleared at the settings' next refresh) was
    # downloaded with it, GBs
    store, mem = self._update_db(OsmLocationName="TW", OsmStateName="CA")
    assert mem["OSMDownloadLocations"] == {"nations": ["TW"], "states": []} and store["OsmDbUpdatesCheck"] is False
    _, mem = self._update_db(OsmLocationName="US", OsmStateName="CA")
    assert mem["OSMDownloadLocations"] == {"nations": [], "states": ["CA"]}
    _, mem = self._update_db(OsmLocationName="US", OsmStateName="All")
    assert mem["OSMDownloadLocations"] == {"nations": ["US"], "states": []}

  def test_update_db_without_a_country(self):
    # TOP (B-35): set to None after the download was asked: nothing asked for [None], no date of a download
    store, mem = self._update_db(OsmLocationName=None)
    assert store["OsmDbUpdatesCheck"] is False and "OsmDownloadedDate" not in store and "OSMDownloadLocations" not in mem

  def test_filter_all_any_case(self):
    # TOP (B-33): remove("All") raised on "all" outside the US
    assert mapd_manager.filter_nations_and_states(["TW"], ["all"]) == (["TW"], [])
    assert mapd_manager.filter_nations_and_states(["TW"], ["All"]) == (["TW"], [])

  def test_cleanup_that_fails(self):
    # TOP (F-74): an exception stopped mapd_manager before OsmDbUpdatesCheck was cleared: a crash loop, no maps
    for d in ("v1/x", "db/y"):
      (self.root / d).mkdir(parents=True)
    store = {"OsmDbUpdatesCheck": True, "OsmLocationName": "TW", "OsmStateName": "All"}
    fake = mock.MagicMock()
    fake.get_bool.side_effect = lambda k, *a, **kw: bool(store.get(k))
    fake.get.side_effect = lambda k, *a, **kw: store.get(k)
    fake.put_bool.side_effect = lambda k, v, *a, **kw: store.__setitem__(k, v)
    real_rmtree = mapd_manager.shutil.rmtree

    def rmtree(path, **kw):
      if path.rstrip("/").endswith("v1"):  # listed as v1 and v1/
        raise PermissionError(path)
      real_rmtree(path)

    with mock.patch.object(mapd_manager, "params", fake), mock.patch.object(mapd_manager, "mem_params", mock.MagicMock()), \
         mock.patch.object(mapd_manager.shutil, "rmtree", side_effect=rmtree):
      mapd_manager.update_osm_db()
    assert mapd_manager.download.request == {"nations": ["TW"], "states": []}  # the download was still asked for
    assert (self.root / "v1").exists() and not (self.root / "db").exists()  # the rest removed


class TestMapDownload(OpenpilotTestCase):
  """TOP (B-29): OsmDownloadedDate was written when the download was asked for, and the request put where mapd's start
  (ResetParams), or a reboot, emptied it: maps that never came showed as downloaded, with no alert"""

  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.root = Path(self.tmp.name)
    self.store = FakeParams(OsmLocal=True, OsmLocationName="TW", OsmDbUpdatesCheck=True)
    self.mem = FakeParams()
    self.patches = [mock.patch.object(mapd_manager.Paths, "mapd_root", return_value=str(self.root)),
                    mock.patch.object(mapd_manager, "params", self.store), mock.patch.object(mapd_manager, "mem_params", self.mem),
                    mock.patch.object(mapd_manager, "download", mapd_manager.MapDownload())]
    for p in self.patches:
      p.start()
    self.t = 100.

  def teardown_method(self):
    for p in self.patches:
      p.stop()
    self.tmp.cleanup()

  def _tick(self, pid, seconds=1.):
    mapd_manager.update_osm_db()
    mapd_manager.download.update(pid, self.t)
    self.t += seconds

  def _mapd_done(self, total, done):
    # as mapd: the progress after each file it got, then the request emptied, whatever failed
    self.store.values["OSMDownloadProgress"] = json.dumps({"total_files": total, "downloaded_files": done})
    self.mem.values.pop("OSMDownloadLocations")

  def _sent(self, pid=7):
    for _ in range(int(mapd_manager.MAPD_SETTLE_S) + 2):
      self._tick(pid)
    assert self.mem.values.get("OSMDownloadLocations") == {"nations": ["TW"], "states": []}

  def test_sent_once_mapd_has_run(self):
    # mapd empties the request when it starts: put there before, it was lost
    for _ in range(10):
      self._tick(None)
    assert "OSMDownloadLocations" not in self.mem.values and self.store.values["OsmDbUpdatesCheck"] is True
    for _ in range(int(mapd_manager.MAPD_SETTLE_S)):
      self._tick(7)
    assert "OSMDownloadLocations" not in self.mem.values
    self._tick(8)  # restarted: another wait
    assert "OSMDownloadLocations" not in self.mem.values
    self._sent(8)
    assert self.store.values["OsmDbUpdatesCheck"] is False and self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] is True
    assert "OsmDownloadedDate" not in self.store.values

  def test_old_progress_removed(self):
    # an earlier download's progress isn't this one's: it was whole, this one finished nothing
    self.store.values["OSMDownloadProgress"] = json.dumps({"total_files": 3, "downloaded_files": 3})
    self._sent()
    assert "OSMDownloadProgress" not in self.store.values
    self.mem.values.pop("OSMDownloadLocations")
    self._tick(7)
    assert "OsmDownloadedDate" not in self.store.values

  def test_done_whole(self):
    self._sent()
    self._tick(7)  # going
    assert "OsmDownloadedDate" not in self.store.values
    self._mapd_done(3, 3)
    self._tick(7)
    assert "OsmDownloadedDate" in self.store.values and self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] is False
    (self.root / "offline" / "12").mkdir(parents=True)
    assert not mapd_manager.maps_needed()

  def test_files_that_failed(self):
    # mapd logs them and empties the request: not asked again on its own (GBs, maybe on cellular); the alert stays on
    (self.root / "offline" / "12").mkdir(parents=True)
    self._sent()
    self._mapd_done(3, 2)
    for _ in range(10):
      self._tick(7)
    assert "OsmDownloadedDate" not in self.store.values and "OSMDownloadLocations" not in self.mem.values
    assert mapd_manager.maps_needed()

  def test_mapd_restarted_meanwhile(self):
    # its start emptied the request: the files it had before it stopped aren't all
    self._sent()
    self.store.values["OSMDownloadProgress"] = json.dumps({"total_files": 3, "downloaded_files": 3})  # even if they look so
    self.mem.values.pop("OSMDownloadLocations")
    self._tick(9)
    assert "OsmDownloadedDate" not in self.store.values and mapd_manager.maps_needed()

  def test_going_when_mapd_manager_restarted(self):
    self._sent()
    mapd_manager.download = mapd_manager.MapDownload()
    self._tick(7)
    self._mapd_done(3, 3)
    self._tick(7)
    assert "OsmDownloadedDate" in self.store.values

  def test_rebooted_meanwhile(self):
    # the request (memory) gone, DOWNLOAD_INCOMPLETE (persistent) not: the alert asks for it again
    self._sent()
    self.mem.values.clear()
    mapd_manager.download = mapd_manager.MapDownload()
    for _ in range(10):
      self._tick(7)
    assert "OSMDownloadLocations" not in self.mem.values and mapd_manager.maps_needed()

  def test_maps_needed(self):
    self.store.values["OsmDbUpdatesCheck"] = False
    assert mapd_manager.maps_needed()  # none downloaded (or deleted)
    (self.root / "offline" / "12").mkdir(parents=True)
    assert not mapd_manager.maps_needed()
    self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] = True
    assert mapd_manager.maps_needed()
    self.store.values["OsmDbUpdatesCheck"] = True  # asked: not until it's done
    assert not mapd_manager.maps_needed()
    self.store.values["OsmDbUpdatesCheck"] = False
    self.mem.values["OSMDownloadLocations"] = {"nations": ["TW"], "states": []}
    assert not mapd_manager.maps_needed()
    self.mem.values.clear()
    for off in ({"OsmLocal": False}, {"OsmLocationName": None}):
      self.store.values.update({"OsmLocal": True, "OsmLocationName": "TW", **off})
      assert not mapd_manager.maps_needed(), off

  def test_cleanup_once_an_ask(self):
    with mock.patch.object(mapd_manager, "cleanup_old_osm_data") as cleanup:
      for _ in range(4):
        self._tick(None)
    assert cleanup.call_count == 1

  def test_country_changed_while_waiting(self):
    self._tick(None)
    self.store.values["OsmLocationName"] = "JP"
    self._tick(7)
    for _ in range(int(mapd_manager.MAPD_SETTLE_S) + 1):
      self._tick(7)
    assert self.mem.values["OSMDownloadLocations"] == {"nations": ["JP"], "states": []}

  def test_progress_malformed(self):
    for bad in (None, "{", "[1]", json.dumps({"total_files": "x"}), json.dumps({"total_files": 1e400})):
      self.store.values["OSMDownloadProgress"] = bad
      assert mapd_manager.download_progress() == (0, 0), bad

  def test_waits_for_a_request_not_ours(self):
    # one already with mapd that isn't this one's (not DOWNLOAD_INCOMPLETE): not overwritten, sent once it's done
    self.mem.values["OSMDownloadLocations"] = {"nations": ["JP"], "states": []}
    for _ in range(int(mapd_manager.MAPD_SETTLE_S) + 2):
      self._tick(7)
    assert self.mem.values["OSMDownloadLocations"] == {"nations": ["JP"], "states": []}
    self.mem.values.clear()
    self._tick(7)
    assert self.mem.values["OSMDownloadLocations"] == {"nations": ["TW"], "states": []}

  def test_country_removed_while_waiting(self):
    # asked, then no country: nothing sent once mapd runs
    self._tick(None)
    self.store.values["OsmLocationName"] = None
    for _ in range(int(mapd_manager.MAPD_SETTLE_S) + 2):
      self._tick(7)
    assert "OSMDownloadLocations" not in self.mem.values and self.store.values["OsmDbUpdatesCheck"] is False

  def test_alert(self):
    # Offroad_OSMUpdateRequired: and maps_needed()
    self.store.values["OsmDbUpdatesCheck"] = False
    with mock.patch.object(mapd_manager, "mapd_ok", return_value=True), mock.patch.object(mapd_manager, "old_osm_data", return_value=[]):
      assert mapd_manager.osm_update_required()
      (self.root / "offline" / "12").mkdir(parents=True)
      assert not mapd_manager.osm_update_required()
