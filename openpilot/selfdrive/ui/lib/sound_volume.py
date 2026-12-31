"""
TOP: how loud soundd plays, set by the driver in percent (C3/C3X, C4, topview and the web page): the alerts, and the speed camera's
words. soundd's own volume follows the noise in the car (0.07 to 1 of full); these change it for what is played, and leave its own
alone: 50 is as it is, 0 silent, 100 full volume, and between them louder in a noisy car all the same.
No UI code here.
"""
from openpilot.common.params import Params
from openpilot.system.ui.lib.multilang import tr_noop

ALERTS, CAMERA = "AlertVolume", "SpeedCameraVolume"
STANDARD, FULL = 50, 100
STEP = 5  # where it's not a slider
CAMERA_LEAST = 0.6  # at STANDARD: words have to be understood in a quiet car too

ALERTS_TITLE = tr_noop("Alert Volume")
ALERTS_DESC = tr_noop("How loud the device's alert sounds are: 50% as openpilot has them, 0% silent, 100% full volume. " +
                      "Below 100% they still get louder with the noise in the car. " +
                      "Orange and red warnings, and the reminder to watch the road, are never quieter than at 50%. " +
                      "The other sounds follow this: engaged, disengaged, can't engage. " +
                      "With the car on and standing still, a change is heard at once.")
CAMERA_TITLE = tr_noop("Speed Camera Volume")
CAMERA_DESC = tr_noop("How loud the speed camera voice is, apart from the alerts: 0% silent, 100% full volume. " +
                      "Below 100% it still gets louder with the noise in the car. With the car on and standing still, a change is heard at once.")


def percent(params: Params, param: str) -> int:
  value = params.get(param, return_default=True)
  return min(max(value, 0), FULL) if isinstance(value, int) else STANDARD


def _volume(own: float, chosen: int) -> float:
  if chosen <= STANDARD:
    return own * (chosen / STANDARD)
  return own ** ((FULL - chosen) / (FULL - STANDARD))  # to full volume in even steps for the ear


def alert_volume(own: float, chosen: int, must_be_heard: bool) -> float:
  """own: soundd's, by the noise. must_be_heard: a warning, not below it"""
  return _volume(own, max(chosen, STANDARD) if must_be_heard else chosen)


def camera_volume(own: float, chosen: int) -> float:
  return _volume(max(own, CAMERA_LEAST), chosen)
