"""TOP: the traffic ahead on Taiwan's freeways (top/mapd/freeway_traffic)"""
import gzip
import itertools
import json
import math
import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

import requests

from openpilot.cereal import custom, log
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.manager.process_config import managed_processes
from openpilot.top.mapd.freeway_traffic import ahead as ahead_module, sources, trafficd
from openpilot.top.mapd.freeway_traffic.ahead import CLOSED, Event, Item, Traffic, ahead
from openpilot.top.mapd.freeway_traffic.roads import Locator, Place, Position, Side, heading_difference, metres, network, road_of
from openpilot.top.mapd.freeway_traffic.sources import SourceError, Sources, wall_time, when

NOW = when("2026-10-21T13:00:00+08:00") or 0.
FEW_SECTIONS = mock.patch.object(sources, "MIN_SECTIONS", 0.)  # a few are enough here

# two of TDX's as they came (Oct 2026)
TDX_EVENTS = {"UpdateTime": "2026-10-21T12:58:00+08:00", "LiveEvents": [
  {"EventID": "1", "EventTitle": "壅塞事件", "Description": "國道一號 北向 41K+500 壅塞事件-出口壅塞", "EventType": 3, "EventSubType": 302,
   "LocationType": 2, "EffectiveTime": "2026-10-21T06:26:23+08:00",
   "Location": {"FreeExpressHighway": {"Road": "國道一號", "Direction": "北向", "StartKM": "41K+500", "EndKM": "41K+500", "Interchange": "林口",
                                       "Ramp": {"Direction": "北向", "EntryExit": "出口"}}},
   "Impact": {"Description": "無影響", "Severity": 0, "Regulations": [0], "BlockWay": 0, "BlockedLanes": "-1"}},
  {"EventID": "2", "EventTitle": "施工事件", "Description": "國道一號 南向 67K+500 施工事件-施工維護", "EventType": 2, "EventSubType": 298,
   "LocationType": 0, "EffectiveTime": "2026-10-21T09:26:23+08:00",
   "Location": {"FreeExpressHighway": {"Road": "國道一號", "Direction": "南向", "StartKM": "67K+500", "EndKM": "68K+500",
                                       "SectionStart": "幼獅", "SectionEnd": "楊梅"}},
   "Impact": {"Description": "部分阻斷交通", "Severity": 1, "Regulations": [2], "BlockWay": 1, "BlockedLanes": "2,RS"}}]}

SPEEDS_XML = """<?xml version="1.0" encoding="utf-8"?>
<LiveTrafficList xmlns="http://traffic.transportdata.tw/standard/traffic/schema/"><UpdateTime>2026-10-21T12:59:00+08:00</UpdateTime>
<LiveTraffics><LiveTraffic><SectionID>0001</SectionID><TravelTime>48</TravelTime><TravelSpeed>84</TravelSpeed><CongestionLevel>1</CongestionLevel>
<DataCollectTime>2026-10-21T12:58:00+08:00</DataCollectTime></LiveTraffic>
<LiveTraffic><SectionID>0003</SectionID><TravelSpeed>250</TravelSpeed><CongestionLevel>-1</CongestionLevel></LiveTraffic>
<LiveTraffic><SectionID>0005</SectionID><TravelSpeed>0</TravelSpeed><CongestionLevel>-99</CongestionLevel></LiveTraffic>
<LiveTraffic><SectionID>0007</SectionID><TravelSpeed>23</TravelSpeed><CongestionLevel>4</CongestionLevel>
<DataCollectTime>2026-10-21T12:40:00+08:00</DataCollectTime></LiveTraffic>
<LiveTraffic><SectionID>0009</SectionID><TravelSpeed>23</TravelSpeed><CongestionLevel>4</CongestionLevel></LiveTraffic></LiveTraffics></LiveTrafficList>"""

INCIDENT = {"time": "2026-10-21 12:59:00", "inc_type_name": "交通事故", "inc_name": "追撞事故", "inc_time": "2026-10-21 12:30:00", "incidentId": "7",
            "freewayId": "1", "expresswayId": "0", "directionId": "4", "inc_location": "145420", "from_milepost": "145420",
            "to_milepost": "145420", "interchange": "NA", "inc_blockage": "NA", "inc_end_time": "NA"}


def incidents(*changes: dict, children: bool = False) -> bytes:
  records = [{**INCIDENT, **c} for c in changes]
  if children:
    body = "".join("<Info>" + "".join(f"<{k}>{v}</{k}>" for k, v in r.items()) + "</Info>" for r in records)
  else:
    body = "".join("<Info " + " ".join(f'{k}="{v}"' for k, v in r.items()) + "/>" for r in records)
  return f'<?xml version="1.0" encoding="UTF-8"?><XML_Head updatetime="2026-10-21 12:59:00"><Infos>{body}</Infos></XML_Head>'.encode()


