#!/usr/bin/env python3
import numpy as np
import random
import unittest
import itertools

from opendbc.car.toyota.enhanced_bsm import LEFT_SIDE, RIGHT_SIDE, create_bsm_polling_status, create_set_bsm_debug_mode
from opendbc.car.toyota.values import ToyotaSafetyFlags
from opendbc.car.structs import CarParams
from opendbc.safety import ALTERNATIVE_EXPERIENCE
from opendbc.safety.tests.libsafety import libsafety_py
import opendbc.safety.tests.common as common

TOYOTA_COMMON_TX_MSGS = [[0x2E4, 0], [0x191, 0], [0x412, 0], [0x343, 0], [0x1D2, 0]]  # LKAS + LTA + ACC & PCM cancel cmds
TOYOTA_SECOC_TX_MSGS = [[0x131, 0], [0x183, 0]] + TOYOTA_COMMON_TX_MSGS
TOYOTA_COMMON_LONG_TX_MSGS = [[0x283, 0], [0x2E6, 0], [0x2E7, 0], [0x33E, 0], [0x344, 0], [0x365, 0], [0x366, 0], [0x4CB, 0],  # DSU bus 0
                              [0x128, 1], [0x141, 1], [0x160, 1], [0x161, 1], [0x470, 1],  # DSU bus 1
                              [0x411, 0],  # PCS_HUD
                              [0x750, 0]]  # radar diagnostic address

UNSUPPORTED_DSU = ToyotaSafetyFlags.UNSUPPORTED_DSU_CAR

# an otherwise unused experience bit next to ALLOW_AEB's: the brake hold must only follow ALLOW_AEB itself
AEB_NEIGHBOUR_ALT_EXP = 1


