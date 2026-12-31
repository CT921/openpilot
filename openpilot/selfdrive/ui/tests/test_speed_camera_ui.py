"""TOP: the speed camera ahead on the driving screens (C3/C3X, C4): the sign comes with it and goes when it's passed, the average in
區間測速, and the limit the assist drives at while there's no sign; and their settings"""
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import speed_limit
from openpilot.selfdrive.ui.mici.onroad import top_hud as mici_hud
from openpilot.selfdrive.ui.onroad import freeway_traffic, top_hud, top_state
from openpilot.selfdrive.ui.onroad.top_state import AssistState, TopOnroadState
from openpilot.selfdrive.ui.tests.test_top_state import FakeSM, camera, enforcement
from openpilot.top.system.opview_api.i18n import Translator
from openpilot.top.system.opview_api.settings import SettingsAPI

KPH = 1 / 3.6
AHEAD = {"ahead": True, "id": 3, "limit": 60 * KPH, "distance": 480.}
STRETCH = {"inStretch": True, "passedId": 3, "stretchLimit": 70 * KPH, "stretchLeft": 1800., "stretchAverage": 66 * KPH}
RECT = rl.Rectangle(0, 0, 2000, 1000)
CAMERA_SETTINGS = ("SpeedCameraVoice", "MobileCameraWarning", "EnforcementWarning")
TICKET = {"ahead": True, "id": 7, "distance": 312., "kinds": ["redLight", "pedestrian"]}


def state(mode=3, always=False, **kw):
  return SimpleNamespace(is_metric=True, speed_limit_mode=mode, speed_limit_sign_always=always, received_since_started=lambda service: True, **kw)


class HUD(TopOnroadState):
  """the state alone, then what's drawn with it"""
  def __init__(self, **kw):
    self._init_top_state()
    self.speed = 65.
    self.__dict__.update(kw)

  def update(self, ui, sm=None, active=True, road=70., ticket=None, **cam):
    sm = sm or FakeSM()
    sm["liveMapDataTOP"].speedCamera = camera(**cam)
    sm["liveMapDataTOP"].enforcement = enforcement(**ticket or {})
    resolver = sm["longitudinalPlanTOP"].speedLimit.resolver
    resolver.speedLimit = resolver.speedLimitLast = resolver.speedLimitFinalLast = road * KPH
    sm["longitudinalPlanTOP"].speedLimit.assist.active = active
    ui.sm = sm
    with mock.patch.object(top_state, "ui_state", ui):
      self._update_top_state()
    return self


