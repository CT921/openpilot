"""
Navigation, OSM offline maps and speed limit settings for the comma four (mici) UI. Same params and mapd handling as the
comma 3/3X OSM panel (selfdrive/ui/layouts/settings/osm.py), shared through osm_common.OsmState; navigation first, as there.
"""
import threading
import time
from collections.abc import Callable

import raylib_nb as rl

from openpilot.cereal import log
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.ui.layouts.settings.osm_common import FREEWAY_DESC, FREEWAY_TRAFFIC, NATIONS_MENU, US_STATES_MENU, NONE_LOCATION, \
  ALL_STATES, OsmState, \
  TW_LIMITS_DESC, TW_LIMITS_SOURCE, TW_LIMITS_SOURCE_DESC, fetch_locations, format_size
from openpilot.selfdrive.ui.lib import sound_volume
from openpilot.selfdrive.ui.layouts.settings.speed_limit_common import CAMERA_VOICE_DESC, ENFORCEMENT, ENFORCEMENT_DESC, MOBILE_CAMERAS, MOBILE_CAMERAS_DESC, \
  MODE_DESCRIPTIONS, SIGN_DESC, SPEED_CAMERA_VOICE, SPEED_LIMIT_SIGN, \
  SpeedLimitOffsetType, cameras_shown, sign_shown
from openpilot.selfdrive.ui.layouts.settings.top_common import NAV_DRIVING_TOGGLES, NAVIGATION_TOGGLE, apply_toggle
from openpilot.selfdrive.ui.mici.widgets.button import BigButton, BigMultiParamToggle, BigParamControl
from openpilot.selfdrive.ui.mici.widgets.dialog import BigDialog, BigConfirmationDialog, SettingDescriptionDialog
from openpilot.selfdrive.ui.mici.widgets.top_controls import VolumeButton
from openpilot.selfdrive.ui.mici.widgets.top_dialogs import BigMultiOptionDialog, CompactOptionDialog, elide_value
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.top.system.opview_api.pairing import pairing_code
from openpilot.system.ui.widgets.scroller import NavScroller
from openpilot.system.ui.lib.multilang import tr, tr_noop

REFRESH_FAST = 1.0  # s, while downloading
REFRESH_SLOW = 5.0  # s
SPEED_LIMIT_SOURCES = [tr_noop("car only"), tr_noop("map only"), tr_noop("car first"), tr_noop("map first"),
                       tr_noop("combined")]  # SpeedLimitSourcePolicy order, shown with tr()
OFFSET_RANGE = range(-30, 31)


class DefaultParamToggle(BigMultiParamToggle):
  """BigMultiParamToggle that falls back to the param's default from params_keys.h instead of the first option."""
  def _load_value(self):
    value = self._params.get(self._param, return_default=True)
    self.set_value(self._options[value if value in range(len(self._options)) else 0])