class TestToyotaSafetyBase(common.CarSafetyTest, common.LongitudinalAccelSafetyTest):

  DBC = "toyota_nodsu_pt_generated"
  SAFETY_MODEL = CarParams.SafetyModel.toyota

  TX_MSGS = TOYOTA_COMMON_TX_MSGS + TOYOTA_COMMON_LONG_TX_MSGS
  RELAY_MALFUNCTION_ADDRS = {0: (0x2E4, 0x191, 0x412, 0x343)}
  FWD_BLACKLISTED_ADDRS = {2: [0x2E4, 0x412, 0x191, 0x343]}
  EPS_SCALE = 73
  ECU_DISABLED = True  # radar is knocked out with tester present for openpilot longitudinal

  RX_QUALITY_FLAGS = {
    "WHEEL_SPEEDS": {f"WHEEL_SPEED_{wheel}_FAULT": (0,) for wheel in ("FR", "FL", "RR", "RL")},
    "STEER_TORQUE_SENSOR": {"STEER_ANGLE_INITIALIZING": (0,)},
  }

  def _torque_meas_msg(self, torque: int, driver_torque: int | None = None):
    values = {"STEER_TORQUE_EPS": (torque / self.EPS_SCALE) * 100.}
    if driver_torque is not None:
      values["STEER_TORQUE_DRIVER"] = driver_torque
    return self.packer.make_can_msg_safety("STEER_TORQUE_SENSOR", 0, values)

  # Both torque and angle safety modes test with each other's steering commands
  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"STEER_TORQUE_CMD": torque, "STEER_REQUEST": steer_req}
    return self.packer.make_can_msg_safety("STEERING_LKA", 0, values)

  def _angle_meas_msg(self, angle: float, steer_angle_initializing: bool = False):
    # This creates a steering torque angle message. Not set on all platforms,
    # relative to init angle on some older TSS2 platforms. Only to be used with LTA
    values = {"STEER_ANGLE": angle, "STEER_ANGLE_INITIALIZING": int(steer_angle_initializing)}
    return self.packer.make_can_msg_safety("STEER_TORQUE_SENSOR", 0, values)

  def _angle_cmd_msg(self, angle: float, enabled: bool):
    return self._lta_msg(int(enabled), int(enabled), angle, torque_wind_down=100 if enabled else 0)

  def _lta_msg(self, req, req2, angle_cmd, torque_wind_down=100):
    values = {"STEER_REQUEST": req, "STEER_REQUEST_2": req2, "STEER_ANGLE_CMD": angle_cmd, "TORQUE_WIND_DOWN": torque_wind_down}
    return self.packer.make_can_msg_safety("STEERING_LTA", 0, values)

  def _accel_msg_343(self, accel, cancel_req=0):
    values = {"ACCEL_CMD": accel, "CANCEL_REQ": cancel_req}
    return self.packer.make_can_msg_safety("ACC_CONTROL", 0, values)

  def _accel_msg(self, accel, cancel_req=0):
    return self._accel_msg_343(accel, cancel_req)

  def _speed_msg(self, speed):
    values = {("WHEEL_SPEED_%s" % n): speed * 3.6 for n in ["FR", "FL", "RR", "RL"]}
    return self.packer.make_can_msg_safety("WHEEL_SPEEDS", 0, values)

  def _user_brake_msg(self, brake):
    values = {"BRAKE_PRESSED": brake}
    return self.packer.make_can_msg_safety("BRAKE_MODULE", 0, values)

  def _user_gas_msg(self, gas):
    cruise_active = self.safety.get_controls_allowed()
    values = {"GAS_RELEASED": not gas, "CRUISE_ACTIVE": cruise_active}
    return self.packer.make_can_msg_safety("PCM_CRUISE", 0, values)

  def _pcm_status_msg(self, enable):
    values = {"CRUISE_ACTIVE": enable}
    return self.packer.make_can_msg_safety("PCM_CRUISE", 0, values)

  def _acc_state_msg(self, enabled):
    is_unsupported_dsu = isinstance(self, (TestToyotaUnsupportedDSUCarSafety, TestToyotaAltBrakeUnsupportedDSUCarSafety))

    if is_unsupported_dsu:
      values = {"MAIN_ON": enabled}
      return self.packer.make_can_msg_safety("DSU_CRUISE", 0, values)
    else:
      values = {"MAIN_ON": enabled}
      return self.packer.make_can_msg_safety("PCM_CRUISE_2", 0, values)

  def test_diagnostics(self):
    for should_tx, msg in ((False, b"\x6D\x02\x3E\x00\x00\x00\x00\x00"),  # fwdCamera tester present
                           (False, b"\x0F\x03\xAA\xAA\x00\x00\x00\x00"),  # non-tester present
                           (True, b"\x0F\x02\x3E\x00\x00\x00\x00\x00")):
      tester_present = libsafety_py.make_CANPacket(0x750, 0, msg)
      self.assertEqual(should_tx and self.ECU_DISABLED and self.LONGITUDINAL, self._tx(tester_present))

  def _diagnostic_tx(self, dat):
    return self._tx(libsafety_py.make_CANPacket(0x750, 0, dat))

  def test_enhanced_bsm_diagnostics(self):
    """TOP: the blind spot sensors' diagnostics only with Fix Toyota BSM Signal on, with stock longitudinal too, not on SecOC"""
    valid = (
      b"\x41\x02\x10\x60\x00\x00\x00\x00",  # enable left
      b"\x41\x02\x10\x01\x00\x00\x00\x00",  # disable left
      b"\x41\x02\x21\x69\x00\x00\x00\x00",  # poll left
      b"\x42\x02\x10\x60\x00\x00\x00\x00",  # enable right
      b"\x42\x02\x10\x01\x00\x00\x00\x00",  # disable right
      b"\x42\x02\x21\x69\x00\x00\x00\x00",  # poll right
    )
    invalid = (
      b"\x41\x02\x10\x61\x00\x00\x00\x00",  # another session
      b"\x43\x02\x10\x60\x00\x00\x00\x00",  # another sub-address
      b"\x41\x02\x10\x60\x01\x00\x00\x00",  # non-zero trailing bytes
      b"\x41\x21\x00\x10\x00\x00\x00\x00",  # what TOP had for disable until 2026-12
    )
    # exactly what carcontroller sends
    sent = [msg for side in (LEFT_SIDE, RIGHT_SIDE) for msg in
            (create_set_bsm_debug_mode(side, True), create_set_bsm_debug_mode(side, False), create_bsm_polling_status(side))]
    self.assertEqual([(0x750, dat, 0) for dat in valid], [tuple(msg) for msg in sent])

    secoc = bool(self.SAFETY_PARAM & ToyotaSafetyFlags.SECOC)
    stock_longitudinal = bool(self.SAFETY_PARAM & ToyotaSafetyFlags.STOCK_LONGITUDINAL)
    tester_present = b"\x0F\x02\x3E\x00\x00\x00\x00\x00"

    for enabled in (False, True):
      self.safety.set_safety_hooks(CarParams.SafetyModel.toyota, self.SAFETY_PARAM | (ToyotaSafetyFlags.ENHANCED_BSM if enabled else 0))
      self.safety.init_tests()
      for dat in valid:
        self.assertEqual(enabled and not secoc, self._diagnostic_tx(dat), f"{enabled=} {dat.hex()}")
      for dat in invalid:
        self.assertFalse(self._diagnostic_tx(dat), f"{enabled=} {dat.hex()}")
      self.assertEqual(not stock_longitudinal, self._diagnostic_tx(tester_present), f"{enabled=}")

  def test_door_lock_diagnostics(self):
    """TOP: automatic door locking and unlocking, the same with Fix Toyota BSM Signal on"""
    stock_longitudinal = bool(self.SAFETY_PARAM & ToyotaSafetyFlags.STOCK_LONGITUDINAL)
    for param in (0, ToyotaSafetyFlags.ENHANCED_BSM):
      self.safety.set_safety_hooks(CarParams.SafetyModel.toyota, self.SAFETY_PARAM | param)
      self.safety.init_tests()
      for should_tx, dat in ((True, b"\x40\x05\x30\x11\x00\x40\x00\x00"),    # unlock
                             (True, b"\x40\x05\x30\x11\x00\x80\x00\x00"),    # lock
                             (False, b"\x40\x05\x30\x11\x00\x20\x00\x00"),   # neither
                             (False, b"\x40\x05\x30\x11\x00\x40\x00\x01")):  # non-zero trailing byte
        self.assertEqual(should_tx and not stock_longitudinal, self._diagnostic_tx(dat), dat.hex())

  def test_aeb_auto_brake_hold(self):
    """Test automatic brake hold functionality"""
    # Enable AEB alternative experience
    self.safety.set_alternative_experience(ALTERNATIVE_EXPERIENCE.ALLOW_AEB)

    # Set vehicle conditions for brake hold to activate
    self._rx(self._speed_msg(0))          # Vehicle stationary (vehicle_moving = False)
    self._rx(self._user_gas_msg(False))   # No gas pressed (gas_pressed = False)

    # Set ACC main switch status based on DSU support
    is_unsupported_dsu = isinstance(self, (TestToyotaUnsupportedDSUCarSafety, TestToyotaAltBrakeUnsupportedDSUCarSafety))

    if is_unsupported_dsu:
      # For unsupported DSU cars, use DSU_CRUISE message (0x365)
      dsu_msg = self._acc_state_msg(True)  # This will use DSU_CRUISE for unsupported DSU cars
      self._rx(dsu_msg)
    else:
      # For regular cars, use PCM_CRUISE_2 message (0x1D3)
      acc_msg_data = b"\x00\x80\x00\x00\x00\x00\x00\x00"  # bit 15 = 1 for MAIN_ON (byte[1] bit 7)
      acc_msg = libsafety_py.make_CANPacket(0x1D3, 0, acc_msg_data)
      self._rx(acc_msg)

    # Test AEB message (0x344)
    aeb_msg = libsafety_py.make_CANPacket(0x344, 0, b"\x01\x02\x03\x04\x05\x06\x07\x08")

    is_stock_longitudinal = isinstance(self, TestToyotaStockLongitudinalBase)

    if is_stock_longitudinal:
      self.assertFalse(self._tx(aeb_msg), "AEB message should be blocked in stock longitudinal mode")
    else:
      self.assertTrue(self._tx(aeb_msg), "AEB message should be allowed when brake hold conditions are met")

      # Test that AEB is blocked when vehicle is moving
      self._rx(self._speed_msg(10))  # Vehicle moving
      self.assertFalse(self._tx(aeb_msg), "AEB message should be blocked when vehicle is moving")

      # Test that AEB is blocked when gas is pressed
      self._rx(self._speed_msg(0))     # Vehicle stationary again
      self._rx(self._user_gas_msg(True))  # Gas pressed
      self.assertFalse(self._tx(aeb_msg), "AEB message should be blocked when gas is pressed")

      # Test that AEB is blocked when ACC main is off
      self._rx(self._user_gas_msg(False))  # No gas pressed
      if is_unsupported_dsu:
        # Turn off DSU cruise for unsupported DSU cars
        dsu_off_msg = self._acc_state_msg(False)
        self._rx(dsu_off_msg)
      else:
        # Turn off regular cruise for normal cars
        acc_off_msg = libsafety_py.make_CANPacket(0x1D3, 0, b"\x00\x00\x00\x00\x00\x00\x00\x00")  # bit 15 = 0
        self._rx(acc_off_msg)
      self.assertFalse(self._tx(aeb_msg), "AEB message should be blocked when ACC main is off")

      # TOP: also with the brake pedal pressed (the hold takes over from it), not on lagging RX checks
      self._rx(self._acc_state_msg(True))
      self.assertTrue(self._tx(aeb_msg))
      self._rx(self._user_brake_msg(True))
      self.assertTrue(self._tx(aeb_msg), "AEB message should be allowed when the brake is pressed")
      self._rx(self._user_brake_msg(False))
      self.assertTrue(self._tx(aeb_msg))
      self.safety.set_rx_checks_received(0, 2_000_000)
      self.safety.safety_tick()
      self.assertFalse(self._tx(aeb_msg), "AEB message should be blocked on lagging RX checks")
      self.safety.set_rx_checks_received(-1, 0)
      self.safety.safety_tick()
      self.assertTrue(self._tx(aeb_msg))

      # Without ALLOW_AEB (also with only some other bit set) the brake hold rule doesn't apply
      self._rx(self._speed_msg(10))
      self._rx(self._user_gas_msg(True))
      for alt_exp in (ALTERNATIVE_EXPERIENCE.DEFAULT, AEB_NEIGHBOUR_ALT_EXP):
        self.safety.set_alternative_experience(alt_exp)
        self.assertTrue(self._tx(aeb_msg), f"AEB message should not be brake hold gated with {alt_exp=}")

  def _brakehold_ready(self):
    self.safety.set_alternative_experience(ALTERNATIVE_EXPERIENCE.ALLOW_AEB)
    self.safety.set_rx_checks_received(-1, 0)
    self.safety.safety_tick()
    self._rx(self._speed_msg(0))
    self._rx(self._user_gas_msg(False))
    self._rx(self._user_brake_msg(False))
    self._rx(self._acc_state_msg(True))
    if not self.safety.get_acc_main_on():  # the SecOC DBC's PCM_CRUISE_2 differs, MAIN_ON is bit 15 as in test_aeb_auto_brake_hold
      self._rx(libsafety_py.make_CANPacket(0x1D3, 0, b"\x00\x80\x00\x00\x00\x00\x00\x00"))
    self.assertTrue(self.safety.get_acc_main_on())

  def test_aeb_auto_brake_hold_decel(self):
    # TOP: openpilot's AEB message whatever it asks for (PRE_COLLISION_2.DSS1GDRV) while the hold allows it: when not
    # holding it's the camera's own, which can ask harder than the hold's -2 m/s^2 (the PCS just after an emergency stop),
    # and the camera's is blocked then: a limit (12-12) left the car with none. Not while moving, as before
    if [0x344, 0] not in self.TX_MSGS:  # stock longitudinal, SecOC
      return
    for raw in (-20, -21, -50, -80, -512, 0, 10, 511):
      # DSS1GDRV: 10 bit signed, 0.1 m/s^2, big endian from bit 7 (all of byte 0, the top two bits of byte 1); PBRTRGR set
      raw10 = raw & 0x3FF
      msg = libsafety_py.make_CANPacket(0x344, 0, bytes([raw10 >> 2, (raw10 & 0x3) << 6, 0, 0, 0x80, 0, 0, 0]))
      self._brakehold_ready()
      self.assertTrue(self._tx(msg), f"{raw=}")
      self.assertEqual(-1, self.safety.safety_fwd_hook(2, 0x344), f"{raw=}")
      self._rx(self._speed_msg(10))
      self.assertFalse(self._tx(msg), f"{raw=} moving")

  def test_aeb_auto_brake_hold_camera_copy(self):
    # TOP: as driven, not holding: carcontroller's create_brakehold_command with the camera's PRE_COLLISION_2 values, here
    # a PCS still braking at -8 m/s^2 just after stopping, goes to the car in place of the camera's own
    if [0x344, 0] not in self.TX_MSGS:
      return
    self._brakehold_ready()
    pcs = self.packer.make_can_msg_safety("PRE_COLLISION_2", 0, {"DSS1GDRV": -8.0, "PCSALM": 1, "PBATRGR": 1, "PREFILL": 1})
    self.assertTrue(self._tx(pcs))
    self.assertEqual(-1, self.safety.safety_fwd_hook(2, 0x344))

  def test_aeb_auto_brake_hold_fwd_inputs(self):
    # TOP: the camera's AEB message goes through while an RX check lags; held back with the brake pressed as without
    for brake, rx_valid in itertools.product((False, True), (True, False)):
      self._brakehold_ready()
      self._rx(self._user_brake_msg(brake))
      self.safety.set_rx_checks_received(-1 if rx_valid else 0, 0 if rx_valid else 2_000_000)
      self.safety.safety_tick()
      hold = rx_valid
      self.assertEqual(-1 if hold else self.FWD_BUS_LOOKUP.get(2, -1), self.safety.safety_fwd_hook(2, 0x344), f"{brake=} {rx_valid=}")

  def test_aeb_auto_brake_hold_from_the_brake_pedal(self):
    # TOP: as driven: stopped on the brake pedal, 1 s later the hold (carcontroller's create_brakehold_command: DSS1GDRV
    # -2 m/s^2, PBRTRGR) takes over with the foot still on it, and goes on after it's lifted; the gas pedal ends it. With
    # the brake pedal blocking it (12-12), the camera's message went through until the pedal was up: TSS2 hybrids no
    # longer held
    if [0x344, 0] not in self.TX_MSGS:  # stock longitudinal, SecOC
      return
    self._brakehold_ready()
    hold = self.packer.make_can_msg_safety("PRE_COLLISION_2", 0, {"DSS1GDRV": -2.0, "PBRTRGR": 1})
    for brake in (True, True, False, False):
      self._rx(self._user_brake_msg(brake))
      self.assertTrue(self._tx(hold), f"{brake=}")
      self.assertEqual(-1, self.safety.safety_fwd_hook(2, 0x344), f"{brake=}")
    self._rx(self._user_gas_msg(True))
    self.assertFalse(self._tx(hold))
    self.assertEqual(self.FWD_BUS_LOOKUP.get(2, -1), self.safety.safety_fwd_hook(2, 0x344))

  def test_acc_main_one_source(self):
    # TOP: the ACC main switch comes from PCM_CRUISE_2, or DSU_CRUISE on unsupported-DSU cars, never from the other one:
    # only the messages in the car's RX checks reach toyota_rx_hook (safety.h rx_hook_copy)
    unsupported_dsu = isinstance(self, (TestToyotaUnsupportedDSUCarSafety, TestToyotaAltBrakeUnsupportedDSUCarSafety))
    other = "PCM_CRUISE_2" if unsupported_dsu else "DSU_CRUISE"
    for main_on in (True, False, True):
      self._rx(self._acc_state_msg(main_on))
      self.assertEqual(main_on, self.safety.get_acc_main_on())
      self._rx(self.packer.make_can_msg_safety(other, 0, {"MAIN_ON": not main_on}))
      self.assertEqual(main_on, self.safety.get_acc_main_on(), other)

  def test_acc_main_unsupported_dsu_flag_needs_lka(self):
    # TOP: the unsupported-DSU flag picks DSU_CRUISE only where the RX checks have it, LKA without SecOC: elsewhere it's
    # PCM_CRUISE_2's, as DSU_CRUISE doesn't reach the hook
    for flags in (ToyotaSafetyFlags.LTA, ToyotaSafetyFlags.SECOC):
      self.safety.set_safety_hooks(CarParams.SafetyModel.toyota, self.EPS_SCALE | flags | UNSUPPORTED_DSU)
      for main_on in (True, False):
        self._rx(self.packer.make_can_msg_safety("PCM_CRUISE_2", 0, {"MAIN_ON": main_on}))
        self.assertEqual(main_on, self.safety.get_acc_main_on(), flags)
        self._rx(self.packer.make_can_msg_safety("DSU_CRUISE", 0, {"MAIN_ON": not main_on}))
        self.assertEqual(main_on, self.safety.get_acc_main_on(), flags)

  def test_aeb_auto_brake_hold_fwd(self):
    """The camera's AEB message (0x344) is held back from the car only while the brake hold conditions are met"""
    alt_exps = (ALTERNATIVE_EXPERIENCE.ALLOW_AEB, ALTERNATIVE_EXPERIENCE.DEFAULT, AEB_NEIGHBOUR_ALT_EXP)
    for alt_exp, moving, gas_pressed, main_on in itertools.product(alt_exps, (True, False), (True, False), (True, False)):
      self.safety.set_alternative_experience(alt_exp)
      self._rx(self._speed_msg(10 if moving else 0))
      self._rx(self._user_gas_msg(gas_pressed))
      self._rx(self._acc_state_msg(main_on))
      hold = alt_exp == ALTERNATIVE_EXPERIENCE.ALLOW_AEB and not moving and not gas_pressed and main_on

      for bus in (0, 2):
        for addr in (0x344, 0x345):
          fwd_bus = self.FWD_BUS_LOOKUP.get(bus, -1)
          if addr in self.FWD_BLACKLISTED_ADDRS.get(bus, []) or (hold and bus == 2 and addr == 0x344):
            fwd_bus = -1
          self.assertEqual(fwd_bus, self.safety.safety_fwd_hook(bus, addr),
                           f"{addr=:#x} {bus=} {alt_exp=} {moving=} {gas_pressed=} {main_on=}")

  def test_block_aeb(self):
    for controls_allowed in (True, False):
      for bad in (True, False):
        for _ in range(10):
          self.safety.set_controls_allowed(controls_allowed)
          dat = [random.randint(1, 255) for _ in range(7)]
          if not bad:
            dat = [0]*6 + dat[-1:]
          msg = libsafety_py.make_CANPacket(0x283, 0, bytes(dat))
          self.assertEqual(not bad and self.LONGITUDINAL, self._tx(msg))

  # Only allow LTA msgs with no actuation
  def test_lta_steer_cmd(self):
    for engaged, req, req2, torque_wind_down, angle in itertools.product([True, False],
                                                                  [0, 1], [0, 1],
                                                                  [0, 50, 100],
                                                                  np.linspace(-20, 20, 5)):
      self.safety.set_controls_allowed(engaged)

      should_tx = not req and not req2 and angle == 0 and torque_wind_down == 0
      self.assertEqual(should_tx, self._tx(self._lta_msg(req, req2, angle, torque_wind_down)),
                       f"{req=} {req2=} {angle=} {torque_wind_down=}")

  def test_vehicle_moving_any_wheel(self):
    # one wheel turning either way is moving, even when the wheel speeds sum to zero
    for wheel_speeds in ({"FL": 0.01}, {"RR": -0.01}, {"FR": 0.01, "RL": -0.01}):
      self._rx(self._speed_msg(0))
      self.assertFalse(self.safety.get_vehicle_moving())
      values = {f"WHEEL_SPEED_{wheel}": wheel_speeds.get(wheel, 0) for wheel in ("FR", "FL", "RR", "RL")}
      self.assertTrue(self._rx(self.packer.make_can_msg_safety("WHEEL_SPEEDS", 0, values)))
      self.assertTrue(self.safety.get_vehicle_moving(), wheel_speeds)

  def test_vehicle_speed_measurements(self):
    # OVERRIDDEN: 72.22_ is the max speed in m/s
    self._common_measurement_test(self._speed_msg, 0, 259 / 3.6, 1,
                                  self.safety.get_vehicle_speed_min, self.safety.get_vehicle_speed_max)


