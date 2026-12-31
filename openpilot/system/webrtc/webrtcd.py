#!/usr/bin/env python3

import select
import socket
import time
import argparse
import asyncio
import contextlib
import hmac
import json
import uuid
import logging
import signal
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from collections.abc import Callable
from typing import Any

from openpilot.system.webrtc.device.bitrate import LivestreamBitrateController
from openpilot.system.webrtc.device.messaging import CerealIncomingMessageProxy, CerealOutgoingMessageProxy, DynamicPubMaster
from openpilot.system.webrtc.helpers import StreamRequestBody
from openpilot.system.webrtc.schema import generate_field
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.cereal import messaging, log
from openpilot.top.system.opview_api.stream import CAMERA_SWITCHED, LAN_CAMERAS, Watching, bind_host, lan_answer_builder, lan_client, lan_services, \
                                                   opview_enabled
from openpilot.top.system.opview_api.pairing import STREAM_UNPAIRED, TOKEN_HEADER, PairingGuard, Refusal, pairing_code, stream_pairing
from openpilot.top.system.connection_limit import ConnectionLimit
from openpilot.top.system.local_host import request_allowed
from openpilot.top.system.request_deadline import RequestDeadline

SESSION_TIMEOUT_SECONDS = 300


# ice candidate parser for logging
def _ice_candidates(sdp: str) -> list[str]:
  return [line.removeprefix("a=") for line in sdp.splitlines() if line.startswith("a=candidate:")]

# socket trick: route lookup for 8.8.8.8 (nothing is sent or actually connected to)
# return the source interfaces IP which is the default interface of the device
def _default_route_ip() -> str | None:
  s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
  try:
    s.connect(("8.8.8.8", 53))  # selects a route, sends nothing
    return s.getsockname()[0]
  except OSError:
    return None
  finally:
    s.close()


