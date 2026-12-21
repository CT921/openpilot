"""TOP (F-26): the HUD's speed limit, SCC and assist come from a plannerd that is still sending. (B-71) the car's lights,
blinkers, blind spots, the override and the driver monitoring side from daemons still sending too"""
from types import SimpleNamespace
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.onroad import top_state
from openpilot.selfdrive.ui.onroad.top_state import AssistState, SpeedLimitSource, TopOnroadState


def plan():
  resolver = SimpleNamespace(speedLimit=25., speedLimitLast=25., speedLimitOffset=0., speedLimitValid=True,
                             speedLimitLastValid=True, speedLimitFinalLast=25., source=SimpleNamespace(raw=SpeedLimitSource.map))
  assist = SimpleNamespace(state=SimpleNamespace(raw=AssistState.active), active=True)
  on = SimpleNamespace(enabled=True, active=True)
  return SimpleNamespace(speedLimit=SimpleNamespace(resolver=resolver, assist=assist),
                         smartCruiseControl=SimpleNamespace(vision=on, map=on))


class FakeSM(dict):
  def __init__(self, plan_alive=True, map_alive=True, car_on=False, car_alive=True):
    super().__init__(
      selfdriveState=SimpleNamespace(alertSize=0, personality=SimpleNamespace(raw=1)),
      liveMapDataTOP=SimpleNamespace(roadName="Road", speedLimitAheadValid=True, speedLimitAhead=15., speedLimitAheadDistance=300.),
      carState=SimpleNamespace(brakeLights=car_on, leftBlinker=car_on, rightBlinker=car_on, leftBlindspot=car_on, rightBlindspot=car_on),
      carControl=SimpleNamespace(cruiseControl=SimpleNamespace(override=car_on)),
      driverMonitoringState=SimpleNamespace(isRHD=car_on),
      longitudinalPlanTOP=plan(),
    )
    self.alive = {"longitudinalPlanTOP": plan_alive, "liveMapDataTOP": map_alive, "carState": car_alive, "carControl": car_alive,
                  "driverMonitoringState": car_alive}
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
    assert not hud.speed_limit_ahead_valid and hud.road_name == ""
    # back
    self._update(hud, FakeSM())
    assert hud.speed_limit_valid and hud.scc_map_active and hud.speed_limit_ahead_valid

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