class TestToyotaSafetyTorque(TestToyotaSafetyBase, common.MotorTorqueSteeringSafetyTest, common.SteerRequestCutSafetyTest):

  MAX_RATE_UP = 15
  MAX_RATE_DOWN = 25
  MAX_TORQUE_LOOKUP = [0], [1500]
  MAX_RT_DELTA = 450
  MAX_TORQUE_ERROR = 350
  TORQUE_MEAS_TOLERANCE = 1  # toyota safety adds one to be conservative for rounding

  # Safety around steering req bit
  MIN_VALID_STEERING_FRAMES = 17
  MAX_INVALID_STEERING_FRAMES = 1

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE

  def test_steer_angle_initializing_ignored(self):
    # TSS-P cars don't set STEER_ANGLE_INITIALIZING, so torque control doesn't check it
    for steer_angle_initializing in (True, False):
      self.assertTrue(self._rx(self._angle_meas_msg(0, steer_angle_initializing)))


class TestToyotaSafetyAngle(TestToyotaSafetyBase, common.AngleSteeringSafetyTest):

  # Angle control limits
  STEER_ANGLE_MAX = 94.9461  # deg
  DEG_TO_CAN = 17.452007  # 1 / 0.0573 deg to can

  ANGLE_RATE_BP = [5., 25., 25.]
  ANGLE_RATE_UP = [0.3, 0.15, 0.15]  # windup limit
  ANGLE_RATE_DOWN = [0.36, 0.26, 0.26]  # unwind limit

  MAX_MEAS_TORQUE = 1500  # max allowed measured EPS torque before wind down
  MAX_LTA_DRIVER_TORQUE = 150  # max allowed driver torque before wind down

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE | ToyotaSafetyFlags.LTA

  # Only allow LKA msgs with no actuation
  def test_lka_steer_cmd(self):
    for engaged, steer_req, torque in itertools.product([True, False],
                                                        [0, 1],
                                                        np.linspace(-1500, 1500, 7)):
      self.safety.set_controls_allowed(engaged)
      torque = int(torque)
      self.safety.set_rt_torque_last(torque)
      self.safety.set_torque_meas(torque, torque)
      self.safety.set_desired_torque_last(torque)

      should_tx = not steer_req and torque == 0
      self.assertEqual(should_tx, self._tx(self._torque_cmd_msg(torque, steer_req)))

  def test_lta_steer_cmd(self):
    """
    Tests the LTA steering command message
    controls_allowed:
    * STEER_REQUEST and STEER_REQUEST_2 do not mismatch
    * TORQUE_WIND_DOWN is only set to 0 or 100 when STEER_REQUEST and STEER_REQUEST_2 are both 1
    * Full torque messages are blocked if either EPS torque or driver torque is above the threshold

    not controls_allowed:
    * STEER_REQUEST, STEER_REQUEST_2, and TORQUE_WIND_DOWN are all 0
    """
    for controls_allowed in (True, False):
      for angle in np.arange(-90, 90, 1):
        self.safety.set_controls_allowed(controls_allowed)
        self._reset_angle_measurement(angle)
        self._set_prev_desired_angle(angle)

        self.assertTrue(self._tx(self._lta_msg(0, 0, angle, 0)))
        if controls_allowed:
          # Test the two steer request bits and TORQUE_WIND_DOWN torque wind down signal
          for req, req2, torque_wind_down in itertools.product([0, 1], [0, 1], [0, 50, 100]):
            mismatch = not (req or req2) and torque_wind_down != 0
            should_tx = req == req2 and (torque_wind_down in (0, 100)) and not mismatch
            self.assertEqual(should_tx, self._tx(self._lta_msg(req, req2, angle, torque_wind_down)))

        else:
          # Controls not allowed
          for req, req2, torque_wind_down in itertools.product([0, 1], [0, 1], [0, 50, 100]):
            should_tx = not (req or req2) and torque_wind_down == 0
            self.assertEqual(should_tx, self._tx(self._lta_msg(req, req2, angle, torque_wind_down)))

    # Test max EPS torque and driver override thresholds (independent of angle, test a few representative angles)
    for angle in (-89, 0, 89):
      self.safety.set_controls_allowed(True)
      self._reset_angle_measurement(angle)
      self._set_prev_desired_angle(angle)

      cases = itertools.product(
        (0, self.MAX_MEAS_TORQUE - 1, self.MAX_MEAS_TORQUE, self.MAX_MEAS_TORQUE + 1, self.MAX_MEAS_TORQUE * 2),
        (0, self.MAX_LTA_DRIVER_TORQUE - 1, self.MAX_LTA_DRIVER_TORQUE, self.MAX_LTA_DRIVER_TORQUE + 1, self.MAX_LTA_DRIVER_TORQUE * 2)
      )

      for eps_torque, driver_torque in cases:
        for sign in (-1, 1):
          for _ in range(6):
            self._rx(self._torque_meas_msg(sign * eps_torque, sign * driver_torque))

          # Toyota adds 1 to EPS torque since it is rounded after EPS factor
          should_tx = (eps_torque - 1) <= self.MAX_MEAS_TORQUE and driver_torque <= self.MAX_LTA_DRIVER_TORQUE
          self.assertEqual(should_tx, self._tx(self._lta_msg(1, 1, angle, 100)))
          self.assertTrue(self._tx(self._lta_msg(1, 1, angle, 0)))  # should tx if we wind down torque

      # only the smaller of |min| and |max| over the window is checked
      self._rx(self._torque_meas_msg(0, 0))
      self.assertTrue(self._tx(self._lta_msg(1, 1, angle, 100)))

  def test_angle_measurements(self):
    """
    * Tests angle meas quality flag dictates whether angle measurement is parsed, and if rx is valid
    * Tests rx hook correctly tracks the angle measurement min/max, since it is to be compared to LTA cmd when inactive
    """
    for steer_angle_initializing in (True, False):
      for angle in np.arange(0, self.STEER_ANGLE_MAX * 2, 1):
        # If init flag is set, do not rx or parse any angle measurements
        for a in (angle, -angle, 0, 0, 0, 0):
          self.assertEqual(not steer_angle_initializing,
                           self._rx(self._angle_meas_msg(a, steer_angle_initializing)))

        final_angle = 0 if steer_angle_initializing else round(angle * self.DEG_TO_CAN)
        self.assertEqual(self.safety.get_angle_meas_min(), -final_angle)
        self.assertEqual(self.safety.get_angle_meas_max(), final_angle)

        self._rx(self._angle_meas_msg(0))
        self.assertEqual(self.safety.get_angle_meas_min(), -final_angle)
        self.assertEqual(self.safety.get_angle_meas_max(), 0)

        self._rx(self._angle_meas_msg(0))
        self.assertEqual(self.safety.get_angle_meas_min(), 0)
        self.assertEqual(self.safety.get_angle_meas_max(), 0)


