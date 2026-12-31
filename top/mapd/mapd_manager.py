#!/usr/bin/env python3
"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import json
import platform
import os
import glob
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom
from openpilot.cereal.services import SERVICE_LIST
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper, config_realtime_process
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.top.mapd.live_map_data.osm_map_data import OsmMapData
from openpilot.common.hardware.hw import Paths
from openpilot.top.mapd import MAPD_CURVE_LAT_A, MAPD_PATH, MAPD_PERSONALITIES, mapd_curve_lat_a_applied
from openpilot.top.mapd.road_level import RoadLevelChoice, road_level_msg
from openpilot.top.mapd.mapd_installer import VERSION, mapd_ok, update_installed_version
from openpilot.top.mapd.tw_limits.update import UpdateRunner

# PFEIFER - MAPD {{
params = Params()
mem_params = Params("/dev/shm/params") if platform.system() != "Darwin" else params
# }} PFEIFER - MAPD


def old_osm_data() -> list[str]:
  """TOP: what older mapd versions left in the OSM folder (db, v*); mapd keeps its maps in <root>/offline. Globbed: "v*"
  is a pattern, which os.path.exists never matched, so those were never cleaned up nor asked to be updated."""
  return sorted(glob.glob(f"{Paths.mapd_root()}/db") + glob.glob(f"{Paths.mapd_root()}/v*"))


# TOP (B-29): the last download asked of mapd hasn't finished whole (persistent: also cut short by a restart)
DOWNLOAD_INCOMPLETE = "OsmDownloadIncomplete"
# s mapd runs (the same pid) before a download goes to it: mapd (v2) reads mapdIn once it's set up, ~6 s after it
# starts (it tries to read its settings, MapdSettings, 5 times a second apart first), and msgq drops what's sent before
# a reader is there
MAPD_SETTLE_S = 8.
# s for mapd to show it took a download (mapdExtendedOut, once a second) before it's sent again, and how many times
TAKE_TIMEOUT_S = 10.
SEND_TRIES = 3
# TOP: s a download mapd took may go without mapd showing how it goes (mapdExtendedOut stopped: mapd stuck), or without
# a file more (its progress is in files, a country's ~100 MB each: at 0.5 Mbit/s 27 min): then it's over, not finished.
# It kept OSMDownloadLocations up for good (deleting the maps refused, the not-finished alert held back)
DOWNLOAD_SILENT_S = 60.
DOWNLOAD_STALL_S = 30 * 60.


def offline_maps() -> bool:
  """TOP (B-29): mapd has maps (<root>/offline has something in it)"""
  try:
    with os.scandir(os.path.join(Paths.mapd_root(), "offline")) as entries:
      return any(True for _ in entries)
  except OSError:
    return False


def maps_needed() -> bool:
  """TOP (B-29): a country is picked, and its maps were deleted, never downloaded, or the last download didn't finish,
  and none is asked for or going. The alert had none of these: a download lost on the way said nothing"""
  if not (params.get_bool("OsmLocal") and params.get("OsmLocationName")):
    return False
  if params.get_bool("OsmDbUpdatesCheck") or mem_params.get("OSMDownloadLocations"):
    return False
  return params.get_bool(DOWNLOAD_INCOMPLETE) or not offline_maps()


class MapsFormat:
  """TOP: maps mapd v1 downloaded, kept in the same place and read by v2 (the same schema and paths), but its boxes have no
  way ids (top/selfdrive/navigation/mapd_offline.from_mapd_v1): v2 predicts no next way (curve speeds and limits ahead
  across ways), and mapdOut's way is 0. A download writes a 2-degree group whole (a tar each): each group's oldest box
  is looked at (its first 64 KB), when a download ended or a group came or went (the folders' times), not every second"""
  def __init__(self):
    self.key: tuple | None = None
    self.old = False

  def old_maps(self) -> bool:
    key = (params.get("OsmDownloadedDate"), offline_folders())
    if key != self.key:
      self.key = key
      self.old = any_group_from_mapd_v1()
    return self.old


