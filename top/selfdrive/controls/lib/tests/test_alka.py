"""TOP: ALKA (dp_atl) only on the cars it's offered on, and only while it may steer"""
from types import SimpleNamespace

from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase
from opendbc.car.structs import car
from opendbc.safety import ALTERNATIVE_EXPERIENCE
from openpilot.top.selfdrive.controls.lib.alka import ALKA_CHECKED_SERVICES, ALKA_FAULT_WINDOW, ALKA_GEARS, ALKAWarnings, \
  alka_can_steer, alka_enabled, alka_steers, alka_supported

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
            "seatbeltUnlatched": False, "steerFaultTemporary": False, "steerFaultPermanent": False}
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


class TestALKAEnabledAndSteers(OpenpilotTestCase):
  """TOP (B-11): alkaActive as ALKA steering: not on a passive car, not through a steering fault"""

  def test_enabled(self):
    for bits, passive, enabled in ((ALTERNATIVE_EXPERIENCE.ALKA, False, True), (ALTERNATIVE_EXPERIENCE.ALKA, True, False),
                                   (0, False, False), (ALTERNATIVE_EXPERIENCE.ALLOW_AEB, False, False),
                                   (ALTERNATIVE_EXPERIENCE.ALKA | ALTERNATIVE_EXPERIENCE.ALLOW_AEB, False, True)):
      # passive: openpilot off in the settings, dashcam only, no controller (card, after the ALKA bit, panda on noOutput)
      assert alka_enabled(SimpleNamespace(alternativeExperience=int(bits), passive=passive)) is enabled, (bits, passive)

  def test_steers(self):
    assert alka_steers(True, CS(), FakeSM(), standstill=False)

  def test_not_through_a_steering_fault(self):
    # the same frame: latActive was kept off, alkaActive stayed on (restart lock, the ALKA border)
    for fault in ("steerFaultTemporary", "steerFaultPermanent"):
      assert not alka_steers(True, CS(**{fault: True}), FakeSM(), standstill=False), fault
    assert alka_steers(True, CS(), FakeSM(), standstill=False)  # and back once it's gone

  def test_not_otherwise(self):
    assert not alka_steers(False, CS(), FakeSM(), standstill=False)  # not enabled (passive, no ALKA)
    assert not alka_steers(True, CS(), FakeSM(), standstill=True)
    assert not alka_steers(True, CS(doorOpen=True), FakeSM(), standstill=False)


class TestALKAWarnings(OpenpilotTestCase):
  """TOP (B-52): selfdrived's warnings for ALKA while it steers, and through a steering fault that came while it steered"""

  def _run(self, w: ALKAWarnings, frames):
    """frames: (alkaActive or None for a controlsd not alive, steering fault) at 100 Hz: the warnings each frame"""
    return [w.update(i * 0.01, a, f) for i, (a, f) in enumerate(frames)]

  def test_while_it_steers(self):
    assert self._run(ALKAWarnings(True), [(False, False), (True, False), (True, False), (False, False)]) == [False, True, True, False]

  def test_not_enabled(self):
    # no ALKA on the car, or passive: none of them, whatever came
    assert self._run(ALKAWarnings(False), [(True, False), (True, True)]) == [False, False]

  def test_controlsd_not_alive(self):
    # a stopped controlsd's last alkaActive kept them on for good
    assert self._run(ALKAWarnings(True), [(True, False), (None, False), (None, False)]) == [True, False, False]

  def test_fault_while_it_steered(self):
    # alkaActive goes off with the fault (B-11), a frame or so later here: the fault's warning (steerTempUnavailableSilent)
    # stays as long as the fault does
    frames = [(True, False)] * 5 + [(True, True)] + [(False, True)] * 300 + [(False, False)] * 3
    out = self._run(ALKAWarnings(True), frames)
    assert all(out[:306]) and not any(out[306:]), out.index(False)

  def test_fault_not_while_it_steered(self):
    # a fault long after ALKA last steered (stopped, the main switch off): not ALKA's
    frames = [(True, False)] + [(False, False)] * int(ALKA_FAULT_WINDOW / 0.01 + 5) + [(False, True)] * 10
    assert not any(self._run(ALKAWarnings(True), frames)[1:])

  def test_stop_not_engaged(self):
    # stopped at a light, not engaged, ALKA on the car: alkaActive is off at a standstill, so no take control
    assert not any(self._run(ALKAWarnings(True), [(False, False)] * 500))

