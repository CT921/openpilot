"""
Settings for the opview app, in dashy's /api/settings format (dragonpilot), so one app works on both.

Same settings and rules as the device's own settings pages:
- the device's language
- TOP panel: TOP_TOGGLES (+ car model), with apply_toggle's side effects (NNFF)
- common openpilot toggles, driving / acceleration personality
- speed limit settings
- OSM, the navigation maps panel: TOP's navigation toggle (NAVIGATION_TOGGLE), then mapd's maps (osm.py)
On the phone all of them are on one page, sorted by what they're for (SECTIONS), not by the device's panel they're on.

Item fields (dashy): key, type, title, description, current_value, options, min_val, max_val, step, suffix.
TOP adds: enabled (false = read only right now), disabled_reason, icon, slider (true: shown as one, any value from min_val to
max_val; step is for the buttons of an app without it).
Types: toggle_item (bool), text_spin_button_item (int index into options), spin_button_item (int, min_val..max_val),
select_item (TOP: string, one of options, for the car model).
TOP for OSM: text_item (current_value only), button_item (an action: current_value is a status text, button the button's
text, confirm / confirm_button the confirmation to ask first; the app writes true).
"""
import os
import threading
from dataclasses import dataclass, field
from typing import Any

from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.selfdrive.ui.lib import sound_volume
from openpilot.selfdrive.ui.layouts.settings.osm_common import FREEWAY_DESC, FREEWAY_STATUS_TITLE, FREEWAY_TITLE, \
  TW_LIMITS_CONFIRM, TW_LIMITS_DESC, TW_LIMITS_SOURCE_DESC, TW_LIMITS_SOURCE_TITLE, \
  TW_LIMITS_SOURCES, TW_LIMITS_TITLE
from openpilot.selfdrive.ui.layouts.settings.speed_limit_common import CAMERA_VOICE_DESC, CAMERA_VOICE_TITLE, ENFORCEMENT, ENFORCEMENT_DESC, \
  ENFORCEMENT_TITLE, MOBILE_CAMERAS, MOBILE_CAMERAS_DESC, MOBILE_CAMERAS_TITLE, MODE_DESCRIPTIONS, SIGN_ASSIST_DESC, SIGN_DESC, \
  SIGN_OPTIONS, SIGN_TITLE, SPEED_CAMERA_VOICE, SPEED_LIMIT_SIGN, cameras_shown, sign_shown
from openpilot.selfdrive.ui.layouts.settings.top_common import CURVE_SPEED_RESET, CURVE_SPEED_RESET_BUTTON, CURVE_SPEED_RESET_CONFIRM, \
  CURVE_SPEED_RESET_CONFIRM_BUTTON, CURVE_SPEED_RESET_DESC, CURVE_SPEED_RESET_TITLE, curve_speed_progress_text, reset_curve_speed
from openpilot.selfdrive.ui.layouts.settings.top_common import TOP_TOGGLES, DISENGAGED_ONLY, SUB_SETTINGS, MAP_ALWAYS_ON_TOGGLE, NAVIGATION_TOGGLE, \
  NAV_DRIVING_TOGGLES, NOT_SELECTED, CAR_MODEL_DESC, \
  apply_toggle, lag_learning_locked, load_car_list, opview_locked
from openpilot.system.ui.lib.multilang import multilang, tr_noop
from openpilot.top.system.opview_api import osm
from openpilot.top.system.opview_api.i18n import Translator
from openpilot.top.system.opview_api.pairing import PAIRING_TOGGLES, pairing_on

LITE = os.getenv("LITE") is not None

# turning these off from the phone would cut the phone off: the app from webrtcd, which stops with opview, and the web page
# (fleetmanager's /settings) from the fleet manager
READ_ONLY = {"dp_dev_opview"}
WEB_READ_ONLY = {"fleetmanager"}

