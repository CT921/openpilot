"""TOP: what topview's first page shows (server.py's /api/home): the car, and openpilot kept offroad with the car on"""
import threading
import time
from collections.abc import Callable
from typing import Any

from opendbc.car.can_definitions import CanData
from opendbc.car.structs import car
from openpilot.cereal import messaging
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.ui.layouts.settings.top_common import NOT_SELECTED
from openpilot.top.system.opview_api.errors import ApiError

OFFROAD_MODE = "dp_device_offroad"  # hardwared keeps openpilot offroad while it's set, cleared on manager start
MESSAGE_TIMEOUT = 0.5  # s, of what comes at 100 Hz (selfdriveState, topControlsState) or 10 Hz (pandaStates)
CAR_TIMEOUT = 3.  # s for the car's messages to be complete: some come once a second


class Asked:
  """a message as it is now: one sent after it was asked for, None if none comes. The subscriber is kept: each new one takes a place in the
  queue, and with none left every subscriber is thrown out, controlsd's too"""
  def __init__(self, service: str):
    self.service = service
    self._sock: Any = None

  def now(self) -> Any | None:
    if self._sock is None:
      self._sock = messaging.sub_sock(self.service, conflate=True, timeout=int(MESSAGE_TIMEOUT * 1000))
    asked = time.monotonic()
    while time.monotonic() - asked < MESSAGE_TIMEOUT:
      msg = messaging.recv_one(self._sock)  # the first one can be the last of a process that has stopped
      if msg is not None and msg.logMonoTime >= asked * 1e9:
        return getattr(msg, self.service)
    return None


def detected_car(params: Params) -> str:
  """the car as it was last found, "" before that"""
  cp_bytes = params.get("CarParamsPersistent")
  if not cp_bytes:
    return ""
  with car.CarParams.from_bytes(cp_bytes) as CP:
    return str(CP.carFingerprint)


class HomeAPI:
  def __init__(self, params: Params):
    self.params = params
    self._lock = threading.Lock()  # a request a thread, the subscribers are theirs together
    self._selfdrive, self._controls, self._pandas = Asked("selfdriveState"), Asked("topControlsState"), Asked("pandaStates")
    self._can: Any = None

  def status(self) -> dict:
    """offroad: openpilot isn't running, the car off or offroad_mode. car_model: the picked one, "" for the found one, car"""
    picked = str(self.params.get("CarModel") or "")
    return {
      "offroad": self.params.get_bool("IsOffroad"),
      "offroad_mode": self.params.get_bool(OFFROAD_MODE),
      "car_model": "" if picked == NOT_SELECTED else picked,
      "car": detected_car(self.params),
    }

  def actions(self) -> dict[str, Callable[[dict], dict]]:
    return {"offroad_mode": self.offroad_mode}

  def steers(self) -> bool | None:
    """engaged, or ALKA alone (onroad_cycle.openpilot_steering). None: not known, one of them doesn't say (it's starting, or has stopped)"""
    selfdrive, controls = self._selfdrive.now(), self._controls.now()
    if (selfdrive is not None and selfdrive.enabled) or (controls is not None and controls.alkaActive):
      return True
    return None if selfdrive is None or controls is None else False

  def ignition(self) -> bool | None:
    """None: no panda says"""
    pandas = self._pandas.now()
    return any(p.ignitionLine or p.ignitionCan for p in pandas) if pandas is not None and len(pandas) else None

  def parked(self) -> bool:
    """in P and standing still, by the car's own messages, as card reads them: with openpilot offroad nothing else says. False if they don't"""
    from opendbc.car.car_helpers import interfaces  # every brand's code: only when it's asked for

    cp_bytes = self.params.get("CarParamsPersistent")
    if not cp_bytes:
      return False
    with car.CarParams.from_bytes(cp_bytes) as CP:
      if CP.carFingerprint not in interfaces:
        return False
      CI = interfaces[CP.carFingerprint](CP)
      if self._can is None:
        self._can = messaging.sub_sock("can", timeout=100)
      messaging.drain_sock_raw(self._can)  # of before
      asked = time.monotonic()
      while time.monotonic() - asked < CAR_TIMEOUT:
        packets = [(msg.logMonoTime, [CanData(c.address, c.dat, c.src) for c in msg.can]) for msg in messaging.drain_sock(self._can, wait_for_one=True)]
        if packets and (state := CI.update(packets)).canValid:
          return bool(state.gearShifter == car.CarState.GearShifter.park and state.standstill)
    return False

  def offroad_mode(self, body: dict) -> dict:
    """{"enabled"}, as "Go Offroad" on the device. On: not while openpilot steers, it would let go of the wheel, nor while it isn't known
    whether it does. Off: openpilot starts then, and ALKA steers by itself as soon as the car moves with the main switch on: with the car on
    only in P. While driving it's for the device's own screen"""
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
      raise ApiError(400, "enabled", "enabled must be true or false")
    with self._lock:
      if enabled and not self.params.get_bool("IsOffroad"):
        steers = self.steers()
        if steers is None:
          raise ApiError(409, "steering_unknown", "openpilot doesn't say whether it steers: it's starting, or not running right")
        if steers:
          raise ApiError(409, "engaged", "not while openpilot steers")
      if not enabled and self.params.get_bool(OFFROAD_MODE) and self.ignition() is not False and not self._parked():
        raise ApiError(409, "not_parked", "openpilot starts then: put the car in P first, or do it on the device")
      self.params.put_bool(OFFROAD_MODE, enabled, block=True)
    return self.status()

  def may_start(self) -> bool:
    """openpilot by itself, as after a restart: with the car off, or in P"""
    with self._lock:
      return not self.params.get_bool(OFFROAD_MODE) or self.ignition() is False or self._parked()

  def _parked(self) -> bool:
    try:
      return self.parked()
    except Exception:
      cloudlog.exception("opview: the car's state can't be read")
      return False
