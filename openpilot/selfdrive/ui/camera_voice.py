"""
TOP: the speed camera ahead (liveMapDataTOP.speedCamera) told in words, as the warning apps do: what it is, how far and its limit once,
about a minute before it, then the distance as it comes closer, and a short sound when it's passed. Faster than its limit in the last
half minute: to slow down, then a sound every few seconds. In 區間測速 its start, an average over the limit, the average so far in the
last part of it, the last seconds counted down at the car's speed, and its end. A place where there's often a mobile one is told
once, and again when it's near; where many follow each other, not each of them.

What else is fined for (liveMapDataTOP.enforcement: 闖紅燈, 車距...) is told once, when nothing else is being said: for what, the first
TICKETS_SAID of it (the screen has them all).

soundd plays them where no alert sounds. The words are Chinese, for the cameras there are data of (Taiwan's): with another language set,
short sounds alone. How the clips were made: openpilot/selfdrive/assets/sounds/camera/README.md. The phone's voice instead of them:
camera_voice_own.py
"""
import math
import os
import wave
from collections.abc import Callable
from functools import partial

import numpy as np

from openpilot.common.basedir import BASEDIR

SOUNDS = os.path.join(BASEDIR, "openpilot/selfdrive/assets/sounds/camera")
CLIP_RATE = 24000
LANGUAGES = ("zh-CHT", "zh-CHS")

AHEAD_M = range(200, 2100, 100)  # "前方六百公尺", "前方一點二公里": m, rounded down. Closer: "注意"
CLOSER_M = (1000, 500, 300, 100)
MOBILE_CLOSER_M = (300,)
CLOSER_LATER, CLOSER_LATER_M = 0.75, 150.  # of how far it is at first, and m less than that: not said sooner after it
CLOSER_STILL = 0.85  # of what the words say: "前方三百公尺" that had to wait isn't said at 250
LIMITS = (20, 25, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120)  # km/h
AVERAGES = range(20, 131)  # km/h
COUNT = 10  # s, to the end of a stretch
TONES = ("passed", "fast")
# of liveMapDataTOP.enforcement's kinds, and what ends the sentence
TICKETS = {"redLight": "red_light", "distance": "too_close", "laneChange": "lane_change", "pedestrian": "pedestrian", "turn": "turn", "signs": "signs",
           "junction": "junction", "parking": "parking", "banned": "banned", "seatbelt": "seatbelt", "tooSlow": "too_slow"}
TICKET = "enforcement"
SPOKEN_AS_TONE = frozenset(("camera", "average", "mobile", "stretch_fast", TICKET))  # with another language: a sound for a sentence with one
WORDS = (*(f"ahead_{m}" for m in AHEAD_M), "ahead", "camera", "average", "mobile", *(f"limit_{limit}" for limit in LIMITS), *(f"at_{m}" for m in CLOSER_M),
         "slow", "stretch", "stretch_end", "stretch_fast", "average_is", *(f"kph_{kph}" for kph in AVERAGES),
         *(f"count_{n}" for n in range(COUNT, 0, -1)), *TICKETS.values(), TICKET)

OVER_KPH = 3.  # more than the limit, and the offset set for it
OVER_WITHIN_S, OVER_WITHIN_M = 30., 200.  # before the camera, not from the first word of it on
OVER_AGAIN_S = 5.
AVERAGE_AFTER_S, AVERAGE_AGAIN_S = 15., 30.  # into a stretch before an average over its limit is told, and then again
MOBILE_GAP_S, MOBILE_AGAIN_S = 20., 120.  # a mobile one's place this soon after the last isn't told, but once in that long
TICKETS_SAID = 3
TICKET_AGAIN_S = 120.  # those that aren't at a crossing (雪山隧道 has eight for the same): once in that long
TICKET_SAME_M = 60.  # from a speed camera: it's told how far that is
TICKET_QUIET_S = 25.  # before the end of a stretch: its average and the countdown are told
STRETCH_END_M = 100.  # left when it was last seen: driven to its end, not left on the way
STRETCH_LAST = 0.3  # of it: the average so far is told
STRETCH_LAST_S = 6.  # before the countdown at the latest, in a short one: for that to be said
COUNT_EARLY_S = 0.3  # until a number is heard: liveMapDataTOP comes 5 times a second, the audio stream has blocks of 85 ms
AVERAGE_TAKES_S = 3.  # "平均車速八十五": not begun later than that before the countdown
COUNT_MIN_KPH = 20.  # slower, in a queue at the end, its seconds don't mean anything

