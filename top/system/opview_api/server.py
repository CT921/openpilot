"""
opview app API on webrtcd's HTTP server (port 5001), next to its /stream: settings, drives, playback, downloads.
Paths and JSON follow dashy (dragonpilot's web UI, port 5088) so the same app works on both; TOP's additions are marked.

webrtcd (system/webrtc/webrtcd.py, a stdlib ThreadingHTTPServer) hands every request under /api/, /media/ and
/download/ to OpviewAPI.handle(), on its own thread.

Pairing: everything here except /api/init needs the device's pairing code (OpviewPairingCode, shown with the opview
toggle in TOP settings), as the X-Opview-Token header or ?token= (video players can't set headers).
/stream (the live view) stays open as before for the existing opview app.
"""
import hmac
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
from openpilot.top.system.connection_limit import Turns
from openpilot.top.system.opview_api import routes
from openpilot.top.system.opview_api.pairing import pairing_code
from openpilot.top.system.opview_api.i18n import Translator, resolve_language
from openpilot.top.system.opview_api.settings import SettingError, SettingsAPI

API_VERSION = 1
TOKEN_HEADER = "X-Opview-Token"
OPEN_PATHS = {"/api/init"}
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

  def body(self) -> bytes:
    length = int(self.headers.get("Content-Length", 0) or 0)
    return self.handler.rfile.read(length) if length else b""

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
    h.end_headers()
    if self.method != "HEAD":
      h.wfile.write(body)

  def json(self, obj: Any, status: int = 200) -> None:
    self.send(status, json.dumps(obj).encode(), "application/json; charset=utf-8")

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
    "tim_signals": params.get_bool("TimSignals"),
    "personality_wheel": params.get_bool("DrivingPersonalitiesUIWheel"),
  }


class OpviewAPI:
  def __init__(self, params: Params | None = None, root: str | None = None):
    self.params = params or Params()
    self.root = os.path.realpath(root or routes.log_root())
    self.file_turns = Turns(FILE_JOBS)  # TOP (B-58)
    os.makedirs(self.root, exist_ok=True)
    pairing_code(self.params)
    self.settings = SettingsAPI(self.params)

  @staticmethod
  def handles(path: str) -> bool:
    return path.startswith(PROTECTED_PREFIXES)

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
      req.error(500, f"{type(e).__name__}: {e}")

  def _dispatch(self, req: Request) -> None:
    path = req.path
    if path not in OPEN_PATHS:
      if not hmac.compare_digest(req.token().encode(), pairing_code(self.params).encode()):
        return req.error(401, "pairing code required", code="unpaired")
      if not self.params.get_bool("IsOffroad") and (path.startswith(ONROAD_BLOCKED_PREFIXES) or path.endswith(ONROAD_BLOCKED_SUFFIXES)):
        return req.error(409, req.translator()(ONROAD_TEXT), code="onroad")

    get = req.method in ("GET", "HEAD")
    if path.startswith("/media/"):
      return self._file(req, path.removeprefix("/media/"), attachment=False) if get else req.error(405, "method not allowed")
    if path.startswith("/download/"):
      return self._file(req, path.removeprefix("/download/"), attachment=True) if get else req.error(405, "method not allowed")

    if (m := PARAM_PATH_RE.match(path)) is not None:
      if get:
        return self.get_param(req, m["key"])
      if req.method == "POST":
        return self.save_param(req, m["key"])
      return req.error(405, "method not allowed")

    handlers = {
      "/api/init": self.init,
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
    req.json({
      "isOffroad": self.params.get_bool("IsOffroad"),
      "top": {"api": API_VERSION, "pairing": True, "device_type": HARDWARE.get_device_type(),
              "version": self.params.get("Version") or "", "dongle_id": self.params.get("DongleId") or "",
              "hud": hud_settings(self.params)},
    })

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

  def files(self, req: Request) -> None:
    result = routes.list_files(req.query.get("path", "/"), self.root)
    if result is None:
      return req.error(404, "Invalid or Not Found Path")
    req.json(result)

  def routes(self, req: Request) -> None:
    req.json({"routes": routes.list_routes(self.root)})

  def manifest(self, req: Request) -> None:
    token = req.token() or None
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
