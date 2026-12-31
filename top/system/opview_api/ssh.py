"""
TOP: SSH for a paired phone (server.py's /api/ssh), for topview's terminal and files. The phone makes a key pair, keeps the private key and
sends the public one here. The pairing code alone doesn't open SSH: it's 6 digits, sent unencrypted, and SSH is everything on the device.
Somebody at the device's screen allows the key (TOP settings, the car off), comparing the code both show, which is made from the key.
"""
import base64
import binascii
import hashlib
import hmac
import math
import re
import threading
import time
from collections.abc import Callable

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.top.system.opview_api.errors import ApiError
from openpilot.top.system.opview_api.pairing import NONCE_RE, SSH_REQUEST_PARAM as REQUEST_PARAM, device_key

KEYS_PARAM = "GithubSshKeys"  # what sshd reads (AuthorizedKeysFile), a key a line
# REQUEST_PARAM: {"key", "name", "time"}, gone with a restart and with a new pairing code
REQUEST_VALID_S = 600.  # from when it was asked for first: asking again doesn't make it longer
REQUEST_PAUSE_S = 60.  # and after them the same key waits, another phone's can have the place
HOST_KEY_PATH = "/data/etc/ssh/ssh_host_ed25519_key.pub"  # made when sshd first starts
USER = "comma"
PORT = 22
KEY_TYPE = b"ssh-ed25519"
KEY_BYTES = 4 + len(KEY_TYPE) + 4 + 32
PHONE = "topview"  # a phone's key: "<type> <key> topview <name>"
NAME_CHARS = 24


def parse_key(text: object) -> str | None:
  """'ssh-ed25519 <base64>' without its comment; None for anything else. It ends up in sshd's list of keys: nothing but a key gets there"""
  parts = text.split() if isinstance(text, str) and len(text) < 1024 else []
  if len(parts) < 2 or parts[0].encode() != KEY_TYPE:
    return None
  try:
    blob = base64.b64decode(parts[1], validate=True)
  except (ValueError, binascii.Error):
    return None
  start = len(KEY_TYPE).to_bytes(4, "big") + KEY_TYPE + (32).to_bytes(4, "big")
  if len(blob) != KEY_BYTES or not blob.startswith(start):
    return None
  return f"{parts[0]} {base64.b64encode(blob).decode()}"


def check_code(key: str) -> str:
  """what the phone and the device show for the same key, to compare: 60 bits of it, which can't be found for another key by trying"""
  code = base64.b32encode(hashlib.sha256(base64.b64decode(key.split()[1])).digest()).decode()[:12]
  return "-".join(code[i:i + 4] for i in range(0, 12, 4))


def clean_name(name: object) -> str:
  return " ".join(re.sub(r"[^\w .-]", "", name).split())[:NAME_CHARS].strip() if isinstance(name, str) else ""


def _lines(params: Params) -> list[str]:
  return [line.strip() for line in str(params.get(KEYS_PARAM) or "").splitlines() if line.strip()]


def is_phone_key(line: str) -> bool:
  return line.split()[2:3] == [PHONE]


def phone_keys(params: Params) -> list[str]:
  return [line for line in _lines(params) if is_phone_key(line)]


def with_phone_keys(params: Params, keys: str) -> str:
  """keys (a GitHub user's, about to replace the ones here) and the phones' that were allowed"""
  return "\n".join([keys.strip(), *phone_keys(params)])


def allowed(params: Params, key: str) -> bool:
  return any(line.split()[:2] == key.split() for line in _lines(params))


def pending(params: Params) -> dict | None:
  """the phone's key that waits to be allowed: {"key", "name"}"""
  request = params.get(REQUEST_PARAM)
  if not isinstance(request, dict):
    return None
  key, asked = parse_key(request.get("key")), request.get("time")
  if key is None or not isinstance(asked, int | float) or not 0. <= time.monotonic() - asked < REQUEST_VALID_S:
    return None
  return {"key": key, "name": clean_name(request.get("name")) or PHONE}


def allow(params: Params, key: str) -> bool:
  """on the device's screen only, with the key that was shown there. False, and nothing changed, if that one doesn't wait any more: it ran
  out while the screen was open, or the phone took it back. Another's that waits by now stays"""
  request = pending(params)
  if request is None or request["key"] != key:
    return False
  if not allowed(params, key):
    params.put(KEYS_PARAM, "\n".join([*_lines(params), f"{key} {PHONE} {request['name']}"]) + "\n", block=True)
  params.put_bool("SshEnabled", True, block=True)
  params.remove(REQUEST_PARAM)
  cloudlog.warning(f"opview: SSH allowed for {request['name']}, {check_code(key)}")
  return True


