"""TOP: the speed camera ahead told by the device (camera_voice.py): what's said and when, the clips there are, and an alert's sound
before the words (soundd)"""
import itertools
import os
import struct
from types import SimpleNamespace
from unittest import mock

import numpy as np

from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui import camera_voice
from openpilot.selfdrive.ui.camera_voice import CLIP_RATE, GAP_S, HOLD_S, LIMITS, SOUNDS, TICKETS, TONES, WORDS, CameraAnnouncer, CameraVoice, \
  TicketAnnouncer
from openpilot.selfdrive.ui.lib import sound_volume
from openpilot.selfdrive.ui.soundd import SAMPLE_RATE, Soundd
from openpilot.top.mapd import tw_limits
from openpilot.top.mapd.tw_limits import cameras
from openpilot.top.mapd.tw_limits.enforcement import KINDS

AudibleAlert = log.SelfdriveState.AudibleAlert
KPH = 1 / 3.6


def camera(**kw):
  return SimpleNamespace(**{"known": True, "ahead": False, "id": 0, "average": False, "mobile": False, "limit": 0., "distance": 0., "passedId": 0,
                            "inStretch": False, "stretchLimit": 0., "stretchLeft": 0., "stretchAverage": 0., "stretchLength": 0.} | kw)


def ticket(**kw):
  return SimpleNamespace(**{"ahead": False, "id": 0, "distance": 0., "kinds": []} | kw)


class Drive:
  """to a camera, as mapd_manager tells of it: [(m to it, what's said)]"""
  def __init__(self):
    self.announcer, self.t, self.said = CameraAnnouncer(), 100., []

  def step(self, speed: float, allowed: float = 0., dt: float = 0.2, **kw):
    self.t += dt
    names, at_once = self.announcer.update(camera(**kw), speed, allowed, self.t)
    if names:
      self.said.append((round(kw.get("distance", 0.)), names, at_once))
    return names

  def to_camera(self, start: float, speed: float, limit: float = 70., allowed: float = 0., end: float = 20., **kw):
    m = start
    while m > end:
      self.step(speed, allowed, ahead=True, id=3, limit=limit * KPH, distance=m, **kw)
      m -= speed * KPH * 0.2
    return [names for _, names, _ in self.said]