# for the device's small speaker, which hardly plays what's below LOW_HZ (most of a voice's level): without it, and as loud as fits
LOW_HZ = 300.
LOUDNESS, KNEE, PEAK = 0.32, 0.6, 0.98  # RMS where it's spoken, peaks rounded off from KNEE on

GAP_S = 0.1  # between clips
HOLD_S = 3.  # an alert's sound goes before the words: not said any more when it took longer


def average_over(camera, allowed: float) -> bool:
  """faster than the stretch's limit on average; not over one that isn't known"""
  return camera.stretchLimit > 0. and camera.stretchAverage * 3.6 > camera.stretchLimit * 3.6 + allowed


class CameraAnnouncer:
  """what to say of the camera, and when. No sound here"""
  def __init__(self):
    # update()'s last words weren't heard (something else was being said, or an alert took too long): they, or what's true by then, come again
    self.undo: Callable[[], None] = lambda: None
    self.id = 0  # of the camera told of
    self.closer: list[int] = []
    self.told_over_t = 0.
    self.told_slow = False
    self.passed_id: int | None = None  # as liveMapDataTOP last had it, None before the first
    self.in_stretch = False
    self.stretch_left = 0.
    self.average_t = 0.  # an average over the limit may be told from here on
    self.told_average = False  # the one in the last part
    self.count = COUNT + 1  # the last second told
    self.mobile_t = self.told_mobile_t = -math.inf  # a mobile one's place was ahead, and was told, last

  def update(self, camera, speed: float, allowed: float, now: float) -> tuple[list[str], bool]:
    """(the clips to say, whether at once, over what's being said). speed: the dash's, km/h; allowed: km/h more than a limit, the
    offset set for it"""
    said: list[str] = []
    before: dict = {}
    self.undo = partial(vars(self).update, before)
    first = self.passed_id is None
    passed = not first and camera.passedId != self.passed_id
    self.passed_id = camera.passedId

    if first and camera.inStretch:  # turned on in it: not "進入區間測速", but its average, from now on
      self.in_stretch, self.average_t = True, now
    entered, left_it = camera.inStretch and not self.in_stretch, self.in_stretch and not camera.inStretch
    self.in_stretch = camera.inStretch
    if passed:
      said += ["passed"]
    if entered:
      said += ["stretch"]
      before["in_stretch"] = False
      self.average_t = now + AVERAGE_AFTER_S
      self.told_average, self.count = False, COUNT + 1
    elif left_it and self.stretch_left <= STRETCH_END_M:
      said += ["stretch_end"]
    self.stretch_left = camera.stretchLeft

    over = camera.ahead and camera.limit > 0. and speed > camera.limit * 3.6 + allowed + OVER_KPH and \
      camera.distance <= max(speed / 3.6 * OVER_WITHIN_S, OVER_WITHIN_M)
    mobile = camera.ahead and camera.mobile
    follows = mobile and now - self.mobile_t < MOBILE_GAP_S and now - self.told_mobile_t < MOBILE_AGAIN_S
    if mobile:
      self.mobile_t = now
    if not camera.ahead:
      self.id = 0
    elif camera.id != self.id and follows:
      self.id, self.closer = camera.id, []
    elif camera.id != self.id:
      before |= {"id": 0, "told_mobile_t": self.told_mobile_t}
      self.id = camera.id
      self.closer = [m for m in (MOBILE_CLOSER_M if mobile else CLOSER_M) if m < min(camera.distance * CLOSER_LATER, camera.distance - CLOSER_LATER_M)]
      m, limit = int(camera.distance // 100) * 100, round(camera.limit * 3.6)
      said += [f"ahead_{min(m, AHEAD_M[-1])}" if m >= AHEAD_M[0] else "ahead", "mobile" if mobile else "average" if camera.average else "camera"]
      if limit in LIMITS:
        said += [f"limit_{limit}"]
      if over:
        said += ["slow"]
      self.told_slow, self.told_over_t = over, now
      if mobile:
        self.told_mobile_t = now
    if said:
      return said, True

    before |= {name: getattr(self, name) for name in ("closer", "told_slow", "told_over_t", "average_t", "told_average")}
    if camera.inStretch:
      names, counting = self._stretch_ends(camera, speed, allowed, now)
      if names or counting:
        self.closer = [m for m in self.closer if m < camera.distance]  # nothing else meanwhile, nor after it what was true before
        return names, not counting
    if camera.ahead:
      reached = [m for m in self.closer if camera.distance <= m]
      if reached:
        self.closer = [m for m in self.closer if m < reached[-1]]
        if camera.distance >= reached[-1] * CLOSER_STILL:
          return [f"at_{reached[-1]}"], False
      if over and now - self.told_over_t >= OVER_AGAIN_S and not (mobile and self.told_slow):  # it may not be there: once
        name = "fast" if self.told_slow else "slow"
        self.told_slow, self.told_over_t = True, now
        return [name], False
    elif camera.inStretch and now >= self.average_t and average_over(camera, allowed) and \
         camera.stretchLeft > speed / 3.6 * (COUNT + STRETCH_LAST_S):  # not into the countdown
      self.average_t = now + AVERAGE_AGAIN_S
      return ["stretch_fast"], False
    return [], False

  def _stretch_ends(self, camera, speed: float, allowed: float, now: float) -> tuple[list[str], bool]:
    """(what to say of the stretch's last part, whether its last seconds are being counted). Not counted when another camera comes first"""
    if camera.ahead and before_the_end(camera):
      return [], False
    left = camera.stretchLeft / max(speed / 3.6, 0.1)  # s
    if left - COUNT_EARLY_S <= COUNT and speed >= COUNT_MIN_KPH:
      n = max(math.ceil(left - COUNT_EARLY_S), 1)
      if n >= self.count:  # slower than before: not up again
        return [], True
      self.count = n
      return [f"count_{n}"], True
    if self.told_average or camera.stretchAverage <= 0. or left - COUNT_EARLY_S <= COUNT + AVERAGE_TAKES_S or \
       camera.stretchLeft > max(camera.stretchLength * STRETCH_LAST, speed / 3.6 * (COUNT + STRETCH_LAST_S)):
      return [], False
    self.told_average, self.average_t = True, now + AVERAGE_AGAIN_S
    average, over = round(camera.stretchAverage * 3.6), average_over(camera, allowed)
    if average not in AVERAGES:
      return (["stretch_fast"] if over else []), False
    return ["average_is", f"kph_{average}", *(["slow"] if over else [])], False


class TicketAnnouncer:
  """the same of the place ahead that fines for something else"""
  def __init__(self):
    self.undo: Callable[[], None] = lambda: None  # as CameraAnnouncer's
    self.id = 0  # of the place told of, or not to be
    self.told: dict[str, float] = {}  # when each kind was

  def update(self, enforcement, camera, speed: float, now: float) -> list[str]:
    """the clips to say, until said() is told that they are. speed: the dash's, km/h"""
    if not enforcement.ahead or enforcement.id == self.id:
      return []
    kinds = [str(kind) for kind in enforcement.kinds] or ["other"]
    if "redLight" not in kinds and all(now - self.told.get(kind, -math.inf) < TICKET_AGAIN_S for kind in kinds):
      self.id = enforcement.id
      return []
    if camera.inStretch and camera.stretchLeft < max(speed / 3.6, 1.) * TICKET_QUIET_S:
      return []
    names = [TICKETS[kind] for kind in kinds if kind in TICKETS][:TICKETS_SAID] + [TICKET]
    if camera.ahead and abs(camera.distance - enforcement.distance) <= TICKET_SAME_M:
      return names
    m = int(enforcement.distance // 100) * 100
    return [f"ahead_{min(m, AHEAD_M[-1])}" if m >= AHEAD_M[0] else "ahead", *names]

  def said(self, enforcement, now: float) -> None:
    self.undo = partial(vars(self).update, {"id": 0, "told": self.told})
    self.id = enforcement.id
    self.told = self.told | {str(kind): now for kind in enforcement.kinds}


def before_the_end(camera) -> bool:
  """a camera ahead in a stretch that comes before its end, not at it"""
  return camera.distance < camera.stretchLeft - STRETCH_END_M


def read_clip(name: str) -> np.ndarray:
  with wave.open(os.path.join(SOUNDS, f"{name}.wav"), "r") as f:
    assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, CLIP_RATE), name
    return np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)


