"""TOP (B-59, B-60): /stream requests that time out or whose client left make no session, and only the opview app's
sessions (from the LAN) go without the session timeout"""
import asyncio
import json
import socket
import tempfile
import threading
import time
import uuid
from types import SimpleNamespace
from typing import Any
from unittest import mock

import requests

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.webrtc import webrtcd
from openpilot.system.webrtc.webrtcd import ServerState, StreamSession, WebrtcdHandler, WebrtcdHTTPServer, client_gone, handle_get_stream
from openpilot.top.system.opview_api.pairing import WRONG_LIMIT, pairing_code, reset_pairing_code
from openpilot.top.system.opview_api.server import OpviewAPI
from openpilot.top.system.opview_api.stream import LAN_SERVICES, lan_services

BODY = json.dumps({"sdp": "v=0", "cameras": ["driver"]}).encode()


class FakeSession:
  """StreamSession without WebRTC: an answer after answer_delay, a run task that lasts"""
  answer_delay = 0.
  made: list["FakeSession"] = []

  def __init__(self, body, lan_address=None):
    self.identifier = str(uuid.uuid4())
    self.video_enabled = body.enabled
    self.run_task: asyncio.Task | None = None
    self.stopped = False
    self.stream = mock.Mock()
    FakeSession.made.append(self)

  async def get_answer(self):
    await asyncio.sleep(FakeSession.answer_delay)
    return SimpleNamespace(sdp="v=0", type="answer")

  def start(self):
    self.run_task = asyncio.get_running_loop().create_task(asyncio.sleep(3600))

  async def stop(self):
    self.stopped = True
    if self.run_task is not None:
      self.run_task.cancel()


class TestStreamRequests(OpenpilotTestCase):
  def setup_method(self):
    FakeSession.made = []
    FakeSession.answer_delay = 0.
    patcher = mock.patch.object(webrtcd, "StreamSession", FakeSession)
    patcher.start()
    self.addCleanup(patcher.stop)
    self.loop = asyncio.new_event_loop()
    self.addCleanup(self.loop.close)

  def test_gone_by_the_lock_makes_none(self):
    # B-59: one that waited for the lock after its client left made its session anyway, closing the live one
    state = ServerState()
    status = self.loop.run_until_complete(handle_get_stream(state, BODY, "application/json"))[0]
    assert status == 200 and len(state.streams) == 1
    live = FakeSession.made[0]
    status = self.loop.run_until_complete(handle_get_stream(state, BODY, "application/json", still_wanted=lambda: False))[0]
    assert status == 408
    assert len(FakeSession.made) == 1 and not live.stopped and list(state.streams.values()) == [live]
    self.loop.run_until_complete(live.stop())

  def test_cancel_swallowed_while_closing_the_old_one(self):
    # B-59: StreamSession.stop suppresses CancelledError around its run task: a cancel landing there let the request
    # go on to make its session. Its time is up by then, so it's checked again
    state = ServerState()
    self.loop.run_until_complete(handle_get_stream(state, BODY, "application/json"))
    live = FakeSession.made[0]
    wanted = iter([True, False])
    status = self.loop.run_until_complete(handle_get_stream(state, BODY, "application/json", still_wanted=lambda: next(wanted)))[0]
    assert status == 408 and live.stopped and len(FakeSession.made) == 1 and not state.streams

  def test_cancelled_while_answering(self):
    # B-59: cancelled (timed out) while its answer was being made: the half made session is stopped and dropped
    FakeSession.answer_delay = 10.
    state = ServerState()
    task = self.loop.create_task(handle_get_stream(state, BODY, "application/json"))
    self.loop.run_until_complete(asyncio.sleep(0.05))
    task.cancel()
    try:
      self.loop.run_until_complete(task)
      raise AssertionError("not cancelled")
    except asyncio.CancelledError:
      pass
    assert FakeSession.made[0].stopped and state.streams == {}

  def test_client_gone(self):
    a, b = socket.socketpair()
    try:
      assert not client_gone(a)
      b.sendall(b"x")  # something to read isn't gone
      assert not client_gone(a)
      b.close()
      a.recv(1)
      assert client_gone(a)
    finally:
      a.close()


