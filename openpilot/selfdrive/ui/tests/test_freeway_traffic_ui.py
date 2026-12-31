"""TOP: the traffic ahead on the freeway on the driving screens (onroad/freeway_traffic.py; the comma four's layout: test_mici_hud_layout.py),
and its settings"""
import os
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

import raylib_nb as rl

from openpilot.cereal import custom, messaging
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import osm as tici_osm
from openpilot.selfdrive.ui.layouts.settings.osm_common import FREEWAY_TRAFFIC, OsmState
from openpilot.selfdrive.ui.mici.layouts.settings import osm as mici_osm
from openpilot.selfdrive.ui.onroad import freeway_traffic, top_hud
from openpilot.selfdrive.ui.onroad.driver_state import BTN_SIZE
from openpilot.selfdrive.ui.onroad.freeway_traffic import KINDS, Line, freeway_box, freeway_lines
from openpilot.selfdrive.ui.onroad.top_hud import TopHudRenderer
from openpilot.top.system.opview_api.settings import SettingError, SettingsAPI

CAMERA, BESIDE_PANEL = rl.Rectangle(30, 30, 2100, 1020), rl.Rectangle(30, 30, 1500, 1020)


def measure(font, text, size, spacing=0):
  """no narrower than the fonts': a Chinese character a whole one, others 0.55 of it"""
  return SimpleNamespace(x=1.16 * size * sum(1. if ord(c) >= 0x2E80 else 0.55 for c in text), y=1.16 * size)


class FakeSM(dict):
  def __init__(self, *items, alive=True, valid=True, received=True):
    msg = messaging.new_message('freewayTrafficTOP')
    for to, item in zip(msg.freewayTrafficTOP.init('items', len(items)), items, strict=True):
      for key, value in item.items():
        setattr(to, key, value)
    super().__init__(freewayTrafficTOP=msg.as_reader().freewayTrafficTOP)
    self.alive, self.valid = {"freewayTrafficTOP": alive}, {"freewayTrafficTOP": valid}
    self.recv_frame = {"freewayTrafficTOP": 5 if received else 0}


JAM = {"kind": "jam", "distance": 3200., "length": 6100., "speed": 25.}
ACCIDENT = {"kind": "accident", "distance": 1500., "lanes": "1,2"}


class TestFreewayLines(OpenpilotTestCase):
  def lines(self, *items, metric=True, **state):
    with mock.patch.multiple(freeway_traffic, ui_state=SimpleNamespace(is_metric=metric), tr=lambda s: s):
      return freeway_lines(FakeSM(*items, **state))

  def words(self, *items, metric=True):
    return [(line.distance, line.kind, line.detail, line.more) for line in self.lines(*items, metric=metric)]

  def test_words(self):
    for item, words in ((JAM, ("3.2km", "Jam", "25km/h", "6.1km long")), (ACCIDENT, ("1.5km", "Accident", "inside 2 lanes", "")),
                        ({**JAM, "distance": 0.}, ("", "Jam", "6.1km more", "")),  # in it: how fast is on the speedometer
                        ({**JAM, "length": 900.}, ("3.2km", "Jam", "25km/h", "")),
                        ({"kind": "roadwork", "distance": 0., "length": 800., "lanes": "3,RS"}, ("", "Roadworks", "800m more", "lane 3")),
                        ({"kind": "closed", "distance": 12400., "length": 8000., "lanes": "all"}, ("12.4km", "Closed", "", "")),
                        ({"kind": "exitJam", "distance": 0.}, ("Near", "Exit jam", "", ""))):
      assert self.words(item) == [words], item
    assert self.words(JAM, metric=False) == [("2.0mi", "Jam", "16mph", "3.8mi long")]

  def test_lanes(self):
    with mock.patch.object(freeway_traffic, "tr", lambda s: s):
      for lanes, text in (("1", "inside lane"), ("1,2", "inside 2 lanes"), ("2", "lane 2"), ("2,3,RS", "lanes 2,3"), ("LS,1", "inside lane"),
                          ("RS", "shoulder"), ("", ""), ("all", "")):
        assert freeway_traffic.lanes_text(lanes) == text, lanes

  def test_two_of_them_the_nearest_first(self):
    works = {"kind": "roadwork", "distance": 200.}
    assert [w[1] for w in self.words(JAM, ACCIDENT, works)] == ["Accident", "Jam"]  # the message has the most important first

  def test_only_with_a_message_thats_still_coming(self):
    assert self.lines(JAM)
    assert not self.lines()
    for state in ({"alive": False}, {"valid": False}, {"received": False}):
      assert not self.lines(JAM, **state), state

  def test_every_kind_has_words(self):
    assert set(KINDS) == set(custom.FreewayTrafficTOP.Kind.schema.enumerants)