def offline_folders() -> tuple:
  """offline/ and its latitude folders' modification times: a group (offline/<lat>/<lon>) added or deleted changes them"""
  root = Path(Paths.mapd_root(), "offline")
  try:
    return (root.stat().st_mtime_ns, tuple(sorted((p.name, p.stat().st_mtime_ns) for p in root.iterdir() if p.is_dir())))
  except OSError:
    return ()


# boxes of a group looked at, oldest first, for one that's a box (one broken or unreadable: the next)
GROUP_BOXES_TRIED = 5


def any_group_from_mapd_v1() -> bool:
  try:
    groups = sorted(g for g in Path(Paths.mapd_root(), "offline").glob("*/*") if g.is_dir())
  except OSError:
    return False
  for group in groups:  # TOP: one group that can't be read doesn't stop the others being looked at
    if group_from_mapd_v1(group):
      cloudlog.warning(f"mapd: maps from mapd v1 ({group.parent.name}/{group.name}), to be downloaded again")
      return True
  return False


def group_from_mapd_v1(group: Path) -> bool:
  """the group's oldest box that is one (up to GROUP_BOXES_TRIED) is mapd v1's"""
  from openpilot.top.selfdrive.navigation.mapd_offline import box_from_mapd_v1
  try:
    boxes = sorted((p.stat().st_mtime, p) for p in group.iterdir() if p.is_file())
  except OSError:
    return False
  for _, path in boxes[:GROUP_BOXES_TRIED]:
    try:
      found = box_from_mapd_v1(path)
    except OSError:
      continue
    if found is not None:
      return found
  return False


maps_format = MapsFormat()


def osm_update_required() -> bool:
  """For the offroad alert, every second: only the top level, not every file in it. TOP (B-32): and the binary as
  mapd_ok() takes it: there, runnable and the one TOP ships. One that wasn't passed isfile, with no alert, and the
  settings page waited for its version forever. TOP (B-29): and maps_needed(). TOP: and maps from mapd v1 (MapsFormat)"""
  return bool(old_osm_data()) or not mapd_ok(MAPD_PATH) or maps_needed() or maps_format.old_maps()


def get_files_for_cleanup() -> list[str]:
  """TOP (F-74): only what older mapd versions left in the OSM folder. Not the mapd binary (MAPD_PATH): it comes with
  this branch (third_party), and a directory at its path was removed with everything in it. TOP (B-36): their top
  level, which cleanup_old_osm_data removes with all in it: every file under them was listed first (minutes for an
  old db's tiles, mapd_manager stuck meanwhile), then stat'ed after its folder was gone"""
  return old_osm_data()


def cleanup_old_osm_data(files_to_remove: list[str]) -> None:
  """TOP (F-74): what can't be removed is logged and left. An exception here stopped mapd_manager before
  OsmDbUpdatesCheck was cleared: it started again, failed again, and the maps were never downloaded"""
  for file in files_to_remove:
    # Remove trailing slash if path is file
    if file.endswith('/') and os.path.isfile(file[:-1]):
      file = file[:-1]
    try:
      # Try to remove as file or symbolic link first
      if os.path.islink(file) or os.path.isfile(file):
        os.remove(file)
      elif os.path.isdir(file):  # If it's a directory
        shutil.rmtree(file)
    except OSError:
      cloudlog.exception(f"mapd: couldn't remove {file}")


def download_paths(request: dict) -> list[str]:
  """mapd (v2)'s download paths for a request: "<menu>.<key>" of its download menu (settings/download_menu.json:
  nation.<ISO code>, us_state.<code>), the same codes as the lists the settings pick from"""
  return [f"nation.{n}" for n in request["nations"]] + [f"us_state.{s}" for s in request["states"]]


@dataclass(frozen=True)
class Progress:
  """mapd (v2)'s download progress (mapdExtendedOut.downloadProgress): its last download's, kept when it ended"""
  active: bool = False
  cancelled: bool = False
  total: int = 0
  done: int = 0
  locations: tuple[str, ...] = ()

  @staticmethod
  def from_msg(p) -> "Progress":
    return Progress(bool(p.active), bool(p.cancelled), int(p.totalFiles), int(p.downloadedFiles),
                    tuple(str(x) for x in p.locations))