class TestToyotaAltBrakeSafety(TestToyotaSafetyTorque):

  DBC = "toyota_new_mc_pt_generated"

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE | ToyotaSafetyFlags.ALT_BRAKE

  def test_lta_steer_cmd(self):
    self.skipTest("new_mc DBC has no STEERING_LTA")


class TestToyotaStockLongitudinalBase(TestToyotaSafetyBase):

  TX_MSGS = TOYOTA_COMMON_TX_MSGS
  # Base addresses minus ACC_CONTROL (0x343)
  RELAY_MALFUNCTION_ADDRS = {0: (0x2E4, 0x191, 0x412)}
  FWD_BLACKLISTED_ADDRS = {2: [0x2E4, 0x412, 0x191]}

  LONGITUDINAL = False

  def test_acc_cancel(self):
    """
      Regardless of controls allowed, never allow ACC_CONTROL if cancel bit isn't set
    """
    for controls_allowed in [True, False]:
      self.safety.set_controls_allowed(controls_allowed)
      for accel in np.arange(self.MIN_ACCEL - 1, self.MAX_ACCEL + 1, 0.1):
        self.assertFalse(self._tx(self._accel_msg_343(accel)))
        should_tx = np.isclose(accel, self.INACTIVE_ACCEL, atol=0.0001)
        self.assertEqual(should_tx, self._tx(self._accel_msg_343(accel, cancel_req=1)))