class TestRoads(unittest.TestCase):
  def test_the_shipped_table(self):
    roads = network()
    self.assertEqual({r for r, _ in roads.sides}, set(sources.ROADS))
    lengths = {"1": 373, "1H": 57, "2": 20, "3": 432, "5": 54, "6": 37, "10": 33}
    for (road, up), side in roads.sides.items():
      if road in lengths:
        self.assertAlmostEqual((side.high - side.low) / 1000., lengths[road], delta=1.5, msg=road)
      self.assertTrue(side.sections)
      for a, b in itertools.pairwise(side.line):
        self.assertGreater(b[0], a[0])  # the kilometres go up, and aren't fewer than the way between
        # and are about the way between: a few places have half a kilometre more or less (the posts', where the road was built anew)
        self.assertLess(metres(a[1:], b[1:]), (b[0] - a[0]) * 1.3 + 350., f"{road} {up} {a[0]}")
      for a, b, c in zip(side.line, side.line[1:], side.line[2:], strict=False):  # never back
        self.assertLess(heading_difference(bearing(a, b), bearing(b, c)), 45., f"{road} {up} {b[0]}")
      for s in side.sections:
        self.assertLess(s.low, s.high)
    self.assertEqual(len(roads.section_ids), sum(len(s.sections) for s in roads.sides.values()))
    self.assertGreater(len(roads.section_ids), 430)

  def test_kilometres_of_known_places(self):
    # 高速公路局's message signs and TDX's sections, their published kilometres (Nov 2026)
    roads = network()
    for road, up, lat, lon, m in KNOWN_PLACES:
      at, off, _ = roads.sides[road, up].locate(lat, lon)
      self.assertLess(off, 20., (road, m))
      self.assertAlmostEqual(at, m, delta=160.)
    section = next(s for s in roads.sides["5", True].sections if s.id == "0369")
    self.assertEqual((section.start, section.end), ("坪林交控", "頭城"))
    self.assertAlmostEqual(section.low, 14700., delta=100.)

  def test_place(self):
    side = Side("1", True, [[0, 24000000, 121000000], [1000, 24009000, 121000000], [3000, 24009000, 121020000]], [])
    for m, place in ((0., (24., 121.)), (500., (24.0045, 121.)), (1000., (24.009, 121.)), (2000., (24.009, 121.01)), (3000., (24.009, 121.02)),
                     (-50., (24., 121.)), (3050., (24.009, 121.02))):  # its ends, past them
      assert max(abs(a - b) for a, b in zip(side.place(m), place, strict=True)) < 1e-9, m

  def test_road_of(self):
    for ref, highway, name, road in (("1", "motorway", "", "1"), ("1甲", "motorway", "", "1H"), ("1;1甲", "motorway", "", "1H"), ("3甲", "motorway", "", "3A"),
                                     ("國道3號", "motorway", "", None), ("國3", "motorway", "", "3"), ("1", "motorway", "五楊高架道路", "1H"),
                                     ("1", "motorwayLink", "", None), ("1", "trunk", "", None), ("61", "trunk", "", None), ("", "motorway", "", None)):
      self.assertEqual(road_of(ref, highway, name), road, ref)


def bearing(a, b) -> float:
  return math.degrees(math.atan2((b[2] - a[2]) * math.cos(math.radians(a[1])), b[1] - a[1])) % 360.


def points_along(road: str, up: bool, start: float, end: float, step: float):
  """(m, Position) driving it"""
  side = network().sides[road, up]
  m = start
  while (m <= end) if up else (m >= end):
    i = next(i for i in range(1, len(side.line)) if side.line[i][0] >= m)
    (m0, lat0, lon0), (m1, lat1, lon1) = side.line[i - 1], side.line[i]
    t = (m - m0) / (m1 - m0)
    way = bearing(side.line[i - 1], side.line[i])
    yield m, Position(lat0 + t * (lat1 - lat0), lon0 + t * (lon1 - lon0), (way if up else way + 180.) % 360.)
    m += step if up else -step


