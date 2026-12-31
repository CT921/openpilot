"""TOP (F-26): the HUD's speed limit, SCC and assist come from a plannerd that is still sending. (B-71) the car's lights,
blinkers, blind spots, the override and the driver monitoring side from daemons still sending too"""
import os
import struct
from types import SimpleNamespace
from unittest import mock

import raylib_nb as rl

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.mici.onroad.top_hud import ACCEL_SIZE
from openpilot.selfdrive.ui.onroad import top_state
from openpilot.selfdrive.ui.onroad.top_state import ACCEL_PERSONALITY_NAMES, AccelPersonality, AssistState, SpeedLimitSource, TopOnroadState
from openpilot.top.selfdrive.controls.lib.accel_personality.accel_controller import AccelController


def plan():
  resolver = SimpleNamespace(speedLimit=25., speedLimitLast=25., speedLimitOffset=0., speedLimitValid=True,
                             speedLimitLastValid=True, speedLimitFinalLast=25., source=SimpleNamespace(raw=SpeedLimitSource.map))
  assist = SimpleNamespace(state=SimpleNamespace(raw=AssistState.active), active=True)
  on = SimpleNamespace(enabled=True, active=True)
  return SimpleNamespace(accelPersonality=SimpleNamespace(raw=AccelPersonality.eco), speedLimit=SimpleNamespace(resolver=resolver, assist=assist),
                         smartCruiseControl=SimpleNamespace(vision=on, map=on, nav=on))


def camera(**kw):
  return SimpleNamespace(**{"known": True, "ahead": False, "id": 0, "average": False, "mobile": False, "limit": 0., "distance": 0., "passedId": 0,
                            "inStretch": False, "stretchLimit": 0., "stretchLeft": 0., "stretchAverage": 0.} | kw)


def enforcement(**kw):
  return SimpleNamespace(**{"ahead": False, "id": 0, "distance": 0., "kinds": []} | kw)


class FakeSM(dict):
  def __init__(self, plan_alive=True, map_alive=True, car_on=False, car_alive=True):
    super().__init__(
      selfdriveState=SimpleNamespace(alertSize=0, personality=SimpleNamespace(raw=1)),
      liveMapDataTOP=SimpleNamespace(roadName="Road", speedLimitAheadValid=True, speedLimitAhead=15., speedLimitAheadDistance=300.,
                                     speedCamera=camera(), enforcement=enforcement()),
      carState=SimpleNamespace(brakeLights=car_on, leftBlinker=car_on, rightBlinker=car_on, leftBlindspot=car_on, rightBlindspot=car_on),
      carControl=SimpleNamespace(cruiseControl=SimpleNamespace(override=car_on)),
      driverMonitoringState=SimpleNamespace(isRHD=car_on),
      longitudinalPlanTOP=plan(),
    )
    self.alive = {"longitudinalPlanTOP": plan_alive, "liveMapDataTOP": map_alive, "carState": car_alive, "carControl": car_alive,
                  "driverMonitoringState": car_alive, "freewayTrafficTOP": False}
    self.recv_frame = {"longitudinalPlanTOP": 10, "liveMapDataTOP": 10}
    self.updated = {"liveMapDataTOP": True}


class HUD(TopOnroadState):
  def __init__(self):
    self._init_top_state()