class TestState(OpenpilotTestCase):
  def _shown(self, ui, **kw):
    hud = HUD().update(ui, **kw)
    with mock.patch.object(top_state, "ui_state", ui):
      return hud.road_sign_shown(), hud.camera_sign_shown(), hud.stretch_shown(), hud.assist_limit()

  def test_when(self):
    # near cameras: nothing, the camera's, the average. The assist's limit whenever the sign doesn't have it
    assert self._shown(state()) == (False, False, False, 70)
    assert self._shown(state(), **AHEAD) == (False, True, False, 70)
    assert self._shown(state(), **STRETCH) == (False, False, True, 70)
    # in a stretch the next camera's only if it comes before its end: the stretch's own stays till then
    assert self._shown(state(), **STRETCH | AHEAD) == (False, True, False, 70)
    for distance, before in ((1699., True), (1701., False), (1800., False), (1990., False)):
      for always in (False, True):
        shown = self._shown(state(always=always), **STRETCH | AHEAD | {"distance": distance})
        assert shown == (always, before, not before, None if always and not before else 70), (distance, always)
    assert self._shown(state(), active=False) == (False, False, False, None)
    # always: the road's too
    assert self._shown(state(always=True)) == (True, False, False, None)
    assert self._shown(state(always=True), **AHEAD) == (True, True, False, 70)
    assert self._shown(state(always=True), **STRETCH) == (True, False, True, None)
    # where the cameras aren't known, no camera ahead says nothing: as before
    assert self._shown(state(), known=False) == (True, False, False, None)
    # off: none of it
    for cam in ({}, AHEAD, STRETCH, {"known": False}):
      assert self._shown(state(mode=0), active=False, **cam) == (False, False, False, None)

  def test_mapd_manager_stopped(self):
    # its last camera isn't ahead any more, nor is its stretch gone on with; and the road's sign comes again: nobody tells of the next one
    ui = state()
    for cam in (AHEAD, STRETCH):
      hud = HUD().update(ui, **cam)
      assert hud.camera_ahead or hud.stretch
      with mock.patch.object(top_state, "ui_state", ui):
        assert not hud.road_sign_shown()
        hud.update(ui, FakeSM(map_alive=False), **cam)
        assert not hud.camera_ahead and not hud.stretch and hud.road_sign_shown()

  def test_too_fast(self):
    ui = state()
    for speed, over in ((59., False), (60.4, False), (61., True)):
      hud = HUD(speed=speed).update(ui, **AHEAD)
      with mock.patch.object(top_state, "ui_state", ui):
        assert hud.camera_overspeed() == over and hud.camera_limit_text() == "60", speed
    with mock.patch.object(top_state, "ui_state", ui):
      hud.speed_limit_offset = 5.
      assert not hud.camera_overspeed()
      hud.speed_limit_offset, hud.speed = -5., 59.  # drives slower, and isn't too fast at the limit
      assert not hud.camera_overspeed()
    # a mobile one's place whose limit isn't known: the road's. Nor that: nobody is too fast there
    hud = HUD(speed=71.).update(ui, **AHEAD | {"mobile": True, "limit": 0.})
    with mock.patch.object(top_state, "ui_state", ui):
      assert hud.camera_overspeed() and hud.camera_limit_text() == "70" and not hud.camera_limit_stale()
      hud.speed_limit_valid, hud.speed_limit_last_valid = False, True
      assert hud.camera_overspeed() and hud.camera_limit_text() == "70" and hud.camera_limit_stale()  # grey, as the road's sign is then
      hud.camera_limit = 60.
      assert not hud.camera_limit_stale()  # its own
      hud.camera_limit = 0.
      hud.speed_limit_valid = hud.speed_limit_last_valid = False
      assert not hud.camera_overspeed() and hud.camera_limit_text() == "---"
    for average, over, text in ((0., False, "--"), (70., False, "70"), (71., True, "71")):
      hud = HUD().update(ui, **STRETCH | {"stretchAverage": average * KPH})
      assert (hud.stretch_overspeed(), hud.stretch_average_text()) == (over, text)
    # with the offset set for limits, as the speed now and the voice are
    for offset, average, over in ((5., 75., False), (5., 76., True), (-5., 70., False), (-5., 71., True)):
      hud = HUD().update(ui, **STRETCH | {"stretchAverage": average * KPH})
      hud.speed_limit_offset = offset
      assert hud.stretch_overspeed() == over, (offset, average)
    # one whose limit isn't known: the road's, or none is too fast
    hud = HUD().update(ui, **STRETCH | {"stretchLimit": 0., "stretchAverage": 71 * KPH})
    assert hud.stretch_overspeed() and hud.stretch_average_text(own_sign=False) == "71"
    hud.speed_limit_valid = hud.speed_limit_last_valid = False
    assert not hud.stretch_overspeed()
    # the stretch's limit on the sign, by the speed now
    for speed, offset, over in ((70., 0., False), (71., 0., True), (75., 5., False)):
      hud = HUD(speed=speed).update(ui, **STRETCH)
      hud.speed_limit_offset = offset
      with mock.patch.object(top_state, "ui_state", ui):
        assert hud.camera_overspeed() == over and hud.camera_limit_text() == "70", speed

  def test_new_assist_limit(self):
    # C4: a few seconds after it changed or the assist took over
    now, ui, hud = [100.], state(), HUD()
    with mock.patch.object(top_state.time, "monotonic", lambda: now[0]), mock.patch.object(top_state, "ui_state", ui):
      for limit, active, shown in ((70., False, False), (70., True, True), (60., True, True), (60., False, False)):
        hud.update(ui, road=limit, active=active)
        assert hud.assist_limit_new() == shown, (limit, active)
        now[0] += top_state.ASSIST_LIMIT_S - 0.1
        hud.update(ui, road=limit, active=active)
        assert hud.assist_limit_new() == shown
        now[0] += 0.2
        hud.update(ui, road=limit, active=active)
        assert not hud.assist_limit_new()


class TestCountdown(OpenpilotTestCase):
  def test_text(self):
    # every 10 m from 1 km on, down to the camera
    ui = SimpleNamespace(is_metric=True)
    with mock.patch.multiple(freeway_traffic, ui_state=ui, tr=lambda t: t):
      metres = {1999.: "1.9km", 1200.: "1.2km", 1000.: "1.0km", 999.: "990m", 640.: "640m", 45.: "40m", 9.: "0m"}
      assert {d: freeway_traffic.countdown_text(d) for d in metres} == metres
      assert len({freeway_traffic.countdown_text(d) for d in range(1000)}) == 100
      ui.is_metric = False
      feet = {1609.4: "1.0mi", 322.: "0.2mi", 321.: "1050ft", 100.: "300ft", 10.: "0ft"}
      assert {d: freeway_traffic.countdown_text(d) for d in feet} == feet