class TestLocator(unittest.TestCase):
  def drive(self, locator, road, up, start, end, step=30., seen=True, known=True, mapd=None, now=0.):
    place = None
    for m, position in points_along(road, up, start, end, step):
      now += 1.
      place = locator.update(now, position if seen else None, known, road if mapd is None else mapd or None, step)
      if seen and known and mapd is None:
        self.assertEqual((place.road, place.up), (road, up))
        self.assertAlmostEqual(place.m, m, delta=20.)
    return now, place

  def test_both_ways_on_every_road(self):
    for (road, up), side in network().sides.items():
      ends = (side.low + 300., side.high - 300.) if up else (side.high - 300., side.low + 300.)
      self.drive(Locator(network()), road, up, *ends, step=900.)

  def test_through_the_long_tunnel(self):
    # 雪山隧道: 12.9 km without GPS
    locator = Locator(network())
    now, _ = self.drive(locator, "5", True, 14000., 15000.)
    now, place = self.drive(locator, "5", True, 15030., 28000., seen=False, now=now)
    self.assertAlmostEqual(place.m, 28000., delta=60.)
    _, place = self.drive(locator, "5", True, 28030., 29000., now=now)
    self.assertAlmostEqual(place.m, 29000., delta=30.)
    # and the other way, with another tunnel soon after
    north = Locator(network())
    now, _ = self.drive(north, "5", False, 30000., 29000.)
    now, place = self.drive(north, "5", False, 28970., 16000., seen=False, now=now)
    self.assertAlmostEqual(place.m, 16000., delta=60.)
    now, _ = self.drive(north, "5", False, 15970., 15000., now=now)
    _, place = self.drive(north, "5", False, 14970., 5000., seen=False, now=now)
    self.assertAlmostEqual(place.m, 5000., delta=60.)
    # but not for ever: the GPS is broken
    _, place = self.drive(locator, "5", True, 29000., 46000., seen=False)
    self.assertIsNone(place)

  def test_the_road_below_isnt_the_freeway(self):
    locator = Locator(network())
    _, place = self.drive(locator, "1", True, 60000., 61000., mapd="")  # mapd: on another road
    self.assertIsNone(place)
    _, place = self.drive(locator, "1", True, 60000., 61000., known=False)  # mapd doesn't know: not started by it
    self.assertIsNone(place)
    now, place = self.drive(locator, "1", True, 60000., 61000.)
    now, place = self.drive(locator, "1", True, 61030., 61200., known=False, now=now)  # but not lost by it
    self.assertAlmostEqual(place.m, 61200., delta=40.)
    now, place = self.drive(locator, "1", True, 61230., 61320., mapd="", now=now)  # a moment on a ramp by mistake
    self.assertAlmostEqual(place.m, 61320., delta=40.)
    now, place = self.drive(locator, "1", True, 61350., 61600., mapd="", now=now)  # off it
    self.assertIsNone(place)

  def test_the_wrong_way_or_none_yet(self):
    locator = Locator(network())
    _, position = next(points_along("3", False, 100000., 99000., 30.))
    self.assertIsNone(locator.update(1., Position(position.lat, position.lon, None), True, "3", 0.))  # not moved yet
    place = locator.update(2., position, True, "3", 0.)
    assert place is not None
    self.assertEqual((place.road, place.up), ("3", False))
    self.assertEqual(locator.update(3., Position(position.lat, position.lon, None), True, "3", 0.), place)
    self.assertIsNone(Locator(network()).update(1., Position(position.lat + 0.003, position.lon, position.heading), True, "3", 0.))  # 300 m from it
    across = Position(position.lat, position.lon, (position.heading + 90.) % 360.)
    self.assertIsNone(Locator(network()).update(1., across, True, "3", 0.))

  def test_the_elevated_road_runs_into_the_freeway(self):
    roads = network()
    place = Place("1H", True, 69000.)
    ahead_of = roads.sections_ahead(place)
    self.assertTrue(any(s.id in {x.id for x in roads.sides["1", True].sections} for s, _, _ in ahead_of))
    self.assertTrue(all(near >= 0. for _, near, _ in ahead_of))
    self.assertFalse(roads.on_the_way(place, "1", True, 60000.))  # under it
    self.assertTrue(roads.on_the_way(place, "1", True, 75000.))
    self.assertFalse(roads.on_the_way(place, "1", False, 75000.))
    self.assertFalse(roads.on_the_way(Place("1", True, 60000.), "1H", True, 65000.))
    locator = Locator(roads)
    now, _ = self.drive(locator, "1H", True, 69000., 70000.)
    for i in range(40):  # its end, without GPS
      place = locator.update(now + i, None, False, None, 30.) or place
    self.assertEqual(place.road, "1")


class TestAhead(unittest.TestCase):
  def setUp(self):
    self.roads = network()
    self.place = Place("1", True, 41500.)
    self.next = [s for s, _, _ in self.roads.sections_ahead(self.place)]

  def ahead(self, speeds=None, events=()):
    return ahead(self.roads, self.place, Traffic(speeds or {}, list(events)))

  def test_nothing_with_free_traffic(self):
    self.assertEqual(self.ahead({s.id: 60. for s in self.next}), [])
    self.assertEqual(self.ahead(), [])

  def test_a_queue_over_two_sections(self):
    second, third, fourth = self.next[1:4]
    speeds = {s.id: 90. for s in self.next} | {second.id: 20., third.id: 30.}
    item, = self.ahead(speeds)
    self.assertEqual((item.kind, item.place), ("jam", f"{second.start}–{third.end}"))
    self.assertAlmostEqual(item.distance, second.low - 41500.)
    self.assertAlmostEqual(item.length, third.high - second.low)
    hours = (second.high - second.low) / 20. + (third.high - third.low) / 30.
    self.assertAlmostEqual(item.speed, item.length / hours, delta=0.6)
    # a fast one between them: the nearest only
    item, = self.ahead(speeds | {third.id: 90., fourth.id: 30.})
    self.assertAlmostEqual(item.length, second.high - second.low)

  def test_in_the_queue(self):
    item, = self.ahead({self.next[0].id: 25.})
    self.assertEqual((item.kind, item.distance, item.speed), ("jam", 0., 25.))
    self.assertAlmostEqual(item.length, self.next[0].high - 41500.)

  def test_slow_then_jam_and_closed(self):
    a, b, c = self.next[:3]
    self.assertEqual({i.kind for i in self.ahead({a.id: 55., b.id: 22., c.id: CLOSED})}, {"slow", "jam", "closed"})
    self.assertEqual(self.ahead({b.id: 39.9})[0].kind, "jam")
    self.assertEqual(self.ahead({a.id: 40.})[0].kind, "slow")

  def test_too_far(self):
    far = next(s for s, near, _ in self.roads.sections_ahead(self.place) if near > ahead_module.RANGE["jam"])
    self.assertEqual(self.ahead({far.id: 20.}), [])

  def test_northbound(self):
    self.place = Place("1", False, 41500.)
    sections = self.roads.sections_ahead(self.place)
    self.assertLess(sections[1][0].high, 41500.)
    item, = self.ahead({sections[1][0].id: 20.})
    self.assertAlmostEqual(item.distance, 41500. - sections[1][0].high)
    accident = Event("accident", "1", False, 38000., 39000.)
    item, = self.ahead({}, [accident, Event("accident", "1", True, 41000., 41000.), Event("accident", "1", False, 43000., 43000.)])
    self.assertEqual((item.distance, item.length), (2500., 1000.))

  def test_events(self):
    def event(kind, low, high=None, road="1", up=True, **more):
      return Event(kind, road, up, low, low if high is None else high, **more)
    self.assertEqual([i.distance for i in self.ahead({}, [event("accident", 45000.), event("accident", 43500.)])], [2000.])  # the nearest of a kind
    self.assertEqual(self.ahead({}, [event("accident", 41500. - ahead_module.PASSED_M - 1.), event("accident", 43000., road="3"),
                                           event("roadwork", 41500. + ahead_module.RANGE["roadwork"] + 1.)]), [])
    item, = self.ahead({}, [event("roadwork", 40000., 42000., lanes="3,RS")])  # in it
    self.assertEqual(item, Item("roadwork", 0., 500., lanes="3,RS"))
    # the accident further away comes before the roadworks, those just ahead before one far away
    self.assertEqual([i.kind for i in self.ahead({}, [event("roadwork", 45000.), event("accident", 48000.)])], ["accident", "roadwork"])
    self.assertEqual([i.kind for i in self.ahead({}, [event("roadwork", 42000.), event("accident", 53000.)])], ["roadwork", "accident"])
    self.assertEqual(len(self.ahead({}, [event(k, 42000.) for k in ahead_module.RANGE])), ahead_module.MAX_ITEMS)

  def test_the_same_kinds_everywhere(self):
    self.assertEqual(set(ahead_module.RANGE), set(ahead_module.WEIGHT))
    self.assertEqual(set(ahead_module.RANGE), set(custom.FreewayTrafficTOP.Kind.schema.enumerants))


