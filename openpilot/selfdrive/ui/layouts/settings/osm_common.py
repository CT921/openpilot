"""
OSM offline maps state shared by the comma 3/3X and comma four settings UIs (port of TOP's Qt OsmPanel,
originally from sunnypilot). mapd does the work, this only reads and writes its params. No UI code here.
"""
import datetime
import json
import os
import shutil
import threading
import time
from collections.abc import Callable

from openpilot.common.params import Params
from openpilot.common.hardware import PC
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.top.mapd import MAPD_BIN_DIR

MAP_PATH = os.path.expanduser("~/.comma/media/0/osm/offline/") if PC else "/data/media/0/osm/offline/"
# TOP: the lists to pick from, mapd (v2)'s own download menu, shipped with it: the codes it downloads (mapd_manager's
# download_paths, "<menu>.<code>"). They were fetched from mapd v1's repo, so no list without the internet (a first
# setup), and v1's codes
DOWNLOAD_MENU = os.path.join(MAPD_BIN_DIR, "download_menu.json")
NATIONS_MENU = "nation"
US_STATES_MENU = "us_state"
NONE_LOCATION = (tr_noop("== None =="), "")
ALL_STATES = (tr_noop("All States (~4.8 GB)"), "All")  # both shown with tr(): the params have them as they are

# TOP: Taiwan's speed limits from the government's open data (top/mapd/tw_limits), with Taiwan's maps picked: updating
# them, and whose limits are used there (TwLimitsSource). mapd_manager does the update
TW_LIMITS_UPDATE = "TwLimitsUpdate"
TW_LIMITS_TITLE = tr_noop("Taiwan Speed Limit Data")
TW_LIMITS_DESC = tr_noop("Speed limits of freeways, expressways and provincial highways, of fixed speed cameras and of some streets in Taipei, " +
                         "the places of mobile speed cameras in Taipei, New Taipei, Taichung and Hsinchu City, and those where cameras " +
                         "fine for running a red light, tailgating and more, from the government's open data. " +
                         "Updating downloads the newest and uses it, with an internet connection.")
TW_LIMITS_CONFIRM = tr_noop("This will download the newest speed limits, about 12 MB.")
TW_LIMITS_SOURCE = "TwLimitsSource"
TW_LIMITS_SOURCE_TITLE = tr_noop("Taiwan Limits From")
TW_LIMITS_SOURCES = [tr_noop("Gov. + OSM"), tr_noop("Gov. Only"), tr_noop("OSM Only")]  # OsmMapData's TW_LIMITS_*
TW_LIMITS_SOURCE_DESC = tr_noop("Gov. + OSM: the government's data first, OpenStreetMap's (OSM) limits on roads it doesn't have (most city " +
                                "streets). Gov. Only: no map speed limit on those roads. OSM Only: the government's data isn't used.")
TW_LIMITS_GROUPS = {"provincial": tr_noop("provincial highways"), "freeway": tr_noop("freeways"), "cameras": tr_noop("speed cameras"),
                    "taipei": tr_noop("Taipei"), "mobile_ntpc": tr_noop("New Taipei's mobile cameras"),
                    "mobile_taichung": tr_noop("Taichung's mobile cameras"), "mobile_hsinchu": tr_noop("Hsinchu City's mobile cameras"),
                    "enforcement": tr_noop("the counties' lists")}
TW_LIMITS_REASONS = {"offline": tr_noop("No internet connection"), "time": tr_noop("The device's time isn't set yet"),
                     "storage": tr_noop("The data couldn't be saved"), "sources": tr_noop("Update failed")}
TW_LIMITS_REFUSED = tr_noop("{}: the website doesn't give programs the file now (it asks to show you're a person, for one). Try again later.")
TW_LIMITS_FAILED = tr_noop("{}: the download failed. Try again later.")
TW_LIMITS_KEPT = tr_noop("The data of {} stays in use.")
TW_LIMITS_LISTS = tr_noop("The counties' lists: {} of {} updated. The others stay in use as they were.")