# TOP: shown only where they do something, as on the device
SHOWN = {SPEED_LIMIT_SIGN: sign_shown, MOBILE_CAMERAS: cameras_shown, ENFORCEMENT: cameras_shown, SPEED_CAMERA_VOICE: cameras_shown,
         sound_volume.CAMERA: lambda params: cameras_shown(params) and params.get_bool(SPEED_CAMERA_VOICE)}

# TOP: the page's sections, and what's in them. The device itself first, then what's set most, an option right after its
# setting. Every setting is in one (test_opview_api.py); a section with nothing to show isn't there
SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
  (tr_noop("Device"), ("OpenpilotEnabledToggle", "LanguageSetting", "IsMetric", "RecordFront", "RecordAudio")),
  (tr_noop("Speed and Following"), (
    "LongitudinalPersonality", "Dynamic_Follow", "AccelPersonality", "ExperimentalMode", "SmoothStops", "topsng", "sng_e2e",
    "DisengageOnAccelerator", "ToyotaTune", "toyota_stock_long")),
  (tr_noop("Car"), (
    "CarModel", "ToyotaDriveMode", "ReverseAccChange", "AleSato_AutomaticBrakeHold", "toyota_bsm", "toyotaautolock", "toyotaautounlock")),
  (tr_noop("Steering and Lane Changes"), (
    "dp_atl", "LaneCentering", "NNFF", "DisableLateralLagLearning", "NudgelessLaneChange", "road_edge_detection")),
  (tr_noop("Slowing Down for Turns"), ("SmartCruiseControlVision", "SmartCruiseControlMap", "CurveSpeedLearning", CURVE_SPEED_RESET)),
  (tr_noop("Speed Limit"), ("SpeedLimitMode", SPEED_LIMIT_SIGN, "SpeedLimitPolicy", "SpeedLimitOffsetType", "SpeedLimitValueOffset")),
  (tr_noop("Speed Cameras and Enforcement"), (MOBILE_CAMERAS, ENFORCEMENT, SPEED_CAMERA_VOICE, sound_volume.CAMERA)),
  (tr_noop("Navigation and Traffic"), (
    NAVIGATION_TOGGLE[0], *(toggle[0] for toggle in NAV_DRIVING_TOGGLES), MAP_ALWAYS_ON_TOGGLE[0], osm.FREEWAY, osm.FREEWAY_STATUS)),
  (tr_noop("Maps and Speed Limit Data"), (
    osm.COUNTRY, osm.STATE, osm.DB_UPDATE, osm.TW_UPDATE, osm.TW_SOURCE, osm.MAPS, osm.MAPD_VERSION)),
  (tr_noop("Alerts, Volume and Screen"), ("QuietDrive", sound_volume.ALERTS, "IsLdwEnabled", "AlwaysOnDM", "OnroadScreenOff")),
  (tr_noop("Phone and Drive Files"), ("dp_dev_opview", "OpviewStreamPairing", "fleetmanager", "FleetManagerPairing")),
)

# openpilot toggles (selfdrive/ui/layouts/settings/toggles.py): param -> (title, description, icon, needs restart)
OPENPILOT_TOGGLES: dict[str, tuple[str, str, str, bool]] = {
  "OpenpilotEnabledToggle": (tr_noop("Enable openpilot"), tr_noop(
    "Use the openpilot system for adaptive cruise control and lane keep driver assistance. " +
    "Your attention is required at all times to use this feature."), "chffr_wheel.png", True),
  "ExperimentalMode": (tr_noop("Experimental Mode"), "", "experimental_white.png", False),
  "DisengageOnAccelerator": (tr_noop("Disengage on Accelerator Pedal"),
                             tr_noop("When enabled, pressing the accelerator pedal will disengage openpilot."),
                             "disengage_on_accelerator.png", False),
  "IsLdwEnabled": (tr_noop("Enable Lane Departure Warnings"), tr_noop(
    "Receive alerts to steer back into the lane when your vehicle drifts over a detected lane line " +
    "without a turn signal activated while driving over 31 mph (50 km/h)."), "warning.png", False),
  "AlwaysOnDM": (tr_noop("Always-On Driver Monitoring"), tr_noop("Enable driver monitoring even when openpilot is not engaged."),
                 "monitoring.png", False),
  "RecordFront": (tr_noop("Record and Upload Driver Camera"),
                  tr_noop("Upload data from the driver facing camera and help improve the driver monitoring algorithm."),
                  "monitoring.png", True),
  "RecordAudio": (tr_noop("Record and Upload Microphone Audio"), tr_noop(
    "Record and store microphone audio while driving. The audio will be included in the dashcam video in comma connect."),
                  "microphone.png", True),
  "IsMetric": (tr_noop("Use Metric System"), tr_noop("Display speed in km/h instead of mph."), "metric.png", False),
}
LITE_HIDDEN = {"AlwaysOnDM", "RecordFront", "RecordAudio"}  # comma three without driver camera / microphone