class MapDownload:
  """TOP (B-29): a download goes to mapd once it has run MAPD_SETTLE_S, and is done when mapd finished it whole. The
  date was written when it was asked for, and the request put where mapd's start, or a reboot, emptied it: a download
  lost on the way showed as done, with no alert.

  mapd (v2) takes a download from mapdIn (type download, its paths), and says how it's going on mapdExtendedOut, once a
  second: its last download's paths and files, and whether it's going. That's mirrored to the params the settings and
  the app show (OSMDownloadLocations while it's going, OSMDownloadProgress). Sent again if mapd doesn't show it took
  it (a mapdIn it wasn't reading yet). A download that doesn't finish whole isn't asked again on its own (GBs, maybe on
  cellular by then): DOWNLOAD_INCOMPLETE keeps the alert on until it's downloaded again. OsmDbUpdatesCheck stays on
  until the request went to mapd: the settings say "Download starting..." meanwhile"""
  def __init__(self):
    self.request: dict | None = None  # asked for (OsmDbUpdatesCheck), not with mapd yet
    self.sent_pid: int | None = None  # the mapd it went to, while it's going
    self.paths: tuple[str, ...] = ()
    self.taken = False  # mapd showed it has it
    self.sent_at = 0.
    self.tries = 0
    self.before: Progress | None = None  # mapd's progress when it was sent: its last download's
    self.seen: Progress | None = None  # mapd's progress for it, and when it last moved or came
    self.moved_at = 0.
    self.heard_at = 0.
    self.stalled: Progress | None = None  # the progress a download was given up at (not taken up again as it is)
    self.mapd_pid: int | None = None
    self.mapd_since = 0.

  def ask(self, nations: list[str], states: list[str]) -> None:
    self.request = {"nations": nations, "states": states}

  def _mapd_settled(self, pid: int | None, now: float) -> bool:
    if pid != self.mapd_pid:
      self.mapd_pid, self.mapd_since = pid, now
    return pid is not None and now - self.mapd_since >= MAPD_SETTLE_S

  def _take(self, now: float) -> None:
    self.taken, self.seen, self.moved_at, self.heard_at = True, None, now, now

  def _end(self, progress: Progress | None, pid: int | None) -> None:
    total, done = (progress.total, progress.done) if progress is not None else (0, 0)
    if progress is not None and not progress.cancelled and total > 0 and done >= total:
      params.put("OsmDownloadedDate", str(datetime.now().timestamp()))
      params.put_bool(DOWNLOAD_INCOMPLETE, False)
      cloudlog.warning(f"mapd: maps downloaded, {done} files")
    else:  # files that failed, nothing for these paths, or mapd stopped (it forgets the download)
      cloudlog.warning(f"mapd: map download not finished ({done}/{total} files, mapd {self.sent_pid} -> {pid})")
    mem_params.remove("OSMDownloadLocations")
    self.sent_pid, self.taken, self.before = None, False, None

  def _send(self, send: Callable[[str], None], now: float) -> None:
    send(",".join(self.paths))
    self.sent_at = now
    self.tries += 1

  def update(self, pid: int | None, now: float, progress: Progress | None, send: Callable[[str], None]) -> None:
    """pid: mapd's, None while it isn't running. progress: its mapdExtendedOut's, None while it isn't sending that"""
    settled = self._mapd_settled(pid, now)
    if self.stalled is not None and progress != self.stalled:
      self.stalled = None
    if self.sent_pid is None and pid is not None and progress is not None and progress.active and self.stalled is None:
      # going when mapd_manager (re)started
      self.sent_pid, self.paths, self.before = pid, progress.locations, None
      self._take(now)
      mem_params.put("OSMDownloadLocations", {"locations": list(progress.locations)})
    if self.sent_pid is not None:
      if pid != self.sent_pid:
        self._end(None, pid)
        return
      ours = progress is not None and progress.locations == self.paths
      if not self.taken and ours and (progress.active or progress != self.before):
        self._take(now)
      if self.taken:
        if ours:
          self.heard_at = now
          if progress != self.seen:
            self.seen, self.moved_at = progress, now
          params.put("OSMDownloadProgress", {"total_files": progress.total, "downloaded_files": progress.done})
          if not progress.active:
            self._end(progress, pid)
            return
        if now - self.heard_at >= DOWNLOAD_SILENT_S or now - self.moved_at >= DOWNLOAD_STALL_S:
          cloudlog.warning(f"mapd: map download stuck ({'no progress' if ours else 'not heard from mapd'}), given up")
          self.stalled = progress if ours else None
          self._end(None, pid)
        return
      if now - self.sent_at >= TAKE_TIMEOUT_S:
        if self.tries < SEND_TRIES:
          self._send(send, now)
        else:  # never seen taken: what mapd shows for these paths, if anything, is how it went (the same again)
          self._end(progress if ours else None, pid)
      return
    if mem_params.get("OSMDownloadLocations") is not None:
      mem_params.remove("OSMDownloadLocations")  # none going: an earlier mapd_manager's
    if self.request is not None and settled:
      params.remove("OSMDownloadProgress")  # an earlier download's isn't this one's
      params.put_bool(DOWNLOAD_INCOMPLETE, True)
      mem_params.put("OSMDownloadLocations", self.request)
      params.put_bool("OsmDbUpdatesCheck", False)
      self.paths, self.taken, self.tries, self.before = tuple(download_paths(self.request)), False, 0, progress
      print(f"Downloading maps for {json.dumps(self.request)}: {','.join(self.paths)}")
      self.request, self.sent_pid = None, pid
      self._send(send, now)


