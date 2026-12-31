"""TOP: the opview app's live view: only what it draws is sent, the encoder runs only with one watching, and another camera
comes on the same connection"""
import asyncio
import json
import math
import random
import uuid
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from openpilot.cereal import log, messaging
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.manager import process_config
from openpilot.system.webrtc import webrtcd
from openpilot.system.webrtc.device import messaging as proxies
from openpilot.system.webrtc.device import video
from openpilot.system.webrtc.webrtcd import ServerState, follow_watching, handle_get_stream
from openpilot.top.system.opview_api.stream import CAMERA_SWITCHED, DISPLAY_FIELDS, Watching, message_for_display

# what topview reads (its lib/selfdrive/ui/ui_state.dart and lib/top/onroad), by the names here
APP_READS = {
  "carState": ["vEgo", "vEgoCluster", "vCruiseCluster", "brakeLights", "leftBlinker", "rightBlinker", "leftBlindspot", "rightBlindspot"],
  "carControl": ["cruiseControl.override"],
  "radarState": [f"{lead}.{f}" for lead in ("leadOne", "leadTwo") for f in ("present", "dRel", "vRel", "yRel")],
  "longitudinalPlan": ["allowThrottle"],
  "deviceState": ["deviceType", "started"],
  "narrowRoadCameraState": ["sensor"],
  "topControlsState": ["alkaActive"],
  "longitudinalPlanTOP": ["accelPersonality", "speedLimit.assist.state", "speedLimit.assist.active"] +
                         [f"speedLimit.resolver.{f}" for f in ("speedLimit", "speedLimitLast", "speedLimitOffset", "speedLimitFinalLast",
                                                               "speedLimitValid", "speedLimitLastValid", "source")] +
                         [f"smartCruiseControl.{c}.{f}" for c in ("vision", "map", "nav") for f in ("enabled", "active", "state")],
}


def fill(builder):
  """every value of a struct something else than its default"""
  for i, (name, field) in enumerate(builder.schema.fields.items()):
    if name in builder.schema.union_fields:
      continue
    if field.proto.which() == "group":
      continue
    kind = field.proto.slot.type.which()
    if kind in ("float32", "float64"):
      setattr(builder, name, (i + 1) / 7)
    elif kind == "bool":
      setattr(builder, name, True)
    elif kind == "enum":
      setattr(builder, name, 1)
    elif kind.startswith(("int", "uint")):
      setattr(builder, name, i + 1)
    elif kind == "struct":
      fill(builder.init(name))


def fields(struct, spec, path=""):
  for name, inner in spec.items():
    if inner is None:
      yield path + name, struct.fields[name].proto.slot.type.which()
    else:
      yield from fields(struct.fields[name].schema, inner, f"{path}{name}.")


def full(service):
  msg = messaging.new_message(service)
  fill(getattr(msg, service))
  return getattr(msg.as_reader(), service)


