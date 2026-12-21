"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

from openpilot.common.constants import CV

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


def compare_cluster_target(v_cruise_cluster: float, target_set_speed: float, is_metric: bool) -> tuple[bool, bool]:
  speed_conv = CV.MS_TO_KPH if is_metric else CV.MS_TO_MPH
  v_cruise_cluster_conv = round(v_cruise_cluster * speed_conv)
  target_set_speed_conv = round(target_set_speed * speed_conv)

  req_plus = v_cruise_cluster_conv < target_set_speed_conv
  req_minus = v_cruise_cluster_conv > target_set_speed_conv

  return req_plus, req_minus
