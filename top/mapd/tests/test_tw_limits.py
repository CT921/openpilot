"""TOP: Taiwan's limit where the car is and the one ahead: along a road by its kilometres and direction, by a street's
camera or name, and not where the data doesn't know"""
import datetime
import gzip
import itertools
import json
import math
import os
import random
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import tw_limits
from openpilot.top.mapd.tw_limits import build, check, limits
from openpilot.top.mapd.tw_limits.build import BOTH_WAYS, BOTH_WAYS_UNKNOWN, M_PER_DEG
from openpilot.top.mapd.tw_limits.limits import KPH, TwLimits, Way, refs

LAT, LON = 23., 120.5
M_PER_DEG_LON = M_PER_DEG * 0.92050485  # at LAT
NORTH, EAST, SOUTH, WEST = 0., 90., 180., 270.


def at(m: float, aside: float = 0.) -> tuple[float, float]:
  """m north along the road from LAT, LON, and m east of it"""
  return LAT + m / M_PER_DEG, LON + aside / M_PER_DEG_LON


def point(m, aside=0., place=None):
  lat, lon = at(m if place is None else place, aside)
  return [m, round(lat * 1e6), round(lon * 1e6)]


def road(up=(), down=(), line=None, length=20000, aside=0.):
  return {"line": line or [[point(0, aside), point(length, aside)]], "up": [list(s) for s in up], "down": [list(s) for s in down]}


def data(provincial=None, freeway=None, cameras=(), streets=None, built="2026-12-23", more=(), by_place=()):
  groups = {"provincial": {"routes": provincial or {}}, "freeway": {"routes": freeway or {}},
            "cameras": {"list": [list(c) for c in cameras], "more": [list(c) for c in more], "by_place": list(by_place)},
            "taipei": {"streets": streets or {}}}
  return {"version": tw_limits.VERSION, "built": built} | {g: contents | {"date": built} for g, contents in groups.items()}


def camera(m, limit, heading, route="", ends=(0, 0), address="", aside=0.):
  lat, lon = at(m, aside)
  return round(lat * 1e6), round(lon * 1e6), limit, heading, route, *ends, address


class Drive:
  def __init__(self, contents):
    self.limits = TwLimits()
    self.limits.load(contents)
    self.t = 100.

  def at(self, m, heading=NORTH, way: Way | None = None, moved=4., aside=0., dt=0.2):
    self.t += dt
    found = self.limits.update(self.t, *at(m, aside), heading, moved, way or Way("3", "primary"))
    return round(found.limit / KPH), round(found.ahead / KPH), round(found.ahead_distance), found.source

  def cameras(self, m, heading=NORTH, way: Way | None = None, aside=0.):
    """[(limit, m to it, 區間測速, its length)] of the cameras to warn of from there, those ahead"""
    way = way or Way("3", "primary")
    self.at(m, heading, way, aside=aside)
    found = self.limits.cameras(*at(m, aside), heading, way)
    return sorted([(f.spot.limit, round(f.distance), f.spot.section, round(f.spot.length)) for f in found if f.distance > 0.], key=lambda f: f[1])


class TestRefs(OpenpilotTestCase):
  def test_refs(self):
    for ref, highway, roads in (("1", "motorway", ["國1"]), ("3甲", "motorway", ["國3甲"]), ("1甲", "motorway", ["國1"]), ("國道1號", "motorway", ["國1"]),
                                ("61", "trunk", ["台61"]), ("台61", "trunk", ["台61"]), ("台61線", "primary", ["台61"]), ("臺9丁", "trunk", ["台9丁"]),
                                ("1;3", "primary", ["台1", "台3"]), ("台1;110", "primary", ["台1"]), ("1", "unknown", ["國1", "台1"]),
                                ("台9", "secondary", ["台9"]),
                                # another road's number
                                ("1", "secondary", []), ("110", "primary", []), ("桃59", "tertiary", []), ("110乙", "secondary", []), ("", "trunk", []),
                                # a ramp's limit isn't the road's
                                ("1", "motorwayLink", []), ("台61", "trunkLink", [])):
      assert refs(ref, highway) == roads, (ref, highway)