class TestDisplayFields(OpenpilotTestCase):
  def _same(self, picked, whole, spec):
    assert set(picked) == set(spec)
    for name, inner in spec.items():
      if inner is not None:
        self._same(picked[name], whole[name], inner)
      elif isinstance(picked[name], float):
        # the Float32 to 7 digits
        assert math.isclose(picked[name], whole[name], rel_tol=1e-6) and len(str(picked[name])) <= 10, name
      else:
        assert picked[name] == whole[name] and type(picked[name]) is type(whole[name]), name

  def test_as_the_whole_message(self):
    for service, spec in DISPLAY_FIELDS.items():
      msg = full(service)
      picked = message_for_display(service, msg)
      if not spec:
        assert picked is None
        continue
      self._same(picked, msg.to_dict(), spec)
      assert len(json.dumps(picked)) < 0.7 * len(json.dumps(msg.to_dict())), service

  def test_what_the_app_reads(self):
    for service, names in APP_READS.items():
      kinds = dict(fields(log.Event.schema.fields[service].schema, DISPLAY_FIELDS[service]))
      assert set(names) <= set(kinds), service
    # 7 digits are about all a Float32 has, not a Float64
    assert all(kind in ("float32", "bool", "enum") or kind.startswith(("int", "uint")) for service, spec in DISPLAY_FIELDS.items()
               for _, kind in fields(log.Event.schema.fields[service].schema, spec))
    assert "vCruiseDEPRECATED" not in log.ControlsState.schema.fields  # all the app has from controlsState

  def test_others_in_full(self):
    for service in ("selfdriveState", "liveMapDataTOP", "navInstruction", "extrinsicsCalibration"):
      msg = full(service)
      assert message_for_display(service, msg) == msg.to_dict()
    assert set(message_for_display("modelV2", messaging.new_message("modelV2").as_reader().modelV2) or {}) >= {"position", "laneLines", "leadsV3"}

  def test_nan(self):
    msg = messaging.new_message("carState")
    msg.carState.vEgo = float("nan")
    assert math.isnan((message_for_display("carState", msg.as_reader().carState) or {})["vEgo"])

  def test_only_for_the_app(self):
    # the opview app's sessions, not comma connect's
    services = ["carState", "controlsState", "selfdriveState"]
    msgs = [messaging.new_message(s).as_reader() for s in services]
    sizes = {}
    for display in (True, False):
      channel = mock.Mock(is_open=lambda: True, buffered_amount=lambda: 0)
      proxy = proxies.CerealOutgoingMessageProxy(services, display=display)
      proxy.add_channel(channel)
      with mock.patch.object(messaging.SubMaster, "update", lambda sm, timeout: sm.update_msgs(0, msgs)):
        proxy.update()
      sent = {json.loads(m)["type"]: m for m in (c.args[0] for c in channel.send.call_args_list)}
      assert set(sent) == set(services) - ({"controlsState"} if display else set())
      assert (b": " in sent["carState"]) != display
      assert json.loads(sent["selfdriveState"])["data"] == msgs[2].selfdriveState.to_dict()
      sizes[display] = len(sent["carState"])
      if not display:
        assert json.loads(sent["carState"])["data"] == msgs[0].carState.to_dict()
    assert sizes[True] < sizes[False] / 2


