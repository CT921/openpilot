#!/usr/bin/env python3
"""TOP: how fast the navigation panel's map (display_map.py) renders on this device, for the map area (with a route) and for the
whole panel (the map always on, without one), with flat buildings (navmapd's) and in 3D, as sent, on a made-up dense city block
grid (streets every 110 x 85 m, a building every 12-30 m along them, a river, a park, an elevated motorway).

  cd /data/openpilot && python3 -m openpilot.top.selfdrive.navigation.benchmark_display_map
"""
import itertools
import math
import time

import numpy as np

from openpilot.top.selfdrive.navigation import display_map as dm
from openpilot.top.selfdrive.navigation.navmapd import DUTY, MAX_RATE

LONGITUDE, LATITUDE = 121.5170, 25.0478


def city(extent: float = 1500.0, seed: int = 3) -> dm.Scene:
  rng = np.random.default_rng(seed)
  meters = dm.EARTH_CIRCUMFERENCE * math.cos(math.radians(LATITUDE))
  origin = np.array([(LONGITUDE + 180) / 360, (1 - math.asinh(math.tan(math.radians(LATITUDE))) / math.pi) / 2])

  def mercator(points) -> np.ndarray:
    points = np.asarray(points, dtype=np.float64)
    return origin + np.column_stack([points[:, 0] / meters, -points[:, 1] / meters])

  features = dm.TileFeatures()
  xs, ys = np.arange(-extent, extent + 1, 110.0), np.arange(-extent, extent + 1, 85.0)
  for i, x in enumerate(xs):
    style = dm.PRIMARY if i % 6 == 0 else dm.SECONDARY if i % 3 == 0 else dm.STREET
    features.lines.append((style, mercator([(x, -extent), (x, extent)]), 0, f'南北{i}路'))
  for j, y in enumerate(ys):
    features.lines.append((dm.PRIMARY if j % 7 == 0 else dm.STREET, mercator([(-extent, y), (extent, y)]), 0, f'東西{j}街'))
  t = np.linspace(-extent, extent, 60)
  features.lines.append((dm.MOTORWAY, mercator(np.column_stack([-700 + 200 * np.sin(t / 500), t])), 1, '國道'))
  river = np.column_stack([380 + 40 * np.sin(t / 300), t])
  features.areas.append((dm.WATER, [mercator(np.vstack([river, river[::-1] + (120, 0)]))]))
  features.areas.append((dm.PARK, [mercator([(-110, 170), (110, 170), (110, 340), (-110, 340)])]))
  for x0, x1 in itertools.pairwise(xs):
    for y0, y1 in itertools.pairwise(ys):
      middle = (y0 + y1) / 2
      for low, high in ((y0 + 9, middle - 2), (middle + 2, y1 - 9)):
        x = x0 + 9
        while x < x1 - 15:
          end = min(x + rng.uniform(12, 30), x1 - 9)
          height = rng.choice([rng.uniform(9, 25), rng.uniform(25, 50), rng.uniform(60, 110)], p=[0.6, 0.32, 0.08])
          features.buildings.append(([mercator([(x, high), (end, high), (end, low), (x, low)])], float(height), 0.0))
          x = end + rng.uniform(0.5, 4)
  return dm.Scene.from_tiles({(0, 0, 0): features})


def main():
  started = time.monotonic()
  scene = city()
  print(f"scene: {len(scene.building_heights)} buildings, {len(scene.segment_starts)} road segments, made in {time.monotonic() - started:.2f} s")
  for (buildings, title), full in itertools.product(((dm.FLAT, "flat buildings (navmapd's)"), (dm.SOLID, "buildings in 3D")), (False, True)):
    width, height = dm.sent_size(full)
    print(f"{title}, {'the whole panel' if full else 'the map area'} ({width} x {height})")
    view = dm.DisplayMap(width, height, buildings)
    view.set_scene(scene)
    for speed in (5.0, 15.0, 28.0):
      times = []
      for i in range(12):
        bearing = 10.0 * i
        scale = dm.zoom_for_speed(speed)
        started = time.monotonic()
        dm.frame_bytes(view.render(LONGITUDE, LATITUDE, bearing, scale))
        times.append(time.monotonic() - started)
      median = float(np.median(times[2:]))
      rate = min(MAX_RATE, DUTY / median)
      print(f"  {speed * 3.6:5.0f} km/h: {median * 1000:6.1f} ms a frame -> {rate:.1f} frames a second (at most {DUTY:.0%} of a core)")


if __name__ == '__main__':
  main()