class TestTopState(OpenpilotTestCase):
  def _update(self, hud, sm, car_state=True):
    ui = SimpleNamespace(sm=sm, is_metric=True, received_since_started=lambda service: car_state or service != 'carState')
    with mock.patch.object(top_state, "ui_state", ui):
      hud._update_top_state()

  def test_accel_personality(self):
    # the gauge shows the one plannerd drives with, not the param, and nothing without a plannerd sending or openpilot's gas
    hud = HUD()
    for sm, car_state, long, name in ((FakeSM(), True, True, "eco"), (FakeSM(plan_alive=False), True, True, None), (FakeSM(), True, False, None),
                                      (FakeSM(), True, True, "eco"), (FakeSM(), False, True, None)):  # the last: the last drive's plan
      self._update(hud, sm, car_state)
      with mock.patch.object(top_state, "ui_state", SimpleNamespace(has_longitudinal_control=long)):
        assert hud.accel_personality_name() == name, (sm.alive, car_state, long)
    # stock is the personalities off: no gauge
    assert ACCEL_PERSONALITY_NAMES == {v: k for k, v in AccelPersonality.schema.enumerants.items() if k != "stock"}
    controller = AccelController()
    with mock.patch.object(top_state, "ui_state", SimpleNamespace(has_longitudinal_control=True)):
      for value in AccelPersonality.schema.enumerants.values():
        controller.personality = hud.accel_personality = value
        assert (hud.accel_personality_name() is not None) == controller.is_personality_enabled(), value

  def test_accel_personality_tap(self):
    # a tap on the gauge sets the next one, in the order of the settings' buttons and of topview's gauge, and shows it at once
    now, put = [100.], mock.Mock()
    state = SimpleNamespace(has_longitudinal_control=True, started=True, params=SimpleNamespace(put=put))
    hud = HUD()
    on, off = SimpleNamespace(x=150., y=150.), SimpleNamespace(x=90., y=150.)
    with mock.patch.object(top_state, "ui_state", state), mock.patch.object(top_state.time, "monotonic", lambda: now[0]):
      hud.accel_personality = AccelPersonality.normal
      assert not hud.tap_accel_personality(on, 0)  # not drawn
      hud._accel_box = rl.Rectangle(100, 100, 100, 60)
      assert not hud.tap_accel_personality(off, 0) and not put.called
      assert hud.tap_accel_personality(off, 12)  # close to it
      assert put.call_args.args == ("AccelPersonality", AccelPersonality.eco) and hud.accel_personality_name() == "eco"
      for value, name in ((AccelPersonality.sport, "sport"), (AccelPersonality.normal, "normal"), (AccelPersonality.eco, "eco"),
                          (AccelPersonality.sport, "sport"), (AccelPersonality.normal, "normal"), (AccelPersonality.eco, "eco")):  # quick ones
        assert hud.tap_accel_personality(on, 0)
        assert put.call_args.args == ("AccelPersonality", value) and hud.accel_personality_name() == name, name
      now[0] += 1.
      hud.accel_personality = AccelPersonality.sport  # one of the taps before the last, on its way
      assert hud.accel_personality_name() == "eco"
      hud.accel_personality = AccelPersonality.eco  # taken
      assert hud.accel_personality_name() == "eco"
      hud.accel_personality = AccelPersonality.sport  # and changed elsewhere since: the settings, topview, the car's button
      assert hud.accel_personality_name() == "sport"
      hud.tap_accel_personality(on, 0)
      now[0] += top_state.TAKE_S  # never taken: what it drives with
      assert hud.accel_personality_name() == "sport"
      # not without the gauge: the personalities off, the car off, its own cruise control, no plan
      put.reset_mock()
      hud.accel_personality = AccelPersonality.stock
      assert not hud.tap_accel_personality(on, 0)
      hud.accel_personality = AccelPersonality.sport
      state.started = False
      assert not hud.tap_accel_personality(on, 0)
      state.started, state.has_longitudinal_control = True, False
      assert not hud.tap_accel_personality(on, 0)
      state.has_longitudinal_control, hud.accel_personality = True, None
      assert not hud.tap_accel_personality(on, 0) and not put.called

  def test_accel_personality_pictures(self):
    # a picture each, in git and not a Git LFS pointer (.gitattributes): TOP can't push to the LFS server
    for folder, size in (("icons", (194, 128)), ("icons_mici/onroad", ACCEL_SIZE)):
      for name in ACCEL_PERSONALITY_NAMES.values():
        with open(os.path.join(BASEDIR, "openpilot/selfdrive/assets", folder, f"accel_{name}.png"), "rb") as f:
          header = f.read(24)
        assert header[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", header[16:24]) == size, (folder, name)

  def test_assist_arrow(self):
    # with PCM cruise the limits are confirmed at 120 km/h or more: the arrow pointed to the limit, down, the alert asking for 120
    hud = HUD()
    hud.speed_limit_final_last = 70.
    pcm = SimpleNamespace(openpilotLongitudinalControl=True, pcmCruise=True)
    own = SimpleNamespace(openpilotLongitudinalControl=True, pcmCruise=False)
    stock = SimpleNamespace(openpilotLongitudinalControl=False, pcmCruise=True)
    for CP, set_speed, up in ((pcm, 100., True), (pcm, 70., True), (pcm, 40., True), (own, 100., False), (own, 40., True), (own, 70.4, None),
                              (stock, 100., False), (None, 100., False)):
      with mock.patch.object(top_state, "ui_state", SimpleNamespace(CP=CP)):
        assert hud.assist_arrow_up(set_speed) is up, (CP, set_speed)

  def test_next_drive_before_its_car_state(self):
    # the last drive's plan stayed up until this one's car state came
    hud = HUD()
    self._update(hud, FakeSM())
    self._update(hud, FakeSM(), car_state=False)
    assert not (hud.speed_limit_valid or hud.speed_limit_last_valid or hud.scc_map_active or hud.speed_limit_ahead_valid)
    assert hud.speed_limit == 0. and hud.speed_limit_assist_state == AssistState.disabled

  def test_plan_shown_while_plannerd_sends(self):
    hud = HUD()
    self._update(hud, FakeSM())
    assert hud.speed_limit_valid and hud.speed_limit_assist_active and hud.scc_vision_active and hud.speed_limit_ahead_valid
    assert abs(hud.speed_limit - 90.) < 1e-6  # 25 m/s

  def test_plannerd_stopped(self):
    hud = HUD()
    self._update(hud, FakeSM())
    self._update(hud, FakeSM(plan_alive=False, map_alive=False))
    assert (hud.speed_limit, hud.speed_limit_last, hud.speed_limit_final_last) == (0., 0., 0.)
    assert not (hud.speed_limit_valid or hud.speed_limit_last_valid or hud.speed_limit_assist_active)
    assert hud.speed_limit_assist_state == AssistState.disabled and hud.speed_limit_source == SpeedLimitSource.none
    assert not (hud.scc_vision_enabled or hud.scc_vision_active or hud.scc_map_enabled or hud.scc_map_active)
    assert not (hud.scc_nav_enabled or hud.scc_nav_active)  # TOP: N-TSC's too
    assert not hud.speed_limit_ahead_valid and hud.road_name == ""
    # back
    self._update(hud, FakeSM())
    assert hud.speed_limit_valid and hud.scc_map_active and hud.speed_limit_ahead_valid
    assert hud.scc_nav_enabled and hud.scc_nav_active

  def _car(self, hud):
    return (hud.brake_lights, hud.turn_signal_left, hud.turn_signal_right, hud.blind_spot_left, hud.blind_spot_right,
            hud.long_override, hud.right_hand_dm)

  def test_car_shown_while_its_daemons_send(self):
    hud = HUD()
    self._update(hud, FakeSM(car_on=True))
    assert all(self._car(hud))

  def test_car_daemons_stopped(self):
    # B-71: card, controlsd and dmonitoringd stopped: their last brake lights, blinkers, blind spots, override and side
    # stayed on the screen
    hud = HUD()
    self._update(hud, FakeSM(car_on=True))
    self._update(hud, FakeSM(car_on=True, car_alive=False))
    assert not any(self._car(hud))
    self._update(hud, FakeSM(car_on=True))
    assert all(self._car(hud))