class TestAnnouncer(OpenpilotTestCase):
  def test_a_camera(self):
    drive = Drive()
    drive.step(72.)
    assert drive.to_camera(1200., 72.) == [["ahead_1200", "camera", "limit_70"], ["at_500"], ["at_300"], ["at_100"]]
    assert [at_once for *_, at_once in drive.said] == [True, False, False, False]
    assert all(abs(m - told) < 5 for (m, *_), told in zip(drive.said[1:], (500, 300, 100), strict=True))
    assert drive.step(72., passedId=3) == ["passed"] and drive.step(72., passedId=3) == []
    # each distance only if it isn't just after the first
    assert Drive().to_camera(1833., 110., 110.) == [["ahead_1800", "camera", "limit_110"], ["at_1000"], ["at_500"], ["at_300"], ["at_100"]]
    assert Drive().to_camera(1300., 72., 110.)[1] == ["at_500"] and Drive().to_camera(1400., 72., 110.)[1] == ["at_1000"]
    assert Drive().to_camera(640., 72.) == [["ahead_600", "camera", "limit_70"], ["at_300"], ["at_100"]]
    assert Drive().to_camera(200., 30., 50.) == [["ahead_200", "camera", "limit_50"]]
    assert Drive().to_camera(190., 30., 50.) == [["ahead", "camera", "limit_50"]]
    assert Drive().to_camera(5000., 110., 110.)[0][0] == "ahead_2000"

  def test_too_fast(self):
    # to slow down, then a sound now and then until the limit is kept
    said = Drive().to_camera(640., 80.)
    assert said[0] == ["ahead_600", "camera", "limit_70", "slow"]
    assert said.count(["fast"]) == 5 and ["at_300"] in said and ["at_100"] in said  # half a minute of it
    # told of earlier than that: only then
    drive = Drive()
    said = drive.to_camera(1300., 80.)
    assert said[:2] == [["ahead_1300", "camera", "limit_70"], ["slow"]] and said.count(["slow"]) == 1
    assert 655 < drive.said[1][0] <= 667 and all(m < 667 for m, names, _ in drive.said if names == ["fast"])
    assert 4 <= said.count(["fast"]) <= 5
    assert Drive().to_camera(195., 20., 10.)[0] == ["ahead", "camera", "slow"]  # nor nearer than 200 m, however slow
    # the dash's speed around the limit isn't, nor with the offset set for limits
    assert ["fast"] not in Drive().to_camera(640., 73.) and ["fast"] not in Drive().to_camera(640., 80., allowed=10.)
    drive = Drive()
    drive.to_camera(640., 80., end=400.)
    drive.said.clear()
    assert ["fast"] not in drive.to_camera(400., 68.)

  def test_restarted_by_a_camera(self):
    # soundd starts after one was passed: that isn't one passed now
    assert Drive().step(72., passedId=9) == []

  def test_another_camera(self):
    # the next one as the first is passed: both told
    drive = Drive()
    drive.to_camera(300., 72.)
    assert drive.step(72., ahead=True, id=5, limit=60 * KPH, distance=450., passedId=3) == ["passed", "ahead_400", "camera", "limit_60", "slow"]
    # one gone (the exit before it) and another road's
    assert drive.step(50., passedId=3) == [] and drive.step(50., ahead=True, id=7, limit=50 * KPH, distance=250., passedId=3)[0] == "ahead_200"

  def test_a_mobile_one(self):
    drive = Drive()
    assert drive.to_camera(1200., 72., mobile=True) == [["ahead_1200", "mobile", "limit_70"], ["at_300"]]
    # a limit that isn't known isn't told, nor is anyone too fast for it
    assert Drive().to_camera(400., 90., 0., mobile=True) == [["ahead_400", "mobile"]]
    # too fast: once, it may not be there
    assert Drive().to_camera(640., 80., mobile=True) == [["ahead_600", "mobile", "limit_70", "slow"], ["at_300"]]
    said = Drive().to_camera(1300., 80., mobile=True)
    assert said == [["ahead_1300", "mobile", "limit_70"], ["slow"], ["at_300"]]

  def test_mobile_ones_after_each_other(self):
    def places(drive, n, first=10):
      for i in range(n):
        for m in range(100, 0, -4):
          drive.step(72., ahead=True, mobile=True, id=first + i, limit=70. * KPH, distance=float(m))
      return drive.said
    # a hundred metres apart, 5 s each: one notice for two minutes of them
    assert [names for _, names, _ in places(Drive(), 24)] == [["ahead", "mobile", "limit_70"]]
    said = places(Drive(), 26)
    assert len(said) == 2 and said[1][1] == ["ahead", "mobile", "limit_70"]
    # one some way after them is told of, and a fixed one always
    drive = Drive()
    places(drive, 3)
    for _ in range(105):
      drive.step(72.)
    assert len(places(drive, 1, first=20)) == 2
    # nor how far the next one is, after one left on the way
    drive = Drive()
    drive.step(72., ahead=True, mobile=True, id=5, limit=70. * KPH, distance=500.)
    assert drive.step(72., ahead=True, mobile=True, id=6, limit=70. * KPH, distance=290.) == []
    assert drive.step(72., ahead=True, id=30, limit=70. * KPH, distance=440.) == ["ahead_400", "camera", "limit_70"]
    assert drive.step(72., ahead=True, id=30, limit=70. * KPH, distance=99.) == ["at_100"]

  def test_a_stretch(self):
    drive = Drive()
    assert drive.to_camera(640., 68., average=True)[0] == ["ahead_600", "average", "limit_70"]
    zone = {"passedId": 3, "inStretch": True, "stretchLimit": 70 * KPH, "stretchLength": 3000.}
    assert drive.step(68., stretchLeft=3000., **zone) == ["passed", "stretch"]
    drive.said.clear()
    start, told = drive.t, []
    for n in range(500):  # 100 s over the limit on average: told after a while, and again
      if drive.step(75., stretchLeft=3000. - 4 * n, stretchAverage=74 * KPH, **zone):
        told.append(drive.t - start)
    assert [names for _, names, _ in drive.said] == [["stretch_fast"]] * 3 and told[0] >= 15. and all(b - a >= 30. for a, b in itertools.pairwise(told))
    drive.said.clear()
    for n in range(300):
      drive.step(75., stretchLeft=1000. - n * 0.3, stretchAverage=70 * KPH, **zone)
    assert drive.said == []
    drive.step(75., stretchLeft=20., **zone)
    assert drive.step(75., passedId=3) == ["stretch_end"]
    # out of it on the way: nothing to say
    drive.step(68., stretchLeft=2000., **zone)
    assert drive.step(68., passedId=3) == []

  def _through(self, speed, average, length=3000., allowed=0., limit=70., after=None, drive=None):
    """[(m to the end, s to it, what's said)] of a stretch driven from 1 m after its start. after: m from its end to the next camera"""
    drive, m, said = drive or Drive(), length - 1., []
    drive.step(speed(m))
    drive.step(speed(m), passedId=3, inStretch=True, stretchLimit=limit * KPH, stretchLength=length, stretchLeft=length)
    while m > 0.:
      kph = speed(m)
      ahead = {} if after is None or m + after > 1200. else {"ahead": True, "id": 9, "limit": 70 * KPH, "distance": m + after}
      names = drive.step(kph, allowed, passedId=3, inStretch=True, stretchLimit=limit * KPH, stretchLength=length, stretchLeft=m,
                         stretchAverage=average * KPH, **ahead)
      if names:
        said.append((m, m / max(kph * KPH, 0.1), names))
      m -= kph * KPH * 0.2
    assert drive.step(speed(0.), passedId=3)[0] == "stretch_end"
    return said

  def test_the_end_of_a_stretch(self):
    # the average in the last 30%, then the last 10 s one by one, at the car's speed
    count = [[f"count_{n}"] for n in range(10, 0, -1)]
    for kph, length in ((68., 3000.), (105., 8000.), (45., 1500.)):
      average, *seconds = self._through(lambda m, kph=kph: kph, 66., length, limit=110.)
      assert average[2] == ["average_is", "kph_66"] and 0. <= 0.3 * length - average[0] < 6.
      assert [names for *_, names in seconds] == count
      assert all(abs(s - n - camera_voice.COUNT_EARLY_S) < 0.21 for (_, s, _), n in zip(seconds, range(10, 0, -1), strict=True)), kph
    # the average at once, over what's being said; a second only when nothing is
    drive = Drive()
    self._through(lambda m: 68., 66., drive=drive)
    assert [(names[0], at_once) for _, names, at_once in drive.said[1:-1]] == [("average_is", True), *((name, False) for (name,) in count)]
    # and the next stretch from the beginning
    assert [names for *_, names in self._through(lambda m: 68., 66., drive=drive)] == [["average_is", "kph_66"], *count]
    # over the limit on average: to slow down
    said = self._through(lambda m: 68., 72.4, limit=72.)
    at = next(i for i, (*_, names) in enumerate(said) if names == ["average_is", "kph_72", "slow"])
    assert [names for *_, names in said[at + 1:]] == [["stretch_fast"], *count] and said[at][1] - said[at + 1][1] >= 30.  # once more, half a minute later
    # not into the seconds
    for start in range(2500, 2900, 40):
      told = [s for _, s, names in self._through(lambda m: 68., 72.4, float(start), limit=72.) if names == ["stretch_fast"]]
      assert not told or min(told) > 16., start
    assert [names for *_, names in self._through(lambda m: 68., 72.4, allowed=5.)] == [["average_is", "kph_72"], *count]
    # a short one: in time for both
    average, *seconds = self._through(lambda m: 100., 98., 1000., limit=100.)
    assert 15. < average[1] <= 16. and average[0] > 300. and [names for *_, names in seconds] == count

  def test_the_countdown_by_the_speed(self):
    # braking in it: no second twice, none again. In a queue: none, and from where it is when that goes
    said = self._through(lambda m: 72. if m > 100. else 36., 66.)
    told = [int(names[0].removeprefix("count_")) for *_, names in said[1:]]
    assert told == sorted({*told}, reverse=True) and told[0] == 10 and told[-3:] == [3, 2, 1]
    assert [names for m, _, names in self._through(lambda m: 5. if 20. < m < 300. else 60., 30.)][1:] == [["count_1"]]
    assert not any(names[0].startswith("count") for *_, names in self._through(lambda m: 60. if m > 200. else 15., 40.))
    # sped up: some are left out
    said = [names[0] for *_, names in self._through(lambda m: 40. if m > 100. else 100., 40.)]
    assert said[-6:] == ["count_10", "count_9", "count_4", "count_3", "count_2", "count_1"]

  def test_the_next_camera_after_a_stretch(self):
    # told of in the stretch; nothing in between the seconds, nor late after them
    said = [names for *_, names in self._through(lambda m: 72., 66., after=250.)]
    assert said[0] == ["ahead_1100", "camera", "limit_70"] and ["average_is", "kph_66"] in said
    assert said[-10:] == [[f"count_{n}"] for n in range(10, 0, -1)] and ["at_500"] not in said[-10:]
    # one before its end: its own, and no seconds with it
    said = [names for *_, names in self._through(lambda m: 72., 66., after=-150.)]
    assert ["at_500"] in said and ["at_100"] in said and not any(name.startswith("count") for names in said for name in names)

  def test_an_average_without_a_clip(self):
    for average, limit, told in ((12., 60., []), (140., 110., [["stretch_fast"]]), (0., 60., []), (19.6, 60., [["average_is", "kph_20"]]),
                                 (130.4, 140., [["average_is", "kph_130"]])):
      said = [names for m, _, names in self._through(lambda m: 70., average, limit=limit) if 850. < m <= 900. or (m < 850. and names != ["stretch_fast"])]
      assert said[:-10] == told, average

  def test_a_camera_in_a_stretch(self):
    # its limit, and no word of the average meanwhile
    drive = Drive()
    drive.step(75.)
    zone = {"inStretch": True, "stretchLimit": 70 * KPH, "stretchLeft": 1500., "stretchLength": 3000., "stretchAverage": 80 * KPH}
    drive.step(75., **zone)
    drive.t += 100.
    assert drive.to_camera(300., 72., **zone)[1:] == [["ahead_300", "camera", "limit_70"], ["at_100"]]

  def test_a_limit_without_a_clip(self):
    assert Drive().to_camera(150., 30., 35.) == [["ahead", "camera"]]


