"""
opview app API on webrtcd's HTTP server (port 5001), next to its /stream: settings, drives, playback, downloads.
Paths and JSON follow dashy (dragonpilot's web UI, port 5088) so the same app works on both; TOP's additions are marked.

webrtcd (system/webrtc/webrtcd.py, a stdlib ThreadingHTTPServer) hands every request under /api/, /media/ and
/download/ to OpviewAPI.handle(), on its own thread.

Pairing: everything here except /api/init needs the device's pairing code (OpviewPairingCode, shown with the opview
toggle in TOP settings), as the X-Opview-Token header or ?token= (video players can't set headers). Too many other wrong
codes: 429 (pairing.py). /stream (the live view) needs it too unless OpviewStreamPairing is turned off, which /api/init tells:
older opview apps don't send it there. It only reads: webrtcd takes no openpilot messages from the LAN.
A paired app asks for the device's key once (/api/device_key), and /api/init?nonce= proves with it that this is the same device
(pairing.py's device_proof), before the app sends it the code.
"""
import json
import mimetypes
import os
import re
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import ParseResult, parse_qs, unquote

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.common.hardware import HARDWARE
from openpilot.system.ui.lib.multilang import tr_noop
from openpilot.top.mapd import road_level
from openpilot.top.system.connection_limit import Turns
from openpilot.top.system.opview_api import routes
from openpilot.top.system.opview_api.camera_voice import CameraVoiceAPI
from openpilot.top.system.opview_api.pairing import TOKEN_HEADER, PairingGuard, device_key, device_proof, pairing_code, stream_pairing
from openpilot.top.system.opview_api.i18n import Translator, resolve_language
from openpilot.top.system.opview_api.errors import ApiError
from openpilot.top.system.opview_api.home import HomeAPI
from openpilot.top.system.opview_api.nav import NavAPI
from openpilot.top.system.opview_api.settings import SettingError, SettingsAPI, long_available
from openpilot.top.system.opview_api.ssh import SshAPI
from openpilot.top.system.opview_api.update import UpdateAPI

API_VERSION = 1
NAV_PAGE = "/nav"  # TOP: navigation from the phone's browser (nav.html: a page, no data, it asks for the pairing code)
NAV_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nav.html")
OPEN_PATHS = {"/api/init", NAV_PAGE}
PROTECTED_PREFIXES = ("/api/", "/media/", "/download/")
# big files: not while driving, loggerd is writing to the same disk
ONROAD_BLOCKED_PREFIXES = ("/download/",)
ONROAD_BLOCKED_SUFFIXES = (".hevc", ".zst")
ONROAD_TEXT = tr_noop("Not available while driving.")

PARAM_PATH_RE = re.compile(r"^/api/settings/params/(?P<key>[^/]+)$")
RANGE_RE = re.compile(r"^bytes=(?P<start>\d*)-(?P<end>\d*)$")
CHUNK_SIZE = 256 * 1024
# TOP (B-58): files sent at once (/media, /download), each holding a server thread and the file for as long as the
# client takes: past it, 503, and webrtcd's connections are left for the API and the live view (the app's players ask
# again)
FILE_JOBS = 4
CONTENT_TYPES = {".ts": "video/mp2t", ".hevc": "video/hevc", ".zst": "application/zstd"}  # system mime.types may lack them


