"""TOP: data older mapd versions left in the OSM folder (db, v*) is found and removed; the maps in offline/ stay"""
import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest import mock

from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import MAPD_BIN_DIR, mapd_installer, mapd_manager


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
    sent: list[str] = []
    mapd_manager.download = mapd_manager.MapDownload()
    with mock.patch.object(mapd_manager, "params", store), mock.patch.object(mapd_manager, "mem_params", mem):
      mapd_manager.update_osm_db()
      mapd_manager.download.update(7, 0., None, sent.append)
      mapd_manager.download.update(7, mapd_manager.MAPD_SETTLE_S, None, sent.append)
    return store.values, mem.values, sent

  def test_update_db_state_only_in_the_us(self):
    # TOP (B-35): a state left from before a switch to another country (cleared at the settings' next refresh) was
    # downloaded with it, GBs. mapd (v2)'s paths: nation.<code>, us_state.<code>
    store, mem, sent = self._update_db(OsmLocationName="TW", OsmStateName="CA")
    assert mem["OSMDownloadLocations"] == {"nations": ["TW"], "states": []} and store["OsmDbUpdatesCheck"] is False
    assert sent == ["nation.TW"]
    _, mem, sent = self._update_db(OsmLocationName="US", OsmStateName="CA")
    assert mem["OSMDownloadLocations"] == {"nations": [], "states": ["CA"]} and sent == ["us_state.CA"]
    _, mem, sent = self._update_db(OsmLocationName="US", OsmStateName="All")
    assert mem["OSMDownloadLocations"] == {"nations": ["US"], "states": []} and sent == ["nation.US"]
    assert mapd_manager.download_paths({"nations": ["TW", "JP"], "states": ["CA", "NV"]}) == \
      ["nation.TW", "nation.JP", "us_state.CA", "us_state.NV"]

  def test_update_db_without_a_country(self):
    # TOP (B-35): set to None after the download was asked: nothing asked for [None], no date of a download
    store, mem, sent = self._update_db(OsmLocationName=None)
    assert store["OsmDbUpdatesCheck"] is False and "OsmDownloadedDate" not in store and "OSMDownloadLocations" not in mem
    assert sent == []

  def test_codes_in_mapds_menu(self):
    # the settings' lists are pfeiferj's nation/US state bounding boxes (osm_common): every code there is in mapd
    # (v2)'s download menu, else the path downloads nothing
    menu = json.loads((Path(MAPD_BIN_DIR) / "download_menu.json").read_text())
    assert {"nation", "us_state"} <= menu.keys() and {"TW", "US", "JP", "DE"} <= menu["nation"].keys()
    assert {"CA", "NY", "TX"} <= menu["us_state"].keys()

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


class FakeMapd:
  """mapd (v2) as mapd_manager sees it: the downloads sent to it (mapdIn), and the progress on its mapdExtendedOut"""
  def __init__(self):
    self.sent: list[str] = []
    self.progress: mapd_manager.Progress | None = mapd_manager.Progress()  # nothing downloaded since it started

  def take(self, total: int = 3, done: int = 0) -> None:
    self.progress = mapd_manager.Progress(True, False, total, done, tuple(self.sent[-1].split(",")))

  def finish(self, done: int, cancelled: bool = False) -> None:
    assert self.progress is not None
    self.progress = replace(self.progress, active=False, done=done, cancelled=cancelled)


