"""
OSM (mapd) settings for the opview app, same as the device's OSM panel (selfdrive/ui/layouts/settings/osm.py):
mapd version, downloaded maps (delete), database update (download), country and US state. mapd does the work, these
only read and write its params, through the panel's OsmState.
"""
import threading
import time
from collections.abc import Callable

from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.ui.layouts.settings.osm_common import FREEWAY_TRAFFIC, NATIONS_MENU, US_STATES_MENU, NONE_LOCATION, ALL_STATES, OsmState, \
  TW_LIMITS_SOURCE, TW_LIMITS_UPDATE, fetch_locations
from openpilot.system.ui.lib.multilang import tr_noop

FETCH_WAIT = 3.0    # s, the first settings request waits this long for a location list
FETCH_RETRY = 30.0  # s, after a failed fetch (no internet)

MAPD_VERSION = "MapdVersion"
MAPS = "OsmMaps"
DB_UPDATE = "OsmDbUpdate"
COUNTRY = "OsmLocationTitle"
STATE = "OsmStateTitle"
TW_UPDATE = TW_LIMITS_UPDATE  # TOP: Taiwan's speed limits (top/mapd/tw_limits), with Taiwan's maps
TW_SOURCE = TW_LIMITS_SOURCE
FREEWAY = FREEWAY_TRAFFIC  # TOP: the traffic ahead on Taiwan's freeways (top/mapd/freeway_traffic), with Taiwan's maps
FREEWAY_STATUS = "FreewayTrafficStatus"  # and while it's on, how it goes with its sources
KEYS = {MAPD_VERSION, MAPS, DB_UPDATE, COUNTRY, STATE, TW_UPDATE, FREEWAY_STATUS}  # TW_SOURCE and FREEWAY are plain settings

FETCH_FAILED = tr_noop("Unable to fetch the list. Check the internet connection.")
ONROAD_REASON = tr_noop("Not available while driving.")  # server.py's ONROAD_TEXT, translated


class LocationList:
  """A location list from mapd's download menu (osm_common.fetch_locations), read in the background on first use and kept."""
  def __init__(self, menu: str, first: tuple[str, str], fetching_text: str):
    self.menu = menu
    self.first = first
    self.fetching_text = fetching_text
    self.items: list[tuple[str, str]] | None = None
    self._failed_at = -FETCH_RETRY
    self._thread: threading.Thread | None = None
    self._lock = threading.Lock()

  def _fetch(self):
    try:
      self.items = fetch_locations(self.menu, self.first)
    except Exception:
      cloudlog.exception("opview: failed to fetch OSM locations")
      self._failed_at = time.monotonic()

  def get(self, wait: float = 0.0) -> list[tuple[str, str]] | None:
    """The list, None while fetching or after a failure."""
    with self._lock:
      if self.items is None and not self.fetching() and time.monotonic() - self._failed_at >= FETCH_RETRY:
        self._thread = threading.Thread(target=self._fetch, daemon=True)
        self._thread.start()
      thread = self._thread
    if self.items is None and thread is not None and wait > 0:
      thread.join(wait)
    return self.items

  def fetching(self) -> bool:
    return self._thread is not None and self._thread.is_alive()

  def unavailable_reason(self) -> str:
    return self.fetching_text if self.fetching() else FETCH_FAILED


