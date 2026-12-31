#!/usr/bin/env python3
"""
TOP: asks each source once and prints what it says, on the device (高速公路局's answers in Taiwan only):

  cd /data/openpilot && python3 -m openpilot.top.mapd.freeway_traffic.check          the sources
  cd /data/openpilot && python3 -m openpilot.top.mapd.freeway_traffic.check 1 S 41.5  and what'd be shown at 國道1號 southbound 41.5 km

--save DIR keeps their answers as they came (nothing of the key in them).
"""
import argparse
import collections
import datetime
import os
import time

from openpilot.common.params import Params
from openpilot.top.mapd.freeway_traffic.ahead import Traffic, ahead, level
from openpilot.top.mapd.freeway_traffic.roads import Place, network
from openpilot.top.mapd.freeway_traffic.sources import TAIPEI, Feed, SourceError, Sources, bureau_records, wall_time
from openpilot.top.mapd.freeway_traffic.trafficd import credentials


def print_words(file: bytes) -> None:
  """高速公路局's events in its own words, how many of each: what there is a kind for, and which lanes its digits are"""
  said = collections.Counter((r.get("inc_type_name", ""), r.get("inc_name", ""), r.get("inc_blockage", "")) for r in bureau_records(file)[1])
  for (type_, name, lanes), n in said.most_common(40):
    print(f"  {n:3} {type_} / {name} / {lanes}")


def ask[T](feed: Feed[T], what: str, save: str | None) -> T | None:
  name = f"{what} {feed.source}"
  if not feed.usable():
    print(f"{name}: no TDX key set")
    return None
  start = time.monotonic()
  try:
    answer = feed.get()
    file = answer.file
    if save:
      os.makedirs(save, exist_ok=True)
      with open(os.path.join(save, name.replace(" ", "_")), "wb") as f:
        f.write(file)
    feed.take(answer, wall_time())
  except SourceError as e:
    print(f"{name}: failed: {e}")
    return None
  age = f"{datetime.datetime.fromtimestamp(feed.time, TAIPEI):%m-%d %H:%M}{'' if feed.fresh(wall_time()) else ' (too old)'}"
  print(f"{name}: {len(file) / 1024.:.0f} KB in {time.monotonic() - start:.1f} s, from {age}")
  if what == "events" and feed.source == "freewayBureau":
    print_words(file)
  return feed.data


def main() -> None:
  parser = argparse.ArgumentParser(description="ask the freeway traffic's sources")
  parser.add_argument("road", nargs="?", choices=["1", "1H", "2", "2A", "3", "3A", "4", "5", "6", "8", "10"])
  parser.add_argument("way", nargs="?", choices=list("NSEW"))
  parser.add_argument("kilometre", nargs="?", type=float)
  parser.add_argument("--save")
  args = parser.parse_args()
  params, roads = Params(), network()
  sources = Sources(lambda: credentials(params))
  for feed in sources.speeds:
    if (speeds := ask(feed, "speeds", args.save)) is not None:
      known = {id_: kph for id_, kph in speeds.items() if id_ in roads.section_ids}
      slow = collections.Counter(level(kph) or "fast" for kph in known.values())
      print(f"  {len(speeds)} sections, {len(known)} of the freeways' {len(roads.section_ids)}: {dict(slow)}")
  for feed in sources.events:
    if (events := ask(feed, "events", args.save)) is not None:
      print(f"  {len(events)} on the freeways: {dict(collections.Counter(e.kind for e in events))}")
      for e in events[:20]:
        print(f"  {e.kind} 國{e.road} {'S/E' if e.up else 'N/W'} {e.low / 1000.:.1f}-{e.high / 1000.:.1f} km lanes {e.lanes or '-'} {e.place}")
  if args.kilometre is not None:
    speed_feed, event_feed = sources.best(sources.speeds), sources.best(sources.events)
    place = Place(args.road, args.way in "SE", args.kilometre * 1000.)
    traffic = Traffic((speed_feed.data if speed_feed else None) or {}, (event_feed.data if event_feed else None) or [])
    print(f"ahead of 國{args.road} {args.way} {args.kilometre} km:")
    for item in ahead(roads, place, traffic):
      speed = f"{item.speed:.0f} km/h" if item.speed > 0. else "-"
      print(f"  {item.kind} in {item.distance / 1000.:.1f} km, {item.length / 1000.:.1f} km long, {speed} {item.lanes} {item.place}")


if __name__ == "__main__":
  main()
