"""TOP: /api/home's offroad mode (opview_api/home.py): the phone doesn't let go of the wheel, nor starts openpilot while the car's driven"""
import threading
import time
from contextlib import contextmanager
from unittest import mock

from opendbc.can import CANPacker
from opendbc.can.dbc import DBC
from opendbc.car.car_helpers import interfaces
from opendbc.car.toyota.values import CAR
from openpilot.cereal import messaging
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from openpilot.top.system.opview_api import home
from openpilot.top.system.opview_api.errors import ApiError

PARK, DRIVE = 32, 0  # GEAR_PACKET's
WHEELS = ("WHEEL_SPEED_FL", "WHEEL_SPEED_FR", "WHEEL_SPEED_RL", "WHEEL_SPEED_RR")


@contextmanager
def sending(*made):
  """each (service, a function that makes the message) at 100 Hz, as openpilot's processes do"""
  stop, first = threading.Event(), threading.Event()

  def run():
    pm = messaging.PubMaster([service for service, _ in made])
    while not stop.is_set():
      for service, make in made:
        msg = make()
        pm.sock[service].send(msg if isinstance(msg, bytes) else msg.to_bytes())
      first.set()
      time.sleep(0.01)
  thread = threading.Thread(target=run)
  thread.start()
  first.wait(5.)
  try:
    yield
  finally:
    stop.set()
    thread.join()


def selfdrive(enabled: bool):
  def make():
    msg = messaging.new_message("selfdriveState")
    msg.selfdriveState.enabled = enabled
    return msg
  return "selfdriveState", make


def controls(alka: bool):
  def make():
    msg = messaging.new_message("topControlsState")
    msg.topControlsState.alkaActive = alka
    return msg
  return "topControlsState", make


def pandas(ignition: bool, count: int = 1):
  def make():
    msg = messaging.new_message("pandaStates", count)
    for panda in msg.pandaStates:
      panda.ignitionLine = ignition
    return msg
  return "pandaStates", make


def cans(car_name, gear: int, speed: float = 0., without: str = ""):
  """what the car sends by itself, every message its interface reads"""
  CP = interfaces[car_name].get_non_essential_params(car_name)
  CI = interfaces[car_name](CP)
  CI.update([(1, [])])  # which ones it reads
  messages = [(cp.bus, cp.dbc_name, state.name) for cp in CI.can_parsers.values() for state in cp.message_states.values() if state.name != without]
  packers = {dbc: CANPacker(dbc) for _, dbc, _ in messages}
  counters = {(dbc, name) for _, dbc, name in messages if "COUNTER" in DBC(dbc).name_to_msg[name].sigs}
  sent = 0

  def make() -> bytes:
    nonlocal sent
    sent += 1
    values = {"GEAR_PACKET": {"GEAR": gear}, "WHEEL_SPEEDS": dict.fromkeys(WHEELS, speed)}
    return can_list_to_can_capnp([packers[dbc].make_can_msg(name, bus, {**values.get(name, {}), **({"COUNTER": sent % 16} if (dbc, name) in counters else {})})
                                  for bus, dbc, name in messages])
  return CP, ("can", make)


