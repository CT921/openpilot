#!/usr/bin/env python3
"""
TOP: freewayTrafficTOP, once a second while driving with FreewayTraffic on: what's ahead on the freeway the car is on. For the
driver to see only: nothing in openpilot drives by it.

The sites are asked from a thread of its own (a slow answer doesn't hold up the distances), and only on a freeway. selfdrived ignores this
process (DISPLAY_ONLY_PROCESSES): its crash doesn't take openpilot off.
"""
import math
import threading
import time

import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom, log
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper
from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd.freeway_traffic.ahead import Item, Traffic, ahead
from openpilot.top.mapd.freeway_traffic.roads import Locator, Network, Place, Position, network, road_of
from openpilot.top.mapd.freeway_traffic.sources import Feed, Sources

HEADING_MIN_SPEED = 2.  # m/s, below it which way the car goes is the last one
WANTED_FOR_S = 180.  # the sites are asked this long after the freeway (a service area, a ramp to the next)
MAX_DT_S = 5.
STATUS_S = 10.  # between two FreewayTrafficStatus
Kind = custom.FreewayTrafficTOP.Kind
Source = custom.FreewayTrafficTOP.Source


def credentials(params: Params) -> tuple[str, str]:
  return (params.get("TdxClientId") or "").strip(), (params.get("TdxClientSecret") or "").strip()


def status(sources: Sources) -> dict:
  """how it went, for the settings: no positions, no key"""
  def feed(f: Feed) -> dict:
    return {"source": f.source, "time": round(f.time), "error": f.error[:80], "asked": f.data is not None or bool(f.errors)}
  return {"speeds": [feed(f) for f in sources.speeds if f.usable()], "events": [feed(f) for f in sources.events if f.usable()]}


class Fetcher(threading.Thread):
  def __init__(self, params: Params, sources: Sources):
    super().__init__(daemon=True, name="freeway_traffic")
    self.params = params
    self.sources = sources
    self.wanted = threading.Event()
    self.told: dict | None = None
    self.told_t = -math.inf

  def step(self) -> None:
    if self.wanted.is_set():
      self.sources.update()
      now, news = time.monotonic(), status(self.sources)
      if news != self.told and now - self.told_t >= STATUS_S:
        self.told, self.told_t = news, now
        self.params.put("FreewayTrafficStatus", news, block=True)

  def run(self) -> None:
    while True:
      try:
        self.step()
      except Exception:
        cloudlog.exception("freeway_traffic")
        time.sleep(30.)
      time.sleep(1.)


class FreewayTraffic:
  def __init__(self, sources: Sources, roads: Network | None = None):
    self.sources = sources
    self.roads = roads or network()
    self.locator = Locator(self.roads)
    self.heading: float | None = None
    self.position: tuple[float, float] | None = None
    self.last_t: float | None = None
    self.seen_t = -math.inf

  def update_position(self, sm) -> float:
    """m/s"""
    location = sm['liveLocationKalman']
    place, velocity = list(location.positionGeodetic.value), list(location.velocityNED.value)
    current = sm.alive['liveLocationKalman'] and location.status == log.LiveLocationKalman.Status.valid and location.gpsOK
    speed = max(float(sm['carState'].vEgo), 0.) if sm.alive['carState'] else 0.
    if current and location.positionGeodetic.valid and len(place) >= 2 and all(math.isfinite(x) for x in place[:2]):
      self.position = place[0], place[1]
      if location.velocityNED.valid and len(velocity) >= 2 and math.hypot(velocity[0], velocity[1]) >= HEADING_MIN_SPEED:
        self.heading = math.degrees(math.atan2(velocity[1], velocity[0])) % 360.
    else:
      self.position = None  # the Locator goes on by the speed
    return speed if math.isfinite(speed) else 0.

  def update(self, now: float, sm) -> tuple[Place | None, list[Item]]:
    moved = self.update_position(sm) * (min(now - self.last_t, MAX_DT_S) if self.last_t is not None else 0.)
    self.last_t = now
    out = sm['mapdOut']
    known = bool(sm.alive['mapdOut'] and out.tileLoaded and out.wayId != 0 and str(out.waySelectionType) != "fail")
    road = road_of(str(out.wayRef or ""), str(out.highwayClass), f"{out.wayName} {out.roadName}") if known else None
    position = Position(*self.position, self.heading) if self.position is not None else None
    place = self.locator.update(now, position, known, road, moved)
    if place is None:
      return None, []
    self.seen_t = now
    speeds, events = self.sources.best(self.sources.speeds), self.sources.best(self.sources.events)
    traffic = Traffic((speeds.data if speeds else None) or {}, (events.data if events else None) or [])
    return place, ahead(self.roads, place, traffic)

  def wanted(self, now: float) -> bool:
    return now - self.seen_t < WANTED_FOR_S

  def message(self, place: Place | None, items: list[Item]):
    speeds, events = self.sources.best(self.sources.speeds), self.sources.best(self.sources.events)
    msg = messaging.new_message('freewayTrafficTOP')
    msg.valid = place is not None and (speeds is not None or events is not None)
    traffic = msg.freewayTrafficTOP
    if place is not None:
      traffic.road, traffic.kilometresUp, traffic.kilometre = place.road, place.up, place.m / 1000.
    traffic.speedSource = getattr(Source, speeds.source) if speeds else Source.none
    traffic.eventSource = getattr(Source, events.source) if events else Source.none
    if msg.valid:
      for to, item in zip(traffic.init('items', len(items)), items, strict=True):
        to.kind = getattr(Kind, item.kind)
        to.distance, to.length, to.speed, to.lanes, to.place = item.distance, item.length, item.speed, item.lanes, item.place
    return msg


def main() -> None:
  params = Params()
  sources = Sources(lambda: credentials(params))
  traffic, fetcher = FreewayTraffic(sources), Fetcher(params, sources)
  fetcher.start()
  pm = messaging.PubMaster(['freewayTrafficTOP'])
  sm = messaging.SubMaster(['liveLocationKalman', 'mapdOut', 'carState'])
  rk = Ratekeeper(1., print_delay_threshold=None)
  while True:
    sm.update(0)
    now = time.monotonic()
    place, items = traffic.update(now, sm)
    if traffic.wanted(now):
      fetcher.wanted.set()
    else:
      fetcher.wanted.clear()
    pm.send('freewayTrafficTOP', traffic.message(place, items))
    rk.keep_time()


if __name__ == "__main__":
  main()
