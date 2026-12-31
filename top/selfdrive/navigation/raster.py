"""TOP: polygon filling for the navigation display map (display_map.py). The device has neither OpenCV nor Pillow: the
loops are in map_raster.cc (numpy's took 110 to 260 ms a frame on a comma 3 in the city). The pixel rows cross a
polygon's edges (even-odd rule, pixel centers), and what's between the crossings, two by two, is filled.

Polygons come as edges: start and end points in pixels (x right, y down) and the polygon each edge belongs to, a
polygon's edges following each other. They needn't be in ring order, and a ring may be left open by a horizontal piece
(clip_ahead cuts every edge at the same screen row below the frame, so its missing piece is horizontal and crosses no
row)."""
import ctypes
import sys
from functools import cache
from pathlib import Path

import numpy as np

_array, _int, _int64, _double = ctypes.c_void_p, ctypes.c_int32, ctypes.c_int64, ctypes.c_double


@cache
def _lib() -> ctypes.CDLL:
  """map_raster.cc and map_text.cc, opened when something is drawn: the UI only takes the panel's sizes from here (display_map)"""
  lib = ctypes.CDLL(str(Path(__file__).with_name(f"libmap_raster{'.dylib' if sys.platform == 'darwin' else '.so'}")))
  lib.map_local.argtypes = [_array, _int64] + [_double] * 5 + [_array] * 2
  lib.map_edges.argtypes = [_array] * 6 + [_int64] + [_array] * 5
  lib.map_strokes.argtypes = [_array, _double] + [_array] * 6 + [_int64] + [_array] * 5
  lib.map_segments.argtypes = [_array, _double] + [_array] * 5 + [_int64, _array]
  lib.map_fill.argtypes = [_array, _int, _int] + [_array] * 5 + [_int64, _array, _int, _array]
  # map_text.cc
  lib.map_text_width.argtypes = [_array, _double, _array, _int]
  lib.map_text.argtypes = [_array, _double, _array, _int, _double, _int, _array, _int, _int]
  lib.map_lay.argtypes = [_array, _int, _int, _array, _int, _int, _int, _int]
  lib.map_haze.argtypes = [_array, _int, _int, ctypes.c_uint32, _int, _int]
  lib.map_text_width.restype, lib.map_text.restype = _double, _int
  lib.map_local.restype = lib.map_lay.restype = lib.map_haze.restype = None
  lib.map_fill.restype = ctypes.c_bool
  lib.map_edges.restype = lib.map_strokes.restype = lib.map_segments.restype = _int64
  return lib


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


def _doubles(*arrays):
  return [np.ascontiguousarray(a, dtype=np.float64) for a in arrays]


def _integers(*arrays):
  return [np.ascontiguousarray(a, dtype=np.int64) for a in arrays]


def _at(array: np.ndarray) -> int:
  return array.ctypes.data


def _fill(image: np.ndarray, x0, y0, x1, y1, polygon, colors, rank: np.ndarray | None):
  points = _doubles(x0, y0, x1, y1)
  polygon, colors = np.ascontiguousarray(polygon, dtype=np.int64), np.ascontiguousarray(colors, dtype=np.uint32)
  count = len(polygon)
  one_color = colors.size == 1 and rank is None
  if not count:
    return
  assert all(len(p) == count for p in points)
  assert one_color or (polygon.min() >= 0 and polygon.max() < min(colors.size, colors.size if rank is None else rank.size))
  if not _lib().map_fill(*_drawn_on(image), *(_at(p) for p in points), _at(polygon), count, _at(colors), one_color,
                         None if rank is None else _at(rank)):
    raise MemoryError


def fill(image: np.ndarray, x0, y0, x1, y1, polygon, colors):
  """Fill polygons that don't overlap, or overlap with the same color. image: (height, width) packed RGBA (uint32);
  colors: one, or one per polygon."""
  _fill(image, x0, y0, x1, y1, polygon, colors, None)


def fill_ordered(image: np.ndarray, batches, colors: np.ndarray, order: np.ndarray):
  """Fill overlapping polygons, the one with the highest order on top (the painter's algorithm).
  batches: (x0, y0, x1, y1, polygon) edge sets, polygon numbers shared by all of them."""
  if batches:
    _fill(image, *(np.concatenate(column) for column in zip(*batches, strict=True)), colors, np.ascontiguousarray(order, dtype=np.int64))


def local(points: np.ndarray, origin: np.ndarray, meters: float, sin_b: float, cos_b: float) -> tuple[np.ndarray, np.ndarray]:
  """Web Mercator points to meters to the right and ahead of the origin, along a heading; meters: per unit there"""
  points, = _doubles(points)
  assert points.ndim == 2 and points.shape[1] == 2
  right, ahead = np.empty(len(points)), np.empty(len(points))
  _lib().map_local(_at(points), len(points), origin[0], origin[1], meters, sin_b, cos_b, _at(right), _at(ahead))
  return right, ahead