class Request:
  def __init__(self, handler: BaseHTTPRequestHandler, url: ParseResult):
    self.handler = handler
    self.method = handler.command
    self.path = unquote(url.path)
    self.query = {k: v[0] for k, v in parse_qs(url.query).items()}
    self.headers = handler.headers
    self.body_read = False

  def body(self) -> bytes:
    self.body_read = True
    length = int(self.headers.get("Content-Length", 0) or 0)
    return self.handler.rfile.read(length) if length else b""

  def body_left(self) -> bool:
    try:
      return not self.body_read and int(self.headers.get("Content-Length", 0) or 0) > 0
    except ValueError:
      return True

  def token(self) -> str:
    return self.headers.get(TOKEN_HEADER) or self.query.get("token") or ""

  def translator(self) -> Translator:
    return Translator(resolve_language(self.query.get("lang"), self.headers.get("Accept-Language")))

  def send(self, status: int, body: bytes, content_type: str, headers: dict[str, str] | None = None) -> None:
    h = self.handler
    h.send_response(status)
    h.send_header("Content-Type", content_type)
    h.send_header("Content-Length", str(len(body)))
    for k, v in (headers or {}).items():
      h.send_header(k, v)
    if self.body_left():
      # TOP: answered without reading its body (unpaired, onroad, 404/405): on this keep-alive connection the body would be
      # read as the next request and the client's next request get a 400, so the connection closes, and the client is told
      h.send_header("Connection", "close")
      h.close_connection = True
    h.end_headers()
    if self.method != "HEAD":
      h.wfile.write(body)

  def json(self, obj: Any, status: int = 200, headers: dict[str, str] | None = None) -> None:
    self.send(status, json.dumps(obj).encode(), "application/json; charset=utf-8", headers)

  def error(self, status: int, message: str, **extra) -> None:
    self.json({"error": message, **extra}, status=status)


def hud_settings(params: Params) -> dict:
  """The device's display settings the app's live view draws TOP's HUD with (not sensitive: no pairing needed)"""
  try:
    speed_limit_mode = int(params.get("SpeedLimitMode", return_default=True) or 0)
  except (TypeError, ValueError):
    speed_limit_mode = 0
  return {
    "is_metric": params.get_bool("IsMetric"),
    "speed_limit_mode": speed_limit_mode,
    "speed_limit_sign": "always" if params.get("SpeedLimitSign", return_default=True) == 1 else "cameras",
    "tim_signals": params.get_bool("TimSignals"),
    "personality_wheel": params.get_bool("DrivingPersonalitiesUIWheel"),
    "long_control": long_available(params) is not False,
  }


