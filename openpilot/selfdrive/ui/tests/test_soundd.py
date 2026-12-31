import threading

from openpilot.common.test import OpenpilotTestCase
from openpilot.cereal import log, messaging
from openpilot.cereal.messaging import SubMaster, PubMaster
from openpilot.common.params import Params
from openpilot.selfdrive.ui.soundd import SELFDRIVE_STATE_TIMEOUT, Soundd, check_selfdrive_timeout_alert

AudibleAlert = log.SelfdriveState.AudibleAlert


class TestSoundd(OpenpilotTestCase):
  def test_check_selfdrive_timeout_alert(self, mocker):
    sm = SubMaster(['selfdriveState'])
    pm = PubMaster(['selfdriveState'])

    cs = messaging.new_message('selfdriveState')
    cs.selfdriveState.enabled = True
    threading.Timer(0.01, pm.send, args=("selfdriveState", cs)).start()
    sm.update(100)
    assert sm.updated['selfdriveState']

    sm.recv_time['selfdriveState'] = 0
    clock = mocker.patch("openpilot.selfdrive.ui.soundd.time.monotonic", return_value=SELFDRIVE_STATE_TIMEOUT)
    assert not check_selfdrive_timeout_alert(sm)

    clock.return_value = SELFDRIVE_STATE_TIMEOUT + 0.1
    assert check_selfdrive_timeout_alert(sm)

    clock.return_value = SELFDRIVE_STATE_TIMEOUT + 10
    assert not check_selfdrive_timeout_alert(sm)

  def test_quiet_drive(self):
    # TOP: QuietDrive mutes engage and disengage only, the next alert plays at the volume it had
    Params().put_bool("QuietDrive", True, block=True)
    s = Soundd()
    assert s.quiet_drive
    s.current_volume = 0.5
    for alert in (AudibleAlert.engage, AudibleAlert.disengage):
      s.update_alert(alert)
      assert not s.get_sound_data(100).any(), alert
    assert s.current_volume == 0.5
    s.current_alert = AudibleAlert.none
    s.update_alert(AudibleAlert.prompt)
    data = s.get_sound_data(4000)
    assert data.any() and abs(data).max() <= 0.5

    # the toggle is read again while soundd runs
    Params().put_bool("QuietDrive", False, block=True)
    s.update_quiet_drive()
    s.current_alert = AudibleAlert.none
    s.update_alert(AudibleAlert.engage)
    assert s.get_sound_data(4000).any()

  # TODO: add test with micd for checking that soundd actually outputs sounds
