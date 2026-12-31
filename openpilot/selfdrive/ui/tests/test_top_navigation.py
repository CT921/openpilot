"""TOP: navigation on the comma 3 / 3X driving screen (selfdrive/ui/onroad/top_navigation.py) and its toggle"""
import os
import time
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

import numpy as np
import raylib_nb as rl

from msgq.visionipc import VisionIpcClient, VisionIpcServer
from openpilot.cereal.visionipc import VisionStreamType
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings.top_common import DISENGAGED_ONLY, NAVIGATION_TOGGLE, TOP_TOGGLES
from openpilot.selfdrive.ui.mici.layouts.settings.top import MICI_TITLES
from openpilot.selfdrive.ui.onroad import top_navigation as tn
from openpilot.selfdrive.ui.onroad.top_navigation import PANEL_WIDTH, arrow_points, display_target, ellipsize, navigation_shown, split_rect
from openpilot.top.selfdrive.navigation import display_map


def rect(r):
  return (r.x, r.y, r.width, r.height)


class TestTopNavigation(OpenpilotTestCase):
  def test_shown_with_a_destination(self):
    assert navigation_shown(True, True)
    assert not navigation_shown(True, False) and not navigation_shown(False, True) and not navigation_shown(False, False)

  def test_split(self):
    screen = rl.Rectangle(0, 0, 2160, 1080)
    camera, panel = split_rect(screen, True)
    assert rect(camera) == (0, 0, 2160 - PANEL_WIDTH, 1080) and rect(panel) == (2160 - PANEL_WIDTH, 0, PANEL_WIDTH, 1080)
    camera, panel = split_rect(rl.Rectangle(30, 30, 2100, 1020), True)  # inside the border
    assert panel is not None
    assert camera.x + camera.width == panel.x and panel.x + panel.width == 2130
    assert split_rect(screen, False) == (screen, None)
    narrow = rl.Rectangle(0, 0, 2 * PANEL_WIDTH, 500)  # too narrow for both: the camera only
    assert split_rect(narrow, True) == (narrow, None)

  def test_arrows(self):
    left, right = arrow_points("left"), arrow_points("right")
    assert left == [(-x, y) for x, y in right]  # mirrored
    assert arrow_points("sharp left") == left and arrow_points("slight right") == right
    assert arrow_points("straight") == arrow_points("") and all(abs(x) <= 6 for x, _ in arrow_points("straight"))
    for modifier in ("left", "right", "straight", "uturn"):
      assert all(abs(x) <= 15 and abs(y) <= 15 for x, y in arrow_points(modifier)), modifier

  def test_toggle(self):
    # on the maps panels (osm.py, mici osm.py), not the TOP panels
    param, _title, description, _icon = NAVIGATION_TOGGLE
    assert param == "NavigationEnabled" and param not in [p for p, *_ in TOP_TOGGLES]
    assert ":8082/nav" in description
    assert "<" not in description  # rendered as HTML
    assert param not in DISENGAGED_ONLY  # navd and mapsd follow it, no restart
    params = [p for p, *_ in TOP_TOGGLES]
    assert all(p in MICI_TITLES for p in params), [p for p in params if p not in MICI_TITLES]

  def test_ellipsize(self):
    width = lambda text: 10 * len(text)  # noqa: E731
    assert ellipsize("中正橋出口", 100, width) == "中正橋出口"
    assert ellipsize("abcdefghijklmno", 100, width) == "abcdefg..."
    assert ellipsize("abc", 20, width) == "..."

  def test_road_name_font(self):
    # Mapbox's Chinese road names aren't in the UI's fonts (they showed as ??街出?): a font with their characters, as
    # mapd's road name (top_hud.py)
    road_font = mock.Mock()
    panel = cast(tn.TopNavigationPanel, SimpleNamespace(_road_font=road_font))  # no VisionIpc client
    fallback = object()
    area = rl.Rectangle(0, 0, 500, 60)
    with mock.patch.object(tn, "rl") as raylib, mock.patch.object(tn.gui_app, "font", return_value=fallback), \
         mock.patch.object(tn, "measure_text_cached", side_effect=lambda font, text, size: SimpleNamespace(x=10 * len(text))):
      tn.TopNavigationPanel._draw_road(panel, "泉州街出口", area)
      road_font.get.assert_called_once_with("泉州街出口", fallback)
      assert raylib.draw_text_ex.call_args.args[:2] == (road_font.get.return_value, "泉州街出口")
      tn.TopNavigationPanel._draw_road(panel, "Main St", area)
      assert raylib.draw_text_ex.call_args.args[:2] == (fallback, "Main St") and road_font.get.call_count == 1
      tn.TopNavigationPanel._draw_road(panel, "", area)
      assert raylib.draw_text_ex.call_count == 2

  def test_display_target(self):
    # navmapd's frame is made the size of the panel's map area on the comma 3 / 3X
    target = display_target(rl.Rectangle(24, 230, display_map.WIDTH, display_map.HEIGHT))
    assert rect(target) == (24, 230, display_map.WIDTH, display_map.HEIGHT)
    target = display_target(rl.Rectangle(0, 100, 572, 380))  # shorter: scaled to fit, at the bottom, centered
    assert rect(target) == ((572 - display_map.WIDTH / 2) / 2, 100, display_map.WIDTH / 2, 380)

  def test_display_frames(self):
    pixels = np.arange(display_map.PIXEL_BYTES, dtype=np.uint32).astype(np.uint8)
    frame = SimpleNamespace(data=np.concatenate([pixels, np.frombuffer(display_map.pack_state(), dtype=np.uint8)]))
    client = mock.Mock(is_connected=lambda: True, frame_id=1)
    client.recv.return_value = frame
    panel = cast(tn.TopNavigationPanel, SimpleNamespace(_display_client=client, _display_pixels=None, _display_picture=None, _display_time=0.0))
    with mock.patch.object(tn, "rl") as raylib:
      raylib.get_time.return_value = 50.0
      tn.TopNavigationPanel._update_state(panel)
      shown = panel._display_pixels
      assert shown is not None and shown.shape == (display_map.HEIGHT, display_map.WIDTH, 4) and not panel._display_full
      assert (shown.reshape(-1) == pixels[:shown.size]).all()
      frame.data[:] = 0  # navmapd draws in the buffer again
      assert shown.any()
      assert panel._display_time == 50.0
      assert tn.TopNavigationPanel.display_ready.fget(panel)
      raylib.get_time.return_value = 50.0 + tn.STALE_SECONDS + 1
      assert not tn.TopNavigationPanel.display_ready.fget(panel)  # navmapd stopped
      client.recv.return_value = SimpleNamespace(data=np.zeros(100, dtype=np.uint8))  # not navmapd's size
      tn.TopNavigationPanel._update_state(panel)
      client.recv.return_value = None
      tn.TopNavigationPanel._update_state(panel)
      assert panel._display_pixels is shown
      # TOP: a whole-panel frame (the map always on without a route): all of the panel's pixels, said to be one
      client.frame_id = 2
      client.recv.return_value = SimpleNamespace(data=np.concatenate([pixels, np.frombuffer(display_map.pack_state(full=True), dtype=np.uint8)]))
      tn.TopNavigationPanel._update_state(panel)
      full = panel._display_pixels
      assert full is not None and full.shape == (display_map.PANEL_HEIGHT, display_map.PANEL_WIDTH, 4) and (full.reshape(-1) == pixels).all()
      assert panel._display_full
      assert not panel._display_held
      client.frame_id = 3
      client.recv.return_value = SimpleNamespace(data=np.concatenate([pixels, np.frombuffer(display_map.pack_state(held=True), dtype=np.uint8)]))
      tn.TopNavigationPanel._update_state(panel)
      assert panel._display_held and not panel._display_full

  def test_same_picture_not_drawn_again(self):
    # TOP: the car standing still: navmapd sends the same picture 5 times a second. It's still its map now, and what was drawn stays
    def frame(value, held=False):
      block = np.frombuffer(display_map.pack_state(held=held), dtype=np.uint8)
      return SimpleNamespace(data=np.concatenate([np.full(display_map.PIXEL_BYTES, value, dtype=np.uint8), block]))
    connected = True
    client = mock.Mock(is_connected=lambda: connected, frame_id=7, num_buffers=4)
    panel = cast(tn.TopNavigationPanel, SimpleNamespace(_display_client=client, _display_pixels=None, _display_picture=None,
                                                        _display_time=0.0, _display_last_connect=0.0))
    with mock.patch.object(tn, "rl") as raylib:
      def update(now, sent, picture):
        raylib.get_time.return_value, client.recv.return_value, client.frame_id = now, sent, picture
        tn.TopNavigationPanel._update_state(panel)
      update(50.0, frame(1), 7)
      shown = panel._display_pixels
      update(50.2, frame(1), 7)
      assert panel._display_pixels is shown and panel._display_time == 50.2
      raylib.get_time.return_value = 50.2 + tn.STALE_SECONDS - 0.1
      assert tn.TopNavigationPanel.display_ready.fget(panel)
      update(50.4, frame(2, held=True), 8)
      assert panel._display_pixels is not shown and (np.asarray(panel._display_pixels) == 2).all() and panel._display_held
      # navmapd started again and counts from the start: its picture 8 is another one
      connected = False
      update(60.0, frame(3), 8)
      assert client.connect.called and (np.asarray(panel._display_pixels) == 3).all() and not panel._display_held

  def test_navmapd_started_again(self):
    # the real thing: another server of the same name, its first picture with the number of the one shown
    name, stream = f'navmapd_test_{os.getpid()}', VisionStreamType.VISION_STREAM_MAP
    block = display_map.pack_state()

    def serve():
      server = VisionIpcServer(name)
      server.create_buffers_with_sizes(stream, 4, display_map.PANEL_WIDTH, display_map.PANEL_HEIGHT, display_map.PIXEL_BYTES + len(block),
                                       display_map.PANEL_WIDTH * 4, display_map.PIXEL_BYTES)
      server.start_listener()
      return server
    panel = cast(tn.TopNavigationPanel, SimpleNamespace(_display_client=VisionIpcClient(name, stream, True), _display_pixels=None, _display_picture=None,
                                                        _display_time=0.0, _display_last_connect=0.0))
    with mock.patch.object(tn, "rl") as raylib:
      raylib.get_time.side_effect = time.monotonic
      for value in (11, 22):
        server = serve()
        data, end = bytes([value]) * display_map.PIXEL_BYTES + block, time.monotonic() + 10.
        while panel._display_pixels is None or panel._display_pixels[0, 0, 0] != value:
          assert time.monotonic() < end, value
          server.send(stream, data, 1, 0, time.monotonic_ns())
          time.sleep(0.02)
          tn.TopNavigationPanel._update_state(panel)
        assert panel._display_picture == 1
        del server

  def test_map_always_on(self):
    # TOP (MapAlwaysOn): the panel without a destination too, as last left; without it, navigation's destination as before
    for nav, dest in ((False, False), (True, False), (False, True), (True, True)):
      assert tn.panel_shown(nav, dest, False, True) == (nav and dest)
      assert tn.panel_shown(nav, dest, True, True) and not tn.panel_shown(nav, dest, True, False)
    rect = rl.Rectangle(0, 0, 2160, 1080)
    assert tn.in_map_tap_area(rect, 1440) and tn.in_map_tap_area(rect, 2159) and not tn.in_map_tap_area(rect, 1439)
    assert tn.in_map_tap_area(rect, 2160 - PANEL_WIDTH)  # all of the panel
    # the road the car is on, without a destination: mapd's, none from a mapd that isn't sending
    class FakeSM(dict):
      alive = {'liveMapDataTOP': True}
      recv_frame = {'liveMapDataTOP': 3}
    sm = FakeSM(liveMapDataTOP=SimpleNamespace(roadName='重新路五段'))
    assert tn.current_road_name(sm) == '重新路五段'
    sm.alive = {'liveMapDataTOP': False}
    assert tn.current_road_name(sm) == ''

  def test_map_status(self):
    # the map's line says why there's none: a car park without GPS read "map: no" as if there were no map
    assert tn.map_status(True, False, "") == tn.YES_TEXT  # shown (an estimate in a tunnel too)
    assert tn.map_status(False, False, display_map.MAP_STATE_READY) == tn.MAP_WAITING_GPS_TEXT
    assert tn.map_status(False, False, display_map.MAP_STATE_NONE) == tn.MAP_WAITING_GPS_TEXT  # the fix first
    assert tn.map_status(False, True, display_map.MAP_STATE_NONE) == tn.MAP_NONE_TEXT
    for state in (display_map.MAP_STATE_READY, display_map.MAP_STATE_OPENING, ""):
      assert tn.map_status(False, True, state) == tn.MAP_LOADING_TEXT
    # drawn: the lines, without "Route" with no destination, and what to do without a map source
    stand_in = SimpleNamespace(map_ready=False, routing=False, destination_expected=False)
    panel = cast(tn.TopNavigationPanel, stand_in)
    area = rl.Rectangle(24, 230, display_map.WIDTH, display_map.HEIGHT)
    state = SimpleNamespace(sm=object(), nav_map_state=display_map.MAP_STATE_NONE)
    with mock.patch.object(tn, "gui_label") as label, mock.patch.object(tn, "ui_state", state), mock.patch.object(tn, "tr", lambda t: t), \
         mock.patch.object(tn, "latest_gps_source", return_value="gpsLocation"), mock.patch.object(tn, "gui_app"), \
         mock.patch.object(tn, "wrap_text", return_value=["line one", "line two"]) as wrap:
      tn.TopNavigationPanel._draw_status(panel, area)
      texts = [c.args[1] for c in label.call_args_list]
      assert texts == [f"{tn.GPS_TEXT}: {tn.YES_TEXT}", f"{tn.MAP_TEXT}: {tn.MAP_NONE_TEXT}", "line one", "line two"]
      assert wrap.call_args.args[1] == tn.MAP_NONE_HINT
      label.reset_mock()
      state.nav_map_state = display_map.MAP_STATE_READY
      stand_in.destination_expected = True
      tn.TopNavigationPanel._draw_status(panel, area)
      texts = [c.args[1] for c in label.call_args_list]
      assert texts == [f"{tn.GPS_TEXT}: {tn.YES_TEXT}", f"{tn.ROUTE_TEXT}: {tn.NO_TEXT}", f"{tn.MAP_TEXT}: {tn.MAP_LOADING_TEXT}"]

  def test_header_without_a_destination(self):
    # the map always on, no destination: the road the car is on; without a fix "waiting for GPS to update the map" above
    # the last fix's map (no "estimated by car speed" note: that's a route's)
    stand_in = SimpleNamespace(routing=False, destination_expected=False, display_ready=True, map_ready=True,
                               _draw_map=mock.Mock(), _draw_road=mock.Mock(), _draw_estimate_note=mock.Mock(),
                               _remaining_label=mock.Mock(), _display_full=False, road_level=mock.Mock())
    panel = cast(tn.TopNavigationPanel, stand_in)
    rect = rl.Rectangle(1540, 0, PANEL_WIDTH, 1080)
    sm = {'navInstruction': SimpleNamespace()}
    state = SimpleNamespace(sm=sm)
    with mock.patch.object(tn.rl, "draw_rectangle_rec"), mock.patch.object(tn, "gui_label") as label, mock.patch.object(tn, "ui_state", state), \
         mock.patch.object(tn, "tr", lambda t: t), mock.patch.object(tn, "current_road_name", return_value="中正路"):
      with mock.patch.object(tn, "latest_gps_source", return_value="gpsLocation"):
        tn.TopNavigationPanel._render(panel, rect)
      assert stand_in._draw_road.call_args.args[0] == "中正路" and not label.called
      stand_in._draw_road.reset_mock()
      with mock.patch.object(tn, "latest_gps_source", return_value=None):
        tn.TopNavigationPanel._render(panel, rect)
      assert label.call_args.args[1] == tn.WAITING_GPS_MAP_TEXT and not stand_in._draw_road.called
      assert not stand_in._draw_estimate_note.called
      stand_in.destination_expected = True  # a route's estimate in a tunnel: noted on the map
      with mock.patch.object(tn, "latest_gps_source", return_value=None):
        tn.TopNavigationPanel._render(panel, rect)
      assert stand_in._draw_estimate_note.called
      # navmapd's whole-panel frames (the map always on) with a destination whose route hasn't come (no fix, no network): the
      # whole panel. Their road names were drawn on the route's map, that never got a frame: black (C3X, Dec 2026)
      stand_in._display_full, stand_in._render_full = True, mock.Mock()
      stand_in._draw_map, stand_in._draw_status = mock.Mock(), mock.Mock()
      stand_in._draw_estimate_note.reset_mock()
      for source in (None, "gpsLocation"):
        with mock.patch.object(tn, "latest_gps_source", return_value=source):
          tn.TopNavigationPanel._render(panel, rect)
      assert stand_in._render_full.call_count == 2 and not stand_in._draw_estimate_note.called
      # the route is there and navmapd's last frame still the whole panel's: its panel, the map loading, never on the other's
      stand_in.routing, stand_in._draw_arrow, stand_in.map_ready = True, mock.Mock(), False
      sm['navInstruction'] = SimpleNamespace(maneuverModifier="", maneuverDistance=100., maneuverPrimaryText="", maneuverSecondaryText="",
                                             timeRemaining=60., distanceRemaining=100.)
      with mock.patch.object(tn, "latest_gps_source", return_value="gpsLocation"), mock.patch.object(tn, "format_distance", str):
        tn.TopNavigationPanel._render(panel, rect)
      assert stand_in._render_full.call_count == 2 and stand_in._draw_status.called and not stand_in._draw_map.called
      stand_in._display_full, stand_in.map_ready = False, True  # the route's frame
      with mock.patch.object(tn, "latest_gps_source", return_value="gpsLocation"), mock.patch.object(tn, "format_distance", str):
        tn.TopNavigationPanel._render(panel, rect)
      assert stand_in._draw_map.called and stand_in._draw_status.call_count == 1

  def test_map_ready(self):
    # a whole-panel frame isn't the route's map
    for ready, full, expected in ((True, False, True), (True, True, False), (False, False, False)):
      stand_in = SimpleNamespace(display_ready=ready, _display_full=full)
      assert cast(Any, tn.TopNavigationPanel.map_ready).fget(stand_in) == expected

  def test_full_panel_without_a_destination(self):
    # TOP: the map always on without a destination, navmapd's whole-panel frames: the map on all of the panel, what the
    # header said on it as the tunnel's note: waiting for a fix over the last one's map, else the road the car is on
    copies = []
    stand_in = SimpleNamespace(destination_expected=False, display_ready=True, _display_full=True,
                               _draw_map=copies.append, _road_font=mock.Mock(), road_level=mock.Mock())
    panel = cast(tn.TopNavigationPanel, stand_in)
    stand_in._render_full = lambda r: tn.TopNavigationPanel._render_full(panel, r)
    stand_in._draw_estimate_note = lambda r: tn.TopNavigationPanel._draw_estimate_note(panel, r)
    rect = rl.Rectangle(1540, 0, PANEL_WIDTH, 1080)
    state = SimpleNamespace(sm={})
    with mock.patch.object(tn.rl, "draw_rectangle_rec"), mock.patch.object(tn, "draw_note") as note, mock.patch.object(tn, "ui_state", state), \
         mock.patch.object(tn, "tr", lambda t: t), mock.patch.object(tn, "gui_app"):
      for held, text in ((False, tn.ESTIMATE_TEXT), (True, tn.WAITING_GPS_MAP_TEXT)):  # a tunnel by the car's speed, and a car park
        stand_in._display_held = held
        with mock.patch.object(tn, "latest_gps_source", return_value=None):
          tn.TopNavigationPanel._render(panel, rect)
        assert note.call_args.args[:2] == (text, rect)
      target = copies[-1]  # all of the panel: as wide, as tall within a pixel
      assert abs(target.x - rect.x) < 1 and abs(target.width - rect.width) < 1 and abs(target.height - rect.height) < 2
      note.reset_mock()
      with mock.patch.object(tn, "latest_gps_source", return_value="gpsLocation"), mock.patch.object(tn, "current_road_name", return_value="寶橋路"):
        tn.TopNavigationPanel._render(panel, rect)
      assert note.call_args.args[0] == "寶橋路" and note.call_args.args[2] is stand_in._road_font.get.return_value
      note.reset_mock()
      with mock.patch.object(tn, "latest_gps_source", return_value="gpsLocation"), mock.patch.object(tn, "current_road_name", return_value=""):
        tn.TopNavigationPanel._render(panel, rect)
      assert not note.called  # no road: nothing on the map
      stand_in.destination_expected, stand_in.routing = True, False  # its route is waited for: said instead of the road
      for source, text in ((None, tn.WAITING_GPS_ROUTE_TEXT), ("gpsLocation", tn.WAITING_TEXT)):
        with mock.patch.object(tn, "latest_gps_source", return_value=source), mock.patch.object(tn, "current_road_name", return_value="寶橋路"):
          tn.TopNavigationPanel._render(panel, rect)
        assert note.call_args.args[:2] == (text, rect)
    # a road name drawn in its font (any characters), centered on the note
    font = cast(rl.Font, object())
    with mock.patch.object(tn.rl, "draw_rectangle_rounded"), mock.patch.object(tn.rl, "draw_text_ex") as text, \
         mock.patch.object(tn.rl, "Vector2", lambda x, y: SimpleNamespace(x=x, y=y)), mock.patch.object(tn, "gui_label") as label, \
         mock.patch.object(tn, "measure_text_cached", lambda f, t, size: SimpleNamespace(x=size * len(t))):
      tn.draw_note("寶橋路", rect, font)
    args = text.call_args.args
    assert args[0] is font and args[1] == "寶橋路" and not label.called
    assert abs(args[2].x + args[3] * 3 / 2 - (rect.x + rect.width / 2)) < 1e-6  # centered

  def test_map_double_tap(self):
    from openpilot.selfdrive.ui.onroad import augmented_road_view as arv
    view = SimpleNamespace(_rect=rl.Rectangle(0, 0, 2160, 1080), _last_map_tap_t=0.0, _last_map_tap_pos=(0., 0.), _destination_was_set=False)
    view._set_map_shown = lambda shown: arv.AugmentedRoadView._set_map_shown(cast(arv.AugmentedRoadView, view), shown)
    state = SimpleNamespace(map_always_on=True, map_panel_shown=True, nav_destination_set=False, navigation_enabled=True,
                            params=mock.Mock())
    right, left = SimpleNamespace(x=1800, y=500), SimpleNamespace(x=600, y=500)
    clock = [100.0]
    with mock.patch.object(arv, "ui_state", state), mock.patch.object(arv.time, "monotonic", lambda: clock[0]):
      tap = lambda pos: arv.AugmentedRoadView._handle_map_tap(cast(arv.AugmentedRoadView, view), pos)  # noqa: E731
      assert tap(right) and state.map_panel_shown  # one tap: nothing, and not the sidebar's either
      clock[0] += 0.3
      assert tap(right) and not state.map_panel_shown  # a double tap: hidden, kept for the next drive
      state.params.put_bool.assert_called_once_with("MapPanelShown", False)
      clock[0] += 0.3
      assert tap(right) and not state.map_panel_shown  # the third tap starts a new pair
      clock[0] += 0.3
      assert tap(right) and state.map_panel_shown
      clock[0] += 1.0
      assert tap(right)
      clock[0] += arv.DOUBLE_TAP_TIME + 0.1
      assert tap(right) and state.map_panel_shown  # too slow: not a double tap
      clock[0] += 0.3
      assert tap(SimpleNamespace(x=2100, y=900)) and state.map_panel_shown  # at two places: two taps
      clock[0] += 1.0
      assert tap(right)
      clock[0] += 0.3
      assert tap(SimpleNamespace(x=1900, y=600)) and not state.map_panel_shown  # a finger doesn't hit the same place twice
      state.map_panel_shown = True
      assert not tap(left)  # the rest of the screen: the sidebar's, as before
      state.map_always_on = False
      assert not tap(right)  # the map always on off: the sidebar's everywhere
      # a new destination shows the panel hidden by a double tap
      state.map_always_on, state.map_panel_shown = True, False
      arv.AugmentedRoadView._show_map_for_new_destination(cast(arv.AugmentedRoadView, view))
      assert not state.map_panel_shown
      state.nav_destination_set = True
      arv.AugmentedRoadView._show_map_for_new_destination(cast(arv.AugmentedRoadView, view))
      assert state.map_panel_shown
      state.map_panel_shown = False  # hidden again while on the way: stays hidden
      arv.AugmentedRoadView._show_map_for_new_destination(cast(arv.AugmentedRoadView, view))
      assert not state.map_panel_shown

  def test_frame_is_copied_onto_the_screen(self):
    # navmapd drew all of it at its size: one pixel each, with whole numbers for where, or rcpu samples it (10 times as long)
    for full, rect_ in ((False, rl.Rectangle(1564, 230, display_map.WIDTH, display_map.HEIGHT)),
                        (True, rl.Rectangle(1540, 0, display_map.PANEL_WIDTH, display_map.PANEL_HEIGHT))):
      target = tn.display_target(rect_, display_map.FULL_WIDTH, display_map.FULL_HEIGHT) if full else tn.display_target(rect_)
      width, height = display_map.sent_size(full)
      pixels = np.zeros((height, width, 4), dtype=np.uint8)
      panel = SimpleNamespace(_display_pixels=pixels)
      with mock.patch.object(tn.rl, "cpu") as cpu:
        tn.TopNavigationPanel._draw_map(cast(tn.TopNavigationPanel, panel), target)
        args = cpu.blit.call_args.args
        assert args[0] is pixels and args[1:5] == (width, height, width * 4, False)
        assert rect(args[5]) == (0, 0, width, height) and rect(args[6]) == rect(rect_) and args[-1] is False
        cpu.blit.reset_mock()
        panel._display_pixels = None  # no frame yet
        tn.TopNavigationPanel._draw_map(cast(tn.TopNavigationPanel, panel), target)
        assert not cpu.blit.called

  def test_estimate_note(self):
    # TOP: no fix (a tunnel), navmapd's frames are its estimate by the car's speed: said on the map
    assert tn.estimate_shown(None) and not tn.estimate_shown("gpsLocationExternal")
    # big enough to read at a glance: the biggest size that fits a line
    def width(text, size):  # full width for CJK, about half for the rest
      return sum(size if ord(c) > 0x2E80 else 0.55 * size for c in text)

    area = rl.Rectangle(24, 230, tn.PANEL_WIDTH - 2 * tn.PADDING, 500)
    for text in ("無 GPS：依車速推算位置", "No GPS: estimated by car speed"):
      with mock.patch.object(tn.rl, "draw_rectangle_rounded"), mock.patch.object(tn, "gui_label") as label, mock.patch.object(tn, "gui_app"), \
           mock.patch.object(tn, "tr", lambda t, text=text: text), \
           mock.patch.object(tn, "measure_text_cached", lambda font, t, s: SimpleNamespace(x=width(t, s))):
        tn.TopNavigationPanel._draw_estimate_note(cast(tn.TopNavigationPanel, SimpleNamespace(_display_held=False)), area)
      note, drawn, size = label.call_args.args[:3]
      assert drawn == text and note.height == size + 24 and width(text, size) <= area.width - 48
      assert size == tn.NOTE_MAX_SIZE or width(text, size + 2) > area.width - 48  # the biggest that fits
      if text.startswith("無"):
        assert size >= 44, size  # was 32
    assert tn.note_size(10, lambda s: 100) == tn.NOTE_MIN_SIZE  # never under the minimum
    assert tn.ESTIMATE_TEXT == "No GPS: estimated by car speed"
    # without an estimate either (the last fix off the route): the map where the car was, and what it waits for
    for held, text in ((False, tn.ESTIMATE_TEXT), (True, tn.WAITING_GPS_MAP_TEXT)):
      with mock.patch.object(tn, "draw_note") as note, mock.patch.object(tn, "tr", lambda t: t):
        tn.TopNavigationPanel._draw_estimate_note(cast(tn.TopNavigationPanel, SimpleNamespace(_display_held=held)), area)
      note.assert_called_once_with(text, area)
