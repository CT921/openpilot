#!/usr/bin/env python3
"""
TOP: what 省道's limits in tw_limits' data have to be. They're also taken from a copy that's updated without a release (the
repo's tw-limits branch), so they're checked as a whole, by the same rules everywhere: made from the government's files
(build.py, on the device and by that branch's workflow), before a copy is published (tools/release/mirror_release.sh) and
before a device uses it (update.py). Its own numbers aren't believed: an empty table that says it has 11,000 signs, a date in
the future (no newer data would be taken any more), or limits no road has.

The standard library only: mirror_release.sh runs it as a file, without openpilot:
  python3 -I top/mapd/tw_limits/check.py < tw_limits.json.gz
"""
import datetime
import gzip
import itertools
import json
import math
import re
import sys
import zlib

VERSION = 1
MAX_JSON_BYTES = 64 * 1024 * 1024
COPY_GROUP = "provincial"

# where the data applies: Taiwan with its outlying islands (lat, lon)
TAIWAN_BOUNDS = ((21.7, 118.1), (26.5, 122.2))
M_PER_DEG = 111_320.
SUFFIXES = "甲乙丙丁戊己庚辛壬癸"

LIMITS = range(15, 125, 5)  # km/h, on any sign
EXPRESSWAYS = range(61, 89)  # 快速公路: 台61 to 台88
# more than the highest there is (Dec 2026: 100 on 快速公路, 90 on one other sign): a slip in the file, or not its data
HIGHEST_EXPRESSWAY, HIGHEST = 110, 90

# fewer isn't all of it (Dec 2026: 95 roads, 10545 limits on them, both ways)
MIN_ROADS, MIN_LIMITS = 60, 7000
MAX_M = 600_000  # 台9 has 476 km
ON_LINE_M = 50.  # a sign this far off the end of its road's line is still on it
# between two points of a road's line, by its kilometres: it isn't longer than the way along the road, but for a kilometre post
# moved after the road was built anew (Dec 2026: up to 290 m more than 1.3 times)
LONGER, LONGER_M = 1.5, 1000.
NOT_YET_DAYS = 1  # a date this far ahead is only another time zone's

_ROUTE = re.compile(rf"台(\d{{1,2}})[{SUFFIXES}]?")


def in_taiwan(lat: float, lon: float) -> bool:
  (lat0, lon0), (lat1, lon1) = TAIWAN_BOUNDS
  return lat0 <= lat <= lat1 and lon0 <= lon <= lon1


def is_expressway(route: str) -> bool:
  m = re.match(r"台(\d+)", route)
  return m is not None and int(m[1]) in EXPRESSWAYS


def highest(route: str) -> int:
  """km/h: a higher limit isn't this road's"""
  return HIGHEST_EXPRESSWAY if is_expressway(route) else HIGHEST


def _integers(values, count: int) -> bool:
  return isinstance(values, list) and len(values) == count and all(type(v) is int for v in values)


def line_problem(line) -> str | None:
  """why a road's line (pieces of [m, lat, lon], 1e-6 deg) can't be one, or None"""
  if not isinstance(line, list) or not line or not all(isinstance(piece, list) and len(piece) > 1 for piece in line):
    return "no line"
  points = [point for piece in line for point in piece]
  if not all(_integers(point, 3) for point in points):
    return "a point that isn't [m, lat, lon]"
  if points[0][0] < 0 or points[-1][0] > MAX_M or any(a[0] >= b[0] for a, b in itertools.pairwise(points)):
    return "its kilometres don't go up"
  if not all(in_taiwan(lat * 1e-6, lon * 1e-6) for _, lat, lon in points):
    return "a point not in Taiwan"
  for piece in line:
    for (m0, lat0, lon0), (m1, lat1, lon1) in itertools.pairwise(piece):
      away = math.hypot(lat1 - lat0, (lon1 - lon0) * math.cos(math.radians(lat0 * 1e-6))) * 1e-6 * M_PER_DEG
      if away > (m1 - m0) * LONGER + LONGER_M:
        return f"{away:.0f} m apart at {m0} m"
  return None