class TestTickets(OpenpilotTestCase):
  """what else is fined for: 闖紅燈, 車距..."""
  def _say(self, announcer, now=100., speed=50., cam=None, said=True, **kw):
    place = ticket(**{"ahead": True, "id": 7, "distance": 347., "kinds": ["redLight"]} | kw)
    names = announcer.update(place, camera(**cam or {}), speed, now)
    if names and said:
      announcer.said(place, now)
    return names

  def test_once(self):
    announcer = TicketAnnouncer()
    assert self._say(announcer, said=False) == ["ahead_300", "red_light", "enforcement"]
    assert self._say(announcer, now=101., distance=290.) == ["ahead_200", "red_light", "enforcement"]  # something else was being said
    assert self._say(announcer, now=102., distance=200.) == [] == self._say(announcer, now=300., distance=100.)
    assert self._say(announcer, now=103., id=9, distance=80.) == ["ahead", "red_light", "enforcement"]  # another crossing, soon after
    assert announcer.update(ticket(), camera(), 50., 104.) == []
    for distance, first in ((2400., "ahead_2000"), (1200., "ahead_1200"), (199., "ahead"), (200., "ahead_200")):
      assert self._say(TicketAnnouncer(), distance=distance)[0] == first, distance

  def test_every_kind(self):
    # each has its words; one this version doesn't know (a newer mapd), or that has no name, is 科技執法. Three at most
    assert {*TICKETS} == {*KINDS} - {"speed", "other"} and {*TICKETS.values()} < {*WORDS}
    for kinds, said in ((["other"], []), (["sonic"], []), ([], []), (["distance", "laneChange"], ["too_close", "lane_change"]),
                        (["redLight", "pedestrian", "turn", "signs", "parking"], ["red_light", "pedestrian", "turn"])):
      assert self._say(TicketAnnouncer(), kinds=kinds) == ["ahead_300", *said, "enforcement"], kinds

  def test_the_same_after_each_other(self):
    # 雪山隧道's eight: once in two minutes. Not a crossing's red light, nor one that's for more
    announcer, tunnel = TicketAnnouncer(), ["distance", "laneChange", "tooSlow"]
    said = [now for n, now in enumerate(range(0, 500, 60)) if self._say(announcer, now=1000. + now, id=10 + n, kinds=tunnel)]
    assert said == [0, 120, 240, 360, 480]
    assert self._say(announcer, now=1490., id=50, kinds=["distance"]) == [] and self._say(announcer, now=1491., id=51, kinds=["distance", "signs"])
    assert all(self._say(announcer, now=1500. + n, id=60 + n) for n in range(5))

  def test_with_the_speed_camera(self):
    # the same place: how far it is was said. Not while the end of a stretch is told of
    ahead = {"ahead": True, "id": 3, "distance": 380.}
    assert self._say(TicketAnnouncer(), cam=ahead) == ["red_light", "enforcement"]
    assert self._say(TicketAnnouncer(), cam=ahead | {"distance": 420.}) == ["ahead_300", "red_light", "enforcement"]
    for left, told in ((3000., True), (360., True), (340., False), (0., False)):  # 25 s at 50 km/h
      assert bool(self._say(TicketAnnouncer(), cam={"inStretch": True, "stretchLeft": left})) == told, left


