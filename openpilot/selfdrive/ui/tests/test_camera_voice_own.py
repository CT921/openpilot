"""TOP: the speed camera's words in the phone's voice (camera_voice_own.py): the sentences, what an engine's WAV file becomes, and soundd with it"""
import os
import struct
from unittest import mock

import numpy as np

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui import camera_voice_own as own
from openpilot.selfdrive.ui.camera_voice import CLIP_RATE, TICKET, TICKETS, TONES, WORDS, CameraVoice
from openpilot.selfdrive.ui.soundd import SAMPLE_RATE, Soundd


def wav(seconds: float, rate: int = CLIP_RATE, hz: float = 440., loud: float = 0.3, channels: int = 1, quiet: float = 0.25, size: int | None = None,
        bits: int = 16, form: int = 1, extra: bytes = b"") -> bytes:
  """a sound with silence before and after it (quiet: s), as a phone's engine writes one. size: what the header says of it, wrong"""
  t = np.arange(int(seconds * rate)) / rate
  x = loud * np.sin(2 * np.pi * hz * t) * ((t >= quiet) & (t < seconds - quiet))
  data = np.repeat((x * 32767).astype("<i2"), channels).tobytes()
  head = struct.pack("<4sIHHIIHH", b"fmt ", 16, form, channels, rate, rate * channels * bits // 8, channels * bits // 8, bits)
  body = b"WAVE" + head + extra + b"data" + struct.pack("<I", len(data) if size is None else size) + data
  return b"RIFF" + struct.pack("<I", len(body)) + body


def loudness(clip: np.ndarray) -> float:
  return float(np.sqrt(np.mean((clip[1000:-2000].astype(float) / 2**15)**2)))


def pitch(clip: np.ndarray, rate: int) -> float:
  spectrum = abs(np.fft.rfft(clip * np.hanning(len(clip))))
  return float(spectrum.argmax() * rate / len(clip))


class TestSentences(OpenpilotTestCase):
  def test_each_clip(self):
    said = own.sentences()
    assert {*said} == {*WORDS} and len({*said.values()}) == len(said)
    for name, text in (("ahead_200", "前方兩百公尺，"), ("ahead_900", "前方九百公尺，"), ("ahead_1000", "前方一公里，"), ("ahead_1100", "前方一點一公里，"),
                       ("ahead_1900", "前方一點九公里，"), ("ahead_2000", "前方兩公里，"), ("limit_25", "限速二十五公里。"), ("limit_90", "限速九十公里。"),
                       ("limit_100", "限速一百公里。"), ("limit_110", "限速一百一十公里。"), ("at_1000", "一公里。"), ("at_100", "一百公尺。"),
                       ("kph_20", "二十公里。"), ("kph_72", "七十二公里。"), ("kph_102", "一百零二公里。"), ("kph_111", "一百一十一公里。"),
                       ("count_10", "十。"), ("count_2", "二。")):
      assert said[name] == text, name
    assert own.sentences()["mobile"] == "常有移動測速，"
    assert own.sample() == "前方五百公尺，測速照相，限速七十公里。"


class TestPrepare(OpenpilotTestCase):
  def test_rates(self):
    # what's heard of it, as loud and as high as it was
    for rate in (16000, 22050, 24000, 44100, 48000):
      for channels in (1, 2):
        clip = own.prepare(wav(1.5, rate, channels=channels))
        assert clip.dtype == np.int16 and abs(len(clip) / CLIP_RATE - 1.07) < 0.03, rate  # 1 s, and a little before and after
        assert abs(pitch(clip, CLIP_RATE) - 440.) < 2. and 0.14 < loudness(clip) < 0.18, (rate, loudness(clip))

  def test_nothing_folded_back(self):
    # 15 kHz isn't in a clip: not heard as another tone
    t = np.arange(48000) / 48000
    down = own._resample((0.5 * np.sin(2 * np.pi * 15000 * t)).astype(np.float32), 48000)
    assert abs(len(down) - CLIP_RATE) <= 1 and abs(down[100:-100]).max() < 0.02
    up = own._resample((0.5 * np.sin(2 * np.pi * 6000 * np.arange(16000) / 16000)).astype(np.float32), 16000)
    assert abs(abs(up[100:-100]).max() - 0.5) < 0.02
    spectrum = abs(np.fft.rfft(up * np.hanning(len(up))))
    assert spectrum[9000:].max() < 0.01 * spectrum.max()

  def test_as_loud_as_the_others(self):
    built_in = np.median([loudness(c) for name, c in CameraVoice(CLIP_RATE).clips.items() if name in WORDS])
    for loud in (0.02, 0.2, 0.99):
      clip = own.prepare(wav(1.5, loud=loud))
      assert 0.7 < loudness(clip) / built_in < 2. and abs(clip.astype(int)).max() <= 0.95 * 2**15, loud

  def test_headers(self):
    # a size that isn't so, a chunk before the sound, the longer form
    whole = own.prepare(wav(1.))
    for data in (wav(1., size=0), wav(1., size=0xFFFFFFFF), wav(1., extra=b"LIST" + struct.pack("<I", 3) + b"abc\0"), wav(1., form=0xFFFE)):
      np.testing.assert_array_equal(own.prepare(data), whole)
    odd = wav(1.) + b"\1"
    np.testing.assert_array_equal(own.prepare(odd), whole)

  def test_refused(self):
    sound = wav(1.)
    for data, why in ((b"", "not a WAV"), (b"ID3" + bytes(100), "not a WAV"), (sound[:36], "no sound"), (sound[:12] + sound[36:], "no sound"),
                      (wav(1., bits=8), "8 bit"), (wav(1., form=3), "format 3"), (wav(1., channels=6), "6 channels"), (wav(1., rate=4000), "4000 Hz"),
                      (wav(1., rate=96000), "96000 Hz"), (wav(8.5), "8.5 s"), (wav(1., loud=0.), "silent"), (wav(0.1, quiet=0.), "silent"),
                      (sound[:44], "silent"), (wav(1., loud=0.005), "silent")):
      with self.assertRaisesRegex(ValueError, why):
        own.prepare(data)


class TestKept(OpenpilotTestCase):
  def setUp(self):
    self.addCleanup(own.remove)
    self.clips = {name: own.prepare(wav(1., hz=300 + 10 * i)) for i, name in enumerate(WORDS)}  # each its own

  def test_soundd_takes_it(self):
    assert own.load() is None
    built_in = Soundd().camera_voice.clips
    own.save(self.clips, "cmn-tw-x-ctc-local")
    label, kept = own.load() or ("", {})
    assert label == "cmn-tw-x-ctc-local" and {*kept} == {*WORDS}
    assert os.listdir(os.path.dirname(own.own_path())).count("camera_voice.npz") == 1
    assert not [f for f in os.listdir(os.path.dirname(own.own_path())) if f.startswith(".camera_voice")]
    voice = Soundd().camera_voice
    for name in WORDS:
      np.testing.assert_array_equal(voice.clips[name], self.clips[name])
    for name in TONES:
      np.testing.assert_array_equal(voice.clips[name], built_in[name])
    own.remove()
    np.testing.assert_array_equal(Soundd().camera_voice.clips["camera"], built_in["camera"])

  def test_all_or_none(self):
    # a TOP since then says more, or the file is damaged: TOP's own clips, and soundd starts
    built_in = CameraVoice(SAMPLE_RATE).clips["camera"]
    own.save(self.clips, "x")
    with mock.patch.object(own, "WORDS", (*WORDS, "one_more")):
      assert own.load() == ("x", {})
      np.testing.assert_array_equal(Soundd().camera_voice.clips["camera"], built_in)
    # but not one made before there were mobile ones: it says 測速照相 for them, all in the one voice
    own.save(self.clips, "x")
    assert own.missing((own.load() or ("", {}))[1]) == []
    with mock.patch.object(own, "WORDS", tuple(name for name in WORDS if name != "mobile")):
      own.save(self.clips, "x")
    label, clips = own.load() or ("", {})
    assert label == "x" and {*clips} == {*WORDS} and own.missing(clips) == ["mobile"] and own.missing({}) == []
    np.testing.assert_array_equal(clips["mobile"], self.clips["camera"])
    with mock.patch.object(own, "WORDS", tuple(name for name in WORDS if name not in ("mobile", "camera"))):
      own.save(self.clips, "x")
    assert own.load() == ("x", {})
    # nor one from before what else is fined for: those sentences are TOP's own, whole
    with mock.patch.object(own, "WORDS", tuple(name for name in WORDS if name not in own.SINCE)):
      own.save({name: clip for name, clip in self.clips.items() if name not in own.SINCE}, "x")
    label, clips = own.load() or ("", {})
    assert label == "x" and {*clips} == {*WORDS} - own.SINCE and {*own.missing(clips)} == own.SINCE == {*TICKETS.values(), TICKET}
    voice = Soundd().camera_voice
    np.testing.assert_array_equal(voice.clips["camera"], self.clips["camera"])
    np.testing.assert_array_equal(voice.clips["red_light"], CameraVoice(SAMPLE_RATE).clips["red_light"])
    assert voice.not_own == own.SINCE
    slow = self.clips["slow"]
    for bad in (slow.astype(np.float32), slow.reshape(1, -1), np.zeros(10, dtype=np.int16), np.zeros(CLIP_RATE * 9, dtype=np.int16)):
      own.save(self.clips | {"slow": bad}, "x")
      assert own.load() == ("x", {})
    own.save(self.clips, "x")
    with open(own.own_path(), "rb") as f:
      whole = f.read()
    for data in (b"", b"x" * 1000, whole[:len(whole) // 2], whole[:20000] + bytes(20000) + whole[40000:]):
      with open(own.own_path(), "wb") as f:
        f.write(data)
      assert own.load() == ("", {}), len(data)
      np.testing.assert_array_equal(Soundd().camera_voice.clips["camera"], built_in)

  def test_not_saved_halfway(self):
    own.save(self.clips, "first")
    with self.assertRaises(KeyError):
      own.save({k: v for k, v in self.clips.items() if k != "slow"}, "second")
    with mock.patch.object(own.os, "replace", side_effect=OSError), self.assertRaises(OSError):
      own.save(self.clips, "second")
    label, clips = own.load() or ("", {})
    assert label == "first" and clips
    assert [f for f in os.listdir(os.path.dirname(own.own_path())) if "camera_voice" in f] == ["camera_voice.npz"]
    own.save(self.clips, "很長" * 100)
    assert len((own.load() or ("", {}))[0]) == own.MAX_LABEL