class StreamSession:
  shared_pub_master = DynamicPubMaster([])

  def __init__(self, body: StreamRequestBody, lan_address: str | None = None):
    from teleoprtc.builder import WebRTCAnswerBuilder

    self.identifier = str(uuid.uuid4())
    self.params = Params()
    self.lan = lan_address is not None  # TOP: the opview app on the LAN, not comma connect through athenad
    self.pairing_token = ""  # TOP: the pairing code it was asked for with, right or not (drop_unpaired)
    # TOP: from the LAN it's only watched: nothing it sends goes into openpilot (testJoystick on a body, any service with
    # raw), whatever it asks for. comma connect, through athenad, as it was
    bridge_services_in = [] if self.lan else body.bridge_services_in
    if len(bridge_services_in) != len(body.bridge_services_in):
      cloudlog.warning(f"webrtcd: bridge_services_in from the LAN ignored: {[str(s)[:40] for s in body.bridge_services_in[:10]]}")
    self.is_body = "testJoystick" in bridge_services_in
    # TOP: and only what the app draws goes out, from the road cameras (opview_api/stream.py)
    bridge_services_out = lan_services(body.bridge_services_out) if self.lan else body.bridge_services_out
    cameras = [c if c in LAN_CAMERAS else "road" for c in body.cameras] if self.lan else body.cameras

    if lan_address is not None:
      # TOP: the opview app on the LAN: ICE on the address it reached us on, without STUN
      builder = lan_answer_builder(body.sdp, lan_address)
    else:
      builder = WebRTCAnswerBuilder(body.sdp, bind_address=_default_route_ip())

    # create video tracks and add to sdp
    from openpilot.system.webrtc.device.video import LiveStreamVideoStreamTrack
    self.video_enabled = body.enabled
    self.picture = True  # TOP: show_picture
    self.video_tracks = []
    for camera in cameras:
      track = LiveStreamVideoStreamTrack(camera, self.video_enabled)
      self.video_tracks.append(track)
      builder.add_video_stream(camera, track)
    self.stream = builder.stream()
    self.bitrate_controller = LivestreamBitrateController(self.stream.get_receiver_report_stats, self.params, self.video_enabled)

    # start proxies
    # TOP: not from the LAN: raw is a service's whole message at its full rate, past what's picked for the app (DISPLAY_FIELDS)
    self.raw = body.raw and not self.lan
    self.incoming_bridge: CerealIncomingMessageProxy | None = None
    self.incoming_bridge_services = bridge_services_in
    self.outgoing_bridge: CerealOutgoingMessageProxy | None = None
    if len(bridge_services_in) > 0:
      self.incoming_bridge = CerealIncomingMessageProxy(self.shared_pub_master)
    if len(bridge_services_out) > 0:
      self.outgoing_bridge = CerealOutgoingMessageProxy(bridge_services_out, self.video_enabled, self.raw, display=self.lan)

    # async tasks helpers
    self.run_task: asyncio.Task | None = None
    self.background_tasks: list[asyncio.Task] = []
    self._cleanup_lock = asyncio.Lock()
    self._cleanup_done = False

    # logger
    self.logger = logging.getLogger("webrtcd")
    cloudlog.warning(
      "New stream session (%s), video cameras %s, video enabled %s, incoming services %s, outgoing services %s, raw %s",
      self.identifier, [t.id for t in self.video_tracks], body.enabled, bridge_services_in, bridge_services_out, self.raw,
    )

  def start(self):
    self.run_task = asyncio.create_task(self.run())

  async def stop(self):
    if self.run_task is not None and not self.run_task.done() and self.run_task is not asyncio.current_task():
      self.run_task.cancel()
      with contextlib.suppress(asyncio.CancelledError):
        await self.run_task
    self.run_task = None
    await self.post_run_cleanup()

  async def get_answer(self):
    return await self.stream.start()

  def message_handler(self, message: bytes | str):
    try:
      if self.raw and isinstance(message, bytes):
        service = messaging.log_from_bytes(message).which()
        if service in self.incoming_bridge_services:
          self.shared_pub_master.send(service, message)
        return

      payload = json.loads(message) if isinstance(message, (bytes, str)) else None
      if isinstance(payload, dict):
        msg_type = payload.get("type")

        match msg_type:
          case "livestreamCameraSwitch":
            # only needed for 1 track stream
            if len(self.video_tracks) == 1:
              camera = payload["data"]["camera"]
              if self.lan and camera not in LAN_CAMERAS:  # TOP
                return
              # TOP: the opview app is told when the other camera's pictures start
              self.video_tracks[0].switch_camera(camera, (lambda: self.camera_switched(camera)) if self.lan else None)
          case "livestreamSettings":
            if self.bitrate_controller is not None:
              self.bitrate_controller.set_quality(payload["data"]["quality"])
          case "livestreamVideoEnable":
            video_enabled = payload["data"]["enabled"]
            self.video_enabled = video_enabled
            for track in self.video_tracks:
              track.enable(self.shows_video)  # TOP: not behind another app (show_picture)
            if self.outgoing_bridge is not None:
              self.outgoing_bridge.enable(video_enabled)
            if self.bitrate_controller is not None:
              self.bitrate_controller.enable(self.shows_video)
            if not video_enabled:
              self.params.put("LivestreamRequestKeyframe", True)
          case "livestreamPicture":  # TOP
            if self.lan:
              self.show_picture(bool(payload["data"]["enabled"]))
          case "clockSync":
            pong = json.dumps({"type": "clockSync", "data": {
              "action": "pong", "browserSendTime": payload["data"]["browserSendTime"], "deviceTime": time.time() * 1000, # noqa: TID251
            }})
            self.stream.get_messaging_channel().send(pong)
          case "enableTimingSei":
            for track in self.video_tracks:
              track.timing_sei_enabled = bool(payload["data"]["enabled"])
          case _:
            if msg_type not in self.incoming_bridge_services:
              return
            if self.incoming_bridge is not None:
              self.incoming_bridge.send(message)
    except Exception:
      self.logger.exception("Cereal incoming proxy failure")

  @property
  def shows_video(self) -> bool:
    """TOP: livestreamVideoEnable's and livestreamPicture's together: each turned it on whatever the other said"""
    return self.video_enabled and self.picture

  def show_picture(self, shown: bool) -> None:
    """TOP: the opview app is behind another one (False), connected for its reminders, or back: only the data is sent meanwhile, the
    encoder stops after a while (follow_watching). livestreamVideoEnable stops the data too. The pictures nobody saw took
    about 30 % of a core, encoded and sent on"""
    if shown == self.picture:
      return
    self.picture = shown
    for track in self.video_tracks:
      track.show(self.shows_video)
    if self.bitrate_controller is not None:
      self.bitrate_controller.enable(self.shows_video)

  def camera_switched(self, camera: str) -> None:  # TOP
    try:
      self.stream.get_messaging_channel().send(CAMERA_SWITCHED % camera)
    except Exception:
      self.logger.exception("camera switch not told")

  async def run_normal_session(self):
    if self.lan and opview_enabled(self.params):
      # TOP: the opview app is the in-car display, no session timeout. TOP (B-60): only its own sessions, from the LAN:
      # with opview on, comma connect's livestream (through athenad) went without one too, holding the stream for good
      await self.stream.wait_for_disconnection()
      return
    try:
      await asyncio.wait_for(self.stream.wait_for_disconnection(), timeout=SESSION_TIMEOUT_SECONDS)
    except TimeoutError:
      self.logger.warning("Stream session (%s) timed out after %d s", self.identifier, SESSION_TIMEOUT_SECONDS)
      try:
        self.stream.get_messaging_channel().send(json.dumps({"type": "disconnect", "data": "Session timed out"}))
      except Exception:
        pass

  async def run_body_session(self):
    await self.stream.wait_for_disconnection()

  async def run(self):
    try:
      if self.video_enabled:
        self.params.put("LivestreamRequestKeyframe", True)

      # avoid datachannel race by adding messange_handler immediately
      self.stream.set_message_handler(self.message_handler)

      await asyncio.wait_for(self.stream.wait_for_connection(), timeout=15)
      if self.stream.has_messaging_channel():
        if self.incoming_bridge is not None:
          await self.shared_pub_master.add_services_if_needed(self.incoming_bridge_services)
        if self.outgoing_bridge is not None:
          channel = self.stream.get_messaging_channel()
          self.outgoing_bridge.add_channel(channel)
          self.background_tasks.append(asyncio.create_task(self.outgoing_bridge.run()))
      if self.bitrate_controller is not None:
        self.background_tasks.append(asyncio.create_task(self.bitrate_controller.run()))

      with cloudlog.ctx(session_id=self.identifier):
        cloudlog.warning("webrtcd.session.connected")
      if self.is_body or self.raw:
        await self.run_body_session()
      else:
        await self.run_normal_session()
      with cloudlog.ctx(session_id=self.identifier):
        cloudlog.warning("webrtcd.session.ended")
    except Exception:
      self.logger.exception("Stream session failure")
      with cloudlog.ctx(session_id=self.identifier):
        cloudlog.exception("webrtcd.session.exception")
    finally:
      await self.post_run_cleanup()

  async def post_run_cleanup(self):
    async with self._cleanup_lock:
      if self._cleanup_done:
        return
      self._cleanup_done = True
      self.params.put("LivestreamRequestKeyframe", False)
      for task in self.background_tasks:
        task.cancel()
      await asyncio.gather(*self.background_tasks, return_exceptions=True)
      self.background_tasks.clear()
      for track in self.video_tracks:
        track.stop()
      self.video_tracks.clear()
      await self.stream.stop()