class TestToyotaStockLongitudinalTorque(TestToyotaStockLongitudinalBase, TestToyotaSafetyTorque):

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE | ToyotaSafetyFlags.STOCK_LONGITUDINAL


class TestToyotaStockLongitudinalAngle(TestToyotaStockLongitudinalBase, TestToyotaSafetyAngle):

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE | ToyotaSafetyFlags.STOCK_LONGITUDINAL | ToyotaSafetyFlags.LTA


class TestToyotaSecOcSafetyBase(TestToyotaSafetyBase):

  DBC = "toyota_secoc_pt_generated"

  TX_MSGS = TOYOTA_SECOC_TX_MSGS
  RELAY_MALFUNCTION_ADDRS = {0: (0x2E4, 0x191, 0x412, 0x131)}
  FWD_BLACKLISTED_ADDRS = {2: [0x2E4, 0x191, 0x412, 0x131]}
  ECU_DISABLED = False

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE | ToyotaSafetyFlags.SECOC

  def test_angle_meas_initializing(self):
    # SecOC doesn't check the STEER_TORQUE_SENSOR quality flag, so the rx hook drops initializing angles itself
    self.assertTrue(self._rx(self._angle_meas_msg(10, steer_angle_initializing=True)))
    self.assertEqual(0, self.safety.get_angle_meas_max())

  # This platform also has alternate brake and PCM messages, but same naming in the DBC, so same packers work

  def _user_gas_msg(self, gas):
    values = {"GAS_PEDAL_USER": gas}
    return self.packer.make_can_msg_safety("GAS_PEDAL", 0, values)

  # This platform sends both STEERING_LTA (same as other Toyota) and STEERING_LTA_2 (SecOC signed)
  # STEERING_LTA is checked for no-actuation by the base class, STEERING_LTA_2 is checked for no-actuation below

  def _lta_2_msg(self, req, req2, angle_cmd):
    values = {"STEER_REQUEST": req, "STEER_REQUEST_2": req2, "STEER_ANGLE_CMD": angle_cmd}
    return self.packer.make_can_msg_safety("STEERING_LTA_2", 0, values)

  def test_lta_2_steer_cmd(self):
    for engaged, req, req2, angle in itertools.product([True, False], [0, 1], [0, 1], np.linspace(-20, 20, 5)):
      self.safety.set_controls_allowed(engaged)

      should_tx = not req and not req2 and angle == 0
      self.assertEqual(should_tx, self._tx(self._lta_2_msg(req, req2, angle)), f"{req=} {req2=} {angle=}")

  def _accel_msg_183(self, accel):
    values = {"ACCEL_CMD": accel}
    return self.packer.make_can_msg_safety("ACC_CONTROL_2", 0, values)

  def _accel_msg(self, accel):
    return self._accel_msg_183(accel)


