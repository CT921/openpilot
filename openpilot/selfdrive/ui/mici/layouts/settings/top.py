"""
TOP settings for the comma four (mici) UI. Same params and side effects as the comma 3/3X TOP panel
(selfdrive/ui/layouts/settings/top.py), laid out as mici cards.
"""
import threading
import time

from openpilot.common.params import Params
from openpilot.selfdrive.ui.lib import sound_volume
from openpilot.selfdrive.ui.layouts.settings.top_common import PAIRING_RESET_DESC, curve_speed_progress_text, reset_curve_speed
from openpilot.selfdrive.ui.layouts.settings.top_common import TOP_TOGGLES, DISENGAGED_ONLY, SUB_SETTINGS, CURVE_SPEED_RESET, load_car_list, apply_toggle, \
  lag_learning_locked, opview_locked, PHONE_SSH_ENDED, PhoneSsh, driving_model_options, driving_model_texts, pick_driving_model, NOT_SELECTED, \
  restart_locked, CAR_MODEL_DESC
from openpilot.selfdrive.ui.mici.widgets.button import BigButton, BigParamControl
from openpilot.selfdrive.ui.mici.widgets.dialog import BigConfirmationDialog
from openpilot.selfdrive.ui.mici.widgets.dialog import BigDialog
from openpilot.selfdrive.ui.mici.widgets.top_controls import VolumeButton
from openpilot.selfdrive.ui.mici.widgets.top_dialogs import CompactOptionDialog, elide_value
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.widgets.scroller import NavScroller
from openpilot.top.system.opview_api.pairing import pairing_code, reset_pairing_code

PHONE_NAME_WIDTH = 180  # px in a value's size, a line of the title: the name of the phone that asks for SSH
# short card titles in the mici style, same order as TOP_TOGGLES
DESCRIBED_TOGGLES = ("CurveSpeedLearning", "FleetManagerPairing", "OpviewStreamPairing", "LaneCentering", "toyota_bsm")
MICI_TITLES = {
  "QuietDrive": tr_noop("quiet drive"),
  "OnroadScreenOff": tr_noop("driving screen off"),
  "dp_atl": tr_noop("lateral always on"),
  "NNFF": tr_noop("NNFF torque control"),
  "DisableLateralLagLearning": tr_noop("disable steering delay learning"),
  "LaneCentering": tr_noop("lane centering correction"),
  "topsng": tr_noop("stop and go"),
  "sng_e2e": tr_noop("experimental mode in stop and go"),
  "ToyotaTune": tr_noop("TSS-P longitudinal tuning"),
  "Dynamic_Follow": tr_noop("dynamic follow distance"),
  "SmoothStops": tr_noop("smooth stops"),
  "NudgelessLaneChange": tr_noop("blinker lane change"),
  "road_edge_detection": tr_noop("road edge detection"),
  "SmartCruiseControlVision": tr_noop("vision turn control"),
  "SmartCruiseControlMap": tr_noop("map turn control"),
  "CurveSpeedLearning": tr_noop("learn turn speeds"),
  "fleetmanager": tr_noop("local file server"),
  "FleetManagerPairing": tr_noop("pairing code for file server"),
  "dp_dev_opview": tr_noop("opview phone display"),
  "OpviewStreamPairing": tr_noop("pairing code for opview live view"),
  "toyota_stock_long": tr_noop("toyota stock longitudinal"),
  "ToyotaDriveMode": tr_noop("toyota drive mode button"),
  "toyotaautolock": tr_noop("door auto lock"),
  "toyotaautounlock": tr_noop("door auto unlock"),
  "AleSato_AutomaticBrakeHold": tr_noop("automatic brake hold"),
  "toyota_bsm": tr_noop("fix toyota BSM signal"),
  "ReverseAccChange": tr_noop("ACC +/- long press reverse"),
}
AUTO_DETECT = tr_noop("auto detect")  # an option value: shown with tr()
HIDDEN_BRANDS = {"MOCK"}


def steering() -> bool:
  # TOP: openpilot steers, engaged or with ALKA alone
  return restart_locked(ui_state.engaged, ui_state.alka_active)


