// TOP: the loops of the navigation display map (display_map.py), where numpy took a comma 3 110 to 260 ms for a frame in the city.
// Plain arrays in and out, called with ctypes (raster.py, which checks them).
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <new>
#include <vector>

extern "C" {

// display_map.Camera's numbers, as it projects the ground
struct Camera {
  double cx, cy, focal, behind, camera_height, sin_t, cos_t, cut, far;

  bool edge(double r0, double a0, double r1, double a1, double &x0, double &y0, double &x1, double &y1) const {
    if ((a0 < cut && a1 < cut) || (a0 > far && a1 > far)) return false;
    // the pieces cut off would be horizontal in the frame (ground at one distance): filled polygons stay right without them
    const auto cut_at = [](double bound, double &r, double &a, double other_r, double other_a) {
      r += (bound - a) / (other_a - a) * (other_r - r);
      a = bound;
    };
    if (a0 < cut) cut_at(cut, r0, a0, r1, a1);
    if (a1 < cut) cut_at(cut, r1, a1, r0, a0);
    if (a0 > far) cut_at(far, r0, a0, r1, a1);
    if (a1 > far) cut_at(far, r1, a1, r0, a0);
    project(r0, a0, x0, y0);
    project(r1, a1, x1, y1);
    return true;
  }

  // meters to the side of the car the frame shows of the ground that far ahead: more, the farther
  double side(double ahead) const {
    return cx / focal * ((ahead + behind) * sin_t + camera_height * cos_t);
  }

  void project(double right, double ahead, double &x, double &y) const {
    const double forward = ahead + behind, depth = forward * sin_t + camera_height * cos_t;
    x = cx + focal * right / depth;
    y = cy - focal * (forward * cos_t - camera_height * sin_t) / depth;
  }
};

// Web Mercator points (x, y) to meters (right, ahead) of the car: Camera.local
void map_local(const double *points, int64_t count, double origin_x, double origin_y, double meters, double sin_b, double cos_b,
               double *right, double *ahead) {
  for (int64_t i = 0; i < count; i++) {
    double dx = points[2 * i] - origin_x;
    dx -= std::floor(dx + 0.5);  // the short way around the world
    const double east = dx * meters, north = -(points[2 * i + 1] - origin_y) * meters;
    right[i] = east * cos_b - north * sin_b;
    ahead[i] = east * sin_b + north * cos_b;
  }
}

// Edges on the ground, from one point to another, as edges in the frame: what's nearer than camera.cut or farther than camera.far
// cut off, polygon[i] with each that's left. Returns how many are (the arrays out: room for all of them).
int64_t map_edges(const Camera *camera, const double *right, const double *ahead, const int64_t *from, const int64_t *to,
                  const int64_t *polygon, int64_t count, double *x0, double *y0, double *x1, double *y1, int64_t *owner) {
  int64_t kept = 0;
  for (int64_t i = 0; i < count; i++) {
    const int64_t p = from[i], q = to[i];
    if (camera->edge(right[p], ahead[p], right[q], ahead[q], x0[kept], y0[kept], x1[kept], y1[kept])) owner[kept++] = polygon[i];
  }
  return kept;
}

// Segments on the ground as quads (square ends, so they overlap at the joins), width meters wide and at least min_pixels of the
// panel's: their edges as map_edges', four a segment at most, each with its segment's number
int64_t map_strokes(const Camera *camera, double panel_focal, const double *r0, const double *a0, const double *r1, const double *a1,
                    const double *width, const double *min_pixels, int64_t count, double *x0, double *y0, double *x1, double *y1, int64_t *owner) {
  int64_t kept = 0;
  for (int64_t i = 0; i < count; i++) {
    const double dr = r1[i] - r0[i], da = a1[i] - a0[i];
    const double length = std::max(std::sqrt(dr * dr + da * da), 1e-6);
    const double depth = ((a0[i] + a1[i]) / 2 + camera->behind) * camera->sin_t + camera->camera_height * camera->cos_t;
    const double half = std::max(width[i], min_pixels[i] * std::max(depth, 1.0) / panel_focal) / 2;  // a panel pixel: depth / its focal length, in meters
    const double er = dr / length * half, ea = da / length * half;
    const double r[4] = {r0[i] - er - ea, r1[i] + er - ea, r1[i] + er + ea, r0[i] - er + ea};
    const double a[4] = {a0[i] - ea + er, a1[i] + ea + er, a1[i] + ea - er, a0[i] - ea - er};
    for (int side = 0; side < 4; side++) {
      const int next = (side + 1) % 4;
      if (camera->edge(r[side], a[side], r[next], a[next], x0[kept], y0[kept], x1[kept], y1[kept])) owner[kept++] = i;
    }
  }
  return kept;
}

// The segments of lines that can be in view, each from the point starts[i] to the next. reach: meters ahead, per line; margin: the
// farthest (meters) they're drawn beside their points. Out: their numbers. Returns how many.
int64_t map_segments(const Camera *camera, double margin, const double *right, const double *ahead, const int64_t *starts, const int64_t *line, const double *reach,
                     int64_t count, int64_t *visible) {
  int64_t kept = 0;
  for (int64_t i = 0; i < count; i++) {
    const double r0 = right[starts[i]], r1 = right[starts[i] + 1], a0 = ahead[starts[i]], a1 = ahead[starts[i] + 1];
    const double farthest = std::max(a0, a1), nearest = std::min(a0, a1);
    if (farthest < camera->cut || nearest > reach[line[i]]) continue;
    // one from far left to far right (a long straight road across the view) passes in front of the car
    if (r0 * r1 <= 0 || std::min(std::abs(r0), std::abs(r1)) <= camera->side(farthest) + margin) visible[kept++] = i;
  }
  return kept;
}

// Polygons given as edges, those of one following each other, filled by the even-odd rule at the pixels' centers: one after another,
// or the lowest rank first. colors: one for all, or one per polygon's number, as rank. False out of memory: an exception mustn't
// leave for ctypes.
bool map_fill(uint32_t *image, int32_t width, int32_t height, const double *x0, const double *y0, const double *x1, const double *y1,
              const int64_t *polygon, int64_t edges, const uint32_t *colors, int32_t one_color, const int64_t *rank) try {
  struct Run { int64_t first, last, rank; };
  std::vector<Run> runs;
  for (int64_t i = 0; i < edges;) {
    int64_t j = i + 1;
    while (j < edges && polygon[j] == polygon[i]) j++;
    runs.push_back({i, j, rank != nullptr ? rank[polygon[i]] : 0});
    i = j;
  }
  if (rank != nullptr) {
    std::stable_sort(runs.begin(), runs.end(), [](const Run &a, const Run &b) { return a.rank < b.rank; });
  }

  struct Edge { int64_t i; int32_t first, last; };  // the rows it crosses: first .. last - 1
  std::vector<Edge> crossed;
  std::vector<int32_t> starts;  // of each row's crossings
  std::vector<double> crossings;
  for (const Run &run : runs) {
    int32_t top = height, bottom = 0;
    double left = INFINITY, right = -INFINITY;
    crossed.clear();
    for (int64_t i = run.first; i < run.last; i++) {
      const double dy = y1[i] - y0[i];
      if (dy == 0 || !std::isfinite(dy) || !std::isfinite(x0[i]) || !std::isfinite(x1[i])) continue;  // nor one to where nothing can be seen
      const int32_t first = (int32_t)std::clamp(std::ceil(std::min(y0[i], y1[i]) - 0.5), 0.0, (double)height);
      const int32_t last = (int32_t)std::clamp(std::ceil(std::max(y0[i], y1[i]) - 0.5), 0.0, (double)height);
      if (first >= last || !std::isfinite((x1[i] - x0[i]) / dy)) continue;  // crossings that are NaN can't be sorted, nor be a pixel
      crossed.push_back({i, first, last});
      top = std::min(top, first);
      bottom = std::max(bottom, last);
      left = std::min({left, x0[i], x1[i]});
      right = std::max({right, x0[i], x1[i]});
    }
    if (crossed.empty() || right <= 0 || left >= width) continue;  // most of a city's are beside the view
    const int32_t count = bottom - top;
    starts.assign(count + 2, 0);
    for (const Edge &edge : crossed) {
      for (int32_t row = edge.first; row < edge.last; row++) starts[row - top + 2]++;
    }
    for (int32_t row = 0; row < count; row++) starts[row + 2] += starts[row + 1];
    crossings.resize(starts[count + 1]);
    for (const auto &[i, first, last] : crossed) {
      const double slope = (x1[i] - x0[i]) / (y1[i] - y0[i]);
      for (int32_t row = first; row < last; row++) crossings[starts[row - top + 1]++] = x0[i] + (row + 0.5 - y0[i]) * slope;
    }
    const uint32_t color = colors[one_color ? 0 : polygon[run.first]];
    for (int32_t row = 0; row < count; row++) {
      double *a = crossings.data() + starts[row], *b = crossings.data() + starts[row + 1];
      if (b - a == 2) {
        if (a[0] > a[1]) std::swap(a[0], a[1]);
      } else {
        std::sort(a, b);
      }
      uint32_t *pixels = image + (int64_t)(row + top) * width;
      for (; a + 1 < b; a += 2) {
        const int32_t from = (int32_t)std::clamp(std::ceil(a[0] - 0.5), 0.0, (double)width);
        const int32_t to = (int32_t)std::clamp(std::ceil(a[1] - 0.5), 0.0, (double)width);
        if (from < to) std::fill(pixels + from, pixels + to, color);
      }
    }
  }
  return true;
} catch (const std::bad_alloc &) {
  return false;
}

}