class TestWatching(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.params = Params()
    # written at once: the app's doesn't wait for it
    self.written = mock.Mock(get_bool=self.params.get_bool, put_bool=mock.Mock(side_effect=lambda key, on: self.params.put_bool(key, on, block=True)))
    self.now = 1000.
    patcher = mock.patch("openpilot.top.system.opview_api.stream.time", SimpleNamespace(monotonic=lambda: self.now))
    patcher.start()
    self.addCleanup(patcher.stop)

  def _on(self):
    return self.params.get_bool("OpviewWatching")

  def _session(self, lan=True, done=False):
    return SimpleNamespace(lan=lan, shows_video=True, run_task=SimpleNamespace(done=lambda: done))

  def test_for_a_while_after(self):
    state = cast(Any, ServerState())
    follow_watching(state)  # without webrtcd_thread's
    self.params.put_bool("OpviewWatching", True, block=True)  # webrtcd crashed with one watching
    state.watching = Watching(self.written)
    follow_watching(state)
    assert not self._on()
    for session in (self._session(lan=False), self._session(done=True), SimpleNamespace(lan=True, shows_video=True, run_task=None)):
      state.streams["other"] = session  # comma connect's (IsLiveStreaming is for it), one that ended, one that didn't start
      follow_watching(state)
      assert not self._on()
    state.streams["app"] = self._session()
    follow_watching(state)
    assert self._on()
    self.now += 3600.
    follow_watching(state)
    assert self._on()
    state.streams.clear()
    for dt, on in ((1., True), (Watching.LINGER - 2., True), (1., False), (1., False)):
      self.now += dt
      follow_watching(state)
      assert self._on() == on
    state.streams["app"] = self._session()
    follow_watching(state)
    assert self._on()

  def test_behind_another_app(self):
    # connected for its reminders, without the pictures: the encoder stops as with nobody there, and starts when it's back
    state = cast(Any, ServerState())
    state.watching = Watching(self.written)
    session = state.streams["app"] = self._session()
    follow_watching(state)
    session.shows_video = False
    for dt, on in ((1., True), (Watching.LINGER - 2., True), (1., False), (3600., False)):
      self.now += dt
      follow_watching(state)
      assert self._on() == on
    session.shows_video = True
    follow_watching(state)
    assert self._on()

  def test_written_when_it_changes(self):
    watching = Watching(self.written)
    for on in (True, True, True, False):
      watching.update(on)
      self.now += 1.
    self.written.put_bool.assert_called_once_with("OpviewWatching", True)

  def test_encoder(self):
    encoder = process_config.managed_processes["stream_encoderd"]
    CP = SimpleNamespace(notCar=False)
    for started, opview, watching, livestream, runs in ((True, True, True, False, True), (True, True, False, False, False), (True, False, True, False, False),
                                                        (False, True, True, False, False), (True, True, False, True, True), (False, False, False, True, True)):
      for key, value in (("dp_dev_opview", opview), ("OpviewWatching", watching), ("IsLiveStreaming", livestream)):
        self.params.put_bool(key, value, block=True)
      assert bool(encoder.should_run(started, self.params, CP)) == runs, (started, opview, watching, livestream)
    # a body's as before
    assert encoder.should_run(True, self.params, SimpleNamespace(notCar=True))

  def test_from_the_request_on(self):
    # the encoder starts while the session's made. Not for comma connect's
    made = []

    class Session:
      def __init__(self, body, lan_address=None):
        made.append(on())
        self.identifier, self.lan, self.stream, self.video_enabled = str(uuid.uuid4()), lan_address is not None, mock.Mock(), True

      async def get_answer(self):
        return SimpleNamespace(sdp="v=0", type="answer")

      def start(self):
        self.run_task = asyncio.get_running_loop().create_task(asyncio.sleep(3600))

      async def stop(self):
        self.run_task.cancel()

    on = self._on
    body = json.dumps({"sdp": "v=0", "cameras": ["road"]}).encode()

    async def run():
      state = ServerState()
      state.watching = Watching(self.written)
      for address in (None, "192.168.43.1"):
        assert (await handle_get_stream(state, body, "application/json", address))[0] == 200
      first, second = made_sessions
      # what the first one's app gets as the second connects: topview looks for this text's start and stays off, instead of
      # taking the live view back
      assert first.stream.get_messaging_channel().send.call_args.args[0].startswith(
        '{"type": "disconnect", "data": "Another device has connected')
      assert not second.stream.get_messaging_channel().send.called
      await second.stop()

    made_sessions = []

    def make(*args):
      made_sessions.append(Session(*args))
      return made_sessions[-1]

    with mock.patch.object(webrtcd, "StreamSession", make):
      asyncio.run(run())
    assert made == [False, True]


class TestCameraSwitch(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.queue: list = []
    patches = (mock.patch.object(video.messaging, "sub_sock", side_effect=lambda service, conflate: service),
               mock.patch.object(video.messaging, "recv_one_or_none", side_effect=lambda sock: self.queue.pop(0) if self.queue else None))
    for patch in patches:
      patch.start()
      self.addCleanup(patch.stop)
    self.track = cast(Any, video.LiveStreamVideoStreamTrack("road"))
    self.track.params = mock.Mock()

  def _frame(self, service, data, keyframe=False):
    msg = messaging.new_message(service)
    encode = getattr(msg, service)
    encode.data = data
    encode.idx.flags = video.V4L2_BUF_FLAG_KEYFRAME if keyframe else 0
    return msg.as_reader()

  def _next(self):
    async def recv():
      return bytes(await asyncio.wait_for(self.track.recv(), 1.))
    return asyncio.run(recv())

  def test_from_its_keyframe_on(self):
    road, wide = "livestreamNarrowRoadEncodeData", "livestreamWideRoadEncodeData"
    self.queue += [self._frame(road, b"r0", True), self._frame(road, b"r1")]
    assert [self._next(), self._next()] == [b"r0", b"r1"]
    self.track.params.reset_mock()
    switched = mock.Mock()
    self.track.switch_camera("wideRoad", switched)
    assert self.track._sock == wide
    assert self.track.params.put.call_args.args == ("LivestreamRequestKeyframe", True)  # asked for
    self.queue += [self._frame(wide, b"w1"), self._frame(wide, b"w2"), self._frame(wide, b"w3", True), self._frame(wide, b"w4")]
    assert not switched.called
    assert self._next() == b"w3"
    switched.assert_called_once_with()
    assert self.track.params.put.call_args.args == ("LivestreamRequestKeyframe", False)  # it came
    assert self._next() == b"w4"
    switched.assert_called_once_with()

  def test_comma_connects_as_before(self):
    self.track.switch_camera("driver")
    self.queue += [self._frame("livestreamCabinEncodeData", b"c1")]
    assert self._next() == b"c1"
    assert not self.track.params.put.called

  def test_off_and_on_again(self):
    # nothing while it's off, then from a keyframe on: what comes before can't be decoded
    road, wide = "livestreamNarrowRoadEncodeData", "livestreamWideRoadEncodeData"
    self.queue += [self._frame(road, b"r0", True)]
    assert self._next() == b"r0"
    self.track.show(False)
    self.queue += [self._frame(road, b"r1", True)]
    with self.assertRaises(TimeoutError):
      self._next()
    assert len(self.queue) == 1
    self.track.params.reset_mock()
    self.track.show(True)  # that one's from when it was turned off, minutes ago: not shown as now
    assert self.track.params.put.call_args.args == ("LivestreamRequestKeyframe", True)
    self.queue += [self._frame(road, b"r2"), self._frame(road, b"r3", True), self._frame(road, b"r4")]
    assert [self._next(), self._next()] == [b"r3", b"r4"]
    # comma's switch, for the data too (livestreamVideoEnable): nothing from before it either. On already: goes on
    self.track.enable(False)
    self.queue += [self._frame(road, b"r5", True)]
    self.track.enable(True)
    assert not self.queue
    self.queue += [self._frame(road, b"r6", True)]
    self.track.enable(True)
    assert self._next() == b"r6"
    # the other camera asked for right before: told with its first picture, after
    switched = mock.Mock()
    self.track.switch_camera("wideRoad", switched)
    self.track.show(False)
    self.track.show(True)
    self.queue += [self._frame(wide, b"w0"), self._frame(wide, b"w1", True)]
    assert not switched.called and self._next() == b"w1"
    switched.assert_called_once_with()

  def test_turned_on_while_its_read(self):
    # what the app says comes on the loop the pictures are sent on (teleoprtc's call_soon_threadsafe), and nothing is awaited between
    # reading the old ones away and turning it on: at whatever moment, none from before it is sent
    rng, sleep = random.Random(4), asyncio.sleep
    sent, first = [], 0  # the pictures sent, the first one there may be since it was turned on

    async def send():  # as teleoprtc's _send_track_loop
      while True:
        sent.append((int(bytes(await self.track.recv())), first))

    async def wait():
      for _ in range(rng.randrange(4)):
        await sleep(0)

    async def run():
      nonlocal first
      task = asyncio.create_task(send())
      for n in range(3000):
        self.queue[:] = [self._frame("livestreamNarrowRoadEncodeData", str(n).encode(), True)]  # the last one only: conflate
        await wait()
        on, turn = rng.random() < 0.5, rng.choice((self.track.show, self.track.enable))
        if on and not self.track.video_enabled:
          first = n + 1
        turn(on)
        await wait()  # before the next picture
      task.cancel()
    with mock.patch.object(video.asyncio, "sleep", lambda s: sleep(0)):
      asyncio.run(run())
    assert len(sent) > 300 and all(n >= first for n, first in sent)

  def test_no_pictures_behind_another_app(self):
    for lan in (True, False):
      session = webrtcd.StreamSession.__new__(webrtcd.StreamSession)
      track, bitrate, bridge, logger = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
      session.__dict__.update(lan=lan, raw=False, picture=True, video_enabled=True, video_tracks=[track], bitrate_controller=bitrate,
                              outgoing_bridge=bridge, logger=logger, incoming_bridge_services=[])
      for on in (True, False, False, True):  # as topview sends it
        session.message_handler(json.dumps({"type": "livestreamPicture", "data": {"enabled": on}}))
        assert session.picture == (on or not lan)
      calls = [mock.call(False), mock.call(True)] if lan else []  # comma connect has livestreamVideoEnable
      assert track.show.call_args_list == bitrate.enable.call_args_list == calls
      assert not bridge.enable.called and session.video_enabled  # the data goes on, and someone's connected
      assert not logger.exception.called

  def test_both_switches(self):
    # comma's own (the data too) and the app's: pictures with both on, whichever is said last. Each turned them on by itself
    session = webrtcd.StreamSession.__new__(webrtcd.StreamSession)
    track, bitrate, bridge, logger = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
    session.__dict__.update(lan=True, raw=False, picture=True, video_enabled=True, video_tracks=[track], bitrate_controller=bitrate,
                            outgoing_bridge=bridge, logger=logger, incoming_bridge_services=[], params=mock.Mock())
    shown = {"livestreamPicture": track.show, "livestreamVideoEnable": track.enable}
    for name, on, want in (("livestreamPicture", False, False), ("livestreamVideoEnable", True, False), ("livestreamVideoEnable", False, False),
                           ("livestreamPicture", True, False), ("livestreamVideoEnable", True, True), ("livestreamVideoEnable", False, False),
                           ("livestreamPicture", False, False), ("livestreamVideoEnable", True, False), ("livestreamPicture", True, True)):
      track.reset_mock()
      session.message_handler(json.dumps({"type": name, "data": {"enabled": on}}))
      assert shown[name].call_args_list == [mock.call(want)] and bitrate.enable.call_args == mock.call(want), (name, on)
      assert session.shows_video == want and bridge.enable.call_args in (None, mock.call(session.video_enabled))
    assert not logger.exception.called

  def test_told_the_app(self):
    for lan in (True, False):
      session = webrtcd.StreamSession.__new__(webrtcd.StreamSession)
      track, channel = mock.Mock(), mock.Mock()
      session.__dict__.update(lan=lan, raw=False, video_tracks=[track], stream=mock.Mock(get_messaging_channel=lambda channel=channel: channel),
                              logger=mock.Mock(), incoming_bridge_services=[])
      session.message_handler(json.dumps({"type": "livestreamCameraSwitch", "data": {"camera": "wideRoad"}}))
      camera, switched = track.switch_camera.call_args.args
      assert camera == "wideRoad" and (switched is not None) == lan
      if lan:
        assert not channel.send.called  # not before it is
        switched()
        # as topview looks for it: not a space may change
        channel.send.assert_called_once_with('{"type": "livestreamCamera", "data": {"camera": "wideRoad"}}')
        assert json.loads(CAMERA_SWITCHED % "road") == {"type": "livestreamCamera", "data": {"camera": "road"}}
        channel.send.side_effect = RuntimeError("closed")
        switched()  # the video goes on

  def test_sessions(self):
    from openpilot.system.webrtc.helpers import StreamRequestBody
    builder = mock.Mock(stream=mock.MagicMock)
    for address in ("192.168.43.1", None):
      with mock.patch.object(webrtcd, "lan_answer_builder", return_value=builder), mock.patch("teleoprtc.builder.WebRTCAnswerBuilder", return_value=builder), \
           mock.patch.object(webrtcd, "CerealOutgoingMessageProxy") as proxy, mock.patch.object(webrtcd, "LivestreamBitrateController"):
        session = webrtcd.StreamSession(StreamRequestBody("v=0", ["road"], True, [], ["carState"]), address)
      assert session.picture
      assert proxy.call_args.kwargs == {"display": address is not None}


if __name__ == "__main__":
  import unittest
  unittest.main()