# TOP: the device's own language, as its settings have it (C3: Change Language, C4: language). The UI takes it over while
# running (selfdrive/ui/lib/language.py)
LANGUAGE = "LanguageSetting"
LANGUAGE_DESC = tr_noop("The language of the comma device's screen, alerts and speed camera voice. The screen changes in a few seconds. " +
                        "topview and the web page stay in the phone's language.")

LONG_PERSONALITY_DESC = tr_noop(
  "Standard is recommended. In aggressive mode, openpilot will follow lead cars closer and be more aggressive with the gas and brake. " +
  "In relaxed mode openpilot will stay further away from lead cars. On supported cars, you can cycle through these personalities with " +
  "your steering wheel distance button.")
ACCEL_PERSONALITY_DESC = tr_noop(
  "Normal is recommended. In sport mode, TOP will provide aggressive acceleration for a dynamic driving experience. " +
  "In eco mode, TOP will apply smoother and more relaxed acceleration. On supported cars, you can cycle through these " +
  "acceleration personality within Onroad Settings on the driving screen.")
SPEED_LIMIT_SOURCE_DESC = [
  tr_noop("• Car Only: Use Speed Limit data only from Car"),
  tr_noop("• Map Only: Use Speed Limit data only from OpenStreetMaps"),
  tr_noop("• Car First: Use Speed Limit data from Car if available, else use from OpenStreetMaps"),
  tr_noop("• Map First: Use Speed Limit data from OpenStreetMaps if available, else use from Car"),
  tr_noop("• Combined: Use combined Speed Limit data from Car & OpenStreetMaps"),
]
SPEED_LIMIT_OFFSET_DESC = [
  tr_noop("None: No Offset"),
  tr_noop("Fixed: Adds a fixed offset [Speed Limit + Offset]"),
  tr_noop("Percent: Adds a percent offset [Speed Limit + (Offset % Speed Limit)]"),
]

ONROAD_LOCKED_REASON = tr_noop("Change this on the device, or after the car is off.")
LONG_UNAVAILABLE_REASON = tr_noop("Experimental mode is currently unavailable on this car since the car's stock ACC is used for longitudinal control.")
LOCKED_BY_NAVIGATION_REASON = tr_noop("Always on with navigation.")
# TOP: whoever has the code once (a phone that was lent) could leave the live view and the drives open to the whole network with it
PAIRING_ON_REASON = tr_noop("For security, this can only be turned off on the device.")
LOCKED_BY_NNFF_REASON = tr_noop("Always on with NNFF Torque Control.")


class SettingError(Exception):
  def __init__(self, status: int, message: str):
    super().__init__(message)
    self.status = status
    self.message = message


@dataclass
class Setting:
  key: str
  type: str
  title: str
  description: str = ""
  icon: str = ""
  options: list[str] = field(default_factory=list)
  min_val: int = 0
  max_val: int = 0
  step: int = 1
  slider: bool = False  # TOP: spin_button_item
  default: Any = None
  needs_restart: bool = False  # restarts openpilot onroad: not while driving, OnroadCycleRequested
  offroad_only: bool = False  # TOP (F-14): applies when the device starts (car model), so not from the phone while driving
  button: str = ""  # button_item
  confirm: str = ""
  confirm_button: str = ""


