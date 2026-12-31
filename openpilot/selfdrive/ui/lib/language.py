"""TOP: the device's language changed from topview (LanguageSetting, opview_api/settings.py): shown without a reboot"""
import threading

from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import multilang

FLASH_PANDA_THREAD = "flash_panda"


class LanguageFollower:
  def __init__(self, big_ui: bool):
    self._big_ui = big_ui

  def update(self) -> None:
    # ui_state reads the param in its thread. It can be from just before a change on the device itself, so it's read again here
    if ui_state.saved_language == multilang.language or not ui_state.is_offroad():
      return
    language = multilang.saved_language()
    if language == multilang.language:
      return
    if self._big_ui:
      # the comma three's texts are looked up as they're drawn, as with its own language setting
      multilang.show_language(language)
    elif not any(t.name == FLASH_PANDA_THREAD for t in threading.enumerate()):
      # the comma four's widgets take their text when they're made: the UI restarts, as with its own language setting
      # (the manager starts it again). Not while it flashes the panda, which would end halfway
      gui_app.request_close()
