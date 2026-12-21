"""
T.O.P settings panel (raylib port of TOP's Qt TimpilotPanel).
"""
import threading
import time

from openpilot.common.params import Params
from openpilot.selfdrive.ui.layouts.settings.top_common import TOP_TOGGLES, DISENGAGED_ONLY, NOT_SELECTED, CAR_MODEL_DESC, load_car_list, \
  restart_locked, \
  apply_toggle, lag_learning_locked, opview_description, driving_model_html, driving_model_options, driving_model_texts, pick_driving_model
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.widgets import Widget, DialogResult
from openpilot.system.ui.widgets.confirm_dialog import alert_dialog
from openpilot.system.ui.widgets.list_view import button_item, toggle_item
from openpilot.system.ui.widgets.option_dialog import MultiOptionDialog
from openpilot.system.ui.widgets.scroller_tici import Scroller


def steering() -> bool:
  # TOP: openpilot steers, engaged or with ALKA alone
  return restart_locked(ui_state.engaged, ui_state.alka_active)


class TopLayout(Widget):
  def __init__(self):
    super().__init__()
    self._params = Params()
    self._car_dialog: MultiOptionDialog | None = None
    self._car_list: list[str] = []
    self._car_list_loading = False
    self._pending_open = False

    self._car_btn = button_item(lambda: tr("Car Model"), self._car_button_text,
                                lambda: tr(CAR_MODEL_DESC),
                                callback=self._open_car_dialog, enabled=lambda: not self._car_list_loading and ui_state.is_offroad())

    # TOP: driving model list (top/selfdrive/modeld), refreshed a few times a second in _update_state
    self._model_dialog: MultiOptionDialog | None = None
    self._model_texts = ("", "", "")
    self._model_texts_t = 0.
    self._model_btn = button_item(lambda: tr("Driving Model"), lambda: self._model_texts[1],
                                  lambda: driving_model_html(self._model_texts[2]),
                                  callback=self._open_model_dialog, enabled=lambda: not steering())

    self._toggles = {}
    for param, title, desc, icon in TOP_TOGGLES:
      enabled = (lambda: not steering()) if param in DISENGAGED_ONLY else True
      # descriptions are rendered as HTML: newlines need <br>
      desc_fn = opview_description(self._params, desc) if param == "dp_dev_opview" else (lambda d=desc: tr(d))
      self._toggles[param] = toggle_item(lambda t=title: tr(t), lambda f=desc_fn: f().replace("\n", "<br>"), self._params.get_bool(param),
                                         callback=lambda state, p=param: self._toggle_callback(p, state), icon=icon, enabled=enabled)

    self._scroller = Scroller([self._car_btn, self._model_btn, *self._toggles.values()], line_separator=True, spacing=0)

  def show_event(self):
    self._scroller.show_event()
    self._refresh_toggles()

  def _render(self, rect):
    self._scroller.render(rect)

  # *** toggles ***

  def _refresh_toggles(self):
    for param, item in self._toggles.items():
      item.action_item.set_state(self._params.get_bool(param))
    self._lock_lag_toggle(lag_learning_locked(self._params))

  def _lock_lag_toggle(self, nnff_on: bool):
    # NNFF always runs on a fixed delay, so with NNFF on, delay learning is switched off and locked
    lag = self._toggles["DisableLateralLagLearning"]
    if nnff_on:
      self._params.put_bool("DisableLateralLagLearning", True)
      lag.action_item.set_state(True)
    # TOP: and, as the other restart toggles, not while openpilot steers (a plain bool here dropped that lock)
    lag.action_item.set_enabled(lambda: not nnff_on and not steering())

  def _toggle_callback(self, param: str, state: bool):
    apply_toggle(self._params, param, state)
    if param == "NNFF":
      self._lock_lag_toggle(state)  # the write is non-blocking, don't read NNFF back

  # *** car selection ***

  def _car_button_text(self) -> str:
    car = self._params.get("CarModel") or NOT_SELECTED
    if self._car_list_loading:
      return tr("LOADING")
    return tr("SELECT") if car == NOT_SELECTED else car

  def _open_car_dialog(self):
    if self._car_list:
      self._show_car_dialog()
      return

    def load():
      self._car_list = load_car_list()
      self._car_list_loading = False

    self._car_list_loading = True
    self._pending_open = True
    threading.Thread(target=load, daemon=True).start()

  def _show_car_dialog(self):
    current = self._params.get("CarModel") or NOT_SELECTED
    options = [NOT_SELECTED, *self._car_list]

    def on_close(result: int):
      # TOP (F-14): only offroad (force offroad too), as in opview: it applies once the device restarts, so a change on
      # the road looked applied and wasn't. Checked again for the dialog's time
      if result == DialogResult.CONFIRM and self._car_dialog is not None and ui_state.is_offroad():
        selection = self._car_dialog.selection
        if selection == NOT_SELECTED:
          self._params.remove("CarModel")
        else:
          self._params.put("CarModel", selection)
      self._car_dialog = None

    self._car_dialog = MultiOptionDialog(tr("Select your car"), options, current if current in options else NOT_SELECTED, callback=on_close)
    gui_app.push_widget(self._car_dialog)

  # *** driving model ***

  def _open_model_dialog(self):
    options = driving_model_options(self._params)
    names = [name for _, name, _ in options]
    picked_id = self._model_texts[0] or driving_model_texts(self._params)[0]
    current = next((name for i, name, _ in options if i == picked_id), names[0])

    def on_close(result: int):
      # not while openpilot steers (ALKA too), like the other settings that restart it (a new model does, at a stop).
      # Checked again: it may have started steering while the dialog was open
      if result == DialogResult.CONFIRM and self._model_dialog is not None and not steering():
        entry = next((o for o in options if o[1] == self._model_dialog.selection), None)
        if entry is not None:
          pick_driving_model(self._params, entry[2])
          self._model_texts_t = 0.
      self._model_dialog = None

    self._model_dialog = MultiOptionDialog(tr("Select a driving model"), names, current, callback=on_close)
    gui_app.push_widget(self._model_dialog)

  def _update_state(self):
    if time.monotonic() > self._model_texts_t:
      self._model_texts_t = time.monotonic() + 0.5
      self._model_texts = driving_model_texts(self._params)

    # open the dialog once the background car list load finishes
    if self._pending_open and not self._car_list_loading:
      self._pending_open = False
      if self._car_list:
        self._show_car_dialog()
      else:
        gui_app.push_widget(alert_dialog(tr("Car list is not available.")))
