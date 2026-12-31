"""TOP: the volumes the driver sets (sound_volume.py), as soundd plays them and as the phone sets them"""
import re
from types import SimpleNamespace
from unittest import mock

import numpy as np
import raylib_nb as rl

from openpilot.cereal import log, messaging
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.events import EVENTS, Alert
from openpilot.selfdrive.ui.lib import sound_volume
from openpilot.selfdrive.ui.lib.sound_volume import ALERTS, CAMERA, CAMERA_LEAST, STANDARD, alert_volume, camera_volume
from openpilot.selfdrive.ui.mici.widgets import top_controls
from openpilot.selfdrive.ui.soundd import Soundd
from openpilot.selfdrive.ui.widgets import top_list
from openpilot.system.ui.lib.application import MouseEvent, MousePos
from openpilot.top.system.opview_api.i18n import Translator
from openpilot.top.system.opview_api.settings import SettingError, SettingsAPI

AudibleAlert = log.SelfdriveState.AudibleAlert
OWN = np.linspace(0.05, 1., 20)  # soundd's


class TestVolumes(OpenpilotTestCase):
  def test_louder_with_each_percent(self):
    for volume, silent in ((lambda own, p: alert_volume(own, p, False), True), (lambda own, p: alert_volume(own, p, True), False), (camera_volume, True)):
      for own in OWN:
        volumes = [volume(own, p) for p in range(101)]
        assert volumes == sorted(volumes) and (volumes[0] == 0.) == silent and volumes[-1] == 1., volumes

  def test_with_the_noise(self):
    for p in (10, STANDARD, 80):
      alerts = [alert_volume(own, p, False) for own in OWN]
      assert alerts == sorted(alerts) and alerts[0] < alerts[-1]

  def test_standard_alerts_are_soundds_own(self):
    assert all(alert_volume(own, STANDARD, must) == own for own in OWN for must in (True, False))
    assert camera_volume(0.07, STANDARD) == CAMERA_LEAST and camera_volume(0.9, STANDARD) == 0.9

  def test_warnings_never_quieter(self):
    for own in OWN:
      assert alert_volume(own, 0, True) == own and alert_volume(own, 25, False) == own / 2

  def test_percent(self):
    params = Params()
    assert sound_volume.percent(params, ALERTS) == sound_volume.percent(params, CAMERA) == STANDARD
    for value, percent in ((0, 0), (37, 37), (100, 100), (101, 100), (-1, 0)):
      params.put(ALERTS, value, block=True)
      assert sound_volume.percent(params, ALERTS) == percent