def limits_problem(limits, line: list, up: bool, most: int) -> str | None:
  """why a road's limits one way ([m, limit, other], in the order they're passed) can't be, or None"""
  if not isinstance(limits, list) or not all(_integers(entry, 3) for entry in limits):
    return "a limit that isn't [m, limit, other]"
  for m, limit, other in limits:
    if limit not in LIMITS or limit > most or (other != 0 and (other not in LIMITS or other > most)):
      return f"{limit} ({other}) km/h at {m} m"
    if not any(piece[0][0] - ON_LINE_M <= m <= piece[-1][0] + ON_LINE_M for piece in line):
      return f"a limit at {m} m, not on it"
  if any((a[0] >= b[0]) if up else (a[0] <= b[0]) for a, b in itertools.pairwise(limits)):
    return "its limits aren't in order"
  return None


def limit_count(group) -> int:
  """the limits there really are, whatever the group's count says"""
  routes = group.get("routes") if isinstance(group, dict) else None
  if not isinstance(routes, dict):
    return 0
  return sum(len(road[way]) for road in routes.values() if isinstance(road, dict)
             for way in ("up", "down") if isinstance(road.get(way), list))


def routes_problem(group, min_roads: int = MIN_ROADS, min_limits: int = MIN_LIMITS) -> str | None:
  """why a provincial group's roads can't be used, or None"""
  routes = group.get("routes") if isinstance(group, dict) else None
  if not isinstance(routes, dict):
    return "no roads"
  for name, road in routes.items():
    if not _ROUTE.fullmatch(name) or not isinstance(road, dict):
      return f"not a road: {name[:20]!r}"
    problem = line_problem(road.get("line")) or limits_problem(road.get("up"), road["line"], True, highest(name)) or \
      limits_problem(road.get("down"), road["line"], False, highest(name))
    if problem is not None:
      return f"{name}: {problem}"
  found, count = limit_count(group), group.get("count")
  if len(routes) < min_roads or found < min_limits:
    return f"not whole: {len(routes)} roads, {found} limits"
  # a sign is one way's or both ways', and few are at one place (Dec 2026: 10545 limits of 11515 signs)
  if type(count) is not int or found > 2 * count or count > 2 * found:
    return f"{found} limits of {count!r} signs"
  return None


def date_problem(date, today: datetime.date) -> str | None:
  """why a group's date can't be, or None. It's compared as text: only YYYY-MM-DD (20261205 would be newer than any)"""
  try:
    day = datetime.date.fromisoformat(date)
  except (TypeError, ValueError):
    return f"no date: {str(date)[:20]!r}"
  if day.isoformat() != date:
    return f"not a date as the others: {date[:20]!r}"
  return f"from the future: {date}" if day > today + datetime.timedelta(days=NOT_YET_DAYS) else None


def copy_problem(group, today: datetime.date) -> str | None:
  """why a copy of 省道's limits can't be used, or None"""
  return routes_problem(group) or date_problem(group.get("date"), today)


OLD_DAYS = 60


def main() -> int:
  """the copy on standard input: what it is, or why it can't be published"""
  today = datetime.date.today()
  try:
    with gzip.open(sys.stdin.buffer) as f:
      raw = f.read(MAX_JSON_BYTES + 1)
    data = json.loads(raw) if len(raw) <= MAX_JSON_BYTES else None
  except (OSError, EOFError, ValueError, zlib.error, RecursionError) as e:
    print(f"can't be read: {type(e).__name__}", file=sys.stderr)
    return 1
  if not isinstance(data, dict) or data.get("version") != VERSION:
    print(f"not version {VERSION}'s data", file=sys.stderr)
    return 1
  group = data.get(COPY_GROUP)
  problem = copy_problem(group, today)
  if problem is not None:
    print(problem, file=sys.stderr)
    return 1
  days = (today - datetime.date.fromisoformat(group["date"])).days
  old = f", {days} days old: put newer files on that branch first (its README)" if days > OLD_DAYS else ""
  print(f"speed limits of provincial highways, {group['date']}, {group['count']} signs{old}")
  return 0


if __name__ == "__main__":
  sys.exit(main())
