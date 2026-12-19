"""TOP: ALKA (dp_atl) only on the cars it's offered on, and only while it may steer"""
from types import SimpleNamespace

from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase
from opendbc.car.structs import car
from openpilot.top.selfdrive.controls.lib.alka import ALKA_CHECKED_SERVICES, ALKA_GEARS, alka_can_steer, alka_supported

SafetyModel = car.CarParams.SafetyModel
GearShifter = car.CarState.GearShifter
SteerControlType = car.CarParams.SteerControlType
Calibration = log.ExtrinsicsCalibration.Status


def CP(*models, steer=SteerControlType.torque):
  return SimpleNamespace(steerControlType=steer, safetyConfigs=[SimpleNamespace(safetyModel=m) for m in models])


class FakeSM:
  """SubMaster's alive, freq_ok and valid per service, all_checks as it has them"""
  def __init__(self, model_ok=True, car_state_ok=True, cal=Calibration.calibrated, lockout=False, always_on_lockout=False,
               dm_alive=True, cal_alive=True, not_alive=(), not_freq_ok=(), invalid=()):
    services = set(ALKA_CHECKED_SERVICES) | {'driverMonitoringState', 'extrinsicsCalibration'}
    self.alive = {s: s not in not_alive for s in services}
    self.freq_ok = {s: s not in not_freq_ok for s in services}
    self.valid = {s: s not in invalid for s in services}
    self.valid['modelV2'] &= model_ok
    self.valid['carState'] &= car_state_ok
    self.alive['driverMonitoringState'] &= dm_alive
    self.alive['extrinsicsCalibration'] &= cal_alive
    self.msgs = {
      'extrinsicsCalibration': SimpleNamespace(calStatus=cal),
      'driverMonitoringState': SimpleNamespace(lockout=lockout, alwaysOnLockout=always_on_lockout),
    }
    self.checked: set[str] = set()

  def all_checks(self, services):
    self.checked |= set(services)
    return all(self.alive[s] and self.freq_ok[s] and self.valid[s] for s in services)

  def __getitem__(self, name):
    return self.msgs[name]


def CS(**kw):
  values = {"cruiseState": SimpleNamespace(available=True), "gearShifter": GearShifter.drive, "doorOpen": False,
            "seatbeltUnlatched": False}
  return SimpleNamespace(**(values | kw))


class TestALKASupported(OpenpilotTestCase):
  def test_supported(self):
    for models in ((SafetyModel.toyota,), (SafetyModel.hondaNidec,), (SafetyModel.hondaBosch,), (SafetyModel.volkswagen,),
                   (SafetyModel.volkswagenPq,), (SafetyModel.noOutput, SafetyModel.hondaBosch), (SafetyModel.toyota, SafetyModel.silent)):
      assert alka_supported(CP(*models)), models

  def test_not_supported(self):
    # no ACC main switch in their safety: panda would block ALKA's steering
    for models in ((SafetyModel.hyundai,), (SafetyModel.gm,), (SafetyModel.tesla,), (SafetyModel.volkswagenMlb,),
                   (SafetyModel.subaru,), (SafetyModel.noOutput, SafetyModel.hyundaiCanfd), (SafetyModel.toyota, SafetyModel.hyundai),
                   (), (SafetyModel.noOutput,), (SafetyModel.elm327, SafetyModel.silent)):
      assert not alka_supported(CP(*models)), models

  def test_torque_steering_only(self):
    # Toyota LTA (angle) and VW MEB (curvature) steer through checks that don't take ALKA
    for steer in (SteerControlType.angle, SteerControlType.curvature):
      assert not alka_supported(CP(SafetyModel.toyota, steer=steer))
      assert not alka_supported(CP(SafetyModel.volkswagen, steer=steer))


class TestALKACanSteer(OpenpilotTestCase):
  def test_steers(self):
    for gear in ALKA_GEARS:
      assert alka_can_steer(CS(gearShifter=gear), FakeSM()), gear

  def test_each_condition(self):
    off = {
      "main switch off": (CS(cruiseState=SimpleNamespace(available=False)), FakeSM()),
      "door open": (CS(doorOpen=True), FakeSM()),
      "seatbelt": (CS(seatbeltUnlatched=True), FakeSM()),
      "model dead or invalid": (CS(), FakeSM(model_ok=False)),
      # F-05: carState late, or invalid (canValid false): its gear, doors and main switch are as they last were
      "carState late or invalid": (CS(), FakeSM(car_state_ok=False)),
      # driver monitoring stopped: its last message (no lockout) stayed as it was
      "driver monitoring not sending": (CS(), FakeSM(dm_alive=False)),
      "calibration not sending": (CS(), FakeSM(cal_alive=False)),
      "uncalibrated": (CS(), FakeSM(cal=Calibration.uncalibrated)),
      "recalibrating": (CS(), FakeSM(cal=Calibration.recalibrating)),
      "DM lockout": (CS(), FakeSM(lockout=True)),
      "DM always on lockout": (CS(), FakeSM(always_on_lockout=True)),
    }
    for gear in (GearShifter.park, GearShifter.reverse, GearShifter.neutral, GearShifter.unknown):
      off[f"gear {gear}"] = (CS(gearShifter=gear), FakeSM())
    for name, (cs, sm) in off.items():
      assert not alka_can_steer(cs, sm), name

  def test_steering_inputs_checked_as_for_engaged(self):
    # B-09: each service the steering reads from, stopped, late or invalid, stops ALKA: it steered on with a stopped
    # paramsd's (lagd's, torqued's, locationd's) last values, and with selfdrived (its alerts) stopped
    for service in ALKA_CHECKED_SERVICES:
      for problem in ('not_alive', 'not_freq_ok', 'invalid'):
        assert not alka_can_steer(CS(), FakeSM(**{problem: (service,)})), (service, problem)

  def test_all_fine_steers(self):
    sm = FakeSM()
    assert alka_can_steer(CS(), sm)
    assert sm.checked == set(ALKA_CHECKED_SERVICES)

  def test_legitimately_invalid_ones_dont_stop_it(self):
    # F-05: driver monitoring sends invalid on a comma three lite (no driver frames); calibrationd's valid isn't asked
    # either (alive and calibrated are)
    assert alka_can_steer(CS(), FakeSM(invalid=('driverMonitoringState', 'extrinsicsCalibration'),
                                       not_freq_ok=('driverMonitoringState', 'extrinsicsCalibration')))

