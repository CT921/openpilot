"""TOP: how many pairing codes a client may try (opview_api/pairing.py's PairingGuard), and what the device shows a paired app
that it's itself with (device_proof)"""
import hashlib
import hmac
from typing import cast
from unittest import mock

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system.opview_api import pairing
from openpilot.top.system.opview_api.pairing import UNPAIRED, WRONG_LIMIT, WRONG_LIMIT_ALL, WRONG_WINDOW_S, PairingGuard, \
                                                    device_key, device_proof, reset_pairing_code

PHONE, OTHER = "192.168.43.20", "192.168.43.66"


class TestPairingGuard(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.values = {"OpviewPairingCode": "123456"}
    params = mock.Mock(get=self.values.get, put=lambda key, value, block: self.values.__setitem__(key, value), remove=lambda key: self.values.pop(key, None))
    self.params = cast(Params, params)
    self.t = 1000.
    self.guard = PairingGuard(self.params, lambda: self.t)

  def _status(self, client, code) -> int:
    refusal = self.guard.check(client, code)
    return 200 if refusal is None else refusal.status

  def _guess(self, client, n, start=0):
    return [self._status(client, f"x{i}") for i in range(start, start + n)]

  def test_codes(self):
    assert self.guard.check(PHONE, "") is UNPAIRED and self._status(PHONE, "123457") == 401 and self._status(PHONE, "123456") == 200
    assert self._status(PHONE, "123456 ") == 401 and self._status(PHONE, "１２３４５６") == 401

  def test_limit(self):
    assert self._guess(PHONE, WRONG_LIMIT) == [401] * WRONG_LIMIT
    for code in ("123456", "x0", "y"):  # nothing it could learn from
      refusal = self.guard.check(PHONE, code)
      assert refusal is not None and refusal.status == 429
      assert refusal.body == {"error": "too many wrong pairing codes", "code": "too_many_attempts", "retry_after": 600}
      assert refusal.headers == {"Retry-After": "600"}
    assert self._status(PHONE, "") == 401
    assert self._status(OTHER, "123456") == 200  # another phone isn't kept out by it
    self.t += WRONG_WINDOW_S - 0.5
    refusal = self.guard.check(PHONE, "123456")
    assert refusal is not None and refusal.body["retry_after"] == 1
    self.t += 0.5
    assert self._status(PHONE, "123456") == 200

  def test_one_more_as_each_gets_old(self):
    # not all of them again at once
    for i in range(WRONG_LIMIT):
      assert self._status(PHONE, f"x{i}") == 401
      self.t += 10.
    refusal = self.guard.check(PHONE, "y")
    assert refusal is not None and refusal.body["retry_after"] == WRONG_WINDOW_S - WRONG_LIMIT * 10
    self.t += WRONG_WINDOW_S - WRONG_LIMIT * 10
    assert self._guess(PHONE, 2, 100) == [401, 429]

  def test_an_old_code_again_and_again(self):
    # a paired app after the device's code changed, asking for ten things at once and every few seconds
    for _ in range(100):
      assert self._status(PHONE, "654321") == 401
      self.t += 3.
    assert self._status(PHONE, "123456") == 200

  def test_right_one_doesnt_start_over(self):
    # an app beside the paired one on the same phone
    for i in range(WRONG_LIMIT - 1):
      assert self._status(PHONE, f"x{i}") == 401 and self._status(PHONE, "123456") == 200
    assert self._status(PHONE, "y") == 401 and self._status(PHONE, "123456") == 429

  def test_another_address_for_each(self):
    assert self._status(PHONE, "123456") == 200
    replies = [self._status(f"10.0.{i // 250}.{i % 250}", f"x{i}") for i in range(3000)]
    assert replies.count(401) == WRONG_LIMIT_ALL and set(replies[WRONG_LIMIT_ALL:]) == {429}
    assert self._status(OTHER, "123456") == 429  # not told either
    assert self._status(PHONE, "123456") == 200  # paired: goes on
    assert len(self.guard._wrong) <= WRONG_LIMIT_ALL  # nor is more kept
    self.t += WRONG_WINDOW_S
    assert self._status(OTHER, "123456") == 200

  def test_new_code(self):
    # nobody's paired with it: the ones that were are among all the others again
    assert self._status(PHONE, "123456") == 200
    code = reset_pairing_code(self.params)
    assert len(code) == 6 and self.values["OpviewPairingCode"] == code
    self.values["OpviewPairingCode"] = "777777"
    assert [self._status(f"10.0.0.{i}", f"x{i}") for i in range(WRONG_LIMIT_ALL)] == [401] * WRONG_LIMIT_ALL
    assert self._status(PHONE, "123456") == 429 and self._status(PHONE, "777777") == 429

  def test_reset_never_without_a_code(self):
    # removed first, another process asking in between made one of its own: the device showed one and took the other
    gone = []

    def put_seen(key, value, block):
      if key == "OpviewPairingCode":
        gone.append(self.values.get(key))
      self.values[key] = value
    put = mock.patch.object(self.params, "put", put_seen)
    with put, mock.patch.object(pairing.secrets, "randbelow", side_effect=[123456, 42]):
      assert reset_pairing_code(self.params) == "000042" == self.values["OpviewPairingCode"]  # not the old one again
    assert gone == ["123456"]

  # *** the device's own proof ***

  def test_device_key(self):
    key = device_key(self.params)
    assert len(bytes.fromhex(key)) == 32 and device_key(self.params) == key == self.values["OpviewDeviceKey"]
    for bad in ("", "00", "x" * 64, key + "\n"):  # nothing to prove anything with
      self.values["OpviewDeviceKey"] = bad
      assert device_key(self.params) not in (bad, key) and len(self.values["OpviewDeviceKey"]) == 64

  def test_device_key_goes_with_the_code(self):
    # whoever had the old code may have the key as well, and the new one isn't there before the new code is
    key, order = device_key(self.params), []

    def put(name, value, block):
      order.append(name)
      self.values[name] = value
    with mock.patch.object(self.params, "put", put):
      reset_pairing_code(self.params)
    assert order == ["OpviewPairingCode", "OpviewDeviceKey"] and device_key(self.params) != key

  def test_device_proof(self):
    nonce, address = "0123456789abcdef" * 2, "192.168.43.1"
    self.values["OpviewDeviceKey"] = "ab" * 32
    proof = device_proof(self.params, nonce, address)
    # topview's test has the same (test/device_identity_test.dart): what both make it from
    assert proof == "af59a8edb91d6917d21df83660f0c21fffe8e820cd6714c856074182ed855557"
    assert proof == hmac.new(b"\xab" * 32, b"opview 0123456789abcdef0123456789abcdef 192.168.43.1", hashlib.sha256).hexdigest()
    # for this question, this address and this device only: one passed on by another device is for the wrong address
    assert device_proof(self.params, nonce, "192.168.43.66") != proof and device_proof(self.params, "f" * 32, address) != proof
    self.values["OpviewDeviceKey"] = "cd" * 32
    assert device_proof(self.params, nonce, address) != proof
    for bad in ("", "abc", "0" * 31, "0" * 129, "A" * 32, "0" * 31 + "g", "0" * 32 + "\n", "0" * 32 + " 10.0.0.1"):
      assert device_proof(self.params, bad, address) is None, bad

  def test_how_long_all_codes_take(self):
    tries_a_day = WRONG_LIMIT_ALL * 86400 / WRONG_WINDOW_S
    assert 10**6 / tries_a_day > 200  # days, trying on without a pause
    assert pairing.WRONG_LIMIT < pairing.WRONG_LIMIT_ALL
