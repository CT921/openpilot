"""TOP (B-70): the map download confirmation reads the network again as it's confirmed: metered now, without the warning
shown (the network changed while it was open), it asks again with it, rather than start gigabytes on mobile data"""
from types import SimpleNamespace
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import osm as tici_osm
from openpilot.selfdrive.ui.mici.layouts.settings import osm as mici_osm
from openpilot.system.ui.widgets import DialogResult


def network(metered: bool):
  return mock.MagicMock(sm={"deviceState": SimpleNamespace(networkMetered=metered)})


class TestOsmConfirm(OpenpilotTestCase):
  def _tici(self):
    page = object.__new__(tici_osm.OsmLayout)
    dialogs = []
    vars(page).update(_push=dialogs.append)
    return page, dialogs

  def test_tici_metered_since_it_opened(self):
    page, dialogs = self._tici()
    start = mock.MagicMock()
    state = network(False)
    with mock.patch.object(tici_osm, "ui_state", state), mock.patch.object(tici_osm, "tr", lambda t: t), \
         mock.patch.object(tici_osm, "ConfirmDialog", lambda text, button, callback: SimpleNamespace(text=text, callback=callback)):
      page._confirm_download(on_confirm=start)
      assert "metered" not in dialogs[-1].text
      state.sm["deviceState"].networkMetered = True  # on mobile data now
      dialogs[-1].callback(DialogResult.CONFIRM)
      start.assert_not_called()
      assert len(dialogs) == 2 and "metered" in dialogs[-1].text  # asked again, with the warning
      dialogs[-1].callback(DialogResult.CONFIRM)
      start.assert_called_once()

  def test_tici_unchanged(self):
    for metered in (False, True):
      page, dialogs = self._tici()
      start = mock.MagicMock()
      with mock.patch.object(tici_osm, "ui_state", network(metered)), mock.patch.object(tici_osm, "tr", lambda t: t), \
           mock.patch.object(tici_osm, "ConfirmDialog", lambda text, button, callback: SimpleNamespace(text=text, callback=callback)):
        page._confirm_download(on_confirm=start)
        dialogs[-1].callback(DialogResult.CONFIRM)
        dialogs[-1].callback(DialogResult.CANCEL)
      start.assert_called_once()
      assert len(dialogs) == 1, metered

  def test_tici_delete_not_a_download(self):
    # the delete confirmation: no metered warning (it isn't a download), not asked again
    page, dialogs = self._tici()
    delete = mock.MagicMock()
    state = network(True)
    with mock.patch.object(tici_osm, "ui_state", state), mock.patch.object(tici_osm, "tr", lambda t: t), \
         mock.patch.object(tici_osm, "ConfirmDialog", lambda text, button, callback: SimpleNamespace(text=text, callback=callback)):
      page._confirm_download("delete them?", "Yes", delete, download=False)
      assert "metered" not in dialogs[-1].text
      dialogs[-1].callback(DialogResult.CONFIRM)
    delete.assert_called_once()

  def test_mici_metered_since_it_opened(self):
    page = object.__new__(mici_osm.OsmLayoutMici)
    prompts = []
    start = mock.MagicMock()
    vars(page).update(_confirm=lambda title, icon, on_confirm, red=False: prompts.append((title, on_confirm, red)),
                      _update_icon=None, _start_download=start)
    state = network(False)
    with mock.patch.object(mici_osm, "ui_state", state):
      page._download_prompt()
      assert prompts[-1][2] is False
      state.sm["deviceState"].networkMetered = True
      prompts[-1][1]()
      start.assert_not_called()
      assert len(prompts) == 2 and prompts[-1][2] is True and "metered" in prompts[-1][0]
      prompts[-1][1]()
    start.assert_called_once()

  def test_no_delete_button_with_the_car_on(self):
    # TOP: maps not deleted while driving (OsmState.delete_maps refuses it too): the button off on both pages
    for mod, cls in ((tici_osm, tici_osm.OsmLayout), (mici_osm, mici_osm.OsmLayoutMici)):
      page = object.__new__(cls)
      osm = SimpleNamespace(downloading=lambda: False)
      vars(page).update(_busy="", _osm=osm, _downloading=osm.downloading)
      for started in (False, True):
        with mock.patch.object(mod, "ui_state", SimpleNamespace(is_offroad=lambda s=started: not s)):
          assert page._delete_enabled() is not started, (cls, started)
      vars(page).update(_busy="Deleting...")
      with mock.patch.object(mod, "ui_state", SimpleNamespace(is_offroad=lambda: True)):
        assert not page._delete_enabled()