class TestDrawn(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.colors: dict[str, rl.Color] = {}  # of the texts in a rect: the signs'

  def _comma_three(self, ui, cruise=True, assist=None, speed=65., set_speed=120., cruise_set=True, pulse=True, stale=False, **cam):
    """[what's drawn]: the sign's number, the box's title and number, the average's, and the set speed's box"""
    hud = cast(Any, top_hud.TopHudRenderer.__new__(top_hud.TopHudRenderer))
    drawn: list = []
    fonts = dict.fromkeys(("_font_normal", "_font_bold", "_font_semi_bold", "_font_medium"))
    hud._init_top_state()
    hud.__dict__.update(fonts, speed=speed, set_speed=set_speed, is_cruise_set=cruise_set, is_cruise_available=cruise, _draw_road_name=mock.Mock(),
                        _draw_scc_badges=mock.Mock(), _draw_current_speed=mock.Mock(), _exp_button=mock.Mock(), hide_bottom_icons=False,
                        _draw_freeway=mock.Mock(), _pulse=lambda frame: pulse, _draw_pre_active_arrow=mock.Mock(),
                        _text_centered=lambda font, text, size, cx, top, color: drawn.append((text, color is top_hud.STRETCH_RED)),
                        _text_in_rect=lambda font, text, size, r, color: (drawn.append((text, color is top_hud.RED)), self.colors.update({text: color})))
    HUD.update(hud, ui, active=assist is None, **cam)
    if stale:
      hud.speed_limit_valid, hud.speed_limit_last_valid = False, True
    hud.freeway = []
    if assist is not None:
      hud.speed_limit_assist_state = assist
    ui.__dict__.update(driving_personalities_ui_wheel=False, tim_signals=False, status=None)
    with mock.patch.multiple(top_hud, ui_state=ui, tr=lambda t: t, measure_text_cached=lambda f, text, size: rl.Vector2(size * len(text) / 2, size)), \
         mock.patch.multiple(top_state, ui_state=ui, tr=lambda t: t), \
         mock.patch("openpilot.selfdrive.ui.onroad.freeway_traffic.ui_state", ui), \
         mock.patch("openpilot.selfdrive.ui.onroad.freeway_traffic.tr", lambda t: t), \
         mock.patch.multiple(top_hud.rl, **{name: mock.Mock() for name in ("draw_rectangle_gradient_v", "draw_rectangle_rounded", "draw_circle_v")}), \
         mock.patch.object(top_hud.rl, "draw_rectangle_rounded_lines_ex") as frames:
      hud._render(RECT)
    self.frames = [call.args[0] for call in frames.call_args_list]
    return drawn

  def test_comma_three(self):
    held, set_speed = [("MAX 120", False), ("70", False)], [("MAX", False), ("120", False)]
    camera_ahead = [("60", True), ("CAMERA", False), ("480m", False)]
    average = [("AVG SPEED", False), ("66", False), ("1.8km left", False)]
    assert self._comma_three(state()) == held
    assert self._comma_three(state(), **AHEAD) == [*held, *camera_ahead]
    assert self._comma_three(state(), speed=55., **AHEAD | {"average": True}) == [*held, ("60", False), ("AVG CAMERA", False), ("480m", False)]
    assert self._comma_three(state(), **AHEAD | {"mobile": True}) == [*held, ("60", True), ("MOBILE CAM", False), ("480m", False)]
    assert self._comma_three(state(), **AHEAD | {"mobile": True, "limit": 0.}) == [*held, ("70", False), ("MOBILE CAM", False), ("480m", False)]
    # in a stretch the sign stays, with what's left of it
    assert self._comma_three(state(), **STRETCH) == [*held, ("70", False), *average]
    assert self._comma_three(state(), speed=74., **STRETCH | {"stretchAverage": 75 * KPH})[2:5] == [("70", True), ("AVG SPEED", False), ("75", True)]
    assert self._comma_three(state(), **STRETCH | {"stretchLeft": 87.})[-1] == ("80m left", False)
    # up to the set speed; none set: no speed to hold
    assert self._comma_three(state(), set_speed=50.) == [("MAX 50", False), ("50", False)]
    assert self._comma_three(state(), cruise_set=False) == [("MAX", False), (top_hud.CRUISE_DISABLED_CHAR, False)]
    always = state(always=True)
    assert self._comma_three(always) == [*set_speed, ("70", False)]
    assert self._comma_three(always, **AHEAD) == [*held, *camera_ahead]
    assert self._comma_three(always, **STRETCH) == [*set_speed, ("70", False), *average]
    # not without the cameras; the assist to be confirmed: its sign
    assert self._comma_three(state(), known=False) == [*set_speed, ("70", False)]
    # and what's ahead below it, that doesn't blink with it
    for pulse, road in ((True, [("70", False)]), (False, [])):
      asked = {"assist": AssistState.preActive, "pulse": pulse}
      assert self._comma_three(state(), **asked) == [*set_speed, *road]
      assert self._comma_three(state(), **asked, **AHEAD) == [*set_speed, *road, ("CAMERA 60", True), ("480m", False)]
      assert self._comma_three(state(), **asked, speed=59., **AHEAD) == [*set_speed, *road, ("CAMERA 60", False), ("480m", False)]
      assert self._comma_three(state(), **asked, **AHEAD | {"limit": 70 * KPH}) == [*set_speed, *road, ("CAMERA", False), ("480m", False)]
      assert self._comma_three(state(), **asked, **AHEAD | {"limit": 0., "mobile": True}) == [*set_speed, *road, ("MOBILE CAM", False), ("480m", False)]
      assert self._comma_three(state(), **asked, **STRETCH) == [*set_speed, *road, *average]
    # another limit than the road's, on the sign above it: with the average. Its title is red for the speed now, no sign is
    for kw, road in (({"assist": AssistState.preActive, "pulse": False}, []), ({}, [("90", False)])):
      ui, own = state(always=True), [("66/70", False), ("1.8km left", False)]
      assert self._comma_three(ui, road=90., **kw, **STRETCH) == [*set_speed, *road, ("AVG SPEED", False), *own], kw
      assert self._comma_three(ui, road=90., speed=71., **kw, **STRETCH) == [*set_speed, *road, ("AVG SPEED", True), *own], kw
    assert self._comma_three(state(), assist=AssistState.disabled) == set_speed
    # a car whose cruise control is off: the camera all the same, no road's sign
    assert self._comma_three(state(), cruise=False, **AHEAD) == camera_ahead and \
      self._comma_three(state(), cruise=False, **STRETCH) == [("70", False), *average]
    assert self._comma_three(state(), cruise=False) == [] == self._comma_three(always, cruise=False)
    for ui in (state(), always):  # the stretch's limit, whatever the road's
      assert self._comma_three(ui, cruise=False, road=90., **STRETCH) == [("70", False), *average], ui

  def test_what_else_is_fined_for(self):
    box = [("RED LIGHT", False), ("310m", False)]
    # (drawn before it, of those the sign and its box, where it's from): below whatever is there, in the sign's place when nothing
    # is, whatever the speed limits and the cruise control are set to
    sign_bottom, preactive = top_hud.SIGN_Y + top_hud.SIGN_HEIGHT, {"assist": AssistState.preActive}
    with mock.patch.object(top_state.time, "monotonic", return_value=0.):
      for ui, kw, sign, top in ((state(), {}, 0, top_hud.SIGN_Y), (state(), AHEAD, 3, sign_bottom + 10 + 124 + 10),
                                (state(), STRETCH, 4, sign_bottom + 10 + 184 + 10), (state(always=True), {}, 1, sign_bottom + 10),
                                (state(always=True), STRETCH, 4, sign_bottom + 10 + 184 + 10), (state(mode=0), {}, 0, top_hud.SIGN_Y),
                                (state(), {"cruise": False}, 0, top_hud.SIGN_Y), (state(), AHEAD | {"cruise": False}, 3, sign_bottom + 144),
                                (state(always=True), preactive, 1, sign_bottom + 10), (state(always=True), preactive | {"pulse": False}, 0, sign_bottom + 10),
                                (state(), preactive | AHEAD | {"pulse": False}, 2, sign_bottom + 144),
                                (state(), preactive | STRETCH, 4, sign_bottom + 204)):
        without, drawn = self._comma_three(ui, **kw), self._comma_three(ui, ticket=TICKET, **kw)
        assert drawn == [*without, *box] and (len(without) if kw.get("cruise") is False else len(without) - 2) == sign, (kw, drawn)
        assert (self.frames[-1].y, self.frames[-1].height) == (top, 124), (kw, self.frames[-1].y)
    with mock.patch.object(top_state.time, "monotonic", return_value=top_state.TICKET_TURN_S):
      assert self._comma_three(state(), ticket=TICKET)[-2:] == [("CROSSWALK", False), ("310m", False)]  # each of them in turn
    # one this version doesn't know (a newer mapd): still something. Not from a mapd_manager that stopped
    assert self._comma_three(state(), ticket=TICKET | {"kinds": ["sonic"]})[-2] == ("ENFORCEMENT", False)
    assert self.frames[-1].x >= 260 and self.frames[-1].x + self.frames[-1].width <= 500  # beside the set speed, whatever its name
    hud, ui = HUD(), state()
    assert hud.update(ui, ticket=TICKET).ticket_ahead and not hud.update(ui, sm=FakeSM(map_alive=False), ticket=TICKET).ticket_ahead

  def _comma_four(self, ui, cruise=True, assist=None, new_limit=False, speed=65., pulse=True, width=536, stale=False, **cam):
    hud = cast(Any, mici_hud.TopHudRendererMici.__new__(mici_hud.TopHudRendererMici))
    drawn: list = []
    hud._init_top_state()
    hud.__dict__.update(dict.fromkeys(("_font_bold", "_font_semi_bold", "_font_medium")), speed=speed, set_speed=120., is_cruise_available=cruise,
                        _pulse=lambda frame: pulse, _draw_assist_arrow=mock.Mock(),
                        _text_in_rect=lambda font, text, size, r, color: (drawn.append((text, color in (mici_hud.RED, mici_hud.STRETCH_RED))),
                                                                          self.colors.update({text: color})))
    HUD.update(hud, ui, active=assist is None, **cam)
    if stale:
      hud.speed_limit_valid, hud.speed_limit_last_valid = False, True
    hud._assist_limit_t = top_state.time.monotonic() if new_limit else -100.
    if assist is not None:
      hud.speed_limit_assist_state = assist
    with mock.patch.multiple(mici_hud, ui_state=ui, tr=lambda t: t, measure_text_cached=lambda f, text, size: rl.Vector2(size * len(text) / 2, size)), \
         mock.patch.multiple(top_state, ui_state=ui, tr=lambda t: t), \
         mock.patch("openpilot.selfdrive.ui.onroad.freeway_traffic.ui_state", ui), \
         mock.patch("openpilot.selfdrive.ui.onroad.freeway_traffic.tr", lambda t: t), \
         mock.patch.multiple(mici_hud.rl, draw_rectangle_rounded=mock.Mock(), draw_circle_v=mock.Mock()):
      shown = hud._sign_shown()
      sign = hud._draw_speed_limit(rl.Rectangle(0, 0, 536, 240)) if cruise or hud._camera_shown() else None
    assert (sign is not None) == shown == (bool(drawn) or assist == AssistState.preActive)
    return drawn

  def test_comma_four(self):
    camera_ahead = [("60", True), ("480m", False), ("CAMERA", False)]
    average = [("70", False), ("1.8km", False), ("AVG 66", False)]
    assert self._comma_four(state()) == [] and self._comma_four(state(), new_limit=True) == [("70", False)]
    assert self._comma_four(state(), **AHEAD) == camera_ahead == self._comma_four(state(always=True), **AHEAD)
    assert self._comma_four(state(), **STRETCH) == average == self._comma_four(state(always=True), **STRETCH)
    assert self._comma_four(state(), **AHEAD | {"mobile": True}) == [("60", True), ("480m", False), ("MOBILE CAM", False)]
    near_end = STRETCH | {"stretchAverage": 75 * KPH, "stretchLeft": 87.}
    assert self._comma_four(state(), speed=74., **near_end) == [("70", True), ("80m", False), ("AVG 75", True)]
    assert self._comma_four(state(always=True)) == [("70", False)] == self._comma_four(state(), known=False)
    for pulse, road in ((True, [("70", False)]), (False, [])):
      asked = {"assist": AssistState.preActive, "pulse": pulse}
      assert self._comma_four(state(), **asked) == road
      assert self._comma_four(state(), **asked, **AHEAD) == [*road, ("480m", False), ("CAMERA 60", True)]
      assert self._comma_four(state(), **asked, speed=59., **AHEAD) == [*road, ("480m", False), ("CAMERA 60", False)]
      assert self._comma_four(state(), **asked, **AHEAD | {"limit": 70 * KPH}) == [*road, ("480m", False), ("CAMERA", False)]
      assert self._comma_four(state(), **asked, **STRETCH) == [*road, *average[1:]]
    for kw, road in (({"assist": AssistState.preActive, "pulse": False}, []), ({}, [("90", False)])):
      for speed, over in ((65., False), (71., True)):  # as comma 3/3X: its limit with the average, red for the speed now too
        assert self._comma_four(state(always=True), road=90., speed=speed, **kw, **STRETCH) == [*road, ("1.8km", False), ("AVG 66/70", over)], (kw, speed)
    assert self._comma_four(state(), **AHEAD | {"mobile": True, "limit": 0.}) == [("70", False), ("480m", False), ("MOBILE CAM", False)]
    for ui in (state(), state(always=True)):  # cruise control off: the stretch's limit, whatever the road's
      assert self._comma_four(ui, cruise=False, road=90., **STRETCH) == average, ui
    assert self._comma_four(state(), cruise=False, **AHEAD) == camera_ahead and self._comma_four(state(always=True), cruise=False) == []
    assert self._comma_four(state(mode=0), **AHEAD) == []

  def test_only_the_last_known_limit(self):
    # the road's in place of the one that isn't known is grey while it's only the last one, as the road's sign is then. The camera's own isn't
    for drawn, hud in ((self._comma_three, top_hud), (self._comma_four, mici_hud)):
      for cam, stale, color in ((AHEAD | {"mobile": True, "limit": 0.}, False, hud.BLACK), (AHEAD | {"mobile": True, "limit": 0.}, True, hud.OVERRIDE_GREY),
                                (AHEAD | {"limit": 70 * KPH}, True, hud.BLACK), (STRETCH, True, hud.BLACK),
                                (STRETCH | {"stretchLimit": 0.}, True, hud.OVERRIDE_GREY)):
        self.colors.clear()
        drawn(state(), stale=stale, **cam)
        assert self.colors["70"] is color, (hud.__name__, cam, stale)


class TestSettings(OpenpilotTestCase):
  def test_where_they_are(self):
    # with Taiwan's maps; the sign's with the speed limits on
    params, api = Params(), SettingsAPI(Params())
    for country, mode, there in (("TW", 1, {"SpeedLimitSign", *CAMERA_SETTINGS}), ("TW", 0, {*CAMERA_SETTINGS}), ("US", 1, set()), (None, 3, set())):
      if country is None:
        params.remove("OsmLocationName")
      else:
        params.put("OsmLocationName", country, block=True)
      params.put("SpeedLimitMode", mode, block=True)
      assert (speed_limit.sign_shown(params), speed_limit.cameras_shown(params)) == ("SpeedLimitSign" in there, "SpeedCameraVoice" in there)
      keys = [item["key"] for section in api.schema(Translator("zh-CHT"))["settings"] for item in section["settings"]]
      assert {k for k in keys if k in ("SpeedLimitSign", *CAMERA_SETTINGS)} == there, (country, mode)

  def test_from_the_phone(self):
    params, api = Params(), SettingsAPI(Params())
    params.put("OsmLocationName", "TW", block=True)
    sign = next(item for section in api.schema(Translator("zh-CHT"))["settings"] for item in section["settings"] if item["key"] == "SpeedLimitSign")
    assert sign["options"] == ["測速點前", "一直顯示"] and sign["current_value"] == 0 and "最大" in sign["description"]
    assert api.put("SpeedLimitSign", 1) == 1 and params.get("SpeedLimitSign") == 1
    assert api.put("SpeedCameraVoice", False) is False and not params.get_bool("SpeedCameraVoice")
    mobile = next(item for section in api.schema(Translator("zh-CHT"))["settings"] for item in section["settings"] if item["key"] == "MobileCameraWarning")
    assert mobile["title"] == "移動測速提示" and "新北市" in mobile["description"] and params.get_default_value("MobileCameraWarning") is True
    assert api.put("MobileCameraWarning", True) is True and params.get_bool("MobileCameraWarning")
    others = next(item for section in api.schema(Translator("zh-CHT"))["settings"] for item in section["settings"] if item["key"] == "EnforcementWarning")
    assert others["title"] == "闖紅燈與科技執法提示" and "車距" in others["description"] and params.get_default_value("EnforcementWarning") is True
    assert api.put("EnforcementWarning", False) is False and not params.get_bool("EnforcementWarning")