download = MapDownload()


def request_refresh_osm_location_data(nations: list[str], states: list[str] | None = None) -> None:
  """TOP (B-29): asked of mapd by download, once mapd runs"""
  download.ask(nations, states or [])


def filter_nations_and_states(nations: list[str], states: list[str] | None = None) -> tuple[list[str], list[str]]:
  """Filters and prepares nation and state data for OSM map download.

  If the nation is 'US' and a specific state is provided, the nation 'US' is removed from the list.
  If the nation is 'US' and the state is 'All', the 'All' is removed from the list.
  The idea behind these filters is that if a specific state in the US is provided,
  there's no need to download map data for the entire US. Conversely,
  if the state is unspecified (i.e., 'All'), we intend to download map data for the whole US,
  and 'All' isn't a valid state name, so it's removed.

  Parameters:
  nations (list): A list of nations for which the map data is to be downloaded.
  states (list, optional): A list of states for which the map data is to be downloaded. Defaults to None.

  Returns:
  tuple: Two lists. The first list is filtered nations and the second list is filtered states.
  """

  if "US" in nations and states and not any(x.lower() == "all" for x in states):
    # If a specific state in the US is provided, remove 'US' from nations
    nations.remove("US")
  elif "US" in nations and states and any(x.lower() == "all" for x in states):
    # If 'All' is provided as a state (case invariant), remove those instances from states
    states = [x for x in states if x.lower() != "all"]
  elif "US" not in nations and states and any(x.lower() == "all" for x in states):
    # TOP (B-33): as the checks, any case: remove("All") raised on "all"
    states = [x for x in states if x.lower() != "all"]
  return nations, states or []


def update_osm_db() -> None:
  # last_downloaded_date = params.get("OsmDownloadedDate", return_default=True)
  # if params.get_bool("OsmDbUpdatesCheck") or time.monotonic() - last_downloaded_date >= 604800:  # 7 days * 24 hours/day * 60
  if params.get_bool("OsmDbUpdatesCheck"):
    if download.request is None:  # TOP (B-29): once an ask: it's asked again each loop until it went to mapd
      cleanup_old_osm_data(get_files_for_cleanup())
    country = params.get("OsmLocationName", return_default=True)
    # TOP (B-35): a state is the US's: one left from before a switch to another country (the settings clear it only on
    # their next refresh) was downloaded with it, GBs
    state = params.get("OsmStateName", return_default=True) if country == "US" else None
    if not country:
      # nothing picked (set to None after the download was asked): no request for [None], no date of one
      params.put_bool("OsmDbUpdatesCheck", False)
      download.request = None
    else:
      filtered_nations, filtered_states = filter_nations_and_states([country], [state] if state else [])
      request_refresh_osm_location_data(filtered_nations, filtered_states)


