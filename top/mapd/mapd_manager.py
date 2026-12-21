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
from datetime import datetime

from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper, config_realtime_process
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.top.mapd.live_map_data.osm_map_data import OsmMapData
from openpilot.common.hardware.hw import Paths
from openpilot.top.mapd import MAPD_PATH
from openpilot.top.mapd.mapd_installer import VERSION, mapd_ok, update_installed_version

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
# s mapd runs (the same pid) before a download goes to it: it empties OSMDownloadLocations when it starts (ResetParams)
MAPD_SETTLE_S = 5.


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


def osm_update_required() -> bool:
  """For the offroad alert, every second: only the top level, not every file in it. TOP (B-32): and the binary as
  mapd_ok() takes it: there, runnable and the one TOP ships. One that wasn't passed isfile, with no alert, and the
  settings page waited for its version forever. TOP (B-29): and maps_needed()"""
  return bool(old_osm_data()) or not mapd_ok(MAPD_PATH) or maps_needed()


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


def download_progress() -> tuple[int, int]:
  """(total files, downloaded files) of mapd's download: it writes them after each file it got, none for one it didn't"""
  progress = params.get("OSMDownloadProgress")
  if isinstance(progress, (str, bytes)):
    try:
      progress = json.loads(progress)
    except ValueError:
      progress = None
  if not isinstance(progress, dict):
    return 0, 0
  try:
    return int(progress.get("total_files", 0) or 0), int(progress.get("downloaded_files", 0) or 0)
  except (TypeError, ValueError, OverflowError):
    return 0, 0


class MapDownload:
  """TOP (B-29): a download goes to mapd once it has run MAPD_SETTLE_S (mapd empties the request when it starts), and
  is done when mapd finished it whole. The date was written when it was asked for, and the request put where mapd's
  start, or a reboot, emptied it: a download lost on the way showed as done, with no alert.

  mapd (v1.12.0) downloads every file of the request again, then empties OSMDownloadLocations, whatever failed. One that
  doesn't finish whole isn't asked again on its own (GBs, maybe on cellular by then): DOWNLOAD_INCOMPLETE keeps the
  alert on until it's downloaded again. OsmDbUpdatesCheck stays on until the request went to mapd: the settings say
  "Download starting..." meanwhile"""

  def __init__(self):
    self.request: dict | None = None  # asked for (OsmDbUpdatesCheck), not with mapd yet
    self.sent_pid: int | None = None  # the mapd it went to, while it's going
    self.mapd_pid: int | None = None
    self.mapd_since = 0.

  def ask(self, nations: list[str], states: list[str]) -> None:
    self.request = {"nations": nations, "states": states}

  def _mapd_settled(self, pid: int | None, now: float) -> bool:
    if pid != self.mapd_pid:
      self.mapd_pid, self.mapd_since = pid, now
    return pid is not None and now - self.mapd_since >= MAPD_SETTLE_S

  def update(self, pid: int | None, now: float) -> None:
    """pid: mapd's, None while it isn't running"""
    going = bool(mem_params.get("OSMDownloadLocations"))
    settled = self._mapd_settled(pid, now)
    if self.sent_pid is None and going and pid is not None and params.get_bool(DOWNLOAD_INCOMPLETE):
      self.sent_pid = pid  # going when mapd_manager (re)started
    if self.sent_pid is not None:
      if pid == self.sent_pid and going:
        return
      total, done = download_progress()
      if pid == self.sent_pid and total > 0 and done >= total:
        params.put("OsmDownloadedDate", str(datetime.now().timestamp()))
        params.put_bool(DOWNLOAD_INCOMPLETE, False)
        cloudlog.warning(f"mapd: maps downloaded, {done} files")
      else:  # files that failed, or mapd stopped (its start empties the request)
        cloudlog.warning(f"mapd: map download not finished ({done}/{total} files, mapd {self.sent_pid} -> {pid})")
      self.sent_pid = None
      return
    if self.request is not None and settled and not going:
      params.remove("OSMDownloadProgress")  # mapd writes it after a file it got: an earlier download's isn't this one's
      params.put_bool(DOWNLOAD_INCOMPLETE, True)
      mem_params.put("OSMDownloadLocations", self.request)
      params.put_bool("OsmDbUpdatesCheck", False)
      print(f"Downloading maps for {json.dumps(self.request)}")
      self.request, self.sent_pid = None, pid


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

  if not mem_params.get("OSMDownloadBounds"):
    mem_params.put("OSMDownloadBounds", "")

  if not mem_params.get("LastGPSPosition"):
    mem_params.put("LastGPSPosition", b"{}", block=True)


def make_mapd_root() -> None:
  """the folder mapd keeps the maps in. TOP: with its parents (a PC's ~/.comma/media/0 isn't there), and logged, not
  raised, when it can't be made: only FileExists and Permission were caught, anything else (no parent) crashed
  mapd_manager, started again to crash the same way"""
  try:
    os.makedirs(Paths.mapd_root(), exist_ok=True)
  except OSError:
    cloudlog.exception(f"mapd: failed to make {Paths.mapd_root()}")


def main_thread():
  update_installed_version(VERSION, params)
  config_realtime_process([0, 1, 2, 3], 5)

  rk = Ratekeeper(1, print_delay_threshold=None)
  live_map_top = OsmMapData()

  make_mapd_root()

  while True:
    show_alert = osm_update_required() and params.get_bool("OsmLocal")
    set_offroad_alert("Offroad_OSMUpdateRequired", show_alert, "This alert will be cleared when new maps are downloaded.")

    update_osm_db()
    live_map_top.tick()
    download.update(live_map_top.mapd_pid(), time.monotonic())  # TOP (B-29)
    rk.keep_time()


def main():
  main_thread()


if __name__ == "__main__":
  main()