class TestStreamTimeout(OpenpilotTestCase):
  def setup_method(self):
    FakeSession.made = []
    FakeSession.answer_delay = 10.
    for target, attr, value in ((webrtcd, "StreamSession", FakeSession), (webrtcd, "STREAM_WAIT", 0.3)):
      patcher = mock.patch.object(target, attr, value)
      patcher.start()
      self.addCleanup(patcher.stop)
    self.loop = asyncio.new_event_loop()
    threading.Thread(target=self.loop.run_forever, daemon=True).start()
    self.addCleanup(self.loop.call_soon_threadsafe, self.loop.stop)
    self.server = WebrtcdHTTPServer(("127.0.0.1", 0), WebrtcdHandler)
    self.server.state = ServerState()
    self.server.loop = self.loop
    self.server.params = Params()
    threading.Thread(target=self.server.serve_forever, daemon=True).start()
    self.addCleanup(self.server.server_close)
    self.addCleanup(self.server.shutdown)

  def test_timed_out_stream_cancelled(self):
    # B-59: result() had no timeout: past the request's deadline only the socket was cut, and the coroutine went on
    t0 = time.monotonic()
    resp = requests.post(f"http://127.0.0.1:{self.server.server_address[1]}/stream", data=BODY,
                         headers={"Content-Type": "application/json"}, timeout=10)
    assert resp.status_code == 504 and time.monotonic() - t0 < 5
    time.sleep(0.1)
    assert len(FakeSession.made) == 1 and FakeSession.made[0].stopped and self.server.state.streams == {}


class TestStreamFromTheLan(OpenpilotTestCase):
  """TOP: the opview app's /stream: only watched, and only with the pairing code unless OpviewStreamPairing is off"""
  def setup_method(self):
    FakeSession.made = []
    FakeSession.answer_delay = 0.
    self.lan = True
    for attr, value in (("StreamSession", FakeSession), ("lan_client", lambda ip: self.lan)):
      patcher = mock.patch.object(webrtcd, attr, value)
      patcher.start()
      self.addCleanup(patcher.stop)
    self.loop = asyncio.new_event_loop()
    threading.Thread(target=self.loop.run_forever, daemon=True).start()
    self.addCleanup(self.loop.call_soon_threadsafe, self.loop.stop)
    self.params = Params()
    self.params.put_bool("dp_dev_opview", True, block=True)
    self.code = pairing_code(self.params)
    self.server = WebrtcdHTTPServer(("127.0.0.1", 0), WebrtcdHandler)
    self.server.state = ServerState()
    self.server.loop = self.loop
    self.server.params = self.params
    folder = tempfile.TemporaryDirectory()
    self.addCleanup(folder.cleanup)
    self.server.opview_api = OpviewAPI(self.params, folder.name)
    threading.Thread(target=self.server.serve_forever, daemon=True).start()
    self.addCleanup(self.server.server_close)
    self.addCleanup(self.server.shutdown)

  def _stream(self, code=None, query="", **body):
    headers = {"Content-Type": "application/json"} | ({"X-Opview-Token": code} if code else {})
    return requests.post(f"http://127.0.0.1:{self.server.server_address[1]}/stream{query}", data=json.dumps(json.loads(BODY) | body),
                         headers=headers, timeout=10)

  def test_off(self):
    # for an app from before it sent the code (topview 0.2.0)
    self.params.put_bool("OpviewStreamPairing", False, block=True)
    for code in (None, "wrong", self.code):
      assert self._stream(code).status_code == 200, code

  def test_with_the_code(self):
    assert self.params.get("OpviewStreamPairing") is None and self.params.get_default_value("OpviewStreamPairing") is True  # by default
    for code in (None, "wrong"):
      reply = self._stream(code)
      assert reply.status_code == 401 and reply.json() == {"error": "pairing code required", "code": "unpaired"}, code
      assert reply.headers["Connection"] == "close"  # its body wasn't read
    assert not FakeSession.made
    assert self._stream(self.code).status_code == 200 and self._stream(query=f"?token={self.code}").status_code == 200
    # comma connect, through athenad on the device: never asked
    self.lan = False
    assert self._stream().status_code == 200

  def test_wrong_codes_count_together(self):
    # those tried on the API and on /stream
    api = f"http://127.0.0.1:{self.server.server_address[1]}/api/settings"
    for n in range(WRONG_LIMIT):
      reply = self._stream(f"x{n}") if n % 2 else requests.get(api, params={"token": f"x{n}"}, timeout=10)
      assert reply.status_code == 401
    for reply in (self._stream(self.code), requests.get(api, params={"token": self.code}, timeout=10)):
      assert reply.status_code == 429 and reply.json()["code"] == "too_many_attempts" and int(reply.headers["Retry-After"]) == reply.json()["retry_after"]
    assert not FakeSession.made
    self.lan = False
    assert self._stream().status_code == 200

  def test_turned_on_while_watching(self):
    # it was asked only of new ones: who was watching went on, for as long as they liked
    def watching():
      return [s for s in self.server.state.streams.values() if s.run_task and not s.run_task.done()]

    def check():
      async def once():
        webrtcd.drop_unpaired(self.server.state, self.params)
        await asyncio.sleep(0.05)
      asyncio.run_coroutine_threadsafe(once(), self.loop).result(5)
    for lan, code, stays in ((True, None, False), (True, "wrong", False), (True, self.code, True), (False, None, True)):
      self.params.put_bool("OpviewStreamPairing", False, block=True)
      self.lan = lan
      assert self._stream(code).status_code == 200
      (session,) = watching()
      session.lan = lan
      check()
      assert watching() == [session], (lan, code)  # off: nobody's asked
      self.params.put_bool("OpviewStreamPairing", True, block=True)
      check()
      assert (watching() == [session]) == stays, (lan, code)
      sent = [call.args[0] for call in session.stream.get_messaging_channel.return_value.send.call_args_list]
      # the text itself: opview looks for it, not for what it says
      assert ('{"type": "disconnect", "data": "pairing code required"}' in sent) != stays
    # another code: paired by the old one
    self.lan = True
    assert self._stream(self.code).status_code == 200
    (session,) = watching()
    session.lan = True
    check()
    assert watching() == [session]
    reset_pairing_code(self.params)
    check()
    assert not watching() and session.stopped and not self.server.state.ending

  def test_without_the_api(self):
    # it failed to start: the switch holds all the same, and what was tried is remembered
    self.server.opview_api = None
    assert self._stream().status_code == 401 and self._stream(self.code).status_code == 200
    for n in range(WRONG_LIMIT):
      self._stream(f"x{n}")
    assert self._stream(self.code).status_code == 429