class TestClips(OpenpilotTestCase):
  def test_as_far_as_warned_of(self):
    assert camera_voice.AHEAD_M[-1] == cameras.ALERT_MAX and camera_voice.AHEAD_M[0] <= cameras.ALERT_MIN

  def test_files(self):
    # what's said is there, and in git, not a Git LFS pointer (.gitattributes): TOP can't push to the LFS server
    files = {f.removesuffix(".wav") for f in os.listdir(SOUNDS) if f.endswith(".wav")}
    assert files == {*WORDS, *TONES}
    for name in files:
      with open(os.path.join(SOUNDS, f"{name}.wav"), "rb") as f:
        header = f.read(44)
      assert header[:4] == b"RIFF" and struct.unpack("<HHI", header[20:28]) == (1, 1, CLIP_RATE), name

  def test_loud_enough(self):
    voice = CameraVoice(SAMPLE_RATE)
    for name, raw in voice.clips.items():
      clip = camera_voice.at_rate(raw, SAMPLE_RATE)
      seconds = len(clip) / SAMPLE_RATE
      assert (0.1 if name in TONES else 0.25) < seconds < (0.85 if name.startswith("count") else 2.6) and 0.3 < abs(clip).max() <= 1., name
      raw = raw / 2**15
      assert abs(seconds - len(raw) / CLIP_RATE) < 1e-6
      assert abs(np.sqrt(np.mean(clip**2)) / np.sqrt(np.mean(raw**2)) - 1.) < 0.05, name  # as loud at the other rate

  def test_for_a_small_speaker(self):
    def heard(clip):  # what it plays well of a voice
      power, hz = abs(np.fft.rfft(clip / 2**15))**2, np.fft.rfftfreq(len(clip), 1 / CLIP_RATE)
      return 10 * np.log10(power[(hz > 500) & (hz < 5000)].sum())
    voice = CameraVoice(SAMPLE_RATE)
    for name, raw in voice.clips.items():
      clip = camera_voice.louder(raw)
      assert clip.dtype == np.int16 and len(clip) == len(raw) and heard(clip) - heard(raw) > 5., name
      assert np.mean(abs(clip.astype(int)) > camera_voice.KNEE * 2**15) < 0.12, name  # not distorted
    silent = np.zeros(CLIP_RATE, dtype=np.int16)
    assert not camera_voice.louder(silent).any()
    assert len(camera_voice.louder(np.full(100, 1000, dtype=np.int16))) == 100

  def test_every_limit(self):
    data = (tw_limits.read_data(tw_limits.SHIPPED_PATH) or {})["cameras"]
    limits = {row[2] for row in [*data["list"], *data["more"]]}
    assert limits <= set(LIMITS), limits - set(LIMITS)


