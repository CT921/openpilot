import json
import math
import random
import time
import capnp
import numpy as np

import openpilot.cereal.messaging as messaging
from openpilot.cereal.services import SERVICE_LIST
from openpilot.common.params import Params
from openpilot.common.transformations.coordinates import LocalCoord, ecef2geodetic
from openpilot.common.transformations.orientation import rot_from_euler

from openpilot.system.manager.process_config import managed_processes
from openpilot.common.test import OpenpilotTestCase

EARTH_GM = 3.986005e14  # as top/selfdrive/locationd/models/live_kf.py's gravity


class TestLocationdProc(OpenpilotTestCase):
  """TOP's locationd (liveLocationKalman) fed every input a car gives it: GPS (u-blox, or qcom's), camera odometry, a
  calibration, an accelerometer and a still gyro, all valid. The car faces east (BEARING_DEG), parked or driving
  straight (speed, negative reversing)"""
  LLD_MSGS = ['gpsLocationExternal', 'cameraOdometry', 'carState', 'extrinsicsCalibration',
              'accelerometer', 'gyroscope']
  QCOM_MSGS = ['gpsLocation'] + LLD_MSGS[1:]
  BEARING_DEG = 90.0  # where the car faces; parked, also what the GPS bearing says: any (B-43)

  def setup_method(self):
    self.pm = messaging.PubMaster(self.LLD_MSGS + ['gpsLocation'])
    self.llk = messaging.sub_sock('liveLocationKalman', conflate=True, timeout=1000)
    self.llk_msg = None

    self.params = Params()
    self.ublox_available = self.params.get_bool("UbloxAvailable")

    random.seed(123489234)
    self.x = -2710700 + (random.random() * 1e5)
    self.y = -4280600 + (random.random() * 1e5)
    self.z = 3850300 + (random.random() * 1e5)
    self.lat, self.lon, self.alt = ecef2geodetic([self.x, self.y, self.z])
    self.local = LocalCoord.from_ecef([self.x, self.y, self.z])
    self.east0, self.t0, self.speed = 0.0, 0.0, 0.0
    self.gps_hacc, self.gps_vacc, self.vdop = 1.0, 1.0, 1.8
    self.gps_fix = lambda t: {}  # each fix: None (none sent), or what's off in it (north: m, lat, has_fix, bearing...)
    self.gps_way = 1.0  # -1: the GPS has the car going the other way, from where it was at second 0
    self.camodo_ok = True
    self.gear = None  # carState's gearShifter: unknown, as a car that doesn't report it
    self.car_speed = None  # carState's vEgo: the speed it drives at
    self.standstill = False  # carState's
    self.gyro_v = [0.0, 0.0, 0.0]
    self.trans_std, self.gps_sacc = 0.01, 1.0  # the camera odometry's velocity's std, the GPS's speedAccuracy
    self.llks = []  # what was read from locationd
    self.accel_v = self.gravity_sensor()

  def start(self, ublox=True):
    # started once per test: a restart leaves the old one's readers on the sockets, and every send waited for them
    self.params.put_bool("UbloxAvailable", ublox, block=True)
    managed_processes['locationd_llk'].start()
    # sent before it reads, a message is lost, and which was the first decided how it started: a fix before the first carState has a heading
    # that isn't known, on a slow runner now and then
    self.reads = [self.LLD_MSGS[0] if ublox else self.QCOM_MSGS[0]] + self.LLD_MSGS[1:]
    self.wait_until_read(self.reads)

  def wait_until_read(self, names):
    end = time.monotonic() + 10.0
    while not all(self.pm.all_readers_updated(name) for name in names):
      assert time.monotonic() < end, f"locationd doesn't read {names}"
      time.sleep(1e-4)

  def teardown_method(self):
    managed_processes['locationd_llk'].stop()
    self.params.put_bool("UbloxAvailable", self.ublox_available, block=True)

  def east(self, t):
    return self.east0 + self.speed * (t - self.t0)

  def drive(self, t, speed):
    """from second t on, this speed east (negative: reversing, still facing east)"""
    self.east0, self.t0, self.speed = self.east(t), t, speed

  def get_msg(self, name, t):
    try:
      msg = messaging.new_message(name)
    except capnp.lib.capnp.KjException:
      msg = messaging.new_message(name, 0)

    if name in ("gpsLocationExternal", "gpsLocation"):
      fix = self.gps_fix(t * 1e-9)
      if fix is None:
        return None
      gps = getattr(msg, name)
      way = self.gps_way * np.array([math.cos(math.radians(self.BEARING_DEG)), math.sin(math.radians(self.BEARING_DEG)), 0.0])
      lat, lon, alt = self.local.ned2geodetic(np.array([fix.get('north', 0.0), 0.0, 0.0]) + way * self.east(t * 1e-9))
      gps.flags = 1
      gps.hasFix = fix.get('has_fix', True)
      if name == "gpsLocationExternal":
        gps.horizontalAccuracy = fix.get('hacc', self.gps_hacc)
        gps.verticalAccuracy = self.gps_vacc
      else:
        gps.verticalAccuracy = self.vdop  # qcomgpsd: the VDOP, no horizontalAccuracy
      gps.speedAccuracy = self.gps_sacc
      gps.bearingAccuracyDeg = fix.get('bearing_accuracy', 1.0)
      gps.bearingDeg = fix.get('bearing', self.BEARING_DEG if self.gps_way * self.speed >= 0 else (self.BEARING_DEG + 180.0) % 360.0)
      gps.vNED = (way * fix.get('speed', self.speed)).tolist()
      gps.latitude = float(fix.get('lat', lat))
      gps.longitude = float(lon)
      gps.unixTimestampMillis = t * 1e6
      gps.altitude = float(alt)
      msg.logMonoTime = t + int(fix.get('late', 0.0) * 1e9)  # its message this late (jitter), the fix of t
      msg.valid = True
      return msg
    elif name == 'cameraOdometry':
      # stds above locationd's 1e-5 floor: all zeros were rejected, and the odometry never used
      msg.cameraOdometry.rot = [0.0, 0.0, 0.0]
      msg.cameraOdometry.rotStd = [0.01, 0.01, 0.01]
      msg.cameraOdometry.trans = [self.speed, 0.0, 0.0]
      msg.cameraOdometry.transStd = [self.trans_std] * 3
      msg.cameraOdometry.timestampEof = t if self.camodo_ok else 0  # the pose is of 0.1 s before it (B-42)
    elif name == 'carState':
      msg.carState.vEgo = abs(self.speed) if self.car_speed is None else self.car_speed
      msg.carState.standstill = self.standstill
      if self.gear is not None:
        msg.carState.gearShifter = self.gear
    elif name == 'extrinsicsCalibration':
      msg.extrinsicsCalibration.rpyCalib = [0.0, 0.0, 0.0]
      msg.extrinsicsCalibration.calStatus = 'calibrated'
    elif name == 'accelerometer':
      msg.accelerometer.timestamp = t
      msg.accelerometer.init('acceleration').v = self.accel_v
    elif name == 'gyroscope':
      msg.gyroscope.timestamp = t
      msg.gyroscope.init('gyroUncalibrated').v = self.gyro_v
    msg.logMonoTime = t
    msg.valid = True
    return msg

  def gravity_sensor(self):
    """the accelerometer level and still at the test's position: the filter's own gravity there, so it agrees with the
    GPS to the millimeter (facing BEARING_DEG; another heading only turns its 0.2 deg off the vertical). Driving a few
    hundred meters turns it by a few millidegrees"""
    pos = np.array([self.x, self.y, self.z])
    ecef_from_device = LocalCoord.from_ecef(pos).ecef_from_ned_matrix @ rot_from_euler([0, 0, math.radians(self.BEARING_DEG)])
    d = ecef_from_device.T @ (EARTH_GM / np.linalg.norm(pos) ** 3 * pos)
    return [float(-d[2]), float(-d[1]), float(-d[0])]  # locationd takes the sensor's (-v2, -v1, -v0) as the device's (x, y, z)

  def send(self, start, end, names):
    """fake messages of the services named from second `start` to `end`, at their frequencies in services.py, each once
    locationd has read the one before (of those that come faster it reads only the last); what it answers to them in self.llk_msg"""
    self.llk_msg = None
    msgs = []
    for sec in range(start, end):
      for name in names:
        for j in range(int(SERVICE_LIST[name].frequency)):
          msg = self.get_msg(name, int((sec + j / SERVICE_LIST[name].frequency) * 1e9))
          if msg is not None:
            msgs.append(msg)

    for msg in sorted(msgs, key=lambda x: x.logMonoTime):
      self.pm.send(msg.which(), msg)
      if msg.which() in self.reads:
        self.wait_until_read([msg.which()])
      if msg.which() == "cameraOdometry":
        # read as it goes: locationd's publisher, starting, unregisters the readers there are (msgq), and one
        # registers again only when it reads, from the messages after. Read once at the end it had none
        self.recv_llk()

  def recv_llk(self):
    msg = messaging.recv_one_or_none(self.llk)
    if msg is not None:
      self.llk_msg = msg
      self.llks.append(msg)

  def last_llk(self):
    time.sleep(0.5)  # locationd's answer to the last cameraOdometry
    self.recv_llk()
    assert self.llk_msg is not None
    llk = self.llk_msg.liveLocationKalman
    for m in (llk.positionECEF, llk.positionGeodetic, llk.velocityECEF, llk.orientationNED, llk.calibratedOrientationNED):
      assert len(m.value) == 3 and all(math.isfinite(v) for v in m.value), m
    return llk

  def off_m(self, llk, t, north=0.0):
    """how far its position is from where the car is at second t (or `north` m north of there)"""
    truth = self.local.ned2ecef([north, self.east(t), 0.0])
    return float(np.linalg.norm(np.array(llk.positionECEF.value) - truth))

  def yaw_deg(self, llk):
    return math.degrees(llk.calibratedOrientationNED.value[2]) % 360.0

  def test_params_gps(self):
    self.params.remove('LastGPSPositionLLK')
    self.start()

    self.send(0, 65, self.LLD_MSGS)
    llk = self.last_llk()
    time.sleep(0.5)  # with last_llk's, a second for the async params write

    lastGPS = json.loads(self.params.get('LastGPSPositionLLK'))
    self.assertAlmostEqual(lastGPS['latitude'], self.lat, delta=0.001)
    self.assertAlmostEqual(lastGPS['longitude'], self.lon, delta=0.001)
    self.assertAlmostEqual(lastGPS['altitude'], self.alt, delta=0.001)

    # what it publishes: a valid fix where the GPS is
    assert llk.gpsOK and llk.status == 'valid' and llk.positionGeodetic.valid, (llk.gpsOK, llk.status)
    self.assertAlmostEqual(llk.positionGeodetic.value[0], self.lat, delta=0.001)
    self.assertAlmostEqual(llk.positionGeodetic.value[1], self.lon, delta=0.001)
    self.assertAlmostEqual(llk.positionGeodetic.value[2], self.alt, delta=1.0)
    # (B-43) parked from the start: the heading isn't known, nor taken from the GPS bearing, and its std says so
    assert not llk.calibratedOrientationNED.valid
    assert len(llk.calibratedOrientationNED.std) == 3 and llk.calibratedOrientationNED.std[2] > 0.5, llk.calibratedOrientationNED.std

    # (B-38) the GPS goes away: after 2 s the fix is stale, gpsOK goes, and the position isn't valid (dead reckoning)
    without_gps = [name for name in self.LLD_MSGS if name != 'gpsLocationExternal']
    self.send(65, 69, without_gps)
    llk = self.last_llk()
    assert not llk.gpsOK and llk.status != 'valid' and not llk.positionGeodetic.valid, (llk.gpsOK, llk.status)

    # (B-41) fixes 1000 m vague don't bring it back
    self.gps_hacc = 1000.0
    self.send(69, 72, self.LLD_MSGS)
    llk = self.last_llk()
    assert not llk.gpsOK and llk.status != 'valid', (llk.gpsOK, llk.status)

    # (B-40, B-39) nor NaN ones, which don't reset the filter (to its initial place in the Atlantic) either
    self.gps_hacc = 1.0
    self.gps_fix = lambda t: {'lat': math.nan}
    self.send(72, 75, self.LLD_MSGS)
    llk = self.last_llk()
    assert not llk.gpsOK and llk.status != 'valid', (llk.gpsOK, llk.status)
    self.assertAlmostEqual(llk.positionGeodetic.value[0], self.lat, delta=0.001)

    # good fixes again: valid again
    self.gps_fix = lambda t: {}
    self.send(75, 78, self.LLD_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and llk.status == 'valid' and llk.positionGeodetic.valid, (llk.gpsOK, llk.status)

    # (B-41 residual 2) at u-blox's usual accuracy (the filter's R 10x it: its gate ~310 m) a lone fix 150 m off is a
    # jump, left out: within the gate, it was taken in
    self.gps_hacc, self.gps_vacc = 2.15, 3.93
    self.send(78, 81, self.LLD_MSGS)
    before = self.last_llk().positionECEF.value
    # (no fix after it: a reset to it, then back, looked the same). Come three times (that fix again, by its time) it's still
    # one, not three that agree
    jump = {81.5: 0.0, 81.6: -0.1, 81.7: -0.2}  # all at 81.5
    self.gps_fix = lambda t: next(({'north': 150.0, 'late': late} for at, late in jump.items() if abs(t - at) < 0.01),
                                  {'has_fix': False} if t > 81.5 else {})
    self.send(81, 82, self.LLD_MSGS)
    llk = self.last_llk()
    moved = float(np.linalg.norm(np.array(llk.positionECEF.value) - np.array(before)))
    assert moved < 0.005 and llk.gpsOK, moved  # it was 25 mm, parked (all good fixes there)

    # (residual 1) three in a row 150 m off that don't agree with each other (north, south, north) aren't the filter
    # being off: it was reset to the third
    self.gps_hacc, self.gps_vacc = 1.0, 1.0
    jumps = {82.5: 150.0, 82.6: -150.0, 82.7: 150.0}
    self.gps_fix = lambda t: next(({'north': n} for jt, n in jumps.items() if abs(t - jt) < 0.01), {})
    self.send(82, 83, self.LLD_MSGS)
    llk = self.last_llk()
    assert self.off_m(llk, 83.0) < 1.0, self.off_m(llk, 83.0)

    # (residual 1) nor are they, 150 m north, three of them in a row 3 s apart: one, then fixes without a fix, then two
    def stale(t):
      if abs(t - 83.0) < 0.01 or abs(t - 86.0) < 0.01 or abs(t - 86.1) < 0.01:
        return {'north': 150.0}
      return {'has_fix': False}
    self.gps_fix = stale
    self.send(83, 87, self.LLD_MSGS)
    llk = self.last_llk()
    assert self.off_m(llk, 87.0) < 1.0, self.off_m(llk, 87.0)

    # (residual 2) every fix 150 m north (the filter's the one off, as after a tunnel): reset there on the third.
    # Within the gate it wasn't: the R took minutes to bring it over
    self.gps_hacc, self.gps_vacc = 2.15, 3.93
    self.gps_fix = lambda t: {'north': 150.0}
    self.send(87, 88, self.LLD_MSGS)
    llk = self.last_llk()
    assert self.off_m(llk, 88.0, north=150.0) < 5.0, self.off_m(llk, 88.0, north=150.0)
    self.gps_fix = lambda t: {}
    self.send(88, 90, self.LLD_MSGS)
    llk = self.last_llk()
    assert self.off_m(llk, 90.0) < 5.0 and llk.gpsOK and llk.status == 'valid', (self.off_m(llk, 90.0), llk.status)

    # (residual 3) the filter's time stops (no IMU, every camera odometry without its frame's time) and the GPS goes:
    # gpsOK goes after 2 s. By the filter's time it stayed (until a 10 s gap reset it)
    self.camodo_ok = False
    self.send(90, 93, ['cameraOdometry', 'carState', 'extrinsicsCalibration'])
    llk = self.last_llk()
    assert not llk.gpsOK and llk.status != 'valid' and not llk.positionGeodetic.valid, (llk.gpsOK, llk.status)
    self.camodo_ok = True
    self.send(93, 96, self.LLD_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and llk.status == 'valid', (llk.gpsOK, llk.status)

  def test_qcom(self):
    """(B-41 residuals 3, 4) a device without u-blox: qcomgpsd's gpsLocation, 1 Hz, VDOP in verticalAccuracy and no
    horizontalAccuracy"""
    self.start(ublox=False)

    self.send(0, 29, self.QCOM_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and llk.status == 'valid' and llk.positionGeodetic.valid, (llk.gpsOK, llk.status)

    # one fix missed, the one before it 0.25 s early (jitter: ~1.1 s apart at most in C3X logs): still gpsOK 2.2 s
    # after it. By the fix's time, 0.63 s before its message, the window was 1.37 s after the last message
    self.gps_fix = lambda t: None if abs(t - 31.0) < 0.01 else {'late': -0.25} if abs(t - 30.0) < 0.01 else {}
    self.send(29, 32, self.QCOM_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and llk.status == 'valid', (llk.gpsOK, llk.status)

    # fixes with a VDOP of 30 aren't good: no horizontalAccuracy (0), they passed the 50 m
    self.gps_fix = lambda t: {}
    self.vdop = 30.0
    self.send(32, 37, self.QCOM_MSGS)
    llk = self.last_llk()
    assert not llk.gpsOK and llk.status != 'valid', (llk.gpsOK, llk.status)
    self.vdop = 1.8
    self.send(37, 40, self.QCOM_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and llk.status == 'valid', (llk.gpsOK, llk.status)

  def test_wrong_heading_at_the_start(self):
    """bad GPS at a slow start (C3X logs: a car park, under 3.5 m/s) had the filter sure of a heading 150 deg off. Driving
    off it went the other way, each fix further from it than the one before: every one was left out as a jump, for as long
    as the car drove. Here the GPS has the car go west at 3 m/s first"""
    self.start(ublox=False)
    self.send(0, 5, self.QCOM_MSGS)
    self.gps_way = -1.0
    self.drive(5.0, 3.0)
    self.send(5, 25, self.QCOM_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and abs(self.yaw_deg(llk) - 270.0) < 20.0 and llk.calibratedOrientationNED.valid, self.yaw_deg(llk)  # and sure of it

    # then right, from where it had the car (within 25 m: the fixes here are of their message's time, 0.63 s of driving
    # after what locationd takes qcom's for)
    east = -self.east(25.0)
    self.gps_way = 1.0
    self.drive(25.0, 25.0)  # more than GPS_CONSISTENT_DIST from one fix to the next
    self.east0 = east
    self.send(25, 36, self.QCOM_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and llk.status == 'valid', (llk.gpsOK, llk.status)
    assert self.off_m(llk, 36.0) < 25.0 and abs(self.yaw_deg(llk) - 90.0) < 10.0, (self.off_m(llk, 36.0), self.yaw_deg(llk))

    # a jump that isn't the filter's: a fix 150 m north, once, then one 150 m south: left out, with their bearings
    self.gps_fix = lambda t: {'north': 150.0, 'bearing': 200.0} if abs(t - 37.0) < 0.01 else \
      {'north': -150.0, 'bearing': 200.0} if abs(t - 38.0) < 0.01 else {}
    self.send(36, 41, self.QCOM_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and self.off_m(llk, 41.0) < 25.0 and abs(self.yaw_deg(llk) - 90.0) < 10.0, (self.off_m(llk, 41.0), self.yaw_deg(llk))

  def test_driving(self):
    """(B-41 residual 1 and the reversing) driving east at 6 m/s, carState without a gear (as a car that doesn't
    report it): the heading from the GPS bearing"""
    self.start()
    self.drive(0.0, 6.0)
    # without a fix or the camera's odometry yet, the filter's velocity is its initial one (about 0): not a speed. It was
    # valid, and mapd_manager took the car for stopped
    self.camodo_ok = False
    self.gps_fix = lambda t: {'has_fix': False}  # GPS messages without one: the filter starts once every service has come
    for t in range(3, 25, 3):  # until it has the calibration: one sent while it starts is lost
      self.send(t - 3, t, self.LLD_MSGS)
      llk = self.last_llk()
      assert not llk.velocityDevice.valid and llk.velocityDevice.std[0] > 5.0, (llk.velocityDevice.value, llk.velocityDevice.std)
      assert not llk.velocityCalibrated.valid
      if llk.angularVelocityCalibrated.valid:
        break
    assert llk.angularVelocityCalibrated.valid  # calibrated, but the same unknown speed
    self.camodo_ok, self.gps_fix = True, lambda t: {}
    self.send(t, 40, self.LLD_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and llk.status == 'valid' and llk.calibratedOrientationNED.valid, (llk.gpsOK, llk.status)
    assert llk.velocityDevice.valid and abs(llk.velocityDevice.value[0] - 6.0) < 0.5, (llk.velocityDevice.value, llk.velocityDevice.std)
    assert llk.velocityCalibrated.valid and abs(llk.velocityCalibrated.value[0] - 6.0) < 0.5, (llk.velocityCalibrated.value, llk.velocityCalibrated.std)
    assert self.off_m(llk, 40.0) < 5.0 and abs(self.yaw_deg(llk) - 90.0) < 5.0, (self.off_m(llk, 40.0), self.yaw_deg(llk))

    # (residual 1) three fixes in a row with the bearing wrong (west), the third also 150 m north: the jump is left out
    # before the heading's reset. It was reset ahead of the gate: to the jump, heading west
    def wrong(t):
      if abs(t - 40.5) < 0.01 or abs(t - 40.6) < 0.01:
        return {'bearing': 270.0}
      return {'bearing': 270.0, 'north': 150.0} if abs(t - 40.7) < 0.01 else {}
    self.gps_fix = wrong
    self.send(40, 41, self.LLD_MSGS)
    llk = self.last_llk()
    assert self.off_m(llk, 41.0) < 5.0 and abs(self.yaw_deg(llk) - 90.0) < 5.0, (self.off_m(llk, 41.0), self.yaw_deg(llk))
    self.gps_fix = lambda t: {}
    self.send(41, 43, self.LLD_MSGS)

    # (residual 1) three bearings in a row 1 rad and more off, that don't agree (west, south, north): not a heading
    bearings = {43.5: 270.0, 43.6: 180.0, 43.7: 0.0}
    self.gps_fix = lambda t: next(({'bearing': b} for bt, b in bearings.items() if abs(t - bt) < 0.01), {})
    self.send(43, 44, self.LLD_MSGS)
    llk = self.last_llk()
    assert abs(self.yaw_deg(llk) - 90.0) < 5.0, self.yaw_deg(llk)

    # (residual 1) nor three west 3 s apart: one, fixes without a fix, then two
    def stale(t):
      if abs(t - 44.0) < 0.01 or abs(t - 47.0) < 0.01 or abs(t - 47.1) < 0.01:
        return {'bearing': 270.0}
      return {'has_fix': False}
    self.gps_fix = stale
    self.send(44, 48, self.LLD_MSGS)
    llk = self.last_llk()
    assert abs(self.yaw_deg(llk) - 90.0) < 5.0, self.yaw_deg(llk)
    self.gps_fix = lambda t: {}
    self.send(48, 50, self.LLD_MSGS)

    # reversing at 6 m/s, still facing east, the GPS bearing west: the gear doesn't say (UNKNOWN), the camera does.
    # It took the bearing for the heading, 180 deg off
    self.drive(50.0, -6.0)
    self.send(50, 55, self.LLD_MSGS)
    llk = self.last_llk()
    assert self.off_m(llk, 55.0) < 5.0 and abs(self.yaw_deg(llk) - 90.0) < 5.0, (self.off_m(llk, 55.0), self.yaw_deg(llk))
    # and with the gear saying so
    self.gear = 'reverse'
    self.send(55, 60, self.LLD_MSGS)
    llk = self.last_llk()
    assert self.off_m(llk, 60.0) < 5.0 and abs(self.yaw_deg(llk) - 90.0) < 5.0, (self.off_m(llk, 60.0), self.yaw_deg(llk))

  def test_a_first_fix_driving(self):
    """on the road before the first fix, and that one's bearing isn't sure (0000005b's first two: 27 and 21 deg): the filter has the car
    facing north, the GPS has it going south-southeast. What the filter makes of that and the camera's velocity isn't the car's, and its
    std doesn't say so (here for about a second)"""
    self.BEARING_DEG = 150.0
    self.trans_std, self.gps_sacc = 0.2, 0.3
    self.start(ublox=False)
    self.drive(0.0, 12.0)
    self.gps_fix = lambda t: None if t < 3.0 else {'bearing_accuracy': 25.0} if t < 5.0 else {}
    self.llks = []
    self.send(0, 12, self.QCOM_MSGS)
    llk = self.last_llk()
    for msg in self.llks:
      seen = msg.liveLocationKalman
      for m in (seen.velocityDevice, seen.velocityCalibrated, seen.velocityECEF, seen.velocityNED):
        assert not m.valid or abs(np.linalg.norm(m.value) - 12.0) < 2.0, (seen.timeSinceReset, m.value, seen.velocityDevice.std)
    # the bearing was sure: the filter's is the car's
    for m in (llk.velocityDevice, llk.velocityCalibrated, llk.velocityECEF, llk.velocityNED):
      assert m.valid and abs(np.linalg.norm(m.value) - 12.0) < 1.5, m.value
    heading = math.degrees(math.atan2(llk.velocityNED.value[1], llk.velocityNED.value[0]))
    assert abs(heading - 150.0) < 10.0, heading

    # far off carState's (wheels that lock, or spin): which one's right isn't known. Not asked once carState's gone
    self.car_speed = 3.0
    self.send(12, 14, self.QCOM_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and not any(m.valid for m in (llk.velocityDevice, llk.velocityCalibrated, llk.velocityECEF, llk.velocityNED))
    self.send(14, 17, [name for name in self.QCOM_MSGS if name != 'carState'])
    assert self.last_llk().velocityDevice.valid

  def test_between_two_tunnels(self):
    """國道5號 (0000003f): no fix through a tunnel, 8 s of the open with fixes 800 m off that say half the car's speed, then the next tunnel:
    left out, all of them, as they agreed with each other the filter was reset there"""
    self.start()
    self.drive(0.0, 18.0)
    self.gps_fix = lambda t: {} if t < 20.0 else {'speed': 9.0, 'north': 800.0, 'hacc': 40.0} if 26.0 <= t < 34.0 else {'has_fix': False}
    self.send(0, 20, self.LLD_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and self.off_m(llk, 20.0) < 5.0, self.off_m(llk, 20.0)
    self.llks = []
    self.send(20, 40, self.LLD_MSGS)
    llk = self.last_llk()
    assert self.off_m(llk, 40.0) < 20.0 and abs(self.yaw_deg(llk) - 90.0) < 3.0, (self.off_m(llk, 40.0), self.yaw_deg(llk))
    assert not llk.gpsOK and not any(msg.liveLocationKalman.gpsOK for msg in self.llks[-300:])  # of about 400: from 2 s after the last good one on
    # out of it: as good as before, at once
    self.gps_fix = lambda t: {}
    self.send(40, 42, self.LLD_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and llk.status == 'valid' and self.off_m(llk, 42.0) < 5.0, (llk.gpsOK, llk.status, self.off_m(llk, 42.0))

    # wheels that aren't that far off don't have the GPS left out (a Prius v's 5.6 % slow; a fix that's late as the car brakes hard)
    for t, speed, car, ok in ((42, 18.0, 13.5, True), (45, 18.0, 12.5, False), (48, 36.0, 29.5, True), (51, 36.0, 28.0, False)):
      self.drive(float(t), speed)
      self.car_speed = car
      self.send(t, t + 3, self.LLD_MSGS)
      assert self.last_llk().gpsOK == ok, (speed, car)
    # nor a carState that's gone
    self.send(54, 57, [name for name in self.LLD_MSGS if name != 'carState'])
    assert self.last_llk().gpsOK

  def way_off_deg(self, llk):
    """how far off BEARING_DEG the car goes; 0 slower than anything takes it from"""
    north, east = list(llk.velocityNED.value)[:2]
    return abs((math.degrees(math.atan2(east, north)) - self.BEARING_DEG + 180.0) % 360.0 - 180.0) if math.hypot(north, east) > 2.0 else 0.0

  def test_from_a_stop(self):
    """parked since the start, facing south-southeast, then off (00000007): how fast it goes is right at once, but the filter has it going
    elsewhere for seconds: the way it goes isn't known until the way it faces is"""
    self.BEARING_DEG = 150.0
    self.trans_std, self.gps_sacc = 0.2, 0.3
    self.start()
    self.gps_fix = lambda t: {'bearing': 0.0, 'bearing_accuracy': 156.0} if t < 5.0 else {}
    self.send(0, 5, self.LLD_MSGS)
    self.llks = []
    for t in range(5, 11):  # 1.5 m/s^2
      self.drive(float(t), 1.5 * (t - 4))
      self.send(t, t + 1, self.LLD_MSGS)
    self.send(11, 15, self.LLD_MSGS)
    elsewhere = 0
    for llk in (msg.liveLocationKalman for msg in self.llks):
      off = self.way_off_deg(llk)
      if off > 30.0:
        elsewhere += llk.velocityDevice.valid
        assert not llk.velocityNED.valid and not llk.velocityECEF.valid, (llk.timeSinceReset, off, llk.orientationNED.std)
    assert elsewhere  # or it wasn't tried
    assert llk.velocityNED.valid and llk.velocityECEF.valid and llk.velocityDevice.valid and off < 20.0, off

  def test_a_slow_first_fix(self):
    """a first fix at 4 m/s (00000006): too slow for its bearing to be the heading, and the filter's sure of another one: which way the car
    goes isn't known until it's faster"""
    self.BEARING_DEG = 180.0
    self.trans_std = 0.05
    self.start(ublox=False)
    self.drive(0.0, 4.0)
    self.gps_fix = lambda t: None if t < 3.0 else {'bearing_accuracy': 30.0} if t < 6.0 else {}
    self.llks = []
    self.send(0, 10, self.QCOM_MSGS)
    self.drive(10.0, 6.0)
    self.send(10, 32, self.QCOM_MSGS)
    sure = 0
    for llk in (msg.liveLocationKalman for msg in self.llks):
      off = self.way_off_deg(llk)
      if off > 30.0:
        sure += llk.velocityDevice.valid and llk.orientationNED.valid
        assert not llk.velocityNED.valid and not llk.velocityECEF.valid, (llk.timeSinceReset, off, llk.orientationNED.std)
    assert sure  # or it wasn't tried
    assert llk.velocityNED.valid and llk.velocityECEF.valid and off < 10.0, off

    # and in a car park the GPS has it going the other way, not sure of it: the filter's right, but it isn't known until the GPS agrees
    self.gps_way = -1.0
    self.gps_fix = lambda t: {'bearing_accuracy': 40.0}
    self.drive(32.0, 3.0)
    self.send(32, 36, self.QCOM_MSGS)
    llk = self.last_llk()
    assert llk.gpsOK and llk.orientationNED.valid and llk.velocityDevice.valid and not llk.velocityNED.valid
    self.gps_way = 1.0
    self.gps_fix = lambda t: {}
    self.drive(36.0, 6.0)
    self.send(36, 50, self.QCOM_MSGS)
    llk = self.last_llk()
    assert llk.velocityNED.valid and self.way_off_deg(llk) < 10.0, self.way_off_deg(llk)

  def test_stopped(self):
    """stopped in a car park (no GPS, no camera odometry to speak of), the gyro and the accelerometer off, as they are: as carState says
    it stands, they neither turn it nor set it going. Told so with each carState (100 Hz), what makes locationd cost most stopped:
    20 times a second, for as much weight, it went 3 m in these 15 s (0.3 m/s), 0.14 m as it is"""
    self.standstill = True
    self.start()
    self.send(0, 10, self.LLD_MSGS)
    self.gps_fix, self.trans_std = (lambda t: None), 5.0
    self.gyro_v, self.accel_v = [-0.01, 0.0, 0.0], (np.array(self.accel_v) + [0.0, 0.0, 0.3]).tolist()  # rad/s to the right, m/s^2 back
    self.llks = []
    self.send(10, 25, self.LLD_MSGS)
    assert self.llks
    for llk in (msg.liveLocationKalman for msg in self.llks):
      # with room: faster than they come on a device, its messages don't reach locationd in this order (0.06 m/s, 0.5 m on a CI runner)
      assert np.abs(llk.velocityDevice.value).max() < 0.2 and self.off_m(llk, 0) < 1.5, (llk.velocityDevice.value, self.off_m(llk, 0))
      assert abs(llk.angularVelocityCalibrated.value[2]) < 0.003, llk.angularVelocityCalibrated.value
