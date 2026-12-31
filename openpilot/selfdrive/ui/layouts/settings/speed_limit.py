"""
Speed limit settings (raylib port of TOP's Qt SpeedLimitSettings / SpeedLimitPolicy, originally from sunnypilot).
"""
from collections.abc import Callable

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.selfdrive.ui.layouts.settings.speed_limit_common import CAMERA_VOICE_DESC, CAMERA_VOICE_TITLE, ENFORCEMENT, ENFORCEMENT_DESC, \
  ENFORCEMENT_TITLE, MOBILE_CAMERAS, MOBILE_CAMERAS_DESC, MOBILE_CAMERAS_TITLE, MODE_DESCRIPTIONS, OFFSET_DESCRIPTIONS, SIGN_ASSIST_DESC, \
  SIGN_DESC, SIGN_OPTIONS, SIGN_TITLE, SOURCE_DESCRIPTIONS, SPEED_CAMERA_VOICE, SPEED_LIMIT_SIGN, SpeedLimitMode, SpeedLimitOffsetType, \
  SpeedLimitSourcePolicy, _param_int, cameras_shown, sign_shown
from openpilot.selfdrive.ui.lib import sound_volume
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.selfdrive.ui.widgets.top_list import percent_slider_item, value_step_item
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.widgets import Widget
from openpilot.system.ui.widgets.list_view import button_item, multiple_button_item, toggle_item
from openpilot.system.ui.widgets.network import NavButton
from openpilot.system.ui.widgets.scroller_tici import Scroller

BACK_BUTTON_HEIGHT = 100
BACK_BUTTON_SPACING = 30


class SubPage(Widget):
  """A settings sub page: back button on top, a Scroller below."""

  def __init__(self, items: list[Widget], back_callback: Callable[[], None]):
    super().__init__()
    self._back_btn = NavButton(tr("Back"))
    self._back_btn.set_click_callback(back_callback)
    self._scroller = Scroller(items, line_separator=True, spacing=0)

  def show_event(self):
    self._scroller.show_event()

  def _render(self, rect: rl.Rectangle):
    self._back_btn.set_position(rect.x, rect.y)
    self._back_btn.render()
    content = rl.Rectangle(rect.x, rect.y + BACK_BUTTON_HEIGHT + BACK_BUTTON_SPACING, rect.width,
                           rect.height - BACK_BUTTON_HEIGHT - BACK_BUTTON_SPACING)
    self._scroller.render(content)


class SpeedLimitPolicyLayout(SubPage):
  def __init__(self, back_callback: Callable[[], None]):
    self._params = Params()
    self._policy = multiple_button_item(
      lambda: tr("Speed Limit Source"), self._description,
      buttons=[lambda: tr("Car Only"), lambda: tr("Map Only"), lambda: tr("Car First"), lambda: tr("Map First"), lambda: tr("Combined")],
      button_width=230,
      selected_index=_param_int(self._params, "SpeedLimitPolicy", SpeedLimitSourcePolicy.MAP_FIRST),
      callback=lambda index: self._params.put("SpeedLimitPolicy", index),
    )
    super().__init__([self._policy], back_callback)

  def _description(self) -> str:
    current = _param_int(self._params, "SpeedLimitPolicy", SpeedLimitSourcePolicy.MAP_FIRST)
    lines = []
    for policy, text in SOURCE_DESCRIPTIONS.items():
      lines.append(f"<b>{tr(text)}</b>" if policy == current else tr(text))
    return "<br>".join(lines)

  def show_event(self):
    super().show_event()
    self._policy.action_item.set_selected_button(_param_int(self._params, "SpeedLimitPolicy", SpeedLimitSourcePolicy.MAP_FIRST))
    self._policy.description_visible = True


