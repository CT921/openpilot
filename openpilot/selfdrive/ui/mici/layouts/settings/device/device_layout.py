import os
import threading
import time
import raylib_nb as rl
from collections.abc import Callable
from typing import Union

from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.common.time_helpers import system_time_valid
from openpilot.selfdrive.ui.mici.layouts.settings.device.prime import PrimeScroller
from openpilot.system.ui.widgets.scroller import NavRawScrollPanel, NavScroller
from openpilot.selfdrive.ui.mici.widgets.info import InfoLayoutMici
from openpilot.selfdrive.ui.mici.widgets.button import BigButton, BigCircleButton, BigToggle, BigParamControl
from openpilot.selfdrive.ui.mici.widgets.dialog import BigDialog, BigConfirmationDialog
from openpilot.selfdrive.ui.mici.widgets.top_dialogs import FootageDialogMici, LanguageDialog, TextModalMici
from openpilot.selfdrive.ui.layouts.settings.top_common import read_error_log, error_log_html, run_flash_panda, restart_locked
from openpilot.top.system.flash_panda import flash_allowed
from openpilot.selfdrive.ui.mici.onroad.cabin_camera_dialog import CabinCameraDialog
from openpilot.selfdrive.ui.mici.layouts.onboarding import TrainingGuide, TermsPage
from openpilot.selfdrive.ui.layouts.settings.common import restart_needed_callback
from openpilot.system.ui.lib.application import gui_app, MousePos
from openpilot.system.ui.lib.multilang import multilang, tr
from openpilot.selfdrive.ui.lib.language import FLASH_PANDA_THREAD
from openpilot.selfdrive.ui.ui_state import device, ui_state
from openpilot.system.ui.widgets.html_render import HtmlRenderer
from openpilot.system.athena.registration import UNREGISTERED_DONGLE_ID


class ReviewTermsPage(TermsPage, NavScroller):
  """TermsPage with NavWidget swipe-to-dismiss for reviewing in device settings."""
  def __init__(self):
    super().__init__(on_accept=self.dismiss, on_decline=self.dismiss)
    self._terms_header.set_visible(False)
    self._must_accept_card.set_visible(False)
    self._accept_button.set_visible(False)
    self._decline_button.set_visible(False)


class ReviewTrainingGuide(TrainingGuide):
  def show_event(self):
    super().show_event()
    device.set_override_interactive_timeout(300)

  def hide_event(self):
    super().hide_event()
    device.set_override_interactive_timeout(None)
    ui_state.params.put_bool("IsDriverViewEnabled", False)


class MiciFccModal(NavRawScrollPanel):
  def __init__(self, file_path: str | None = None, text: str | None = None):
    super().__init__()
    self._content = HtmlRenderer(file_path=file_path, text=text)
    self._fcc_logo = gui_app.texture("icons_mici/settings/device/fcc_logo.png", 76, 64)

  def _render(self, rect: rl.Rectangle):
    content_height = self._content.get_total_height(int(rect.width))
    content_height += self._fcc_logo.height + 20

    scroll_content_rect = rl.Rectangle(rect.x, rect.y, rect.width, content_height)
    scroll_offset = round(self._scroll_panel.update(rect, scroll_content_rect.height))

    fcc_pos = rl.Vector2(rect.x + 20, rect.y + 20 + scroll_offset)

    scroll_content_rect.y += scroll_offset + self._fcc_logo.height + 20
    self._content.render(scroll_content_rect)

    rl.draw_texture_ex(self._fcc_logo, fcc_pos, 0.0, 1.0, rl.WHITE)


def _engaged_confirmation_click(callback: Callable, action_text: str, icon: rl.Texture, exit_on_confirm: bool = True, red: bool = False,
                                restart: bool = False):
  # TOP: one that restarts openpilot (restart) isn't done while ALKA alone steers either
  def locked() -> bool:
    return restart_locked(ui_state.engaged, ui_state.alka_active) if restart else ui_state.engaged

  if not locked():
    def confirm_callback():
      # Check engaged again in case it changed while the dialog was open
      # TODO: if true, we stay on the dialog if not exit_on_confirm until normal onroad timeout
      if not locked():
        callback()

    gui_app.push_widget(BigConfirmationDialog(tr("slide to\n{}").format(action_text.lower()), icon, confirm_callback,
                                              exit_on_confirm=exit_on_confirm, red=red))
  else:
    gui_app.push_widget(BigDialog("", tr("Disengage to {}").format(action_text)))