class TestParsing(unittest.TestCase):
  def test_tdx_events(self):
    updated, events = sources.parse_tdx_events(json.dumps(TDX_EVENTS).encode(), NOW)
    self.assertEqual(updated, when("2026-10-21T12:58:00+08:00"))
    self.assertEqual(events, [Event("exitJam", "1", False, 41500., 41500., "", "林口"), Event("roadwork", "1", True, 67500., 68500., "3,RS")])

  def tdx(self, **changes):
    e = json.loads(json.dumps(TDX_EVENTS["LiveEvents"][1]))
    for key, value in changes.items():
      highway = e["Location"]["FreeExpressHighway"]
      to = highway if key in highway else e["Impact"] if key in ("BlockedLanes", "Severity", "Regulations") else e
      to[key] = value
    return sources.tdx_event(e, NOW)

  def test_tdx_events_left_out(self):
    self.assertIsNotNone(self.tdx())
    for changes in ({"BlockedLanes": "-1"}, {"BlockedLanes": "RS"}, {"LocationType": 1}, {"Road": "台61線"}, {"Direction": ""}, {"StartKM": None},
                    {"ExpireTime": "2026-10-21T12:00:00+08:00"}, {"EffectiveTime": "2026-10-21T22:00:00+08:00"},
                    {"Description": "入口匝道施工"}, {"Description": "施工維護 已排除"}, {"EventTitle": "壅塞事件", "Description": "主線壅塞", "EventType": 3}):
      self.assertIsNone(self.tdx(**changes), changes)

  def test_tdx_kinds(self):
    for words, type_, kind in (("事故事件-追撞", 1, "accident"), ("異常事件-散落物", 8, "obstacle"), ("故障車", 8, "breakdown"), ("異常事件", 8, "other"),
                               ("天候事件-濃霧", 5, "weather"), ("災變事件", 6, "disaster"), ("交通管制", 4, "control"), ("", 1, "accident"), ("", None, None)):
      self.assertEqual(getattr(self.tdx(EventTitle="", Description=words, EventType=type_), "kind", None), kind, words)
    self.assertEqual(self.tdx(Severity=2).kind, "closed")
    self.assertEqual(self.tdx(Regulations=[1]).kind, "closed")
    self.assertEqual(self.tdx(BlockedLanes="999").kind, "closed")
    self.assertEqual(self.tdx(EventTitle="事故事件", Description="", BlockedLanes="-1").lanes, "")  # an accident beside the road is told
    self.assertEqual(self.tdx(EndKM="999K+0").high, 67500.)  # not a stretch that long

  def test_lanes(self):
    for value, lanes in (("2,RS", "3,RS"), ("RS,0,1,LS", "LS,1,2,RS"), ("-1", ""), ("999", "all"), ("255", None), ("", None), (None, None),
                         ("NA", None), (1, "2")):
      self.assertEqual(sources.lanes_blocked(value), lanes, value)

  def test_bureau_lanes(self):
    # a digit for each lane, not TDX's numbers: all 0 was taken for its lane 0, the inside one (Dec 2026)
    for value, lanes in (("0" * 20, ""), ("0", ""), ("01000000000000000000", None), ("0" * 19 + "1", None), ("NA", None), ("", None), (None, None)):
      self.assertEqual(sources.bureau_lanes_blocked(value), lanes, value)

    def told(type_, name, lanes):
      event = sources.bureau_event({**INCIDENT, "inc_type_name": type_, "inc_name": name, "inc_blockage": lanes})
      return [(e.kind, e.lanes) for e in event]
    none, one = "0" * 20, "01000000000000000000"
    self.assertEqual(told("天候事件", "濃霧", none), [("weather", "")])
    self.assertEqual(told("一般事件", "事故", none), [("accident", "")])
    self.assertEqual(told("一般事件", "事故", one), [("accident", "")])
    self.assertEqual(told("施工維護", "施工", one), [("roadwork", "")])
    self.assertEqual(told("交通管制", "車道管制", one), [("control", "")])
    for type_, name in (("施工維護", "施工"), ("交通管制", "車道管制")):  # beside the road
      self.assertEqual(told(type_, name, none), [])

  def test_the_shoulder_open(self):
    for name in ("開放路肩", "路肩開放通行"):
      for type_ in ("交通管制", "其他事件", ""):
        self.assertIsNone(sources.event_kind(f"{type_} {name}", 4), (type_, name))
      self.assertIsNone(self.tdx(EventTitle="交通管制事件", Description=name, EventType=4, BlockedLanes=""), name)
    # something else happened too
    self.assertEqual(sources.event_kind("施工事件 外側車道施工，開放路肩通行", 2), "roadwork")
    self.assertEqual(sources.event_kind("事故事件 開放路肩通行", 1), "accident")
    self.assertEqual(sources.event_kind("外側車道封閉 開放路肩通行", 4), "control")
    self.assertEqual(sources.event_kind("交通管制 路肩管制", 4), "control")

  @FEW_SECTIONS
  def test_speeds(self):
    updated, speeds = sources.parse_bureau_speeds(SPEEDS_XML.encode(), NOW)
    self.assertEqual(updated, when("2026-10-21T12:59:00+08:00"))
    # 0007's detector stopped 19 minutes before
    self.assertEqual(speeds, {"0001": 84., "0003": CLOSED, "0009": 23.})
    rows = [{"SectionID": "0001", "TravelSpeed": 84, "CongestionLevel": "1", "DataCollectTime": "2026-10-21T12:58:00+08:00"},
            {"SectionID": "0002", "TravelSpeed": 1e999, "CongestionLevel": "1"}, {"SectionID": "0003", "TravelSpeed": -1, "CongestionLevel": "-1"},
            {"SectionID": "0004", "TravelSpeed": 30, "CongestionLevel": "-99"}, {"SectionID": "0005", "TravelSpeed": 0, "CongestionLevel": "5"},
            {"SectionID": "0006", "TravelSpeed": 200, "CongestionLevel": "1"}]
    tdx = json.dumps({"SrcUpdateTime": "2026-10-21T12:59:00+08:00", "UpdateTime": "2026-10-21T13:00:00+08:00", "LiveTraffics": rows}).encode()
    self.assertEqual(sources.parse_tdx_speeds(tdx, NOW), (when("2026-10-21T12:59:00+08:00"), {"0001": 84., "0003": CLOSED}))

  def test_bureau_events(self):
    for children in (False, True):  # which of the two its file has isn't known here
      updated, events = sources.parse_bureau_events(incidents(
        {}, {"directionId": "6", "freewayId": "N1H", "inc_type_name": "施工", "inc_name": "路面整修"}, {"freewayId": "0"},
        {"inc_end_time": "2026-10-21 12:50:00"}, {"inc_type_name": "壅塞事件", "inc_name": "主線壅塞"}, {"freewayId": "N3K"}, {"directionId": "NA"},
        children=children), NOW)
      self.assertEqual(updated, when("2026-10-21T12:59:00+08:00"))
      self.assertEqual(events, [Event("accident", "1", False, 145420., 145420.), Event("roadwork", "1H", True, 145420., 145420.),
                                Event("roadwork", "1H", False, 145420., 145420.)])
    self.assertEqual(sources.parse_bureau_events(b'<XML_Head updatetime="2026-10-21 12:59:00"/>', NOW)[1], [])
    file = b'<XML_Head updatetime="2026-10-21 12:59:00"><Road freewayId="1"><Info freewayId="1" incidentId="7"/></Road></XML_Head>'
    self.assertEqual(sources.bureau_records(file), (when("2026-10-21T12:59:00+08:00"), [{"freewayId": "1", "incidentId": "7"}]))

  def test_too_few_sections(self):
    # a new file with hardly any speeds in it (or none: all of them unknown, or stopped) isn't free traffic
    ids = sorted(network().section_ids)
    least = math.ceil(0.2 * len(ids))
    def files(speeds: dict[str, int], level: str = "1") -> tuple[bytes, bytes]:
      rows = [{"SectionID": id_, "TravelSpeed": kph, "CongestionLevel": level} for id_, kph in speeds.items()]
      xml = "".join("<LiveTraffic>" + "".join(f"<{k}>{v}</{k}>" for k, v in r.items()) + "</LiveTraffic>" for r in rows)
      return (f"<L><UpdateTime>2026-10-21T12:59:00+08:00</UpdateTime>{xml}</L>".encode(),
              json.dumps({"UpdateTime": "2026-10-21T12:59:00+08:00", "LiveTraffics": rows}).encode())
    for parse, i in ((sources.parse_bureau_speeds, 0), (sources.parse_tdx_speeds, 1)):
      self.assertEqual(len(parse(files(dict.fromkeys(ids[:least], 90))[i], NOW)[1]), least)
      for few in (files(dict.fromkeys(ids[:least - 1], 90)), files(dict.fromkeys(ids, 0), "-99"),
                  files(dict.fromkeys([*ids[:least - 1], *(f"x{n}" for n in ids)], 90))):  # 快速公路's don't count
        with self.assertRaisesRegex(SourceError, f"of {len(ids)} sections"):
          parse(few[i], NOW)

  def test_not_the_files(self):
    page = b"<!DOCTYPE html><html><body>x</body></html>"
    bomb = b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY b "bbbb">]><LiveTrafficList>&b;</LiveTrafficList>'
    for parse in (sources.parse_bureau_speeds, sources.parse_bureau_events, sources.parse_tdx_speeds, sources.parse_tdx_events):
      for file in (page, bomb, b"", b"<html><body/></html>", b"<a><b/></a>", b"[1", b"{}", b'{"LiveTraffics": 3}', b"\xff\xfe\x00", b"null"):
        with self.assertRaises(SourceError, msg=(parse, file)):
          parse(file, NOW)


