"""
TOP: the speed camera's words in the phone's voice (server.py's /api/camera_voice). topview asks which sentences there are, has the
phone's text-to-speech speak them, sends them one by one (webrtcd takes 1 MiB at a time), and then has them used: only once all of
them are here, and only parked, as soundd takes them when it starts. How they're made fit and kept: openpilot/selfdrive/ui/camera_voice_own.py
"""
import base64
import binascii
import threading
from collections.abc import Callable

import numpy as np

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.ui import camera_voice_own
from openpilot.selfdrive.ui.camera_voice import CLIP_RATE, LANGUAGES, WORDS
from openpilot.top.system.opview_api.errors import ApiError


class CameraVoiceAPI:
  def __init__(self, params: Params):
    self.params = params
    self._lock = threading.Lock()
    self._sent: dict[str, np.ndarray] = {}  # not used yet

  @property
  def offroad(self) -> bool:
    return self.params.get_bool("IsOffroad")

  def status(self) -> dict:
    """voice: the phone's that's used, as the app named it, None for TOP's own. incomplete: TOP says more than it did as it was sent.
    missing: the sentences TOP has since, for which that voice says another one, or TOP's own does. spoken: whether the words are said at all"""
    own = camera_voice_own.load()
    return {
      "offroad": self.offroad,
      "spoken": self.params.get_bool("SpeedCameraVoice") and self.params.get("LanguageSetting", return_default=True) in LANGUAGES,
      "voice": own[0] if own else None,
      "incomplete": own is not None and not own[1],
      "missing": [camera_voice_own.sentences()[name] for name in camera_voice_own.missing(own[1])] if own else [],
      "sample": camera_voice_own.sample(),
      "sentences": [{"name": name, "text": text} for name, text in camera_voice_own.sentences().items()],
    }

  def actions(self) -> dict[str, Callable[[dict], dict]]:
    return {"start": self.start, "clip": self.clip, "save": self.save, "reset": self.reset}

  def _parked(self) -> None:
    if not self.offroad:
      raise ApiError(409, "onroad", "not while driving")

  def start(self, body: dict) -> dict:
    """what was sent before and not used is forgotten"""
    self._parked()
    with self._lock:
      self._sent = {}
    return {"status": "success"}

  def clip(self, body: dict) -> dict:
    """{"name", "wav": base64}, 16 bit"""
    self._parked()
    name, wav = body.get("name"), body.get("wav")
    if name not in WORDS:
      raise ApiError(400, "voice_name", "not one of the sentences")
    try:
      samples = camera_voice_own.prepare(base64.b64decode(wav if isinstance(wav, str) else "", validate=True))
    except (ValueError, binascii.Error) as e:
      cloudlog.warning(f"opview: camera voice, {name}: {e}")
      raise ApiError(400, "voice_silent" if str(e) == "silent" else "voice_clip", f"{name}: {e}") from e
    with self._lock:
      self._sent[name] = samples
    return {"name": name, "seconds": round(len(samples) / CLIP_RATE, 2)}

  def save(self, body: dict) -> dict:
    """{"voice"}: used from the next drive on"""
    self._parked()
    with self._lock:
      if missing := [name for name in WORDS if name not in self._sent]:
        raise ApiError(409, "voice_missing", f"not sent: {', '.join(missing)}")
      voice = body.get("voice")
      camera_voice_own.save(self._sent, voice if isinstance(voice, str) else "")
      self._sent = {}
    cloudlog.info("opview: camera voice from the phone")
    return self.status()

  def reset(self, body: dict) -> dict:
    """TOP's own again"""
    self._parked()
    camera_voice_own.remove()
    return self.status()