class TestBigScreen(OpenpilotTestCase):
  def test_clear_of_the_rest(self):
    hud = cast(Any, TopHudRenderer.__new__(TopHudRenderer))
    hud._font_bold = hud._font_semi_bold = None
    hud.right_hand_dm = False
    longest = Line("12.4公里", "出口壅塞", "第2,3,4車道", "長12.3公里", rl.WHITE)
    for rect in (CAMERA, BESIDE_PANEL):
      for count in (1, 2):
        hud.freeway = [longest] * count
        with mock.patch.object(freeway_traffic, "measure_text_cached", measure):
          box, rows, size = hud._freeway_box(rect)
        assert all(len(words) == 4 for words in rows) and size == top_hud.FREEWAY_SIZE  # there's room for all of it
        assert rect.x <= box.x and box.x + box.width < rect.x + rect.width
        assert box.y + box.height < hud._personality_center(rect).y - 100  # above the personalities' icons
        assert box.y + box.height < 1080 - 30 - BTN_SIZE  # the driver monitoring icon's top
        assert box.y > rect.y + (rect.height + top_hud.TURN_SIGNAL_SIZE) / 2  # the blind spot animation's bottom
        assert box.y > rect.y + top_hud.SIGN_Y + top_hud.SIGN_HEIGHT + 10 + 160  # the limit ahead's

  def test_what_doesnt_fit_is_left_out(self):
    line = Line("12.4公里", "壅塞", "25km/h", "長12.3公里", rl.WHITE)
    with mock.patch.object(freeway_traffic, "measure_text_cached", measure):
      for width, count, size in ((2000., 4, 54), (900., 3, 54), (500., 2, 54), (380., 2, 46), (100., 2, 38)):
        box, rows, used = freeway_box([line], 0., 54, width, cast(Any, None), cast(Any, None), top=0.)
        assert len(rows[0]) == count and abs(used - size) <= 1, (width, len(rows[0]), used)
        assert box.width <= width or used == 38

  def test_not_under_an_alert(self):
    hud = cast(Any, TopHudRenderer.__new__(TopHudRenderer))
    hud._freeway_box = lambda rect: (rect, [], 54)
    with mock.patch.object(top_hud, "draw_freeway_lines") as draw:
      for hud.freeway, hud.hide_bottom_icons, times in (([1], True, 0), ([], False, 0), ([1], False, 1)):
        hud._draw_freeway(CAMERA)
        assert draw.call_count == times