class EngagedConfirmationCircleButton(BigCircleButton):
  def __init__(self, title: str, icon: rl.Texture, callback: Callable[[], None], exit_on_confirm: bool = True,
               red: bool = False, icon_offset: tuple[int, int] = (0, 0), *, description: str = ""):
    super().__init__(icon, red, icon_offset, description=description, title=title)
    self.set_click_callback(lambda: _engaged_confirmation_click(callback, title, icon, exit_on_confirm=exit_on_confirm, red=red))


class EngagedConfirmationButton(BigButton):
  def __init__(self, text: str, action_text: str, icon: rl.Texture, callback: Callable[[], None],
               exit_on_confirm: bool = True, red: bool = False, *, description: str = "",
               description_icon: Union[rl.Texture, None] = None, restart: bool = False):
    super().__init__(text, "", icon, description=description, description_icon=description_icon)
    self.set_click_callback(lambda: _engaged_confirmation_click(callback, action_text, icon, exit_on_confirm=exit_on_confirm, red=red,
                                                                restart=restart))


class DeviceInfoLayoutMici(InfoLayoutMici):
  def __init__(self):
    params = Params()
    super().__init__(tr("device ID"), params.get("DongleId") or 'N/A', tr("serial"), params.get("HardwareSerial") or 'N/A', width=380)


class PairBigButton(BigButton):
  def __init__(self):
    self._commacare_badge = gui_app.texture("icons_mici/settings/device/commacare.png", 27, 32)
    self._show_commacare = False
    self._comma_icon = gui_app.texture("icons_mici/settings/comma_icon.png", 33, 60)
    self._provider_icons = {provider: gui_app.texture(f"icons_mici/settings/device/paired_{provider}.png", 64, 64)
                           for provider in ("github", "google", "apple")}
    super().__init__(tr("pair to connect"), "connect.comma.ai", self._comma_icon)

  def _update_state(self):
    super()._update_state()

    self._show_commacare = (ui_state.prime_state.is_paired() and ui_state.prime_state.is_prime()
                            and ui_state.prime_state.has_commacare())
    if ui_state.prime_state.is_paired():
      self.set_icon(self._provider_icons.get(ui_state.prime_state.get_pairing_provider(), self._comma_icon))
      self.set_text(tr("paired"))
      if ui_state.prime_state.is_prime():
        self.set_value(tr("prime") if ui_state.prime_state.is_full_prime() else tr("prime lite"))
      else:
        self.set_value(tr("claim prime trial") if ui_state.prime_state.can_claim_prime_trial() else tr("upgrade to prime"))
    else:
      self.set_icon(self._comma_icon)
      self.set_text(tr("pair to connect"))
      self.set_value("connect.comma.ai")

  def _draw_subtitle(self, rect: rl.Rectangle):
    if self._show_commacare:
      y = rect.y + rect.height - self._commacare_badge.height
      rl.draw_texture_v(self._commacare_badge, rl.Vector2(rect.x, y), rl.WHITE)
      offset = self._commacare_badge.width + 14
      rect = rl.Rectangle(rect.x + offset, rect.y, rect.width - offset, rect.height)
    super()._draw_subtitle(rect)

  def _handle_mouse_release(self, mouse_pos: MousePos):
    super()._handle_mouse_release(mouse_pos)

    dlg: BigDialog | PrimeScroller
    if not system_time_valid():
      dlg = BigDialog("", tr("Please connect to Wi-Fi to complete initial pairing."))
    elif UNREGISTERED_DONGLE_ID == (ui_state.params.get("DongleId") or UNREGISTERED_DONGLE_ID):
      dlg = BigDialog("", tr("Device must be registered with the comma.ai backend to pair."))
    else:
      dlg = PrimeScroller()
    gui_app.push_widget(dlg)


