"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

import math

from openpilot.common.constants import CV
from openpilot.top.selfdrive.controls.lib.speed_limit import DASH_RATIO_MAX, DASH_RATIO_MIN_SPEED, DASH_RATIO_RC

GPS_SERVICES = ("gpsLocationExternal", "gpsLocation")


def gps_service(sm, preferred: str) -> str:
  """TOP (B-27): the GPS service to read from sm, the one coming: plannerd subscribes both (GPS_SERVICES), as only one runs
  (manager: ubloxd or qcomgpsd, by UbloxAvailable). preferred (get_gps_location_service, UbloxAvailable as read at start)
  when both or neither are coming: neither, the one that came last. plannerd and its controllers each read
  UbloxAvailable once: one flipped in between, or after (manager writes it), had them read a service plannerd didn't
  subscribe (a KeyError every frame), or one that no longer came (the map's speed limit and SCC-M off for the drive).
  As asked when sm isn't a SubMaster (the maneuver tests' dict, a test's stand-in), or has neither"""
  services = getattr(sm, "services", None)
  if not isinstance(services, list):
    return preferred
  subscribed = [s for s in dict.fromkeys((preferred, *GPS_SERVICES)) if s in services]
  if not subscribed:
    return preferred
  alive = getattr(sm, "alive", None)
  coming = [s for s in subscribed if isinstance(alive, dict) and alive.get(s)]
  if coming:
    return coming[0]
  recv_time = getattr(sm, "recv_time", None)
  if isinstance(recv_time, dict):
    return max(subscribed, key=lambda s: recv_time.get(s) or 0.)  # the first (preferred) when none came
  return subscribed[0]


def message_age(sm, service: str, now_service: str = "modelV2") -> float:
  """TOP (B-25): s from the service's last message to now_service's (the planner runs on modelV2's), by the messages'
  own times. 0 when they aren't there: the maneuver tests' dict of messages, a test's stand-in"""
  times = getattr(sm, "logMonoTime", None)
  if not isinstance(times, dict) or not times.get(service) or not times.get(now_service):
    return 0.
  return max(0., (times[now_service] - times[service]) * 1e-9)


class DashRatio:
  """TOP: the dash's speed over the car's own (carState.vEgoCluster / vEgo), 1 until it's known. A limit is a speed on the
  dash, as the set speed: the driver reads it there and the HUD's overspeed goes by it. SLA took it for the car's own, and
  held a Prius v at 76 on the dash in a 70 zone (1.09, the GPS 73-74)"""
  def __init__(self):
    self.ratio = 1.
    self._measured = 0.  # s

  def update(self, v_ego, v_ego_cluster, dt: float) -> float:
    if all(isinstance(v, (int, float)) and math.isfinite(v) for v in (v_ego, v_ego_cluster)) and \
       v_ego >= DASH_RATIO_MIN_SPEED and v_ego_cluster > 0.:
      ratio = min(max(v_ego_cluster / v_ego, 1.), DASH_RATIO_MAX)
      # the mean of what there is until there's DASH_RATIO_RC of it: the first one, up to 3 % off with the dash's whole km/h,
      # counted as much as the 10 s after it
      self.ratio += (ratio - self.ratio) * dt / (min(self._measured, DASH_RATIO_RC) + dt)
      self._measured += dt
    return self.ratio


def compare_cluster_target(v_cruise_cluster: float, target_set_speed: float, is_metric: bool) -> tuple[bool, bool]:
  speed_conv = CV.MS_TO_KPH if is_metric else CV.MS_TO_MPH
  v_cruise_cluster_conv = round(v_cruise_cluster * speed_conv)
  target_set_speed_conv = round(target_set_speed * speed_conv)

  req_plus = v_cruise_cluster_conv < target_set_speed_conv
  req_minus = v_cruise_cluster_conv > target_set_speed_conv

  return req_plus, req_minus