class OsmSettings:
  def __init__(self, osm: OsmState | None = None):
    self.osm = osm or OsmState()
    self.params = self.osm.params
    self.countries = LocationList(NATIONS_MENU, NONE_LOCATION, tr_noop("Fetching Country list..."))
    self.states = LocationList(US_STATES_MENU, ALL_STATES, tr_noop("Fetching State list..."))
    self._deleting = False

  def keys(self) -> list[str]:
    """The items to show now, like the panel: database update once a country is set, state for the US."""
    location = self.params.get("OsmLocationName")
    keys = [MAPD_VERSION, MAPS]
    if location:
      keys.append(DB_UPDATE)
    keys.append(COUNTRY)
    if location == "US":
      keys.append(STATE)
    if self.osm.tw_limits_shown():
      keys += [TW_UPDATE, TW_SOURCE]
    if self.osm.freeway_shown():
      keys.append(FREEWAY)
    if self.osm.freeway_status_shown():
      keys.append(FREEWAY_STATUS)
    return keys

  def refresh(self):
    """Before showing the items: maps size (background), the panel's param clean up."""
    self.osm.refresh()

  def _list(self, key: str) -> LocationList:
    return self.countries if key == COUNTRY else self.states

  def options(self, key: str, wait: float = FETCH_WAIT) -> list[str]:
    items = self._list(key).get(wait)
    if items is None:
      current = self.value(key)
      return [current] if current else []
    return [title for title, _ in items]

  def value(self, key: str, tr: Callable[[str], str] = lambda s: s) -> str:
    p = self.params
    if key == MAPD_VERSION:
      return p.get(MAPD_VERSION) or tr(tr_noop("Loading..."))
    if key == MAPS:
      if self._deleting:
        return tr(tr_noop("Deleting..."))
      size = self.osm.maps_size
      if size is None:
        return tr(tr_noop("Calculating..."))
      gb = 1024 ** 3
      return f"{size / gb:.2f} GB" if size >= gb else f"{size / 1024 ** 2:.2f} MB"
    if key == DB_UPDATE:
      return self._status(tr)
    if key == COUNTRY:
      return p.get(COUNTRY) or NONE_LOCATION[0]
    if key == STATE:
      return p.get(STATE) or ALL_STATES[0]
    if key == TW_UPDATE:
      return self.osm.tw_limits_text(tr)
    if key == FREEWAY_STATUS:
      return self.osm.freeway_text(tr)
    raise KeyError(key)

  def _status(self, tr: Callable[[str], str]) -> str:
    """OsmState.status_text, in the app's language"""
    total, done = self.osm.progress()
    downloading = self.osm.downloading()
    if self.params.get_bool("OsmDbUpdatesCheck") and not downloading and not total:
      return tr(tr_noop("Download starting..."))
    if downloading and total > done:
      return f"{done}/{total} ({int(100 * done / total)}%)"
    if downloading and total and done >= total:
      return tr(tr_noop("Download complete!"))
    last = self.osm.last_downloaded()
    if last is not None:
      return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last))
    return ""

  def disabled_reason(self, key: str) -> str | None:
    """None when it can be changed now, else why not (untranslated, "" = no reason shown)"""
    if key in (MAPD_VERSION, FREEWAY_STATUS):
      return None  # text, nothing to change
    if key == TW_UPDATE:
      return "" if self.osm.tw_limits_updating() else None  # without internet, the update says so
    if self._deleting or self.osm.downloading():
      return ""
    if key == MAPS and self.osm.onroad():
      return ONROAD_REASON  # TOP: as the device's, not with the car on (OsmState.delete_maps)
    if key == DB_UPDATE and self.params.get_bool("OsmDbUpdatesCheck"):
      return ""
    if key in (COUNTRY, STATE) and self._list(key).get() is None:
      return self._list(key).unavailable_reason()
    return None

  def put(self, key: str, value) -> None:
    """Raises ValueError for a value it can't take."""
    if key in (MAPS, DB_UPDATE, TW_UPDATE):
      if value is not True:
        raise ValueError("value must be true")
      if key == TW_UPDATE:
        self.params.put_bool(TW_UPDATE, True, block=True)  # OsmState.update_tw_limits
        return
      if key == DB_UPDATE:
        self.params.put_bool("OsmDbUpdatesCheck", True, block=True)  # OsmState.start_download, written before the app reloads
      else:
        self._delete_maps()
      return

    items = self._list(key).get()
    codes = dict(items or [])
    if not isinstance(value, str) or value not in codes:
      raise ValueError("unknown location")
    # OsmState.set_country / set_state, written before the clean up below and the app's reload read them
    p = self.params
    if key == COUNTRY:
      p.put_bool("OsmLocal", True, block=True)
      p.put("OsmLocationTitle", value, block=True)
      p.put("OsmLocationName", codes[value], block=True)
    else:
      p.put("OsmStateTitle", value, block=True)
      p.put("OsmStateName", codes[value], block=True)
    self.osm.refresh()  # clears the state outside the US, everything for "None"

  def _delete_maps(self):
    def delete():
      try:
        self.osm.delete_maps()
      finally:
        self._deleting = False
    self._deleting = True
    threading.Thread(target=delete, daemon=True).start()