class TestToyotaSecOcSafetyStockLongitudinal(TestToyotaSecOcSafetyBase, TestToyotaStockLongitudinalBase):

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE | ToyotaSafetyFlags.STOCK_LONGITUDINAL | ToyotaSafetyFlags.SECOC


class TestToyotaSecOcSafety(TestToyotaSecOcSafetyBase):

  RELAY_MALFUNCTION_ADDRS = {0: (0x2E4, 0x191, 0x412, 0x131, 0x343, 0x183)}
  FWD_BLACKLISTED_ADDRS = {2: [0x2E4, 0x191, 0x412, 0x131, 0x343, 0x183]}

  @unittest.skip("test not applicable for cars without a DSU")
  def test_block_aeb(self):
    pass

  @unittest.skip("test not applicable for cars without a DSU")
  def test_aeb_auto_brake_hold(self):
    pass

  def test_diagnostics(self):
    for should_tx, msg in ((False, b"\x6D\x02\x3E\x00\x00\x00\x00\x00"),  # fwdCamera tester present - blocked
                           (False, b"\x0F\x03\xAA\xAA\x00\x00\x00\x00"),  # non-tester present - blocked
                           (True, b"\x0F\x02\x3E\x00\x00\x00\x00\x00")):  # radar tester present - ALLOWED
      tester_present = libsafety_py.make_CANPacket(0x750, 0, msg)
      self.assertEqual(should_tx, self._tx(tester_present))

  def test_343_actuation_blocked(self):
    """
    For SecOC cars, longitudinal acceleration must be sent in ACC_CONTROL_2, but all other ACC
    data remains in ACC_CONTROL. Verify no actuation is sent via ACC_CONTROL.
    """
    for controls_allowed in [True, False]:
      self.safety.set_controls_allowed(controls_allowed)
      for accel in np.arange(self.MIN_ACCEL - 1, self.MAX_ACCEL + 1, 0.1):
        should_tx = np.isclose(accel, self.INACTIVE_ACCEL, atol=0.0001)
        self.assertEqual(should_tx, self._tx(self._accel_msg_343(accel)))
        self.assertEqual(should_tx, self._tx(self._accel_msg_343(accel, cancel_req=1)))