class OsmLayoutMici(NavScroller):
  def __init__(self):
    super().__init__()
    self._osm = OsmState()
    self._params = self._osm.params
    self._last_refresh = 0.0
    self._busy = ""
    self._pending: tuple[str, list[tuple[str, str]]] | None = None  # (kind, locations) after a background fetch

    # TOP: navigation, first as on the comma 3/3X; it turns opview on (apply_toggle) and the TOP page keeps that on.
    # "(alpha)" on all three, and the comma 3/3X's descriptions on a long press (that opview goes on, N-TSC's speeds, the
    # turns' warnings): the cards show none
    self._navigation = BigParamControl(tr("navigation (alpha)"), NAVIGATION_TOGGLE[0], toggle_callback=self._navigation_callback,
                                       description=tr(NAVIGATION_TOGGLE[2]))
    # TOP: navigation's options for driving, right after it (top_common.NAV_DRIVING_TOGGLES)
    titles = {"SmartCruiseControlNav": tr_noop("navigation turn control (alpha)"), "NavTurnDesire": tr_noop("navigation turns (alpha)")}
    self._nav_driving = [BigParamControl(tr(titles[param]), param, description=tr(desc)) for param, _title, desc, _icon in NAV_DRIVING_TOGGLES]
    # TOP: the pairing code the navigation page (fleet manager :8082/nav, opview /nav) and the topview app ask for, here
    # with navigation: the TOP page shows it only while opview is on, off before navigation is first turned on
    self._pairing_btn = BigButton(tr("pairing code"), "-")
    self._pairing_btn.set_enabled(False)

    # BigButton sizes the title once in __init__: give every card a value now so titles leave room for it
    self._update_icon = gui_app.texture("icons_mici/settings/device/update.png", 64, 75)
    self._delete_icon = gui_app.texture("icons_mici/settings/device/uninstall.png", 64, 64)
    self._update_btn = BigButton(tr("update maps"), "-", self._update_icon)
    self._update_btn.set_click_callback(self._update_prompt)
    self._country_btn = BigButton(tr("map country"), "-")
    self._country_btn.set_click_callback(lambda: self._select_location("country"))
    self._country_btn.set_enabled(lambda: not self._busy and not self._osm.downloading())
    self._state_btn = BigButton(tr("map state"), "-")
    self._state_btn.set_click_callback(lambda: self._select_location("state"))
    self._state_btn.set_enabled(lambda: not self._busy and not self._osm.downloading())
    self._state_btn.set_visible(lambda: self._params.get("OsmLocationName") == "US")
    self._delete_btn = BigButton(tr("downloaded maps"), "-", self._delete_icon)
    self._delete_btn.set_click_callback(self._delete_prompt)
    self._delete_btn.set_enabled(self._delete_enabled)

    # TOP: Taiwan's speed limits from the government's open data
    self._tw_limits_btn = BigButton(tr("taiwan speed limits"), "-", self._update_icon, description=tr(TW_LIMITS_DESC))
    self._tw_limits_btn.set_click_callback(self._tw_limits_prompt)
    self._tw_limits_btn.set_enabled(lambda: not self._osm.tw_limits_updating())
    self._tw_limits_btn.set_visible(self._osm.tw_limits_shown)
    self._tw_limits_source = DefaultParamToggle(tr("taiwan limits from"), TW_LIMITS_SOURCE,
                                                [tr("gov. + osm"), tr("gov. only"), tr("osm only")], description=tr(TW_LIMITS_SOURCE_DESC))
    self._tw_limits_source.set_visible(self._osm.tw_limits_shown)

    # TOP: the traffic ahead on Taiwan's freeways, and while it's on how it goes with its sources
    self._freeway = BigParamControl(tr("freeway traffic"), FREEWAY_TRAFFIC, description=tr(FREEWAY_DESC))
    self._freeway.set_visible(self._osm.freeway_shown)
    self._freeway_status = BigButton(tr("traffic data"), "-")
    self._freeway_status.set_enabled(False)
    self._freeway_status.set_visible(self._osm.freeway_status_shown)

    self._mode_toggle = DefaultParamToggle(tr("speed limit mode"), "SpeedLimitMode", [tr("off"), tr("info"), tr("warning"), tr("assist")],
                                           description="\n".join(tr(text) for text in MODE_DESCRIPTIONS.values()))
    # TOP: Taiwan's speed cameras
    self._sign_toggle = DefaultParamToggle(tr("speed limit sign"), SPEED_LIMIT_SIGN, [tr("near cameras"), tr("always")],
                                           description=tr(SIGN_DESC) + "\n" + tr("While the sign isn't there, the limit the assist drives at is " +
                                                                                 "shown for a few seconds when it changes."))
    self._sign_toggle.set_visible(lambda: sign_shown(self._params))
    self._mobile_cameras = BigParamControl(tr("mobile speed cameras"), MOBILE_CAMERAS, description=tr(MOBILE_CAMERAS_DESC))
    self._mobile_cameras.set_visible(lambda: cameras_shown(self._params))
    self._enforcement = BigParamControl(tr("red lights and other fines"), ENFORCEMENT, description=tr(ENFORCEMENT_DESC))
    self._enforcement.set_visible(lambda: cameras_shown(self._params))
    self._camera_voice = BigParamControl(tr("speed camera voice"), SPEED_CAMERA_VOICE, description=tr(CAMERA_VOICE_DESC))
    self._camera_voice.set_visible(lambda: cameras_shown(self._params))
    self._camera_volume = VolumeButton(tr("speed camera volume"), sound_volume.CAMERA, tr(sound_volume.CAMERA_DESC))
    self._camera_volume.set_visible(lambda: cameras_shown(self._params) and self._camera_voice._checked)
    self._source_btn = BigButton(tr("speed limit source"), "-")
    self._source_btn.set_click_callback(self._select_source)
    self._offset_type_toggle = DefaultParamToggle(tr("speed limit offset type"), "SpeedLimitOffsetType", [tr("none"), tr("fixed"), tr("percent")])
    self._offset_btn = BigButton(tr("speed limit offset"), "-")
    self._offset_btn.set_click_callback(self._select_offset)
    self._offset_btn.set_visible(lambda: self._offset_type() != SpeedLimitOffsetType.NONE)
    self._version_btn = BigButton(tr("mapd version"), "-")
    self._version_btn.set_enabled(False)

    self._scroller.add_widgets([self._navigation, *self._nav_driving, self._pairing_btn,
                                self._update_btn, self._country_btn, self._state_btn, self._delete_btn,
                                self._tw_limits_btn, self._tw_limits_source, self._freeway, self._freeway_status, self._mode_toggle,
                                self._sign_toggle, self._mobile_cameras, self._enforcement, self._camera_voice, self._camera_volume, self._source_btn,
                                self._offset_type_toggle, self._offset_btn, self._version_btn])

  def show_event(self):
    super().show_event()
    self._last_refresh = 0.0
    self._navigation.refresh()  # or turned on/off from the phone
    for control in (*self._nav_driving, self._freeway, self._mobile_cameras, self._enforcement, self._camera_voice):
      control.refresh()
    self._pairing_btn.set_value(pairing_code(self._params))  # made on first use; a reset on the TOP page shows here
    self._tw_limits_source._load_value()
    self._mode_toggle._load_value()
    self._sign_toggle._load_value()
    self._camera_volume.refresh()
    self._offset_type_toggle._load_value()

  def _navigation_callback(self, checked: bool):
    # BigParamControl writes the param right after this, apply_toggle writes it too (with opview)
    apply_toggle(self._params, NAVIGATION_TOGGLE[0], checked)
    ui_state.navigation_enabled = checked  # the TOP page's opview lock, before ui_state reads it back

  # *** values ***

  def _offset_type(self) -> int:
    return self._params.get("SpeedLimitOffsetType", return_default=True) or 0

  def _offset_text(self) -> str:
    value = self._params.get("SpeedLimitValueOffset", return_default=True) or 0
    unit = "%" if self._offset_type() == SpeedLimitOffsetType.PERCENT else (" km/h" if ui_state.is_metric else " mph")
    return f"{value:+d}{unit}"

  def _refresh_values(self):
    if self._busy:
      self._update_btn.set_value(self._busy)
    else:
      self._update_btn.set_value(self._osm.status_text() or (tr("not downloaded") if self._params.get("OsmLocationName") else tr("select a country")))
    self._country_btn.set_value(elide_value(tr(self._params.get("OsmLocationTitle") or "") or tr("none")))
    self._state_btn.set_value(elide_value(tr(self._params.get("OsmStateTitle") or "") or tr("all")))
    self._delete_btn.set_value(format_size(self._osm.maps_size))
    self._tw_limits_btn.set_value(self._osm.tw_limits_text())
    self._freeway_status.set_value(self._osm.freeway_text())
    source = self._params.get("SpeedLimitPolicy", return_default=True) or 0
    self._source_btn.set_value(tr(SPEED_LIMIT_SOURCES[source]) if source in range(len(SPEED_LIMIT_SOURCES)) else "")
    self._offset_btn.set_value(self._offset_text())
    self._version_btn.set_value(self._params.get("MapdVersion") or tr("loading..."))

  def _update_state(self):
    super()._update_state()
    now = time.monotonic()
    if now - self._last_refresh >= (REFRESH_FAST if self._osm.downloading() else REFRESH_SLOW):
      self._last_refresh = now
      self._osm.refresh()
    self._refresh_values()
    note = self._osm.tw_limits_ended()  # TOP: what the update didn't get, and why
    if note and gui_app.get_active_widget() is self:
      gui_app.push_widget(SettingDescriptionDialog(tr("taiwan speed limits"), note, self._update_icon))
    self._handle_pending()

  # *** maps ***

  def _confirm(self, title: str, icon: rl.Texture, on_confirm: Callable, red: bool = False):
    gui_app.push_widget(BigConfirmationDialog(title, icon, on_confirm, red=red))

  def _download_prompt(self):
    metered = ui_state.sm["deviceState"].networkMetered

    def confirmed():
      # TOP (B-70): metered now, without the warning shown (the network changed while it was open): asked again with it
      if not metered and ui_state.sm["deviceState"].networkMetered:
        self._download_prompt()
        return
      self._start_download()

    self._confirm(tr("slide to download\non metered network") if metered else tr("slide to download"),
                  self._update_icon, confirmed, red=metered)

  def _start_download(self):
    self._osm.start_download()
    self._last_refresh = 0.0

  def _update_prompt(self):
    if self._osm.downloading():
      self._last_refresh = 0.0
      return
    if not self._params.get("OsmLocationName"):
      gui_app.push_widget(BigDialog(tr("select a map country first"), ""))
      return
    self._download_prompt()

  def _tw_limits_prompt(self):
    """TOP: starts at once, a metered network asked about first"""
    device = ui_state.sm["deviceState"]
    if device.networkType == log.DeviceState.NetworkType.none:
      gui_app.push_widget(BigDialog(tr("no internet connection"), ""))
    elif device.networkMetered:
      self._confirm(tr("slide to download\non metered network"), self._update_icon, self._osm.update_tw_limits, red=True)
    else:
      self._osm.update_tw_limits()

  def _delete_enabled(self) -> bool:
    # TOP: not with the car on either, as OsmState.delete_maps
    return not self._busy and not self._osm.downloading() and ui_state.is_offroad()

  def _delete_prompt(self):
    def delete():
      self._busy = tr("deleting...")
      self._osm.delete_maps()
      self._busy = ""
      self._last_refresh = 0.0

    self._confirm(tr("slide to delete\nall maps"), self._delete_icon,
                  lambda: threading.Thread(target=delete, daemon=True).start(), red=True)

  def _select_location(self, kind: str):
    def fetch():
      try:
        locations = fetch_locations(NATIONS_MENU, NONE_LOCATION) if kind == "country" else fetch_locations(US_STATES_MENU, ALL_STATES)
      except Exception:
        cloudlog.exception("osm: failed to fetch locations")
        locations = []
      self._pending = (kind, locations)
      self._busy = ""

    self._busy = tr("loading list...")
    threading.Thread(target=fetch, daemon=True).start()

  def _handle_pending(self):
    # wait until the dialog that started the fetch is gone
    if self._pending is None or gui_app.get_active_widget() is not self:
      return
    kind, locations = self._pending
    self._pending = None
    if not locations:
      gui_app.push_widget(BigDialog(tr("unable to fetch the list"), tr("check the internet connection")))
      return

    titles = [loc[0] for loc in locations]
    current = self._params.get("OsmLocationTitle" if kind == "country" else "OsmStateTitle") or titles[0]
    dlg: CompactOptionDialog

    def on_confirm():
      title = dlg.get_selected_option()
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
      # runs after the picker is popped, the slider gets its own show_event
      self._download_prompt()

    dlg = CompactOptionDialog(titles, current if current in titles else titles[0], right_btn_callback=on_confirm,
                              display={titles[0]: tr(titles[0])})  # == None ==, All States
    gui_app.push_widget(dlg)

  # *** speed limit ***

  def _select_source(self):
    current = self._params.get("SpeedLimitPolicy", return_default=True) or 0
    dlg: BigMultiOptionDialog

    sources = [tr(s) for s in SPEED_LIMIT_SOURCES]

    def on_confirm():
      self._params.put("SpeedLimitPolicy", sources.index(dlg.get_selected_option()))

    dlg = BigMultiOptionDialog(sources, sources[current] if current in range(len(sources)) else None,
                               right_btn_callback=on_confirm)
    gui_app.push_widget(dlg)

  def _select_offset(self):
    unit = "%" if self._offset_type() == SpeedLimitOffsetType.PERCENT else ""
    options = [f"{v:+d}{unit}" for v in OFFSET_RANGE]
    current = self._params.get("SpeedLimitValueOffset", return_default=True) or 0
    dlg: BigMultiOptionDialog

    def on_confirm():
      self._params.put("SpeedLimitValueOffset", OFFSET_RANGE[options.index(dlg.get_selected_option())])

    dlg = BigMultiOptionDialog(options, f"{current:+d}{unit}" if current in OFFSET_RANGE else options[30], right_btn_callback=on_confirm)
    gui_app.push_widget(dlg)