class ServerState:
  def __init__(self):
    self.streams: dict[str, StreamSession] = {}
    self.stream_lock = asyncio.Lock()
    self.teardown: asyncio.TimerHandle | None = None
    self.ending: set[asyncio.Task] = set()  # TOP: drop_unpaired's, kept until they're done
    self.watching: Watching | None = None  # TOP: webrtcd_thread's


def schedule_teardown(state: ServerState, delay: float = 5.0):
  if state.teardown is not None:
    state.teardown.cancel()

  def clear():
    if not state.streams:
      Params().put_bool("IsLiveStreaming", False)

  # if nothing connects for a while, tear down livestreaming processes
  state.teardown = asyncio.get_running_loop().call_later(delay, clear)


def _json_response(obj: Any, status: int = 200) -> tuple[int, bytes, str]:
  return (status, json.dumps(obj).encode(), "application/json; charset=utf-8")


def _text_response(text: str, status: int = 200) -> tuple[int, bytes, str]:
  return (status, text.encode(), "text/plain; charset=utf-8")


async def handle_get_stream(state: ServerState, raw_body: bytes, content_type: str,
                            lan_address: str | None = None, still_wanted: Callable[[], bool] | None = None,
                            pairing_token: str = "") -> tuple[int, bytes, str]:
  if content_type != "application/json":
    return _json_response({"error": "unsupported media type"}, status=415)

  stream_dict = state.streams
  body = StreamRequestBody(**json.loads(raw_body))

  async with state.stream_lock:
    # TOP (B-59): a request that waited here for another's session to be made, and whose client has gone or whose time
    # is up, makes none: each queued /stream made its session in turn, closing the one before it, also for a client
    # long gone (a session nobody is on, and the live view it closed)
    if still_wanted is not None and not still_wanted():
      return _json_response({"error": "gone", "message": "the request's client is gone or its time is up"}, status=408)

    # don't remove existing connection on prewarm request
    enabled = any(s.run_task and not s.run_task.done() and s.video_enabled for s in stream_dict.values())
    if enabled and not body.enabled:
      return _json_response({"error": "busy", "message": "someone else is connected."})

    for sid, s in list(stream_dict.items()):
      if s.run_task and not s.run_task.done():
        try:
          ch = s.stream.get_messaging_channel()
          ch.send(json.dumps({"type": "disconnect", "data": "Another device has connected, closing this session."}))
        except Exception:
          pass
      await s.stop()
      stream_dict.pop(sid, None)
    # TOP (B-59): and again after closing those: StreamSession.stop suppresses CancelledError around its run task, the
    # request's cancel too when it lands there, and its time is up by then
    if still_wanted is not None and not still_wanted():
      return _json_response({"error": "gone", "message": "the request's client is gone or its time is up"}, status=408)

    if lan_address is not None and state.watching is not None:
      state.watching.update(True)  # TOP: the encoder starts now, while the answer's made
    session = StreamSession(body, lan_address)
    session.pairing_token = pairing_token
    stream_dict[session.identifier] = session
    try:
      answer = await asyncio.wait_for(session.get_answer(), timeout=30)
      cloudlog.event(
        "webrtcd.session.ice_candidates",
        session_id=session.identifier,
        offer_candidates=_ice_candidates(body.sdp),
        answer_candidates=_ice_candidates(answer.sdp),
      )
    except TimeoutError:
      await session.stop()
      stream_dict.pop(session.identifier, None)
      logging.getLogger("webrtcd").exception("Timed out creating stream answer")
      with cloudlog.ctx(session_id=session.identifier):
        cloudlog.warning("webrtcd.session.answer_timeout")
      raise
    except Exception:
      await session.stop()
      stream_dict.pop(session.identifier, None)
      logging.getLogger("webrtcd").exception("Failed to create stream answer")
      with cloudlog.ctx(session_id=session.identifier):
        cloudlog.exception("webrtcd.session.answer_exception")
      raise
    except asyncio.CancelledError:
      # TOP (B-59): the request timed out (WebrtcdHandler._run) while its answer was being made: nobody will take it
      await session.stop()
      stream_dict.pop(session.identifier, None)
      raise
    session.start()

    def remove_finished_session(_: asyncio.Task) -> None:
      stream_dict.pop(session.identifier, None)
      schedule_teardown(state)

    assert session.run_task is not None
    session.run_task.add_done_callback(remove_finished_session)

  return _json_response({"sdp": answer.sdp, "type": answer.type})