class TestToyotaUnsupportedDSUCarSafety(TestToyotaSafetyTorque):
  """Test class for Toyota cars with unsupported DSU configuration"""

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE | UNSUPPORTED_DSU

  def _acc_state_msg(self, enabled):
    # Override for unsupported DSU cars - always use DSU_CRUISE
    values = {"MAIN_ON": enabled}
    return self.packer.make_can_msg_safety("DSU_CRUISE", 0, values)


class TestToyotaAltBrakeUnsupportedDSUCarSafety(TestToyotaAltBrakeSafety):
  """Test class for Toyota cars with both alternate brake and unsupported DSU configuration"""

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE | ToyotaSafetyFlags.ALT_BRAKE | UNSUPPORTED_DSU

  def _acc_state_msg(self, enabled):
    # Override for unsupported DSU cars - always use DSU_CRUISE
    values = {"MAIN_ON": enabled}
    return self.packer.make_can_msg_safety("DSU_CRUISE", 0, values)


class TestToyotaSDSUSafety(TestToyotaSafetyTorque):
  """Test class for Toyota cars with SDSU (Smart DSU) configuration"""

  # SDSU uses different relay configuration for ACC message (0x343)
  RELAY_MALFUNCTION_ADDRS = {0: (0x2E4, 0x191, 0x412)}  # Exclude 0x343 for SDSU
  FWD_BLACKLISTED_ADDRS = {2: [0x2E4, 0x412, 0x191]}  # Exclude 0x343 for SDSU

  @property
  def SAFETY_PARAM(self):
    return self.EPS_SCALE | ToyotaSafetyFlags.SDSU


if __name__ == "__main__":
  unittest.main()