class TestLanOnlyWatches(OpenpilotTestCase):
  """TOP: nothing from the LAN is sent in openpilot, whatever its /stream asks for"""
  def _session(self, lan_address, raw=False):
    from openpilot.system.webrtc.helpers import StreamRequestBody
    from openpilot.system.webrtc.device import video
    stream = mock.MagicMock()
    builder = mock.Mock(stream=lambda: stream)
    body = StreamRequestBody("v=0", ["road"], True, ["testJoystick", "carControl"], ["carState"], raw)
    with mock.patch.object(webrtcd, "lan_answer_builder", return_value=builder), mock.patch("teleoprtc.builder.WebRTCAnswerBuilder", return_value=builder), \
         mock.patch.object(video, "LiveStreamVideoStreamTrack"), mock.patch.object(webrtcd, "CerealOutgoingMessageProxy"), \
         mock.patch.object(webrtcd, "LivestreamBitrateController"):
      session = StreamSession(body, lan_address)
    sent = mock.Mock()
    session.shared_pub_master = sent
    if session.incoming_bridge is not None:
      session.incoming_bridge.pm = sent
    return session, sent

  def test_nothing_goes_in(self):
    from openpilot.cereal import messaging
    joystick = json.dumps({"type": "testJoystick", "data": {"axes": [0, 0], "buttons": [False]}})
    raw = messaging.new_message("carControl").to_bytes()
    session, sent = self._session("192.168.43.1")
    assert session.incoming_bridge is None and session.incoming_bridge_services == [] and not session.is_body
    session.message_handler(joystick)
    session, raw_sent = self._session("192.168.43.1", raw=True)
    session.message_handler(raw)
    session.message_handler(joystick)
    assert not sent.send.called and not raw_sent.send.called
    # what's only the live view's goes on: another camera
    session.message_handler(json.dumps({"type": "livestreamCameraSwitch", "data": {"camera": "wideRoad"}}))
    session.video_tracks[0].switch_camera.assert_called_once_with("wideRoad", mock.ANY)

  def test_only_what_the_app_draws_goes_out(self):
    # with OpviewStreamPairing off that's anyone on the network: they got any service, whole, and the cabin's camera
    from openpilot.cereal.services import SERVICE_LIST
    from openpilot.system.webrtc.helpers import StreamRequestBody
    # as topview asks for them (lib/system/webrtc/webrtcd_api.dart, lib/top/onroad/top_live.dart)
    app = ["carState", "selfdriveState", "controlsState", "modelV2", "liveCalibration", "radarState", "longitudinalPlan", "deviceState", "roadCameraState",
           "longitudinalPlanTOP", "liveMapDataTOP", "topControlsState", "carControl", "navInstruction", "freewayTrafficTOP"]
    others: Any = ["gpsLocationExternal", "liveLocationKalman", "can", "cabinEncodeData", "driverCameraState", "logMessage", "navRoute", "notAService", 5, None]
    assert LAN_SERVICES <= set(SERVICE_LIST) and lan_services(app) == app and lan_services(others) == []
    for lan_address, raw in (("192.168.43.1", False), ("192.168.43.1", True), (None, False), (None, True)):
      builder = mock.Mock(stream=mock.MagicMock)
      with mock.patch.object(webrtcd, "lan_answer_builder", return_value=builder), mock.patch("teleoprtc.builder.WebRTCAnswerBuilder", return_value=builder), \
           mock.patch("openpilot.system.webrtc.device.video.LiveStreamVideoStreamTrack", side_effect=lambda camera, _: mock.Mock(id=camera)), \
           mock.patch.object(webrtcd, "CerealOutgoingMessageProxy") as proxy, mock.patch.object(webrtcd, "LivestreamBitrateController"), \
           mock.patch.object(webrtcd, "cloudlog"):
        for services, camera in ((app + others, "driver"), (others, "wideRoad")):
          proxy.reset_mock()
          session = StreamSession(StreamRequestBody("v=0", [camera], True, [], services, raw), lan_address)
          asked, seen = proxy.call_args.args[0] if proxy.called else [], [track.id for track in session.video_tracks]
          if lan_address is None:
            assert (asked, seen, session.raw) == (services, [camera], raw)
          else:
            assert (asked, seen, session.raw) == ([s for s in services if s in app], ["road" if camera == "driver" else camera], False)
          if proxy.called:
            # raw from the LAN: whole messages at their full rate, past DISPLAY_FIELDS
            assert proxy.call_args.args[2] == (raw and lan_address is None) and proxy.call_args.kwargs == {"display": lan_address is not None}
    session, _ = self._session("192.168.43.1")
    session.message_handler(json.dumps({"type": "livestreamCameraSwitch", "data": {"camera": "driver"}}))
    assert not session.video_tracks[0].switch_camera.called
    session, _ = self._session(None)  # comma connect
    session.message_handler(json.dumps({"type": "livestreamCameraSwitch", "data": {"camera": "driver"}}))
    session.video_tracks[0].switch_camera.assert_called_once_with("driver", None)

  def test_comma_connect_as_before(self):
    from openpilot.cereal import messaging
    session, sent = self._session(None)
    assert session.is_body and session.incoming_bridge is not None
    session.message_handler(json.dumps({"type": "testJoystick", "data": {"axes": [0, 0], "buttons": [False]}}))
    assert sent.send.call_args.args[0] == "testJoystick"
    session, sent = self._session(None, raw=True)
    session.message_handler(messaging.new_message("carControl").to_bytes())
    assert sent.send.call_args.args[0] == "carControl"


class TestSessionTimeout(OpenpilotTestCase):
  def _run(self, lan: bool, opview: bool) -> bool:
    """whether run_normal_session ended on its timeout (0.05 s here) within 0.5 s"""
    session = StreamSession.__new__(StreamSession)
    session.lan = lan
    session.identifier = "test"
    session.logger = mock.Mock()
    session.params = mock.Mock(get_bool=lambda key: opview if key == "dp_dev_opview" else False)
    session.stream = mock.Mock()
    session.stream.wait_for_disconnection = lambda: asyncio.sleep(3600)

    async def run():
      try:
        await asyncio.wait_for(session.run_normal_session(), timeout=0.5)
        return True
      except TimeoutError:
        return False

    with mock.patch.object(webrtcd, "SESSION_TIMEOUT_SECONDS", 0.05):
      return asyncio.run(run())

  def test_only_lan_sessions_without_a_timeout(self):
    # B-60: with opview on, every session went without one, comma connect's livestream (athenad, on this device) too
    assert not self._run(lan=True, opview=True)  # the opview app: none
    assert self._run(lan=False, opview=True)
    assert self._run(lan=True, opview=False)
    assert self._run(lan=False, opview=False)
