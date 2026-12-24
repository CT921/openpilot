"""
TOP: a viaduct and the road under it, an expressway and its side road: the GPS can't tell which of them the car is on, the
driver can. mapd says where there are two (liveMapDataTOP.roadLevel); the map on the driving screen and the phone app show
it and take the driver's choice (MapRoadLevel), mapd_manager passes it on to mapd (mapdIn), which keeps to it until the car
leaves that road: by a ramp, or where there's only one again.
"""
import time

from openpilot.cereal import custom, messaging
from openpilot.common.params import Params

PARAM = "MapRoadLevel"
NONE, SURFACE, ELEVATED, EITHER = "none", "surface", "elevated", "either"  # custom.RoadLevel
LEVELS = (ELEVATED, SURFACE)  # what can be chosen, as shown from the top
VALID_S = 5.  # a choice not passed on by then is dropped: the car may be on another road


def choose(params: Params, level: str, block: bool = False) -> None:
  if level not in LEVELS:
    raise ValueError(f"not a level: {level}")
  params.put(PARAM, {"level": level, "t": time.monotonic()}, block=block)


def road_level_msg(level: str):
  """mapdIn telling mapd which of the roads one over the other the car is on"""
  msg = messaging.new_message('mapdIn')
  msg.mapdIn.type = custom.MapdInputType.setRoadLevel
  msg.mapdIn.str = level
  return msg


class RoadLevelChoice:
  """mapd_manager's: the driver's choices, each once"""
  def __init__(self, params: Params):
    self.params = params
    self.last_t: float | None = None

  def poll(self, now: float, shown: str) -> str | None:
    """shown: the roadLevel the driver is shown. Without two roads there's nothing to choose (the buttons are gone, but a phone's
    request comes all the same): at a stop mapd would keep it for the roads it finds once the car moves"""
    value = self.params.get(PARAM)
    if not isinstance(value, dict):
      return None
    level, t = value.get("level"), value.get("t")
    if level not in LEVELS or not isinstance(t, (int, float)) or t == self.last_t:
      return None
    self.last_t = t
    return level if 0. <= now - t <= VALID_S and shown != NONE else None