class TestVoice(OpenpilotTestCase):
  def setUp(self):
    self.voice = CameraVoice(SAMPLE_RATE)
    for i, name in enumerate(self.voice.clips):  # each its own constant, half a second
      self.voice.clips[name] = np.full(SAMPLE_RATE // 2, (i + 1) * 100, dtype=np.int16)
    patcher = mock.patch.multiple(camera_voice, louder=lambda samples: samples, at_rate=lambda samples, rate: samples.astype(np.float32) / 2**15)
    patcher.start()
    self.addCleanup(patcher.stop)

  def _name(self, frames):
    return None if frames is None else [*self.voice.clips][round(float(abs(frames).max()) * 2**15 / 100) - 1]

  def _played(self, count=4800, held=False):
    return self._name(self.voice.frames(count, held))

  def test_one_after_another(self):
    assert self._played() is None and not self.voice.playing
    assert self.voice.say(["ahead_600", "camera"], True) and self.voice.playing
    assert [self._played() for _ in range(5)] == ["ahead_600"] * 5
    assert not self.voice.frames(4800, False).any()  # GAP_S
    assert not self.voice.say(["at_300"], False)  # not over what's being said
    assert [self._played() for _ in range(5)] == ["camera"] * 5
    assert round(GAP_S * SAMPLE_RATE) == 4800
    self.voice.frames(4800, False)
    assert self._played() is None and not self.voice.playing
    assert self.voice.say(["at_300"], False) and self._played() == "at_300"
    assert self.voice.say(["passed"], True) and self._played() == "passed"
    self.voice.stop()
    assert self._played() is None

  def test_what_gives_way(self):
    # what else is fined for: not over anything, and the speed camera's words over it
    assert self.voice.say(["ahead_600", "camera"], False)
    assert not self.voice.say(["red_light", "enforcement"], False, minor=True) and self._played() == "ahead_600"
    self.voice.stop()
    assert self.voice.say(["red_light", "enforcement"], False, minor=True) and self._played() == "red_light"
    assert not self.voice.say(["parking", "enforcement"], False, minor=True) and self._played() == "red_light"
    assert self.voice.say(["ahead_600", "camera"], False) and self._played() == "ahead_600"
    assert not self.voice.say(["at_300"], False)  # not over that one

  def test_a_voice_from_before(self):
    # one that hasn't these words: the whole sentence in TOP's own, the others in it still
    voice = CameraVoice(SAMPLE_RATE, {name: np.full(SAMPLE_RATE // 2, 111, dtype=np.int16) for name in WORDS if name not in ("red_light", "enforcement")})
    clips = {name: np.full(SAMPLE_RATE // 2, 222, dtype=np.int16) for name in WORDS}
    voice.clips |= {name: clips[name] for name in ("red_light", "enforcement")}
    with mock.patch.object(camera_voice, "read_clip", clips.__getitem__):
      for names, heard in ((["ahead_300", "red_light", "enforcement"], {222}), (["ahead_300", "camera"], {111})):
        assert voice.say(names, True)
        played = [voice.frames(4800, False) for _ in range(11 * len(names))]
        assert {round(float(abs(f).max()) * 2**15) for f in played if f is not None} - {0} == heard, names

  def test_after_an_alert(self):
    # the clip it cut into is said whole after it
    self.voice.say(["ahead_600", "camera"], True)
    for _ in range(8):
      self.voice.frames(4800, False)
    for _ in range(10):
      assert self._played(held=True) is None and self.voice.playing
    assert [self._played() for _ in range(5)] == ["camera"] * 5
    # and not at all when it's long after
    self.voice.say(["ahead_600"], True)
    for _ in range(int(HOLD_S / 0.1) + 1):
      self.voice.frames(4800, True)
    assert not self.voice.playing

  def test_lost(self):
    # what an alert held for too long: whose it was is called for once, and not when something else is said meanwhile
    undo = mock.Mock()
    for names, lost in (([], True), (["at_300"], False)):
      self.voice.say(["ahead_600"], True, undo=undo)
      for _ in range(int(HOLD_S / 0.1) + 1):
        self.voice.frames(4800, True)
      if names:
        self.voice.say(names, True)
      assert (self.voice.lost is undo) == lost and not undo.called

  def test_other_languages(self):
    self.voice.words = False
    for names, played in ((["ahead_600", "camera", "limit_70"], "fast"), (["passed", "stretch"], "passed"), (["stretch_fast"], "fast"), (["at_300"], None),
                          (["passed", "ahead_600", "average", "limit_70"], "passed"), (["fast"], "fast"), (["ahead_600", "mobile"], "fast"),
                          (["ahead_300", "red_light", "enforcement"], "fast")):
      self.voice.stop()
      # nothing to say of it is no reason to come with it again
      assert self.voice.say(names, True) and self.voice.playing == (played is not None) and self._played() == played, names


class TestSoundd(OpenpilotTestCase):
  def _sm(self, speed=20., alive=True, offset=0., tickets=None, **kw):
    services = {"liveMapDataTOP": SimpleNamespace(speedCamera=camera(**kw), enforcement=ticket(**tickets or {})),
                "carState": SimpleNamespace(vEgo=speed - 1., vEgoCluster=speed),
                "longitudinalPlanTOP": SimpleNamespace(speedLimit=SimpleNamespace(resolver=SimpleNamespace(speedLimitOffset=offset)))}

    class SM(dict):
      updated = {"liveMapDataTOP": True}
      alive = {"carState": True, "longitudinalPlanTOP": True}
    sm = SM(services)
    sm.alive = dict.fromkeys(sm.alive, alive)
    return sm

  def test_with_alerts(self):
    params = Params()
    params.put("LanguageSetting", "zh-CHT", block=True)
    params.put_bool("SpeedCameraVoice", bool(params.get_default_value("SpeedCameraVoice")), block=True)  # as manager does
    s = Soundd()
    assert s.camera_voice_on and s.camera_voice.words
    s.current_volume = 0.5
    s.update_camera_voice(self._sm(ahead=True, id=3, limit=70 * KPH, distance=560.), 100.)
    assert s.camera_voice.playing
    data = s.get_sound_data(4096)
    assert data.any() and abs(data).max() <= sound_volume.CAMERA_LEAST
    # an alert's sound first; one that's played once is over before the alert is
    s.update_alert(AudibleAlert.prompt)
    prompt = s.loaded_sounds[AudibleAlert.prompt]
    np.testing.assert_allclose(s.get_sound_data(4096), prompt[:4096] * 0.5)
    while s.alert_sounds():
      s.get_sound_data(4096)
    assert s.current_alert == AudibleAlert.prompt and s.camera_voice.playing
    clip = camera_voice.at_rate(camera_voice.louder(s.camera_voice.clips["ahead_500"]), SAMPLE_RATE)
    np.testing.assert_allclose(s.get_sound_data(4096), clip[:4096] * sound_volume.CAMERA_LEAST)  # understood in a quiet car, unlike the alerts
    s.current_volume = 0.9  # and as loud as they are in a noisy one
    np.testing.assert_allclose(s.get_sound_data(4096), clip[4096:8192] * 0.9)
    # nothing over one that goes on
    s.update_alert(AudibleAlert.warningImmediateUser)
    for _ in range(100):
      s.get_sound_data(4096)
    assert s.alert_sounds() and not s.camera_voice.playing

  def test_settings(self):
    params = Params()
    params.put_bool("SpeedCameraVoice", False, block=True)
    params.put("LanguageSetting", "en", block=True)
    s = Soundd()
    ahead = {"ahead": True, "id": 3, "limit": 70 * KPH, "distance": 560.}
    s.update_camera_voice(self._sm(**ahead), 100.)
    assert not s.camera_voice_on and not s.camera_voice.playing and not s.camera_voice.words
    # turned on on the way: told of it then, and once
    params.put_bool("SpeedCameraVoice", True, block=True)
    s.update_camera_voice_settings()
    s.update_camera_voice(self._sm(**ahead), 101.)
    assert s.camera_voice.playing
    s.camera_voice.stop()
    s.update_camera_voice(self._sm(**ahead), 101.2)
    s.update_camera_voice(self._sm(**ahead | {"distance": 290.}), 102.)
    assert not s.camera_voice.playing  # no words
    s.update_camera_voice(self._sm(passedId=3), 103.)
    assert s.camera_voice.playing

  def test_what_else_is_fined_for(self):
    params = Params()
    params.put("LanguageSetting", "zh-CHT", block=True)
    params.put_bool("SpeedCameraVoice", True, block=True)
    s = Soundd()
    red = {"ahead": True, "id": 7, "distance": 347., "kinds": ["redLight"]}
    ahead = {"ahead": True, "id": 3, "limit": 70 * KPH, "distance": 560.}
    # the speed camera's words first; when they're said, it's this one's turn. Once
    s.update_camera_voice(self._sm(tickets=red, **ahead), 100.)
    assert s.camera_voice.playing and not s.camera_voice.minor and s.ticket_announcer.id == 0
    s.camera_voice.stop()
    s.update_camera_voice(self._sm(tickets=red, **ahead), 104.)
    assert s.camera_voice.playing and s.camera_voice.minor and s.ticket_announcer.id == 7
    s.camera_voice.stop()
    s.update_camera_voice(self._sm(tickets=red, **ahead), 105.)
    assert not s.camera_voice.playing
    # turned on on the way: told of it then
    s.camera_voice_on = False
    s.update_camera_voice(self._sm(tickets=red | {"id": 9}), 106.)
    assert not s.camera_voice.playing
    s.camera_voice_on = True
    s.update_camera_voice(self._sm(tickets=red | {"id": 9}), 107.)
    assert s.camera_voice.playing and s.ticket_announcer.id == 9

  def _said(self, say):
    """the clips of what's said since it was asked for last"""
    said = say.call_args.args[0] if say.called else None
    say.reset_mock()
    return said

  def test_turned_up_from_nothing(self):
    # at volume 0 nothing is heard, nor counted as told: turned up, told of what's ahead then
    params = Params()
    params.put("LanguageSetting", "zh-CHT", block=True)
    params.put_bool("SpeedCameraVoice", True, block=True)
    ahead, ticket = {"ahead": True, "id": 3, "limit": 70 * KPH}, {"ahead": True, "id": 7, "kinds": ["redLight"]}
    for sm, said in ((lambda m: self._sm(**ahead, distance=m), ["ahead_400", "camera", "limit_70"]),
                     (lambda m: self._sm(tickets=ticket | {"distance": m}), ["ahead_400", "red_light", "enforcement"])):
      s = Soundd()
      s.camera_percent = 0
      with mock.patch.object(s.camera_voice, "say", return_value=True) as say:
        s.update_camera_voice(self._sm(), 99.)
        s.update_camera_voice(sm(560.), 100.)
        assert self._said(say) is None
        s.camera_percent = 50
        s.update_camera_voice(sm(430.), 101.)
        assert self._said(say) == said

  def test_a_stretch_whose_limit_isnt_known(self):
    # its average isn't too high then
    stretch = {"inStretch": True, "stretchLength": 3000., "stretchAverage": 80 * KPH}
    for limit, fast, last in ((70., ["stretch_fast"], ["average_is", "kph_80", "slow"]), (0., None, ["average_is", "kph_80"])):
      s = Soundd()
      s.camera_voice_on, s.camera_percent = True, 50
      with mock.patch.object(s.camera_voice, "say", return_value=True) as say:
        for left, said in ((1500., fast), (890., last)):
          s.update_camera_voice(self._sm(**stretch, stretchLimit=limit * KPH, stretchLeft=left), 100. + (1500. - left) / 20.)
          assert self._said(say) == said, (limit, left)

  def test_turned_on_in_a_stretch(self):
    # not told that it starts, but at once that the average is too high. Nor that it ended while it was off, nor what was passed then
    stretch = {"inStretch": True, "stretchLimit": 70 * KPH, "stretchLength": 3000., "stretchLeft": 1500., "passedId": 3}
    for average, said in ((80., ["stretch_fast"]), (60., None)):
      s = Soundd()
      s.camera_voice_on = False
      s.update_camera_voice(self._sm(), 99.)
      s.camera_voice_on = True
      with mock.patch.object(s.camera_voice, "say", return_value=True) as say:
        s.update_camera_voice(self._sm(**stretch, stretchAverage=average * KPH), 100.)
        assert self._said(say) == said, average
        s.update_camera_voice(self._sm(**stretch | {"stretchLeft": 50.}), 130.)
        say.reset_mock()
        s.camera_voice_on = False
        s.update_camera_voice(self._sm(passedId=3), 131.)
        s.camera_voice_on = True
        s.update_camera_voice(self._sm(passedId=5), 132.)
        assert self._said(say) is None

  def test_what_had_to_wait(self):
    # something else is being said when it's its turn: as soon as that's over, if it's still true
    params = Params()
    params.put("LanguageSetting", "zh-CHT", block=True)
    params.put_bool("SpeedCameraVoice", True, block=True)
    near = {"ahead": True, "id": 3, "limit": 70 * KPH}
    stretch = {"inStretch": True, "stretchLimit": 70 * KPH, "stretchLength": 3000., "stretchAverage": 80 * KPH}
    for start, wait, then, said in (
      (near | {"distance": 560.}, near | {"distance": 299.}, near | {"distance": 270.}, ["at_300"]),
      (near | {"distance": 560.}, near | {"distance": 299.}, near | {"distance": 250.}, None),  # not three hundred any more
      (near | {"distance": 560.}, near | {"distance": 299.}, near | {"distance": 99.}, ["at_100"]),
      (near | {"distance": 560., "speed": 22.}, near | {"distance": 440., "speed": 22.}, near | {"distance": 420., "speed": 22.}, ["fast"]),
      (near | {"distance": 560., "speed": 20.}, near | {"distance": 440., "speed": 22.}, near | {"distance": 420., "speed": 22.}, ["slow"]),
      (stretch | {"stretchLeft": 2900.}, stretch | {"stretchLeft": 1500.}, stretch | {"stretchLeft": 1400.}, ["stretch_fast"])):
      s = Soundd()
      s.update_camera_voice(self._sm(), 99.)
      s.update_camera_voice(self._sm(**start), 100.)
      assert s.camera_voice.playing
      s.update_camera_voice(self._sm(**wait), 120.)
      s.update_camera_voice(self._sm(**wait), 120.2)
      s.camera_voice.stop()
      with mock.patch.object(s.camera_voice, "say", return_value=True) as say:
        for t in (121., 121.2):
          s.update_camera_voice(self._sm(**then), t)
          assert self._said(say) == (said if t == 121. else None), (wait, then)

  def test_cut_short(self):
    # by the speed camera's words: said again after them, unless all that matters of it was heard
    params = Params()
    params.put("LanguageSetting", "zh-CHT", block=True)
    params.put_bool("SpeedCameraVoice", True, block=True)
    red, ahead = {"ahead": True, "id": 7, "kinds": ["redLight"]}, {"ahead": True, "id": 3, "limit": 70 * KPH}
    for heard, again in ((0., True), (0.5, True), (0.99, False)):
      s = Soundd()
      s.update_camera_voice(self._sm(), 99.)
      s.update_camera_voice(self._sm(tickets=red | {"distance": 640.}), 100.)
      assert s.camera_voice._playing is not None
      sound = s.camera_voice._playing[0]
      s.camera_voice.frames(int(heard * len(sound)), False)
      s.update_camera_voice(self._sm(tickets=red | {"distance": 620.}, **ahead, distance=900.), 101.)
      assert s.camera_voice.playing and not s.camera_voice.minor and s.ticket_announcer.id == (0 if again else 7), heard
      s.camera_voice.stop()
      s.update_camera_voice(self._sm(tickets=red | {"distance": 540.}, **ahead, distance=820.), 105.)
      assert s.camera_voice.playing == again and s.ticket_announcer.id == 7, heard

  def test_an_alert_instead(self):
    # what an alert held for too long is told after it, as it is by then
    params = Params()
    params.put("LanguageSetting", "zh-CHT", block=True)
    params.put_bool("SpeedCameraVoice", True, block=True)
    red = {"ahead": True, "id": 7, "kinds": ["redLight"]}
    near, mobile = {"ahead": True, "id": 3, "limit": 70 * KPH}, {"ahead": True, "id": 4, "mobile": True}
    stretch = {"inStretch": True, "stretchLimit": 70 * KPH, "stretchLength": 3000.}
    average = stretch | {"stretchAverage": 80 * KPH}
    for first, then, said in (
      (near | {"distance": 560.}, near | {"distance": 430.}, ["ahead_400", "camera", "limit_70"]),
      (mobile | {"distance": 560.}, mobile | {"distance": 430.}, ["ahead_400", "mobile"]),
      (stretch | {"stretchLeft": 2990.}, stretch | {"stretchLeft": 2900.}, ["stretch"]),
      (average | {"stretchLeft": 890.}, average | {"stretchLeft": 810.}, ["average_is", "kph_80", "slow"]),
      (average | {"stretchLeft": 890.}, average | {"stretchLeft": 250.}, None),  # the countdown comes
      (near | {"distance": 560.}, {"passedId": 3}, ["passed"]),
      ({"tickets": red | {"distance": 340.}}, {"tickets": red | {"distance": 210.}}, ["ahead_200", "red_light", "enforcement"]),
      ({"tickets": red | {"distance": 340., "kinds": ["distance"]}}, {"tickets": red | {"distance": 210., "kinds": ["distance"]}},
       ["ahead_200", "too_close", "enforcement"]),
      ({"tickets": red | {"distance": 340.}}, {}, None)):
      s = Soundd()
      s.update_camera_voice(self._sm(**(first if "stretchAverage" in first else {})), 99.)
      s.update_camera_voice(self._sm(**first), 100.)
      assert s.camera_voice.playing
      s.update_alert(AudibleAlert.warningImmediateUser)
      while s.camera_voice.playing:
        s.get_sound_data(4096)
      with mock.patch.object(s.camera_voice, "say", return_value=True) as say:
        for t in (104., 104.2):
          s.update_camera_voice(self._sm(**then), t)
          assert self._said(say) == (said if t == 104. else None), (first, then)
      # one that was heard isn't told again
      s = Soundd()
      s.update_camera_voice(self._sm(), 99.)
      s.update_camera_voice(self._sm(**first), 100.)
      while s.camera_voice.playing:
        s.get_sound_data(4096)
      assert s.camera_voice.lost is None

  def test_speed(self):
    # the dash's, with the offset set for limits; none of a service that stopped
    s = Soundd()
    for speed, kw, said in ((65.5, {}, "slow"), (65.5, {"offset": 3.}, "limit_60"), (65.5, {"alive": False}, "limit_60"), (62., {"offset": -3.}, "limit_60")):
      s.camera_announcer = CameraAnnouncer()
      s.camera_voice_on = True
      with mock.patch.object(s.camera_voice, "say") as say:
        s.update_camera_voice(self._sm(speed=speed * KPH, ahead=True, id=3, limit=60 * KPH, distance=460., **kw), 100.)
      assert say.call_args.args[0][-1] == said, kw
    sm = self._sm(ahead=True, id=5, limit=60 * KPH, distance=560.)
    sm.updated = {"liveMapDataTOP": False}
    with mock.patch.object(s.camera_voice, "say") as say:
      s.update_camera_voice(sm, 101.)
    assert not say.called