class Answers:
  """a requests.Session that answers by the address"""
  def __init__(self):
    self.answers: dict = {}
    self.asked: list[str] = []
    self.headers: dict = {}
    self.data: dict | None = None
    self.modified: dict[str, str] = {}

  def request(self, method, url, headers=None, data=None, **kwargs):
    assert kwargs["allow_redirects"] is False and all(kwargs["timeout"])
    key = "token" if "token" in url else ("tdx" if "transportdata" in url else "bureau") + (" events" if "vent" in url or "incident" in url else " speeds")
    self.asked.append(key)
    self.headers, self.data = headers or {}, data or self.data
    answer = self.answers.get(key, 404)
    if isinstance(answer, Exception):
      raise answer
    status, file = (answer, b"") if isinstance(answer, int) else (200, answer)
    response = mock.MagicMock(status_code=status)
    response.__enter__.return_value = response
    response.headers = {"Last-Modified": self.modified[key]} if key in self.modified else {}
    response.iter_content = lambda n: (file[i:i + n] for i in range(0, len(file), n))
    return response


class TestSources(unittest.TestCase):
  def setUp(self):
    self.wall, self.now, self.key = NOW, 1000., ("", "")
    for patch in (FEW_SECTIONS, mock.patch.object(sources, "wall_time", lambda: self.wall), mock.patch.object(sources.time, "monotonic", lambda: self.now)):
      patch.start()
      self.addCleanup(patch.stop)
    self.session = Answers()
    tdx_speeds = {"UpdateTime": "2026-10-21T12:59:00+08:00", "LiveTraffics": [{"SectionID": "0001", "TravelSpeed": 50}]}
    self.session.answers = {"bureau speeds": SPEEDS_XML.encode(), "bureau events": incidents({}),
                            "token": b'{"access_token": "abc", "expires_in": 86400}',
                            "tdx events": json.dumps(TDX_EVENTS).encode(), "tdx speeds": json.dumps(tdx_speeds).encode()}
    self.sources = Sources(lambda: self.key, cast(Any, self.session))

  def step(self, seconds=0.):
    self.wall += seconds
    self.now += seconds
    self.session.asked = []
    self.sources.update()
    speeds, events = self.sources.best(self.sources.speeds), self.sources.best(self.sources.events)
    return self.session.asked, speeds.source if speeds else None, events.source if events else None

  def test_without_a_key(self):
    self.assertEqual(self.step(), (["bureau speeds", "bureau events"], "freewayBureau", "freewayBureau"))
    self.assertEqual(self.step(1.)[0], [])
    self.assertEqual(self.step(sources.PERIOD_S)[0], ["bureau speeds", "bureau events"])
    self.assertNotIn("Authorization", self.session.headers)

  def test_with_a_key(self):
    self.key = ("id", "secret")
    self.assertEqual(self.step(), (["bureau speeds", "token", "tdx events"], "freewayBureau", "tdx"))
    self.assertEqual(self.session.headers["Authorization"], "Bearer abc")
    self.assertEqual(self.step(sources.PERIOD_S)[0], ["bureau speeds", "tdx events"])  # the token's still good

  def test_one_stands_in_for_the_other(self):
    self.key = ("id", "secret")
    self.session.answers["bureau speeds"] = requests.exceptions.ConnectionError()
    self.session.answers["tdx events"] = 500
    self.assertEqual(self.step(), (["bureau speeds", "token", "tdx speeds", "tdx events", "bureau events"], "tdx", "freewayBureau"))
    del self.session.answers["bureau speeds"]
    self.session.answers |= {"bureau speeds": SPEEDS_XML.encode(), "tdx events": json.dumps(TDX_EVENTS).encode()}
    self.assertEqual(self.step(sources.PERIOD_S)[1:], ("freewayBureau", "tdx"))  # and back

  def test_refused_isnt_asked_again_soon(self):
    self.session.answers["bureau speeds"] = 403
    self.step()
    self.assertNotIn("bureau speeds", self.step(sources.RETRY_MAX_S)[0])
    self.assertIn("bureau speeds", self.step(sources.REFUSED_S)[0])
    # an error: later each time, not that late
    self.session.answers["bureau speeds"] = 500
    gaps, last = [], None
    self.step(sources.REFUSED_S)
    last = self.now
    for _ in range(4000):
      if "bureau speeds" in self.step(1.)[0]:
        gaps.append(self.now - last)
        last = self.now
    self.assertEqual(gaps[:5], [120., 240., 480., 600., 600.])
    self.assertEqual(max(gaps), sources.RETRY_MAX_S)

  def test_another_key_is_tried_at_once(self):
    self.key = ("id", "wrong")
    self.session.answers["token"] = 401
    self.assertEqual(self.step(), (["bureau speeds", "token", "bureau events"], "freewayBureau", "freewayBureau"))
    self.assertEqual(self.sources.events[0].error, "HTTP 401")
    self.session.answers["token"] = b'{"access_token": "abc", "expires_in": 86400}'
    self.assertEqual(self.step(1.)[0], [])
    self.key = ("id", "right")
    self.assertEqual(self.step(1.), (["token", "tdx events"], "freewayBureau", "tdx"))
    self.key = ("another", "right")  # with a token that's still good
    self.assertEqual(self.step(1.)[0], ["token", "tdx events"])
    self.assertEqual(self.session.data, {"grant_type": "client_credentials", "client_id": "another", "client_secret": "right"})
    self.key = ("", "")  # taken away
    self.assertEqual(self.step(1.)[2], "freewayBureau")

  def test_old_data_isnt_the_traffic_now(self):
    self.wall += sources.STALE_S
    self.assertEqual(self.step()[1:], (None, None))
    self.assertIn("min old", self.sources.speeds[0].error)
    self.wall = NOW
    self.step(sources.PERIOD_S)
    self.session.answers = {}
    self.assertEqual(self.step(sources.PERIOD_S)[1], "freewayBureau")  # an error now: the last one's, while it's fresh
    self.assertIsNone(self.step(sources.STALE_S)[1])
    self.wall = NOW - sources.AHEAD_S - 120.  # a clock that's wrong
    self.assertIsNone(self.sources.best(self.sources.speeds))

  def test_events_the_site_stopped_writing(self):
    # without a time in the file it was always from now: an accident hours ago, still there
    accident = b'<Head><Info freewayId="1" incidentId="7" directionId="4" inc_type_name="x" inc_name="y" inc_location="1000"/></Head>'
    self.session.answers["bureau events"] = accident.replace(b"x", "交通事故".encode())
    self.assertEqual(self.step()[2], "freewayBureau")  # nothing says when it's from
    self.session.modified["bureau events"] = "Wed, 21 Oct 2026 04:58:00 GMT"  # 12:58
    self.assertEqual(self.step(sources.PERIOD_S)[2], "freewayBureau")
    self.assertEqual(self.sources.events[1].time, NOW - 120.)
    self.assertIsNone(self.step(sources.STALE_S)[2])
    self.assertIn("min old", self.sources.events[1].error)
    # the file's own time goes before it, and one that isn't a time isn't one
    self.session.answers["bureau events"] = incidents({"time": "2026-10-21 13:21:00"})
    self.assertEqual(self.step(sources.RETRY_MAX_S)[2], "freewayBureau")
    for header in (None, "", "yesterday", "Wed, 99 Oct 2026 04:58:00 GMT"):
      self.assertIsNone(sources.last_modified(header))

  def test_answers_that_are_too_much(self):
    get = lambda: sources.request(cast(Any, self.session), "GET", sources.BUREAU_SPEEDS).file  # noqa: E731
    self.session.answers["bureau speeds"] = gzip.compress(SPEEDS_XML.encode())
    self.assertEqual(get(), SPEEDS_XML.encode())
    for file in (b"x" * (sources.MAX_BYTES + 1), gzip.compress(b"x" * (sources.MAX_BYTES + 1)), b"\x1f\x8bxx"):
      self.session.answers["bureau speeds"] = file
      with self.assertRaises(SourceError):
        get()
    self.session.answers["bureau speeds"] = 302
    with self.assertRaises(SourceError):
      get()

  def test_errors_dont_tell_the_key(self):
    self.key = ("my-client-id", "my-secret")
    for answer in (requests.exceptions.ConnectionError("https://tdx/?client_secret=my-secret"), 401, b"my-secret", b'{"access_token": "a b\\n"}'):
      self.session.answers["token"] = answer
      self.step(sources.REFUSED_S)
      error = self.sources.events[0].error
      self.assertTrue(error)
      self.assertNotIn("my-", json.dumps(trafficd.status(self.sources)))

  def test_only_these_two_sites(self):
    for url in (sources.BUREAU_SPEEDS, sources.BUREAU_EVENTS, sources.TDX_TOKEN, sources.TDX_SPEEDS, sources.TDX_EVENTS):
      self.assertRegex(url, r"^https://(tisvcloud\.freeway\.gov\.tw|tdx\.transportdata\.tw)/")