# TOP: the traffic ahead on Taiwan's freeways (top/mapd/freeway_traffic), with Taiwan's maps picked. How it goes with its sources
# (FreewayTrafficStatus) is shown while it's on
FREEWAY_TRAFFIC = "FreewayTraffic"
FREEWAY_TITLE = tr_noop("Freeway Traffic Ahead")
FREEWAY_DESC = tr_noop("On a freeway in Taiwan, the driving screen and topview show what's ahead: slow and jammed stretches, accidents, closures " +
                       "and roadworks that block a lane. From the Freeway Bureau, which needs no key, and the Ministry of Transportation's TDX with " +
                       "your own free key (entered on the navigation page). One stands in for the other. Up to 10 MB of data an hour on a freeway. " +
                       "Only shown: openpilot doesn't drive by it.")
FREEWAY_STATUS_TITLE = tr_noop("Traffic Data")
FREEWAY_SOURCES = {"freewayBureau": tr_noop("Freeway Bureau"), "tdx": "TDX"}


def fetch_locations(menu: str, first: tuple[str, str], path: str = DOWNLOAD_MENU) -> list[tuple[str, str]]:
  """[(full name, code)] of mapd's download menu (NATIONS_MENU, US_STATES_MENU), sorted by name, with `first` on top"""
  with open(path, encoding="utf-8") as f:
    entries = json.load(f)[menu]
  locations = sorted(((str(v.get("full_name", code)), code) for code, v in entries.items()), key=lambda x: x[0])
  return [first, *locations]


def dir_size(path: str) -> int:
  total = 0
  for root, _, files in os.walk(path):
    for f in files:
      try:
        total += os.path.getsize(os.path.join(root, f))
      except OSError:
        pass
  return total


def format_size(size: int | None) -> str:
  if size is None:
    return tr("Calculating...")
  gb = 1024 ** 3
  return f"{size / gb:.2f} GB" if size >= gb else f"{size / 1024 ** 2:.2f} MB"


def format_time(seconds: float) -> str:
  minutes, secs = divmod(int(seconds), 60)
  return (f"{minutes}" + tr("m ") if minutes > 0 else "") + f"{secs}" + tr("s")