class OpviewAPI:
  def __init__(self, params: Params | None = None, root: str | None = None):
    self.params = params or Params()
    self.root = os.path.realpath(root or routes.log_root())
    self.file_turns = Turns(FILE_JOBS)  # TOP (B-58)
    os.makedirs(self.root, exist_ok=True)
    pairing_code(self.params)
    device_key(self.params)  # here, not by two requests at once
    self.pairing = PairingGuard(self.params)
    self.settings = SettingsAPI(self.params)
    # TOP: a state (GET /api/<name>), and what changes it (POST /api/<name>/<action>)
    self.nav = NavAPI(self.params)
    self.camera_voice = CameraVoiceAPI(self.params)
    self.home = HomeAPI(self.params)
    self.update = UpdateAPI(self.params, may_start=self.home.may_start)
    self.ssh = SshAPI(self.params)

  @staticmethod
  def handles(path: str) -> bool:
    return path.startswith(PROTECTED_PREFIXES) or path == NAV_PAGE

  def handle(self, handler: BaseHTTPRequestHandler, url: ParseResult) -> None:
    req = Request(handler, url)
    try:
      self._dispatch(req)
    except (BrokenPipeError, ConnectionResetError, TimeoutError):
      # the app went away mid download, or stopped sending or reading past webrtcd's socket timeout (F-25): nothing in the
      # API waits on anything else, so a timeout here is the client's socket
      pass
    except Exception as e:
      cloudlog.exception(f"opview: {req.method} {req.path} failed")
      req.error(500, type(e).__name__)  # its message (paths, what was sent) is in the log
    finally:
      if req.body_left():  # TOP: not answered through send() (the client went away): no next request from its body either
        handler.close_connection = True

  def _dispatch(self, req: Request) -> None:
    path = req.path
    if path not in OPEN_PATHS:
      if (refusal := self.pairing.check(req.handler.client_address[0], req.token())) is not None:
        return req.json(refusal.body, refusal.status, refusal.headers)
      if not self.params.get_bool("IsOffroad") and (path.startswith(ONROAD_BLOCKED_PREFIXES) or path.endswith(ONROAD_BLOCKED_SUFFIXES)):
        return req.error(409, req.translator()(ONROAD_TEXT), code="onroad")

    get = req.method in ("GET", "HEAD")
    if path.startswith("/media/"):
      return self._file(req, path.removeprefix("/media/"), attachment=False) if get else req.error(405, "method not allowed")
    if path.startswith("/download/"):
      return self._file(req, path.removeprefix("/download/"), attachment=True) if get else req.error(405, "method not allowed")

    if path == NAV_PAGE:
      return self.nav_page(req) if get else req.error(405, "method not allowed")
    for name, api in (("/api/nav", self.nav), ("/api/update", self.update), ("/api/camera_voice", self.camera_voice),
                      ("/api/home", self.home), ("/api/ssh", self.ssh)):
      if path == name or path.startswith(name + "/"):
        return self.actions(req, name, api, get)

    if (m := PARAM_PATH_RE.match(path)) is not None:
      if get:
        return self.get_param(req, m["key"])
      if req.method == "POST":
        return self.save_param(req, m["key"])
      return req.error(405, "method not allowed")

    if path == "/api/road_level":
      return self.road_level(req) if req.method == "POST" else req.error(405, "method not allowed")

    handlers = {
      "/api/init": self.init,
      "/api/device_key": self.device_key,  # TOP
      "/api/settings": self.settings_schema,
      "/api/files": self.files,
      "/api/routes": self.routes,  # TOP
      "/api/manifest.m3u8": self.manifest,
    }
    if path not in handlers:
      return req.error(404, "not found")
    if not get:
      return req.error(405, "method not allowed")
    handlers[path](req)

  def init(self, req: Request) -> None:
    top = {"api": API_VERSION, "pairing": True, "stream_pairing": stream_pairing(self.params), "camera_switch": True, "live_picture": True,
           "camera_voice": True, "home": True, "device_type": HARDWARE.get_device_type(),
           "version": self.params.get("Version") or "", "dongle_id": self.params.get("DongleId") or "",
           "hud": hud_settings(self.params)}
    proof = device_proof(self.params, req.query.get("nonce", ""), req.handler.connection.getsockname()[0])
    if proof is not None:
      top["proof"] = proof
    req.json({"isOffroad": self.params.get_bool("IsOffroad"), "top": top})

  def device_key(self, req: Request) -> None:
    """TOP: for the app that has just paired, to know this device by from now on"""
    req.json({"key": device_key(self.params)}, headers={"Cache-Control": "no-store"})

  def nav_page(self, req: Request) -> None:
    with open(NAV_HTML, "rb") as f:
      req.send(200, f.read(), "text/html; charset=utf-8", {"Cache-Control": "no-cache"})

  def actions(self, req: Request, name: str, api: NavAPI | UpdateAPI | CameraVoiceAPI | HomeAPI | SshAPI, get: bool) -> None:
    """TOP: GET /api/nav (state), POST /api/nav/<action> (NavAPI.actions: search, destination, favorite, token, ...). /api/update
    (UpdateAPI.actions: check, start, install) /api/camera_voice (CameraVoiceAPI.actions: start, clip, save, reset), /api/home (offroad_mode) and
    /api/ssh (SshAPI.actions: key, request, forget, host) the same"""
    if req.path == name:
      return req.json(api.status()) if get else req.error(405, "method not allowed")
    action = api.actions().get(req.path.removeprefix(name + "/"))
    if action is None:
      return req.error(404, "not found")
    if req.method != "POST":
      return req.error(405, "method not allowed")
    try:
      body = json.loads(req.body() or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
      return req.error(400, "body must be JSON")
    if not isinstance(body, dict):
      return req.error(400, "body must be a JSON object")
    try:
      req.json(action(body))
    except ApiError as e:
      req.error(e.status, e.message, code=e.code)

  def settings_schema(self, req: Request) -> None:
    req.json(self.settings.schema(req.translator()))

  def get_param(self, req: Request, key: str) -> None:
    try:
      req.json({"key": key, "value": self.settings.get(key)})
    except SettingError as e:
      req.error(e.status, e.message)

  def save_param(self, req: Request, key: str) -> None:
    try:
      data = json.loads(req.body())
    except (json.JSONDecodeError, UnicodeDecodeError):
      return req.error(400, "body must be JSON")
    if not isinstance(data, dict) or "value" not in data:
      return req.error(400, "value is required in body")
    try:
      value = self.settings.put(key, data["value"])
    except SettingError as e:
      return req.error(e.status, req.translator()(e.message) if e.status == 409 else e.message)
    cloudlog.info(f"opview: {key} = {value!r}")
    req.json({"status": "success", "key": key, "value": value})

  def road_level(self, req: Request) -> None:
    """TOP: {"level": "elevated" | "surface"}: the road the driver says the car is on, where there's one over the other
    (liveMapDataTOP.roadLevel in the live view). Nothing where there isn't"""
    try:
      data = json.loads(req.body())
    except (json.JSONDecodeError, UnicodeDecodeError):
      return req.error(400, "body must be JSON")
    level = data.get("level") if isinstance(data, dict) else None
    if level not in road_level.LEVELS:
      return req.error(400, f"level must be one of {', '.join(road_level.LEVELS)}")
    road_level.choose(self.params, level, block=True)
    cloudlog.info(f"opview: road level {level}")
    req.json({"status": "success", "level": level})

  def files(self, req: Request) -> None:
    result = routes.list_files(req.query.get("path", "/"), self.root)
    if result is None:
      return req.error(404, "Invalid or Not Found Path")
    req.json(result)

  def routes(self, req: Request) -> None:
    req.json({"routes": routes.list_routes(self.root)})

  def manifest(self, req: Request) -> None:
    # TOP: in the addresses of the segments only for a player that had it in this one's (it can't send headers): one that sent it as a
    # header sends that with each of them too
    token = req.query.get("token") or None
    if route := req.query.get("route"):
      manifest = routes.route_manifest(route, self.root, token)
      if manifest is None:
        return req.error(404, "route not found")
    else:
      file = req.query.get("file", "").lstrip("/")
      if not file or routes.safe_path(file, self.root) is None:
        return req.error(400, "file parameter is required")
      manifest = routes.file_manifest(file, token)
    req.send(200, manifest.encode(), "application/vnd.apple.mpegurl")

  def _file(self, req: Request, rel: str, attachment: bool) -> None:
    """/media plays a file, /download saves it (attachment). Single byte ranges for the video players."""
    path = routes.safe_path(rel, self.root)
    if path is None or not os.path.isfile(path):
      return req.error(404, "file not found")
    size = os.path.getsize(path)
    start, end = 0, size - 1
    status = 200
    headers = {"Accept-Ranges": "bytes"}
    if (rng := req.headers.get("Range")) is not None:
      m = RANGE_RE.match(rng.strip())
      if m is None or (not m["start"] and not m["end"]):
        return req.send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
      if m["start"]:
        start, end = int(m["start"]), min(int(m["end"]) if m["end"] else size - 1, size - 1)
      else:  # suffix: the last n bytes
        start = max(size - int(m["end"]), 0)
      if start > end or start >= size:
        return req.send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
      status = 206
      headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    if attachment:
      name = os.path.relpath(path, self.root).replace(os.sep, "_")  # 0000002a--b4c8e1f2d3--7_fcamera.hevc
      headers["Content-Disposition"] = f'attachment; filename="{name}"'
    if req.method == "HEAD":
      return self._file_headers(req, path, status, start, end, headers)

    # TOP (B-58): a turn to send it (FILE_JOBS), given back however the sending ends
    turn = self.file_turns.take()
    if turn is None:
      return req.send(503, b"busy sending other files, try again", "text/plain", {"Retry-After": "1"})
    try:
      self._file_headers(req, path, status, start, end, headers)
      with open(path, "rb") as f:
        f.seek(start)
        remaining = end - start + 1
        while remaining > 0:
          chunk = f.read(min(CHUNK_SIZE, remaining))
          if not chunk:
            break
          req.handler.wfile.write(chunk)
          remaining -= len(chunk)
    finally:
      turn.release()

  @staticmethod
  def _file_headers(req: Request, path: str, status: int, start: int, end: int, headers: dict[str, str]) -> None:
    h = req.handler
    h.send_response(status)
    content_type = CONTENT_TYPES.get(os.path.splitext(path)[1]) or mimetypes.guess_type(path)[0] or "application/octet-stream"
    h.send_header("Content-Type", content_type)
    h.send_header("Content-Length", str(end - start + 1))
    for k, v in headers.items():
      h.send_header(k, v)
    h.end_headers()