class TestTrafficd(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.traffic = trafficd.FreewayTraffic(Sources(lambda: ("", ""), cast(Any, Answers())))

  def give(self, feeds, data):
    feeds[0].usable, feeds[0].time, feeds[0].data = (lambda: True), wall_time(), data

  def sm(self, position: Position | None, ref="1", highway="motorway", speed=30.):
    h = math.radians(position.heading) if position and position.heading is not None else 0.
    ok = position is not None
    location = SimpleNamespace(status=log.LiveLocationKalman.Status.valid, gpsOK=ok,
                               positionGeodetic=SimpleNamespace(valid=ok, value=[position.lat, position.lon, 0.] if position else []),
                               velocityNED=SimpleNamespace(valid=ok, value=[speed * math.cos(h), speed * math.sin(h), 0.]))
    messages = {"liveLocationKalman": location, "carState": SimpleNamespace(vEgo=speed),
                "mapdOut": SimpleNamespace(tileLoaded=True, wayId=5, waySelectionType="current", wayRef=ref, highwayClass=highway, wayName="", roadName="")}
    return mock.MagicMock(__getitem__=lambda _, k: messages[k], alive=dict.fromkeys(messages, True))

  def test_a_drive(self):
    m, position = next(points_along("1", True, 41500., 42000., 30.))
    section = network().sections_ahead(Place("1", True, m))[1][0]
    self.give(self.traffic.sources.speeds, {section.id: 25.})
    self.give(self.traffic.sources.events, [Event("accident", "1", True, 44000., 44000., "1,2")])
    place, items = self.traffic.update(1., self.sm(position))
    msg = self.traffic.message(place, items)
    t = msg.as_reader().freewayTrafficTOP
    assert msg.valid and self.traffic.wanted(1.)
    assert (t.road, t.kilometresUp, round(t.kilometre, 1), str(t.speedSource), str(t.eventSource)) == ("1", True, 41.5, "freewayBureau", "tdx")
    assert [(str(i.kind), i.lanes) for i in t.items] == [("accident", "1,2"), ("jam", "")]
    assert abs(t.items[0].distance - 2500.) < 30. and abs(t.items[1].speed - 25.) < 0.1
    # in a tunnel for a minute: by the car's speed
    place, items = self.traffic.update(2., self.sm(None))
    for i in range(20):
      place, items = self.traffic.update(3. + i, self.sm(None))
    assert place is not None and abs(place.m - 41500. - 21 * 30.) < 20.

  def test_off_the_freeway(self):
    _, position = next(points_along("1", True, 41500., 42000., 30.))
    place, items = self.traffic.update(1., self.sm(position, "1", "secondary"))
    msg = self.traffic.message(place, items)
    assert place is None and not msg.valid and not self.traffic.wanted(1.)
    assert msg.freewayTrafficTOP.road == "" and len(msg.freewayTrafficTOP.items) == 0
    self.traffic.update(2., self.sm(position))
    assert self.traffic.wanted(2. + trafficd.WANTED_FOR_S - 1.) and not self.traffic.wanted(2. + trafficd.WANTED_FOR_S)

  def test_no_data_yet(self):
    _, position = next(points_along("1", True, 41500., 42000., 30.))
    msg = self.traffic.message(*self.traffic.update(1., self.sm(position)))
    assert not msg.valid and msg.freewayTrafficTOP.road == "1" and str(msg.freewayTrafficTOP.speedSource) == "none"

  def test_asked_only_when_wanted(self):
    params = Params()
    asked = mock.Mock(return_value=True)
    s = SimpleNamespace(update=asked, speeds=self.traffic.sources.speeds, events=self.traffic.sources.events)
    fetcher = trafficd.Fetcher(params, cast(Any, s))
    fetcher.step()
    asked.assert_not_called()
    fetcher.wanted.set()
    fetcher.step()
    asked.assert_called_once()
    assert params.get("FreewayTrafficStatus")["speeds"][0]["source"] == "freewayBureau"

  def test_only_driving_with_the_setting_on(self):
    params = Params()
    process = managed_processes["freeway_traffic"]
    assert not process.should_run(True, params, None)  # off unless turned on
    params.put_bool("FreewayTraffic", True, block=True)
    assert process.should_run(True, params, None) and not process.should_run(False, params, None)
    assert process.restart_if_crash

  def test_the_key(self):
    params = Params()
    assert trafficd.credentials(params) == ("", "")
    params.put("TdxClientId", " id\n", block=True)
    params.put("TdxClientSecret", "secret", block=True)
    assert trafficd.credentials(params) == ("id", "secret")


# (road, kilometres up, lat, lon, m)
KNOWN_PLACES: list[tuple[str, bool, float, float, float]] = [
  ("1", True, 25.1176, 121.73043, 730.),
  ("1", True, 25.0859, 121.67984, 7450.),
  ("3", True, 25.13713, 121.70908, 620.),
  ("3", True, 25.11313, 121.68734, 4320.),
  ("2", True, 25.04241, 121.22068, 2900.),
  ("2", True, 25.00966, 121.28041, 10360.),
  ("5", True, 25.03457, 121.625, 185.),
  ("5", True, 25.02683, 121.6377, 1747.),
  ("1H", True, 25.06441, 121.60356, 15800.),
]


if __name__ == "__main__":
  unittest.main()