class TestOffroadMode(OpenpilotTestCase):
  def setup_method(self):
    self.params = Params()
    self.api = home.HomeAPI(self.params)

  def _refused(self, enabled) -> str:
    before = self.params.get_bool(home.OFFROAD_MODE)
    with self.assertRaises(ApiError) as e:
      self.api.offroad_mode({"enabled": enabled})
    assert self.params.get_bool(home.OFFROAD_MODE) == before
    return e.exception.code

  def test_status(self):
    assert self.api.status() == {"offroad": False, "offroad_mode": False, "car_model": "", "car": ""}
    self.params.put("CarModel", "TOYOTA_PRIUS_V", block=True)
    assert self.api.status()["car_model"] == "TOYOTA_PRIUS_V"
    for bad in (None, 1, "true"):
      assert self._refused(bad) == "enabled"

  def test_on_only_while_known_not_to_steer(self):
    # onroad. A message that doesn't come isn't "doesn't steer": openpilot starting, or selfdrived or controlsd stopped
    for sent, refused in (([selfdrive(False), controls(False)], None),
                          ([selfdrive(True), controls(False)], "engaged"), ([selfdrive(False), controls(True)], "engaged"),
                          ([selfdrive(True)], "engaged"), ([controls(True)], "engaged"),
                          ([selfdrive(False)], "steering_unknown"), ([controls(False)], "steering_unknown"), ([], "steering_unknown")):
      self.params.put_bool(home.OFFROAD_MODE, False, block=True)
      with sending(*sent):
        if refused is None:
          assert self.api.offroad_mode({"enabled": True})["offroad_mode"]
        else:
          assert self._refused(True) == refused, [service for service, _ in sent]

  def test_not_by_the_last_message_of_before(self):
    with sending(selfdrive(False), controls(False)):
      assert self.api.steers() is False
    # both stopped, their last messages are still there: for these subscribers and for new ones
    assert self.api.steers() is None and home.HomeAPI(self.params).steers() is None
    assert self._refused(True) == "steering_unknown"

  def test_on_offroad(self):
    # nothing runs there that could steer
    self.params.put_bool("IsOffroad", True, block=True)
    with mock.patch.object(self.api, "steers", side_effect=AssertionError):
      assert self.api.offroad_mode({"enabled": True})["offroad_mode"]

  def test_off_only_parked(self):
    # openpilot starts then, and with ALKA it steers by itself once the car moves: in P only, by the car's own messages
    def refused(*sent) -> str | None:
      self.params.put_bool(home.OFFROAD_MODE, True, block=True)
      with sending(*sent), mock.patch.object(home, "CAR_TIMEOUT", 0.5):
        try:
          assert not self.api.offroad_mode({"enabled": False})["offroad_mode"] and not self.params.get_bool(home.OFFROAD_MODE)
          return None
        except ApiError as e:
          assert self.params.get_bool(home.OFFROAD_MODE)
          return e.code
    self.params.put_bool("IsOffroad", True, block=True)
    assert refused(pandas(False)) is None  # the car's off
    for sent in ([], [pandas(True, 0)], [pandas(True)]):  # not known, and no car known yet
      assert refused(*sent) == "not_parked"
    for car_name in (CAR.TOYOTA_PRIUS_V, CAR.TOYOTA_COROLLA_TSS2):
      for gear, speed, without, code in ((PARK, 0., "", None), (DRIVE, 0., "", "not_parked"), (PARK, 20., "", "not_parked"), (DRIVE, 60., "", "not_parked"),
                                         (PARK, 0., "GEAR_PACKET", "not_parked"), (PARK, 0., "WHEEL_SPEEDS", "not_parked")):
        CP, can = cans(car_name, gear, speed, without)
        self.params.put("CarParamsPersistent", CP.to_bytes(), block=True)
        assert refused(pandas(True), can) == code, (car_name, gear, speed, without)
    # no messages, and a car this version doesn't have
    assert refused(pandas(True)) == "not_parked"
    CP = CP.copy()
    CP.carFingerprint = "SOME_OTHER_CAR"
    self.params.put("CarParamsPersistent", CP.to_bytes(), block=True)
    assert refused(pandas(True), can) == "not_parked"
    # whatever goes wrong reading them
    with mock.patch.object(self.api, "parked", side_effect=ValueError):
      assert refused(pandas(True), can) == "not_parked"

  def test_after_a_restart(self):
    # the same for a restart, which ends it too: update.py's
    CP, can = cans(CAR.TOYOTA_PRIUS_V, DRIVE, 60., "")
    _, parked = cans(CAR.TOYOTA_PRIUS_V, PARK, 0., "")
    self.params.put("CarParamsPersistent", CP.to_bytes(), block=True)
    with mock.patch.object(home, "CAR_TIMEOUT", 0.5):
      assert self.api.may_start()  # it isn't kept offroad
      self.params.put_bool(home.OFFROAD_MODE, True, block=True)
      for sent, may in (([pandas(False)], True), ([pandas(True), can], False), ([pandas(True), parked], True), ([], False)):
        with sending(*sent):
          assert self.api.may_start() == may

  def test_off_while_it_isnt_on(self):
    # changes nothing: nothing to ask
    with mock.patch.object(self.api, "ignition", side_effect=AssertionError):
      assert not self.api.offroad_mode({"enabled": False})["offroad_mode"]

  def test_subscribers_are_kept(self):
    # msgq has 25 places for a message's subscribers and gives none back: with the 26th, everyone's thrown out for a moment
    with sending(selfdrive(False), controls(False), pandas(False)), mock.patch.object(home.messaging, "sub_sock", wraps=messaging.sub_sock) as sub:
      for _ in range(30):
        assert self.api.offroad_mode({"enabled": True})["offroad_mode"]
        assert not self.api.offroad_mode({"enabled": False})["offroad_mode"]
      assert sorted(call.args[0] for call in sub.call_args_list) == ["pandaStates", "selfdriveState", "topControlsState"]