def louder(samples: np.ndarray) -> np.ndarray:
  """a clip for the device's speaker, the same rate and length"""
  x = samples.astype(np.float32) / 2**15
  size = len(x) + CLIP_RATE // 10  # room for the filter's ends, not to come round to the other one
  ratio = (np.fft.rfftfreq(size, 1 / CLIP_RATE) / LOW_HZ)**4
  x = np.fft.irfft(np.fft.rfft(x, size) * ratio / (1 + ratio), size)[:len(x)]
  window = min(CLIP_RATE // 10, len(x))
  power = np.concatenate(([0.], np.cumsum(x**2)))
  rms = np.sqrt(np.maximum(power[window:] - power[:-window], 0.) / window)
  if not rms.max() > 0.:
    return samples
  x *= LOUDNESS / rms[rms > 0.3 * rms.max()].mean()
  size_over = np.maximum(abs(x) - KNEE, 0.)
  x = np.sign(x) * (np.minimum(abs(x), KNEE) + (PEAK - KNEE) * np.tanh(size_over / (PEAK - KNEE)))
  return (x * (2**15 - 1)).astype(np.int16)


def at_rate(samples: np.ndarray, sample_rate: int) -> np.ndarray:
  clip = samples.astype(np.float32) / 2**15
  up, rest = divmod(sample_rate, CLIP_RATE)
  assert rest == 0
  if up > 1:  # the samples between: low pass, without the mirror image above CLIP_RATE / 2
    wide = np.zeros(len(clip) * up, dtype=np.float32)
    wide[::up] = clip
    taps = np.arange(-24, 25)
    clip = np.convolve(wide, np.sinc(taps / up) * np.hamming(len(taps)), "same").astype(np.float32)
  return np.clip(clip, -1., 1.)


class CameraVoice:
  """the clips, and the ones being played. say() is soundd's own thread's, frames() the audio stream's"""
  def __init__(self, sample_rate: int, own: dict[str, np.ndarray] | None = None):
    """own: the words in another voice (camera_voice_own.py), {} or None for the ones that come with TOP"""
    self.sample_rate = sample_rate
    self.clips = {name: own[name] if own and name in own else read_clip(name) for name in (*TONES, *WORDS)}  # at CLIP_RATE
    self.not_own = {name for name in WORDS if name not in own} if own else set()  # added to TOP since that voice was made
    self.words = True
    self.minor = False  # what's played gives way to all that isn't
    # what's played: the sound, where each of its clips starts, how far it is, how long an alert has held it
    self._playing: tuple[np.ndarray, list[int]] | None = None
    self._at = 0
    self._held = 0
    self._undo: Callable[[], None] | None = None  # of what's played
    self.lost: Callable[[], None] | None = None  # of what an alert held for so long that it wasn't said, for soundd's thread to call

  @property
  def playing(self) -> bool:
    return self._playing is not None

  def say(self, names: list[str], at_once: bool, minor: bool = False, undo: Callable[[], None] | None = None) -> bool:
    """whether they will be. undo: their announcer's, to be called when they weren't after all: an alert (lost), or others over them"""
    if self.playing and not at_once and (minor or not self.minor):
      return False
    if not self.words:
      names = [name for name in names if name in TONES] or (["fast"] if not SPOKEN_AS_TONE.isdisjoint(names) else [])
    if not names:
      return True  # nothing of them in this language: not to come again
    gap = np.zeros(round(GAP_S * self.sample_rate), dtype=np.float32)
    parts, starts, at = [], [], 0
    one_voice = self.not_own.isdisjoint(names)  # not two in one sentence
    for name in names:
      starts.append(at)
      parts += [at_rate(louder(self.clips[name] if one_voice or name in self.not_own else read_clip(name)), self.sample_rate), gap]
      at += len(parts[-2]) + len(gap)
    playing, cut = self._playing, self._undo
    if playing is not None and self.minor and not minor and cut is not None and self._at < playing[1][-1]:
      cut()  # before it said what for: comes again after these
    self._playing, self._at, self._held = None, 0, 0
    self._undo, self.lost = undo, None
    self._playing, self.minor = (np.concatenate(parts), starts), minor
    return True

  def stop(self) -> None:
    self._playing = None

  def frames(self, count: int, held: bool) -> np.ndarray | None:
    """the next ones, None for silence. held: an alert sounds: the clip it cut into comes again after it"""
    playing = self._playing
    if playing is None:
      return None
    sound, starts = playing
    if held:
      self._held += count
      self._at = max(start for start in starts if start <= self._at)
      if self._held > HOLD_S * self.sample_rate:
        self._playing, self.lost = None, self._undo
      return None
    out = np.zeros(count, dtype=np.float32)
    part = sound[self._at:self._at + count]
    out[:len(part)] = part
    self._at += count
    if self._at >= len(sound):
      self._playing = None
    return out
