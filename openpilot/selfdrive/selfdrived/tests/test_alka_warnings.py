"""TOP (B-52): selfdrived shows ALKA's warnings (ET.WARNING) while controlsd says ALKA steers (topControlsState.alkaActive),
from a live controlsd only, and not because the car has ALKA"""
from types import SimpleNamespace
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.events import ET, Events
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD
from openpilot.selfdrive.selfdrived.state import StateMachine
from openpilot.top.selfdrive.controls.lib.alka import ALKAWarnings


class FakeSM:
  def __init__(self):
    self.frame = 0
    self.alive = {'topControlsState': True}
    self.msgs = {'topControlsState': SimpleNamespace(alkaActive=False)}

  def __getitem__(self, name):
    return self.msgs[name]


class TestSelfdrivedALKAWarnings(OpenpilotTestCase):
  def _selfdrived(self, alka: bool, passive: bool = False):
    sd = object.__new__(SelfdriveD)
    sm = FakeSM()
    CS = SimpleNamespace(steerFaultTemporary=False, steerFaultPermanent=False)
    vars(sd).update(CP=SimpleNamespace(passive=passive), initialized=True, sm=sm, events=Events(),
                    state_machine=StateMachine(), alka_warnings=ALKAWarnings(alka), data_sample=lambda: CS,
                    update_events=mock.MagicMock(), update_alerts=mock.MagicMock(), button_state_tracker=mock.MagicMock(),
                    publish_selfdriveState=mock.MagicMock())
    return sd, sm, CS

  def _warnings(self, sd, sm, alka_active: bool, alive: bool = True) -> bool:
    sm.frame += 1
    sm.alive['topControlsState'] = alive
    sm.msgs['topControlsState'] = SimpleNamespace(alkaActive=alka_active)
    sd.step()
    return ET.WARNING in sd.state_machine.current_alert_types

  def test_while_alka_steers(self):
    sd, sm, _ = self._selfdrived(alka=True)
    assert not self._warnings(sd, sm, False)  # not engaged, ALKA not steering (stopped at a light): no take control
    assert self._warnings(sd, sm, True)
    assert not self._warnings(sd, sm, True, alive=False)  # a stopped controlsd's last alkaActive

  def test_steer_fault_while_it_steered(self):
    sd, sm, CS = self._selfdrived(alka=True)
    assert self._warnings(sd, sm, True)
    CS.steerFaultTemporary = True
    assert all(self._warnings(sd, sm, False) for _ in range(200))  # as long as the fault lasts
    CS.steerFaultTemporary = False
    assert not self._warnings(sd, sm, False)

  def test_not_without_alka(self):
    sd, sm, _ = self._selfdrived(alka=False)
    assert not self._warnings(sd, sm, True)