class TestMapDownload(OpenpilotTestCase):
  """TOP (B-29): OsmDownloadedDate was written when the download was asked for, and the request put where mapd's start
  (ResetParams), or a reboot, emptied it: maps that never came showed as downloaded, with no alert"""

  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.root = Path(self.tmp.name)
    self.store = FakeParams(OsmLocal=True, OsmLocationName="TW", OsmDbUpdatesCheck=True)
    self.mem = FakeParams()
    self.mapd = FakeMapd()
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
    mapd_manager.download.update(pid, self.t, self.mapd.progress if pid is not None else None, self.mapd.sent.append)
    self.t += seconds

  def _sent(self, pid=7):
    for _ in range(int(mapd_manager.MAPD_SETTLE_S) + 2):
      self._tick(pid)
    assert self.mem.values.get("OSMDownloadLocations") == {"nations": ["TW"], "states": []}
    assert self.mapd.sent == ["nation.TW"]

  def _done(self, total=3, done=3, **kw):
    self._sent()
    self.mapd.take(total)
    self._tick(7)
    self.mapd.finish(done, **kw)
    self._tick(7)

  def test_sent_once_mapd_has_run(self):
    # msgq drops what's sent before mapd reads mapdIn (a few s after it starts)
    for _ in range(10):
      self._tick(None)
    assert "OSMDownloadLocations" not in self.mem.values and self.store.values["OsmDbUpdatesCheck"] is True
    for _ in range(int(mapd_manager.MAPD_SETTLE_S)):
      self._tick(7)
    assert "OSMDownloadLocations" not in self.mem.values and self.mapd.sent == []
    self._tick(8)  # restarted: another wait
    assert "OSMDownloadLocations" not in self.mem.values
    self._sent(8)
    assert self.store.values["OsmDbUpdatesCheck"] is False and self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] is True
    assert "OsmDownloadedDate" not in self.store.values

  def test_old_progress_removed(self):
    # an earlier download's progress isn't this one's: it was whole, this one hasn't started
    self.store.values["OSMDownloadProgress"] = {"total_files": 3, "downloaded_files": 3}
    self._sent()
    assert "OSMDownloadProgress" not in self.store.values

  def test_progress_shown(self):
    # mapd's progress, as the settings and the app read it (OsmState: OSMDownloadLocations, OSMDownloadProgress)
    self._sent()
    self.mapd.take(3, 1)
    self._tick(7)
    assert self.store.values["OSMDownloadProgress"] == {"total_files": 3, "downloaded_files": 1}
    assert self.mem.values["OSMDownloadLocations"]
    assert self.mapd.progress is not None
    self.mapd.progress = replace(self.mapd.progress, done=2)
    self._tick(7)
    assert self.store.values["OSMDownloadProgress"] == {"total_files": 3, "downloaded_files": 2}
    self.mapd.progress = None  # not sending for a moment: still going
    self._tick(7)
    assert self.mem.values["OSMDownloadLocations"] and "OsmDownloadedDate" not in self.store.values

  def test_stuck_download_given_up(self):
    # TOP: mapd stuck (its mapdExtendedOut stopped, or no file more for DOWNLOAD_STALL_S): OSMDownloadLocations stayed
    # for good (deleting the maps refused, the alert held back). Over, not finished; the alert on
    self._sent()
    self.mapd.take(3, 1)
    self._tick(7)
    self.mapd.progress = None  # mapd stopped sending, still running
    self._tick(7, mapd_manager.DOWNLOAD_SILENT_S - 1.)
    assert self.mem.values["OSMDownloadLocations"]
    self._tick(7)
    assert "OSMDownloadLocations" not in self.mem.values and "OsmDownloadedDate" not in self.store.values
    assert self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] is True
    # it comes back and goes on: taken up again
    self.mapd.take(3, 2)
    self._tick(7)
    assert self.mem.values["OSMDownloadLocations"]

  def test_download_without_progress_given_up(self):
    self._sent()
    self.mapd.take(3, 1)
    for _ in range(int(mapd_manager.DOWNLOAD_STALL_S / 60.) - 1):
      self._tick(7, 60.)  # its messages keep coming, no file more
    assert self.mem.values["OSMDownloadLocations"] and self.mapd.progress is not None
    self.mapd.progress = replace(self.mapd.progress, done=2)  # a file more: the time starts again
    self._tick(7, 60.)
    for _ in range(int(mapd_manager.DOWNLOAD_STALL_S / 60.) - 1):
      self._tick(7, 60.)
    assert self.mem.values["OSMDownloadLocations"]
    self._tick(7, 60.)
    self._tick(7, 60.)
    assert "OSMDownloadLocations" not in self.mem.values and self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] is True
    for _ in range(5):  # not taken up again as it is (mapd still shows it going)
      self._tick(7, 60.)
    assert "OSMDownloadLocations" not in self.mem.values
    self.mapd.progress = replace(self.mapd.progress, done=3, active=False)  # it ended after all
    self._tick(7)
    assert "OSMDownloadLocations" not in self.mem.values and self.mapd.sent == ["nation.TW"]

  def test_maps_from_mapd_v1(self):
    # TOP: v1's boxes are read by v2 (the same schema and paths), with every way id 0: no next way predicted, no road
    # known. The update alert until they're downloaded again or deleted: each group's oldest box looked at (a download
    # writes a group whole), when a download ended or a group came or went
    from openpilot.top.selfdrive.navigation.tests.test_mapd_offline import V2_WAY_POINTERS, V2_WAY_WORDS, sanchong_box
    v2 = sanchong_box(way_words=V2_WAY_WORDS, way_pointers=V2_WAY_POINTERS)

    def box(group: str, name: str, data: bytes, mtime: float) -> Path:
      path = self.root / "offline" / group / name
      path.parent.mkdir(parents=True, exist_ok=True)
      path.write_bytes(data)
      os.utime(path, (mtime, mtime))
      return path
    box("24/120", "25.000000_121.250000_25.250000_121.500000", v2, 1000.)  # the oldest box of all: v2's
    box("24/120", "25.250000_121.250000_25.500000_121.500000", v2, 1100.)
    old = box("26/120", "27.000000_121.250000_27.250000_121.500000", sanchong_box(), 2000.)  # another group: v1's, newer
    with mock.patch.object(mapd_manager, "maps_format", mapd_manager.MapsFormat()), \
         mock.patch.object(mapd_manager, "mapd_ok", return_value=True), mock.patch.object(mapd_manager, "maps_needed", return_value=False):
      assert mapd_manager.osm_update_required()  # the oldest box alone (v2's) missed it
      with mock.patch.object(mapd_manager, "any_group_from_mapd_v1", side_effect=AssertionError("read again")):
        assert mapd_manager.osm_update_required()  # not read every second
      old.write_bytes(v2)  # downloaded again (written over: the folders as they were)
      assert mapd_manager.osm_update_required()  # until the download ends
      self.store.values["OsmDownloadedDate"] = "1767000000.0"
      assert not mapd_manager.osm_update_required()
      shutil.rmtree(self.root / "offline" / "26")
      box("28/122", "29.000000_122.250000_29.250000_122.500000", sanchong_box(), 3000.)  # v1's again, another group
      assert mapd_manager.osm_update_required()
      shutil.rmtree(self.root / "offline" / "28" / "122")  # deleted: the alert with it, no download
      assert not mapd_manager.osm_update_required()
      # a v1 box left in a group v2 wrote (one v2 has no box for): the group's oldest
      box("24/120", "25.500000_121.250000_25.750000_121.500000", sanchong_box(), 500.)
      self.store.values["OsmDownloadedDate"] = "1767000002.0"
      assert mapd_manager.osm_update_required()
      (self.root / "offline" / "24" / "120" / "25.500000_121.250000_25.750000_121.500000").unlink()
      box("24/120", "unreadable", b"map", 0.)  # a group's oldest that isn't a box: no alert for it
      box("30/120", "unreadable", b"map", 0.)
      self.store.values["OsmDownloadedDate"] = "1767000003.0"
      assert not mapd_manager.osm_update_required()
      # its oldest broken, the next box v1's: found all the same (it was missed)
      box("30/120", "31.000000_121.250000_31.250000_121.500000", sanchong_box(), 100.)
      self.store.values["OsmDownloadedDate"] = "1767000004.0"
      assert mapd_manager.osm_update_required()
      (self.root / "offline" / "30" / "120" / "31.000000_121.250000_31.250000_121.500000").unlink()
      # a group that can't be read (an OSError) doesn't stop the others being looked at
      box("32/120", "33.000000_121.250000_33.250000_121.500000", sanchong_box(), 3000.)
      from openpilot.top.selfdrive.navigation import mapd_offline
      real = mapd_offline.box_from_mapd_v1

      def unreadable_24(path):
        if path.parent.parent.name == "24":
          raise OSError("io")
        return real(path)
      with mock.patch.object(mapd_offline, "box_from_mapd_v1", side_effect=unreadable_24):
        self.store.values["OsmDownloadedDate"] = "1767000005.0"
        assert mapd_manager.osm_update_required()

  def test_done_whole(self):
    self._done(3, 3)
    assert "OsmDownloadedDate" in self.store.values and self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] is False
    assert self.store.values["OSMDownloadProgress"] == {"total_files": 3, "downloaded_files": 3}
    assert "OSMDownloadLocations" not in self.mem.values
    (self.root / "offline" / "12").mkdir(parents=True)
    assert not mapd_manager.maps_needed()
    for _ in range(20):  # sent once
      self._tick(7)
    assert self.mapd.sent == ["nation.TW"]

  def test_files_that_failed(self):
    # mapd goes on to the next: not asked again on its own (GBs, maybe on cellular); the alert stays on
    (self.root / "offline" / "12").mkdir(parents=True)
    self._done(3, 2)
    for _ in range(20):
      self._tick(7)
    assert "OsmDownloadedDate" not in self.store.values and "OSMDownloadLocations" not in self.mem.values
    assert mapd_manager.maps_needed() and self.mapd.sent == ["nation.TW"]

  def test_cancelled_or_nothing_to_download(self):
    # cancelled (mapdIn cancelDownload), or paths mapd's menu doesn't have (0 files): not downloaded
    for total, done, cancelled in ((3, 3, True), (0, 0, False)):
      self.store.values.update(OsmDbUpdatesCheck=True)
      self.store.values.pop("OsmDownloadedDate", None)
      self.mapd, mapd_manager.download = FakeMapd(), mapd_manager.MapDownload()
      self._done(total, done, cancelled=cancelled)
      assert "OsmDownloadedDate" not in self.store.values and self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] is True
      assert "OSMDownloadLocations" not in self.mem.values, (total, cancelled)

  def test_sent_again_until_mapd_takes_it(self):
    # mapd wasn't reading mapdIn yet: sent again every TAKE_TIMEOUT_S, SEND_TRIES times, then not finished
    self._sent()
    for tries in range(2, mapd_manager.SEND_TRIES + 1):
      for _ in range(int(mapd_manager.TAKE_TIMEOUT_S)):
        self._tick(7)
      assert self.mapd.sent == ["nation.TW"] * tries and self.mem.values["OSMDownloadLocations"]
    for _ in range(int(mapd_manager.TAKE_TIMEOUT_S)):
      self._tick(7)
    assert self.mapd.sent == ["nation.TW"] * mapd_manager.SEND_TRIES and "OSMDownloadLocations" not in self.mem.values
    assert "OsmDownloadedDate" not in self.store.values and self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] is True

  def test_taken_on_a_later_try(self):
    self._sent()
    for _ in range(int(mapd_manager.TAKE_TIMEOUT_S)):
      self._tick(7)
    self.mapd.take(3)
    self._tick(7)
    self.mapd.finish(3)
    self._tick(7)
    assert "OsmDownloadedDate" in self.store.values and len(self.mapd.sent) == 2

  def test_done_between_two_messages(self):
    # mapd says how it's going once a second: a download over before that is seen only finished
    self._sent()
    self.mapd.take(2)
    self.mapd.finish(2)
    self._tick(7)
    assert "OsmDownloadedDate" in self.store.values and "OSMDownloadLocations" not in self.mem.values

  def test_the_same_download_again(self):
    # mapd shows its last download until the next: the same paths, done, isn't this one until it changes
    self.mapd.sent.append("nation.TW")
    self.mapd.take(3)
    self.mapd.finish(2)  # the last one: 2 of 3
    self.mapd.sent.clear()
    self._sent()
    self._tick(7)
    assert self.mem.values["OSMDownloadLocations"] and self.store.values[mapd_manager.DOWNLOAD_INCOMPLETE] is True
    self.mapd.take(3)
    self._tick(7)
    self.mapd.finish(3)
    self._tick(7)
    assert "OsmDownloadedDate" in self.store.values
    # and if it never looks different (done again the same, between two messages): how it went after the tries
    self.store.values.update(OsmDbUpdatesCheck=True)
    self.store.values.pop("OsmDownloadedDate")
    self.mapd.sent.clear()
    self._sent()
    for _ in range(int(mapd_manager.TAKE_TIMEOUT_S) * mapd_manager.SEND_TRIES):
      self._tick(7)
    assert "OsmDownloadedDate" in self.store.values and "OSMDownloadLocations" not in self.mem.values

  def test_mapd_restarted_meanwhile(self):
    # a mapd that stops forgets the download: the files it had before aren't all
    self._sent()
    self.mapd.take(3, 3)
    self._tick(7)
    self._tick(9)
    assert "OsmDownloadedDate" not in self.store.values and mapd_manager.maps_needed()
    assert "OSMDownloadLocations" not in self.mem.values

  def test_going_when_mapd_manager_restarted(self):
    self._sent()
    self.mapd.take(3, 1)
    mapd_manager.download = mapd_manager.MapDownload()
    self._tick(7)
    assert self.mem.values["OSMDownloadLocations"]
    self.mapd.finish(3)
    self._tick(7)
    assert "OsmDownloadedDate" in self.store.values and self.mapd.sent == ["nation.TW"]

  def test_rebooted_meanwhile(self):
    # the request (memory) gone, DOWNLOAD_INCOMPLETE (persistent) not: the alert asks for it again
    self._sent()
    self.mem.values.clear()
    mapd_manager.download = mapd_manager.MapDownload()
    self.mapd = FakeMapd()
    for _ in range(10):
      self._tick(7)
    assert "OSMDownloadLocations" not in self.mem.values and mapd_manager.maps_needed()

  def test_none_going_left_over(self):
    # an earlier mapd_manager's OSMDownloadLocations, with nothing going: removed (maps_needed reads it)
    self.store.values["OsmDbUpdatesCheck"] = False
    self.mem.values["OSMDownloadLocations"] = {"nations": ["TW"], "states": []}
    self._tick(7)
    assert "OSMDownloadLocations" not in self.mem.values

  def test_download_msg_and_progress(self):
    msg = mapd_manager.download_msg("nation.TW,us_state.CA")
    assert msg.which() == "mapdIn" and str(msg.mapdIn.type) == "download" and msg.mapdIn.str == "nation.TW,us_state.CA"
    ext = log.Event.new_message().init("mapdExtendedOut")
    p = ext.init("downloadProgress")
    p.active, p.totalFiles, p.downloadedFiles = True, 3, 1
    p.locations = ["nation.TW"]
    sm = mock.MagicMock()
    sm.alive, sm.seen = {"mapdExtendedOut": True}, {"mapdExtendedOut": True}
    sm.__getitem__.return_value = ext
    assert mapd_manager.mapd_progress(sm) == mapd_manager.Progress(True, False, 3, 1, ("nation.TW",))
    for alive, seen in ((False, True), (True, False)):
      sm.alive, sm.seen = {"mapdExtendedOut": alive}, {"mapdExtendedOut": seen}
      assert mapd_manager.mapd_progress(sm) is None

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

  def test_waits_for_a_download_not_ours(self):
    # mapd busy with another download (an earlier mapd_manager's, mapd's CLI): shown, and this one sent once it's done
    self.mapd.sent.append("nation.JP")
    self.mapd.take(5, 1)
    for _ in range(int(mapd_manager.MAPD_SETTLE_S) + 2):
      self._tick(7)
    assert self.mapd.sent == ["nation.JP"] and self.mem.values["OSMDownloadLocations"]
    assert self.store.values["OSMDownloadProgress"] == {"total_files": 5, "downloaded_files": 1}
    self.mapd.finish(5)
    self._tick(7)
    self._tick(7)
    assert self.mapd.sent == ["nation.JP", "nation.TW"]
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