class TestSoundd(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.params = Params()
    self.params.put("LanguageSetting", "zh-CHT", block=True)
    self.s = Soundd()
    self.s.current_volume = 0.2

  def _ratio(self, alert):
    self.s.current_alert = AudibleAlert.none
    self.s.update_alert(alert)
    return abs(self.s.get_sound_data(4000)).max() / abs(self.s.loaded_sounds[alert][:4000]).max()

  def test_alerts(self):
    for percent, chime, warning in ((0, 0., 0.2), (25, 0.1, 0.2), (50, 0.2, 0.2), (75, 0.2**0.5, 0.2**0.5), (100, 1., 1.)):
      self.s.alert_percent = percent
      assert abs(self._ratio(AudibleAlert.prompt) - chime) < 1e-3 and self.s.current_volume == 0.2
      for alert in (AudibleAlert.preAlert, AudibleAlert.promptRepeat, AudibleAlert.promptDistracted,
                    AudibleAlert.warningSoft, AudibleAlert.warningImmediateSystem, AudibleAlert.warningImmediateUser):
        assert abs(self._ratio(alert) - warning) < 1e-3, alert

  def test_warnings_by_what_they_say(self):
    # a sound several alerts have (prompt): whether it's a warning is in the alert. As the description says, whatever they're set to
    warnings, others = set(), set()
    self.s.alert_percent = 0
    for name, by_type in EVENTS.items():
      for alert in by_type.values():
        if isinstance(alert, Alert) and alert.audible_alert != AudibleAlert.none:
          msg = messaging.new_message("selfdriveState")
          msg.selfdriveState.alertSound, msg.selfdriveState.alertStatus = alert.audible_alert, alert.alert_status
          self.s.current_alert = AudibleAlert.none
          self.s.get_audible_alert(mock.MagicMock(updated={"selfdriveState": True}, __getitem__=lambda _, key, msg=msg: msg.as_reader().selfdriveState))
          heard = self.s.get_sound_data(4000).any()
          (warnings if heard else others).add((alert.alert_text_1, alert.alert_text_2))
          assert heard or alert.audible_alert in (AudibleAlert.engage, AudibleAlert.disengage, AudibleAlert.refuse, AudibleAlert.engageBrakehold), name
    assert {("注意", ""), ("PAY ATTENTION", "Sleep Detected"), ("方向盤暫時不受系統控制", ""), ("偵測到車道偏移", ""),
            ("盲點偵測到車輛或靠近道路邊緣", "")} <= warnings and others

  def test_a_warning_with_the_sound_already_played(self):
    self.s.alert_percent = 0
    self.s.update_alert(AudibleAlert.prompt)
    assert not self.s.get_sound_data(1000).any()
    self.s.update_alert(AudibleAlert.prompt, warning=True)
    self.s.update_alert(AudibleAlert.none)  # over before its sound is
    assert self.s.get_sound_data(1000).any()
    # and the next one isn't one by that
    self.s.current_alert = AudibleAlert.none
    self.s.update_alert(AudibleAlert.prompt)
    assert not self.s.get_sound_data(1000).any()

  def test_a_change_is_heard(self):
    self.s.update_volumes(standing=True)
    assert self.s.current_alert == AudibleAlert.none and not self.s.camera_voice.playing  # nothing without one
    self.params.put(ALERTS, 80, block=True)
    self.s.update_volumes(standing=True)
    assert self.s.current_alert == AudibleAlert.prompt and self.s.alert_percent == 80
    self.s.update_alert(AudibleAlert.none)  # selfdrived has no alert: played to its end all the same
    assert self.s.current_alert == AudibleAlert.prompt
    self.s.current_alert = AudibleAlert.none
    for percent, words, said in ((90, True, "camera"), (30, False, "passed")):
      self.params.put(CAMERA, percent, block=True)
      self.s.camera_voice.stop()
      self.s.camera_voice.words = words
      with mock.patch.object(self.s.camera_voice, "say") as say:
        self.s.update_volumes(standing=True)
      say.assert_called_once_with([said], True)
      assert self.s.camera_percent == percent

  def test_a_change_on_the_road(self):
    # set from the phone while driving: as set, and no sound that is an alert's, then or once the car stops
    for param, percent in ((ALERTS, 80), (CAMERA, 90)):
      self.params.put(param, percent, block=True)
      for standing in (False, True):
        self.s.update_volumes(standing)
        assert self.s.current_alert == AudibleAlert.none and not self.s.camera_voice.playing, (param, standing)
    assert (self.s.alert_percent, self.s.camera_percent) == (80, 90)

  def test_not_over_an_alert(self):
    self.s.update_alert(AudibleAlert.warningImmediateUser)
    for param in (ALERTS, CAMERA):
      self.params.put(param, 90, block=True)
    self.s.update_volumes(standing=True)
    assert self.s.current_alert == AudibleAlert.warningImmediateUser and not self.s.camera_voice.playing
    assert (self.s.alert_percent, self.s.camera_percent) == (90, 90)


class TestSettings(OpenpilotTestCase):
  def _items(self, api):
    return {item["key"]: item for section in api.schema(Translator("zh-CHT"))["settings"] for item in section["settings"]}

  def test_from_the_phone(self):
    params, api = Params(), SettingsAPI(Params())
    params.put_bool("SpeedCameraVoice", True, block=True)
    params.put("OsmLocationName", "TW", block=True)
    items = self._items(api)
    for key in (ALERTS, CAMERA):
      item = items[key]
      assert (item["type"], item["min_val"], item["max_val"], item["suffix"], item["slider"]) == ("spin_button_item", 0, 100, "%", True)
      assert item["current_value"] == STANDARD
      assert re.search("[\u4e00-\u9fff]", items[key]["description"])
      assert api.put(key, 37) == 37 and params.get(key) == 37
      self.assertRaises(SettingError, api.put, key, 101)
    params.put_bool("SpeedCameraVoice", False, block=True)
    assert ALERTS in self._items(api) and CAMERA not in self._items(api)


def event(x, y=50., pressed=False, released=False):
  return MouseEvent(MousePos(x, y), 0, pressed, released, not released, 0.)


class TestSlider(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.value, self.written = 50, []
    with mock.patch.object(top_list, "gui_app", mock.MagicMock()):
      self.slider = top_list.PercentSliderAction(lambda: self.value, self.written.append, 5)
    self.slider.set_rect(rl.Rectangle(1000, 0, self.slider.rect.width, 100))
    self.minus, self.track, self.plus, _ = self.slider._parts(self.slider.rect)

  def _touch(self, *events):
    for e in events:
      if not e.left_pressed:
        with mock.patch.object(top_list, "gui_app", SimpleNamespace(mouse_events=[e])):
          self.slider._update_state()
      if e.left_pressed:
        self.slider._handle_mouse_press(e.pos)
      elif e.left_released:
        self.slider._handle_mouse_release(e.pos)

  def test_dragged(self):
    x = self.track.x + self.track.width / 2
    self._touch(event(x, pressed=True), event(x + 60))
    assert self.slider._dragged == self.slider._at(x + 60) and not self.written  # shown, not written yet
    self._touch(event(x + 100, y=400.))  # off the row
    self._touch(event(self.plus.x + 20, released=True))  # let go over the button: full, and no step more
    assert self.written == [100] and self.slider._dragged is None

  def test_tapped(self):
    for x, value in ((self.track.x, 0), (self.track.x + self.track.width / 2, 50), (self.track.x + self.track.width - 1, 100),
                     (self.minus.x + 5, 45), (self.plus.x + 5, 55)):
      self.written.clear()
      self._touch(event(x, pressed=True), event(x, released=True))
      assert self.written == [value], x

  def test_scrolled_over(self):
    # up and down: the list is scrolled, the volume stays (the list takes the release)
    x = self.track.x + 100
    self.slider._handle_mouse_press(MousePos(x, 50.))
    for e in (event(x + 5, y=120.), event(x + 8, y=200., released=True)):
      with mock.patch.object(top_list, "gui_app", SimpleNamespace(mouse_events=[e])):
        self.slider._update_state()
    assert not self.written and self.slider._press is None


class TestCommaFour(OpenpilotTestCase):
  def test_wheel(self):
    params, shown = Params(), []
    params.put(ALERTS, 52, block=True)  # from the phone
    button = object.__new__(top_controls.VolumeButton)
    vars(button).update(_param=ALERTS, _volume_params=params, set_value=shown.append)
    button.refresh()
    with mock.patch.object(top_controls, "BigMultiOptionDialog") as dialog, mock.patch.object(top_controls, "gui_app"):
      button._pick()
      options, now = dialog.call_args.args
      assert options[0] == "0%" and options[-1] == "100%" and len(options) == 21 and now == "50%"
      dialog.return_value.get_selected_option.return_value = "85%"
      dialog.call_args.kwargs["right_btn_callback"]()
    assert params.get(ALERTS) == 85 and shown == ["52%", "85%"]
