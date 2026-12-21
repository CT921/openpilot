import unittest

from opendbc.can import CANPacker
from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car.structs import CarControl, CarParams, CarState, TopFlags
from opendbc.car.fw_versions import build_fw_dict
from opendbc.car.toyota.fingerprints import FW_VERSIONS
from opendbc.car.toyota.carcontroller import CarController, TSS2_SMOOTH_KI
from opendbc.car.toyota.carstate import BRAKEHOLD_MAX_DOWNHILL, CarState as ToyotaCarState
from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.radar_interface import RadarInterface
from opendbc.car.toyota.values import CAR, DBC, ToyotaFlags, FW_QUERY_CONFIG, PLATFORM_CODE_ECUS, \
                                                  FUZZY_EXCLUDED_PLATFORMS, get_platform_codes, match_fw_to_car_fuzzy, \
                                                  auto_brakehold_supported, rsa_speed_limit
from opendbc.car.common.conversions import Conversions as CV
from opendbc.testing import fuzzy_test

Ecu = CarParams.Ecu


def check_fw_version(fw_version: bytes) -> bool:
  # TODO: just use the FW patterns, need to support all chunks
  return b'?' not in fw_version and b'!' not in fw_version


def cars_with(flags):
  return {c for c in CAR if c.config.flags & flags}


