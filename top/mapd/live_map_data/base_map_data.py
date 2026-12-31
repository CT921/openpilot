"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
from abc import abstractmethod, ABC

import openpilot.cereal.messaging as messaging
from openpilot.common.params import Params
from openpilot.top.navd.helpers import coordinate_from_param
from openpilot.top.selfdrive.controls.lib.speed_limit import MAX_SPEED_LIMIT  # TOP (F-51): the same for the car's limits

class BaseMapData(ABC):
  def __init__(self):
    self.params = Params()

    # TOP: managerState, mapd_running(); mapdOut, pfeiferj's mapd (v2); carState, the speed without a position; the GPS, whether it has one
    self.sm = messaging.SubMaster(['liveLocationKalman', 'managerState', 'mapdOut', 'carState', 'gpsLocation', 'gpsLocationExternal'])
    self.pm = messaging.PubMaster(['liveMapDataTOP'])

    self.localizer_valid = False
    self.last_valid_t: float | None = None  # TOP: when the localizer last had a position
    self.position_fresh = False
    self.outputs_current = False  # TOP (B-08): mapd's outputs are the current position's (OsmMapData)
    self.road_level = "none"  # TOP: the roadLevel last sent, what the driver is shown (mapd_manager)
    self.last_position = coordinate_from_param("LastGPSPositionLLK", self.params)

  @abstractmethod
  def update_location(self) -> None:
    pass

  @abstractmethod
  def get_current_speed_limit(self) -> float:
    pass

  @abstractmethod
  def get_next_speed_limit_and_distance(self) -> tuple[float, float]:
    pass

  @abstractmethod
  def get_current_road_name(self) -> str:
    pass

  def get_speed_limit_source(self) -> str:
    """TOP: whose limit get_current_speed_limit's is (liveMapDataTOP.speedLimitSource)"""
    return "osm" if self.get_current_speed_limit() > 0. else "none"

  def get_road_known(self) -> bool:
    """TOP: the map has the car on a road, whether or not it has a limit (liveMapDataTOP.roadKnown)"""
    return False

  def get_road_level(self) -> tuple[str, bool]:
    """TOP: (which of the roads one over the other here the map has the car on, whether the driver chose it)"""
    return "none", False

  @property
  def goes_on(self) -> bool:
    """TOP: no position, in a tunnel, but the road is known, and the limits and the name are its (liveMapDataTOP.goesOn)"""
    return False

  @property
  def place(self) -> tuple[float, float, float] | None:
    """TOP: (lat, lon, bearing) on that road without a position (liveMapDataTOP.placeKnown)"""
    return None

  def fill_speed_camera(self, camera) -> None:
    """TOP: liveMapDataTOP.speedCamera"""

  def fill_enforcement(self, enforcement) -> None:
    """TOP: liveMapDataTOP.enforcement"""

  def mapd_running(self) -> bool:
    """TOP (F-06, F-08): mapd still running. Its outputs (the speed limits here, the curve speeds SCC reads) stay as
    they were when it stops or crashes (v1's params; v2's last message, which SubMaster keeps): an old road's, read as
    current. TOP (B-30): by a manager that's still sending (2 Hz, alive within 5 s): SubMaster keeps the last
    managerState, whose mapd ran forever once the manager hung, nobody restarting a mapd that crashed"""
    return self.sm.alive['managerState'] and any(p.name == "mapd" and p.running for p in self.sm['managerState'].processes)

  def mapd_pid(self) -> int | None:
    """TOP (B-08): the running mapd's pid, None if it isn't running: another pid is another mapd"""
    return next((p.pid for p in self.sm['managerState'].processes if p.name == "mapd" and p.running), None)

  def publish(self) -> None:
    speed_limit = self.get_current_speed_limit()
    next_speed_limit, next_speed_limit_distance = self.get_next_speed_limit_and_distance()

    mapd_top_send = messaging.new_message('liveMapDataTOP')
    # TOP: and the position mapd looked them up at is current, else they're an old road's; and mapd is still there;
    # and (B-08) it wrote them since it (re)started or the position came back, not an old road's or drive's
    mapd_current = self.position_fresh and self.mapd_running() and self.outputs_current
    # TOP: or in a tunnel: the road's own data by the distance driven, not mapd's
    goes_on = self.goes_on
    current = mapd_current or goes_on
    mapd_top_send.valid = goes_on or (bool(self.sm['liveLocationKalman'].gpsOK) and mapd_current)
    live_map_data = mapd_top_send.liveMapDataTOP

    live_map_data.goesOn = goes_on
    if (place := self.place) is not None:
      live_map_data.placeKnown = True
      live_map_data.placeLatitude, live_map_data.placeLongitude, live_map_data.placeBearing = place
    live_map_data.speedLimitValid = bool(MAX_SPEED_LIMIT > speed_limit > 0) and current
    live_map_data.speedLimit = speed_limit
    live_map_data.speedLimitSource = self.get_speed_limit_source() if live_map_data.speedLimitValid else "none"
    live_map_data.speedLimitAheadValid = bool(MAX_SPEED_LIMIT > next_speed_limit > 0) and current
    live_map_data.speedLimitAhead = next_speed_limit
    live_map_data.speedLimitAheadDistance = next_speed_limit_distance
    # TOP (B-31): as the limits: mapd's last road name stayed on the HUD after mapd or the GPS stopped
    live_map_data.roadName = self.get_current_road_name() if current else ""
    live_map_data.roadKnown = self.get_road_known() and current
    self.road_level, chosen = self.get_road_level() if mapd_current else ("none", False)
    live_map_data.roadLevel, live_map_data.roadLevelChosen = self.road_level, chosen
    self.fill_speed_camera(live_map_data.speedCamera)
    self.fill_enforcement(live_map_data.enforcement)

    self.pm.send('liveMapDataTOP', mapd_top_send)

  def tick(self) -> None:
    self.sm.update(0)
    self.update_location()
    self.publish()
