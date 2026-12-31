"""TOP: the navigation panel's map in Google Maps' style (display_map.py)"""
import itertools
import math
from contextlib import contextmanager
from unittest import mock

import numpy as np

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.navigation import display_map as dm
from openpilot.top.selfdrive.navigation import raster
from openpilot.top.selfdrive.navigation.benchmark_display_map import city
from openpilot.top.selfdrive.navigation.lettering import TEXT_COLOR

LON, LAT = 121.5170, 25.0478
METERS = dm.EARTH_CIRCUMFERENCE * math.cos(math.radians(LAT))
ORIGIN = np.array([(LON + 180) / 360, (1 - math.asinh(math.tan(math.radians(LAT))) / math.pi) / 2])


def mercator(points) -> np.ndarray:
  """meters east / north of the origin to Web Mercator: the fractions of the one z0 tile the tests use"""
  points = np.asarray(points, dtype=np.float64)
  return ORIGIN + np.column_stack([points[:, 0] / METERS, -points[:, 1] / METERS])


def lon_lat(points) -> np.ndarray:
  m = mercator(points)
  return np.column_stack([m[:, 0] * 360 - 180, np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * m[:, 1]))))])


@contextmanager
def bare(view):
  """without the haze and the names on it: the map's own colors"""
  with mock.patch.object(raster, 'haze'), mock.patch.object(view, 'lettering'):
    yield


def box(x0, y0, x1, y1) -> np.ndarray:
  return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)


def scene(areas=(), lines=(), buildings=()) -> dm.Scene:
  features = dm.TileFeatures()
  features.areas = [(kind, [mercator(r) for r in rings]) for kind, rings in areas]
  features.lines = [(style, mercator(points), level, name) for style, points, level, name in lines]
  features.buildings = [([mercator(r) for r in rings], height, base) for rings, height, base in buildings]
  return dm.Scene.from_tiles({(0, 0, 0): features})


def rgb(frame: dm.Frame, x: float, y: float) -> tuple[int, ...]:
  assert 0 <= round(x) < dm.WIDTH and 0 <= round(y) < dm.HEIGHT, (x, y)
  return tuple(int(v) for v in frame.rgba[int(round(y)), int(round(x)), :3])


def pixel(camera: dm.Camera, right: float, ahead: float, up: float = 0.0) -> tuple[float, float]:
  x, y, _ = camera.project(np.array([right]), np.array([ahead]), np.array([up]))
  return float(x[0]), float(y[0])


SCALE = 0.4  # meters per pixel at the car


