"""TOP: Taiwan's speed limits on the navigation maps pages (comma 3/3X, comma four) and in the app: the update asked of
mapd_manager, how it goes and went, and whose limits are used; only with Taiwan's maps"""
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import osm as tici_osm
from openpilot.selfdrive.ui.layouts.settings import osm_common
from openpilot.selfdrive.ui.layouts.settings.osm_common import TW_LIMITS_REASONS, TW_LIMITS_SOURCE, TW_LIMITS_SOURCES, TW_LIMITS_UPDATE, OsmState
from openpilot.selfdrive.ui.mici.layouts.settings import osm as mici_osm
from openpilot.top.mapd import tw_limits
from openpilot.top.mapd.live_map_data import osm_map_data
from openpilot.top.mapd.tw_limits import update
from openpilot.top.system.opview_api import osm as opview_osm
from openpilot.top.system.opview_api.settings import SettingError, SettingsAPI

NetworkType = log.DeviceState.NetworkType


def network(network_type=NetworkType.wifi, metered=False):
  return SimpleNamespace(sm={"deviceState": SimpleNamespace(networkType=network_type, networkMetered=metered)})


def plain(text: str) -> str:
  return text


class TestStatus(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.params = Params()
    self.osm = OsmState()
    self.params.put("TwLimitsDate", "2026-12-23", block=True)

  def _text(self, status=None):
    if status is not None:
      self.params.put("TwLimitsStatus", status, block=True)
    return self.osm.tw_limits_text(plain)

  def test_text(self):
    assert self._text() == "2026-12-23" and not self.osm.tw_limits_updating()
    assert self._text({"state": "running", "done": 3, "total": 7}) == "Updating... 3/7" and self.osm.tw_limits_updating()
    assert self._text({"state": "done", "failed": []}) == "2026-12-23" and not self.osm.tw_limits_updating()
    assert self._text({"state": "done", "failed": ["freeway", "taipei", "?"]}) == "2026-12-23 (not updated: freeways, Taipei)"
    kept = {"provincial": "2026-11-20", "cameras": "2026-12-20"}
    assert self._text({"state": "done", "failed": ["provincial"], "kept": {"provincial": "2026-11-20"}}) == "2026-12-23 (provincial highways 2026-11-20)"
    assert self._text({"state": "done", "failed": ["taipei"], "kept": kept}) == "2026-12-23 (not updated: Taipei)"  # none kept
    assert self._text({"state": "done", "failed": ["cameras", "provincial"], "kept": kept}) == "2026-12-23 (not updated: speed cameras, provincial highways)"
    # not failed: the copy on the tw-limits branch, of another day
    copy = {"provincial": "2026-12-05", "?": "2026-01-01"}
    assert self._text({"state": "done", "failed": [], "kept": copy}) == "2026-12-23 (provincial highways 2026-12-05)"
    assert self._text({"state": "done", "failed": ["taipei"], "kept": copy}) == "2026-12-23 (not updated: Taipei)"
    for reason, text in TW_LIMITS_REASONS.items():
      assert self._text({"state": "failed", "reason": reason}) == f"{text} (2026-12-23)"  # what's in use still
    assert self._text({"state": "failed"}) == self._text({"state": "failed", "reason": "?"}) == "Update failed (2026-12-23)"
    self.params.remove("TwLimitsDate")
    assert self._text() == "Update failed"
    self.params.put("TwLimitsDate", "2026-12-23", block=True)
    for odd in ([], ["x"], {}):
      assert self._text(odd) == "2026-12-23"

  def test_note(self):
    # why, and what's in use instead
    done = {"state": "done", "failed": ["provincial", "taipei", "?"], "refused": ["provincial"], "kept": {"provincial": "2026-11-20"}}
    self._text(done)
    refused, failed = self.osm.tw_limits_note(plain).split("\n")
    assert refused.startswith("provincial highways: the website doesn't give programs the file") and refused.endswith("The data of 2026-11-20 stays in use.")
    assert failed == "Taipei: the download failed. Try again later."
    assert self.osm.tw_limits_desc(plain) == f"{osm_common.TW_LIMITS_DESC}\n\n{refused}\n{failed}"
    for status in (done | {"state": "running"}, done | {"state": "failed"}, {"state": "done", "failed": []}, {"state": "done"}, {}, []):
      self._text(status)
      assert self.osm.tw_limits_note(plain) == "" and self.osm.tw_limits_desc(plain) == osm_common.TW_LIMITS_DESC, status
    # of the counties' lists some that didn't come: how many did. None is said above, all is nothing to say
    some = "The counties' lists: 40 of 46 updated. The others stay in use as they were."
    for lists, note in (([40, 46], some), ([46, 46], ""), ([0, 46], ""), ([], ""), (None, ""), ([1], "")):
      self._text({"state": "done", "failed": [], "lists": lists})
      assert self.osm.tw_limits_note(plain) == note, lists
    self._text(done | {"failed": ["enforcement"], "refused": [], "kept": {}, "lists": [0, 46]})
    assert self.osm.tw_limits_note(plain) == "the counties' lists: the download failed. Try again later."
    self._text({"state": "done", "failed": ["provincial"]})  # by an older update.py
    assert self.osm.tw_limits_note(plain) == "provincial highways: the download failed. Try again later."

  def test_ended(self):
    # told once, as it ends
    done = {"state": "done", "failed": ["provincial"], "refused": ["provincial"], "kept": {"provincial": "2026-11-20"}}
    self._text(done)
    assert self.osm.tw_limits_ended(plain) == ""  # ended before the settings were open
    self._text({"state": "running"})
    assert self.osm.tw_limits_ended(plain) == ""
    self._text(done)
    assert "2026-11-20" in self.osm.tw_limits_ended(plain) and self.osm.tw_limits_ended(plain) == ""
    self._text({"state": "running"})
    self.osm.tw_limits_ended(plain)
    self._text({"state": "done", "failed": []})
    assert self.osm.tw_limits_ended(plain) == ""

  def test_asked(self):
    # until mapd_manager takes it
    self.osm.update_tw_limits()
    self.params.put_bool(TW_LIMITS_UPDATE, True, block=True)
    assert self.osm.tw_limits_updating() and self._text() == "Updating..."

  def test_names(self):
    # the settings' names for what the update says
    assert set(osm_common.TW_LIMITS_GROUPS) == set(tw_limits.GROUPS)
    assert TW_LIMITS_UPDATE == update.UPDATE_PARAM and len(TW_LIMITS_SOURCES) == 3
    assert (osm_map_data.TW_LIMITS_GOVERNMENT_FIRST, osm_map_data.TW_LIMITS_GOVERNMENT_ONLY, osm_map_data.TW_LIMITS_OSM_ONLY) == (0, 1, 2)
    assert Params().get(TW_LIMITS_SOURCE, return_default=True) == osm_map_data.TW_LIMITS_GOVERNMENT_FIRST

  def test_shown(self):
    for country, shown in ((None, False), ("US", False), ("TW", True)):
      if country:
        self.params.put("OsmLocationName", country, block=True)
      assert self.osm.tw_limits_shown() == shown


class TestPages(OpenpilotTestCase):
  def _page(self, cls, **values):
    page: Any = object.__new__(cls)
    start = mock.MagicMock()
    vars(page).update(_osm=SimpleNamespace(update_tw_limits=start), **values)
    return page, start

  def test_tici(self):
    for state, starts, asks in ((network(), True, None), (network(NetworkType.none), False, "alert"), (network(NetworkType.cell4G, True), False, "confirm")):
      dialogs: list = []
      page, start = self._page(tici_osm.OsmLayout, _push=dialogs.append)
      with mock.patch.object(tici_osm, "ui_state", state), mock.patch.object(tici_osm, "tr", plain), \
           mock.patch.object(tici_osm, "alert_dialog", lambda text: SimpleNamespace(kind="alert", text=text)), \
           mock.patch.object(tici_osm, "ConfirmDialog", lambda text, button, callback: SimpleNamespace(kind="confirm", text=text, callback=callback)):
        page._tw_limits_prompt()
        assert start.called == starts and [d.kind for d in dialogs] == ([asks] if asks else [])
        if asks == "confirm":
          assert "12 MB" in dialogs[0].text and "metered" in dialogs[0].text
          dialogs[0].callback(tici_osm.DialogResult.CONFIRM)
          start.assert_called_once()

  def test_mici(self):
    for state, starts, asks in ((network(), True, None), (network(NetworkType.none), False, "alert"), (network(NetworkType.cell4G, True), False, "confirm")):
      shown: list = []
      confirm = mock.MagicMock(side_effect=lambda title, icon, on_confirm, red, shown=shown: shown.append(("confirm", on_confirm)))
      page, start = self._page(mici_osm.OsmLayoutMici, _update_icon=None, _confirm=confirm)
      with mock.patch.object(mici_osm, "ui_state", state), mock.patch.object(mici_osm, "BigDialog", lambda title, text: ("alert", title)), \
           mock.patch.object(mici_osm, "gui_app", SimpleNamespace(push_widget=shown.append)):
        page._tw_limits_prompt()
      assert start.called == starts and [d[0] for d in shown] == ([asks] if asks else [])
      if asks == "confirm":
        shown[0][1]()
        start.assert_called_once()

  def test_ended(self):
    # the note is shown over the page, not over another dialog
    for cls, note, free in ((c, n, f) for c in (tici_osm.OsmLayout, mici_osm.OsmLayoutMici) for n in ("", "why") for f in (True, False)):
      pushed: list = []
      page, _ = self._page(cls, _last_refresh=1e12, _refresh_values=lambda: None, _handle_pending=lambda: None, _update_icon=None,
                           _downloading=lambda: False, _dialog_open=lambda free=free: not free, _push=pushed.append)
      page._osm = SimpleNamespace(tw_limits_ended=lambda note=note: note, downloading=lambda: False)
      gui_app = SimpleNamespace(push_widget=pushed.append, get_active_widget=lambda page=page, free=free: page if free else None)
      with mock.patch.object(tici_osm, "alert_dialog", lambda text: text), mock.patch.object(mici_osm, "gui_app", gui_app), \
           mock.patch.object(mici_osm, "SettingDescriptionDialog", lambda title, text, icon: text), \
           mock.patch.object(mici_osm.NavScroller, "_update_state", lambda self: None):
        page._update_state()
      assert pushed == (["why"] if note and free else []), (cls, note, free)

  def test_tici_source(self):
    page, _ = self._page(tici_osm.OsmLayout)
    for value, index in ((0, 0), (2, 2), (3, 0), (None, 0)):
      page._params = SimpleNamespace(get=lambda key, value=value, **kw: value)
      assert page._tw_limits_source_index() == index


class TestApp(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.params = Params()
    self.api = SettingsAPI(self.params)

  def _items(self):
    sections = self.api.schema(cast(Any, plain))["settings"]
    return {i["key"]: i for s in sections for i in s["settings"]}

  def _country(self, code):
    self.params.put("OsmLocationName", code, block=True)

  def test_items(self):
    self._country("US")
    assert not {TW_LIMITS_UPDATE, TW_LIMITS_SOURCE} & set(self._items())
    self._country("TW")
    self.params.put("TwLimitsDate", "2026-12-23", block=True)
    items = self._items()
    button, source = items[TW_LIMITS_UPDATE], items[TW_LIMITS_SOURCE]
    assert button["type"] == "button_item" and button["current_value"] == "2026-12-23" and button["enabled"] and "12 MB" in button["confirm"]
    assert button["description"] == osm_common.TW_LIMITS_DESC
    self.params.put("TwLimitsStatus", {"state": "done", "failed": ["provincial"], "refused": ["provincial"], "kept": {"provincial": "2026-11-20"}}, block=True)
    button = self._items()[TW_LIMITS_UPDATE]
    assert button["current_value"] == "2026-12-23 (provincial highways 2026-11-20)"
    assert "<br><br>provincial highways: the website" in button["description"] and "\n" not in button["description"]
    assert source["type"] == "text_spin_button_item" and source["options"] == TW_LIMITS_SOURCES and source["current_value"] == 0
    assert opview_osm.TW_UPDATE in opview_osm.KEYS and opview_osm.TW_SOURCE not in opview_osm.KEYS

  def test_put(self):
    self._country("TW")
    with self.assertRaises(SettingError):
      self.api.put(TW_LIMITS_UPDATE, 1)
    assert not self.params.get_bool(TW_LIMITS_UPDATE)
    self.api.put(TW_LIMITS_UPDATE, True)
    assert self.params.get_bool(TW_LIMITS_UPDATE)
    with self.assertRaises(SettingError):  # one at a time
      self.api.put(TW_LIMITS_UPDATE, True)
    assert not self._items()[TW_LIMITS_UPDATE]["enabled"]
    self.api.put(TW_LIMITS_SOURCE, 1)
    assert self.params.get(TW_LIMITS_SOURCE) == 1
    for bad in (3, -1, "1", True):
      with self.assertRaises(SettingError):
        self.api.put(TW_LIMITS_SOURCE, bad)