def make_mapd_root() -> None:
  """the folder mapd keeps the maps in. TOP: with its parents (a PC's ~/.comma/media/0 isn't there), and logged, not
  raised, when it can't be made: only FileExists and Permission were caught, anything else (no parent) crashed
  mapd_manager, started again to crash the same way"""
  try:
    os.makedirs(Paths.mapd_root(), exist_ok=True)
  except OSError:
    cloudlog.exception(f"mapd: failed to make {Paths.mapd_root()}")


def download_msg(paths: str):
  """mapdIn asking mapd (v2) to download paths (download_paths, comma-separated)"""
  msg = messaging.new_message('mapdIn')
  msg.mapdIn.type = custom.MapdInputType.download
  msg.mapdIn.str = paths
  return msg


def reload_settings_msg():
  """mapdIn asking mapd (v2) to read its settings again (MapdSettings over its defaults)"""
  msg = messaging.new_message('mapdIn')
  msg.mapdIn.type = custom.MapdInputType.reloadSettings
  return msg


# s between asking mapd to read its settings again while they aren't TOP's (MapdSettingsSync)
SETTINGS_RESEND_S = 10.


def mapd_settings_with_curve_lat_a(settings) -> dict:
  """mapd's settings (MapdSettings: what it saved, or nothing yet) with MAPD_CURVE_LAT_A, the rest as they were: mapd
  reads them over its defaults, and saves them all once it had to wait for them (LoadWithRetries)"""
  out = dict(settings) if isinstance(settings, dict) else {}
  personalities = dict(out["personalities"]) if isinstance(out.get("personalities"), dict) else {}
  for name in MAPD_PERSONALITIES:
    personality = dict(personalities[name]) if isinstance(personalities.get(name), dict) else {}
    personality["map_curve_target_lat_a"] = MAPD_CURVE_LAT_A
    personalities[name] = personality
  out["personalities"] = personalities
  return out


def write_mapd_settings() -> None:
  """MapdSettings with TOP's curve lateral acceleration, written only when that changes it. Before mapd starts, it
  doesn't wait for them either (5 s, a try a second, while there are none)"""
  try:
    current = params.get("MapdSettings")
    wanted = mapd_settings_with_curve_lat_a(current)
    if current != wanted:
      params.put("MapdSettings", wanted)
  except Exception:
    cloudlog.exception("mapd: couldn't write MapdSettings")


class MapdSettingsSync:
  """TOP: mapd reads its settings when it starts, maybe before mapd_manager wrote them (both start with manager), or
  saved its own over them then: while its mapdExtendedOut shows other curve settings, or settings that can't be told
  (not its JSON: M-TSC takes no curve speed then, and was off for good), they're written again and it's asked to read
  them (once SETTINGS_RESEND_S, a mapd that has run MAPD_SETTLE_S: it reads mapdIn once it's set up); logged once a mapd"""
  def __init__(self):
    self.mapd_pid: int | None = None
    self.mapd_since = 0.
    self.asked_at: float | None = None
    self.logged = False

  def update(self, pid: int | None, now: float, settings_text: str | None, send: Callable[[], None]) -> None:
    """settings_text: mapdExtendedOut.settings, None while mapd isn't sending it"""
    if pid != self.mapd_pid:
      self.mapd_pid, self.mapd_since, self.asked_at, self.logged = pid, now, None, False
    if pid is None or settings_text is None or now - self.mapd_since < MAPD_SETTLE_S:
      return
    applied = mapd_curve_lat_a_applied(settings_text)
    if applied is True:
      return
    if self.asked_at is not None and now - self.asked_at < SETTINGS_RESEND_S:
      return
    write_mapd_settings()
    send()
    self.asked_at = now
    if not self.logged:
      self.logged = True
      what = "not TOP's" if applied is False else "not known (not its JSON)"
      cloudlog.warning(f"mapd: curve settings {what}, asked mapd to read them again")


