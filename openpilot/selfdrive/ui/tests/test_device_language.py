"""TOP: the device's language changed from topview (lib/language.py)"""
import threading
from types import SimpleNamespace
from unittest import mock

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.lib import language
from openpilot.selfdrive.ui.lib.language import FLASH_PANDA_THREAD, LanguageFollower
from openpilot.system.ui.lib.multilang import multilang, tr


class TestLanguageFollower(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.params = Params()
    self.offroad = True
    self.ui_state = SimpleNamespace(saved_language="en", is_offroad=lambda: self.offroad)
    self.gui_app = mock.Mock()
    for patcher in (mock.patch.multiple(language, ui_state=self.ui_state, gui_app=self.gui_app), mock.patch.object(multilang, "_params", self.params)):
      patcher.start()
      self.addCleanup(patcher.stop)
    self.addCleanup(multilang.show_language, multilang.language)
    multilang.show_language("en")

  def change(self, code):
    self.params.put("LanguageSetting", code, block=True)
    self.ui_state.saved_language = code

  def test_comma_three_changes_while_running(self):
    follower = LanguageFollower(big_ui=True)
    follower.update()
    assert multilang.language == "en"
    self.change("zh-CHT")
    follower.update()
    assert multilang.language == "zh-CHT" and tr("Device") == "裝置"
    assert not self.gui_app.request_close.called

  def test_comma_four_restarts_its_ui(self):
    follower = LanguageFollower(big_ui=False)
    follower.update()
    assert not self.gui_app.request_close.called
    self.change("zh-CHT")
    follower.update()
    self.gui_app.request_close.assert_called_once()

  def test_only_with_the_car_off(self):
    self.change("zh-CHT")
    self.offroad = False
    for big_ui in (True, False):
      LanguageFollower(big_ui).update()
    assert multilang.language == "en" and not self.gui_app.request_close.called
    self.offroad = True  # once it's off
    LanguageFollower(True).update()
    assert multilang.language == "zh-CHT"

  def test_changed_on_the_device_itself(self):
    # ui_state's is from just before it: not back to the old one
    multilang.change_language("ja")
    for big_ui in (True, False):
      LanguageFollower(big_ui).update()
    assert multilang.language == "ja" and self.params.get("LanguageSetting") == "ja" and not self.gui_app.request_close.called

  def test_not_while_it_flashes_the_panda(self):
    self.change("zh-CHT")
    done = threading.Event()
    flash = threading.Thread(target=done.wait, name=FLASH_PANDA_THREAD, daemon=True)
    flash.start()
    follower = LanguageFollower(big_ui=False)
    follower.update()
    assert not self.gui_app.request_close.called
    done.set()
    flash.join()
    follower.update()
    self.gui_app.request_close.assert_called_once()
