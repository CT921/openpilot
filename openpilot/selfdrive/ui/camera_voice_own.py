"""
TOP: the speed camera's words (camera_voice.py) in another voice than the clips that come with TOP: the phone's own, for Taiwan's
accent. topview has the phone's text-to-speech speak each of sentences() and sends them (top/system/opview_api/camera_voice.py);
what's kept here is this device's alone, never part of TOP. soundd takes them when it starts. All of them or none: not two
voices in one sentence.
"""
import os
import struct
import tempfile
from typing import Any

import numpy as np

from openpilot.common.hardware.hw import Paths
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.ui.camera_voice import AHEAD_M, AVERAGES, CLIP_RATE, CLOSER_M, COUNT, LIMITS, TICKET, TICKETS, WORDS

DIGITS = "零一二三四五六七八九"
SAMPLE = ("ahead_500", "camera", "limit_70")  # to listen to before it's chosen

RATES = (8000, 48000)  # Hz, of what's sent
LONGEST_S, SHORTEST_S = 8., 0.15
LATER = {"mobile": "camera"}  # words added since: a voice made before them says the other one
SINCE = frozenset((*TICKETS.values(), TICKET))  # and those with no other for them: TOP's own voice has the whole sentence then
LABEL = "voice"  # which one it is, for the app to show
MAX_LABEL = 80

SILENCE = 0.01  # peak
TRIM = 0.03  # of the loudest: before and after it there's nothing to hear
LOUDNESS, PEAK, KNEE = 0.16, 0.94, 0.7  # as the clips that come with TOP


def _number(n: int) -> str:
  """1 to 999, as it's said: 十, 二十五, 一百零二, 一百一十, 兩百"""
  if n == 10:
    return "十"
  hundreds, tens, ones = n // 100, n // 10 % 10, n % 10
  said = ("兩" if hundreds == 2 else DIGITS[hundreds]) + "百" if hundreds else ""
  return said + (DIGITS[tens] + "十" if tens else "零" if hundreds and ones else "") + (DIGITS[ones] if ones else "")


def _distance(m: int) -> str:
  if m < 1000:
    return f"{_number(m)}公尺"
  if m % 1000:
    return f"{DIGITS[m // 1000]}點{DIGITS[m // 100 % 10]}公里"
  return f"{'兩' if m == 2000 else DIGITS[m // 1000]}公里"


def sentences() -> dict[str, str]:
  """what each clip says. With a comma where another one follows"""
  return {**{f"ahead_{m}": f"前方{_distance(m)}，" for m in AHEAD_M}, "ahead": "注意，", "camera": "測速照相，", "average": "區間測速，",
          "mobile": "常有移動測速，",
          **{f"limit_{limit}": f"限速{_number(limit)}公里。" for limit in LIMITS}, **{f"at_{m}": f"{_distance(m)}。" for m in CLOSER_M},
          "average_is": "平均車速，", **{f"kph_{kph}": f"{_number(kph)}公里。" for kph in AVERAGES},
          **{f"count_{n}": f"{_number(n)}。" for n in range(COUNT, 0, -1)}, "slow": "請減速。",
          "stretch": "進入區間測速。", "stretch_end": "區間測速結束。", "stretch_fast": "平均車速過快，請減速。",
          "red_light": "闖紅燈，", "too_close": "車距，", "lane_change": "變換車道，", "pedestrian": "禮讓行人，", "turn": "違規轉彎，", "signs": "標誌標線，",
          "junction": "路口淨空，", "parking": "違規停車，", "banned": "禁行車種，", "seatbelt": "安全帶，", "too_slow": "車速過慢，", TICKET: "科技執法。"}


def sample() -> str:
  said = sentences()
  return "".join(said[name] for name in SAMPLE)


def own_path() -> str:
  return os.path.join(os.path.dirname(Paths.mapd_root().rstrip("/")), "camera_voice.npz")


# *** what the phone sent ***