def description(text: str, tr: Translator) -> str:
  """translated, as HTML. The speed limit's are a line for each option, each a text of its own in the .po files"""
  translated = tr(text)
  if translated == text:
    translated = "<br>".join(tr(line) for line in text.split("<br>"))
  return translated.replace("\n", "<br>")


def long_available(params: Params) -> bool | None:
  """openpilot longitudinal control, like ui_state.has_longitudinal_control. None before the car was ever seen."""
  cp_bytes = params.get("CarParamsPersistent")
  if not cp_bytes:
    return None
  with car.CarParams.from_bytes(cp_bytes) as CP:
    if CP.alphaLongitudinalAvailable:
      return params.get_bool("AlphaLongitudinalEnabled")
    return bool(CP.openpilotLongitudinalControl)


class SettingsAPI:
  def __init__(self, params: Params | None = None, read_only: set[str] = READ_ONLY):
    self.params = params or Params()
    self.read_only = read_only
    self._cars: list[str] | None = None
    self._cars_lock = threading.Lock()
    self._osm: osm.OsmSettings | None = None

  @property
  def osm(self) -> osm.OsmSettings:
    if self._osm is None:
      self._osm = osm.OsmSettings()
    return self._osm

  # *** schema ***

  def _cars_list(self) -> list[str]:
    with self._cars_lock:
      if not self._cars:
        self._cars = load_car_list()  # generates the list on first use (subprocess), keep it once it worked
      return self._cars

  def sections(self) -> list[tuple[str, list[Setting]]]:
    top = [Setting("CarModel", "select_item", tr_noop("Car Model"), CAR_MODEL_DESC, icon="road.png", default=NOT_SELECTED,
                   offroad_only=True)]
    for param, title, desc, icon in TOP_TOGGLES:
      top.append(Setting(param, "toggle_item", title, desc, icon, needs_restart=param in DISENGAGED_ONLY))
      if param == "QuietDrive":
        top.append(Setting(sound_volume.ALERTS, "spin_button_item", sound_volume.ALERTS_TITLE, sound_volume.ALERTS_DESC, icon,
                           max_val=sound_volume.FULL, step=sound_volume.STEP, default=sound_volume.STANDARD, slider=True))
      if param == "CurveSpeedLearning":  # TOP: how much it learned (the value), and resetting it with the car off
        top.append(Setting(CURVE_SPEED_RESET, "button_item", CURVE_SPEED_RESET_TITLE, CURVE_SPEED_RESET_DESC, icon,
                           offroad_only=True, button=CURVE_SPEED_RESET_BUTTON, confirm=CURVE_SPEED_RESET_CONFIRM,
                           confirm_button=CURVE_SPEED_RESET_CONFIRM_BUTTON))

    openpilot = []
    for param, (title, desc, icon, restart) in OPENPILOT_TOGGLES.items():
      if LITE and param in LITE_HIDDEN:
        continue
      openpilot.append(Setting(param, "toggle_item", title, desc, icon, needs_restart=restart))
      if param == "DisengageOnAccelerator":
        openpilot.append(Setting("LongitudinalPersonality", "text_spin_button_item", tr_noop("Driving Personality"), LONG_PERSONALITY_DESC,
                                 "speed_limit.png", [tr_noop("Aggressive"), tr_noop("Standard"), tr_noop("Relaxed")], default=1))
        openpilot.append(Setting("AccelPersonality", "text_spin_button_item", tr_noop("Acceleration Personality"), ACCEL_PERSONALITY_DESC,
                                 "speed_limit.png", [tr_noop("Sport"), tr_noop("Normal"), tr_noop("Eco"), tr_noop("Stock")], default=3))

    speed_limit = [
      Setting("SpeedLimitMode", "text_spin_button_item", tr_noop("Speed Limit Mode"), "<br>".join(MODE_DESCRIPTIONS.values()),
              options=[tr_noop("Off"), tr_noop("Info."), tr_noop("Warning"), tr_noop("Assist")], default=1),
      Setting(SPEED_LIMIT_SIGN, "text_spin_button_item", SIGN_TITLE, SIGN_DESC, options=list(SIGN_OPTIONS), default=0),
      Setting(MOBILE_CAMERAS, "toggle_item", MOBILE_CAMERAS_TITLE, MOBILE_CAMERAS_DESC),
      Setting(ENFORCEMENT, "toggle_item", ENFORCEMENT_TITLE, ENFORCEMENT_DESC),
      Setting(SPEED_CAMERA_VOICE, "toggle_item", CAMERA_VOICE_TITLE, CAMERA_VOICE_DESC),
      Setting(sound_volume.CAMERA, "spin_button_item", sound_volume.CAMERA_TITLE, sound_volume.CAMERA_DESC,
              max_val=sound_volume.FULL, step=sound_volume.STEP, default=sound_volume.STANDARD, slider=True),
      Setting("SpeedLimitPolicy", "text_spin_button_item", tr_noop("Speed Limit Source"), "<br>".join(SPEED_LIMIT_SOURCE_DESC),
              options=[tr_noop("Car Only"), tr_noop("Map Only"), tr_noop("Car First"), tr_noop("Map First"), tr_noop("Combined")], default=3),
      Setting("SpeedLimitOffsetType", "text_spin_button_item", tr_noop("Speed Limit Offset"), "<br>".join(SPEED_LIMIT_OFFSET_DESC),
              options=[tr_noop("None"), tr_noop("Fixed"), tr_noop("Percent")], default=0),
      Setting("SpeedLimitValueOffset", "spin_button_item", tr_noop("Offset"), min_val=-30, max_val=30, step=1, default=0),
    ]
    device = [Setting(LANGUAGE, "text_spin_button_item", tr_noop("Device Language"), LANGUAGE_DESC, options=list(multilang.languages),
                      offroad_only=True)]
    items = {s.key: s for s in (*device, *top, *openpilot, *speed_limit, *self._osm_settings())}
    sections = [(title, [items.pop(key) for key in keys if key in items]) for title, keys in SECTIONS]
    return [*sections, ("TOP", list(items.values()))]  # a new one that isn't in SECTIONS yet isn't lost

  def _osm_settings(self) -> list[Setting]:
    items = {
      osm.MAPD_VERSION: Setting(osm.MAPD_VERSION, "text_item", tr_noop("Mapd Version")),
      osm.MAPS: Setting(osm.MAPS, "button_item", tr_noop("Downloaded Maps"), button=tr_noop("DELETE"),
                        confirm=tr_noop("This will delete ALL downloaded maps\n\nAre you sure you want to delete all the maps?"),
                        confirm_button=tr_noop("Yes, delete all the maps.")),
      osm.DB_UPDATE: Setting(osm.DB_UPDATE, "button_item", tr_noop("Database Update"), button=tr_noop("UPDATE"),
                             confirm=tr_noop("This will start the download process and it might take a while to complete."),
                             confirm_button=tr_noop("Start Download")),
      osm.COUNTRY: Setting(osm.COUNTRY, "select_item", tr_noop("Country")),
      osm.STATE: Setting(osm.STATE, "select_item", tr_noop("State")),
      osm.TW_UPDATE: Setting(osm.TW_UPDATE, "button_item", TW_LIMITS_TITLE, TW_LIMITS_DESC, button=tr_noop("UPDATE"),
                             confirm=TW_LIMITS_CONFIRM, confirm_button=tr_noop("Start Download")),
      osm.TW_SOURCE: Setting(osm.TW_SOURCE, "text_spin_button_item", TW_LIMITS_SOURCE_TITLE, TW_LIMITS_SOURCE_DESC,
                             options=list(TW_LIMITS_SOURCES), default=0),
      osm.FREEWAY: Setting(osm.FREEWAY, "toggle_item", FREEWAY_TITLE, FREEWAY_DESC),
      osm.FREEWAY_STATUS: Setting(osm.FREEWAY_STATUS, "text_item", FREEWAY_STATUS_TITLE),
    }
    param, title, desc, icon = NAVIGATION_TOGGLE
    driving = [Setting(p, "toggle_item", t, d, i) for p, t, d, i in NAV_DRIVING_TOGGLES]  # TOP: right after navigation
    map_param, map_title, map_desc, map_icon = MAP_ALWAYS_ON_TOGGLE
    return ([Setting(param, "toggle_item", title, desc, icon), *driving, Setting(map_param, "toggle_item", map_title, map_desc, map_icon)] +
            [items[key] for key in self.osm.keys()])

  def _settings(self) -> dict[str, Setting]:
    return {s.key: s for _, items in self.sections() for s in items}

  # *** values and rules ***

  def value(self, s: Setting) -> Any:
    p = self.params
    if s.key in osm.KEYS:
      return self.osm.value(s.key)
    if s.key == CURVE_SPEED_RESET:
      return curve_speed_progress_text(p)
    if s.type == "toggle_item":
      if s.key in PAIRING_TOGGLES:
        return pairing_on(p, s.key)
      if s.key == "ExperimentalMode":  # TOP (B-53): kept on a car without openpilot longitudinal, off there as it is
        return p.get_bool(s.key) and long_available(p) is not False
      return p.get_bool(s.key)
    if s.key == LANGUAGE:
      return list(multilang.languages.values()).index(multilang.saved_language(p))
    if s.type == "select_item":
      return p.get(s.key, return_default=True) or s.default
    v = p.get(s.key, return_default=True)
    if s.key == "AccelPersonality" and v not in (0, 1, 2, 3):
      return 3  # unset is stock, same as the device's settings page
    try:
      return int(v) if v is not None else s.default
    except (TypeError, ValueError):
      return s.default

  def disabled_reason(self, s: Setting) -> str | None:
    """None when it can be changed from the phone right now, else why not (untranslated)"""
    p = self.params
    if s.key in osm.KEYS:
      return self.osm.disabled_reason(s.key)
    if s.key in self.read_only:
      return ""
    if s.key == "dp_dev_opview" and opview_locked(p.get_bool("NavigationEnabled")):
      return LOCKED_BY_NAVIGATION_REASON
    if s.key in PAIRING_TOGGLES and pairing_on(p, s.key):
      return PAIRING_ON_REASON
    try:
      if p.get_bool(s.key + "Lock"):
        return ""
    except Exception:
      pass
    if (s.needs_restart or s.offroad_only) and not p.get_bool("IsOffroad"):
      return ONROAD_LOCKED_REASON
    if s.key == "DisableLateralLagLearning" and lag_learning_locked(p):
      return LOCKED_BY_NNFF_REASON
    if s.key in ("ExperimentalMode", "LongitudinalPersonality") and long_available(p) is False:
      return LONG_UNAVAILABLE_REASON
    return None

  def schema(self, tr: Translator) -> dict:
    self.osm.refresh()
    sections = []
    for title, items in self.sections():
      out = []
      for s in items:
        if s.key in SUB_SETTINGS and not self.params.get_bool(SUB_SETTINGS[s.key]):
          continue  # TOP: an option of a setting that's off, as on the device
        if s.key in SHOWN and not SHOWN[s.key](self.params):
          continue
        item: dict[str, Any] = {"key": s.key, "type": s.type, "title": tr(s.title), "description": description(s.description, tr),
                                "current_value": self.osm.value(s.key, tr) if s.key in osm.KEYS else self.value(s)}
        if s.key == SPEED_LIMIT_SIGN:
          item["description"] += "<br>" + tr(SIGN_ASSIST_DESC)
        if s.key == osm.TW_UPDATE:
          item["description"] = self.osm.osm.tw_limits_desc(tr).replace("\n", "<br>")  # with what the last update didn't get, and why
        if s.icon:
          item["icon"] = s.icon
        if s.type == "text_spin_button_item":
          item["options"] = [tr(o) for o in s.options]
        elif s.type == "spin_button_item":
          item.update(min_val=s.min_val, max_val=s.max_val, step=s.step)
          if s.slider:
            item.update(slider=True, suffix="%")
          if s.key == "SpeedLimitValueOffset":
            offset_type = self.value(self._settings()["SpeedLimitOffsetType"])
            item["suffix"] = "%" if offset_type == 2 else (" km/h" if self.params.get_bool("IsMetric") else " mph")
        elif s.type == "select_item":
          item["options"] = self.osm.options(s.key) if s.key in osm.KEYS else [NOT_SELECTED, *self._cars_list()]
        elif s.type == "button_item":
          item.update(button=tr(s.button), confirm=tr(s.confirm), confirm_button=tr(s.confirm_button))
        reason = self.disabled_reason(s)
        item["enabled"] = reason is None
        if reason:
          item["disabled_reason"] = tr(reason)
        out.append(item)
      if out:
        sections.append({"title": tr(title), "settings": out})
    return {"settings": sections}

  def get(self, key: str) -> Any:
    s = self._settings().get(key)
    if s is None:
      raise SettingError(403, "Unknown param")
    return self.value(s)

  def put(self, key: str, value: Any) -> Any:
    """Validate and write one setting with the same side effects as the device's settings pages. Returns the new value."""
    s = self._settings().get(key)
    if s is None:
      raise SettingError(403, "Unknown param")
    reason = self.disabled_reason(s)
    if reason == PAIRING_ON_REASON and value is True:
      reason = None  # on again, from a page that still has it off
    if reason is not None:
      raise SettingError(409, reason or "Read-only param")

    p = self.params
    if s.key == CURVE_SPEED_RESET:  # the button: pressed (and confirmed in the app)
      reset_curve_speed(p)
      return curve_speed_progress_text(p)
    if s.key in osm.KEYS:
      if s.type == "text_item":
        raise SettingError(409, "Read-only param")
      try:
        self.osm.put(key, value)
      except ValueError as e:
        raise SettingError(400, str(e)) from None
    elif s.type == "toggle_item":
      if not isinstance(value, bool):
        raise SettingError(400, "value must be true or false")
      if key == "ExperimentalMode":
        self._put_experimental_mode(value)
      elif key in OPENPILOT_TOGGLES:
        p.put_bool(key, value, block=True)
        if s.needs_restart:
          p.put_bool("OnroadCycleRequested", True, block=True)
      else:
        apply_toggle(p, key, value, block=True)
    elif s.type in ("text_spin_button_item", "spin_button_item"):
      if isinstance(value, bool) or not isinstance(value, int):
        raise SettingError(400, "value must be an integer")
      lo, hi = (0, len(s.options) - 1) if s.type == "text_spin_button_item" else (s.min_val, s.max_val)
      if not lo <= value <= hi:
        raise SettingError(400, f"value must be between {lo} and {hi}")
      p.put(key, list(multilang.languages.values())[value] if key == LANGUAGE else value, block=True)
    elif s.type == "select_item":
      if not isinstance(value, str) or value not in (NOT_SELECTED, *self._cars_list()):
        raise SettingError(400, "unknown car model")
      p.put(key, value, block=True)
    return value

  def _put_experimental_mode(self, enabled: bool) -> None:
    p = self.params
    if enabled:
      if not long_available(p):
        raise SettingError(409, LONG_UNAVAILABLE_REASON)
    p.put_bool("ExperimentalMode", enabled, block=True)
