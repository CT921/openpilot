"""TOP: navigation on the navigation maps panel (OSM), first, with the opview pairing code; it turns opview on and keeps
it on, so the T.O.P panel's opview toggle is locked on while navigation is on. The comma four the same (maps, top)"""
from types import SimpleNamespace
from typing import cast
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import osm as tici_osm
from openpilot.selfdrive.ui.layouts.settings import top as tici_top
from openpilot.selfdrive.ui.widgets import footage_dialog


class FakeParams:
  def __init__(self, **values):
    self.values = dict(values)

  def get_bool(self, key, block=False):
    return bool(self.values.get(key))

  def get(self, key, block=False, return_default=False):
    return self.values.get(key)

  def put_bool(self, key, value, block=False):
    self.values[key] = bool(value)

  def put(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


class Toggle:
  def __init__(self, state=False):
    self.action_item = SimpleNamespace(state=state, enabled=True)
    self.action_item.set_state = lambda s: setattr(self.action_item, "state", s)
    self.action_item.set_enabled = lambda e: setattr(self.action_item, "enabled", e)

  def set_visible(self, visible):
    pass


class TestNavigationSettings(OpenpilotTestCase):
  def test_maps_panel(self):
    params = FakeParams(OsmLocationName="TW")
    made = []

    def toggle_item(title, desc, state, callback=None, icon="", enabled=True):
      made.append(SimpleNamespace(title=title, desc=desc, state=state, callback=callback))
      return Toggle(state)

    with mock.patch.object(tici_osm, "OsmState", lambda: mock.MagicMock(params=params)), \
         mock.patch.object(tici_osm, "SpeedLimitLayout", mock.MagicMock()), mock.patch.object(tici_osm, "Keyboard", mock.MagicMock()), \
         mock.patch.object(tici_osm, "toggle_item", toggle_item), mock.patch.object(tici_osm, "tr", lambda t: t), \
         mock.patch.object(tici_osm, "text_item", mock.MagicMock()), mock.patch.object(tici_osm, "button_item", mock.MagicMock()), \
         mock.patch.object(tici_osm, "multiple_button_item", mock.MagicMock()), \
         mock.patch.object(tici_osm, "Scroller", lambda items, **kw: SimpleNamespace(items=items, show_event=lambda: None)), \
         mock.patch("openpilot.selfdrive.ui.layouts.settings.top_common.tr", lambda t: t), \
         mock.patch("openpilot.selfdrive.ui.layouts.settings.top_common.pairing_code", return_value="123456"), \
         mock.patch.object(tici_osm, "ui_state", SimpleNamespace(navigation_enabled=False)) as state:
      page = tici_osm.OsmLayout()
      scroller = cast(SimpleNamespace, page._scroller)  # the stand-in, with its items
      assert scroller.items[0] is page._navigation  # first on the panel
      # TOP: then its options for driving, N-TSC and navigation turns, plain toggles of their params
      assert scroller.items[1:3] == list(page._nav_driving.values())
      assert [m.title() for m in made[1:3]] == ["Navigation Based Turn Control", "Navigation Turns"]
      assert "N-TSC" in made[1].desc() and "blinker" in made[2].desc()
      made[1].callback(True)
      made[2].callback(True)
      assert params.values["SmartCruiseControlNav"] and params.values["NavTurnDesire"]
      # TOP: then the map always on, a plain toggle of its param (the driving screen's panel at once)
      assert scroller.items[3] is page._map_always_on
      assert made[3].title() == "Map Always On" and "right third" in made[3].desc()
      made[3].callback(True)
      assert params.values["MapAlwaysOn"] and state.map_always_on
      for on in (True, False):  # turned on and off from the phone: shown as it is
        params.values["MapAlwaysOn"] = on
        page.show_event()
        assert page._map_always_on.action_item.state is on
      item = made[0]
      assert item.title() == "Navigation (alpha)" and "8082/nav" in item.desc() and "123456" in item.desc()  # the pairing code
      item.callback(True)
      assert params.values["NavigationEnabled"] and params.values["dp_dev_opview"] and state.navigation_enabled
      params.values["NavigationEnabled"] = False  # turned off from the phone
      page.show_event()
      assert page._navigation.action_item.state is False

  def test_opview_locked_on(self):
    params = FakeParams(NavigationEnabled=True, dp_dev_opview=False)
    page = object.__new__(tici_top.TopLayout)
    toggles = {"dp_dev_opview": Toggle(False), "DisableLateralLagLearning": Toggle(False)}
    vars(page).update(_params=params, _toggles=toggles, _alert_volume=mock.MagicMock())
    with mock.patch.object(tici_top, "ui_state", SimpleNamespace(engaged=False, alka_active=False, navigation_enabled=True)):
      page._refresh_toggles()
    assert params.values["dp_dev_opview"] and toggles["dp_dev_opview"].action_item.state  # on again, shown on
    params.values.update(NavigationEnabled=False, dp_dev_opview=False)
    page._refresh_toggles()
    assert not params.values["dp_dev_opview"]  # free again without navigation

  def test_opview_toggle_enabled(self):
    made = {}

    def toggle_item(title, desc, state, callback=None, icon="", enabled=True):
      made[title()] = enabled
      return Toggle(state)

    state = SimpleNamespace(engaged=False, alka_active=False, navigation_enabled=True)
    with mock.patch.object(tici_top, "toggle_item", toggle_item), mock.patch.object(tici_top, "button_item", mock.MagicMock()), \
         mock.patch.object(tici_top, "Params", lambda: FakeParams()), mock.patch.object(tici_top, "tr", lambda t: t), \
         mock.patch.object(tici_top, "Scroller", mock.MagicMock()), mock.patch.object(tici_top, "ui_state", state), \
         mock.patch.object(tici_top, "percent_slider_item", mock.MagicMock()):
      tici_top.TopLayout()
      enabled = made["Enable opview"]
      assert callable(enabled) and not enabled()  # locked while navigation is on
      state.navigation_enabled = False
      assert enabled()
      assert "Navigation (alpha)" not in made  # on the maps panel now

  def test_qr_code_to_the_home_page(self):
    # Device > Navigation & DashCam: the fleet manager's home page (navigation and the recordings), not the recordings only
    with mock.patch.object(footage_dialog.HARDWARE, "get_ip_address", return_value="192.168.1.5"):
      assert footage_dialog.fleetmanager_url() == "http://192.168.1.5:8082/"
    for ip in ("", "--", None):
      with mock.patch.object(footage_dialog.HARDWARE, "get_ip_address", return_value=ip):
        assert footage_dialog.fleetmanager_url() == ""

  def test_comma_four_qr_code(self):
    # the comma four's navigation & dashcam dialog: the home page too
    from openpilot.selfdrive.ui.mici.widgets import top_dialogs
    page = object.__new__(top_dialogs.FootageDialogMici)
    hint = SimpleNamespace(text="")
    hint.set_text = lambda t: setattr(hint, "text", t)
    vars(page).update(_url="", _code="", _hint=hint, _regenerate=True, _qr_texture=None)
    with mock.patch.object(footage_dialog.HARDWARE, "get_ip_address", return_value="192.168.1.5"), \
         mock.patch.object(top_dialogs, "make_qr_texture", return_value=None) as qr, mock.patch.object(top_dialogs, "Params"), \
         mock.patch.object(top_dialogs, "pairing_code", side_effect=["123456", "123456", "654321"]):
      page._refresh()
      # scanned, it pairs the phone; typed, the code is beside it
      qr.assert_called_once_with("http://192.168.1.5:8082/?token=123456", inverted=True)
      assert hint.text.startswith("192.168.1.5:8082/\n") and "123456" in hint.text and "token" not in hint.text
      page._refresh()
      assert qr.call_count == 1  # the same
      page._refresh()  # reset meanwhile
      assert qr.call_args.args == ("http://192.168.1.5:8082/?token=654321",) and "654321" in hint.text

  def test_comma_three_qr_code(self):
    page = object.__new__(footage_dialog.FootageDialog)
    vars(page).update(_url="", _code="", _regenerate=True, _qr_texture=None)
    with mock.patch.object(footage_dialog, "fleetmanager_url", side_effect=["http://192.168.1.5:8082/", ""]), mock.patch.object(footage_dialog, "Params"), \
         mock.patch.object(footage_dialog, "make_qr_texture", return_value=None) as qr, \
         mock.patch.object(footage_dialog, "pairing_code", return_value="123456"):
      page._refresh()
      qr.assert_called_once_with("http://192.168.1.5:8082/?token=123456")
      assert (page._url, page._code) == ("http://192.168.1.5:8082/", "123456")  # as it's written beside it
      page._refresh()  # the Wi-Fi gone
      assert qr.call_count == 1 and page._url == ""

  def test_comma_four_maps_page(self):
    # navigation first on the comma four's maps page too (it was on its TOP page), turning opview on
    from openpilot.selfdrive.ui.mici.layouts.settings import osm as mici_osm
    params = FakeParams(OsmLocationName="TW", OpviewPairingCode="123456")
    cards = []
    buttons: dict = {}

    def control(title, param, toggle_callback=None, description=""):
      card = mock.MagicMock(title=title, param=param, callback=toggle_callback, description=description)
      card.refresh.side_effect = lambda: setattr(card, "checked", params.get_bool(param))
      cards.append(card)
      return card

    def button(title, *a, **kw):
      buttons[title] = mock.MagicMock(title=title)
      return buttons[title]

    added = []
    state = SimpleNamespace(navigation_enabled=False, is_metric=True)
    with mock.patch.object(mici_osm, "OsmState", lambda: mock.MagicMock(params=params)), \
         mock.patch.object(mici_osm, "BigParamControl", control), mock.patch.object(mici_osm, "BigButton", button), \
         mock.patch.object(mici_osm, "DefaultParamToggle", mock.MagicMock()), mock.patch.object(mici_osm, "VolumeButton", mock.MagicMock()), \
         mock.patch.object(mici_osm, "gui_app", mock.MagicMock()), \
         mock.patch.object(mici_osm, "ui_state", state), \
         mock.patch.object(mici_osm.NavScroller, "__init__", lambda self: setattr(self, "_scroller", SimpleNamespace(add_widgets=added.extend))):
      page = mici_osm.OsmLayoutMici()
      assert added[0] is page._navigation and cards[0] is page._navigation  # first on the page
      # then its options for driving, as on the comma 3/3X
      assert added[1:3] == cards[1:3] == page._nav_driving
      assert [c.param for c in cards[1:3]] == ["SmartCruiseControlNav", "NavTurnDesire"]
      assert page._navigation.title == "navigation (alpha)" and page._navigation.param == "NavigationEnabled"
      assert all(c.title.endswith(" (alpha)") for c in cards[1:3])
      # the comma 3/3X's descriptions on a long press: opview goes on with navigation, N-TSC's speeds, the turns' warning
      assert "Turns opview on" in cards[0].description and "23 km/h" in cards[1].description and "hands on" in cards[2].description
      # the pairing code the navigation page asks for, right after navigation's cards (the TOP page's only while opview is on)
      assert added[3] is buttons["pairing code"]
      page._navigation.callback(True)
      assert params.values["NavigationEnabled"] and params.values["dp_dev_opview"] and state.navigation_enabled
      params.values["NavigationEnabled"] = False  # turned off from the phone
      with mock.patch.object(mici_osm.NavScroller, "show_event", lambda self: None):
        page.show_event()
      assert page._navigation.checked is False
      buttons["pairing code"].set_value.assert_called_with("123456")

  def test_comma_four_opview_locked_on(self):
    from openpilot.selfdrive.ui.mici.layouts.settings import top as mici_top
    assert "NavigationEnabled" not in [param for param, *_ in mici_top.TOP_TOGGLES]  # not on its TOP page any more
    params = FakeParams(NavigationEnabled=True, dp_dev_opview=False)
    toggles = {}

    def control(title, param, toggle_callback=None, description=""):
      card = mock.MagicMock(title=title, param=param, checked=False, enabled=True, description=description)
      card.set_checked.side_effect = lambda c: setattr(card, "checked", c)
      card.set_enabled.side_effect = lambda e: setattr(card, "enabled", e)
      card.refresh.side_effect = lambda: setattr(card, "checked", params.get_bool(param))
      toggles[param] = card
      return card

    state = SimpleNamespace(engaged=False, alka_active=False, navigation_enabled=True, is_offroad=lambda: True)
    with mock.patch.multiple(mici_top, BigParamControl=control, BigButton=mock.MagicMock(), VolumeButton=mock.MagicMock(),
                             gui_app=mock.MagicMock(), ui_state=state,
                             Params=lambda: params, pairing_code=lambda p: "123456"), \
         mock.patch.object(mici_top.NavScroller, "__init__", lambda self: setattr(self, "_scroller", mock.MagicMock())), \
         mock.patch.object(mici_top.NavScroller, "show_event", lambda self: None):
      page = mici_top.TopLayoutMici()
      # Learn Turn Speeds' card has a description on a long press (the cap, the rain), the others as before
      assert "14%" in toggles["CurveSpeedLearning"].description and toggles["dp_dev_opview"].description == ""
      enabled = toggles["dp_dev_opview"].enabled
      assert callable(enabled) and not enabled()  # locked while navigation is on
      page.show_event()
      assert params.values["dp_dev_opview"] and toggles["dp_dev_opview"].checked  # on again, shown on
      state.navigation_enabled = False
      assert enabled()
      params.values.update(NavigationEnabled=False, dp_dev_opview=False)
      page.show_event()
      assert not params.values["dp_dev_opview"] and not toggles["dp_dev_opview"].checked  # free again without navigation

  def test_comma_four_developer_toggle(self):
    # upstream's navigation toggle on the developer page (not on release builds) turns opview on too
    import inspect
    from openpilot.selfdrive.ui.mici.layouts.settings import developer
    assert "toggle_callback=self._on_navigation" in inspect.getsource(developer.DeveloperLayoutMici.__init__)
    params = FakeParams()
    state = SimpleNamespace(params=params, navigation_enabled=False)
    page = object.__new__(developer.DeveloperLayoutMici)
    with mock.patch.object(developer, "ui_state", state):
      page._on_navigation(True)
    assert params.values["NavigationEnabled"] and params.values["dp_dev_opview"] and state.navigation_enabled