class TestSettings(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.params = Params()
    self.osm = OsmState()

  def test_shown_with_taiwans_maps_the_rest_while_its_on(self):
    for country, on, shown, status in ((None, True, False, False), ("JP", True, False, False), ("TW", False, True, False), ("TW", True, True, True)):
      if country:
        self.params.put("OsmLocationName", country, block=True)
      self.params.put_bool(FREEWAY_TRAFFIC, on, block=True)
      assert (self.osm.freeway_shown(), self.osm.freeway_status_shown()) == (shown, status), country

  def test_both_settings_pages(self):
    # there with Taiwan's maps, how the sources do right after it, only while it's on
    class Item:
      def __init__(self, title, on=False):
        self.title, self.on, self.there, self.value = title, on, lambda: True, ""
        self.action_item = SimpleNamespace(set_state=self.set_checked, set_value=self.set_value, set_selected_button=lambda i: None)

      def __getattr__(self, name):  # what the page does with its other items
        return mock.Mock()

      def set_checked(self, on):
        self.on = on

      def set_value(self, value):
        self.value = value

      def set_visible(self, visible):
        self.there = visible if callable(visible) else lambda: visible

    params = self.params
    params.put("OsmLocationName", "TW", block=True)

    def row(title, *args, **kwargs):
      return Item(title())
    with mock.patch.multiple(tici_osm, button_item=row, text_item=row, multiple_button_item=row, toggle_item=lambda title, desc, on, **k: Item(title(), on),
                             tr=lambda s: s, SpeedLimitLayout=mock.Mock(), Keyboard=mock.Mock(), opview_description=mock.Mock(),
                             Scroller=lambda items, **k: SimpleNamespace(items=items, show_event=lambda: None)):
      tici = cast(Any, tici_osm.OsmLayout())
      items = tici._scroller.items
      assert items[items.index(tici._freeway) + 1] is tici._freeway_status and tici._freeway.title == "Freeway Traffic Ahead"
    mici = cast(Any, mici_osm.OsmLayoutMici.__new__(mici_osm.OsmLayoutMici))
    mici._scroller = SimpleNamespace(items=[], add_widgets=lambda items: mici._scroller.items.extend(items))
    with mock.patch.multiple(mici_osm, BigParamControl=lambda title, param, **k: Item(title), BigButton=lambda title, *a, **k: Item(title),
                             DefaultParamToggle=lambda title, *a, **k: Item(title), VolumeButton=lambda title, *a: Item(title),
                             gui_app=mock.Mock(), tr=lambda s: s), \
         mock.patch.object(mici_osm.NavScroller, "__init__", lambda self: None):
      mici.__init__()
    items = mici._scroller.items
    assert items[items.index(mici._freeway) + 1] is mici._freeway_status and mici._freeway.title == "freeway traffic"
    for page in (tici, mici):
      for on in (False, True, False):
        params.put_bool(FREEWAY_TRAFFIC, on, block=True)
        assert page._freeway.there() and page._freeway_status.there() == on
    params.put_bool(FREEWAY_TRAFFIC, True, block=True)  # from the phone
    tici.show_event()
    assert tici._freeway.on
    for page in (tici, mici):
      params.put("OsmLocationName", "JP", block=True)
      assert not page._freeway.there() and not page._freeway_status.there()

  def text(self, speeds, events):
    def feed(source, error="", t=1792565543., asked=True):
      return {"source": source, "time": t, "error": error, "asked": asked}
    self.params.put("FreewayTrafficStatus", {"speeds": [feed(*f) for f in speeds], "events": [feed(*f) for f in events]}, block=True)
    with mock.patch.dict(os.environ, {"TZ": "Asia/Taipei"}):
      return self.osm.freeway_text(lambda s: s)

  def test_status(self):
    assert self.osm.freeway_text(lambda s: s) == "From the next freeway on"
    import time
    clock = time.strftime("%H:%M", time.localtime(1792565543.))
    assert self.text([("freewayBureau",)], [("freewayBureau",)]) == f"Freeway Bureau {clock}"
    assert self.text([("freewayBureau",), ("tdx", "", 0., False)], [("tdx",)]) == f"Freeway Bureau {clock}, TDX {clock}"
    assert self.text([("freewayBureau", "ConnectTimeout")], [("tdx", "HTTP 401")]) == "Freeway Bureau no answer, TDX key refused"
    assert self.text([("freewayBureau", "HTTP 500")], [("freewayBureau",)]) == f"Freeway Bureau {clock}"  # one of its two files came
    assert self.text([], []) == "From the next freeway on"
    for junk in ({}, {"speeds": 3, "events": []}, {"speeds": [{"asked": True}], "events": []}, {"speeds": [None], "events": []}):
      self.params.put("FreewayTrafficStatus", junk, block=True)
      assert self.osm.freeway_text(lambda s: s) == "From the next freeway on"

  def test_app(self):
    api = SettingsAPI(self.params)

    def items():
      return {i["key"]: i for s in api.schema(cast(Any, lambda s: s))["settings"] for i in s["settings"]}
    self.params.put("OsmLocationName", "US", block=True)
    assert not {FREEWAY_TRAFFIC, "FreewayTrafficStatus"} & set(items())
    self.params.put("OsmLocationName", "TW", block=True)
    assert items()[FREEWAY_TRAFFIC]["current_value"] is False and "FreewayTrafficStatus" not in items()
    assert api.put(FREEWAY_TRAFFIC, True) is True
    shown = items()
    assert shown[FREEWAY_TRAFFIC]["current_value"] is True and shown["FreewayTrafficStatus"]["type"] == "text_item"
    assert shown["FreewayTrafficStatus"]["current_value"] == "From the next freeway on"
    with self.assertRaises(SettingError):
      api.put("FreewayTrafficStatus", "x")
    with self.assertRaises(SettingError):  # the key isn't one of the settings
      api.get("TdxClientSecret")