def car_brand(car: str) -> str:
  return car.split("_", 1)[0]


def car_model_name(car: str) -> str:
  """TOYOTA_COROLLA_TSS2 -> COROLLA TSS2"""
  parts = car.split("_", 1)
  return parts[1].replace("_", " ") if len(parts) > 1 else car


class TopLayoutMici(NavScroller):
  def __init__(self):
    super().__init__()
    self._params = Params()

    self._car_list: list[str] = []
    self._car_list_loading = False
    self._pending_open = False
    # TOP (F-14): as on the tici, a long press says it applies once the device restarts
    self._car_btn = BigButton(tr("car model"), self._car_value(), gui_app.texture("icons/road.png", 64, 64),
                              description=tr(CAR_MODEL_DESC))
    self._car_btn.set_click_callback(self._open_car_dialog)
    # TOP (F-14): only offroad (force offroad too), as in opview and on the tici; checked again on confirm
    self._car_btn.set_enabled(lambda: not self._car_list_loading and ui_state.is_offroad())

    # TOP: driving model list (top/selfdrive/modeld), refreshed a few times a second in _update_state
    self._model_texts = ("", "", "")
    self._model_texts_t = 0.
    self._model_btn = BigButton(tr("driving model"), "", gui_app.texture("icons/road.png", 64, 64))
    self._model_btn.set_click_callback(self._open_model_dialog)
    # not while openpilot steers (ALKA too), like the other settings that restart it (a new model does, at a stop)
    self._model_btn.set_enabled(lambda: not steering())

    self._toggles: dict[str, BigParamControl] = {}
    for param, title, desc, _icon in TOP_TOGGLES:
      # TOP: Learn Turn Speeds' description on a long press (what it learns from, the 14 % at most, rain): its card has none
      toggle = BigParamControl(tr(MICI_TITLES.get(param, title.lower())), param,
                               toggle_callback=lambda checked, p=param: self._toggle_callback(p, checked),
                               description=tr(desc) if param in DESCRIBED_TOGGLES else "")
      if param in DISENGAGED_ONLY:
        toggle.set_enabled(lambda: not steering())
      self._toggles[param] = toggle

    # TOP: navigation (on the maps page, osm.py) turns opview on and keeps it on, as on the comma 3/3X
    self._toggles["dp_dev_opview"].set_enabled(lambda: not opview_locked(ui_state.navigation_enabled))

    # the opview app (settings and drives) and the local file server ask for this code once
    # TOP: with the options of the one that's on, opview's with both. Tapped, a new one (slide to confirm); a long press says
    # what that's for
    self._opview_code_btn, self._fleet_code_btn = (
      BigButton(tr("pairing code"), "", gui_app.texture("icons/road.png", 64, 64), description=tr(PAIRING_RESET_DESC)) for _ in range(2))
    for button in (self._opview_code_btn, self._fleet_code_btn):
      button.set_click_callback(self._pairing_reset_prompt)
    self._opview_code_btn.set_visible(lambda: self._is_on("dp_dev_opview"))
    self._fleet_code_btn.set_visible(lambda: self._is_on("fleetmanager") and not self._is_on("dp_dev_opview"))

    # TOP: how much Learn Turn Speeds learned; reset (slide to confirm) with the car off, as on the comma 3/3X
    self._curve_reset_icon = gui_app.texture("icons_mici/settings/device/uninstall.png", 64, 64)
    self._curve_reset_btn = BigButton(tr("learned turn speeds"), "-", self._curve_reset_icon)
    self._curve_reset_btn.set_click_callback(self._curve_reset_prompt)
    self._curve_reset_btn.set_enabled(lambda: ui_state.is_offroad())

    # TOP: an option is only there while its setting is on, as on the comma 3/3X
    for sub, parent in SUB_SETTINGS.items():
      option = self._curve_reset_btn if sub == CURVE_SPEED_RESET else self._toggles[sub]
      option.set_visible(lambda p=parent: self._is_on(p))

    # TOP: a phone that asked for SSH in topview, first of the cards; its code is on it, to compare with the app's
    self._phone_ssh = PhoneSsh(self._params)
    self._phone_ssh_btn = BigButton(tr("remove phone SSH"), "", gui_app.texture("icons_mici/settings/developer/ssh.png", 56, 64))
    self._phone_ssh_btn.set_click_callback(self._phone_ssh_prompt)
    self._phone_ssh_btn.set_enabled(lambda: ui_state.is_offroad())
    self._phone_ssh_btn.set_visible(lambda: self._phone_ssh.shown)

    self._alert_volume = VolumeButton(tr("alert volume"), sound_volume.ALERTS, tr(sound_volume.ALERTS_DESC))
    after = {"QuietDrive": self._alert_volume,
             "CurveSpeedLearning": self._curve_reset_btn, "fleetmanager": self._fleet_code_btn, "dp_dev_opview": self._opview_code_btn}
    widgets = []
    for param, toggle in self._toggles.items():
      widgets.append(toggle)
      if param in after:
        widgets.append(after[param])
    self._scroller.add_widgets([self._phone_ssh_btn, self._car_btn, self._model_btn, *widgets])

  def _is_on(self, param: str) -> bool:
    return self._toggles[param]._checked

  def _show_code(self, code: str):
    for button in (self._opview_code_btn, self._fleet_code_btn):
      button.set_value(code)

  def show_event(self):
    super().show_event()
    self._refresh()

  def _refresh(self):
    for toggle in self._toggles.values():
      toggle.refresh()
    self._alert_volume.refresh()
    if opview_locked(self._params.get_bool("NavigationEnabled")):
      # navigation turned it on (top_common.apply_toggle): shown on, and on, even if it was turned off since
      self._params.put_bool("dp_dev_opview", True)
      self._toggles["dp_dev_opview"].set_checked(True)
    self._car_btn.set_value(self._car_value())
    self._show_code(pairing_code(self._params))
    self._curve_reset_btn.set_value(curve_speed_progress_text(self._params))
    self._lock_lag_toggle()

  def _curve_reset_prompt(self):
    def confirmed():
      if ui_state.is_offroad():
        reset_curve_speed(self._params)
      self._curve_reset_btn.set_value(curve_speed_progress_text(self._params))
    gui_app.push_widget(BigConfirmationDialog(tr("slide to reset\nlearned turn speeds"), self._curve_reset_icon, confirmed, red=True))

  def _pairing_reset_prompt(self):
    def confirmed():
      self._show_code(reset_pairing_code(self._params))
    gui_app.push_widget(BigConfirmationDialog(tr("slide to reset\npairing code"), self._curve_reset_icon, confirmed, red=True))

  def _phone_ssh_prompt(self):
    request = self._phone_ssh.request

    def confirmed():
      if not ui_state.is_offroad():
        return
      if request is not None:
        if not self._phone_ssh.allow(request):
          gui_app.push_widget(BigDialog("", tr(PHONE_SSH_ENDED)))
      else:
        self._phone_ssh.remove()
    icon = gui_app.texture("icons_mici/settings/developer/ssh.png", 56, 64)
    text = tr("slide to remove\nSSH for phones") if request is None else tr("slide to allow\n{}").format(self._phone_ssh.code)
    gui_app.push_widget(BigConfirmationDialog(text, icon, confirmed, red=request is None))

  def _lock_lag_toggle(self, locked: bool | None = None):
    lag = self._toggles["DisableLateralLagLearning"]
    if locked is None:
      locked = lag_learning_locked(self._params)
    if locked:
      lag.set_checked(True)
    # TOP: and, as the other restart toggles, not while openpilot steers (a plain bool here dropped that lock)
    lag.set_enabled(lambda: not locked and not steering())

  def _toggle_callback(self, param: str, checked: bool):
    # BigParamControl writes the param right after this, apply_toggle writes it too (with the side effects)
    apply_toggle(self._params, param, checked)
    if param == "NNFF":
      self._lock_lag_toggle(checked)  # the write is non-blocking, don't read NNFF back

  # *** car selection ***

  def _selected_car(self) -> str:
    """TOP: the forced car model, "" for automatic detection: unset, or NOT_SELECTED as the opview app writes it (and as
    launch_env.sh reads it)"""
    car = self._params.get("CarModel") or ""
    return "" if car == NOT_SELECTED else car

  def _car_value(self) -> str:
    if self._car_list_loading:
      return tr("loading...")
    car = self._selected_car()
    return elide_value(car.replace("_", " ")) if car else tr(AUTO_DETECT)

  def _open_car_dialog(self):
    if self._car_list:
      self._show_car_dialog()
      return

    def load():
      self._car_list = load_car_list()
      self._car_list_loading = False

    self._car_list_loading = True
    self._pending_open = True
    self._car_btn.set_value(self._car_value())
    threading.Thread(target=load, daemon=True).start()

  def _show_car_dialog(self):
    """Two steps on the small screen: brand, then the brand's models (names without the brand)."""
    current = self._selected_car()
    brands = sorted({car_brand(c) for c in self._car_list} - HIDDEN_BRANDS)
    options = [AUTO_DETECT, *brands]
    dlg: CompactOptionDialog

    def on_confirm():
      if not ui_state.is_offroad():
        return
      brand = dlg.get_selected_option()
      if brand == AUTO_DETECT:
        self._params.remove("CarModel")
        self._car_btn.set_value(self._car_value())
      else:
        # runs after the brand picker is popped, the model picker gets its own show_event
        self._show_model_dialog(brand)

    current_brand = car_brand(current) if current else AUTO_DETECT
    dlg = CompactOptionDialog(options, current_brand if current_brand in options else AUTO_DETECT, right_btn_callback=on_confirm,
                              display={AUTO_DETECT: tr(AUTO_DETECT)})
    gui_app.push_widget(dlg)

  def _show_model_dialog(self, brand: str):
    cars = [c for c in self._car_list if car_brand(c) == brand]
    current = self._selected_car()
    dlg: CompactOptionDialog

    def on_confirm():
      if not ui_state.is_offroad():
        return
      self._params.put("CarModel", dlg.get_selected_option())
      self._car_btn.set_value(self._car_value())

    dlg = CompactOptionDialog(cars, current if current in cars else cars[0], right_btn_callback=on_confirm,
                              display={c: car_model_name(c) for c in cars})
    gui_app.push_widget(dlg)

  # *** driving model ***

  def _open_model_dialog(self):
    options = driving_model_options(self._params)
    ids = [i for i, _, _ in options]
    picked_id = self._model_texts[0] or driving_model_texts(self._params)[0]
    dlg: CompactOptionDialog

    def on_confirm():
      if steering():  # checked again: openpilot may have started steering while the dialog was open
        return
      entry = next((o for o in options if o[0] == dlg.get_selected_option()), None)
      if entry is not None:
        pick_driving_model(self._params, entry[2])
        self._model_texts_t = 0.

    dlg = CompactOptionDialog(ids, picked_id if picked_id in ids else ids[0], right_btn_callback=on_confirm,
                              display={i: name for i, name, _ in options})
    gui_app.push_widget(dlg)

  def _update_state(self):
    super()._update_state()
    self._phone_ssh.update()
    if self._phone_ssh.shown:
      request = self._phone_ssh.request
      self._phone_ssh_btn.set_text(tr("allow SSH\n{}").format(elide_value(request["name"], PHONE_NAME_WIDTH)) if request is not None else
                                   tr("remove phone SSH"))
      self._phone_ssh_btn.set_value(self._phone_ssh.code if request is not None else elide_value(", ".join(self._phone_ssh.phones)))
    if time.monotonic() > self._model_texts_t:
      self._model_texts_t = time.monotonic() + 0.5
      self._model_texts = driving_model_texts(self._params)
      self._model_btn.set_value(elide_value(self._model_texts[1]))
    # open the picker once the background car list load finishes
    if self._pending_open and not self._car_list_loading:
      self._pending_open = False
      self._car_btn.set_value(self._car_value())
      if self._car_list:
        self._show_car_dialog()
      else:
        gui_app.push_widget(BigDialog(tr("car list not available"), ""))
