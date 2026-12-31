"""The opview app's pairing code: shown on the device, typed into the app once (top/system/opview_api/server.py), and
PairingGuard, which checks what clients send for it. The other way round, device_proof: the device shows a paired app that it's
the one it was paired with, before the app sends it the code."""
import hashlib
import hmac
import math
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog

PAIRING_PARAM = "OpviewPairingCode"
# TOP: a secret of the device's own, which only the paired apps have (GET /api/device_key). Not the code itself: six digits are found
# from a single proof made with them, by trying them all
DEVICE_KEY_PARAM = "OpviewDeviceKey"
DEVICE_KEY_RE = re.compile(r"[0-9a-f]{64}")
NONCE_RE = re.compile(r"[0-9a-f]{32,128}")
SSH_REQUEST_PARAM = "OpviewSshRequest"  # TOP: a phone's SSH key that waits to be allowed (ssh.py)
STREAM_PAIRING_PARAM = "OpviewStreamPairing"  # TOP: whether /stream (the live view) needs it too from the LAN, on by default
FLEETMANAGER_PAIRING_PARAM = "FleetManagerPairing"  # TOP: whether the fleet manager's pages (drives, rlogs) need it, on by default
PAIRING_TOGGLES = (STREAM_PAIRING_PARAM, FLEETMANAGER_PAIRING_PARAM)  # turned off on the device only (settings.py)
TOKEN_HEADER = "X-Opview-Token"
# TOP: the last message to a live view that ends for the code. opview compares the text as it is, up to the closing brace
# (connection_manager.dart's _pairingEnd): another space or order, and it isn't told
STREAM_UNPAIRED = '{"type": "disconnect", "data": "pairing code required"}'

# TOP: a 6 digit code is found by trying: at the network's speed, all million in some hours. Other wrong codes a client may
# send in WRONG_WINDOW_S, and all the clients not paired yet together (one that takes another address for each); at the most
# 4320 a day so. The same wrong one again isn't another try: an app with the device's old code sends it with every request
WRONG_WINDOW_S = 600.
WRONG_LIMIT = 10
WRONG_LIMIT_ALL = 30


def pairing_code(params: Params) -> str:
  """The device's 6 digit pairing code, made on first use"""
  code = params.get(PAIRING_PARAM)
  if not code:
    code = _new_code()
    params.put(PAIRING_PARAM, code, block=True)
  return str(code)


def pairing_on(params: Params, param: str) -> bool:
  """TOP: one of PAIRING_TOGGLES: on unless it's turned off, so also with nothing saved yet"""
  return params.get(param, return_default=True) is not False


def stream_pairing(params: Params) -> bool:
  """TOP: whether the live view needs the code from the LAN"""
  return pairing_on(params, STREAM_PAIRING_PARAM)


def _new_code() -> str:
  return f"{secrets.randbelow(10**6):06d}"


def reset_pairing_code(params: Params) -> str:
  """A new code: phones paired with the old one have to pair again"""
  old = params.get(PAIRING_PARAM)
  while (code := _new_code()) == old:
    pass
  # over the old one, not removed first: another process asking in between would make one of its own
  params.put(PAIRING_PARAM, code, block=True)
  # who had the old code may have the key too, and could pass for the device with it. After the code: by now nobody gets the new one
  # with the old code
  params.put(DEVICE_KEY_PARAM, _new_device_key(), block=True)
  params.remove(SSH_REQUEST_PARAM)  # asked for with the old code. Keys that were allowed stay: somebody at the device compared each
  return code


def _new_device_key() -> str:
  return secrets.token_hex(32)


def device_key(params: Params) -> str:
  """TOP: made on first use, another one with each new pairing code"""
  key = str(params.get(DEVICE_KEY_PARAM) or "")
  if DEVICE_KEY_RE.fullmatch(key) is None:
    key = _new_device_key()
    params.put(DEVICE_KEY_PARAM, key, block=True)
  return key


def device_proof(params: Params, nonce: str, address: str) -> str | None:
  """TOP: that this is the device the app was paired with: made with its key from what the app sent, new each time, and from the
  address the app reached it at. Another device on the network can claim this one's dongle id, and pass the app's question on to it,
  but the answer is for this address, not for its own. None: not such a question"""
  if NONCE_RE.fullmatch(nonce) is None:
    return None
  return hmac.new(bytes.fromhex(device_key(params)), f"opview {nonce} {address}".encode(), hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class Refusal:
  """what a client is answered instead of what it asked for"""
  status: int
  body: dict
  headers: dict[str, str] = field(default_factory=dict)


UNPAIRED = Refusal(401, {"error": "pairing code required", "code": "unpaired"})


class PairingGuard:
  """one for each server: webrtcd's opview API and /stream, the fleet manager"""
  def __init__(self, params: Params, now: Callable[[], float] = time.monotonic):
    self.params = params
    self._now = now
    self._lock = threading.Lock()
    self._wrong: dict[str, dict[int, float]] = {}  # client address -> the wrong codes it sent (their hash) and when last
    self._paired: set[str] = set()  # clients that sent the right one: another's tries don't keep them out
    self._code = ""

  def check(self, client: str, token: str) -> Refusal | None:
    """None for the right code"""
    code = pairing_code(self.params)
    if not token:  # none, which isn't a try
      return UNPAIRED
    with self._lock:
      now = self._now()
      if code != self._code:  # a new code: nobody's paired
        self._code = code
        self._paired.clear()
      wait = self._wait(client, now)
      if wait > 0:  # not even told whether this one is right
        return Refusal(429, {"error": "too many wrong pairing codes", "code": "too_many_attempts", "retry_after": wait}, {"Retry-After": str(wait)})
      if hmac.compare_digest(token.encode(), code.encode()):
        self._paired.add(client)
        return None
      self._wrong.setdefault(client, {})[hash(token)] = now
      if self._wait(client, now) > 0:
        cloudlog.warning(f"opview: {client} sent {len(self._wrong[client])} wrong pairing codes, refused for a while")
      return UNPAIRED

  def _wait(self, client: str, now: float) -> int:
    """s until the client may send another code, 0 for now"""
    for address, tries in list(self._wrong.items()):
      self._wrong[address] = kept = {token: t for token, t in tries.items() if now - t < WRONG_WINDOW_S}
      if not kept:
        del self._wrong[address]
    waits = [(sorted(self._wrong.get(client, {}).values()), WRONG_LIMIT)]
    if client not in self._paired:
      waits.append((sorted(t for tries in self._wrong.values() for t in tries.values()), WRONG_LIMIT_ALL))
    # until so many of them are older than the window that fewer than the limit are left
    return max(math.ceil(times[-limit] + WRONG_WINDOW_S - now) if len(times) >= limit else 0 for times, limit in waits)