def edges(camera: ctypes.Array, right: np.ndarray, ahead: np.ndarray, starts: np.ndarray, ends: np.ndarray, polygon: np.ndarray):
  """Edges between points on the ground (their numbers: starts, ends) in the frame's pixels, what's nearer or farther than
  the view cut off: (x0, y0, x1, y1, polygon) of what's left. camera: display_map.Camera.numbers"""
  right, ahead = _doubles(right, ahead)
  starts, ends, polygon = _integers(starts, ends, polygon)
  count = len(starts)
  assert len(ends) == len(polygon) == count and len(right) == len(ahead)
  assert not count or (min(starts.min(), ends.min()) >= 0 and max(starts.max(), ends.max()) < len(right))
  out, owner = np.empty((4, count)), np.empty(count, dtype=np.int64)
  kept = _lib().map_edges(camera, _at(right), _at(ahead), _at(starts), _at(ends), _at(polygon), count, *(_at(o) for o in out), _at(owner))
  return *out[:, :kept], owner[:kept]


def strokes(camera: ctypes.Array, panel_focal: float, r0, a0, r1, a1, width, min_pixels):
  """Segments on the ground (meters) as quads: their edges in the frame's pixels as edges gives them, polygon: the
  segment's number. width: meters, min_pixels: the narrowest they're drawn, in the panel's pixels"""
  count = len(r0)
  points = _doubles(r0, a0, r1, a1, np.broadcast_to(width, count), np.broadcast_to(min_pixels, count))
  assert all(len(p) == count for p in points)
  out, owner = np.empty((4, 4 * count)), np.empty(4 * count, dtype=np.int64)
  kept = _lib().map_strokes(camera, panel_focal, *(_at(p) for p in points), count, *(_at(o) for o in out), _at(owner))
  return *out[:, :kept], owner[:kept]


def segments_in_view(camera: ctypes.Array, margin: float, right: np.ndarray, ahead: np.ndarray, starts: np.ndarray, line: np.ndarray,
                     reach: np.ndarray) -> np.ndarray:
  """The numbers of the segments, each from the point starts[i] to the next and of the line line[i], that can be in view:
  none of all behind it or beside it (they're drawn at most margin meters beside their points), nor farther ahead than the
  line's reach"""
  right, ahead, reach = _doubles(right, ahead, reach)
  starts, line = _integers(starts, line)
  count = len(starts)
  assert len(line) == count and len(right) == len(ahead)
  assert not count or (min(starts.min(), line.min()) >= 0 and starts.max() < len(right) - 1 and line.max() < len(reach))
  visible = np.empty(count, dtype=np.int64)
  return visible[:_lib().map_segments(camera, margin, _at(right), _at(ahead), _at(starts), _at(line), _at(reach), count, _at(visible))]


def _codepoints(text: str) -> np.ndarray:
  return np.array([ord(c) for c in text], dtype=np.int32)


def text_width(font: bytes, size: float, text: str) -> float:
  """how wide a text is in pixels, size: its height; less than 0 if the file isn't a font"""
  letters = _codepoints(text)
  return _lib().map_text_width(font, size, _at(letters), len(letters))


def text_ink(font: bytes, size: float, text: str, margin: int, width: int, height: int) -> np.ndarray:
  """a text (height, width) as its ink, 0 to 255, its top left corner this many pixels in"""
  letters, ink = _codepoints(text), np.zeros((height, width), dtype=np.uint8)
  drawn = _lib().map_text(font, size, _at(letters), len(letters), margin, margin, _at(ink), width, height)
  if drawn < 0:
    raise MemoryError
  if not drawn:
    raise ValueError("not a font")
  return ink


def _drawn_on(image: np.ndarray) -> tuple[int, int, int]:
  assert image.dtype == np.uint32 and image.flags.c_contiguous and image.flags.writeable
  height, width = image.shape
  return _at(image), width, height


def lay(image: np.ndarray, picture: np.ndarray, x: int, y: int):
  """a picture (packed RGBA, its colors times its alpha) over the image, its top left corner at (x, y)"""
  picture = np.ascontiguousarray(picture, dtype=np.uint32)
  rows, columns = picture.shape
  _lib().map_lay(*_drawn_on(image), _at(picture), columns, rows, x, y)


def haze(image: np.ndarray, color: int, thick: int, clear: int):
  """a packed color over the image's rows above `thick`, less and less of it down to `clear`"""
  _lib().map_haze(*_drawn_on(image), color, thick, clear)


def pack(r: int, g: int, b: int, a: int = 255) -> int:
  """an RGBA color as the uint32 whose bytes in memory are r, g, b, a"""
  return int(r) | int(g) << 8 | int(b) << 16 | int(a) << 24


def pack_array(rgb: np.ndarray) -> np.ndarray:
  rgb = np.asarray(rgb, dtype=np.uint32)
  return rgb[..., 0] | rgb[..., 1] << 8 | rgb[..., 2] << 16 | np.uint32(255 << 24)
