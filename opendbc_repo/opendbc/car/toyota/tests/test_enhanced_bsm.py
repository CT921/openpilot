"""TOP: Fix Toyota BSM Signal, blind spot status from the sensors' diagnostics (enhanced_bsm.py)"""
import unittest
from types import SimpleNamespace

from opendbc.can import CANPacker
from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car.structs import CarControl, TopFlags
from opendbc.car.toyota.carstate import CarState
from opendbc.car.toyota.enhanced_bsm import BLINDSPOT_HOLD_FRAMES, BSM_DEBUG_ENABLE_SPEED, E_BSM_RATE, LEFT_SIDE, \
                                            MIN_BSM_DEBUG_SPEED, POLL_RESPONSE_SID, RIGHT_SIDE, EnhancedBsmCarController, \
                                            create_bsm_polling_status, create_set_bsm_debug_mode
from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.values import CAR, DBC, ToyotaFlags, ToyotaSafetyFlags

DETECTED = 48  # a zone code
CLEAR, NOISE = 0, 30


def params(car=CAR.TOYOTA_PRIUS_V, top_params=TopFlags.ToyotaBSM):
  return CarInterface.get_params(car, gen_empty_fingerprint(), [], False, False, top_params, False)


class Car:
  """CarState, with the sensors' replies at the rate they are polled"""
  def __init__(self, CP):
    self.CS, self.parsers = CarState(CP), CarState.get_can_parsers(CP)
    self.packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])
    self.frame = 0

  def reply(self, side, d1=0, d2=0, sid=POLL_RESPONSE_SID):
    return self.packer.make_can_msg("DEBUG", 0, {"BLINDSPOTSIDE": side, "SERVICE_ID": sid, "BLINDSPOTD1": d1, "BLINDSPOTD2": d2})

  def step(self, *msgs):
    self.frame += 1
    for parser in self.parsers.values():
      parser.update([(int(self.frame * 1e7), list(msgs))])
    out = self.CS.update(self.parsers)
    return out.leftBlindspot, out.rightBlindspot

  def run(self, secs, left=CLEAR, right=CLEAR, **kwargs):
    """(left, right) at every frame; left, right: zone code, or a function of the reply's number, None for no reply"""
    seen = []
    for k in range(int(secs * 100)):
      msgs = []
      for side, zone, phase in ((LEFT_SIDE, left, E_BSM_RATE // 4), (RIGHT_SIDE, right, 3 * E_BSM_RATE // 4)):
        if k % E_BSM_RATE == phase:
          code = zone(k // E_BSM_RATE) if callable(zone) else zone
          if code is not None:
            msgs.append(self.reply(side, code, **kwargs))
      seen.append(self.step(*msgs))
    return seen


class TestEnhancedBsmParams(unittest.TestCase):
  def test_flags(self):
    for car in CAR:
      with self.subTest(car=car):
        CP = params(car)
        available = not CP.flags & ToyotaFlags.SECOC
        self.assertEqual(available, bool(CP.flags & ToyotaFlags.BSM))
        self.assertEqual(available, bool(CP.safetyConfigs[0].safetyParam & ToyotaSafetyFlags.ENHANCED_BSM))
        CarState.get_can_parsers(CP)  # every DBC has the replies

        off = params(car, top_params=0)
        self.assertFalse(off.flags & ToyotaFlags.BSM)
        self.assertFalse(off.safetyConfigs[0].safetyParam & ToyotaSafetyFlags.ENHANCED_BSM)
        # nothing else changes with it
        self.assertEqual(off.safetyConfigs[0].safetyParam, CP.safetyConfigs[0].safetyParam & ~ToyotaSafetyFlags.ENHANCED_BSM)
        self.assertEqual(off.flags, CP.flags & ~ToyotaFlags.BSM)


class TestEnhancedBsmCarState(unittest.TestCase):
  def test_each_side(self):
    for left, right in ((DETECTED, CLEAR), (CLEAR, DETECTED), (DETECTED, DETECTED), (CLEAR, CLEAR)):
      seen = Car(params()).run(1, left, right)
      self.assertEqual((left == DETECTED, right == DETECTED), seen[-1])

  def test_either_distance(self):
    car = Car(params())
    self.assertEqual((True, False), car.step(car.reply(LEFT_SIDE, d2=DETECTED)))

  def test_a_car_alongside_stays(self):
    # the same zone code over and over, and at the zone's edge every other reply
    for zone in (DETECTED, lambda n: DETECTED if n % 2 else CLEAR):
      seen = [left for left, _ in Car(params()).run(10, zone)]
      first = seen.index(True)
      self.assertLess(first, 2 * E_BSM_RATE)
      self.assertTrue(all(seen[first:]))

  def test_gone_a_second_after_the_last_reply(self):
    car = Car(params())
    self.assertEqual((True, False), car.step(car.reply(LEFT_SIDE, DETECTED)))
    seen = [left for left, _ in car.run(2, NOISE)]
    self.assertEqual(BLINDSPOT_HOLD_FRAMES - 1, sum(seen))
    self.assertTrue(all(seen[:BLINDSPOT_HOLD_FRAMES - 1]))

  def test_noise_is_no_car(self):
    self.assertFalse(any(map(any, Car(params()).run(10, lambda n: n % 36, lambda n: 35 - n % 36))))

  def test_only_replies_to_the_poll(self):
    # the reply to the session (0x50) or a refusal (0x7f), another sub-address (the radar's, the door locks')
    self.assertFalse(any(map(any, Car(params()).run(1, DETECTED, DETECTED, sid=0x50))))
    self.assertFalse(any(map(any, Car(params()).run(1, DETECTED, DETECTED, sid=0x7F))))
    car = Car(params())
    self.assertEqual((False, False), car.step(car.reply(0x40, DETECTED), car.reply(0x0F, DETECTED)))

  def test_can_stays_valid_without_replies(self):
    # sensors that never reply, or stop: neither may disengage openpilot
    for zone in (None, lambda n: CLEAR if n < 20 else None):
      car = Car(params())
      car.run(20, zone, zone)
      replies = car.parsers[Bus.pt].message_states[0x758]
      self.assertTrue(replies.valid(int(car.frame * 1e7), False))

  def test_besides_the_cars_own_bsm(self):
    CP = params(CAR.TOYOTA_COROLLA_TSS2)
    CP.flags |= ToyotaFlags.HAS_BSM.value
    for own, polled in ((True, CLEAR), (False, DETECTED), (True, DETECTED), (False, CLEAR)):
      car = Car(CP)
      bsm = car.packer.make_can_msg("BSM", 0, {"L_ADJACENT": own, "R_APPROACHING": own})
      car.step()  # the parser takes BSM from its first use on
      out = car.step(bsm, car.reply(LEFT_SIDE, polled), car.reply(RIGHT_SIDE, polled))
      self.assertEqual((own or polled == DETECTED,) * 2, out, f"{own=} {polled=}")

  def test_off(self):
    CP = params(top_params=0)
    car = Car(CP)
    self.assertEqual((False, False), car.step(car.reply(LEFT_SIDE, DETECTED), car.reply(RIGHT_SIDE, DETECTED)))


class TestEnhancedBsmCarController(unittest.TestCase):
  def run_at(self, bsm, speeds, start=201):
    return [(start + k, msg) for k, v in enumerate(speeds) for msg in bsm.update(SimpleNamespace(out=SimpleNamespace(vEgo=v)), start + k)]

  def test_nothing_in_the_first_two_seconds(self):
    self.assertEqual([], self.run_at(EnhancedBsmCarController(), [20.] * 201, start=0))

  def test_session_then_polls(self):
    sent = self.run_at(EnhancedBsmCarController(), [20.] * 100)
    self.assertEqual([(201, create_set_bsm_debug_mode(LEFT_SIDE, True)), (201, create_set_bsm_debug_mode(RIGHT_SIDE, True))], sent[:2])
    self.assertEqual([(f, create_bsm_polling_status(LEFT_SIDE if f % 20 == 5 else RIGHT_SIDE)) for f in range(205, 301, 10)], sent[2:])

  def test_no_session_at_low_speed(self):
    bsm = EnhancedBsmCarController()
    # one a card that crashed left on is ended, once
    sent = self.run_at(bsm, [0., 2., BSM_DEBUG_ENABLE_SPEED] * 100)
    self.assertEqual([(201, create_set_bsm_debug_mode(LEFT_SIDE, False)), (201, create_set_bsm_debug_mode(RIGHT_SIDE, False))], sent)
    self.assertEqual(2, len(self.run_at(bsm, [BSM_DEBUG_ENABLE_SPEED + 0.1], start=501)))
    # between the two speeds it stays as it is
    self.assertTrue(self.run_at(bsm, [(MIN_BSM_DEBUG_SPEED + BSM_DEBUG_ENABLE_SPEED) / 2] * 20, start=502))
    # below: ended once, on both sides, half a second after the last poll
    sent = self.run_at(bsm, [MIN_BSM_DEBUG_SPEED - 0.1] * 300, start=522)
    self.assertEqual([create_set_bsm_debug_mode(LEFT_SIDE, False), create_set_bsm_debug_mode(RIGHT_SIDE, False)], [msg for _, msg in sent])
    self.assertTrue(all(51 <= f - 522 + E_BSM_RATE and f < 600 for f, _ in sent))

  def test_sent_by_the_car_controller(self):
    # with stock longitudinal too
    for top_params, longitudinal in ((TopFlags.ToyotaBSM, True), (TopFlags.ToyotaBSM | TopFlags.ToyotaStockLong, False), (0, True)):
      CP = params(CAR.TOYOTA_COROLLA_TSS2, top_params)
      self.assertEqual(longitudinal, CP.openpilotLongitudinalControl)
      CI = CarInterface(CP)
      CI.CS.out.vEgo = 20.
      sent = []
      for _ in range(260):
        _, can_sends = CI.CC.update(CarControl().as_reader(), CI.CS, 0)
        sent += [bytes(dat) for addr, dat, _ in can_sends if addr == 0x750]
      for side in (LEFT_SIDE, RIGHT_SIDE):
        self.assertEqual(bool(top_params), bytes(create_bsm_polling_status(side).dat) in sent, f"{top_params=} {side=}")


if __name__ == "__main__":
  unittest.main()
