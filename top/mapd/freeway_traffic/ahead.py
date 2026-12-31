"""
TOP: what of the freeways' traffic is ahead of the car: queues (sections one after the other that are slow), and what
happened on the way.
"""
from dataclasses import dataclass, field, replace

from openpilot.top.mapd.freeway_traffic.roads import GAP_M, Network, Place

# km/h, 高速公路局's own scale: below 60 is 車多, below 40 壅塞
SLOW_KPH, JAM_KPH = 60., 40.
CLOSED = -1.  # the speed of a section that's closed

# what there is, as FreewayTrafficTOP.Kind has it, and from how far ahead (m) it's told
RANGE = {
  "closed": 20000., "accident": 12000., "disaster": 12000., "jam": 15000., "slow": 6000., "obstacle": 5000., "breakdown": 5000.,
  "control": 5000., "roadwork": 5000., "exitJam": 4000., "weather": 5000., "other": 4000.,
}
# which one's told if there are more than fit: each worth this many metres further away
WEIGHT = {
  "closed": 0., "accident": 0., "disaster": 0., "jam": 2000., "obstacle": 2000., "breakdown": 4000., "control": 4000.,
  "roadwork": 6000., "slow": 7000., "exitJam": 7000., "weather": 7000., "other": 9000.,
}
MAX_ITEMS = 4
PASSED_M = 150.  # past where something happened before it isn't ahead any more


@dataclass(frozen=True)
class Event:
  """something on a freeway, from low to high (m, the same for a place)"""
  kind: str
  road: str
  up: bool
  low: float
  high: float
  lanes: str = ""  # those blocked: "1,2,RS" from the inside, LS and RS the shoulders. "all". "" none or not known
  place: str = ""  # the interchange's name


@dataclass(frozen=True)
class Item:
  kind: str
  distance: float  # m, 0 in it
  length: float = 0.  # m from there on, 0 for a place
  speed: float = 0.  # km/h, 0 not known
  lanes: str = ""
  place: str = ""


@dataclass
class Traffic:
  """what the sources say"""
  speeds: dict[str, float] = field(default_factory=dict)  # a section's km/h, CLOSED
  events: list[Event] = field(default_factory=list)


def level(kph: float | None) -> str | None:
  if kph is None or kph >= SLOW_KPH:
    return None
  if kph == CLOSED:
    return "closed"
  return "jam" if kph < JAM_KPH else "slow"


def queues(roads: Network, place: Place, speeds: dict[str, float]) -> list[Item]:
  items: list[Item] = []
  hours, end = 0., 0.
  for section, near, far in roads.sections_ahead(place):
    kph = speeds.get(section.id)
    kind = level(kph)
    if kind is None or kph is None or near > RANGE[kind]:
      continue
    length = max(far - near, 1.)
    if items and items[-1].kind == kind and near - end <= GAP_M:
      last = items[-1]
      hours += length / max(kph, 1.)
      total = far - last.distance
      items[-1] = replace(last, length=total, speed=0. if kind == "closed" else total / hours,
                          place=f"{last.place.split('–')[0]}–{section.end}")
    else:
      hours = length / max(kph, 1.)
      items.append(Item(kind, near, far - near, 0. if kind == "closed" else kph, place=f"{section.start}–{section.end}"))
    end = far
  return items


def happenings(roads: Network, place: Place, events: list[Event]) -> list[Item]:
  items = []
  for event in events:
    first, last = (event.low, event.high) if event.up else (event.high, event.low)
    if event.kind not in RANGE or not roads.on_the_way(place, event.road, event.up, last):
      continue
    near, far = place.distance(first), place.distance(last)
    if far < -PASSED_M or near > RANGE[event.kind]:
      continue
    near = max(near, 0.)
    items.append(Item(event.kind, near, max(far - near, 0.) if first != last else 0., lanes=event.lanes, place=event.place))
  return items


def ahead(roads: Network, place: Place, traffic: Traffic) -> list[Item]:
  """what's ahead, the most important first: of each kind the nearest"""
  items = queues(roads, place, traffic.speeds) + happenings(roads, place, traffic.events)
  first: dict[str, Item] = {}
  for item in sorted(items, key=lambda i: i.distance):
    first.setdefault(item.kind, item)
  return sorted(first.values(), key=lambda i: (i.distance + WEIGHT[i.kind], i.distance))[:MAX_ITEMS]