class TestAlongARoad(OpenpilotTestCase):
  def test_both_ways(self):
    drive = Drive(data({"台3": road(up=[(1000, 60, 0), (5000, 50, 0)], down=[(8000, 70, 0), (3000, 40, 0)])}))
    assert drive.at(500) == (0, 60, 500, "none")  # before the first sign
    assert drive.at(990) == (0, 60, 10, "none")
    assert drive.at(1001) == (60, 0, 0, "sign")
    assert drive.at(4000) == (60, 50, 1000, "sign")
    assert drive.at(5001) == (50, 0, 0, "sign")
    for m, want in ((8500, (0, 70, 500, "none")), (7999, (70, 0, 0, "sign")), (4000, (70, 40, 1000, "sign")), (2999, (40, 0, 0, "sign"))):
      drive.limits.reset()
      assert drive.at(m, SOUTH) == want, m

  def test_same_limit_ahead(self):
    # the next sign with another limit, not the next one
    drive = Drive(data({"台3": road(up=[(1000, 60, 0), (2000, 60, 0), (2500, 50, 0)])}))
    assert drive.at(1500) == (60, 50, 1000, "sign")

  def test_reach(self):
    # no sign for longer than they're ever apart: not known, not the last one's forever
    drive = Drive(data({"台3": road(up=[(1000, 60, 0)]), "台61": road(up=[(1000, 90, 0)]), "台5": road(up=[(1000, 60, 0), (7000, 40, 0)])},
                       {"國1": road(up=[(0, 100, 0)], length=300000)}))
    assert drive.at(5990)[0] == 60 and drive.at(6010)[0] == 0
    assert drive.at(10990, way=Way("61", "trunk"))[0] == 90 and drive.at(11010, way=Way("61", "trunk"))[0] == 0
    assert drive.at(200000, way=Way("1", "motorway"))[0] == 100
    assert drive.at(5000, way=Way("5", "primary")) == (60, 0, 0, "sign")  # nothing known between: no limit ahead over it
    assert drive.at(6500, way=Way("5", "primary")) == (0, 40, 500, "none")

  def test_gap_in_the_road(self):
    # a city's part, without posts: the sign before it says nothing about it
    drive = Drive(data({"台3": road(up=[(1000, 60, 0), (6000, 50, 0)], line=[[point(0), point(3000)], [point(5800), point(9000)]])}))
    assert drive.at(2990)[0] == 60
    assert drive.at(3100)[0] == 0 and drive.at(4400) == (0, 0, 0, "none")
    assert drive.at(5790) == (0, 50, 200, "none") and drive.at(6010)[0] == 50

  def test_not_on_it(self):
    drive = Drive(data({"台3": road(up=[(0, 60, 0)])}))
    assert drive.at(1000, aside=250)[0] == 60  # the line is straight between its posts, the road isn't
    assert drive.at(1000, aside=350)[0] == 0
    assert drive.at(1000, way=Way("4", "primary"))[0] == 0
    assert drive.at(1000, way=Way("3", "secondary"))[0] == 0
    assert drive.at(1000, way=Way())[0] == 0
    found = drive.limits.update(drive.t, 35., 135., NORTH, 4., Way("3", "primary"))
    assert found == limits.NO_LIMIT  # not Taiwan

  def test_turned_onto(self):
    # crossing it or turning: not known which way yet
    drive = Drive(data({"台3": road(up=[(0, 60, 0)], down=[(20000, 50, 0)])}))
    assert drive.at(1000, EAST)[0] == 0
    assert drive.at(1000, 65.)[0] == 0
    assert drive.at(1004, 50.)[0] == 60

  def test_heading_off_for_a_moment(self):
    # a bend the road's line cuts, a noisy heading: not another direction. A U-turn is, after TURN_BACK_M
    drive = Drive(data({"台3": road(up=[(0, 60, 0)], down=[(4000, 50, 0)])}))
    drive.at(1000)
    for n in range(10):
      assert drive.at(1000 + 4 * n, SOUTH)[0] == 60
    drive.at(1050)
    m, limit = 1050, 60
    while limit == 60:
      m -= 4
      limit = drive.at(m, SOUTH)[0]
    assert limit == 50 and 1050 - m <= limits.TURN_BACK_M + 4
    # and on it stays, a moment the other way again
    assert [drive.at(m - 4 * n, NORTH)[0] for n in range(10)] == [50] * 10
    # not seen on it for a while: the way it goes now
    assert drive.at(m, NORTH, dt=limits.TRACK_S + 1)[0] == 60

  def test_two_roads_in_one(self):
    # 1;3: the one it was on; and by itself, the nearer
    both = data({"台1": road(up=[(0, 60, 0)]), "台3": road(up=[(0, 50, 0)], aside=30.)})
    drive = Drive(both)
    assert drive.at(1000, way=Way("1;3", "primary"))[0] == 60
    assert drive.at(1000, way=Way("1;3", "primary"), aside=25.)[0] == 60
    assert drive.at(1004, way=Way("3", "primary"), aside=25.)[0] == 50
    assert drive.at(1008, way=Way("1;3", "primary"), aside=0.)[0] == 50
    assert drive.at(1012, way=Way("1;3", "primary"), aside=0., dt=limits.TRACK_S + 1)[0] == 60

  def test_number_without_a_class(self):
    # maps from before mapd's classes: 國道 or 省道 of that number, the nearer
    drive = Drive(data({"台1": road(up=[(0, 60, 0)], aside=200.)}, {"國1": road(up=[(0, 100, 0)])}))
    assert drive.at(1000, way=Way("1", "unknown")) == (100, 0, 0, "freeway")
    drive.limits.reset()
    assert drive.at(1000, way=Way("1", "unknown"), aside=200.) == (60, 0, 0, "sign")

  def test_the_next_turn_of_the_road(self):
    # a mountain road doubling back 60 m away, 3 km on: the kilometre goes on from the last one
    line = [[point(0), point(1500), point(1560, 60., 1500), point(3000, 60., 60)]]
    drive = Drive(data({"台3": road(up=[(0, 40, 0), (2000, 30, 0)], line=line)}))
    drive.at(96)
    for m in range(100, 1200, 4):
      assert drive.at(m, aside=35.)[0] == 40, m  # nearer to the other turn

  def test_other(self):
    # a sign that may be a ramp's: the expressway's limit, unless OSM has the sign's there too
    drive = Drive(data({"台64": road(up=[(0, 80, 0), (3000, 80, 40), (4000, 80, 0)])}))
    for osm, want in ((0., 80), (80., 80), (70., 80), (60., 80), (50., 40), (40., 40), (30., 40)):  # the nearer to OSM's
      assert drive.at(3500, way=Way("64", "trunk", limit=osm * KPH))[0] == want, osm
    assert drive.at(2500, way=Way("64", "trunk", limit=40 * KPH)) == (80, 0, 0, "sign")

  def test_other_ahead(self):
    # which of a sign's two it will be: OSM's there, that mapd looks 500 m ahead for. It was always the first one: 50 for 臺北大橋's 40, that came
    # without a word, and slowing down for a 30 where the car then has 50
    def way(osm, ahead=0., distance=math.inf):
      return Way("3", "primary", limit=osm * KPH, ahead=(ahead * KPH, distance))

    drive = Drive(data({"台3": road(up=[(0, 60, 0), (3000, 50, 40), (4000, 60, 0), (6000, 30, 50), (6400, 60, 0)])}))
    for m, on, want in (
      (2000, way(60), (60, 50, 1000, "sign")),  # further than mapd looks: the first one
      (2000, way(60, 40, 300.), (60, 50, 1000, "sign")),
      (2600, way(60, 40, 400.), (60, 40, 400, "sign")),
      (2600, way(60, 40, 460.), (60, 40, 400, "sign")),  # OSM's way ends a little after the sign
      (2600, way(60, 40, 300.), (60, 40, 400, "sign")),  # and before it: the sign before has one limit
      (2600, way(60, 40, 560.), (60, 50, 400, "sign")),  # further on: first that one
      (2600, way(60, 50, 400.), (60, 50, 400, "sign")),
      (2600, way(60, 45, 400.), (60, 50, 400, "sign")),  # neither: not slowed down for
      (2600, way(60, 30, 400.), (60, 50, 400, "sign")),  # another road's, maybe
      (2600, way(60), (60, 50, 400, "sign")),
      (2600, way(0), (60, 50, 400, "sign")),
      (2600, Way("3", "primary", limit=60 * KPH), (60, 50, 400, "sign")),  # mapd can't tell
      (3010, way(50, 40, 150.), (50, 40, 150, "sign")),  # on it: where OSM has the other one
      (3010, way(40, 50, 150.), (40, 50, 150, "sign")),
      (3700, way(40, 60, 310.), (40, 60, 300, "sign")),
      (3700, way(50, 40, 400.), (50, 60, 300, "sign")),  # after the next sign: that one's
      (5600, way(60, 50, 400.), (60, 50, 400, "sign")),  # not 30
      (5600, way(60, 30, 400.), (60, 30, 400, "sign")),
      (5600, way(60), (60, 50, 400, "sign")),
      (4500, way(60), (60, 30, 1500, "sign")),
      (6010, way(50, 60, 400.), (50, 60, 390, "sign")),
    ):
      drive.limits.reset()
      assert drive.at(m, way=on) == want, (m, on)

  def test_other_all_the_way(self):
    # a sign's other limit the same as the one before: no other limit ahead. Then the one after both
    drive = Drive(data({"台3": road(up=[(0, 40, 0), (300, 50, 40), (450, 50, 40), (900, 70, 0)])}))
    assert drive.at(100, way=Way("3", "primary", limit=40 * KPH, ahead=limits.NONE_AHEAD)) == (40, 70, 800, "sign")
    assert drive.at(100, way=Way("3", "primary", limit=40 * KPH)) == (40, 50, 200, "sign")
    # OSM's change before a sign isn't on it
    drive = Drive(data({"台3": road(up=[(0, 50, 0), (3000, 50, 40)])}))
    assert drive.at(2550, way=Way("3", "primary", limit=50 * KPH, ahead=(40 * KPH, 300.))) == (50, 0, 0, "sign")
    assert drive.at(2650, way=Way("3", "primary", limit=50 * KPH, ahead=(40 * KPH, 200.))) == (50, 40, 350, "sign")
    # nor after its stretch, on one without a limit
    drive.limits.roads["台3"].segments[True][1].end = 3300.
    drive.limits.reset()
    assert drive.at(3010, way=Way("3", "primary", limit=50 * KPH, ahead=(40 * KPH, 400.))) == (50, 0, 0, "sign")
    assert drive.at(3014, way=Way("3", "primary", limit=50 * KPH, ahead=(40 * KPH, 200.))) == (50, 40, 200, "sign")

  def test_other_ahead_on_an_expressway(self):
    # a ramp's: the car doesn't slow down on the expressway because mapd thinks it leaves
    drive = Drive(data({"台64": road(up=[(0, 80, 0), (3000, 80, 40), (4000, 80, 0)])}))
    for m in (2600, 3010):
      assert drive.at(m, way=Way("64", "trunk", limit=80 * KPH, ahead=(40 * KPH, 200.))) == (80, 0, 0, "sign")

  def test_limit_aside(self):
    # mapd has no road where the GPS is: the numbered road's limits go on only while the car goes along it
    contents = {name: road(up=[(0, 60, 0), (3000, 50, 40)], down=[(5000, 70, 0), (2000, 40, 0)]) for name in ("台3", "台64", "台9甲")}
    found = TwLimits()
    found.load(data(contents, {"國3": contents["台3"]}))
    way = Way("3", "primary", limit=40 * KPH, ahead=(40 * KPH, 50.))

    def aside(moved, m, off=0., heading=NORTH, name="台3", s=2900., up=True):
      limit = found.limit_aside(limits.RoadPlace(found.roads[name], s, up, way, 5.), moved, *at(m, off), heading)
      return limit and (round(limit.limit / KPH), round(limit.ahead / KPH), round(limit.ahead_distance), limit.source)

    assert aside(50., 2950.) == (60, 50, 50, "sign")  # OSM's next one was from where mapd had it
    assert aside(200., 3100.) == (50, 0, 0, "sign")  # and its limit of that stretch
    assert aside(50., 3950., s=3900.) == (40, 0, 0, "sign")  # of the same one: it says which
    assert aside(50., 2950., name="台9甲") == (60, 50, 50, "sign")
    # aside of the road, either side, no further than 50 m
    assert aside(50., 2950., 45.) == aside(50., 2950., -45.) == (60, 50, 50, "sign")
    assert aside(50., 2950., 55.) is None and aside(50., 2950., -55.) is None
    # the way it goes
    for heading, on in ((25., True), (335., True), (35., False), (325., False), (90., False), (180., False)):
      assert (aside(50., 2950., heading=heading) is not None) == on, heading
    # as far along it as it drove: 30 m, and a tenth of that
    for moved, m, on in ((50., 2982., True), (50., 2990., False), (50., 2918., True), (50., 2910., False), (400., 3365., True), (400., 3225., False),
                         (495., 3395., True), (505., 3405., False)):
      assert (aside(moved, m) is not None) == on, (moved, m)
    # and down
    assert aside(50., 2850., heading=180., s=-2900., up=False) == (70, 40, 850, "sign")
    assert aside(50., 2850., heading=0., s=-2900., up=False) is None and aside(50., 2950., heading=180., s=-2900., up=False) is None
    # not where a car leaves by a ramp
    assert aside(50., 2950., name="台64") is None and aside(50., 2950., name="國3") is None

  def test_side_road_of_an_expressway(self):
    drive = Drive(data({"台61": road(up=[(0, 90, 0), (5000, 70, 0)])}))
    for highway, want in (("trunk", 90), ("motorway", 90), ("unknown", 90), ("primary", 0)):
      assert drive.at(1000, way=Way("61" if highway != "motorway" else "台61", highway))[0] == want, highway
    assert drive.at(6000, way=Way("61", "primary"))[0] == 70

  def test_freeway(self):
    ranges = build.freeway_ranges("X(155K)以北", 100) + build.freeway_ranges("X(155K)以南", 110)
    drive = Drive(data(None, {"國1": road(up=build.range_signs(ranges, True), down=build.range_signs(ranges, False), length=374000)}))
    way = Way("1", "motorway")
    assert drive.at(154000, way=way) == (100, 110, 1000, "freeway") and drive.at(155010, way=way) == (110, 0, 0, "freeway")
    drive.limits.reset()
    assert drive.at(300000, SOUTH, way) == (110, 0, 0, "freeway") and drive.at(156000, SOUTH, way) == (110, 100, 1000, "freeway")
    assert drive.at(154900, SOUTH, way) == (100, 0, 0, "freeway")
    # a part of it the table says nothing about
    ranges = build.freeway_ranges("X(10K)至Y(20K)", 100) + build.freeway_ranges("Z(30K)以南", 110)
    drive = Drive(data(None, {"國1": road(up=build.range_signs(ranges, True), down=[], length=40000)}))
    assert drive.at(5000, way=way) == (0, 0, 0, "none") and drive.at(25000, way=way) == (0, 0, 0, "none")
    assert drive.at(19000, way=way) == (100, 0, 0, "freeway") and drive.at(29000, way=way) == (0, 110, 1000, "none")

  def test_without_a_position(self):
    # a tunnel: by the distance driven, while the way the localizer reckons is the road's
    ranges = build.freeway_ranges("X(12K)以北", 80) + build.freeway_ranges("X(12K)以南", 90)
    drive = Drive(data(None, {"國5": road(up=build.range_signs(ranges, True), down=build.range_signs(ranges, False), length=54000)}))
    way = Way("5", "motorway")

    def on(moved, m, aside=0., gps=False):
      found = drive.limits.limit_on(moved, *at(m, aside), gps=gps)
      return None if found is None else (round(found.limit / KPH), round(found.ahead / KPH), round(found.ahead_distance), found.source)

    def along(moved_to, m, off=lambda moved: 0., way=1, moved=0.):
      """on from m to there, 5 m at a time: what's told last, and the m driven when nothing was"""
      while moved < moved_to:
        moved += 5.
        if (found := on(moved, m + way * moved, off(moved))) is None:
          return None, moved
      return found, moved
    assert on(0., 0.) is None  # on no road yet
    drive.at(11000, way=way)
    assert along(995., 11000.)[0] == (80, 90, 5, "freeway") and along(1010., 11000., moved=995.)[0] == (90, 0, 0, "freeway")
    assert along(14990., 11000., moved=1010.)[0] is not None and on(15010., 26010.) is None  # LOST_MAX
    # where it's reckoned to be doesn't say it, the way it goes does: 5.6 % short, and turning by 2 deg more each km: 3 km aside after 15
    drive.limits.reset()
    drive.at(11000, way=way)
    lat, lon, heading = *at(11000.), 0.
    for n in range(1, 2990):
      heading += 0.01
      lat, lon = lat + 4.72 * math.cos(math.radians(heading)) / M_PER_DEG, lon + 4.72 * math.sin(math.radians(heading)) / M_PER_DEG_LON
      assert drive.limits.limit_on(5. * n, lat, lon) is not None, n
    assert (lon - LON) * M_PER_DEG_LON > 3000.
    # off it by an exit, a corner; turned back: soon
    for turn, soon in ((30., 260.), (45., 180.), (90., 110.), (180., 80.), (-90., 110.)):
      drive.limits.reset()
      drive.at(11000, way=way)
      assert along(4000., 11000.)[0] is not None
      sin, cos = math.sin(math.radians(turn)), math.cos(math.radians(turn))
      for m in range(5, 1000, 5):
        if drive.limits.limit_on(4000. + m, *at(15000. + m * cos, m * sin)) is None:
          break
      assert 50. < m <= soon, (turn, m)
    # stopped it drifts too: nothing of that is driven
    drive.limits.reset()
    drive.at(11000, way=way)
    along(500., 11000.)
    assert all(on(500., 11500., 0.5 * n) is not None for n in range(1000))
    found, moved = along(3000., 11000., off=lambda moved: 500., moved=500.)
    assert found is not None and moved == 3000.
    # and going down, to the road's end
    drive.limits.reset()
    drive.at(12500, SOUTH, way)
    assert along(400., 12500., way=-1)[0] == (90, 80, 100, "freeway") and along(600., 12500., way=-1, moved=400.)[0] == (80, 0, 0, "freeway")
    drive.at(1000, SOUTH, way)
    found, moved = along(3000., 1000., way=-1)
    assert found is None and 1080. < moved < 1150.
    # with the GPS, gone just now or back: near where the car would be, wherever it jumps from. And from there on by the way again
    drive.limits.reset()
    drive.at(11000, way=way)
    assert on(5., 11005., gps=True) == (80, 90, 995, "freeway") and on(0., 11000., 99., gps=True) is not None and on(0., 11000., 101., gps=True) is None
    assert along(3000., 11000.)[0] is not None and on(3005., 14005., 300., gps=True) is not None and on(3010., 14010., -150.) is not None
    assert on(3015., 14015., 450., gps=True) is None
    # a mountain road's bend, as far off the line from post to post as it's still that road: from there, not from the line
    for aside in (0., 180., -290.):
      drive.limits.reset()
      drive.at(11000, way=way, aside=aside)
      further = math.copysign(1., aside)
      assert on(5., 11005., aside, gps=True) == (80, 90, 995, "freeway") and on(5., 11005., aside + further * 99., gps=True) is not None, aside
      assert on(5., 11005., aside + further * 102., gps=True) is None, aside
      assert along(3000., 11000., off=lambda moved, aside=aside: aside, moved=5.)[0] is not None, aside
    # another road since: not the last one's way
    drive.at(20000, way=way)
    assert on(5., 20005.) is not None
    drive.at(1000, way=Way("66", "trunk"))
    assert on(0., 1000.) is None

  def test_without_a_position_what_osm_had(self):
    # OSM's limit says which of a sign's two it is where the position went, not further on
    drive = Drive(data({"台64": road(up=[(0, 80, 60), (3000, 80, 40), (4000, 70, 50)])}))
    assert drive.at(2500, way=Way("64", "trunk", limit=50 * KPH)) == (60, 80, 500, "sign")
    limits = [drive.limits.limit_on(moved, *at(2500 + moved)) for moved in (400., 600., 1600.)]
    assert [round(found.limit / KPH) for found in limits if found is not None] == [60, 80, 70]
    # nor its next limit ahead: that was from where the position went
    drive = Drive(data({"台3": road(up=[(0, 60, 0), (3000, 50, 40)])}))
    assert drive.at(2700, way=Way("3", "primary", limit=60 * KPH, ahead=(40 * KPH, 250.))) == (60, 40, 300, "sign")
    lost = drive.limits.limit_on(100., *at(2800))
    assert lost is not None and (round(lost.ahead / KPH), round(lost.ahead_distance)) == (50, 200)

  def test_noise(self):
    rng = random.Random(3)
    drive = Drive(data({"台3": road(up=[(m, 50 + 10 * (m // 1000 % 3), 0) for m in range(0, 20000, 1000)])}))
    for m in range(20, 19000, 4):
      if 20 < m % 1000 < 980:
        assert drive.at(m + rng.gauss(0, 4), rng.gauss(0, 5) % 360, aside=rng.gauss(0, 8))[0] == 50 + 10 * (m // 1000 % 3), m


class TestCameras(OpenpilotTestCase):
  def test_on_a_road(self):
    signs = road(up=[(0, 60, 0), (4000, 60, 0), (7000, 60, 0), (10000, 50, 0)], down=[(8000, 60, 0)])
    # lower than the signs' (one that isn't there any more): a km each way. Higher: 300 m
    drive = Drive(data({"台3": signs}, cameras=[camera(5500, 50, 0, "台3")]))
    assert [drive.at(m)[0] for m in (4490, 4510, 5500, 6490, 6510)] == [60, 50, 50, 50, 60]
    assert drive.at(3500) == (60, 50, 1000, "sign") and drive.at(5000) == (50, 60, 1500, "camera")
    drive.limits.reset()
    assert drive.at(5000, SOUTH)[0] == 60  # the way it looks at only
    # the same as the signs': theirs. Where they say nothing: 300 m
    drive = Drive(data({"台3": road(up=[(0, 60, 0)])}, cameras=[camera(2000, 60, 0, "台3"), camera(8000, 50, 0, "台3")]))
    assert drive.at(2000) == (60, 0, 0, "sign")
    assert [drive.at(m)[0] for m in (7690, 7710, 8290, 8310)] == [0, 50, 50, 0]
    drive = Drive(data({"台3": signs}, cameras=[camera(5000, 70, BOTH_WAYS, "台3")]))
    assert [drive.at(m)[0] for m in (4690, 4710, 5290, 5310)] == [60, 70, 70, 60]
    # within its sign's part, and not where it's another road's
    drive = Drive(data({"台3": signs}, cameras=[camera(9500, 50, 0, "台3"), camera(10300, 40, 0, "台3"), camera(3000, 110, 0, "台3"),
                                               camera(1000, 50, 0, "台3", aside=60.)]))
    assert [drive.at(m)[0] for m in (1000, 3000, 9990, 10010)] == [60, 60, 50, 40]

  def test_stretch(self):
    drive = Drive(data({"台3": road(up=[(0, 60, 0), (6000, 70, 0)])}, cameras=[camera(5000, 40, BOTH_WAYS, "台3", (5000, 8000))]))
    assert [drive.at(m)[0] for m in (4990, 5010, 6500, 7990, 8010)] == [60, 40, 40, 40, 70]
    # its address by other kilometres than the road's: just the camera's place
    drive = Drive(data({"台3": road(up=[(0, 60, 0)])}, cameras=[camera(1500, 50, 0, "台3", (4000, 5000))]))
    assert [drive.at(m)[0] for m in (1500, 4500)] == [50, 60]

  def test_stretch_and_the_signs(self):
    # up the road, and down it with the signs, the stretches and the places all the other way round
    way, end = Way("3", "trunk"), 20000
    for up in (True, False):
      def turned(m, up=up):
        return m if up else end - m

      def drive_by(signs, *stretches, limit=80, address="", more=(), up=up, turned=turned):
        def rows(stretches):
          for first, last in stretches:
            ends = sorted((turned(first), turned(last)))
            yield camera(turned(first), limit, NORTH if up else SOUTH, "台3", ends, address or f"台3線{ends[0] / 1000}K至{ends[1] / 1000}K(區間測速)")
        signs = [(turned(m), sign, other) for m, sign, other in signs]
        return Drive(data({"台3": road(up=signs) if up else road(down=signs)}, cameras=rows(stretches), more=rows(more)))

      def at_places(drive, *places, up=up, turned=turned):
        return [drive.at(turned(m), NORTH if up else SOUTH, way)[0] for m in places]

      # a ramp's lower sign in the stretch: not the road's, nor just before it, or after it to the next one
      signs, stretch = [(0, 90, 0), (4800, 60, 0), (6000, 90, 0), (7500, 60, 0), (8600, 90, 0)], (5000, 8000)
      assert at_places(drive_by(signs, stretch), 4790, 4810, 5010, 7600, 8010, 8590, 8610) == [90, 80, 80, 80, 80, 80, 90], up
      # the next one after it as low (台2 at 84K), or none: it's the road's from the stretch's end on, as is what's ahead there
      for after in ([(8600, 60, 0), (12000, 90, 0)], [(8600, 50, 0), (12000, 90, 0)], []):
        drive = drive_by(signs[:4] + after, stretch)
        assert at_places(drive, 4810, 5010, 7600, 7990, 8010, 8590) == [80, 80, 80, 80, 60, 60], (up, after)
        drive.limits.reset()
        assert drive.at(turned(7500), NORTH if up else SOUTH, way) == (80, 60, 500, "camera"), (up, after)
      # as low before it, or none: the road's until the stretch begins (台2 at 73.7K)
      for before in ([(0, 90, 0), (4000, 60, 0)], [(0, 90, 0), (4000, 50, 0)], []):
        drive = drive_by(before + signs[1:], stretch)
        assert at_places(drive, 4810, 4990, 5010, 7600, 8010, 8610) == [60, 60, 80, 80, 80, 90], (up, before)
        drive.limits.reset()
        assert drive.at(turned(4900), NORTH if up else SOUTH, way) == (60, 80, 100, "sign"), (up, before)
      # higher again, but far on: a km of it
      assert at_places(drive_by(signs[:4] + [(9500, 90, 0)], stretch), 8010, 8990, 9010, 9490, 9510) == [80, 80, 60, 60, 90], up
      # two stretches 100 m apart with a lower sign over both ends: no lower limit between them, whichever is first in the data
      two = [(5000, 7900), (8000, 9500)]
      for stretches in (two, two[::-1]):
        drive = drive_by([(0, 90, 0), (7500, 60, 0), (8300, 60, 0), (9800, 60, 0)], *stretches)
        assert at_places(drive, 7600, 7890, 7950, 8010, 8400, 9490, 9510) == [80, 80, 80, 80, 80, 80, 60], (up, stretches)
      # a lower sign from long before it is the road's until there; and a higher one, right before it and after it, too
      assert at_places(drive_by([(0, 90, 0), (4000, 60, 0), (9000, 90, 0)], stretch), 3990, 4010, 4990, 5010) == [90, 60, 60, 80], up
      assert at_places(drive_by([(0, 60, 0), (4800, 90, 0)], stretch), 4790, 4810, 4990, 5010, 8010) == [60, 90, 90, 80, 90], up
      # an address' other stretch, as if there were two rows
      drive = drive_by([(0, 60, 0), (4000, 60, 0), (7000, 60, 0)], (5000, 6000), more=[(8000, 9000)], limit=40, address="台3線5K至6K及8K至9K(區間測速)")
      assert at_places(drive, 4990, 5010, 6010, 7990, 8010, 8990, 9010) == [60, 40, 60, 60, 40, 40, 60], up

  def test_on_a_street(self):
    drive = Drive(data(cameras=[camera(1000, 60, 0, address="大溪區介壽路941號前")]))
    way = Way("", "secondary", "介壽路二段", 50 * KPH)
    assert drive.at(740, way=way)[0] == 0
    assert drive.at(760, way=way) == (60, 0, 0, "camera")
    for m in range(764, 2000, 4):  # past it, while the street is the same and OSM still says what the camera doesn't
      assert drive.at(m, way=way)[0] == 60, m
    assert drive.at(2100, way=way, moved=100.)[0] == 0
    drive.at(1000, way=way)
    assert drive.at(1500, way=Way("", "secondary", "介壽路一段", 50 * KPH))[0] == 60
    assert drive.at(1500, way=Way("", "secondary", "介壽路一段", 40 * KPH))[0] == 0  # another part of it in OSM
    drive.at(1000, way=way)
    assert drive.at(1100, way=Way("", "secondary", "中正路", 50 * KPH))[0] == 0
    assert drive.at(1104, way=way)[0] == 0

  def test_not_this_car(self):
    way = Way("", "secondary", "介壽路")
    for heading, address, going, aside, want in ((0, "介壽路941號前", SOUTH, 0., 0), (0, "介壽路941號前", 70., 0., 0), (0, "介壽路941號前", NORTH, 30., 0),
                                                 (0, "復興路", NORTH, 0., 0), (0, "三民路與介壽路口", 40., 0., 0), (0, "三民路與介壽路口", 20., 0., 60),
                                                 (0, "介壽路與三民路口", 40., 0., 60),
                                                 (BOTH_WAYS, "介壽路與三民路口", SOUTH, 0., 60), (BOTH_WAYS + 90, "介壽路與三民路口", NORTH, 0., 0),
                                                 (BOTH_WAYS_UNKNOWN, "介壽路與三民路口", SOUTH, 0., 60), (BOTH_WAYS_UNKNOWN, "三民路與介壽路口", SOUTH, 0., 0)):
      drive = Drive(data(cameras=[camera(1000, 60, heading, address=address)]))
      assert drive.at(1000, going, way, aside=aside)[0] == want, (heading, address, going, aside)
    assert Drive(data(cameras=[camera(1000, 60, 0, address="介壽路")])).at(1000, way=Way())[0] == 0  # a street without a name

  def test_the_road_first(self):
    # a 省道's own limit over a street camera's; the road's next limit still ahead where it has none
    drive = Drive(data({"台3": road(up=[(1500, 70, 0)])}, cameras=[camera(1000, 50, 0, address="中正路")]))
    way = Way("3", "primary", "中正路")
    assert drive.at(1000, way=way) == (50, 70, 500, "camera") and drive.at(1510, way=way) == (70, 0, 0, "sign")
    assert drive.at(1514, way=Way("", "secondary", "中正路"))[0] == 0  # nor the camera's again after it


class TestTaipei(OpenpilotTestCase):
  def test_streets(self):
    found = TwLimits()
    found.load(data(streets={"仰德大道": 40, "承德路五段": 60, "建國高架道路": 70}))
    for lat, name, osm, want in ((25.1, "仰德大道", 0, 40), (25.1, "仰德大道二段", 50, 40), (25.1, "承德路五段", 0, 60), (25.1, "承德路四段", 0, 0),
                                 (25.1, "建國快速道路", 0, 70), (25.1, "建國快速道路", 50, 50), (25.1, "", 0, 0), (24.9, "仰德大道", 0, 0)):
      limit = found.update(100., lat, 121.54, NORTH, 4., Way("", "secondary", name, osm * KPH))
      assert round(limit.limit / KPH) == want and limit.source == ("taipei" if want else "none"), (lat, name)

  def test_lower_signs_on_its_streets(self):
    # 台9 as 羅斯福路: a bus lane's or slow lane's 40 isn't the road's, which has the city's 50, unless OSM has 40 too
    line = [[[0, 25_045_000, 121_545_000], [9_000, 24_964_000, 121_545_000]]]
    found = TwLimits()
    def limit(route, m, up, osm=0):
      place = found.roads[route].nearest_place(m)[:2]
      found.reset()
      result = found.update(100., *place, SOUTH if up else NORTH, 4., Way(route, "primary", "", osm * KPH))
      return round(result.limit / KPH), round(result.ahead / KPH)
    found.load(data(provincial={name: {"line": line, "up": [[55, 50, 0], [886, 40, 0], [5090, 50, 0], [7600, 40, 0]],
                                       "down": [[8900, 40, 0], [5248, 60, 0], [4980, 40, 30], [541, 50, 0]]} for name in ("台9", "台9乙")}))
    assert [limit("台9", m, True) for m in (500, 1000, 3500, 5000, 5500)] == [(50, 0)] * 5
    assert limit("台9", 6000, True) == (50, 40) and limit("台9", 7700, True) == (40, 0)  # 新店 is out of the city
    assert [limit("台9", m, False) for m in (8000, 5100, 4900, 3000, 1000)] == [(40, 0), (60, 50), (50, 0), (50, 0), (50, 0)]
    assert limit("台9", 3000, True, 40) == (40, 0) and limit("台9", 3000, True, 50) == limit("台9", 3000, True, 60) == (50, 0)
    assert limit("台9乙", 3000, True) == (40, 0)  # not one of its streets
    # the kilometres of somewhere else: another road's now
    found.load(data(provincial={"台9": road(up=[(886, 40, 0)])}))
    assert found.roads["台9"].segments[True][0].limit == 40

  def test_over_the_river(self):
    # from the city's border on to the next sign: 50 still if that's higher again (台1 on 忠孝橋), the sign's if it's as low (台3 on 華江橋), or
    # there's none, but for where OSM has 50
    line = [[[0, 25_045_000, 121_545_000], [9_000, 24_964_000, 121_545_000]]]
    for after, want in (([[4500, 50, 0]], (50, 50)), ([[4500, 60, 0]], (50, 60)), ([[4500, 40, 0]], (40, 40)), ([[4500, 30, 0]], (40, 30)), ([], (40, 40))):
      found = TwLimits()
      found.load(data(provincial={"台3": {"line": line, "up": [[55, 50, 0], [2000, 40, 0], *after], "down": []}}))
      signs = found.roads["台3"]
      there = [segment.limit if (segment := signs.at(m, True)[0]) is not None else 0 for m in (2010, 3490, 3510, 4490, 4510)]
      assert there == [50, 50, want[0], want[0], want[1]], after
      lat, lon, _ = signs.nearest_place(4000)
      for osm, limit in ((50, 50), (40, 40)):
        found.reset()
        result = found.update(100., lat, lon, SOUTH, 4., Way("台3", "primary", "", osm * KPH))
        assert round(result.limit / KPH) == limit, (after, osm)
    # one of its signs further on in the city, whatever it says: that one's
    found.load(data(provincial={"台3": {"line": line, "up": [[2000, 40, 0], [3000, 40, 0], [4500, 60, 0]], "down": []}}))
    assert [(round(s.start), round(s.end), s.limit) for s in found.roads["台3"].segments[True]] == [(2000, 3000, 50), (3000, 4500, 50), (4500, 9000, 60)]

  def test_up_to_yangmingshan(self):
    # 台2甲: 50 on 中山北路 and 福林路 whatever their slow lanes', 40 from the foot of 仰德大道 on, that has no sign for a km
    line = [[[30_000, 25_110_000, 121_545_000], [36_500, 25_065_000, 121_523_000]]]
    found = TwLimits()
    for signs, ends in (([[35671, 40, 0], [30802, 40, 0]], [(35671, 31950, 50), (31950, 30802, 40), (30802, 30000, 40)]),
                        ([[36100, 40, 0], [35671, 40, 0]], [(36100, 35671, 50), (35671, 31950, 50), (31950, 30000, 40)]),
                        ([[35671, 40, 0], [33000, 50, 0]], [(35671, 33000, 50), (33000, 30000, 50)])):
      found.load(data(provincial={"台2甲": {"line": line, "up": [[30785, 40, 0], [31894, 50, 0], [34885, 40, 30]], "down": signs}}))
      down = [(round(-s.start), round(-s.end), s.limit) for s in found.roads["台2甲"].segments[False]]
      assert down == ends, down
    assert [(round(s.start), s.limit, s.other) for s in found.roads["台2甲"].segments[True]] == [(30785, 40, 0), (31894, 50, 0), (34885, 50, 40)]

  def test_the_city(self):
    for name, lat, lon, inside in (("臺北車站", 25.0478, 121.5170, True), ("關渡", 25.1255, 121.4670, True), ("陽明山", 25.1667, 121.5500, True),
                                   ("木柵", 24.9880, 121.5700, True), ("南港", 25.0520, 121.6060, True), ("公館", 25.0140, 121.5370, True),
                                   ("板橋", 25.0140, 121.4640, False), ("三重", 25.0620, 121.4880, False), ("永和", 25.0080, 121.5150, False),
                                   ("中和", 24.9990, 121.4930, False), ("新店", 24.9570, 121.5380, False),
                                   ("蘆洲", 25.0850, 121.4720, False), ("淡水", 25.1680, 121.4450, False), ("桃園", 24.9890, 121.3140, False)):
      assert limits.in_taipei(lat, lon) == inside, name


class TestFiles(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    folder = tempfile.TemporaryDirectory()
    self.addCleanup(folder.cleanup)
    self.installed, self.shipped = (os.path.join(folder.name, n) for n in ("installed.json.gz", "shipped.json.gz"))
    for target, path in ((tw_limits, "SHIPPED_PATH"), (limits, "SHIPPED_PATH")):
      patch = mock.patch.object(target, path, self.shipped)
      patch.start()
      self.addCleanup(patch.stop)
    for target in (tw_limits, limits):
      patch = mock.patch.object(target, "installed_path", lambda: self.installed)
      patch.start()
      self.addCleanup(patch.stop)

  def test_newest(self):
    found = TwLimits()
    found.refresh()
    assert tw_limits.newest_data() is None and found.built == "" and not found.roads
    tw_limits.write_data(data(built="2026-12-01"), self.shipped)
    found.refresh()
    assert found.built == "2026-12-01"
    tw_limits.write_data(data({"台3": road()}, built="2026-12-20"), self.installed)
    found.refresh()
    assert found.built == "2026-12-20" and "台3" in found.roads
    tw_limits.write_data(data({"台9": road()}, built="2026-12-26"), self.shipped)  # the branch updated since
    found.refresh()
    assert found.built == "2026-12-26"
    assert set(found.roads) == {"台9"}
    assert sorted(os.listdir(os.path.dirname(self.shipped))) == ["installed.json.gz", "shipped.json.gz"]

  def test_newest_of_each_group(self):
    # the shipped data has no 國道 nor 臺北市 (none before the first update): a newer one doesn't take the update's away
    updated = data({"台3": road([(0, 60, 0)])}, {"國1": road([(0, 110, 0)])}, streets={"市民大道": 60}, built="2026-12-20")
    updated["cameras"]["date"] = "2026-12-26"  # as after an update that had only these
    tw_limits.write_data(updated, self.installed)
    shipped = data({"台3": road([(0, 70, 0)])}, built="2026-12-24") | {"freeway": {"count": 0}, "taipei": {"count": 0}}
    tw_limits.write_data(shipped, self.shipped)
    found = tw_limits.newest_data()
    assert found == {"version": tw_limits.VERSION, "built": "2026-12-24", "provincial": shipped["provincial"], "freeway": updated["freeway"],
                     "cameras": updated["cameras"], "taipei": updated["taipei"], "mobile_ntpc": {}, "mobile_taichung": {}, "mobile_hsinchu": {},
                     "enforcement": {"lists": {}, "count": 0, "date": ""}}
    drive = TwLimits()
    drive.refresh()
    assert set(drive.roads) == {"台3", "國1"} and drive.streets == {"市民大道": 60} and drive.built == "2026-12-24"

  def test_newest_of_each_list(self):
    def one(date, *ways, form=1):
      return {"list": [[24900000, 121200000, 2, 50, way, "", 0, 0, "中正路口"] for way in ways], "date": date, "form": form}
    lists = {"enforcement": {"lists": {"keelung": one("2026-12-20", 1), "yilan": one("2026-12-20", 2, 3), "taipei": one("2026-12-20", 9)}, "count": 4}}
    shipped = {"keelung": one("2026-12-01", 4), "yilan": one("2026-12-24", 5), "sections": one("2026-12-24", 6, 7, 8), "taipei": one("2026-01-01", 10, form=2)}
    tw_limits.write_data(data(built="2026-12-20") | lists, self.installed)
    tw_limits.write_data(data(built="2026-12-24") | {"enforcement": {"lists": shipped, "count": 5}}, self.shipped)
    found = (tw_limits.newest_data() or {})["enforcement"]
    assert found == {"lists": {"keelung": one("2026-12-20", 1), "yilan": shipped["yilan"], "sections": shipped["sections"], "taipei": shipped["taipei"]},
                     "count": 6, "date": "2026-12-24"}
    # an update from before there were any; one that isn't whole
    for group in ({}, {"count": 0}, {"lists": None}, {"lists": {"keelung": None, "yilan": {"date": "2099-01-01"}}}):
      tw_limits.write_data(data(built="2026-12-20") | ({"enforcement": group} if group else {}), self.installed)
      assert (tw_limits.newest_data() or {})["enforcement"]["lists"] == shipped, group

  def test_rows_that_cant_be_used(self):
    # newer than the shipped ones, valid JSON, and not rows: the shipped ones are used. Of ENFORCEMENT only that list
    ticket, camera_row = [24900000, 121200000, 2, 50, 0, "", 0, 0, "中正路口"], [24900000, 121200000, 50, 0, "", 0, 0, "中正路1號"]
    mobile_row = ["台3", 100, 1, 50, 24900000, 121200000, 0, "", "台3線0.1K"]

    def groups(date, **changed):
      return data(built=date) | {"cameras": {"list": [camera_row], "more": [], "count": 1, "date": date},
                                 "mobile_ntpc": {"list": [mobile_row], "count": 1, "date": date},
                                 "enforcement": {"lists": {name: {"list": [ticket], "date": date, "form": 1} for name in ("keelung", "yilan")},
                                                 "count": 2}} | changed
    shipped = groups("2026-12-01")
    tw_limits.write_data(shipped, self.shipped)
    for rows in ([ticket[:-1]], [[*ticket[:2], "2", *ticket[3:]]], [[None, *ticket[1:]]], [[24.9, *ticket[1:]]], [{}], {"a": 1}, "x",
                 [[35000000, 139000000, *ticket[2:]]],
                 [[*ticket[:3], 52, *ticket[4:]]], [ticket, [True, *ticket[1:]]]):
      bad = groups("2026-12-20", enforcement={"lists": {"keelung": {"list": rows, "date": "2026-12-20", "form": 1},
                                                        "yilan": {"list": [ticket, ticket], "date": "2026-12-20", "form": 1}}, "count": 2})
      tw_limits.write_data(bad, self.installed)
      found = tw_limits.newest_data() or {}
      assert found["enforcement"]["lists"] == {"keelung": shipped["enforcement"]["lists"]["keelung"], "yilan": bad["enforcement"]["lists"]["yilan"]}, rows
    for name, row in (("cameras", [*camera_row[:-1], None]), ("cameras", [*camera_row[:2], 500, *camera_row[3:]]), ("mobile_ntpc", mobile_row[1:])):
      for which in ("list", "more") if name == "cameras" else ("list",):
        tw_limits.write_data(groups("2026-12-20", **{name: {"list": [], which: [row], "count": 1, "date": "2026-12-20"}}), self.installed)
        found = tw_limits.newest_data() or {}
        assert found[name] == shipped[name] and found["enforcement"]["date"] == "2026-12-20", (name, row)
    # and the shipped data itself has none
    real = tw_limits.read_data(os.path.join(os.path.dirname(tw_limits.__file__), "tw_limits.json.gz")) or {}
    assert tw_limits.sound(real) == real and len(real["cameras"]["list"]) > 1000

  def test_the_shipped_data_rather_than_none(self):
    # newer roads or streets that aren't: the shipped ones. What the check doesn't see and can't be loaded: the shipped data, all of it
    good = data({"台3": road([(0, 60, 0)])}, streets={"市民大道": 60}, built="2026-12-01")
    tw_limits.write_data(good, self.shipped)
    for bad in ({"line": 5}, {}, road() | {"up": [[0, "x", 0]]}, road() | {"down": [[0, 52, 0]]}, road() | {"up": None}, None,
                road() | {"line": [[[0, 1.5, 2]]]}):
      for name, route in (("provincial", "台9"), ("freeway", "國1")):
        tw_limits.write_data(data(built="2026-12-20") | {name: {"count": 1, "date": "2026-12-20", "routes": {route: bad}}}, self.installed)
        found = TwLimits()
        found.refresh()
        assert set(found.roads) == {"台3"}, (name, bad)
    for streets in ({"市民大道": "60"}, {"市民大道": 61}, ["市民大道"]):
      tw_limits.write_data(data(built="2026-12-20") | {"taipei": {"count": 1, "date": "2026-12-20", "streets": streets}}, self.installed)
      assert (tw_limits.newest_data() or {})["taipei"] == good["taipei"], streets
    broken = data({"台9": road()}, built="2026-12-20")
    broken["cameras"] |= {"by_place": 5}
    tw_limits.write_data(broken, self.installed)
    found = TwLimits()
    found.refresh()
    assert found.built == "2026-12-01" and set(found.roads) == {"台3"}
    tw_limits.write_data(broken, self.shipped)  # nor that: none, not half of it
    found = TwLimits()
    found.refresh()
    assert not found.roads and not found.cells and not found.tickets and found.built == ""

  def test_an_empty_group_isnt_newer(self):
    # an update that left one with nothing in it, but a date: the shipped one's limits stayed away
    shipped = data({"台3": road([(0, 60, 0)])}, built="2026-12-01")
    tw_limits.write_data(shipped, self.shipped)
    for empty in ({"count": 11524, "date": "2026-12-20", "routes": {}}, {"count": 0, "date": "2099-01-01"}, {"count": 0}):
      tw_limits.write_data(data(built="2026-12-20") | {"provincial": empty}, self.installed)
      assert (tw_limits.newest_data() or {})["provincial"] == shipped["provincial"], empty

  def test_a_date_to_come(self):
    # nothing would ever be newer: the shipped data's is, and of a list too. Not looked at while the device doesn't know what day it is
    def one(date, way):
      return {"list": [[24900000, 121200000, 2, 50, way, "", 0, 0, "中正路口"]], "date": date, "form": 1}
    shipped = data(streets={"市民大道": 60}, built="2026-12-01") | {"enforcement": {"lists": {"keelung": one("2026-12-01", 1)}, "count": 1}}
    tw_limits.write_data(shipped, self.shipped)
    for clock, date, kept in ((True, "9999-12-31", False), (True, "2099-01-01", False), (True, "20261220", False), (True, "2026-12-20", True),
                              (False, "9999-12-31", False), (False, "2026-12-20", True)):
      updated = data(streets={"市民大道": 70}, built=date) | {"enforcement": {"lists": {"keelung": one(date, 2)}, "count": 1}}
      tw_limits.write_data(updated, self.installed)
      with mock.patch.object(tw_limits, "system_time_valid", return_value=clock), \
           mock.patch.object(tw_limits, "datetime", datetime if clock else SimpleNamespace(date=SimpleNamespace(today=lambda: datetime.date(1970, 1, 2)))):
        found = tw_limits.newest_data() or {}
      assert found["taipei"] == (updated if kept else shipped)["taipei"], (clock, date)
      assert found["enforcement"]["lists"]["keelung"]["list"][0][4] == (2 if kept else 1), (clock, date)
      assert found["built"] == (date if kept else "2026-12-01"), (clock, date)

  def test_too_much(self):
    # what the car can't look through several times a second isn't used, whatever file it's from
    ticket, camera_row = [24900000, 121200000, 2, 50, 0, "", 0, 0, "中正路口"], [24900000, 121200000, 50, 0, "", 0, 0, "中正路1號"]
    most = check.MAX_ROWS
    for name, group, fits in (("enforcement", {"list": [ticket] * most["enforcement"]}, True),
                              ("enforcement", {"list": [ticket] * (most["enforcement"] + 1)}, False),
                              ("cameras", {"list": [], "more": [camera_row] * (most["cameras"] + 1)}, False),
                              ("enforcement", {"list": [[*ticket[:-1], "路" * (check.MAX_TEXT + 1)]]}, False),
                              ("taipei", {"streets": {f"{n}路": 50 for n in range(check.MAX_STREETS + 1)}}, False),
                              ("provincial", {"routes": {f"台{n}": road() for n in range(check.MAX_ROADS)}}, True),
                              ("provincial", {"routes": {f"台{n}": road() for n in range(check.MAX_ROADS + 1)}}, False),
                              ("freeway", {"routes": {"國1": road(line=[[point(m) for m in range(check.MAX_POINTS + 1)]])}}, False),
                              ("freeway", {"routes": {"國1": road(up=[(m, 60, 0) for m in range(check.MAX_ROAD_LIMITS + 1)])}}, False)):
      assert (check.shape_problem(name, group) is None) == fits, name

  def test_read_again_while_driving(self):
    # the new data is read in a thread, with the old one in use until then. What was ahead, passed and measured goes on: the same cameras
    # have the same ids, whatever else came before them
    lines = {"台3": road([(0, 60, 0)])}
    ahead, passed, stretch = camera(6000, 60, 0, "台3", address="台3線6K"), camera(4900, 60, 0, "台3", address="台3線4.9K"), \
      camera(3000, 60, 0, "台3", (3000, 9000), "台3線3K至9K(區間測速)")
    mobile = {"mobile_ntpc": {"list": [["台3", 7000, 1, 50, 0, 0, 0, "", "台3線7K"]], "count": 1, "date": "2026-12-01"}}
    street = [round(at(5200)[0] * 1e6), round(at(5200)[1] * 1e6), 2, 0, -1, "", 0, 0, "中正路與中山路口"]
    tickets = {"enforcement": {"lists": {"keelung": {"list": [street], "date": "2026-12-01", "form": 1}}, "count": 1}}
    tw_limits.write_data(data(lines, cameras=[stretch, passed, ahead], built="2026-12-01") | mobile | tickets, self.shipped)
    found = TwLimits()
    found.refresh()

    def seen():
      way = Way("3", "primary", "中正路")
      found.update(1., *at(5000), NORTH, 4., way)
      return {(f.spot.id, round(f.distance)) for f in (*found.cameras(*at(5000), NORTH, way), *found.tickets_near(*at(5000), NORTH, way))}
    before = seen()
    assert len(before) == 5 and len({n for n, _ in before}) == 5 and all(0 < n < 2 ** 31 for n, _ in before)
    here = found.here[1:] if found.here is not None else None

    more = [camera(100 * n, 60, 0, "台3", address=f"台3線{n / 10}K") for n in range(5, 9)]
    another = [*street[:4], 90, *street[5:-1], "中山路與中正路口"]
    others = {"enforcement": {"lists": {"keelung": {"list": [another, street], "date": "2026-12-20", "form": 1}}, "count": 2}}
    place = found.places[found.tickets_near(*at(5000), NORTH, Way("3", "primary", "中正路"))[0].spot.id]
    tw_limits.write_data(data(lines | {"台1": road()}, cameras=[*more, stretch, passed, ahead], built="2026-12-20") | mobile | others, self.installed)
    go, read = threading.Event(), limits.newest_data

    def slowly():
      go.wait(10.)
      return read()
    with mock.patch.object(limits, "newest_data", slowly):
      found.refresh()
      found.refresh()
      assert found.built == "2026-12-01" and seen() == before
      go.set()
      assert found._reading is not None
      found._reading[0].join(10.)
      found.refresh()
    assert found.built == "2026-12-20" and set(found.roads) == {"台1", "台3"} and found.here is not None and found.here[1:] == here
    assert found.here[0] is found.road is found.roads["台3"] and before <= seen()
    # the crossing is the one it was, whose tickets were told of, whichever of them comes first now
    assert {f.spot.place for f in found.tickets_near(*at(5000), NORTH, Way("3", "primary", "中正路"))} == {place}
    found.refresh()
    assert found._reading is None
    # a road that isn't in it any more
    tw_limits.write_data(data({"台1": road()}, cameras=[ahead], built="2026-12-22"), self.installed)
    tw_limits.write_data(data({"台1": road()}, cameras=[ahead], built="2026-12-22"), self.shipped)
    found.refresh()
    assert found._reading is not None
    found._reading[0].join(10.)
    found.refresh()
    assert found.built == "2026-12-22" and found.road is None and found.here is None and found.go_on(1.) is None

  def test_a_crossing_that_is_two_now(self):
    # each has a place of its own: what's told of the one doesn't keep the other one quiet. And one alone is the place's it was of
    lat, lon = (round(value * 1e6) for value in at(5200))
    a, a_too, b = ([lat + d, lon, 2, 0, -1, "", 0, 0, name] for d, name in ((0, "中正路與中山路口"), (90, "中山路與中正路口"), (3000, "中正路與民生路口")))

    def places(found, *rows):
      found.load(data() | {"enforcement": {"lists": {"keelung": {"list": [list(row) for row in rows], "date": "2026-12-20", "form": 1}}, "count": 1}})
      return {ticket.address: ticket.spot.place or ticket.spot.id for tickets in found.tickets.values() for ticket in tickets}
    for order in itertools.permutations((a, a_too, b)):
      found = TwLimits()
      first = places(found, a, a_too, b)
      assert len(set(first.values())) == 2 and places(found, *order) == first, order
      found.places = dict.fromkeys(found.places, 8)  # as if all had been of one place
      both = places(found, *order)
      assert sorted(set(both.values()))[0] == 8 and len(set(both.values())) == 2 and both[a[8]] == both[a_too[8]] != both[b[8]], order
    found = TwLimits()
    # the one read first keeps the place's: that's the other one's own id, who can't have it then
    found = TwLimits()
    ids = places(found, a, b)
    found.places = dict.fromkeys(ids.values(), ids[a[8]])
    split = places(found, b, a)
    assert split[b[8]] == ids[a[8]] != split[a[8]], split
    found = TwLimits()
    alone = places(found, a)[a[8]]
    assert places(found, a_too, a) == {a[8]: alone, a_too[8]: alone} and places(found, a_too) == {a_too[8]: alone}

  def test_a_stretch_whose_limit_isnt_said(self):
    # the road's there: the average was told to be too high whatever it was
    for limits_, said in (([(0, 60, 0)], 60), ([(0, 60, 0), (2000, 40, 0)], 40), ([], 0)):
      row = [*camera(3000, 60, 0, "台3", (3000, 9000), "台3線3K至9K(區間測速)")]
      ticket = [row[0], row[1], 1, 0, -1, "台3", 3000, 9000, "台3線3K至9K(區間測速)"]
      found = TwLimits()
      found.load(data({"台3": road(limits_)}, cameras=[]) | {"enforcement": {"lists": {"keelung": {"list": [ticket], "date": "2026-12-20", "form": 1}}}})
      spots = {(up, spot.limit, spot.length) for up in (True, False) for _, spot in found.roads["台3"].spots[up]}
      assert {limit for up, limit, _ in spots if up} == {said} and {length for *_, length in spots} == {6000.}, spots

  def test_only_when_changed(self):
    tw_limits.write_data(data(), self.shipped)
    found = TwLimits()
    found.refresh()
    with mock.patch.object(limits, "newest_data") as read:
      found.refresh()
    read.assert_not_called()

  def test_cameras_read_anew(self):
    # the shipped cameras say more than the ones an older version made of a newer file; not when that's what this one made
    shipped, updated = data(cameras=[camera(1, 50, 0)], built="2026-12-01"), data(cameras=[camera(2, 50, 0)], built="2026-12-20")
    shipped["cameras"]["form"] = 2
    tw_limits.write_data(shipped, self.shipped)
    for form, newest in ((None, 1), (1, 1), (2, 2), ("2", 1), (True, 1)):
      updated["cameras"].pop("form", None)
      if form is not None:
        updated["cameras"]["form"] = form
      tw_limits.write_data(updated, self.installed)
      found = tw_limits.newest_data() or {}
      assert found["cameras"]["list"] == [list(camera(newest, 50, 0))] and found["taipei"]["date"] == "2026-12-20", form

  def test_bad_files(self):
    # cut short, another version's, not the data, or with something in it that can't be used: the shipped one, or none
    tw_limits.write_data(data(built="2026-12-01"), self.shipped)
    good = gzip.compress(json.dumps(data(built="2027-01-01")).encode())
    for raw in (b"", b"<html>", good[:len(good) // 2], gzip.compress(b"[]"), gzip.compress(json.dumps(data() | {"version": 99}).encode()),
                gzip.compress(json.dumps(data() | {"cameras": None}).encode())):
      Path(self.installed).write_bytes(raw)
      assert (tw_limits.newest_data() or {}).get("built") == "2026-12-01", raw[:20]
    broken = data({"台3": {"line": [[[0, "x", 1]]], "up": [], "down": []}}, built="2027-01-01")
    tw_limits.write_data(broken, self.installed)
    found = TwLimits()
    found.refresh()
    assert not found.roads and found.update(1., LAT, LON, NORTH, 4., Way("3", "primary")) == limits.NO_LIMIT


class TestWarnings(OpenpilotTestCase):
  """the cameras to warn of, whatever the limits are"""
  def test_on_a_road(self):
    # the same limit as the sign's, on its own way or both, with what's known of a stretch
    cameras = [camera(5000, 60, 0, "台3"), camera(8000, 60, BOTH_WAYS, "台3"),
               camera(12000, 50, BOTH_WAYS_UNKNOWN, "台3", (12000, 14000), "台3線12K至14K(區間測速)")]
    drive = Drive(data({"台3": road(up=[(0, 60, 0)], down=[(20000, 60, 0)])}, cameras=cameras))
    assert drive.cameras(4000) == [(60, 1000, False, 0)]
    assert drive.cameras(3010) == [(60, 1990, False, 0)] and drive.cameras(2990) == [] and drive.cameras(5010) == []
    assert drive.cameras(7400) == [(60, 600, False, 0)] and drive.cameras(11500) == [(50, 500, True, 2000)]
    drive.limits.reset()  # southwards: the stretch starts at its other end
    assert drive.cameras(14500, SOUTH) == [(50, 500, True, 2000)] and drive.cameras(12500, SOUTH) == []
    assert drive.cameras(8300, SOUTH) == [(60, 300, False, 0)] and drive.cameras(5500, SOUTH) == []

  def test_whose_it_is(self):
    three = {"台3": road(up=[(0, 60, 0)])}
    # a mountain road's line is straight between its posts, but a camera far from it is another road's
    assert Drive(data(three, cameras=[camera(5000, 60, 0, "台3", aside=120.)])).cameras(4800) == [(60, 200, False, 0)]
    assert Drive(data(three, cameras=[camera(5000, 60, 0, "台3", aside=160.)])).cameras(4800) == []
    # a crossing named after another street: that one's, unless it looks along this road
    for heading, warned in ((0, True), (BOTH_WAYS, True), (40, False), (90, False), (BOTH_WAYS + 90, False), (BOTH_WAYS_UNKNOWN, False)):
      drive = Drive(data(three, cameras=[camera(5000, 50, heading, "台3", address="中正路與台3線路口")]))
      assert bool(drive.cameras(4800)) == warned, heading
      drive = Drive(data(three, cameras=[camera(5000, 50, heading, "台3", address="台3線與中正路口")]))
      assert bool(drive.cameras(4800)) == (heading not in (90,)), heading
    # and on its own street it's that street's camera
    drive = Drive(data(three, cameras=[camera(5000, 50, BOTH_WAYS, "台3", address="中正路與台3線路口", aside=160.)]))
    assert drive.cameras(4800, way=Way("", "secondary", "中正路"), aside=160.) == [(50, 200, False, 0)]
    assert drive.at(4900, way=Way("", "secondary", "中正路"), aside=160.)[0] == 0  # its limit may be the road's: only warned of
    # its kilometres aren't this road's: just its own place, of a stretch whose end isn't known
    drive = Drive(data(three, cameras=[camera(5000, 50, 0, "台3", (9000, 11000), "台3線9K至11K(區間測速)")]))
    assert drive.cameras(4800) == [(50, 200, True, 0)] and drive.cameras(8800) == []

  def test_the_one_warned_of(self):
    # its place in the lists 36 m off its street (中興橋's): seen from far, and not from 90 m on. Warned of already, it stays till it's passed
    drive = Drive(data(cameras=[camera(5000, 50, 0, address="中正路", aside=36.)]))
    street = Way("", "secondary", "中正路")
    def seen(m, warned, way=street, aside=0.):
      return [round(f.distance) for f in drive.limits.cameras(*at(m, aside), NORTH, way, warned=warned)]
    (spot,) = [f.spot for f in drive.limits.cameras(*at(4500), NORTH, street)]
    assert seen(4500, 0) == [500] and seen(4950, 0) == [] and seen(4950, spot.id) == [50] and seen(4980, spot.id) == [20]
    assert seen(4950, spot.id + 1) == []
    # by its road's number too
    road, numbered = Way("3", "primary"), Drive(data(cameras=[camera(5000, 50, 0, "台3", address="某某橋", aside=36.)])).limits
    (there,) = [f.spot for f in numbered.cameras(*at(4500), NORTH, road)]
    assert [[round(f.distance) for f in numbered.cameras(*at(4950), NORTH, road, warned=w)] for w in (0, there.id)] == [[], [50]]
    # one known by its place alone, not a street's name: a street beside it isn't its
    place = Drive(data(cameras=[camera(5000, 50, 0, address="某某橋", aside=40.)], by_place=["某某橋"])).limits
    (there,) = [f.spot for f in place.cameras(*at(4600), NORTH, street)]
    assert place.cameras(*at(4950), NORTH, street) == place.cameras(*at(4950), NORTH, street, warned=there.id) == []
    # not on another street, nor any further off
    assert seen(4950, spot.id, Way("", "secondary", "民生路")) == [] and seen(4950, spot.id, aside=-60.) == []

  def test_two_rows(self):
    # each way's row of a stretch, both saying both ways: one camera each way
    rows = [camera(m, 60, BOTH_WAYS_UNKNOWN, "台3", (6000, 9000), f"台3線{n}(區間測速)") for m, n in ((6000, "6K至9K"), (9000, "9K至6K"))]
    drive = Drive(data({"台3": road(up=[(0, 60, 0)], down=[(20000, 60, 0)])}, cameras=rows))
    assert drive.cameras(5500) == [(60, 500, True, 3000)]
    drive.limits.reset()
    assert drive.cameras(9500, SOUTH) == [(60, 500, True, 3000)]

  def test_side_road(self):
    # as the limits: an expressway's isn't its side road's
    drive = Drive(data({"台61": road(up=[(0, 90, 0)])}, cameras=[camera(5000, 90, 0, "台61")]))
    assert drive.cameras(4500, way=Way("61", "trunk")) == [(90, 500, False, 0)] and drive.cameras(4500, way=Way("61", "primary")) == []
    assert drive.cameras(4500, way=Way("61", "trunkLink")) == []

  def test_freeway(self):
    # 國道's, with and without its lines (there are none before the first update); the elevated 國道1號's is on that road alone
    more = [camera(5000, 100, 0, "國1", address="國道一號北向41公里"), camera(5200, 90, 0, "國1", address="國道一號五楊高架北向41公里", aside=20.)]
    for freeway in (None, {"國1": road(up=[(0, 100, 0)], length=300000)}):
      drive = Drive(data(None, freeway, more=more))
      assert drive.cameras(4600, way=Way("1", "motorway")) == [(100, 400, False, 0)], freeway
      assert drive.cameras(4800, way=Way("1甲", "motorway"), aside=15.) == [(90, 400, False, 0)], freeway
      assert drive.cameras(4600, way=Way("3", "motorway")) == [] and drive.cameras(4600, way=Way("1", "primary")) == [], freeway
      drive.limits.reset()
      assert drive.cameras(5400, SOUTH, way=Way("1", "motorway")) == [], freeway

  def test_on_a_street(self):
    way = Way("", "secondary", "中正路一段", 50 * KPH)
    drive = Drive(data(cameras=[camera(1000, 50, 0, address="中正路一段100號前"), camera(1400, 50, 180, address="中正路300號前"),
                                camera(1500, 60, 0, address="中山路20號前", aside=5.), camera(1600, 50, 0, address="自強路(區間測速)")]))
    assert drive.cameras(700, way=way) == [(50, 300, False, 0)]
    # as far as it goes from any place in the grid the cameras are kept in, and no further
    east_deg = 1 / (M_PER_DEG * math.cos(math.radians(24.9)))
    for east, north, heading, (m, there) in itertools.product(range(0, 500, 100), range(0, 600, 100), range(0, 360, 90), ((790., True), (810., False))):
      lat, lon = 24.9 + north / M_PER_DEG, 121.2 + east * east_deg
      x, y = m * math.sin(math.radians(heading)), m * math.cos(math.radians(heading))
      found = TwLimits()
      found.load(data(cameras=[(round((lat + y / M_PER_DEG) * 1e6), round((lon + x * east_deg) * 1e6), 50, heading, "", 0, 0, "中正路9號前")]))
      assert bool(found.cameras(lat, lon, heading, way)) == there, (east, north, heading, m)
    assert drive.cameras(700, way=way, aside=50.) == [(50, 300, False, 0)] and drive.cameras(900, way=way, aside=50.) == []  # the street may bend
    assert drive.cameras(1200, way=way) == [] and drive.cameras(1200, way=Way("", "secondary", "中山路")) == [(60, 300, False, 0)]
    assert drive.cameras(1300, way=Way("", "secondary", "自強路")) == [(50, 300, True, 0)]
    # a 省道's street in a town: the camera's address has the street's name
    drive = Drive(data({"台3": road(up=[(0, 50, 0)])}, cameras=[camera(1000, 50, 0, address="中豐路5號前")]))
    assert drive.cameras(700, way=Way("3", "primary", "中豐路")) == [(50, 300, False, 0)] and drive.cameras(700) == []

  def test_what_its_street_is_called(self):
    for address, way, warned in (
      # 縣道 and 鄉道 have a number in the address, and a name on the map or none
      ("185線41.88K赤心橋", Way("185", "secondary", "沿山路一段"), True), ("縣道203線池東段30.4K", Way("203", "secondary"), True),
      ("北港鎮145縣道40k+750m處", Way("145", "secondary"), True), ("虎尾鎮145乙縣道", Way("145乙", "tertiary"), True),
      ("內門區市道182號28.9K", Way("182", "primary", "南屏公路"), True), ("182市道28.5公里", Way("182", "primary"), True),
      ("田中鎮縣141線13.3公里南下", Way("縣道141", "secondary"), True), ("桃118縣道52.5K處", Way("118", "secondary"), True),
      ("屏75線3.9K", Way("屏75", "tertiary"), True), ("麥寮鄉雲2-1鄉道", Way("雲2-1", "tertiary"), True),
      ("澎14號南寮村121號旁", Way("澎14", "tertiary"), True),
      ("東石鄉168線157線", Way("168;157", "secondary"), True), ("宜22線6k錦草段西向", Way("宜22", "tertiary", "溪濱路二段"), True),
      # another's, a house's, a ramp's
      ("185線41.88K", Way("187", "secondary"), False), ("145線", Way("145乙", "secondary"), False), ("145乙線", Way("145", "secondary"), False),
      ("屏75線3.9K", Way("高75", "tertiary"), False), ("屏75線3.9K", Way("75", "tertiary"), False), ("中正路185號前", Way("185", "secondary"), False),
      ("中山路1.185線", Way("185", "secondary"), False), ("185線41.88K", Way("185", "secondaryLink"), False),
      # an elevated or a fast one by less than its name, not the street under it
      ("水源快道路往南(景福匝道口)", Way("", "trunk", "水源快速道路"), True), ("水源快道路往南(景福匝道口)", Way("", "secondary", "水源路"), False),
      ("市民高架道下光復南路", Way("", "trunk", "市民大道高架道路"), True), ("市民高架道下光復南路", Way("", "primary", "市民大道三段"), False),
      ("基隆高架道下敦化南路段", Way("", "trunk", "基隆路高架道路"), True), ("新生北路高架道民族東路入口", Way("", "trunk", "新生高架道路"), True),
      ("建國北路100號", Way("", "trunk", "建國快速道路"), False), ("快速道路5號", Way("", "trunk", "快速道路"), True),
      ("信二、義一路口", Way("", "secondary", "信二路"), True), ("信二、義一路口", Way("", "secondary", "信三路"), False),
      ("中正路5號", Way("", "secondary", "路"), False)):
      drive = Drive(data(cameras=[camera(1000, 50, 0, address=address)]))
      assert bool(drive.cameras(700, way=way)) == warned, (address, way)
      assert (drive.at(1000, way=way)[0] == 50) == warned, (address, way)
    # its limit isn't kept on another street without a name
    drive = Drive(data(cameras=[camera(1000, 50, 0, address="185線41.88K")]))
    assert drive.at(1000, way=Way("185", "secondary"))[0] == 50 and drive.at(1100, way=Way("185", "secondary"))[0] == 50
    assert drive.at(1104, way=Way("", "tertiary"))[0] == 0

  def test_which_way_roughly(self):
    # 往南 of a road to the west: the nearer way; both of one straight across. Its limit only where it's said well
    way = Way("", "secondary", "中正路")
    for address, off, warned, limit in (
      ("中正路100號前", 55, True, 50), ("中正路100號前", 75, True, 0), ("中正路100號前", 95, True, 0), ("中正路100號前", 105, False, 0),
      ("中正路與中正路26巷口", 95, True, 0), ("中正路100號前(中正路與中山路口)", 95, True, 0),
      ("中正路同安街口", 75, True, 0), ("中正路同安街口", 85, False, 0),  # a corner without 與
      ("中正路與中山路口", 55, True, 50), ("中正路與中山路口", 65, False, 0), ("中山路與中正路口", 25, True, 50), ("中山路與中正路口", 35, False, 0),
      ("建國高架道中正路上方", 55, True, 50), ("建國高架道中正路上方", 65, False, 0)):  # after another road's name
      drive = Drive(data(cameras=[camera(1000, 50, off, address=address)]))
      assert (bool(drive.cameras(700, way=way)), drive.at(1000, way=way)[0]) == (warned, limit), (address, off)
    both = Drive(data(cameras=[camera(1000, 50, BOTH_WAYS + 90, address="中正路100號前")]))
    assert both.cameras(700, way=way) and both.cameras(1300, SOUTH, way)
    lane = Drive(data(cameras=[camera(1000, 50, 75, address="中正路26巷口")]))  # the lane isn't what the camera's on
    assert lane.cameras(700, way=way) and not lane.cameras(700, way=Way("", "residential", "中正路26巷"))

  def test_how_far_behind(self):
    # those passed are told for a while, not all there are
    drive = Drive(data(cameras=[camera(1000, 50, 0, address="中正路5號")]))
    for m, there in ((1290, True), (1310, False)):
      assert bool(drive.limits.cameras(*at(m), NORTH, Way("", "secondary", "中正路"))) == there, m

  def test_by_place(self):
    address, way = "永春東路與益豐路口", Way("", "secondary", "永春路")
    for heading, going, aside, m, there in ((0, NORTH, 0., 700, True), (75, NORTH, 0., 700, True), (85, NORTH, 0., 700, False), (180, NORTH, 0., 700, False),
                                            (BOTH_WAYS_UNKNOWN, NORTH, 0., 700, True), (0, NORTH, 30., 980, True), (0, NORTH, 45., 980, False),
                                            (0, NORTH, 45., 700, True), (0, NORTH, 0., 510, True), (0, NORTH, 0., 490, False)):
      rows = [camera(1000, 50, heading, address=address)]
      drive = Drive(data(cameras=rows, by_place=[address]))
      assert bool(drive.cameras(m, going, way, aside=aside)) == there, (heading, aside, m)
      assert drive.at(m, going, way, aside=aside)[0] == 0  # not its limit
      assert Drive(data(cameras=rows)).cameras(m, going, way, aside=aside) == []
      assert Drive(data(cameras=rows, by_place=["中正路"])).cameras(m, going, way, aside=aside) == []
    drive = Drive(data(cameras=[camera(1000, 50, 0, address=address)], by_place=[address]))
    assert drive.cameras(700, way=Way("1", "motorway")) == [] and drive.cameras(700, way=Way("1", "motorwayLink")) == []
    # by its street's name further aside than others', and roughly its way
    named = Way("", "secondary", "永春東路")
    assert drive.cameras(990, way=named, aside=90.) and not drive.cameras(990, way=named, aside=110.) and drive.cameras(300, way=named)
    assert Drive(data(cameras=[camera(1000, 50, 95, address=address)], by_place=[address])).cameras(700, way=named)
    # one of a road, as well: whatever class its road is there, and a crossing's
    three = {"台61": road(up=[(0, 80, 0)])}
    rows = [camera(1000, 80, 0, "台61", address="台61線與苗11線口處")]
    assert Drive(data(three, cameras=rows)).cameras(700, way=Way("61", "primary")) == []
    assert Drive(data(three, cameras=rows, by_place=["台61線與苗11線口處"])).cameras(700, way=Way("61", "primary")) == [(80, 300, False, 0)]
    rows = [camera(1000, 60, 50, "台61", address="復安路口(台61線)與玉庫路")]
    assert Drive(data(three, cameras=[(*rows[0][:-1], "復安路與玉庫路口(台61線)")])).cameras(700, way=Way("61", "trunk")) == []
    assert Drive(data(three, cameras=[(*rows[0][:-1], "復安路與玉庫路口(台61線)")], by_place=["復安路與玉庫路口(台61線)"])).cameras(700, way=Way("61", "trunk"))

  def test_away_from_its_road(self):
    # at its address' kilometre, and where it's written, if a car there is on that road
    three = {"台3": road(up=[(0, 60, 0)], down=[(20000, 60, 0)])}
    for heading, going, m in ((0, NORTH, 7700), (180, SOUTH, 8300), (BOTH_WAYS_UNKNOWN, NORTH, 7700), (BOTH_WAYS_UNKNOWN, SOUTH, 8300)):
      drive = Drive(data(three, cameras=[camera(5000, 60, heading, "台3", address="台3線8公里", aside=900.)]))
      assert drive.cameras(m, going) == [(60, 300, False, 0)], heading
      drive.limits.reset()
      assert drive.cameras(5000 - 300 if going == NORTH else 5300, going, aside=900.) == [(60, 300, False, 0)], heading
    drive = Drive(data(three, cameras=[camera(5000, 60, 0, "台3", address="台3線8.0K", aside=900.)]))
    assert drive.cameras(7700) and drive.cameras(4700, way=Way("4", "primary"), aside=900.) == []
    drive.limits.reset()
    assert drive.cameras(8300, SOUTH) == []
    # one on its road is there alone, whatever its kilometre says
    rows = [camera(5000, 60, 0, "台3", address="台3線8公里")]
    for by_place in ([], ["台3線8公里"]):
      drive = Drive(data(three, cameras=rows, by_place=by_place))
      assert drive.cameras(4700) and drive.cameras(7700) == [], by_place
    for address in ("台3線中正橋", "台3線999公里", "中正路與台3線8公里路口"):  # no kilometre, none of the road's, another street's
      assert Drive(data(three, cameras=[camera(5000, 60, 0, "台3", address=address, aside=900.)])).cameras(7700) == [], address

  def test_the_elevated_freeway_by_name(self):
    # 國道1號's elevated road is "1甲" in some maps, "1" with its name in others
    more = [camera(5000, 100, 0, "國1", address="國道一號北向41公里"), camera(5200, 90, 0, "國1", address="國道一號五楊高架北向41公里")]
    drive = Drive(data(None, {"國1": road(up=[(0, 100, 0)], length=300000)}, more=more))
    assert drive.cameras(4600, way=Way("1", "motorway", "五股楊梅高架道路")) == [(90, 600, False, 0)]
    assert drive.cameras(4600, way=Way("1", "motorway", "中山高速公路")) == [(100, 400, False, 0)]

  def test_no_cameras(self):
    drive = Drive(data({"台3": road(up=[(0, 60, 0)])}))
    assert drive.cameras(1000) == [] and not drive.limits.has_cameras
    assert drive.limits.cameras(*at(1000), NORTH, Way()) == []


class TestShipped(OpenpilotTestCase):
  """the data that comes with this branch"""
  def test_cameras(self):
    shipped = tw_limits.read_data(tw_limits.SHIPPED_PATH) or {}
    assert shipped["cameras"]["form"] == build.CAMERAS_FORM and len(shipped["cameras"]["more"]) > 150
    found = TwLimits()
    found.load(shipped)
    assert found.has_cameras
    on_roads = [spot for r in found.roads.values() for up in (True, False) for _, spot in r.spots[up]]
    spots = on_roads + [c.spot for cell in found.cells.values() for c in cell]
    assert len(spots) > 2000
    for some in (on_roads, spots[len(on_roads):]):  # a few are both on their road and where they're written
      ids = [spot.id for spot in some]
      assert len(set(ids)) == len(ids) and min(ids) > 0
    stretches = [spot for spot in spots if spot.length and not spot.kinds]
    assert len(stretches) >= 50 and all(spot.section and 500 <= spot.length <= 13000 for spot in stretches)
    # 台64: eastwards the cameras at 10.4K and 20.2K, and the stretches from 21.4K and 25.2K; westwards the ones from 28.2K and 5.4K
    expressway = found.roads["台64"].spots
    for up, there in ((True, [(10400, 80, 0), (20200, 60, 0), (21400, 70, 1800), (25200, 70, 3000)]),
                      (False, [(-28200, 70, 3000), (-23000, 70, 0), (-9500, 80, 0), (-5400, 80, 3800)])):
      assert [(round(s, -2), spot.limit, spot.length) for s, spot in expressway[up] if not spot.mobile] == there

  def test_shipped(self):
    shipped = tw_limits.read_data(tw_limits.SHIPPED_PATH)
    assert shipped is not None
    assert len(shipped["provincial"]["routes"]) >= build.MIN_COUNTS["roads"] and shipped["provincial"]["count"] >= build.MIN_COUNTS["signs"]
    assert shipped["cameras"]["count"] == len(shipped["cameras"]["list"]) >= build.MIN_COUNTS["cameras"]
    found = TwLimits()
    found.load(shipped)
    segments = [s for r in found.roads.values() for up in (True, False) for s in r.segments[up]]
    assert len(segments) > 8000 and all(s.limit in build.LIMITS and s.start < s.end for s in segments)
    for r in found.roads.values():
      for up in (True, False):
        ends = [(s.start, s.end) for s in r.segments[up]]
        assert all(a[1] <= b[0] + 1e-6 for a, b in itertools.pairwise(ends)), r.name

  def test_taipei(self):
    # 羅斯福路 (二 to 五段: 50 by its signs for cars, Dec 2026), 中山北路五段, 忠孝西路 and 中華路 as the city's other streets, 承德路七段 and 大度路 more,
    # 仰德大道 less; 臺北大橋 as OSM has it
    found = TwLimits()
    found.load(tw_limits.read_data(tw_limits.SHIPPED_PATH) or {})
    for route, m, osm, want in (("台9", 2400, 0, 50), ("台9", 3300, 0, 50), ("台9", 4400, 60, 50), ("台9", 5300, 50, 50), ("台2甲", 34000, 0, 50),
                                ("台1", 900, 0, 50), ("台3", 1450, 0, 50), ("台2乙", 6900, 60, 60), ("台2乙", 9500, 70, 70), ("台2甲", 31000, 0, 40),
                                ("台2甲", 31800, 0, 40), ("台2甲", 27000, 0, 40), ("台1甲", 2900, 40, 40)):
      line = found.roads[route]
      lat, lon, heading = line.nearest_place(m)
      for up in (True, False):
        found.reset()
        limit = found.update(100., lat, lon, heading if up else heading + 180., 4., Way(route, "primary", "", osm * KPH))
        assert round(limit.limit / KPH) == want or (route, up) == ("台1甲", True), (route, m, up, limit)
        assert not limit.ahead or round(limit.ahead / KPH) != 40 or route == "台2甲", (route, m, up, limit)

  def test_taipei_bridge(self):
    # 臺北大橋 from 三重: its 40 is told of before the car's on it
    found = TwLimits()
    found.load(tw_limits.read_data(tw_limits.SHIPPED_PATH) or {})
    lat, lon, heading = found.roads["台1甲"].nearest_place(3600)
    limit = found.update(100., lat, lon, heading + 180., 4., Way("1甲", "primary", "臺北大橋", 50 * KPH, (40 * KPH, 300.)))
    assert (round(limit.limit / KPH), round(limit.ahead / KPH)) == (50, 40) and 200. < limit.ahead_distance < 260.

  def test_taipei_past_its_border(self):
    # a sign's own other limit has no room beside the city's 50 there (_taipei_signs): none has one. If this fails, see that the 50 is still
    # taken where OSM has it
    past = []
    for road in (tw_limits.read_data(tw_limits.SHIPPED_PATH) or {})["provincial"]["routes"].items():
      name = road[0]
      if name in limits.TAIPEI_ROADS:
        first, last = limits.TAIPEI_ROADS[name]
        line = limits.Road(*road, limits.SIGN_REACH, "sign")
        for up in (True, False):
          signs = road[1]["up" if up else "down"]
          past += [(name, up, *sign) for sign in line._taipei_signs(signs, up) if sign[0] in (first, last) and sign[1] < limits.TAIPEI_LIMIT]
    assert [(name, up, limit) for name, up, _, limit, _ in past] == [("台2甲", True, 40), ("台2甲", False, 40), ("台3", True, 40)], past
    assert all(other in (0, limits.TAIPEI_LIMIT) for *_, other in past), past

  def test_places(self):
    # 台61 at 觀音 (90), 台64 at 八里 (80), the 台3's 60 and 台7乙's 40 (區間測速) in 桃園 and 三峽
    found = TwLimits()
    found.load(tw_limits.read_data(tw_limits.SHIPPED_PATH) or {})
    for route, m, highway, limit in (("台61", 40000, "trunk", 90), ("台64", 5000, "trunk", 80), ("台7乙", 6000, "primary", 40)):
      place = found.roads[route]
      i = max(n for n in range(len(place.m0)) if place.m0[n] <= m)
      t = (m - place.m0[i]) / place.dm[i]
      lat, lon = place.lat0[i] + t * place.dlat[i], place.lon0[i] + t * place.dlon[i]
      _, _, heading = place.locate(lat, lon)
      found.reset()
      assert round(found.update(100., lat, lon, heading, 4., Way(route, highway)).limit / KPH) == limit, route