class TestDisplayMap(OpenpilotTestCase):
  def test_camera(self):
    camera = dm.Camera(LON, LAT, 0.0, SCALE)
    assert camera.width == dm.WIDTH and camera.scale == 1.0  # a pixel of the panel each
    assert np.allclose(pixel(camera, 0, 0), (dm.WIDTH / 2, dm.CAR_ROW * dm.HEIGHT))
    x1, _ = pixel(camera, 1.0, 0)
    assert abs((x1 - dm.WIDTH / 2) / camera.scale * SCALE - 1.0) < 0.02  # meters per panel pixel at the car
    small = dm.Camera(LON, LAT, 0.0, SCALE, dm.WIDTH // 2, dm.HEIGHT // 2)  # the same view, drawn at half the size
    assert small.scale == 0.5 and np.allclose(np.array(pixel(small, 30, 80, 10)) * 2, pixel(camera, 30, 80, 10))
    assert abs(small.far - camera.far) < 1e-6 and abs(small.cut - camera.cut) < 1e-6
    # as far to the side as the frame shows, near and far
    for ahead in (camera.cut, 0.0, 300.0):
      assert abs(pixel(camera, camera.side(ahead), ahead)[0] - dm.WIDTH) < 1e-6
    for ahead in (0.0, 50.0, 300.0):
      assert abs(camera.ground_ahead(camera.ground_row(np.array([ahead]))[0]) - ahead) < 1e-6
    assert abs(camera.ground_row(np.array([camera.cut]))[0] - (dm.HEIGHT + dm.CUT_MARGIN * camera.scale)) < 1e-6  # below the frame
    assert camera.cut < 0 < camera.fog_start < camera.far <= dm.FAR  # cut behind the car, the haze ahead
    assert camera.building_range <= dm.BUILDING_RANGE and camera.fog_start < camera.far
    # bearing: heading east, a point 100 m east is straight ahead
    east = dm.Camera(LON, LAT, 90.0, SCALE)
    right, ahead = east.local(mercator([(0, 0), (100, 0)]))
    assert np.allclose(right, 0, atol=1e-6) and np.allclose(ahead, [0, 100], atol=1e-6)
    assert np.allclose(east.mercator(right, ahead), mercator([(0, 0), (100, 0)]))
    # the zoom follows the speed, closer in town
    speeds = np.arange(0, 40.0, 2.0)
    zooms = [dm.zoom_for_speed(s) for s in speeds]
    assert zooms == sorted(zooms) and zooms[0] == dm.ZOOM_SCALES[0] and zooms[-1] == dm.ZOOM_SCALES[-1]
    faster = dm.Camera(LON, LAT, 0.0, dm.ZOOM_SCALES[-1])
    assert faster.far > camera.far and faster.camera_height > camera.camera_height

  def test_tiles(self):
    camera = dm.Camera(LON, LAT, 0.0, SCALE)
    tiles = camera.tiles(15)
    car = (15, int(ORIGIN[0] * (1 << 15)), int(ORIGIN[1] * (1 << 15)))
    ahead = mercator([(0, camera.far - 10)])[0] * (1 << 15)
    assert tiles[0] == car and (15, int(ahead[0]), int(ahead[1])) in tiles and len(tiles) <= 12
    assert len(set(tiles)) == len(tiles)

  def test_clip_ahead(self):
    r0, a0 = np.array([0.0, 0.0, 0.0, 5.0]), np.array([-50.0, -50.0, 10.0, 10.0])
    r1, a1 = np.array([10.0, 0.0, 0.0, 5.0]), np.array([50.0, -20.0, 2000.0, 20.0])
    cr0, ca0, cr1, ca1, kept = dm.clip_ahead(r0, a0, r1, a1, -10.0, 1000.0)
    assert kept.tolist() == [True, False, True, True]  # the one all behind dropped
    assert np.allclose([cr0[0], ca0[0]], [4.0, -10.0]) and np.allclose([cr1[0], ca1[0]], [10.0, 50.0])
    assert np.allclose(ca1[1], 1000.0) and np.allclose([cr0[2], cr1[2]], [5.0, 5.0])

  def test_render(self):
    road = (dm.PRIMARY, np.array([(0, -200.0), (0, 600.0)]), 0, '中山北路')
    cross = (dm.STREET, np.array([(-300.0, 120.0), (300.0, 120.0)]), 0, '南京西路')
    park = (dm.PARK, [box(-90, 30, -30, 100)])
    water = (dm.WATER, [box(-135, -3000, -100, 600)])  # reaching behind the camera: cut at the bottom
    tower = ([box(30, 60, 50, 80)], 30.0, 0.0)
    on_route = ([box(-15, 200, 15, 220)], 40.0, 0.0)  # a building the route passes behind
    view = dm.DisplayMap(buildings=dm.SOLID)
    view.set_scene(scene([park, water], [road, cross], [tower, on_route]))
    route = lon_lat([(0, 0), (0, 260.0)])
    destination = tuple(lon_lat([(0, 260.0)])[0])
    with bare(view):
      frame = view.render(LON, LAT, 0.0, SCALE, route, destination)
    camera = dm.Camera(LON, LAT, 0.0, SCALE)
    assert frame.image.shape == (dm.HEIGHT, dm.WIDTH) and frame.rgba.shape == (dm.HEIGHT, dm.WIDTH, 4)
    assert rgb(frame, *pixel(camera, 0, 20)) == tuple(dm.ROUTE)  # the route ahead of the car
    assert rgb(frame, *pixel(camera, 0, 210)) == tuple(dm.ROUTE)  # over the building it passes behind
    assert rgb(frame, *pixel(camera, -70, 120)) == dm.LINE_STYLES[dm.STREET].fill  # the street
    assert rgb(frame, *pixel(camera, -60, 65)) == tuple(dm.AREA_COLORS[dm.PARK])
    assert rgb(frame, *pixel(camera, -118, 60)) == tuple(dm.AREA_COLORS[dm.WATER])
    assert rgb(frame, *pixel(camera, 40, 70, 30)) == tuple(dm.ROOF)  # the tower's roof
    wall = rgb(frame, *pixel(camera, 40, 60, 12))  # its south wall faces the camera
    assert wall not in (tuple(dm.ROOF), tuple(dm.LAND)) and all(d <= v <= li for d, v, li in zip(dm.WALL_DARK, wall, dm.WALL_LIT, strict=True))
    assert rgb(frame, *pixel(camera, 80, 20)) == tuple(dm.LAND) and rgb(frame, *pixel(camera, -60, -20)) == tuple(dm.LAND)
    assert rgb(frame, dm.WIDTH / 2, dm.CAR_ROW * dm.HEIGHT) == tuple(dm.CAR)  # the car's arrow
    pin_x, pin_y = pixel(camera, 0, 260)
    assert rgb(frame, pin_x, pin_y - (34 + 9) * camera.scale) == tuple(dm.PIN)
    # far ahead the haze: thick above its first row, gone below its second (panel rows)
    assert frame.haze is not None
    thick, clear = frame.haze
    assert dm.FAR_ROW * dm.HEIGHT - 1 <= thick < clear < dm.CAR_ROW * dm.HEIGHT
    assert abs(thick - camera.ground_row(np.array([camera.far]))[0] / camera.scale) < 1e-6
    # the road names off the route: the road it takes (中山北路) is named above the map
    labels = {text: (x, y) for x, y, text in frame.labels}
    assert set(labels) == {'南京西路'}, frame.labels
    assert all(0 < x < dm.WIDTH and 0 < y < dm.HEIGHT for x, y in labels.values())  # in the panel's pixels
    x, y = labels['南京西路']
    assert abs(y - pixel(camera, 0, 120)[1] / camera.scale) < 2  # on the street
    half = sum(dm.LABEL_CHAR[0] for _ in '南京西路') / 2 + 12
    route_x = pixel(camera, 0, 120)[0] / camera.scale
    assert x + half < route_x or x - half > route_x  # beside the route, not on it
    no_route = view.render(LON, LAT, 0.0, SCALE)
    # without a route it's labeled (南京西路's label, as big, doesn't fit beside it at the crossing: they'd overlap)
    assert '中山北路' in {text for _, _, text in no_route.labels}

  def test_footprints(self):
    # the default: buildings flat on the ground, under the roads, cut at the bottom of the frame as areas
    street = (dm.STREET, np.array([(-300.0, 100.0), (300.0, 100.0)]), 0, '')
    over_street = ([box(-90, 95, -60, 108)], 30.0, 0.0)  # mapped across the street (a building over an arcade)
    tower = ([box(30, 60, 50, 80)], 30.0, 0.0)
    courtyard = ([box(-50, 140, -10, 180), box(-38, 152, -22, 168)[::-1]], 9.0, 0.0)
    behind = ([box(40, -2000, 90, 40)], 12.0, 0.0)  # reaching behind the camera
    view = dm.DisplayMap()
    assert view.buildings == dm.FLAT
    view.set_scene(scene(lines=[street], buildings=[over_street, tower, courtyard, behind]))
    frame = view.render(LON, LAT, 0.0, SCALE)
    camera = dm.Camera(LON, LAT, 0.0, SCALE)
    footprint = tuple(dm.FOOTPRINT)
    assert rgb(frame, *pixel(camera, 40, 70)) == footprint
    assert rgb(frame, *pixel(camera, 40, 59)) == tuple(dm.LAND)  # flat: nothing stands up in front of it
    assert rgb(frame, *pixel(camera, -75, 100)) == dm.LINE_STYLES[dm.STREET].fill  # the street over it
    assert rgb(frame, *pixel(camera, -75, 106)) == footprint
    assert rgb(frame, *pixel(camera, -30, 160)) == tuple(dm.LAND) and rgb(frame, *pixel(camera, -44, 160)) == footprint  # the yard
    assert rgb(frame, *pixel(camera, 65, -20)) == footprint and rgb(frame, *pixel(camera, 30, -20)) == tuple(dm.LAND)
    for mode, roof_color in ((dm.SOLID, tuple(dm.ROOF)), (dm.NO_BUILDINGS, tuple(dm.LAND))):
      other = dm.DisplayMap(buildings=mode)
      other.set_scene(scene(buildings=[tower]))
      assert rgb(other.render(LON, LAT, 0.0, SCALE), *pixel(camera, 40, 70, 30 if mode == dm.SOLID else 0)) == roof_color, mode

  def test_long_road_across(self):
    # a straight road with its ends far off both sides of the view: drawn and labeled all the same
    across = (dm.STREET, np.array([(-3000.0, 60.0), (3000.0, 60.0)]), 0, '忠孝西路')
    view = dm.DisplayMap()
    view.set_scene(scene(lines=[across]))
    frame = view.render(LON, LAT, 0.0, SCALE)
    camera = dm.Camera(LON, LAT, 0.0, SCALE)
    assert rgb(frame, *pixel(camera, -40, 60)) == dm.LINE_STYLES[dm.STREET].fill
    assert [text for _, _, text in frame.labels] == ['忠孝西路']

  def test_labels_apart(self):
    streets = [(dm.STREET, np.array([(x, -200.0), (x, 600.0)]), 0, f'路{i}') for i, x in enumerate(range(-200, 201, 25))]
    view = dm.DisplayMap()
    view.set_scene(scene(lines=streets + [(dm.SERVICE, np.array([(5, -100.0), (5, 300.0)]), 0, '小巷')]))
    labels = view.render(LON, LAT, 0.0, SCALE).labels
    assert 0 < len(labels) <= dm.LABEL_LIMIT and '小巷' not in [t for _, _, t in labels]  # alleys aren't labeled
    boxes = []
    for x, y, text in labels:
      half = sum(dm.LABEL_CHAR[0] if ord(c) > 0x2e7f else dm.LABEL_CHAR[1] for c in text) / 2 + 12
      boxes.append((x - half, y - dm.LABEL_HEIGHT / 2, x + half, y + dm.LABEL_HEIGHT / 2))
    for i, a in enumerate(boxes):
      for b in boxes[i + 1:]:
        assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3])

  def test_tunnels_and_bridges(self):
    view = dm.DisplayMap()
    road = (dm.STREET, np.array([(-300.0, 100.0), (300.0, 100.0)]), 0, '')
    bridge = (dm.MOTORWAY, np.array([(0, -200.0), (0, 600.0)]), 1, '國道一號')
    tunnel = (dm.MOTORWAY, np.array([(60, -200.0), (60, 600.0)]), -1, '')
    view.set_scene(scene(lines=[bridge, road, tunnel]))
    camera = dm.Camera(LON, LAT, 0.0, SCALE)
    with bare(view):
      frame = view.render(LON, LAT, 0.0, SCALE)
    assert rgb(frame, *pixel(camera, 0, 100)) == dm.LINE_STYLES[dm.MOTORWAY].fill  # the bridge over the street
    assert rgb(frame, *pixel(camera, 60, 100)) == dm.LINE_STYLES[dm.STREET].fill  # the street over the tunnel
    assert rgb(frame, *pixel(camera, 60, 50)) == (232, 234, 238)  # the tunnel: pale

  def test_winding_and_holes(self):
    # a building given either way round looks the same; a courtyard (hole) shows the ground
    ring = box(-20, 60, 20, 100)
    court = box(-8, 72, 8, 88)
    frames = []
    for rings in ([ring, court[::-1]], [ring[::-1], court]):
      view = dm.DisplayMap(buildings=dm.SOLID)
      view.set_scene(scene(buildings=[(rings, 6.0, 0.0)]))
      frames.append(view.render(LON, LAT, 0.0, SCALE).image)
    np.testing.assert_array_equal(frames[0], frames[1])
    camera = dm.Camera(LON, LAT, 0.0, SCALE)
    image = dm.Frame(frames[0], []).rgba
    x, y = pixel(camera, 0, 84, 0)
    assert tuple(image[int(y), int(x), :3]) == tuple(dm.LAND)

  def test_scene_merge(self):
    a, b = dm.TileFeatures(), dm.TileFeatures()
    a.lines = [(dm.STREET, np.array([(0.1, 0.5), (0.9, 0.5), (0.95, 0.6)]), 0, 'A路')]
    b.lines = [(dm.PRIMARY, np.array([(0.1, 0.5), (0.9, 0.5)]), 1, 'A路'), (dm.SERVICE, np.array([(0.2, 0.2), (0.3, 0.3)]), 0, '')]
    a.buildings = [([box(0.1, 0.1, 0.2, 0.2)], 12.0, 2.0)]
    b.buildings = [([box(0.5, 0.5, 0.6, 0.7)], 0.0, 0.0), ([box(0.3, 0.3, 0.4, 0.4)], 500.0, 0.0)]
    b.areas = [(dm.WATER, [box(0.0, 0.0, 1.0, 0.1)])]
    merged = dm.Scene.from_tiles({(15, 10, 20): a, (15, 11, 20): b, (15, 12, 20): None})
    assert merged.names == ['A路'] and merged.line_names.tolist() == [0, 0, -1]  # one road, one name
    assert merged.line_styles.tolist() == [dm.STREET, dm.PRIMARY, dm.SERVICE] and merged.line_levels.tolist() == [0, 1, 0]
    starts = merged.segment_starts
    assert len(starts) == 4 and merged.segment_line.tolist() == [0, 0, 1, 2]
    second = (np.array([[11 + 0.1, 20.5], [11 + 0.9, 20.5]])) / (1 << 15)
    assert np.allclose(merged.line_points[starts[2]], second[0]) and np.allclose(merged.line_points[starts[2] + 1], second[1])
    assert merged.building_heights.tolist() == [12.0, dm.DEFAULT_HEIGHT, dm.MAX_HEIGHT]  # none given: a default; capped
    assert merged.building_bases.tolist() == [2.0, 0.0, 0.0]
    s, _, owner = merged.building_edges
    assert len(s) == 12 and owner.tolist() == [0] * 4 + [1] * 4 + [2] * 4
    assert np.allclose(merged.building_centers[1], (np.array([11.55, 20.6])) / (1 << 15))
    assert merged.area_kinds.tolist() == [dm.WATER] and not merged.empty
    assert np.allclose(merged.building_first, [0, 4, 8])
    assert dm.Scene([]).empty
    # rings closed with a repeated point, too short to be rings, buildings with none: tidied, the others' indices kept
    odd = dm.TileFeatures()
    ell = np.array([(0, 0), (0.3, 0), (0.3, 0.1), (0.1, 0.1), (0.1, 0.3), (0, 0.3)])
    odd.buildings = [([np.vstack([box(0.1, 0.1, 0.2, 0.2), [(0.1, 0.1)]])], 5.0, 0.0), ([ell[:2]], 9.0, 0.0), ([], 9.0, 0.0),
                     ([ell[::-1]], 7.0, 0.0)]
    part = dm.TilePart(15, 0, 0, odd)
    assert part.building_heights.tolist() == [5.0, 7.0] and part.building_starts.tolist() == [0, 4] and len(part.building_points) == 10
    tidy = dm.Scene([part])
    meters = dm.EARTH_CIRCUMFERENCE * np.cos(np.arctan(np.sinh(np.pi * (1 - 2 * tidy.building_centers[:, 1])))) / (1 << 15)
    assert np.allclose(tidy.building_area, [0.01, 0.05] * meters ** 2)

  def test_ground_as_projected(self):
    # map_raster.cc's edges and quads on the ground: as Camera.project and clip_ahead, which the labels go by
    rng = np.random.default_rng(5)
    camera = dm.Camera(LON, LAT, 0.0, SCALE)
    count = 500
    r, a = rng.uniform(-900, 900, count), rng.uniform(-400, 2500, count)
    starts, ends, polygon = rng.integers(0, count, 2000), rng.integers(0, count, 2000), np.sort(rng.integers(0, 300, 2000))
    def expected(r0, a0, r1, a1):
      r0, a0, r1, a1, kept = dm.clip_ahead(r0, a0, r1, a1, camera.cut, camera.far)
      return *camera.project(r0, a0)[:2], *camera.project(r1, a1)[:2], kept
    *points, kept = expected(r[starts], a[starts], r[ends], a[ends])
    *drawn, owner = raster.edges(camera.numbers, r, a, starts, ends, polygon)
    assert 100 < kept.sum() < 1950 and owner.tolist() == polygon[kept].tolist()
    np.testing.assert_allclose(np.array(drawn), np.array(points), rtol=1e-9, atol=1e-6)
    # quads: width meters wide, at least min_pixels of the panel's, square ends
    width, pixels = rng.uniform(1, 20, count - 1), rng.uniform(1, 9, count - 1)
    r0, a0, r1, a1 = r[:-1], a[:-1], r[1:], a[1:]
    along = np.stack([r1 - r0, a1 - a0]) / np.hypot(r1 - r0, a1 - a0)
    across = np.stack([-along[1], along[0]])
    depth = camera.project((r0 + r1) / 2, (a0 + a1) / 2)[2]
    half = np.maximum(width, pixels * np.maximum(depth, 1.0) / dm.FOCAL) / 2
    assert 0 < (half > width / 2).sum() < count - 1  # both decide
    corners = [np.stack([r0, a0]) + (across - along) * half, np.stack([r1, a1]) + (across + along) * half,
               np.stack([r1, a1]) + (along - across) * half, np.stack([r0, a0]) - (across + along) * half]
    sides = np.stack([np.concatenate([corners[i], corners[(i + 1) % 4]]) for i in range(4)], axis=2).reshape(4, -1)  # segment by segment
    *points, kept = expected(*sides)
    *drawn, owner = raster.strokes(camera.numbers, dm.FOCAL, r0, a0, r1, a1, width, pixels)
    assert owner.tolist() == np.repeat(np.arange(count - 1), 4)[kept].tolist()
    np.testing.assert_allclose(np.array(drawn), np.array(points), rtol=1e-9, atol=1e-6)

  def test_nothing_in_view_left_out(self):
    # what's beside the frame isn't drawn: the same picture as with all of it (buildings in the lower corners were missing at
    # highway zoom, as a rule of thumb left them out)
    scene = city(700.0)
    everything = mock.patch.object(dm.Camera, 'side', lambda self, ahead: 1e9), mock.patch.object(dm, 'ROAD_MARGIN', 1e9)
    for full, buildings in itertools.product((False, True), (dm.FLAT, dm.SOLID)):
      view = dm.DisplayMap(*dm.sent_size(full), buildings=buildings)
      view.set_scene(scene)
      for i in range(30):
        where = (LON + i * 1e-4, LAT, 31.0 * i, dm.zoom_for_speed(1.0 * i))
        frame = view.render(*where)
        with everything[0], everything[1]:
          whole = view.render(*where)
        np.testing.assert_array_equal(frame.image, whole.image)
        assert frame.labels == whole.labels and len(np.unique(frame.image)) > 5
    # a building with only a corner in the frame's own lower corner
    view = dm.DisplayMap(*dm.sent_size(True))
    camera = view.camera(LON, LAT, 0.0, dm.ZOOM_SCALES[-1])
    ahead = camera.ground_ahead(camera.height - 1)
    corner = np.array([camera.side(ahead) - 6, ahead])
    view.set_scene(dm.Scene.from_tiles({(0, 0, 0): dm.TileFeatures(buildings=[([mercator(corner + [(0, 0), (30, -30), (60, 0), (30, 30)])], 9.0, 0.0)])}))
    assert view.render(LON, LAT, 0.0, dm.ZOOM_SCALES[-1]).rgba[-2, -1, :3].tolist() == dm.FOOTPRINT.tolist()
    # a road's square corners reach no farther from its points than the margin, at any distance
    camera = dm.Camera(LON, LAT, 0.0, dm.ZOOM_SCALES[-1])
    depth = camera.project(0.0, camera.far)[2]
    widest = np.maximum(dm.STYLE_WIDTH + 2 * dm.STYLE_CASING, (dm.STYLE_MIN_PIXELS + 2.0) * depth / dm.FOCAL).max()
    assert widest / 2 * np.sqrt(2) < dm.ROAD_MARGIN

  def test_no_scene(self):
    view = dm.DisplayMap()
    frame = view.render(LON, LAT, 0.0, SCALE, None, None)
    assert rgb(frame, 10, dm.HEIGHT - 10) == tuple(dm.LAND) and rgb(frame, dm.WIDTH / 2, dm.CAR_ROW * dm.HEIGHT) == tuple(dm.CAR)
    assert frame.labels == []

  def test_haze_and_names(self):
    # the picture is all of the map: the UI only copies it. The haze over the map, the names over both, neither anywhere else
    road = (dm.PRIMARY, np.array([(0, -200.0), (0, 900.0)]), 0, '中山北路')
    cross = (dm.STREET, np.array([(-300.0, 60.0), (300.0, 60.0)]), 0, 'Main St')
    for full in (False, True):
      view = dm.DisplayMap(*dm.sent_size(full))
      view.set_scene(scene(lines=[road, cross]))
      with bare(view):
        plain = view.render(LON, LAT, 0.0, SCALE)
      frame = view.render(LON, LAT, 0.0, SCALE)
      k = view.width / dm.WIDTH
      assert frame.haze is not None and frame.haze == plain.haze and frame.labels == plain.labels and len(frame.labels) == 2
      thick, clear = (round(row * k) for row in frame.haze)
      named = np.zeros(frame.image.shape, dtype=bool)
      for x, y, text in frame.labels:
        half = (sum(dm.LABEL_CHAR[0] if ord(c) > 0x2e7f else dm.LABEL_CHAR[1] for c in text) / 2 + 12) * k  # as they're kept apart
        rows, columns = slice(round((y - dm.LABEL_HEIGHT / 2) * k), round((y + dm.LABEL_HEIGHT / 2) * k)), slice(round(x * k - half), round(x * k + half))
        inside = frame.rgba[rows, columns, :3].astype(int)
        dark = (np.abs(inside - TEXT_COLOR).max(axis=2) < 8).nonzero()
        assert len(dark[0]) > 100  # its letters, in the middle of it, as wide as they're taken to be (LABEL_CHAR)
        assert 0.9 < (dark[1].max() - dark[1].min()) / (2 * half - 24 * k) < 0.99, text
        assert abs((dark[0].min() + dark[0].max()) / 2 - inside.shape[0] / 2) < 6 * k and abs((dark[1].min() + dark[1].max()) / 2 - inside.shape[1] / 2) < 6 * k
        named[rows, columns] = True
      changed = frame.image != plain.image
      assert changed[named].any() and not changed[clear:][~named[clear:]].any()
      share = np.clip(1 - (np.arange(view.height) - thick + 0.5) / (clear - thick), 0, 1)[:, None, None]
      expected = plain.rgba[..., :3] * (1 - share) + dm.HAZE * share
      assert np.abs(frame.rgba[..., :3] - expected)[~named].max() <= 1.5 and (frame.rgba[..., 3] == 255).all()
      assert (frame.rgba[:thick, :, :3] == dm.HAZE).all()

  def test_state(self):
    for full in (False, True):
      for held in (False, True):
        block = dm.pack_state(full, held)
        assert len(block) == dm.STATE_BYTES and dm.unpack_state(block) == (full, held)
        assert dm.unpack_state(np.frombuffer(block + bytes(4096), dtype=np.uint8)) == (full, held)  # as the UI reads it: a page's end
    for bad in (b'', dm.pack_state(True, True)[:-1], bytes(dm.STATE_BYTES), b'\xff' * 100):
      assert dm.unpack_state(bad) == (False, False), bad
    assert dm.PIXEL_BYTES == dm.PANEL_WIDTH * dm.PANEL_HEIGHT * 4 and raster.pack(1, 2, 3) == 0xFF030201
