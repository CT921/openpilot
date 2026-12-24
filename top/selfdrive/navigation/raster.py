"""TOP: polygon filling with numpy for the navigation display map (display_map.py). The device has neither OpenCV nor
Pillow, and a Python loop per polygon is too slow for thousands of building faces, so every polygon of a batch is
filled at once: the edges cross the pixel rows (even-odd rule, pixel centers), the crossings sorted per polygon and
row give spans, the spans pixels.

Polygons come as edges: start and end points in pixels (x right, y down) and the polygon each edge belongs to. Edges
needn't be in ring order, and a ring may be left open by a horizontal piece (clip_edges cuts every edge at the same
screen row below the frame, so its missing piece is horizontal and crosses no row)."""
import numpy as np


def edges_of_rings(points: np.ndarray, ring_starts: np.ndarray, ring_polygon: np.ndarray):
  """Closed rings given as one point array, where each ring starts and which polygon it is part of, as edges:
  (start indices, end indices, polygon of each edge)."""
  count = len(points)
  starts = np.arange(count)
  if not len(ring_starts):
    return starts, starts.copy(), np.empty(0, dtype=np.int64)
  ring_ends = np.r_[ring_starts[1:], count]
  ring_of = np.repeat(np.arange(len(ring_starts)), ring_ends - ring_starts)
  ends = starts + 1
  last = ring_ends - 1
  ends[last] = ring_starts  # the closing edge back to the ring's first point
  return starts, ends, ring_polygon[ring_of]


def spans(x0, y0, x1, y1, polygon, width: int, height: int, convex: bool = False):
  """The pixel spans filled by polygons given as edges: (polygon, row, first column, column past the last).
  A pixel is filled when its center is inside by the even-odd rule. Convex polygons (quads of road strokes and
  walls) cross each row twice at most: no need to sort the crossings by x."""
  dy = y1 - y0
  keep = (dy != 0) & np.isfinite(x0) & np.isfinite(x1) & np.isfinite(dy)  # an unprojectable point: its edges dropped
  if not keep.all():
    x0, y0, x1, y1, polygon, dy = x0[keep], y0[keep], x1[keep], y1[keep], polygon[keep], dy[keep]
  low, high = np.minimum(y0, y1), np.maximum(y0, y1)
  first = np.clip(np.ceil(low - 0.5), 0, height).astype(np.int64)
  last = np.clip(np.ceil(high - 0.5), 0, height).astype(np.int64)
  rows_per_edge = last - first
  total = int(rows_per_edge.sum())
  empty = np.empty(0, dtype=np.int64)
  if total == 0:
    return empty, empty, empty, empty
  edge = np.repeat(np.arange(len(first)), rows_per_edge)
  offsets = np.cumsum(rows_per_edge) - rows_per_edge
  row = first[edge] + (np.arange(total) - offsets[edge])
  slope = (x1 - x0) / dy
  x = x0[edge] + (row + 0.5 - y0[edge]) * slope[edge]
  key = polygon[edge].astype(np.int64) * height + row
  if convex:
    order = np.argsort(key, kind='stable')
    sorted_key, sorted_x = key[order], x[order]
    if len(sorted_key) % 2 == 0 and np.array_equal(sorted_key[0::2], sorted_key[1::2]):
      left, right = sorted_x[0::2], sorted_x[1::2]
      start = np.clip(np.ceil(np.minimum(left, right) - 0.5), 0, width).astype(np.int64)
      stop = np.clip(np.ceil(np.maximum(left, right) - 0.5), 0, width).astype(np.int64)
      filled = stop > start
      key = sorted_key[0::2][filled]
      return key // height, key % height, start[filled], stop[filled]
    # not convex after all (rounding at a vertex): the general way
  order = np.lexsort((x, key))
  key, x = key[order], x[order]
  # crossings pair up within each (polygon, row): the 1st with the 2nd, the 3rd with the 4th...
  index = np.arange(len(key))
  group_start = np.maximum.accumulate(np.where(np.r_[True, key[1:] != key[:-1]], index, 0))
  opens = np.flatnonzero((((index - group_start) & 1) == 0) & np.r_[key[1:] == key[:-1], False])
  key = key[opens]
  start = np.clip(np.ceil(x[opens] - 0.5), 0, width).astype(np.int64)
  stop = np.clip(np.ceil(x[opens + 1] - 0.5), 0, width).astype(np.int64)
  filled = stop > start
  key = key[filled]
  return key // height, key % height, start[filled], stop[filled]


def span_pixels(polygon, row, start, stop, width: int):
  """Flat pixel indices of spans and the polygon of each pixel."""
  lengths = stop - start
  total = int(lengths.sum())
  if total == 0:
    empty = np.empty(0, dtype=np.int32)
    return empty, empty
  # each span's first pixel, less the pixels before it, then counted up; int32 (a frame has fewer than 2**31 pixels):
  # half the bytes to move per pixel, which is what a comma 3 spends its time on here
  base = (row * width + start - (np.cumsum(lengths) - lengths)).astype(np.int32)
  return np.repeat(base, lengths) + np.arange(total, dtype=np.int32), np.repeat(polygon.astype(np.int32), lengths)


def fill(image: np.ndarray, x0, y0, x1, y1, polygon, colors, convex: bool = False):
  """Fill polygons that don't overlap, or overlap with the same color. image: (height, width) packed RGBA (uint32,
  writing a pixel at a time is much faster than 3 bytes); colors: one, or one per polygon."""
  height, width = image.shape
  pixels, of = span_pixels(*spans(x0, y0, x1, y1, polygon, width, height, convex), width)
  colors = np.asarray(colors, dtype=np.uint32)
  image.reshape(-1)[pixels] = colors if colors.ndim == 0 else colors[of]


def fill_ordered(image: np.ndarray, batches, colors: np.ndarray, order: np.ndarray):
  """Fill overlapping polygons, the one with the highest order on top (the painter's algorithm, all at once).
  batches: (x0, y0, x1, y1, polygon, convex) edge sets, polygon numbers shared by all of them."""
  height, width = image.shape
  parts = [spans(x0, y0, x1, y1, polygon, width, height, convex) for x0, y0, x1, y1, polygon, convex in batches]
  if not parts:
    return
  pixels, of = span_pixels(*(np.concatenate(column) for column in zip(*parts, strict=True)), width)
  if not len(pixels):
    return
  # the polygons' places in the order (int32: fewer bytes to move), the top one per pixel
  places = np.empty(len(order), dtype=np.int32)
  places[np.argsort(order, kind='stable')] = np.arange(len(order), dtype=np.int32)
  rank = places[of]
  top = np.full(height * width, -1, dtype=np.int32)
  np.maximum.at(top, pixels, rank)
  shown = top[pixels] == rank
  image.reshape(-1)[pixels[shown]] = np.asarray(colors, dtype=np.uint32)[of[shown]]


def pack(r: int, g: int, b: int, a: int = 255) -> int:
  """an RGBA color as the uint32 whose bytes in memory are r, g, b, a"""
  return int(r) | int(g) << 8 | int(b) << 16 | int(a) << 24


def pack_array(rgb: np.ndarray) -> np.ndarray:
  rgb = np.asarray(rgb, dtype=np.uint32)
  return rgb[..., 0] | rgb[..., 1] << 8 | rgb[..., 2] << 16 | np.uint32(255 << 24)