class SpeedLimitLayout(SubPage):
  def __init__(self, back_callback: Callable[[], None]):
    self._params = Params()
    self._policy_page = SpeedLimitPolicyLayout(lambda: self._show_policy(False))
    self._showing_policy = False

    self._mode = multiple_button_item(
      lambda: tr("Speed Limit Mode"), lambda: tr(MODE_DESCRIPTIONS.get(self._mode_value(), MODE_DESCRIPTIONS[SpeedLimitMode.OFF])),
      buttons=[lambda: tr("Off"), lambda: tr("Info."), lambda: tr("Warning"), lambda: tr("Assist")],
      button_width=220,
      selected_index=self._mode_value(),
      callback=lambda index: self._params.put("SpeedLimitMode", index),
    )
    self._source = button_item(lambda: tr("Speed Limit Source"), lambda: tr("CUSTOMIZE"),
                               lambda: tr("Choose where the speed limit comes from: the car, OpenStreetMaps or both."),
                               callback=lambda: self._show_policy(True))
    self._offset_type = multiple_button_item(
      lambda: tr("Speed Limit Offset"), lambda: tr(OFFSET_DESCRIPTIONS.get(self._offset_type_value(), OFFSET_DESCRIPTIONS[SpeedLimitOffsetType.NONE])),
      buttons=[lambda: tr("None"), lambda: tr("Fixed"), lambda: tr("Percent")],
      button_width=240,
      selected_index=self._offset_type_value(),
      callback=lambda index: self._params.put("SpeedLimitOffsetType", index),
    )
    self._offset = value_step_item(
      lambda: tr("Offset"), lambda: tr(OFFSET_DESCRIPTIONS.get(self._offset_type_value(), OFFSET_DESCRIPTIONS[SpeedLimitOffsetType.NONE])),
      get_value=lambda: _param_int(self._params, "SpeedLimitValueOffset", 0),
      set_value=lambda v: self._params.put("SpeedLimitValueOffset", v),
      min_value=-30, max_value=30, label=self._offset_unit,
    )
    self._offset.set_visible(lambda: self._offset_type_value() != SpeedLimitOffsetType.NONE)

    # TOP
    self._sign = multiple_button_item(
      lambda: tr(SIGN_TITLE), lambda: (tr(SIGN_DESC) + "\n" + tr(SIGN_ASSIST_DESC)).replace("\n", "<br>"),
      buttons=[lambda text=text: tr(text) for text in SIGN_OPTIONS],
      button_width=300,
      selected_index=_param_int(self._params, SPEED_LIMIT_SIGN, 0),
      callback=lambda index: self._params.put(SPEED_LIMIT_SIGN, index),
    )
    self._sign.set_visible(lambda: sign_shown(self._params))
    self._mobile_cameras = toggle_item(lambda: tr(MOBILE_CAMERAS_TITLE), lambda: tr(MOBILE_CAMERAS_DESC),
                                       initial_state=self._params.get_bool(MOBILE_CAMERAS),
                                       callback=lambda state: self._params.put_bool(MOBILE_CAMERAS, state))
    self._mobile_cameras.set_visible(lambda: cameras_shown(self._params))
    self._enforcement = toggle_item(lambda: tr(ENFORCEMENT_TITLE), lambda: tr(ENFORCEMENT_DESC), initial_state=self._params.get_bool(ENFORCEMENT),
                                    callback=lambda state: self._params.put_bool(ENFORCEMENT, state))
    self._enforcement.set_visible(lambda: cameras_shown(self._params))
    self._camera_voice = toggle_item(lambda: tr(CAMERA_VOICE_TITLE), lambda: tr(CAMERA_VOICE_DESC),
                                     initial_state=self._params.get_bool(SPEED_CAMERA_VOICE),
                                     callback=lambda state: self._params.put_bool(SPEED_CAMERA_VOICE, state))
    self._camera_voice.set_visible(lambda: cameras_shown(self._params))
    self._camera_volume = percent_slider_item(
      lambda: tr(sound_volume.CAMERA_TITLE), lambda: tr(sound_volume.CAMERA_DESC), lambda: sound_volume.percent(self._params, sound_volume.CAMERA),
      lambda value: self._params.put(sound_volume.CAMERA, value, block=True), sound_volume.STEP)
    self._camera_volume.set_visible(lambda: cameras_shown(self._params) and self._camera_voice.action_item.get_state())

    super().__init__([self._mode, self._sign, self._mobile_cameras, self._enforcement, self._camera_voice, self._camera_volume, self._source,
                      self._offset_type, self._offset], back_callback)

  def _mode_value(self) -> int:
    return _param_int(self._params, "SpeedLimitMode", SpeedLimitMode.INFO)

  def _offset_type_value(self) -> int:
    return _param_int(self._params, "SpeedLimitOffsetType", SpeedLimitOffsetType.NONE)

  def _offset_unit(self) -> str:
    offset_type = self._offset_type_value()
    if offset_type == SpeedLimitOffsetType.PERCENT:
      return "%"
    if offset_type == SpeedLimitOffsetType.FIXED:
      return " km/h" if ui_state.is_metric else " mph"
    return ""

  def _show_policy(self, show: bool):
    self._showing_policy = show
    if show:
      self._policy_page.show_event()
    else:
      self.show_event()

  def show_event(self):
    super().show_event()
    self._mode.action_item.set_selected_button(self._mode_value())
    self._offset_type.action_item.set_selected_button(self._offset_type_value())
    self._sign.action_item.set_selected_button(_param_int(self._params, SPEED_LIMIT_SIGN, 0))
    self._mobile_cameras.action_item.set_state(self._params.get_bool(MOBILE_CAMERAS))
    self._enforcement.action_item.set_state(self._params.get_bool(ENFORCEMENT))
    self._camera_voice.action_item.set_state(self._params.get_bool(SPEED_CAMERA_VOICE))

  def _render(self, rect: rl.Rectangle):
    if self._showing_policy:
      self._policy_page.render(rect)
    else:
      super()._render(rect)