def drop_unpaired(state: ServerState, params) -> None:
  """TOP: the live views from the LAN without the device's pairing code end once OpviewStreamPairing is turned on, or the
  code is another. It was asked only of new ones, and one from the LAN has no time limit: who was watching went on"""
  watching = [s for s in state.streams.values() if s.lan and s.run_task is not None and not s.run_task.done()]
  if not watching or not stream_pairing(params):
    return
  code = pairing_code(params).encode()
  for session in watching:
    if hmac.compare_digest(session.pairing_token.encode(), code):
      continue
    cloudlog.warning(f"webrtcd: a live view without the pairing code ended ({session.identifier})")
    try:
      session.stream.get_messaging_channel().send(STREAM_UNPAIRED)
    except Exception:
      pass
    state.ending.add(task := asyncio.get_running_loop().create_task(session.stop()))
    task.add_done_callback(state.ending.discard)


def follow_watching(state: ServerState) -> None:
  """TOP: see Watching, every second"""
  if state.watching is not None:
    state.watching.update(any(s.lan and s.shows_video and s.run_task is not None and not s.run_task.done() for s in state.streams.values()))


async def handle_get_schema(state: ServerState, services_param: str) -> tuple[int, bytes, str]:
  services = services_param.split(",")
  services = [s for s in services if s]
  assert all(s in log.Event.schema.fields and not s.endswith("DEPRECATED") for s in services), "Invalid service name"
  schema_dict = {s: generate_field(log.Event.schema.fields[s]) for s in services}
  return _json_response(schema_dict)


