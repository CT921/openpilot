"""TOP: controls of the comma four's settings, shared by its pages"""
from openpilot.common.params import Params
from openpilot.selfdrive.ui.lib import sound_volume
from openpilot.selfdrive.ui.mici.widgets.button import BigButton
from openpilot.selfdrive.ui.mici.widgets.top_dialogs import BigMultiOptionDialog
from openpilot.system.ui.lib.application import gui_app

VOLUMES = range(0, sound_volume.FULL + 1, sound_volume.STEP)


class VolumeButton(BigButton):
  """a volume in percent (sound_volume.py), picked on a wheel; the phone's slider has those between too"""
  def __init__(self, text: str, param: str, description: str):
    super().__init__(text, "", description=description)
    self._param = param
    self._volume_params = Params()
    self.set_click_callback(self._pick)
    self.refresh()

  def refresh(self):
    self.set_value(f"{sound_volume.percent(self._volume_params, self._param)}%")

  def _pick(self):
    dialog: BigMultiOptionDialog

    def on_confirm():
      self._volume_params.put(self._param, int(dialog.get_selected_option().rstrip("%")), block=True)
      self.refresh()

    now = sound_volume.percent(self._volume_params, self._param)
    dialog = BigMultiOptionDialog([f"{v}%" for v in VOLUMES], f"{min(VOLUMES, key=lambda v: abs(v - now))}%", right_btn_callback=on_confirm)
    gui_app.push_widget(dialog)
