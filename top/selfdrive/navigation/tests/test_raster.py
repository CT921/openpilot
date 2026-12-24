"""TOP: polygon filling for the navigation display map (raster.py)"""
import numpy as np

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.navigation import raster

WIDTH, HEIGHT = 120, 90


def inside_even_odd(rings: list[np.ndarray]) -> np.ndarray:
  """pixel centers inside rings by the even-odd rule, one ray per pixel: the reference"""
  ys, xs = np.mgrid[0:HEIGHT, 0:WIDTH] + 0.5
  inside = np.zeros((HEIGHT, WIDTH), dtype=bool)
  for ring in rings:
    for (ax, ay), (bx, by) in zip(ring, np.roll(ring, -1, axis=0), strict=True):
      if ay == by:
        continue
      crosses = (ys >= min(ay, by)) & (ys < max(ay, by))
      inside ^= crosses & (xs < ax + (ys - ay) * (bx - ax) / (by - ay))
  return inside


def edges(polygons: list[list[np.ndarray]]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
  """edges of polygons (each a list of rings)"""
  points, starts, owner = [], [], []
  count = 0
  for i, rings in enumerate(polygons):
    for ring in rings:
      starts.append(count)
      owner.append(i)
      points.append(ring)
      count += len(ring)
  points = np.concatenate(points)
  s, e, polygon = raster.edges_of_rings(points, np.array(starts), np.array(owner))
  return points[s, 0], points[s, 1], points[e, 0], points[e, 1], polygon


def star(rng, cx, cy, radius) -> np.ndarray:
  count = int(rng.integers(3, 12))
  angles = np.sort(rng.uniform(0, 2 * np.pi, count))
  r = rng.uniform(radius / 4, radius, count)
  return np.column_stack([cx + r * np.cos(angles), cy + r * np.sin(angles)])


class TestRaster(OpenpilotTestCase):
  def test_matches_even_odd(self):
    rng = np.random.default_rng(7)
    for _ in range(20):
      rings = [star(rng, rng.uniform(-10, WIDTH + 10), rng.uniform(-10, HEIGHT + 10), rng.uniform(5, 60))]
      if rng.random() < 0.5:  # with a hole
        rings.append(rings[0].mean(axis=0) + (rings[0] - rings[0].mean(axis=0)) * 0.3)
      image = np.zeros((HEIGHT, WIDTH), dtype=np.uint32)
      raster.fill(image, *edges([rings]), raster.pack(1, 2, 3))
      np.testing.assert_array_equal(image != 0, inside_even_odd(rings))

  def test_convex_same_as_general(self):
    rng = np.random.default_rng(3)
    quads = []
    for _ in range(40):
      center, size, angle = rng.uniform(0, [WIDTH, HEIGHT]), rng.uniform(2, 30, 2), rng.uniform(0, np.pi)
      corners = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)]) * size
      rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
      quads.append([center + corners @ rotation.T])
    general = raster.spans(*edges(quads), WIDTH, HEIGHT)
    convex = raster.spans(*edges(quads), WIDTH, HEIGHT, convex=True)
    def ordered(columns):
      return sorted(zip(*(c.tolist() for c in columns), strict=True))
    assert ordered(general) == ordered(convex) and len(general[0]) > 100
    # a concave polygon by mistake: still right (the general way)
    arrow = [np.array([(10, 10), (60, 40), (10, 70), (30, 40)], dtype=float)]
    image = np.zeros((HEIGHT, WIDTH), dtype=np.uint32)
    raster.fill(image, *edges([arrow]), 5, convex=True)
    np.testing.assert_array_equal(image != 0, inside_even_odd(arrow))

  def test_painter_order(self):
    back = [np.array([(10, 10), (70, 10), (70, 60), (10, 60)], dtype=float)]
    front = [np.array([(40, 30), (100, 30), (100, 80), (40, 80)], dtype=float)]
    image = np.zeros((HEIGHT, WIDTH), dtype=np.uint32)
    x0, y0, x1, y1, polygon = edges([back, front])
    convex = polygon == 0
    # the front polygon given first, in its own batch: the order decides, not the drawing order
    raster.fill_ordered(image, [(x0[~convex], y0[~convex], x1[~convex], y1[~convex], polygon[~convex], False),
                                (x0[convex], y0[convex], x1[convex], y1[convex], polygon[convex], True)],
                        np.array([11, 22], dtype=np.uint32), np.array([5, 9]))
    assert image[50, 50] == 22 and image[20, 20] == 11 and image[70, 90] == 22 and image[5, 5] == 0
    image[:] = 0
    raster.fill_ordered(image, [(x0, y0, x1, y1, polygon, False)], np.array([11, 22], dtype=np.uint32), np.array([9, 5]))
    assert image[50, 50] == 11 and image[70, 90] == 22

  def test_open_rings_cut_below(self):
    # a ring missing a horizontal piece below the frame (clipped there) fills as the closed one
    square = np.array([(20, 20), (80, 20), (80, 200), (20, 200)], dtype=float)
    x0, y0, x1, y1, polygon = edges([[square]])
    bottom = (y0 == 200) & (y1 == 200)
    image = np.zeros((HEIGHT, WIDTH), dtype=np.uint32)
    raster.fill(image, x0[~bottom], y0[~bottom], x1[~bottom], y1[~bottom], polygon[~bottom], 1)
    np.testing.assert_array_equal(image != 0, inside_even_odd([square]))

  def test_nothing_and_offscreen(self):
    image = np.zeros((HEIGHT, WIDTH), dtype=np.uint32)
    empty = np.empty(0)
    raster.fill(image, empty, empty, empty, empty, np.empty(0, dtype=np.int64), 1)
    raster.fill_ordered(image, [(empty, empty, empty, empty, np.empty(0, dtype=np.int64), True)], np.empty(0, dtype=np.uint32),
                        np.empty(0))
    far = [np.array([(500, 500), (600, 500), (600, 600)], dtype=float)]
    nan = [np.array([(np.nan, 10), (50, 20), (40, 60)], dtype=float)]
    raster.fill(image, *edges([far]), 1)
    raster.fill(image, *edges([nan]), 1)  # an unprojectable point: no crash, nothing of it guessed
    assert not image.any()

  def test_pack(self):
    image = np.full((1, 1), raster.pack(10, 20, 30), dtype=np.uint32)
    assert image.view(np.uint8).reshape(-1).tolist() == [10, 20, 30, 255]  # the bytes of an RGBA texture
    assert raster.pack_array(np.array([[10, 20, 30]]))[0] == raster.pack(10, 20, 30)