class TestToyotaInterfaces(unittest.TestCase):
  def test_car_flags(self):
    # Angle and radar-ACC cars are always TSS2 cars
    assert not (cars_with(ToyotaFlags.ANGLE_CONTROL | ToyotaFlags.RADAR_ACC) - cars_with(ToyotaFlags.TSS2))

  def test_auto_brakehold_cars(self):
    # TOP: AleSato's automatic brakehold is for TSS2 hybrids whose camera does ACC, without SecOC
    F = ToyotaFlags
    assert auto_brakehold_supported(F.TSS2 | F.HYBRID)
    assert auto_brakehold_supported(F.TSS2 | F.HYBRID | F.AUTO_BRAKE_HOLD | F.HAS_BSM)
    for flags in (0, F.TSS2, F.HYBRID, F.TSS2 | F.HYBRID | F.RADAR_ACC, F.TSS2 | F.HYBRID | F.SECOC):
      assert not auto_brakehold_supported(flags), flags

  def test_brakehold_downhill(self):
    # TOP: AleSato's automatic brakehold holds after 1 s stopped, not on a downhill of BRAKEHOLD_MAX_DOWNHILL (3 deg) or
    # more (CT921, 2025-06): there brakeholdSlopeBlocked instead, as long stopped, for openpilot to tell the driver
    CP = CarInterface.get_params(CAR.TOYOTA_COROLLA_TSS2, gen_empty_fingerprint(), [], False, False, 0, False)
    CP.flags |= (ToyotaFlags.HYBRID | ToyotaFlags.AUTO_BRAKE_HOLD).value
    assert auto_brakehold_supported(CP.flags)
    for slope, held in ((0, True), (5, True), (-2, True), (-BRAKEHOLD_MAX_DOWNHILL, False), (-7, False)):
      CS = ToyotaCarState(CP)
      CS.brakehold_condition_satisfied = True
      CS.slope_angle = slope
      for frame in range(CS.time_to_brakehold + 50):
        CS.update_brakehold()
        on = frame > CS.time_to_brakehold
        self.assertEqual((held and on, not held and on), (CS.out_top.brakeholdGovernor, CS.out_top.brakeholdSlopeBlocked),
                         f"{slope=} {frame=}")
      CS.brakehold_condition_satisfied = False  # moving, gas, cruise engaged, reverse or park, ACC main off
      CS.update_brakehold()
      self.assertEqual((False, False), (CS.out_top.brakeholdGovernor, CS.out_top.brakeholdSlopeBlocked), f"{slope=}")
      CS.brakehold_condition_satisfied = True
      CS.update_brakehold()
      self.assertEqual((False, False), (CS.out_top.brakeholdGovernor, CS.out_top.brakeholdSlopeBlocked), f"{slope=} again")

  def test_brakehold_kept_through_the_stop(self):
    # TOP: once held, the slope reading doesn't end it in that stop: ASLP keeps moving after the car stops (a downhill stop
    # read -5, -6, -7, -6, -5 deg in its first 4 s), and one reading past the limit let go of a car the driver's foot had
    # left. What ends the stop still ends it, and the next stop decides again
    CP = CarInterface.get_params(CAR.TOYOTA_COROLLA_TSS2, gen_empty_fingerprint(), [], False, False, 0, False)
    CP.flags |= (ToyotaFlags.HYBRID | ToyotaFlags.AUTO_BRAKE_HOLD).value
    CS = ToyotaCarState(CP)

    def state():
      return CS.out_top.brakeholdGovernor, CS.out_top.brakeholdSlopeBlocked

    def stop(slopes, frames):
      for slope in slopes:
        CS.slope_angle = slope
        for _ in range(frames):
          CS.update_brakehold()
          yield slope

    CS.brakehold_condition_satisfied = True
    for _ in stop([-2], CS.time_to_brakehold + 2):
      pass
    self.assertEqual((True, False), state())
    for slope in stop([-3, -4, -7, -6, -5, -2, -9], 30):
      self.assertEqual((True, False), state(), f"{slope=}")

    # the stop ends (moving, gas, ...): the next one on that downhill doesn't hold, and says so
    CS.brakehold_condition_satisfied = False
    CS.update_brakehold()
    self.assertEqual((False, False), state())
    CS.brakehold_condition_satisfied = True
    for frame, _ in enumerate(stop([-5], CS.time_to_brakehold + 30)):
      self.assertEqual((False, frame > CS.time_to_brakehold), state(), f"{frame=}")

    # not held yet when the reading passes the limit: not held, as before; back within it, held as long after
    CS.brakehold_condition_satisfied = False
    CS.update_brakehold()
    CS.brakehold_condition_satisfied = True
    for _ in stop([-2], CS.time_to_brakehold // 2):
      self.assertEqual((False, False), state())
    for frame, _ in enumerate(stop([-4], CS.time_to_brakehold + 30)):
      self.assertEqual((False, frame > CS.time_to_brakehold), state(), f"{frame=}")
    for frame, _ in enumerate(stop([-2], CS.time_to_brakehold + 30)):
      self.assertEqual((frame > CS.time_to_brakehold, False), state(), f"{frame=}")

  def test_enable_dsu_needs_dsu_off_the_bus(self):
    # TOP: openpilot takes over the DSU's longitudinal (enableDsu) only when the DSU neither answered the firmware query nor
    # sends ACC_CONTROL (0x343) on the powertrain bus: a DSU that missed the query would be a second controller
    car_fw = [CarParams.CarFw(ecu=Ecu.eps, fwVersion=b"8965B47023\x00\x00\x00\x00\x00\x00", address=0x7a1),
              CarParams.CarFw(ecu=Ecu.engine, fwVersion=b"\x0230ZC2000\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00", address=0x7e0)]
    dsu_fw = [*car_fw, CarParams.CarFw(ecu=Ecu.dsu, fwVersion=b"881514703100\x00\x00\x00\x00", address=0x791)]
    for fw, acc_control, enable in ((car_fw, False, True), (car_fw, True, False), (dsu_fw, False, False), ([], False, False)):
      fingerprint = gen_empty_fingerprint()
      if acc_control:
        fingerprint[0][0x343] = 8
      fingerprint[2][0x343] = 8  # on the camera bus it's not the DSU
      CP = CarInterface.get_params(CAR.TOYOTA_PRIUS, fingerprint, fw, False, False, 0, False)
      self.assertEqual(enable, CP.enableDsu, f"{acc_control=} {[f.ecu for f in fw]}")
      if acc_control:
        self.assertFalse(CP.openpilotLongitudinalControl)

  def test_rsa_speed_limit(self):
    # TOP: the speed limit sign from Road Sign Assist (RSA1), in the cluster's units
    assert rsa_speed_limit(1, 50, True) == 50 * CV.KPH_TO_MS
    assert rsa_speed_limit(1, 35, False) == 35 * CV.MPH_TO_MS
    assert rsa_speed_limit(1, 199, True) == 199 * CV.KPH_TO_MS
    # no sign, a sign without a number (200-254), no limit (255), nothing
    for tsgn1, spdval1 in ((0, 50), (2, 50), (1, 0), (1, 200), (1, 254), (1, 255)):
      assert rsa_speed_limit(tsgn1, spdval1, True) == 0., (tsgn1, spdval1)

  def test_lta_platforms(self):
    # At this time, only RAV4 2023 is expected to use LTA/angle control
    assert cars_with(ToyotaFlags.ANGLE_CONTROL) == {CAR.TOYOTA_RAV4_TSS2_2023}

  def test_tss2_dbc(self):
    # We make some assumptions about TSS2 platforms,
    # like looking up certain signals only in this DBC
    for car_model in CAR:
      if car_model.config.flags & ToyotaFlags.TSS2 and not (car_model.config.flags & ToyotaFlags.SECOC):
        assert DBC[car_model][Bus.pt] == "toyota_nodsu_pt_generated"

  def test_essential_ecus(self):
    # Asserts standard ECUs exist for each platform
    common_ecus = {Ecu.fwdRadar, Ecu.fwdCamera}
    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
        present_ecus = {ecu[0] for ecu in ecus}
        missing_ecus = common_ecus - present_ecus
        assert len(missing_ecus) == 0

        # Some exceptions for other common ECUs
        if car_model not in (CAR.TOYOTA_ALPHARD_TSS2,):
          assert Ecu.abs in present_ecus

        if car_model not in (CAR.TOYOTA_MIRAI,):
          assert Ecu.engine in present_ecus

        if car_model not in (CAR.TOYOTA_PRIUS_V, CAR.LEXUS_CTH):
          assert Ecu.eps in present_ecus


class TestToyotaFingerprint(unittest.TestCase):
  def test_non_essential_ecus(self):
    # Ensures only the cars that have multiple engine ECUs are in the engine non-essential ECU list
    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
        engine_ecus = {ecu for ecu in ecus if ecu[0] == Ecu.engine}
        assert (len(engine_ecus) > 1) == (car_model in FW_QUERY_CONFIG.non_essential_ecus[Ecu.engine]), \
          f"Car model unexpectedly {'not ' if len(engine_ecus) > 1 else ''}in non-essential list"

  def test_valid_fw_versions(self):
    # Asserts all FW versions are valid
    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
        for fws in ecus.values():
          for fw in fws:
            assert check_fw_version(fw), fw

  # Tests for part numbers, platform codes, and sub-versions which Toyota will use to fuzzy
  # fingerprint in the absence of full FW matches:
  @fuzzy_test(max_examples=100)
  def test_platform_codes_fuzzy_fw(self, fuzzy):
    get_platform_codes(fuzzy.list(fuzzy.binary))

  def test_platform_code_ecus_available(self):
    # Asserts ECU keys essential for fuzzy fingerprinting are available on all platforms
    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
        for platform_code_ecu in PLATFORM_CODE_ECUS:
          if platform_code_ecu == Ecu.eps and car_model in (CAR.TOYOTA_PRIUS_V, CAR.LEXUS_CTH,):
            continue
          if platform_code_ecu == Ecu.abs and car_model in (CAR.TOYOTA_ALPHARD_TSS2,):
            continue
          assert platform_code_ecu in [e[0] for e in ecus]

  def test_fw_format(self):
    # Asserts:
    # - every supported ECU FW version returns one platform code
    # - every supported ECU FW version has a part number
    # - expected parsing of ECU sub-versions

    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
        for ecu, fws in ecus.items():
          if ecu[0] not in PLATFORM_CODE_ECUS:
            continue

          codes = dict()
          for fw in fws:
            result = get_platform_codes([fw])
            # Check only one platform code and sub-version
            assert 1 == len(result), f"Unable to parse FW: {fw}"
            assert 1 == len(list(result.values())[0]), f"Unable to parse FW: {fw}"
            codes |= result

          # Toyota places the ECU part number in their FW versions, assert all parsable
          # Note that there is only one unique part number per ECU across the fleet, so this
          # is not important for identification, just a sanity check.
          assert all(code.count(b"-") > 1 for code in codes), f"FW does not have part number: {fw} {codes}"

  def test_platform_codes_spot_check(self):
    # Asserts basic platform code parsing behavior for a few cases
    results = get_platform_codes([
      b"F152607140\x00\x00\x00\x00\x00\x00",
      b"F152607171\x00\x00\x00\x00\x00\x00",
      b"F152607110\x00\x00\x00\x00\x00\x00",
      b"F152607180\x00\x00\x00\x00\x00\x00",
    ])
    assert results == {b"F1526-07-1": {b"10", b"40", b"71", b"80"}}

    results = get_platform_codes([
      b"\x028646F4104100\x00\x00\x00\x008646G5301200\x00\x00\x00\x00",
      b"\x028646F4104100\x00\x00\x00\x008646G3304000\x00\x00\x00\x00",
    ])
    assert results == {b"8646F-41-04": {b"100"}}

    # Short version has no part number
    results = get_platform_codes([
      b"\x0235870000\x00\x00\x00\x00\x00\x00\x00\x00A0202000\x00\x00\x00\x00\x00\x00\x00\x00",
      b"\x0235883000\x00\x00\x00\x00\x00\x00\x00\x00A0202000\x00\x00\x00\x00\x00\x00\x00\x00",
    ])
    assert results == {b"58-70": {b"000"}, b"58-83": {b"000"}}

    results = get_platform_codes([
      b"F152607110\x00\x00\x00\x00\x00\x00",
      b"F152607140\x00\x00\x00\x00\x00\x00",
      b"\x028646F4104100\x00\x00\x00\x008646G5301200\x00\x00\x00\x00",
      b"\x0235879000\x00\x00\x00\x00\x00\x00\x00\x00A4701000\x00\x00\x00\x00\x00\x00\x00\x00",
    ])
    assert results == {b"F1526-07-1": {b"10", b"40"}, b"8646F-41-04": {b"100"}, b"58-79": {b"000"}}

  def test_fuzzy_excluded_platforms(self):
    # Asserts a list of platforms that will not fuzzy fingerprint with platform codes due to them being shared.
    platforms_with_shared_codes = set()
    for platform, fw_by_addr in FW_VERSIONS.items():
      car_fw = []
      for ecu, fw_versions in fw_by_addr.items():
        ecu_name, addr, sub_addr = ecu
        for fw in fw_versions:
          car_fw.append(CarParams.CarFw(ecu=ecu_name, fwVersion=fw, address=addr,
                                        subAddress=0 if sub_addr is None else sub_addr))

      CP = CarParams(carFw=car_fw)
      matches = match_fw_to_car_fuzzy(build_fw_dict(CP.carFw), CP.carVin, FW_VERSIONS)
      if len(matches) == 1:
        assert list(matches)[0] == platform
      else:
        # If a platform has multiple matches, add it and its matches
        platforms_with_shared_codes |= {str(platform), *matches}

    assert platforms_with_shared_codes == FUZZY_EXCLUDED_PLATFORMS, (len(platforms_with_shared_codes), len(FW_VERSIONS))


class TestToyotaRadarStatus(unittest.TestCase):
  """TOP: RADAR_STATUS 0 ("no points", non-US cars at a standstill) isn't an error, a fault or pre-fault is"""

  def _errors(self, radar_status: int, pre_fault: int):
    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_PRIUS_V)
    RI = RadarInterface(CP)
    packer = CANPacker(DBC[CP.carFingerprint][Bus.radar])
    msgs = [packer.make_can_msg('STATUS_MSG', 1, {'RADAR_STATUS': radar_status, 'RADAR_PRE_FAULT': pre_fault})]
    msgs += [packer.make_can_msg(addr, 1, {}) for addr in RI.RADAR_A_MSGS + RI.RADAR_B_MSGS]
    rr = None
    for t in range(10):
      rr = RI.update([(int(t * 5e7), msgs)]) or rr
    assert rr is not None
    return rr.errors

  def test_ok(self):
    assert not self._errors(1, 0).radarUnavailableTemporary

  def test_no_points_at_standstill(self):
    assert not self._errors(0, 0).radarUnavailableTemporary

  def test_fault(self):
    assert self._errors(3, 0).radarUnavailableTemporary
    assert self._errors(1, 3).radarUnavailableTemporary