def _keep(params: Params, lines: list[str]) -> None:
  if lines:
    params.put(KEYS_PARAM, "\n".join(lines) + "\n", block=True)
  else:
    params.remove(KEYS_PARAM)


def remove_phone_keys(params: Params, key: str | None = None) -> None:
  """all the phones', or one. The others (GitHub's) stay. With none left SSH goes off, as allow turned it on: nobody could log in"""
  lines = _lines(params)
  kept = [line for line in lines if not (is_phone_key(line) and (key is None or line.split()[:2] == key.split()))]
  if kept == lines:
    return
  _keep(params, kept)
  if not kept:
    params.put_bool("SshEnabled", False, block=True)


def other_keys(params: Params) -> list[str]:
  """the ones that aren't a phone's: GitHub's"""
  return [line for line in _lines(params) if not is_phone_key(line)]


def remove_other_keys(params: Params) -> None:
  _keep(params, phone_keys(params))


def host_key() -> str | None:
  try:
    with open(HOST_KEY_PATH) as f:
      return parse_key(f.read(1024))
  except OSError:
    return None


class SshAPI:
  def __init__(self, params: Params):
    self.params = params
    self._lock = threading.Lock()  # a request a thread
    self._last: tuple[str, float] | None = None  # the key asked for last, and when first

  def status(self) -> dict:
    return {"enabled": self.params.get_bool("SshEnabled"), "user": USER, "port": PORT, "ready": host_key() is not None}

  def actions(self) -> dict[str, Callable[[dict], dict]]:
    return {"key": self.key, "request": self.request, "forget": self.forget, "host": self.host}

  @staticmethod
  def _key(body: dict) -> str:
    key = parse_key(body.get("key"))
    if key is None:
      raise ApiError(400, "ssh_key", "not an ed25519 public key")
    return key

  def key(self, body: dict) -> dict:
    """{"key"}: how it is with the phone's: allowed, waiting for somebody at the device, or none"""
    key = self._key(body)
    request = pending(self.params)
    state = "allowed" if allowed(self.params, key) else "waiting" if request is not None and request["key"] == key else "none"
    return {**self.status(), "state": state, "code": check_code(key)}

  def request(self, body: dict) -> dict:
    """{"key", "name"}: asks for it on the device"""
    key = self._key(body)
    with self._lock:
      if allowed(self.params, key):
        return self.key(body)
      if not self.params.get_bool("IsOffroad"):
        raise ApiError(409, "onroad", "not while driving")
      request, now = pending(self.params), time.monotonic()
      if request is not None and request["key"] != key:  # what's on the screen now doesn't change under somebody's finger
        raise ApiError(409, "ssh_busy", "another phone is asking")
      if request is None:
        first = self._last[1] if self._last is not None and self._last[0] == key else -math.inf
        if REQUEST_VALID_S <= now - first < REQUEST_VALID_S + REQUEST_PAUSE_S:
          raise ApiError(409, "ssh_wait", "nobody allowed it: ask again in a minute")
        if now - first >= REQUEST_VALID_S:  # else taken back and asked for again: the same 10 minutes
          first = now
        self._last = key, first
        self.params.put(REQUEST_PARAM, {"key": key, "name": clean_name(body.get("name")), "time": first}, block=True)
      return self.key(body)

  def forget(self, body: dict) -> dict:
    """{"key"}: the phone doesn't want it any more. By the public key alone: it only takes access away, and nothing here tells one phone
    another's"""
    key = self._key(body)
    with self._lock:
      request = pending(self.params)
      if request is not None and request["key"] == key:
        self.params.remove(REQUEST_PARAM)
      if allowed(self.params, key):
        self._last = None  # that one was answered
        remove_phone_keys(self.params, key)
      return self.key(body)

  def host(self, body: dict) -> dict:
    """{"nonce"}: the key sshd shows, and that it's this device's (as pairing.device_proof): the app connects to no other one"""
    nonce, key = body.get("nonce"), host_key()
    if not isinstance(nonce, str) or NONCE_RE.fullmatch(nonce) is None:
      raise ApiError(400, "nonce", "nonce: 32 to 128 hex digits")
    if key is None:
      raise ApiError(409, "ssh_off", "SSH hasn't been on yet")
    return {"host_key": key, "proof": hmac.new(bytes.fromhex(device_key(self.params)), f"opview ssh {nonce} {key}".encode(), hashlib.sha256).hexdigest()}
