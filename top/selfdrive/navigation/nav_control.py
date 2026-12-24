"""
TOP: navigation for driving, as StarPilot's route advice (openpilot/starpilot/navigation/intent.py, firestar5683/StarPilot):
- N-TSC (plannerd, SmartCruiseControlNav): navd's next maneuver lowers the cruise speed for a turn, U-turn or roundabout
- navigation turns (modeld, NavTurnDesire): at a turn of the route, the driver's matching blinker asks the model to turn

Only on a fresh navInstruction and a GPS fix now: never from navd's estimate without a fix (dead_reckoning.py, tunnels).
Mapbox's maneuver types and modifiers (navd's banner): https://docs.mapbox.com/api/navigation/directions/#maneuver-types
"""
import math
import time
from dataclasses import dataclass

from openpilot.cereal import log
from openpilot.common.constants import CV
from openpilot.selfdrive.navigation.helpers import latest_gps_source

INSTRUCTION_MAX_AGE = 2.5  # s: navd sends one a second

# speeds to be at by the maneuver, as StarPilot's: 5, 10, 14 and 12 mph
UTURN_KPH = 8.
TURN_KPH = {'sharp left': 16., 'sharp right': 16., 'left': 23., 'right': 23.}
ROUNDABOUT_KPH = 19.
TURN_TYPES = ('turn', 'end of road')
ROUNDABOUT_TYPES = ('roundabout', 'rotary', 'roundabout turn')
# braking to it: gentler for the slower ones, and at that speed this far before the maneuver
ORDINARY_DECEL, ORDINARY_SETTLE = 0.75, 20.  # m/s^2, m
SLOW_DECEL, SLOW_SETTLE = 0.45, 8.
# TOP: m past the maneuver (its distance under 0) after which it's done: navd moves on to the next one this far past it
# (MANEUVER_TRANSITION_THRESHOLD), its next instruction up to a second later and INSTRUCTION_MAX_AGE taking it as fresh.
# The turn's speed (8 km/h for a U-turn) was held as the car drove out of it, up to 2.5 s
PASSED_DISTANCE = 10.

TURN_DESIRE_MAX_SPEED = 14.  # m/s (50 km/h): turns at an intersection, not lane changes
TURN_WINDOW_MIN, TURN_WINDOW_MAX, TURN_WINDOW_TIME = 35., 90., 6.  # m, m, s: how far before the turn its desire comes


@dataclass(frozen=True)
class Maneuver:
  type: str
  modifier: str
  distance: float  # m to it now: navd's distance less what the car went since navd sent it


def current_maneuver(sm, v_ego: float, now: float | None = None) -> Maneuver | None:
  """navd's next maneuver, None without a fresh instruction or without a GPS fix now"""
  now = time.monotonic() if now is None else now
  try:
    if latest_gps_source(sm) is None:
      return None
    age = now - sm.recv_time['navInstruction']
    if not sm.valid['navInstruction'] or not 0 <= age < INSTRUCTION_MAX_AGE:
      return None
    nav = sm['navInstruction']
    distance = float(nav.maneuverDistance) - max(float(v_ego), 0.) * age
    if not math.isfinite(distance):
      return None
    return Maneuver(str(nav.maneuverType), str(nav.maneuverModifier), distance)
  except (KeyError, AttributeError, TypeError, ValueError):
    return None


def turn_speed(maneuver: Maneuver) -> float | None:
  """m/s: the speed on the braking curve to the maneuver's, None for a maneuver driven at speed (straight on, slight
  turns, forks, ramps, merges, arriving) or done (PASSED_DISTANCE past it)"""
  if maneuver.distance < -PASSED_DISTANCE:
    return None
  if maneuver.modifier == 'uturn':
    target_kph = UTURN_KPH
  elif maneuver.type in TURN_TYPES:
    target_kph = TURN_KPH.get(maneuver.modifier)
  elif maneuver.type in ROUNDABOUT_TYPES:
    target_kph = ROUNDABOUT_KPH
  else:
    target_kph = None
  if target_kph is None:
    return None
  ordinary = maneuver.type in TURN_TYPES and maneuver.modifier in ('left', 'right')
  decel, settle = (ORDINARY_DECEL, ORDINARY_SETTLE) if ordinary else (SLOW_DECEL, SLOW_SETTLE)
  target = target_kph * CV.KPH_TO_MS
  return math.sqrt(target * target + 2 * decel * max(0., maneuver.distance - settle))


def within_turn_window(v_ego: float, distance: float) -> bool:
  return 0. <= distance <= min(TURN_WINDOW_MAX, max(TURN_WINDOW_MIN, v_ego * TURN_WINDOW_TIME))


class NavTurnDesire:
  """modeld: a turn's desire for the model at a turn of the route, while the driver signals it"""

  def __init__(self):
    self.stop_hold = False  # the planner stops first (a red light): the turn waits for the car to stop, then go

  def update(self, sm, desire, enabled: bool, now: float | None = None):
    """the desire for the model: DesireHelper's (`desire`), or the route's turn"""
    try:
      cs = sm['carState']
      if cs.standstill or cs.leftBlinker == cs.rightBlinker:
        self.stop_hold = False
      elif sm.valid['longitudinalPlan'] and sm['longitudinalPlan'].shouldStop:
        self.stop_hold = True
      if not enabled or desire != log.Desire.none or self.stop_hold:
        return desire
      if not sm['carControl'].latActive or cs.standstill or not 0. < cs.vEgo < TURN_DESIRE_MAX_SPEED:
        return desire
      maneuver = current_maneuver(sm, cs.vEgo, now)
      if maneuver is None or maneuver.type not in TURN_TYPES or not within_turn_window(cs.vEgo, maneuver.distance):
        return desire
      if maneuver.modifier in ('left', 'sharp left') and cs.leftBlinker and not cs.rightBlinker and not cs.leftBlindspot:
        return log.Desire.turnLeft
      if maneuver.modifier in ('right', 'sharp right') and cs.rightBlinker and not cs.leftBlinker and not cs.rightBlindspot:
        return log.Desire.turnRight
    except (KeyError, AttributeError, TypeError):
      pass
    return desire