class OsmState:
  def __init__(self):
    self.params = Params()
    self.mem_params = self.params if PC else Params("/dev/shm/params")
    self.maps_size: int | None = None
    self.eta_text = ""
    self.download_start: float | None = None
    self._rate_history: list[float] = []
    self._size_thread: threading.Thread | None = None
    self._tw_limits_was_updating = False

  # *** download progress ***

  def downloading(self) -> bool:
    return bool(self.mem_params.get("OSMDownloadLocations"))

  def progress(self) -> tuple[int, int]:
    progress = self.params.get("OSMDownloadProgress") or {}
    if isinstance(progress, (str, bytes)):
      try:
        progress = json.loads(progress)
      except ValueError:
        progress = {}
    # TOP: mapd writes {"total_files": n, "downloaded_files": n}; anything else is no progress, not a crashed UI
    if not isinstance(progress, dict):
      return 0, 0
    try:
      return int(progress.get("total_files", 0) or 0), int(progress.get("downloaded_files", 0) or 0)
    except (TypeError, ValueError, OverflowError):
      return 0, 0

  def last_downloaded(self) -> float | None:
    try:
      ts = float(self.params.get("OsmDownloadedDate") or 0)
      datetime.datetime.fromtimestamp(ts)  # TOP: inf, nan or out of range can't be shown: none
    except (TypeError, ValueError, OverflowError, OSError):
      return None
    return ts if ts > 0 else None

  def elapsed_text(self) -> str:
    total, done = self.progress()
    if total <= 0 or done >= total:
      return tr("Downloaded")
    if self.download_start is None or done == 0:
      return tr("Calculating...")
    return format_time(time.monotonic() - self.download_start)

  def status_text(self) -> str:
    total, done = self.progress()
    downloading = self.downloading()
    # TOP (B-29): and while mapd has it but hasn't got a file yet (mapd_manager removes the last download's progress
    # when it sends one): that showed the last download's date, or nothing
    if (self.params.get_bool("OsmDbUpdatesCheck") or downloading) and not total:
      return tr("Download starting...")
    if downloading and total > done:
      return f"{done}/{total} ({int(100 * done / total)}%)"
    if downloading and total and done >= total:
      return tr("Download complete!")
    last = self.last_downloaded()
    if last is not None:
      return datetime.datetime.fromtimestamp(last).strftime("%Y-%m-%d %H:%M:%S")
    return ""

  def _update_eta(self):
    total, done = self.progress()
    if total <= 0 or done >= total:
      self.eta_text = tr("Ready") if total <= 0 else tr("Downloaded")
      return
    if self.download_start is None or done == 0:
      self.eta_text = tr("Calculating ETA...")
      return
    elapsed = time.monotonic() - self.download_start
    if elapsed <= 0:
      return
    self._rate_history = (self._rate_history + [done / elapsed])[-10:]
    if len(self._rate_history) < 3:
      self.eta_text = tr("Calculating ETA...")
      return
    weights = range(1, len(self._rate_history) + 1)
    rate = sum(r * w for r, w in zip(self._rate_history, weights, strict=True)) / sum(weights)
    if rate > 0:
      self.eta_text = tr("Time remaining: ") + format_time((total - done) / rate)

  # *** TOP: Taiwan's speed limits ***

  def tw_limits_shown(self) -> bool:
    return self.params.get("OsmLocationName") == "TW"

  def tw_limits_status(self) -> dict:
    status = self.params.get("TwLimitsStatus")
    return status if isinstance(status, dict) else {}

  def tw_limits_updating(self) -> bool:
    return self.params.get_bool(TW_LIMITS_UPDATE) or self.tw_limits_status().get("state") == "running"

  def tw_limits_text(self, tr: Callable[[str], str] = tr) -> str:
    """how the update goes or went, and the date of the data in use"""
    status = self.tw_limits_status()
    if self.tw_limits_updating():
      return f"{tr(tr_noop('Updating...'))} {status.get('done', 0)}/{status['total']}" if status.get("total") else tr(tr_noop("Updating..."))
    date = str(self.params.get("TwLimitsDate") or "")
    if status.get("state") == "failed":
      reason = tr(TW_LIMITS_REASONS.get(str(status.get("reason")), TW_LIMITS_REASONS["sources"]))
      return f"{reason} ({date})" if date else reason
    failed = [g for g in status.get("failed") or [] if g in TW_LIMITS_GROUPS]
    kept = {g: day for g, day in (status.get("kept") or {}).items() if g in TW_LIMITS_GROUPS}  # older data than date, failed or not
    if len(kept) == 1 and set(failed) <= set(kept):
      return "".join(f"{date} ({tr(TW_LIMITS_GROUPS[g])} {day})" for g, day in kept.items())
    names = ", ".join(tr(TW_LIMITS_GROUPS[g]) for g in failed)
    return f"{date} ({tr(tr_noop('not updated: {}')).format(names)})" if failed else date

  def tw_limits_note(self, tr: Callable[[str], str] = tr) -> str:
    """what the last update didn't get: why, and what's in use instead. "" if nothing"""
    status = self.tw_limits_status()
    if self.tw_limits_updating() or status.get("state") != "done":
      return ""
    notes = []
    for g in status.get("failed") or []:
      if g in TW_LIMITS_GROUPS:
        note = tr(TW_LIMITS_REFUSED if g in (status.get("refused") or []) else TW_LIMITS_FAILED).format(tr(TW_LIMITS_GROUPS[g]))
        kept = (status.get("kept") or {}).get(g)
        notes.append(f"{note} {tr(TW_LIMITS_KEPT).format(kept)}" if kept else note)
    lists = status.get("lists")
    if isinstance(lists, list) and len(lists) == 2 and 0 < lists[0] < lists[1]:
      notes.append(tr(TW_LIMITS_LISTS).format(*lists))
    return "\n".join(notes)

  def tw_limits_desc(self, tr: Callable[[str], str] = tr) -> str:
    note = self.tw_limits_note(tr)
    return f"{tr(TW_LIMITS_DESC)}\n\n{note}" if note else tr(TW_LIMITS_DESC)

  def tw_limits_ended(self, tr: Callable[[str], str] = tr) -> str:
    """asked every frame by the settings: what to tell once as an update ends that didn't get all"""
    was, self._tw_limits_was_updating = self._tw_limits_was_updating, self.tw_limits_updating()
    return self.tw_limits_note(tr) if was else ""

  def update_tw_limits(self):
    self.params.put_bool(TW_LIMITS_UPDATE, True)

  # *** TOP: the traffic ahead on Taiwan's freeways ***

  def freeway_shown(self) -> bool:
    return self.params.get("OsmLocationName") == "TW"

  def freeway_status_shown(self) -> bool:
    return self.freeway_shown() and self.params.get_bool(FREEWAY_TRAFFIC)

  def freeway_text(self, tr: Callable[[str], str] = tr) -> str:
    """each source: when its newest data is from, or that it didn't answer"""
    status = self.params.get("FreewayTrafficStatus")
    parts: dict[str, str] = {}
    try:
      feeds = [f for f in [*status["speeds"], *status["events"]] if f["asked"] and f["source"] in FREEWAY_SOURCES]
      for f in sorted(feeds, key=lambda f: (f["error"] == "", f["time"])):  # its newest that went well, else what went wrong
        if not f["error"]:
          text = time.strftime("%H:%M", time.localtime(f["time"]))
        elif f["source"] == "tdx" and f["error"] in ("HTTP 400", "HTTP 401"):
          text = tr(tr_noop("key refused"))
        else:
          text = tr(tr_noop("no answer"))
        parts[f["source"]] = f"{tr(FREEWAY_SOURCES[f['source']])} {text}"
    except (TypeError, KeyError, ValueError, OverflowError, OSError):
      parts = {}
    return ", ".join(parts[s] for s in FREEWAY_SOURCES if s in parts) or tr(tr_noop("From the next freeway on"))

  def refresh(self):
    """Call every few seconds (every second while downloading)."""
    now = time.monotonic()
    if self.downloading():
      if self.download_start is None:
        self.download_start = now
        self._rate_history = []
      self._update_eta()
    else:
      self.download_start = None

    if self._size_thread is None or not self._size_thread.is_alive():
      def measure():
        self.maps_size = dir_size(MAP_PATH)
      self._size_thread = threading.Thread(target=measure, daemon=True)
      self._size_thread.start()

    # same clean up as the Qt panel
    location = self.params.get("OsmLocationName")
    if location:
      if location != "US":
        self.params.remove("OsmStateName")
        self.params.remove("OsmStateTitle")
    else:
      for key in ("OsmLocal", "OsmLocationName", "OsmLocationTitle", "OsmStateName", "OsmStateTitle"):
        self.params.remove(key)

  # *** actions ***

  def start_download(self):
    self.params.put_bool("OsmDbUpdatesCheck", True)

  def onroad(self) -> bool:
    """The car on: manager's IsOffroad, written False then. Unset (no manager, a PC) isn't"""
    return self.params.get("IsOffroad") is False

  def delete_maps(self) -> bool:
    """Blocking, run it in a thread. False, nothing removed, while a download runs. TOP (B-70): asked for before it
    started (the confirmation open meanwhile), it removed the folder mapd was writing to. TOP: nor with the car on:
    the speed limits and curves from the maps gone for the rest of the drive (asked for before it started, too)"""
    if self.downloading() or self.onroad():
      return False
    shutil.rmtree(MAP_PATH, ignore_errors=True)
    self.maps_size = None
    # TOP (B-29): no maps, no date of them: it stayed, as if downloaded (mapd_manager's alert asks for them again)
    self.params.remove("OsmDownloadedDate")
    return True

  def set_country(self, title: str, code: str):
    self.params.put_bool("OsmLocal", True)
    self.params.put("OsmLocationTitle", title)
    self.params.put("OsmLocationName", code)
    # TOP (B-35): a state is the US's, cleared now, not at the next refresh (seconds, a download in between)
    if code != "US":
      self.params.remove("OsmStateName")
      self.params.remove("OsmStateTitle")

  def set_state(self, title: str, code: str):
    self.params.put("OsmStateTitle", title)
    self.params.put("OsmStateName", code)
