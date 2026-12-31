"""
OSM offline maps panel (raylib port of TOP's Qt OsmPanel, originally from sunnypilot), the navigation maps panel: TOP's
navigation toggle first (top_common.NAVIGATION_TOGGLE), then mapd's maps and the speed limit settings.
"""
import threading
import time

import raylib_nb as rl

from openpilot.cereal import log
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.ui.layouts.settings.osm_common import FREEWAY_DESC, FREEWAY_STATUS_TITLE, FREEWAY_TITLE, FREEWAY_TRAFFIC, \
  NATIONS_MENU, US_STATES_MENU, NONE_LOCATION, ALL_STATES, OsmState, \
  TW_LIMITS_CONFIRM, TW_LIMITS_SOURCE, TW_LIMITS_SOURCE_DESC, TW_LIMITS_SOURCE_TITLE, TW_LIMITS_SOURCES, TW_LIMITS_TITLE, \
  fetch_locations, format_size
from openpilot.selfdrive.ui.layouts.settings.speed_limit import SpeedLimitLayout
from openpilot.selfdrive.ui.layouts.settings.top_common import MAP_ALWAYS_ON_TOGGLE, NAVIGATION_TOGGLE, NAV_DRIVING_TOGGLES, apply_toggle, \
  opview_description
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.widgets import Widget, DialogResult
from openpilot.system.ui.widgets.confirm_dialog import ConfirmDialog, alert_dialog
from openpilot.system.ui.widgets.keyboard import Keyboard
from openpilot.system.ui.widgets.list_view import button_item, multiple_button_item, text_item, toggle_item
from openpilot.system.ui.widgets.option_dialog import MultiOptionDialog
from openpilot.system.ui.widgets.scroller_tici import Scroller

REFRESH_FAST = 1.0  # s, while downloading
REFRESH_SLOW = 5.0  # s