class TestMapdSettings(OpenpilotTestCase):
  """TOP: M-TSC's curve speeds at MAPD_CURVE_LAT_A (v1.12.0's 2.0 m/s^2) for every personality, in mapd's own settings
  (MapdSettings, which it reads over its defaults), and the running mapd on them"""

  def setup_method(self):
    self.store = FakeParams()
    self.sent: list[int] = []
    self.patches = [mock.patch.object(mapd_manager, "params", self.store),
                    mock.patch.object(mapd_manager, "settings_sync", mapd_manager.MapdSettingsSync())]
    for p in self.patches:
      p.start()

  def teardown_method(self):
    for p in self.patches:
      p.stop()

  @staticmethod
  def _mapd_json(lat_a: float | dict) -> str:
    """mapdExtendedOut.settings: all of mapd's settings as JSON"""
    values = lat_a if isinstance(lat_a, dict) else dict.fromkeys(mapd_manager.MAPD_PERSONALITIES, lat_a)
    return json.dumps({"settings_version": 2, "speed_limit_control_enabled": False,
                       "personalities": {p: {"target_speed_jerk": 0.6, "map_curve_target_lat_a": v} for p, v in values.items()}})

  def test_written_over_what_mapd_saved(self):
    mapd_manager.write_mapd_settings()  # none yet: only TOP's
    assert self.store.values["MapdSettings"] == {"personalities": {p: {"map_curve_target_lat_a": 2.0} for p in mapd_manager.MAPD_PERSONALITIES}}
    saved = json.loads(self._mapd_json(2.2))  # what mapd saved (all of them, its defaults' 2.2)
    self.store.values["MapdSettings"] = saved
    mapd_manager.write_mapd_settings()
    written = self.store.values["MapdSettings"]
    assert written["settings_version"] == 2 and written["speed_limit_control_enabled"] is False  # the rest as it was
    for p in mapd_manager.MAPD_PERSONALITIES:
      assert written["personalities"][p] == {"target_speed_jerk": 0.6, "map_curve_target_lat_a": 2.0}, p
    for bad in ("x", [1], {"personalities": "x"}, {"personalities": {"relaxed": 5}}):
      self.store.values["MapdSettings"] = bad
      mapd_manager.write_mapd_settings()
      assert mapd_manager.mapd_curve_lat_a_applied(json.dumps(self.store.values["MapdSettings"])) is True, bad

  def test_written_only_when_it_changes(self):
    mapd_manager.write_mapd_settings()
    with mock.patch.object(self.store, "put") as put:
      mapd_manager.write_mapd_settings()
    put.assert_not_called()

  def test_applied(self):
    assert mapd_manager.mapd_curve_lat_a_applied(self._mapd_json(2.0)) is True
    assert mapd_manager.mapd_curve_lat_a_applied(self._mapd_json(2.2)) is False
    assert mapd_manager.mapd_curve_lat_a_applied(self._mapd_json({"relaxed": 2.0, "standard": 2.0, "aggressive": 2.4})) is False
    for unknown in ("", "{", "[]", json.dumps({"personalities": {}}), json.dumps({"personalities": {"relaxed": {}}})):
      assert mapd_manager.mapd_curve_lat_a_applied(unknown) is None, unknown

  def _tick(self, pid, t: float, settings: str | None):
    mapd_manager.settings_sync.update(pid, t, settings, lambda: self.sent.append(1))

  def test_mapd_asked_to_read_them_again(self):
    # mapd read its settings before mapd_manager wrote them, or saved its own: written again, mapd asked to read them
    for t in range(int(mapd_manager.MAPD_SETTLE_S)):
      self._tick(7, float(t), self._mapd_json(2.2))
    assert self.sent == []  # not before it reads mapdIn
    self._tick(7, mapd_manager.MAPD_SETTLE_S, self._mapd_json(2.2))
    assert self.sent == [1] and mapd_manager.mapd_curve_lat_a_applied(json.dumps(self.store.values["MapdSettings"]))
    for t in range(1, int(mapd_manager.SETTINGS_RESEND_S)):
      self._tick(7, mapd_manager.MAPD_SETTLE_S + t, self._mapd_json(2.2))
    assert self.sent == [1]  # once SETTINGS_RESEND_S
    self._tick(7, mapd_manager.MAPD_SETTLE_S + mapd_manager.SETTINGS_RESEND_S, self._mapd_json(2.2))
    assert self.sent == [1, 1]
    for t in range(30):  # it has them
      self._tick(7, 100. + t, self._mapd_json(2.0))
    assert self.sent == [1, 1]

  def test_settings_not_known_asked_again(self):
    # TOP: settings mapd sends that can't be told (not its JSON) were never asked again, and M-TSC takes no curve speed
    # while they can't be told: off for good. Asked as other settings are, once SETTINGS_RESEND_S; logged once a mapd
    with mock.patch.object(mapd_manager, "cloudlog") as log:
      for t in range(int(mapd_manager.MAPD_SETTLE_S + 2 * mapd_manager.SETTINGS_RESEND_S) + 1):
        self._tick(7, float(t), "" if t % 2 else "{")
      assert self.sent == [1, 1, 1] and log.warning.call_count == 1
      for t in range(30):  # it has them now
        self._tick(7, 100. + t, self._mapd_json(2.0))
      assert self.sent == [1, 1, 1]
      self._tick(8, 200., "")  # another mapd: logged again once it's asked
      self._tick(8, 200. + mapd_manager.MAPD_SETTLE_S, "")
      assert self.sent == [1, 1, 1, 1] and log.warning.call_count == 2

  def test_nothing_asked_without_mapd_or_its_settings(self):
    for pid, settings in ((None, self._mapd_json(2.2)), (7, None), (7, self._mapd_json(2.0))):
      sync = mapd_manager.MapdSettingsSync()
      for t in range(30):
        sync.update(pid, float(t), settings, lambda: self.sent.append(1))
      assert self.sent == [], (pid, settings)

  def test_new_mapd_waited_for(self):
    self._tick(7, 0., self._mapd_json(2.0))
    self._tick(8, 20., self._mapd_json(2.2))  # restarted
    assert self.sent == []
    self._tick(8, 20. + mapd_manager.MAPD_SETTLE_S, self._mapd_json(2.2))
    assert self.sent == [1]

  def test_new_mapd_not_held_by_the_last_ask(self):
    # the mapd before it was asked a moment ago: another mapd is asked once it reads mapdIn, not SETTINGS_RESEND_S later
    self._tick(7, 0., self._mapd_json(2.2))
    self._tick(7, mapd_manager.MAPD_SETTLE_S, self._mapd_json(2.2))
    self._tick(8, mapd_manager.MAPD_SETTLE_S + 0.5, self._mapd_json(2.2))
    self._tick(8, 2 * mapd_manager.MAPD_SETTLE_S + 0.5, self._mapd_json(2.2))
    assert len(self.sent) == 2 and 2 * mapd_manager.MAPD_SETTLE_S + 0.5 - mapd_manager.MAPD_SETTLE_S < mapd_manager.SETTINGS_RESEND_S

  def test_reload_msg(self):
    msg = mapd_manager.reload_settings_msg()
    assert msg.which() == "mapdIn" and str(msg.mapdIn.type) == "reloadSettings"