async def handle_post_notify(state: ServerState, payload: Any) -> tuple[int, bytes, str]:
  for session in list(state.streams.values()):
    try:
      ch = session.stream.get_messaging_channel()
      ch.send(json.dumps(payload))
    except Exception:
      continue

  return _text_response("OK")


async def on_shutdown(state: ServerState):
  for session in list(state.streams.values()):
    try:
      ch = session.stream.get_messaging_channel()
      ch.send(json.dumps({"type": "disconnect", "data": "device streaming has been stopped."}))
    except Exception:
      pass
    await session.stop()
  state.streams.clear()


# TOP (F-25): the largest request body taken, webrtcd's and the opview API's (an SDP offer, a setting: a few kB)
MAX_BODY = 1024 * 1024
# TOP (B-59): s a /stream request waits for its session (another's before it, then its own answer, up to 30 s): past it,
# it's cancelled, wherever it is. Inside the request's deadline (RequestDeadline, 60 s)
STREAM_WAIT = 45.
# TOP (F-25): s a connection may sit without sending or taking anything: a client that sent a request bit by bit, or
# went quiet, kept one of the server's threads for good. A recording the opview app stopped taking is cut, and the app
# asks for the rest again (Range). Waiting for an answer (/stream, up to 30 s) isn't socket time
SOCKET_TIMEOUT = 60.
# TOP (B-58): connections served at once (a thread each), the opview API's and comma connect's: past it, 503 at once.
# The opview app keeps a few (the live view, its API calls, a video or a download), and athenad one
MAX_CONNECTIONS = 16


def client_gone(conn: socket.socket) -> bool:
  """TOP (B-59): whether the other end closed the connection (or it's broken), without taking anything from it"""
  try:
    readable, _, _ = select.select([conn], [], [], 0)
    return bool(readable) and conn.recv(1, socket.MSG_PEEK) == b""
  except (OSError, ValueError):
    return True