settings_sync = MapdSettingsSync()


def mapd_progress(sm: messaging.SubMaster) -> Progress | None:
  """mapd's download progress, None while mapd isn't sending it (SubMaster keeps its last message)"""
  if not (sm.alive['mapdExtendedOut'] and sm.seen['mapdExtendedOut']):
    return None
  return Progress.from_msg(sm['mapdExtendedOut'].downloadProgress)


def mapd_settings_text(sm: messaging.SubMaster) -> str | None:
  """mapd's settings as it runs with them (JSON), None while mapd isn't sending them"""
  if not (sm.alive['mapdExtendedOut'] and sm.seen['mapdExtendedOut']):
    return None
  return str(sm['mapdExtendedOut'].settings)


# TOP: liveMapDataTOP's rate, 5 Hz: at 1 Hz a road mapd took (a turn, a ramp) and its limit came up to a second late,
# half a second on average. The rest (the alert, downloads, mapd's settings) is once a second, as it was
LIVE_MAP_HZ = round(SERVICE_LIST['liveMapDataTOP'].frequency)


# s between logging that a part of the loop fails (Guard)
GUARD_LOG_S = 60.


class Guard:
  """TOP: a part of the loop that raises is logged, and tried again its next time; the rest goes on. Raising ended
  mapd_manager: started again, it did the same work and ended the same way, and no road, limit or speed camera came"""
  def __init__(self) -> None:
    self.logged: dict[str, float] = {}

  def __call__(self, name: str, part: Callable, *args):
    """what part returns, None if it raised"""
    try:
      return part(*args)
    except Exception:
      now = time.monotonic()
      if now - self.logged.get(name, -GUARD_LOG_S) >= GUARD_LOG_S:
        self.logged[name] = now
        cloudlog.exception(f"mapd_manager: {name} failed")
      return None


def update_osm_alert() -> None:
  show_alert = osm_update_required() and params.get_bool("OsmLocal")
  set_offroad_alert("Offroad_OSMUpdateRequired", show_alert, "This alert will be cleared when new maps are downloaded.")


def pass_on_road_level(road_level: RoadLevelChoice, shown: str, pm: messaging.PubMaster) -> None:
  if (level := road_level.poll(time.monotonic(), shown)) is not None:
    try:
      pm.send('mapdIn', road_level_msg(level))
    except Exception:
      road_level.last_t = None  # not passed on: again the next time, while the choice is a new one
      raise


def main_thread():
  config_realtime_process([0, 1, 2, 3], 5)

  rk = Ratekeeper(LIVE_MAP_HZ, print_delay_threshold=None)
  live_map_top = OsmMapData()
  sm = messaging.SubMaster(['mapdExtendedOut'])
  pm = messaging.PubMaster(['mapdIn'])
  tw_limits_update = UpdateRunner(params)
  road_level = RoadLevelChoice(params)

  make_mapd_root()
  write_mapd_settings()

  guard = Guard()
  version_told: bool | None = None  # None: not yet, or it failed

  while True:
    guard("tick", live_map_top.tick)
    guard("road level", pass_on_road_level, road_level, live_map_top.road_level, pm)  # at once, not once a second
    if rk.frame % LIVE_MAP_HZ == 0:
      if version_told is None:
        version_told = guard("mapd's version", update_installed_version, VERSION, params)
      guard("alert", update_osm_alert)
      guard("maps", update_osm_db)
      guard("mapd's messages", sm.update, 0)
      now = time.monotonic()
      guard("download", lambda now: download.update(live_map_top.mapd_pid(), now, mapd_progress(sm),  # TOP (B-29)
                                                    lambda paths: pm.send('mapdIn', download_msg(paths))), now)
      guard("settings", lambda now: settings_sync.update(live_map_top.mapd_pid(), now, mapd_settings_text(sm),
                                                         lambda: pm.send('mapdIn', reload_settings_msg())), now)
      guard("speed limit data", lambda now: tw_limits_update.update(now, live_map_top.tw_limits.built), now)
    rk.keep_time()


def main():
  main_thread()


if __name__ == "__main__":
  main()
