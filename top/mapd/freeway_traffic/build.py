#!/usr/bin/env python3
"""
Makes freeway.json.gz, on a computer: python -m openpilot.top.mapd.freeway_traffic.build highway_links.geojson highway_sections.geojson

The two files: TDX's 基礎路段 (Road/Link/Shape) and 機關發布路段 (Road/Traffic/Section, SectionShape) of the freeways, as
https://github.com/watermelon1024/freeway-speed-ui keeps them in public/. 政府資料開放授權條款-第1版, 交通部 (TDX), 高速公路局.

A 基礎路段's code (交通部 路段編碼) says where it is: 000010 0 0 02030 0 N is road 000010 (國道1號), 0 the road itself (1 a ramp), 0
going up in kilometres (1 down), 20.30 km... The kilometre is its lower end's, whichever way it goes.
"""
import argparse
import collections
import gzip
import itertools
import json
import math

from openpilot.top.mapd.freeway_traffic.roads import PATH, VERSION, Point, metres, nearest

# road code: (the road as it's kept here, its codes together). The elevated 國道1號 is two codes end to end
ROADS = {"000010": "1", "00001A": "1H", "00001B": "1H", "000020": "2", "000021": "2A", "000030": "3", "000031": "3A",
         "000040": "4", "000050": "5", "000060": "6", "000080": "8", "000100": "10"}
SECTION_ROADS = {"國道1號": "1", "國道1號汐止五股高架道路": "1H", "國道2號": "2", "國道2甲": "2A", "國道3號": "3", "國道3甲": "3A",
                 "國道4號": "4", "國道5號": "5", "國道6號": "6", "國道8號": "8", "國道10號": "10"}
UP = {"S": True, "E": True, "N": False, "W": False}  # the kilometres go up from north to south and from west to east
NORTH_SOUTH = ("1", "1H", "3", "5")
SIMPLIFY_M = 4.
JOINT_M = 5.  # m between the end of one link and the start of the next one on
SECTION_OFFSET_M = 260.  # m a section's ends may be from its road's line: at an end where a link is missing


def joined(links: list, i: int, j: int) -> bool:
  return i >= 0 and j < len(links) and metres(links[i][1][-1], links[j][1][0]) < JOINT_M


def road_line(links: list[tuple[int, list[tuple[float, float]]]], up: bool) -> list[Point]:
  """(m, lat, lon) along the road from its links ((their code's m, their points the way they're driven)), m going up"""
  links = [(m, shape if up else shape[::-1]) for m, shape in sorted(links)]
  # one beside the road (a slip road's) between two that join without it
  links = [link for i, link in enumerate(links) if not joined(links, i - 1, i + 1) or (joined(links, i - 1, i) and joined(links, i, i + 1))]
  for i, (m, shape) in enumerate(links):  # one drawn the other way round (國道4號 westbound, 22 to 26 km)
    if not joined(links, i - 1, i) and not joined(links, i, i + 1):
      turned = [*links[:i], (m, shape[::-1]), *links[i + 1:]]
      if joined(turned, i - 1, i) or joined(turned, i, i + 1):
        links = turned
  points: list[Point] = []
  for i, (m, shape) in enumerate(links):
    lengths = [0., *itertools.accumulate(metres(a, b) for a, b in itertools.pairwise(shape))]
    # to the next one's kilometre if it starts where this one ends. If not (some of the road isn't there) its own length
    following = links[i + 1][0] if i + 1 < len(links) else math.inf
    span = following - m if joined(links, i, i + 1) else min(lengths[-1], following - m)
    for part, (lat, lon) in zip(lengths, shape, strict=True):
      at = m + span * part / max(lengths[-1], 1e-6)
      if not points or at > points[-1][0] + 1.:
        points.append((at, lat, lon))
  return points


def simplify(points: list[Point], tolerance: float) -> list[Point]:
  """Douglas-Peucker"""
  keep = {0, len(points) - 1}
  todo = [(0, len(points) - 1)]
  while todo:
    first, last = todo.pop()
    if last - first < 2:
      continue
    (m0, lat0, lon0), (m1, lat1, lon1) = points[first], points[last]
    worst, at = 0., 0
    for i in range(first + 1, last):
      m, lat, lon = points[i]
      t = (m - m0) / (m1 - m0)  # where it would be driving straight: its kilometre has to stay right too
      off = metres((lat, lon), (lat0 + t * (lat1 - lat0), lon0 + t * (lon1 - lon0)))
      if off > worst:
        worst, at = off, i
    if worst > tolerance:
      keep.add(at)
      todo += [(first, at), (at, last)]
  return [points[i] for i in sorted(keep)]


def build(links: dict, sections: dict) -> tuple[dict, list[str]]:
  """(freeway.json.gz's, the sections left out)"""
  shapes = collections.defaultdict(list)
  for f in links["features"]:
    code = f["properties"]["LinkID"]
    if code[:6] in ROADS and code[6] == "0":
      shapes[ROADS[code[:6]], code[7] == "0"].append((int(code[8:13]) * 10, [(lat, lon) for lon, lat, *_ in f["geometry"]["coordinates"]]))
  roads = {}
  for (road, up), parts in sorted(shapes.items()):
    line = road_line(parts, up)
    roads.setdefault(road, {})["up" if up else "down"] = {
      "line": [[round(m), round(lat * 1e6), round(lon * 1e6)] for m, lat, lon in simplify(line, SIMPLIFY_M)], "sections": []}
  skipped = []
  for f in sections["features"]:
    p = f["properties"]
    road, up = SECTION_ROADS.get(p["RoadName"]), UP.get(p["Direction"])
    if road is None or (p["Direction"] in "NS") != (road in NORTH_SOUTH):
      skipped.append(p["SectionID"])  # 快速道路, and 國道1號's end in 高雄's harbour
      continue
    side = roads[road]["up" if up else "down"]
    line = [(m, lat * 1e-6, lon * 1e-6) for m, lat, lon in side["line"]]
    shape = [(lat, lon) for lon, lat, *_ in f["geometry"]["coordinates"]]
    (first, off_first, _), (last, off_last, _) = nearest(line, shape[0]), nearest(line, shape[-1])
    if max(off_first, off_last) > SECTION_OFFSET_M or (last > first) != up:
      skipped.append(p["SectionID"])
      continue
    side["sections"].append([p["SectionID"], round(min(first, last)), round(max(first, last)), p["Start"], p["End"]])
  for road in roads.values():
    for side in road.values():
      side["sections"].sort(key=lambda s: s[1])
  return {"version": VERSION, "roads": roads}, skipped


def main() -> None:
  parser = argparse.ArgumentParser()
  parser.add_argument("links")
  parser.add_argument("sections")
  args = parser.parse_args()
  with open(args.links, encoding="utf-8") as a, open(args.sections, encoding="utf-8") as b:
    data, skipped = build(json.load(a), json.load(b))
  with open(PATH, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
    f.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
  for name, road in data["roads"].items():
    print(name, {way: (len(side["line"]), len(side["sections"]), side["line"][0][0], side["line"][-1][0]) for way, side in road.items()})
  print("not used:", skipped)


if __name__ == "__main__":
  main()