# TOP (F-25): and a deadline for the request (sent bit by bit) to start being answered. TOP (B-58): and at most
# MAX_CONNECTIONS at once. An answer's write that stalls (a client that stopped reading, or reads a byte now and then)
# is cut at SOCKET_TIMEOUT: socket.sendall's timeout is the whole write's, not each byte's
class WebrtcdHandler(ConnectionLimit, RequestDeadline):
  protocol_version = "HTTP/1.1"
  timeout = SOCKET_TIMEOUT
  connection_slots = threading.BoundedSemaphore(MAX_CONNECTIONS)

  # path -> allowed methods (aiohttp registered POST /stream, POST /notify, GET /schema + its auto HEAD)
  _routes = {
    "/schema": ("GET", "HEAD"),
    "/stream": ("POST",),
    "/notify": ("POST",),
  }

  def _send(self, status: int, body: bytes, content_type: str, headers: dict[str, str] | None = None) -> None:
    self.send_response(status)
    self.send_header("Content-Type", content_type)
    self.send_header("Content-Length", str(len(body)))
    for name, value in (headers or {}).items():  # TOP
      self.send_header(name, value)
    self.end_headers()
    if self.command != "HEAD":
      self.wfile.write(body)

  def _read_body(self) -> bytes:
    length = int(self.headers.get("Content-Length", 0))
    return self.rfile.read(length) if length else b""

  def _run(self, coro, timeout: float | None = None) -> tuple[int, bytes, str]:
    assert isinstance(self.server, WebrtcdHTTPServer)
    future = asyncio.run_coroutine_threadsafe(coro, self.server.loop)
    try:
      return future.result(timeout)
    except TimeoutError:
      # TOP (B-59): and it's cancelled on the loop: waiting for stream_lock, or making its session. Before, only the
      # socket was cut (RequestDeadline), and the coroutine went on to make a session for nobody
      future.cancel()
      raise

  def _still_wanted(self, deadline: float) -> bool:
    """TOP (B-59): the request's client is still there and its time isn't up"""
    return not getattr(self, "_request_cut", False) and time.monotonic() < deadline and not client_gone(self.connection)

  def _stream_refusal(self, query: str) -> Refusal | None:
    """TOP: the opview app's /stream needs the pairing code with OpviewStreamPairing on, as the opview API always does and
    counted with it. On by default: an app from before it sent the code (topview 0.2.0) has a live view only with it off"""
    assert isinstance(self.server, WebrtcdHTTPServer)
    params = self.server.params or Params()
    if not stream_pairing(params):
      return None
    if self.server.opview_api is None and self.server.pairing is None:  # the API failed to start
      self.server.pairing = PairingGuard(params)
    guard = self.server.opview_api.pairing if self.server.opview_api is not None else self.server.pairing
    return guard.check(self.client_address[0], self._pairing_token(query))

  def _pairing_token(self, query: str) -> str:
    return self.headers.get(TOKEN_HEADER) or parse_qs(query).get("token", [""])[0]

  def _dispatch_request(self) -> None:
    assert isinstance(self.server, WebrtcdHTTPServer)
    parsed = urlparse(self.path)
    # TOP (F-27): only by the device's address or name, not from a web page (DNS rebinding, a post from another site)
    if not request_allowed(self.headers.get("Host"), self.headers.get("Origin")):
      self.close_connection = True  # its body isn't read
      self._send(*_json_response({"error": "forbidden"}, status=403))
      return
    # TOP: a body sent in chunks has no length: it wasn't read, and what it was would be taken for the next request
    if self.headers.get("Transfer-Encoding"):
      self.close_connection = True
      self._send(*_json_response({"error": "length required"}, status=411))
      return
    # TOP (F-25): nothing read into memory past MAX_BODY, here or in the opview API
    try:
      length = int(self.headers.get("Content-Length", 0) or 0)
    except ValueError:
      length = -1
    if not 0 <= length <= MAX_BODY:
      self.close_connection = True
      self._send(*_json_response({"error": "bad request body"}, status=400 if length < 0 else 413))
      return
    # TOP (M1): nothing for the LAN with opview off (the API, drives, downloads, /stream), checked on every request:
    # webrtcd runs on for livestream or notcar when the toggle goes off, until it's back on 127.0.0.1
    if lan_client(self.client_address[0]) and not opview_enabled(self.server.params or Params()):
      self._send(*_json_response({"error": "opview is off"}, status=403))
      return
    # TOP: the opview app's settings, drives and downloads, see top/system/opview_api
    opview_api = getattr(self.server, "opview_api", None)
    if opview_api is not None and opview_api.handles(parsed.path):
      opview_api.handle(self, parsed)
      return
    allowed = self._routes.get(parsed.path)

    try:
      if allowed is None:
        result = _json_response({"error": "not found"}, status=404)
      elif self.command not in allowed:
        result = _json_response({"error": "method not allowed"}, status=405)
      elif parsed.path == "/notify" and lan_client(self.client_address[0]):
        # TOP: for this device's own processes: from the LAN, anyone's messages went to every live view, comma connect's too
        self.close_connection = True  # its body isn't read
        result = _json_response({"error": "forbidden"}, status=403)
      elif parsed.path == "/schema":
        services = parse_qs(parsed.query).get("services", [""])[0]
        result = self._run(handle_get_schema(self.server.state, services))
      elif parsed.path == "/stream":
        # TOP: the opview app connects from the LAN, comma connect through athenad on this device
        lan_address = self.connection.getsockname()[0] if lan_client(self.client_address[0]) else None
        if lan_address is not None and (refusal := self._stream_refusal(parsed.query)) is not None:
          self.close_connection = True  # its body isn't read
          self._send(*_json_response(refusal.body, refusal.status), {**refusal.headers, "Connection": "close"})
          return
        deadline = time.monotonic() + STREAM_WAIT
        try:
          result = self._run(handle_get_stream(self.server.state, self._read_body(), self.headers.get_content_type(), lan_address,
                                               still_wanted=lambda: self._still_wanted(deadline),
                                               pairing_token=self._pairing_token(parsed.query)), timeout=STREAM_WAIT)
        except TimeoutError:
          result = _json_response({"error": "timeout", "message": "no stream session in time"}, status=504)
      else:  # /notify
        try:
          payload = json.loads(self._read_body())
        except Exception:
          result = _json_response({"error": "bad request"}, status=400)
        else:
          result = self._run(handle_post_notify(self.server.state, payload))
    except Exception as e:
      logging.getLogger("webrtcd").exception("Unhandled error handling %s", self.path)
      result = _json_response({"error": "exception", "message": type(e).__name__}, status=500)  # TOP: what it says is in the log

    self._send(*result)

  def do_GET(self) -> None:
    self._dispatch_request()

  def do_HEAD(self) -> None:
    self._dispatch_request()

  def do_POST(self) -> None:
    self._dispatch_request()

  def do_PUT(self) -> None:
    self._dispatch_request()

  def do_DELETE(self) -> None:
    self._dispatch_request()

  def do_PATCH(self) -> None:
    self._dispatch_request()

  def do_OPTIONS(self) -> None:
    self._dispatch_request()

  def log_message(self, format: str, *args: object) -> None:  # noqa: A002  # stdlib override
    # silence default access logging; errors are logged explicitly in _dispatch_request
    pass


