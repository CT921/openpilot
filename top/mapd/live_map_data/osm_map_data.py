"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import json
import math
import os
import platform
import time

from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd.live_map_data.base_map_data import BaseMapData
from openpilot.top.navd.helpers import Coordinate

# TOP: a position older than this isn't given to mapd (it looks up the speed limit there), nor its speed limit published
POSITION_STALE_S = 5.

# TOP (B-08): mapd's outputs read here and by SCC (map_controller). They're in /dev/shm/params, which manager doesn't
# clear (CLEAR_ON_ONROAD_TRANSITION is for /data/params): an old road's or drive's, valid again as soon as mapd ran and
# the position was fresh, before mapd had looked up the new one
MAPD_OUTPUTS = ("MapSpeedLimit", "NextMapSpeedLimit", "MapAdvisorySpeedLimit", "RoadName", "MapTargetVelocities")
# written by mapd (v1.12.0) on every loop, a new file each time: a loop reads LastGPSPosition, then writes them all
MAPD_LOOP_PARAM = "MapTargetVelocities"
# loops written after the reset before they're current: the first may have read the position before it, the second
# read it at least a second after the first
LOOPS_AFTER_RESET = 2


def valid_position(lat: float, lon: float) -> bool:
  return math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 90. and abs(lon) <= 180.


def finite_number(value) -> float | None:
  """a JSON number that's finite, else None (true/false aren't numbers here). TOP (B-33): an integer too big for a
  float (400 digits) raised OverflowError in isfinite"""
  if isinstance(value, bool) or not isinstance(value, (int, float)):
    return None
  try:
    number = float(value)
  except OverflowError:
    return None
  return number if math.isfinite(number) else None


class OsmMapData(BaseMapData):
  def __init__(self):
    super().__init__()
    self.mem_params = Params("/dev/shm/params") if platform.system() != "Darwin" else self.params
    self.seen_mapd_pid: int | None = -1  # none yet: the first tick resets them
    self.mapd_loops = 0
    self.loop_stamp: tuple[int, int] | None = None

  def mapd_loop_stamp(self) -> tuple[int, int] | None:
    """which write of MAPD_LOOP_PARAM is there: mapd writes a new file and renames it over the old one"""
    try:
      st = os.stat(self.mem_params.get_param_path(MAPD_LOOP_PARAM))
    except OSError:
      return None
    return st.st_ino, st.st_mtime_ns

  def reset_outputs(self) -> None:
    """TOP (B-08): mapd stopped, (re)started, or the position came back after it was stale (a new drive, the localizer
    back): what's there was an old position's. Removed, and not current until mapd wrote LOOPS_AFTER_RESET loops"""
    for key in MAPD_OUTPUTS:
      try:
        self.mem_params.remove(key)
      except Exception:
        cloudlog.exception(f"mapd: couldn't remove {key}")
    self.mapd_loops = 0
    self.loop_stamp = self.mapd_loop_stamp()

  def update_outputs_current(self, position_came_back: bool) -> None:
    pid = self.mapd_pid()
    if pid != self.seen_mapd_pid or position_came_back:
      self.seen_mapd_pid = pid
      self.reset_outputs()
    elif (stamp := self.mapd_loop_stamp()) is not None and stamp != self.loop_stamp:
      self.loop_stamp = stamp
      self.mapd_loops += 1
    self.outputs_current = self.mapd_loops >= LOOPS_AFTER_RESET

  def update_location(self) -> None:
    location = self.sm['liveLocationKalman']
    position = list(location.positionGeodetic.value)
    # TOP (F-39): from a localizer that's still sending: SubMaster keeps its last message, whose position kept looking
    # current after it stopped. And one that's a place: NaN went out to mapd as JSON it can't read
    # (B-38) and from GPS: dead reckoning without it (a tunnel, the GPS lost) passed for tens of seconds before
    self.localizer_valid = bool(self.sm.alive['liveLocationKalman'] and location.status == log.LiveLocationKalman.Status.valid
                                and location.gpsOK and location.positionGeodetic.valid and len(position) >= 2
                                and valid_position(*position[:2]))

    now = time.monotonic()
    if self.localizer_valid:
      orientation = list(location.calibratedOrientationNED.value)
      # (B-43) a heading locationd knows: parked since the start it's any (the GPS bearing then), and mapd took the
      # road going the other way
      yaw = orientation[2] if location.calibratedOrientationNED.valid and len(orientation) >= 3 else math.nan
      # in degrees, and a number there too: a huge yaw is inf after the conversion (JSON "Infinity")
      bearing = math.degrees(yaw) if math.isfinite(yaw) else math.nan
      self.last_bearing = bearing if math.isfinite(bearing) else None
      self.last_position = Coordinate(position[0], position[1])
      self.last_valid_t = now

    # TOP: the position saved from an earlier drive, or the last one before the localizer lost it, isn't where the car is
    was_fresh = self.position_fresh
    self.position_fresh = self.last_valid_t is not None and now - self.last_valid_t < POSITION_STALE_S
    self.update_outputs_current(self.position_fresh and not was_fresh)
    if self.last_position is None or not self.position_fresh:
      return

    params = {
      "latitude": self.last_position.latitude,
      "longitude": self.last_position.longitude,
    }

    if self.last_bearing is not None:
      params['bearing'] = self.last_bearing

    # LastGPSPosition is BYTES since 0.11.2 (ubloxd's capnp in /data/params); pfeiferj's mapd reads this JSON from /dev/shm/params
    self.mem_params.put("LastGPSPosition", json.dumps(params).encode(), block=True)

  def get_current_speed_limit(self) -> float:
    return finite_number(self.mem_params.get("MapSpeedLimit")) or 0.0  # TOP (B-33): what isn't a finite number is none

  def get_current_road_name(self) -> str:
    return str(self.mem_params.get("RoadName") or "")

  def get_next_speed_limit_and_distance(self) -> tuple[float, float]:
    """(the limit ahead, m to where it starts), (0, 0) for none. TOP (F-44): mapd writes it, and anything else than
    {"speedlimit": number, "latitude": .., "longitude": ..} at a real place is none: it made mapd_manager crash over
    and over. Nor without where it starts: no coordinates (or 0, 0) gave a distance of 0, as if it started here. One
    of them 0 is a place (on the equator, the prime meridian)."""
    section = self.mem_params.get("NextMapSpeedLimit")
    if not isinstance(section, dict) or self.last_position is None:
      return 0., 0.
    limit = finite_number(section.get("speedlimit"))
    lat, lon = finite_number(section.get("latitude")), finite_number(section.get("longitude"))
    if limit is None or limit <= 0. or lat is None or lon is None or (lat == 0. and lon == 0.) or not valid_position(lat, lon):
      return 0., 0.
    return limit, self.last_position.distance_to(Coordinate(lat, lon))