class TestToyotaTSSPTune(unittest.TestCase):
  """TOP: TSS-P tune follows dodgypilot's Prius PCM compensation"""

  def setUp(self):
    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_PRIUS_V)
    CP.flags |= ToyotaFlags.TSSP_TUNE.value | ToyotaFlags.SMART_DSU.value
    self.CC_ = CarController(DBC[CP.carFingerprint], CP)

    class FakeCS:
      out: CarState
      pcm_accel_net: float
      pcm_accel_net_valid: bool
    self.CS = FakeCS()
    self.CS.out = CarState(vEgo=10., canValid=True)
    self.CS.pcm_accel_net = 0.3
    self.CS.pcm_accel_net_valid = True

  def _step(self, accel, stopping=False, fcw=False, long_active=True):
    CC = CarControl(longActive=long_active)
    CC.actuators.accel = accel
    cmd, accel_net = self.CC_._update_tssp_long(CC, self.CS, stopping, fcw, False)
    self.CC_.accel = cmd
    return cmd, accel_net

  def _settle(self, accel, **kwargs):
    for _ in range(100):
      out = self._step(accel, **kwargs)
    return out

  def test_compensates_positive_request(self):
    cmd, accel_net = self._settle(0.5)
    self.assertAlmostEqual(cmd, 0.8)
    self.assertAlmostEqual(accel_net, 0.5)

  def test_compensation_continuous_through_zero(self):
    # no step in the command when LongControl's request crosses 0 (bucking in steady cruise)
    up, _ = self._settle(0.01)
    down, _ = self._settle(-0.01)
    self.assertLess(abs(up - down), 0.03)
    self.assertAlmostEqual(self._settle(0.1)[0], 0.1 + 0.3 * 0.1 / 0.5)

  def test_no_compensation_on_braking(self):
    cmd, _ = self._settle(-1.0)
    self.assertAlmostEqual(cmd, -1.0)

  def test_no_propulsion_when_stopping_or_fcw(self):
    self.assertLessEqual(self._settle(0.5, stopping=True)[0], 0.0)
    self.assertLessEqual(self._settle(0.5, fcw=True)[0], 0.0)

  def test_positive_growth_rate_limited(self):
    self._settle(0.0)
    cmd, _ = self._step(1.5)
    self.assertLessEqual(cmd, 0.12 + 1e-6)

  def test_stale_force_no_compensation(self):
    self.CS.pcm_accel_net_valid = False
    cmd, _ = self._settle(0.5)
    self.assertAlmostEqual(cmd, 0.5)

  def test_inactive(self):
    self.assertEqual(self._settle(0.5, long_active=False), (0.0, 0.0))

  def test_launch_feedforward(self):
    # TSS-P: positive requests scaled by 1.3 at 0 m/s, 1.15 at 5 m/s, none from 10 m/s
    self.CS.pcm_accel_net_valid = False
    for v_ego, expected in ((0., 0.5 * 1.3), (5., 0.5 * 1.15), (10., 0.5), (25., 0.5)):
      self.CS.out.vEgo = v_ego
      cmd, accel_net = self._settle(0.5)
      self.assertAlmostEqual(cmd, expected, places=5)
      self.assertAlmostEqual(accel_net, 0.5)  # ACCEL_CMD_ALT stays LongControl's request

  def test_launch_feedforward_limits(self):
    self.CS.pcm_accel_net_valid = False
    self.CS.out.vEgo = 0.
    self.assertAlmostEqual(self._settle(-1.0)[0], -1.0)  # never on braking
    self.assertLessEqual(self._settle(0.5, stopping=True)[0], 0.0)
    self.assertLessEqual(self._settle(1.9)[0], self.CC_.params.ACCEL_MAX)

  def test_launch_feedforward_only_with_sdsu(self):
    # tune on but no sDSU (TSS-P without DSU, or TSS2): no launch feedforward
    for car in (CAR.TOYOTA_PRIUS_V, CAR.TOYOTA_RAV4_TSS2):
      CP = CarInterface.get_non_essential_params(car)
      CP.flags |= ToyotaFlags.TSSP_TUNE.value
      self.assertFalse(CP.flags & ToyotaFlags.SMART_DSU)
      self.CC_ = CarController(DBC[CP.carFingerprint], CP)
      self.CS.pcm_accel_net_valid = False
      self.CS.out.vEgo = 0.
      self.assertAlmostEqual(self._settle(0.5)[0], 0.5)

  def test_sdsu_tune_keeps_longcontrol_ki_zero(self):
    # TSS-P tune + sDSU: no LongControl integral (it wound up on the PCM lag and surged after hard brakes)
    fingerprint = {i: {} for i in range(8)}
    fingerprint[0][0x2FF] = 8
    CP = CarInterface.get_params(CAR.TOYOTA_PRIUS_V, fingerprint, [], False, False, TopFlags.ToyotaTSSPTune, False)
    self.assertTrue(CP.flags & ToyotaFlags.SMART_DSU)
    self.assertTrue(CP.flags & ToyotaFlags.TSSP_TUNE)
    self.assertEqual(list(CP.longitudinalTuning.kiV), [0.])
    self.assertAlmostEqual(CarInterface.get_params_top(CP, TopFlags.ToyotaTSSPTune).stoppingDecelRate, 0.25)


class TestToyotaTSS2LongTune(unittest.TestCase):
  """TOP: TSS2 without ToyotaTune uses sunnypilot master's TSS2 Smooth Longitudinal ki curve"""

  def _ki(self, car, flags=0):
    CP = CarInterface.get_non_essential_params(car)
    CP.flags |= flags
    bp, v = CarController(DBC[CP.carFingerprint], CP).long_pid._k_i
    return list(bp), list(v)

  def test_tss2_uses_smooth_curve(self):
    for car in (CAR.TOYOTA_COROLLA_TSS2, CAR.TOYOTA_RAV4_TSS2):
      self.assertEqual(self._ki(car), (TSS2_SMOOTH_KI[0], TSS2_SMOOTH_KI[1]), car)

  def test_toyota_tune_keeps_its_own(self):
    self.assertEqual(self._ki(CAR.TOYOTA_PRIUS_V, ToyotaFlags.TSSP_TUNE.value)[1], [3.6, 2.4, 1.5])
