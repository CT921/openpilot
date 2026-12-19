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

    self.sm = messaging.SubMaster(['liveLocationKalman', 'managerState'])  # TOP: managerState, mapd_running()
    self.pm = messaging.PubMaster(['liveMapDataTOP'])

    self.localizer_valid = False
    self.last_valid_t: float | None = None  # TOP: when the localizer last had a position
    self.position_fresh = False
    self.outputs_current = False  # TOP (B-08): mapd's outputs were written for the current position (OsmMapData)
    self.last_bearing = None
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

  def mapd_running(self) -> bool:
    """TOP (F-06, F-08): mapd still running. Its outputs (the speed limits here, the curve speeds SCC reads) are params
    it leaves as they were when it stops or crashes: an old road's, read as current. TOP (B-30): by a manager that's
    still sending (2 Hz, alive within 5 s): SubMaster keeps the last managerState, whose mapd ran forever once the
    manager hung, nobody restarting a mapd that crashed"""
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
    current = self.position_fresh and self.mapd_running() and self.outputs_current
    mapd_top_send.valid = bool(self.sm['liveLocationKalman'].gpsOK) and current
    live_map_data = mapd_top_send.liveMapDataTOP

    live_map_data.speedLimitValid = bool(MAX_SPEED_LIMIT > speed_limit > 0) and current
    live_map_data.speedLimit = speed_limit
    live_map_data.speedLimitAheadValid = bool(MAX_SPEED_LIMIT > next_speed_limit > 0) and current
    live_map_data.speedLimitAhead = next_speed_limit
    live_map_data.speedLimitAheadDistance = next_speed_limit_distance
    # TOP (B-31): as the limits: mapd's last road name stayed on the HUD after mapd or the GPS stopped
    live_map_data.roadName = self.get_current_road_name() if current else ""

    self.pm.send('liveMapDataTOP', mapd_top_send)

  def tick(self) -> None:
    self.sm.update(0)
    self.update_location()
    self.publish()