def _read_wav(data: bytes) -> tuple[np.ndarray, int]:
  """(samples, their rate). Engines write a size that isn't so, or none: then what there is"""
  if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
    raise ValueError("not a WAV file")
  at, form = 12, None
  while at + 8 <= len(data):
    kind, size = data[at:at + 4], struct.unpack_from("<I", data, at + 4)[0]
    at += 8
    if kind == b"fmt " and at + 16 <= len(data):
      form = struct.unpack_from("<HHIIHH", data, at)
    elif kind == b"data":
      if form is None:
        break
      _, channels, rate, _, _, bits = form
      if form[0] not in (1, 0xFFFE) or bits != 16 or channels not in (1, 2) or not RATES[0] <= rate <= RATES[1]:
        raise ValueError(f"{channels} channels, {rate} Hz, {bits} bit, format {form[0]}")
      raw = data[at:at + size] if size else data[at:]
      raw = raw[:len(raw) // (2 * channels) * 2 * channels]
      return np.frombuffer(raw, dtype="<i2").reshape(-1, channels).mean(axis=1).astype(np.float32) / 2**15, rate
    at += size + size % 2
  raise ValueError("no sound in the WAV file")


def _resample(x: np.ndarray, rate: int) -> np.ndarray:
  """to CLIP_RATE, without what's above half of the lower rate"""
  if rate == CLIP_RATE:
    return x
  width, cut = 16, min(1., CLIP_RATE / rate)
  t = np.arange(int(len(x) * CLIP_RATE / rate)) * (rate / CLIP_RATE)
  first = np.floor(t).astype(int)
  reach = int(np.ceil(width / cut))
  padded = np.pad(x, reach)
  out = np.zeros(len(t), dtype=np.float32)
  for k in range(1 - reach, reach + 1):
    d = first + k - t
    weight = cut * np.sinc(d * cut) * np.where(abs(d) < reach, 0.5 + 0.5 * np.cos(np.pi * d / reach), 0.)
    out += (padded[first + k + reach] * weight).astype(np.float32)
  return out


def _trim(x: np.ndarray) -> np.ndarray:
  envelope = np.convolve(abs(x), np.ones(240) / 240, "same")
  heard = np.nonzero(envelope > TRIM * envelope.max())[0]
  clip = x[max(heard[0] - 480, 0):heard[-1] + 1200].copy()
  clip[:240] *= np.linspace(0., 1., len(clip[:240]))
  clip[-480:] *= np.linspace(1., 0., len(clip[-480:]))
  return clip


def _level(x: np.ndarray) -> np.ndarray:
  """each as loud as the others, its peaks rounded off"""
  loudness = np.sqrt(np.convolve(x**2, np.ones(2400) / 2400, "same"))
  x = x * (LOUDNESS / loudness[loudness > 0.3 * loudness.max()].mean())
  over = abs(x) > KNEE
  x[over] = np.sign(x[over]) * (KNEE + (PEAK - KNEE) * np.tanh((abs(x[over]) - KNEE) / (PEAK - KNEE)))
  return x


def prepare(data: bytes) -> np.ndarray:
  """a WAV file's words as a clip: 16 bit at CLIP_RATE, only what's heard, as loud as the others. ValueError: why it can't be one"""
  x, rate = _read_wav(data)
  if not len(x) / rate <= LONGEST_S:
    raise ValueError(f"{len(x) / rate:.1f} s")
  if len(x) < SHORTEST_S * rate or abs(x).max() < SILENCE:
    raise ValueError("silent")
  clip = _level(_trim(_resample(x, rate)))
  if len(clip) < SHORTEST_S * CLIP_RATE:
    raise ValueError("silent")
  return (clip * (2**15 - 1)).astype(np.int16)


# *** kept ***

def save(clips: dict[str, np.ndarray], label: str) -> None:
  path = own_path()
  kept: dict[str, Any] = {LABEL: np.array(label[:MAX_LABEL])} | {name: clips[name] for name in WORDS}
  os.makedirs(os.path.dirname(path), exist_ok=True)
  fd, partial = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".camera_voice")
  try:
    with os.fdopen(fd, "wb") as f:
      np.savez(f, **kept)
      f.flush()
      os.fsync(f.fileno())
    os.replace(partial, path)
  except BaseException:
    os.unlink(partial)
    raise


def remove() -> None:
  try:
    os.unlink(own_path())
  except FileNotFoundError:
    pass


def load() -> tuple[str, dict[str, np.ndarray]] | None:
  """(which voice, its clips), None without one. No clips when it isn't all there: a TOP since then says more, or it's damaged"""
  try:
    with np.load(own_path(), allow_pickle=False) as kept:
      label = str(kept[LABEL])
      clips = {name: kept[name] for name in WORDS if name in kept}
  except FileNotFoundError:
    return None
  except Exception:  # soundd has to start, with TOP's own clips
    cloudlog.exception("camera voice: the phone's can't be read")
    return "", {}
  clips |= {name: clips[other] for name, other in LATER.items() if name not in clips and other in clips}
  whole = SINCE.union(clips) >= set(WORDS) and \
    all(c.dtype == np.int16 and c.ndim == 1 and SHORTEST_S <= len(c) / CLIP_RATE <= LONGEST_S for c in clips.values())
  return label, clips if whole else {}


def missing(clips: dict[str, np.ndarray]) -> list[str]:
  """the words of LATER and SINCE that a voice load() gave hasn't: made before them"""
  return [name for name in WORDS if clips and (name not in clips or (name in LATER and clips[name] is clips[LATER[name]]))]