class WebrtcdHTTPServer(ThreadingHTTPServer):
  daemon_threads = True
  allow_reuse_address = True
  state: ServerState
  loop: asyncio.AbstractEventLoop
  opview_api: Any = None  # TOP
  pairing: Any = None  # TOP: PairingGuard, without an opview_api
  params: Any = None  # TOP: for the opview check, a new Params() when not set


async def _shutdown(server: WebrtcdHTTPServer, state: ServerState, loop: asyncio.AbstractEventLoop) -> None:
  # stop accepting new HTTP connections (blocks until serve_forever returns, so
  # run it off the loop) then tear down active stream sessions.
  await loop.run_in_executor(None, server.shutdown)
  await on_shutdown(state)
  loop.stop()


def prewarm_stream_session_imports() -> None:
  from openpilot.system.webrtc.device.video import LiveStreamVideoStreamTrack
  from teleoprtc.builder import WebRTCAnswerBuilder
  assert LiveStreamVideoStreamTrack
  assert WebRTCAnswerBuilder


def watch_opview_host(host: str, params, shutdown) -> bool:
  """TOP (M1): webrtcd's address follows the opview toggle. It runs on for livestream or notcar when the toggle
  changes: bound to 127.0.0.1 the app can't reach it, on 0.0.0.0 the LAN still could. Then it ends, and manager
  starts it again (restart_if_crash) on the address bind_host gives. True when it ended it."""
  if bind_host(params) != host:
    logging.getLogger("webrtcd").info(f"opview {'on' if opview_enabled(params) else 'off'}: restarting off {host}")
    shutdown()
    return True
  return False