class OsmLayout(Widget):
  def __init__(self):
    super().__init__()
    self._osm = OsmState()
    self._params = self._osm.params
    self._speed_limit_page = SpeedLimitLayout(lambda: self._show_speed_limit(False))
    self._showing_speed_limit = False

    self._busy = ""            # text shown while fetching a list or deleting maps
    self._last_refresh = 0.0

    self._dialog: MultiOptionDialog | None = None
    self._keyboard = Keyboard(min_text_size=0)
    self._shown_dialog: Widget | None = None  # last dialog pushed on the nav stack
    self._pending: tuple[str, list[tuple[str, str]]] | None = None  # (kind, locations) after a background fetch

    # TOP: navigation, first: its maps are this panel's. With the opview pairing code the topview app asks for
    param, title, desc, icon = NAVIGATION_TOGGLE
    navigation_desc = opview_description(self._params, desc)
    self._navigation = toggle_item(lambda: tr(title), lambda: navigation_desc().replace("\n", "<br>"), self._params.get_bool(param),
                                   callback=self._navigation_callback, icon=icon)
    # TOP: navigation's options for driving (N-TSC, navigation turns), right after it
    self._nav_driving = {p: toggle_item(lambda t=t: tr(t), lambda d=d: tr(d), self._params.get_bool(p),
                                        callback=lambda state, p=p: self._params.put_bool(p, state), icon=i)
                         for p, t, d, i in NAV_DRIVING_TOGGLES}
    # TOP: the map panel without a destination too (navigation off too)
    # (its own names: the navigation toggle's lambdas above read title and desc when they're drawn)
    map_param, map_title, map_desc, map_icon = MAP_ALWAYS_ON_TOGGLE
    self._map_always_on = toggle_item(lambda: tr(map_title), lambda: tr(map_desc), self._params.get_bool(map_param),
                                      callback=self._map_always_on_callback, icon=map_icon)
    self._version = text_item(lambda: tr("Mapd Version"), lambda: self._params.get("MapdVersion") or tr("Loading..."))
    self._delete_btn = button_item(lambda: tr("Downloaded Maps"), lambda: tr("DELETE"), callback=self._delete_maps_prompt,
                                   enabled=self._delete_enabled)
    self._delete_btn.action_item.set_value(lambda: self._busy if self._busy == tr("Deleting...") else format_size(self._osm.maps_size))
    self._eta = text_item(lambda: tr("Offline Maps ETA"), lambda: self._osm.eta_text)
    self._eta.set_visible(lambda: self._downloading() and self._osm.download_start is not None)
    self._elapsed = text_item(lambda: tr("Time Elapsed"), self._osm.elapsed_text)
    self._elapsed.set_visible(lambda: self._downloading() and self._osm.download_start is not None)
    self._update_btn = button_item(lambda: tr("Database Update"), self._update_button_text, callback=self._update_prompt)
    self._update_btn.action_item.set_value(self._osm.status_text)
    self._update_btn.set_visible(lambda: bool(self._params.get("OsmLocationName")))
    self._country_btn = button_item(lambda: tr("Country"), lambda: tr("SELECT"), callback=lambda: self._select_location("country"),
                                    enabled=lambda: not self._busy and not self._downloading())
    self._country_btn.action_item.set_value(lambda: self._busy if self._busy == tr("Fetching Country list...")
                                            else tr(self._params.get("OsmLocationTitle") or ""))
    self._state_btn = button_item(lambda: tr("State"), lambda: tr("SELECT"), callback=lambda: self._select_location("state"),
                                  enabled=lambda: not self._busy and not self._downloading())
    self._state_btn.action_item.set_value(lambda: self._busy if self._busy == tr("Fetching State list...")
                                          else tr(self._params.get("OsmStateTitle") or ""))
    self._state_btn.set_visible(lambda: self._params.get("OsmLocationName") == "US")
    # TOP: Taiwan's speed limits from the government's open data, updated here
    self._tw_limits_btn = button_item(lambda: tr(TW_LIMITS_TITLE), lambda: tr("UPDATE"),
                                      lambda: self._osm.tw_limits_desc().replace("\n", "<br>"),
                                      callback=self._tw_limits_prompt, enabled=lambda: not self._osm.tw_limits_updating())
    self._tw_limits_btn.action_item.set_value(self._osm.tw_limits_text)
    self._tw_limits_btn.set_visible(self._osm.tw_limits_shown)
    self._tw_limits_source = multiple_button_item(lambda: tr(TW_LIMITS_SOURCE_TITLE), lambda: tr(TW_LIMITS_SOURCE_DESC),
                                                  buttons=[lambda s=s: tr(s) for s in TW_LIMITS_SOURCES], button_width=340,
                                                  selected_index=self._tw_limits_source_index(),
                                                  callback=lambda index: self._params.put(TW_LIMITS_SOURCE, index))
    self._tw_limits_source.set_visible(self._osm.tw_limits_shown)
    # TOP: the traffic ahead on Taiwan's freeways, and while it's on how it goes with its sources
    self._freeway = toggle_item(lambda: tr(FREEWAY_TITLE), lambda: tr(FREEWAY_DESC), self._params.get_bool(FREEWAY_TRAFFIC),
                                callback=lambda state: self._params.put_bool(FREEWAY_TRAFFIC, state, block=True))
    self._freeway.set_visible(self._osm.freeway_shown)
    self._freeway_status = text_item(lambda: tr(FREEWAY_STATUS_TITLE), self._osm.freeway_text)
    self._freeway_status.set_visible(self._osm.freeway_status_shown)
    self._speed_limit_btn = button_item(lambda: tr("Speed Limit"), lambda: tr("CONFIGURE"),
                                        lambda: tr("Configure speed limit settings including source policy, mode, and offset options."),
                                        callback=lambda: self._show_speed_limit(True))

    self._scroller = Scroller([self._navigation, *self._nav_driving.values(), self._map_always_on, self._version, self._delete_btn, self._eta,
                               self._elapsed, self._update_btn,
                               self._country_btn, self._state_btn, self._tw_limits_btn, self._tw_limits_source, self._freeway, self._freeway_status,
                               self._speed_limit_btn], line_separator=True, spacing=0)

  # *** state ***

  def _navigation_callback(self, state: bool):
    apply_toggle(self._params, NAVIGATION_TOGGLE[0], state)  # turns opview on too
    ui_state.navigation_enabled = state  # the driving screen's panel and the opview lock, before the params are read again

  def _map_always_on_callback(self, state: bool):
    self._params.put_bool(MAP_ALWAYS_ON_TOGGLE[0], state)
    ui_state.map_always_on = state  # the driving screen's panel, before the params are read again

  def _downloading(self) -> bool:
    return bool(self._osm.downloading())

  def _update_button_text(self) -> str:
    return tr("REFRESH") if self._downloading() else tr("UPDATE")

  def _update_state(self):
    now = time.monotonic()
    if now - self._last_refresh >= (REFRESH_FAST if self._downloading() else REFRESH_SLOW):
      self._last_refresh = now
      self._osm.refresh()
    note = self._osm.tw_limits_ended()  # TOP: what the update didn't get, and why
    if note and not self._dialog_open():
      self._push(alert_dialog(note))
    self._handle_pending()

  # *** actions ***

  def _confirm_download(self, message: str | None = None, confirm_text: str | None = None, on_confirm=None, download: bool = True):
    metered = download and ui_state.sm["deviceState"].networkMetered
    text = message or tr("This will start the download process and it might take a while to complete.")
    if metered:
      text += "\n\n" + tr("Warning: You are on a metered connection!")
    button = confirm_text or (tr("Continue on Metered") if metered else tr("Start Download"))

    def callback(result: int):
      if result != DialogResult.CONFIRM or on_confirm is None:
        return
      # TOP (B-70): the network read again as it's confirmed: metered now, without the warning shown (the network changed
      # while it was open), asks again with it. It went by what it was as the dialog opened: gigabytes on mobile data
      if download and not metered and ui_state.sm["deviceState"].networkMetered:
        self._confirm_download(message, confirm_text, on_confirm, download)
        return
      on_confirm()

    self._push(ConfirmDialog(text, button, callback=callback))

  def _push(self, dialog: Widget):
    self._shown_dialog = dialog
    gui_app.push_widget(dialog)

  def _dialog_open(self) -> bool:
    return self._shown_dialog is not None and gui_app.widget_in_stack(self._shown_dialog)

  def _start_download(self):
    self._osm.start_download()
    self._last_refresh = 0.0

  def _update_prompt(self):
    if self._downloading():
      self._last_refresh = 0.0
      return
    self._confirm_download(on_confirm=self._start_download)

  def _tw_limits_source_index(self) -> int:
    index = self._params.get(TW_LIMITS_SOURCE, return_default=True)
    return index if index in range(len(TW_LIMITS_SOURCES)) else 0

  def _tw_limits_prompt(self):
    """TOP: starts at once, a metered network asked about first"""
    device = ui_state.sm["deviceState"]
    if device.networkType == log.DeviceState.NetworkType.none:
      self._push(alert_dialog(tr("No internet connection")))
    elif device.networkMetered:
      self._confirm_download(tr(TW_LIMITS_CONFIRM), on_confirm=self._osm.update_tw_limits)
    else:
      self._osm.update_tw_limits()

  def _delete_enabled(self) -> bool:
    # TOP: not with the car on either, as OsmState.delete_maps
    return not self._busy and not self._downloading() and ui_state.is_offroad()

  def _delete_maps_prompt(self):
    def delete():
      self._busy = tr("Deleting...")
      self._osm.delete_maps()
      self._busy = ""
      self._last_refresh = 0.0

    # not a download: no metered warning. OsmState.delete_maps checks for one running as it's confirmed (B-70)
    self._confirm_download(tr("This will delete ALL downloaded maps\n\nAre you sure you want to delete all the maps?"),
                           tr("Yes, delete all the maps."), lambda: threading.Thread(target=delete, daemon=True).start(),
                           download=False)

  def _select_location(self, kind: str):
    def fetch():
      try:
        if kind == "country":
          locations = fetch_locations(NATIONS_MENU, NONE_LOCATION)
        else:
          locations = fetch_locations(US_STATES_MENU, ALL_STATES)
      except Exception:
        cloudlog.exception("osm: failed to fetch locations")
        locations = []
      self._pending = (kind, locations)
      self._busy = ""

    self._busy = tr("Fetching Country list...") if kind == "country" else tr("Fetching State list...")
    threading.Thread(target=fetch, daemon=True).start()

  def _handle_pending(self):
    if self._pending is None or self._dialog_open():
      return
    kind, locations = self._pending
    self._pending = None
    if not locations:
      self._push(alert_dialog(tr("Unable to fetch the list. Check the internet connection.")))
      return

    title = tr("Search Country") if kind == "country" else tr("Search State")
    hint = tr("Enter search keywords, or leave blank to list all countries.") if kind == "country" else \
           tr("Enter search keywords, or leave blank to list all states.")
    self._keyboard.reset(min_text_size=0)
    self._keyboard.set_title(title, hint)

    def on_search(result: int):
      if result != DialogResult.CONFIRM:
        return
      query = self._keyboard.text.strip().lower()
      matches = [loc for loc in locations if query in loc[0].lower() or query == loc[1].lower()] if query else locations
      if not matches:
        self._push(alert_dialog(tr("No results found for keywords: {}").format(query)))
        return
      self._show_location_dialog(kind, matches)

    self._keyboard.set_callback(on_search)
    self._push(self._keyboard)

  def _show_location_dialog(self, kind: str, locations: list[tuple[str, str]]):
    titles = [loc[0] for loc in locations]
    current = self._params.get("OsmLocationTitle" if kind == "country" else "OsmStateTitle") or ""

    def on_select(result: int):
      dialog, self._dialog = self._dialog, None
      if result != DialogResult.CONFIRM or dialog is None:
        return
      title = dialog.selection
      code = dict(locations).get(title, "")
      if kind == "country":
        self._osm.set_country(title, code)
        if code == "US":
          self._select_location("state")
          return
        if title == NONE_LOCATION[0]:
          return
      else:
        self._osm.set_state(title, code)
      self._confirm_download(on_confirm=self._start_download)

    title = tr("Select Country") if kind == "country" else tr("Select State")
    self._dialog = MultiOptionDialog(title, titles, current if current in titles else "", callback=on_select,
                                     display={titles[0]: tr(titles[0])})  # == None ==, All States
    self._push(self._dialog)

  # *** layout ***

  def _show_speed_limit(self, show: bool):
    self._showing_speed_limit = show
    if show:
      self._speed_limit_page.show_event()
    else:
      self._scroller.show_event()

  def show_event(self):
    self._showing_speed_limit = False
    self._last_refresh = 0.0
    self._navigation.action_item.set_state(self._params.get_bool(NAVIGATION_TOGGLE[0]))  # changed from the phone, maybe
    self._map_always_on.action_item.set_state(self._params.get_bool(MAP_ALWAYS_ON_TOGGLE[0]))
    for param, item in self._nav_driving.items():
      item.action_item.set_state(self._params.get_bool(param))
    self._tw_limits_source.action_item.set_selected_button(self._tw_limits_source_index())
    self._freeway.action_item.set_state(self._params.get_bool(FREEWAY_TRAFFIC))
    self._scroller.show_event()

  def _render(self, rect: rl.Rectangle):
    if self._showing_speed_limit:
      self._speed_limit_page.render(rect)
    else:
      self._scroller.render(rect)
