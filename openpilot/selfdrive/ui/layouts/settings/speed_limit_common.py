"""
TOP: the speed limit settings' texts, options and what they go by, shared by the comma 3/3X page (speed_limit.py), the comma four's
(mici) and opview's API. No UI code here: the API runs in webrtcd and the fleet manager, and the UI's ui_state subscribes to every
message it shows (msgq has a limited number of readers).
"""
from enum import IntEnum

from openpilot.common.params import Params
from openpilot.system.ui.lib.multilang import tr_noop


class SpeedLimitMode(IntEnum):
  OFF = 0
  INFO = 1
  WARNING = 2
  ASSIST = 3


class SpeedLimitOffsetType(IntEnum):
  NONE = 0
  FIXED = 1
  PERCENT = 2


class SpeedLimitSourcePolicy(IntEnum):
  CAR_ONLY = 0
  MAP_ONLY = 1
  CAR_FIRST = 2
  MAP_FIRST = 3
  COMBINED = 4


MODE_DESCRIPTIONS: dict[int, str] = {
  SpeedLimitMode.OFF: tr_noop("Off: Disables the Speed Limit functions."),
  SpeedLimitMode.INFO: tr_noop("Information: Displays the current road's speed limit."),
  SpeedLimitMode.WARNING: tr_noop("Warning: Provides a warning when exceeding the current road's speed limit."),
  SpeedLimitMode.ASSIST: tr_noop("Assist: Drives at the current road's speed limit, once confirmed with the +/- buttons. On cars that keep the set " +
                                 "speed themselves (Toyota), a set speed of 120 km/h (70 mph) or more confirms it, and every limit after it until " +
                                 "openpilot disengages."),
}

OFFSET_DESCRIPTIONS: dict[int, str] = {
  SpeedLimitOffsetType.NONE: tr_noop("None: No Offset"),
  SpeedLimitOffsetType.FIXED: tr_noop("Fixed: Adds a fixed offset [Speed Limit + Offset]"),
  SpeedLimitOffsetType.PERCENT: tr_noop("Percent: Adds a percent offset [Speed Limit + (Offset % Speed Limit)]"),
}

SOURCE_DESCRIPTIONS: dict[int, str] = {
  SpeedLimitSourcePolicy.CAR_ONLY: tr_noop("• Car Only: Use Speed Limit data only from Car"),
  SpeedLimitSourcePolicy.MAP_ONLY: tr_noop("• Map Only: Use Speed Limit data only from OpenStreetMaps"),
  SpeedLimitSourcePolicy.CAR_FIRST: tr_noop("• Car First: Use Speed Limit data from Car if available, else use from OpenStreetMaps"),
  SpeedLimitSourcePolicy.MAP_FIRST: tr_noop("• Map First: Use Speed Limit data from OpenStreetMaps if available, else use from Car"),
  SpeedLimitSourcePolicy.COMBINED: tr_noop("• Combined: Use combined Speed Limit data from Car & OpenStreetMaps"),
}

# TOP: when the sign is on the driving screen (SpeedLimitSign), the camera ahead told by the device (SpeedCameraVoice), and
# whether the places of mobile ones (MobileCameraWarning) and of what else is fined for (EnforcementWarning) count. For Taiwan,
# whose cameras are known (top/mapd/tw_limits); the comma four's page and opview's API have them too
SPEED_LIMIT_SIGN, SPEED_CAMERA_VOICE, MOBILE_CAMERAS = "SpeedLimitSign", "SpeedCameraVoice", "MobileCameraWarning"
ENFORCEMENT = "EnforcementWarning"
SIGN_TITLE = tr_noop("Speed Limit Sign")
SIGN_OPTIONS = (tr_noop("Near Cameras"), tr_noop("Always"))
SIGN_DESC = tr_noop("Near Cameras: The sign comes with a speed camera ahead, with its limit and how far it is, and goes when it's passed. " +
                    "In an average speed zone it stays to the end, with your average and the distance left.\nAlways: The road's limit stays on the screen too.")
SIGN_ASSIST_DESC = tr_noop("While the sign isn't there, the limit the assist drives at is in the MAX box.")  # C3 and topview; C4's in its osm.py
CAMERA_VOICE_TITLE = tr_noop("Speed Camera Voice")
CAMERA_VOICE_DESC = tr_noop("The device tells the speed camera ahead, how far it is and its limit, and to slow down if you're faster, until it's passed. " +
                            "In an average speed zone your average near its end, and the last 10 seconds counted down. " +
                            "In Chinese; with another language set, short sounds. topview can change them to your phone's voice.")

MOBILE_CAMERAS_TITLE = tr_noop("Mobile Speed Cameras")
MOBILE_CAMERAS_DESC = tr_noop("Warns you of the places where the police often put a mobile speed camera too, from the lists that " +
                              "Taipei, New Taipei, Taichung and Hsinchu City publish. There may be none when you pass. Where a list names only a stretch " +
                              "of a street, the warning counts down to where that stretch begins. Taiwan Speed Limit Data updates the lists, " +
                              "except Taipei's, which comes with a new version of TOP.")


ENFORCEMENT_TITLE = tr_noop("Red Lights and Other Fines")
ENFORCEMENT_DESC = tr_noop("Warns you of the places where cameras fine for something else than your speed, in a yellow box and with the speed " +
                           "cameras' voice: running a red light, tailgating, changing lanes, not stopping for pedestrians, turns, signs and lane " +
                           "markings, parking and more, from the lists that the police of the counties and the freeways publish. " +
                           "Taiwan Speed Limit Data updates them.")


def cameras_shown(params: Params) -> bool:
  """the settings of Taiwan's cameras: with its maps, as its limits' (OsmState.tw_limits_shown)"""
  return params.get("OsmLocationName") == "TW"


def sign_shown(params: Params) -> bool:
  return cameras_shown(params) and _param_int(params, "SpeedLimitMode", SpeedLimitMode.INFO) != SpeedLimitMode.OFF


def _param_int(params: Params, key: str, default: int) -> int:
  try:
    return int(params.get(key, return_default=True))
  except (TypeError, ValueError):
    return default