def webrtcd_thread(host: str, port: int, follow_opview: bool = False):
  logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler()])
  prewarm_start = time.monotonic()
  prewarm_stream_session_imports()
  prewarm_end = time.monotonic()
  logging.getLogger("webrtcd").info(f"webrtc prewarm finished in {(prewarm_end - prewarm_start) * 1000} ms")

  loop = asyncio.new_event_loop()
  asyncio.set_event_loop(loop)
  state = ServerState()
  # athenad asks for a stream right after we're up, but the request can die with its athena session
  loop.call_soon(schedule_teardown, state, 30.0)

  server = WebrtcdHTTPServer((host, port), WebrtcdHandler)
  server.state = state
  server.loop = loop
  server.params = Params()
  state.watching = Watching(server.params)
  try:
    from openpilot.top.system.opview_api.server import OpviewAPI
    server.opview_api = OpviewAPI()
  except Exception:
    logging.getLogger("webrtcd").exception("opview API failed to start")

  # serve HTTP on a daemon thread so the asyncio loop can own the main thread
  http_thread = threading.Thread(target=server.serve_forever, name="webrtcd-http", daemon=True)
  http_thread.start()

  shutting_down = False
  shutdown_task = None

  def request_shutdown() -> None:
    nonlocal shutting_down, shutdown_task
    if shutting_down:
      return
    shutting_down = True
    shutdown_task = loop.create_task(_shutdown(server, state, loop))

  for sig in (signal.SIGINT, signal.SIGTERM):
    loop.add_signal_handler(sig, request_shutdown)

  if follow_opview:
    def check_opview() -> None:
      if not shutting_down and not watch_opview_host(host, server.params, request_shutdown):
        loop.call_later(1., check_opview)
    loop.call_later(1., check_opview)

  def check_pairing() -> None:  # TOP
    if shutting_down:
      return
    loop.call_later(1., check_pairing)  # first: whatever goes wrong with this one, there's a next
    follow_watching(state)
    drop_unpaired(state, server.params)
  loop.call_later(1., check_pairing)

  try:
    loop.run_forever()
  finally:
    server.server_close()
    loop.close()


def main():
  parser = argparse.ArgumentParser(description="WebRTC daemon")
  # TOP: the opview app connects over the LAN; by default the address follows the toggle (bind_host)
  parser.add_argument("--host", type=str, default=None, help="Host to listen on")
  parser.add_argument("--port", type=int, default=5001, help="Port to listen on")
  args = parser.parse_args()

  if args.host is None:
    webrtcd_thread(bind_host(Params()), args.port, follow_opview=True)
  else:
    webrtcd_thread(args.host, args.port)


if __name__=="__main__":
  main()