class DeviceLayoutMici(NavScroller):
  def __init__(self):
    super().__init__()

    self._fcc_dialog: MiciFccModal | None = None
    self._pairing_button = PairBigButton()
    self._pending_pairing_grow_animation = False

    def power_off_callback():
      ui_state.params.put_bool("DoShutdown", True, block=True)

    def reboot_callback():
      ui_state.params.put_bool("DoReboot", True, block=True)

    def reset_calibration_callback():
      params = ui_state.params
      params.remove("CalibrationParams")
      params.remove("LiveTorqueParameters")
      params.remove("LiveParametersV2")
      params.remove("LiveDelay")
      params.remove("PitchOffset")  # TOP: learned from the calibrated pitch
      params.put_bool("OnroadCycleRequested", True, block=True)

    reset_calibration_btn = EngagedConfirmationButton(tr("reset calibration"), tr("reset"), gui_app.texture("icons_mici/settings/device/lkas.png", 122, 64),
                                                      reset_calibration_callback, restart=True,
                                                      description=tr("Mount the device within 4° left or right and 5° up or 9° down. openpilot calibrates " +
                                                                     "continuously; resetting is rarely needed. Resetting clears learned calibration."))

    reboot_btn = EngagedConfirmationCircleButton(tr("reboot"), gui_app.texture("icons_mici/settings/device/reboot.png", 64, 70),
                                                 reboot_callback, exit_on_confirm=False)

    self._power_off_btn = EngagedConfirmationCircleButton(tr("power off"), gui_app.texture("icons_mici/settings/device/power.png", 64, 66),
                                                          power_off_callback, exit_on_confirm=False, red=True)

    self._metric_toggle = BigToggle(tr("use metric units"), initial_state=ui_state.params.get_bool("IsMetric"), toggle_callback=self._on_metric_toggle)
    record_front = BigParamControl(tr("record & upload cabin camera"), "RecordFront",
                                   description_icon=gui_app.texture("icons_mici/settings/device/cameras.png", 64, 64),
                                   toggle_callback=restart_needed_callback, description=tr("Upload cabin camera data to help improve driver monitoring."))
    # TOP: these restart openpilot, so not while ALKA alone steers either
    record_front.set_enabled(False if ui_state.params.get_bool("RecordFrontLock") else (lambda: not restart_locked(ui_state.engaged, ui_state.alka_active)))
    record_mic = BigParamControl(tr("record & upload mic audio"), "RecordAudio", description_icon=gui_app.texture("icons_mici/microphone.png", 64, 64),
                                 toggle_callback=restart_needed_callback,
                                 description=tr("Record microphone audio while driving.\n" +
                                                "Audio is included in dashcam videos in comma connect."))
    record_mic.set_enabled(lambda: not restart_locked(ui_state.engaged, ui_state.alka_active))
    self._param_toggles = (("RecordFront", record_front), ("RecordAudio", record_mic))

    regulatory_btn = BigButton(tr("regulatory info"), "", gui_app.texture("icons_mici/settings/device/info.png", 64, 64))
    regulatory_btn.set_click_callback(self._on_regulatory)

    cabin_cam_btn = BigButton(tr("driver\ncamera preview"), "", gui_app.texture("icons_mici/settings/device/cameras.png", 64, 64),
                              description=tr("Preview the cabin camera to check driver monitoring visibility. The vehicle must be off."))
    cabin_cam_btn.set_click_callback(lambda: gui_app.push_widget(CabinCameraDialog()))
    cabin_cam_btn.set_enabled(lambda: ui_state.is_offroad())

    # TOP
    footage_btn = BigButton(tr("navigation\n& dashcam"), "", gui_app.texture("icons_mici/settings/device/cameras.png", 64, 64))
    footage_btn.set_click_callback(lambda: gui_app.push_widget(FootageDialogMici()))

    self._flash_status = ""
    self._flash_panda_btn = EngagedConfirmationButton(tr("flash panda"), tr("flash panda"), gui_app.texture("icons_mici/settings/device/update.png", 64, 75),
                                                      self._start_flash_panda)
    # TOP (F-11): only with the car off (pandad.py refuses it onroad too)
    self._flash_panda_btn.set_enabled(lambda: not self._flash_status and flash_allowed(ui_state.is_offroad(), ui_state.ignition))

    # dp_device_offroad: hardwared keeps openpilot offroad while set, cleared on manager start
    self._offroad_toggle = BigParamControl(tr("force offroad mode"), "dp_device_offroad")
    self._offroad_toggle.set_enabled(lambda: not ui_state.engaged)

    error_log_btn = BigButton(tr("error log"), "", gui_app.texture("icons_mici/settings/device/info.png", 64, 64))
    error_log_btn.set_click_callback(self._show_error_log)

    review_training_guide_btn = BigButton(tr("review\ntraining guide"), "", gui_app.texture("icons_mici/settings/device/info.png", 64, 64))
    review_training_guide_btn.set_click_callback(lambda: gui_app.push_widget(
      ReviewTrainingGuide(completed_callback=lambda: gui_app.pop_widgets_to(self, self._update_toggles))))
    review_training_guide_btn.set_enabled(lambda: ui_state.is_offroad())

    terms_btn = BigButton(tr("terms &\nconditions"), "", gui_app.texture("icons_mici/settings/device/info.png", 64, 64))
    terms_btn.set_click_callback(lambda: gui_app.push_widget(ReviewTermsPage()))

    # TOP: language, as in C3's device panel
    self._language_btn = BigButton(tr("language"), multilang.codes.get(multilang.language, ""))
    self._language_btn.set_click_callback(self._show_language_dialog)
    self._language_btn.set_enabled(lambda: ui_state.is_offroad())

    self._scroller.add_widgets([
      DeviceInfoLayoutMici(),
      self._pairing_button,
      self._language_btn,
      self._metric_toggle,
      record_front,
      record_mic,
      review_training_guide_btn,
      cabin_cam_btn,
      footage_btn,
      self._offroad_toggle,
      self._flash_panda_btn,
      error_log_btn,
      terms_btn,
      regulatory_btn,
      reset_calibration_btn,
      reboot_btn,
      self._power_off_btn,
    ])
    # TOP: power off also onroad like TOP's Qt UI (upstream hides it), refused while engaged

    ui_state.add_engaged_transition_callback(self._update_toggles)

  def _on_metric_toggle(self, state: bool):
    ui_state.params.put_bool("IsMetric", state, block=True)
    ui_state.update_params()

  def _update_toggles(self):
    # mirror external param changes
    self._metric_toggle.set_checked(ui_state.params.get_bool("IsMetric"))
    for key, item in self._param_toggles:
      item.set_checked(ui_state.params.get_bool(key))

  def _update_state(self):
    super()._update_state()
    self._flash_panda_btn.set_value(self._flash_status or tr("reinstall firmware"))  # TOP
    if self._pending_pairing_grow_animation:
      btn_right = self._pairing_button.rect.x + self._pairing_button.rect.width
      visible_right = self._rect.x + self._rect.width
      if btn_right < visible_right + 50:
        self._pending_pairing_grow_animation = False
        self._pairing_button.trigger_grow_animation()

  def show_event(self):
    super().show_event()
    self._offroad_toggle.refresh()  # TOP
    self._update_toggles()
    ui_state.prime_state.start_onroad_fetch_window()
    if not ui_state.prime_state.is_paired():
      self.set_shown_callback(self._pairing_button.trigger_grow_animation)

  def hide_event(self):
    super().hide_event()
    self.set_shown_callback(None)
    self._pending_pairing_grow_animation = False

  def scroll_to_pairing(self):
    self._scroller._layout()
    offset = (self._pairing_button.rect.x + self._pairing_button.rect.width / 2) - (self._rect.x + self._rect.width / 2)
    self._scroller.scroll_to(offset, smooth=True, block_interrupt=True, block_widget_interaction=True)
    self._pending_pairing_grow_animation = True

  def _on_regulatory(self):
    if not self._fcc_dialog:
      self._fcc_dialog = MiciFccModal(os.path.join(BASEDIR, "openpilot/selfdrive/assets/offroad/mici_fcc.html"))
    gui_app.push_widget(self._fcc_dialog)

  # *** TOP ***

  def _show_language_dialog(self):
    names = list(multilang.languages)
    current = multilang.codes.get(multilang.language, names[0])

    def apply():
      code = multilang.languages.get(dialog.get_selected_option())
      # checked again on confirming: the car may have been started while it was open, and the UI restarts
      if code is None or code == multilang.language or not ui_state.is_offroad():
        return
      multilang.change_language(code)
      # C4's widgets take their text when they're made: the UI restarts in the new language (the manager starts it again)
      gui_app.request_close()

    dialog = LanguageDialog(names, current, right_btn_callback=apply)
    gui_app.push_widget(dialog)

  def _start_flash_panda(self):
    # TOP (B-67): checked again on confirming: the slide checks engaged only (not engaged in forced offroad), and the
    # car may have been started while it was open
    if not flash_allowed(ui_state.is_offroad(), ui_state.ignition):
      gui_app.push_widget(BigDialog("", tr("turn the car off to flash the panda")))
      return

    def flash():
      self._flash_status = tr("flashing...")
      if run_flash_panda():
        self._flash_status = tr("flashed, rebooting...")
        time.sleep(3)
        # TOP (B-67): only with the car still off: the panda already runs the new firmware, the reboot can wait
        if flash_allowed(ui_state.is_offroad(), ui_state.ignition):
          ui_state.params.put_bool("DoReboot", True)
          return
        self._flash_status = tr("flashed")
        time.sleep(3)
        self._flash_status = ""
      else:
        self._flash_status = tr("failed")
        time.sleep(3)
        self._flash_status = ""

    threading.Thread(target=flash, name=FLASH_PANDA_THREAD, daemon=True).start()

  def _show_error_log(self):
    text = read_error_log()
    if not text:
      gui_app.push_widget(BigDialog(tr("no error log"), ""))
      return
    gui_app.push_widget(TextModalMici(error_log_html(text)))
