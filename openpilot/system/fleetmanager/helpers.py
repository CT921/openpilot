# otisserv - Copyright (c) 2019-, Rick Lan, dragonpilot community, and a number of other of contributors.
# Fleet Manager - [actuallylemoncurd](https://github.com/actuallylemoncurd), [AlexandreSato](https://github.com/alexandreSato), [ntegan1](https://github.com/ntegan1), [royjr](https://github.com/royjr), and [sunnyhaibin] (https://github.com/sunnypilot)
# Almost everything else - ChatGPT
# dirty PR pusher - mike8643
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
# THE SOFTWARE.
import bz2
import datetime
import io
import json
import os
import struct
import subprocess
import threading
import zipfile
from pathlib import Path
import capnp
import zstandard as zstd
from openpilot.cereal import log
from openpilot.common.hardware import PC
from openpilot.common.hardware.hw import Paths
from openpilot.common.time_helpers import MIN_DATE, MAX_DATE
from openpilot.system.loggerd.uploader import listdir_by_creation
from openpilot.tools.lib.route import SegmentName

# otisserv conversion
from openpilot.common.params import Params
from openpilot.top.system.connection_limit import Turns

pi = 3.1415926535897932384626
x_pi = 3.14159265358979324 * 3000.0 / 180.0
a = 6378245.0
ee = 0.00669342162296594323

params = Params()
# path to T.O.P screen recordings and error logs
if PC:
  COMMUNITY_PATH = os.path.join(str(Path.home()), ".comma", "community")
else:
  COMMUNITY_PATH = "/data/community"
ERROR_LOGS_PATH = os.path.join(COMMUNITY_PATH, "crashes", "")
ROUTE_TIMES_PATH = os.path.join(COMMUNITY_PATH, "fleetmanager", "route_times.json")


def list_files(path): # still used for footage
  return sorted(listdir_by_creation(path), reverse=True)


def list_file(path): # new function for screenrecords/error-logs
  if os.path.exists(path):
    files = os.listdir(path)
    sorted_files = sorted(files, reverse=True)
  else:
    return []  # Return an empty list if there are no files or directory
  return sorted_files


def is_valid_segment(segment):
  try:
    segment_to_segment_name(Paths.log_root(), segment)
    return True
  except (AssertionError, ValueError, IndexError):
    return False


def segment_to_segment_name(data_dir, segment):
  fake_dongle = "ffffffffffffffff"
  return SegmentName(str(os.path.join(data_dir, fake_dongle + "|" + segment)))


def all_segment_names():
  segments = []
  for segment in listdir_by_creation(Paths.log_root()):
    try:
      segments.append(segment_to_segment_name(Paths.log_root(), segment))
    except (AssertionError, ValueError, IndexError):  # skip non-segment dirs
      pass
  return segments


def segment_num(segment):
  return int(segment.rsplit("--", 1)[1])


def route_index():
  """{route: [segment, ...]} with segments in number order, from a single directory listing"""
  routes = {}
  for segment_name in all_segment_names():
    routes.setdefault(segment_name.time_str, []).append(segment_name.segment_num)
  return {route: [f"{route}--{n}" for n in sorted(nums)] for route, nums in routes.items()}


def segments_in_route(route):
  # match against the listing only, so a crafted route can't reach outside the log root
  prefix = route + "--"
  try:
    names = os.listdir(Paths.log_root())
  except OSError:
    return []
  # TOP: ASCII digits: isdigit() takes "²" too, which int() doesn't (a 500 for the route)
  nums = sorted(int(n[len(prefix):]) for n in names if n.startswith(prefix) and n[len(prefix):].isascii() and n[len(prefix):].isdigit())
  return [f"{prefix}{n}" for n in nums]


# ---- route start time ----
# Route names are a counter (000001a3--c20ba54385), not a date, and the counter can restart
# (e.g. params wiped), so the list is sorted by the wall time recorded in the logs.
# Without an RTC the clock boots at the systemd build time and only becomes valid after NTP/GPS,
# so the newest segment is the one most likely to carry a valid time. timed logs `clocks` with
# valid = system_time_valid() as it was on the device then; logs without it fall back to MIN_DATE.
SEGMENT_SECONDS = 60
LOG_NAMES = ("qlog.zst", "qlog.bz2", "qlog", "rlog.zst", "rlog.bz2", "rlog")
MAX_EVENT_BYTES = 64 * 1024 * 1024
MAX_SCAN_EVENTS = 20000  # clocks is ~1 Hz, normally found within the first few hundred events
MAX_SEGMENTS_BACK = 3  # segments without a clocks message to look past before using the fallback

_route_times_lock = threading.Lock()
_route_times = None  # {route: [last segment num, start epoch or None]}
# TOP (B-58): one scan of the logs for routes' start times at a time (single flight): a request during one gets what's
# known (the rest "unknown time", sorted last), instead of waiting for it. The scan (reading and decompressing logs)
# ran holding _route_times_lock, and every /footage queued behind it
_route_scan_lock = threading.Lock()
# TOP (B-58): routes still being recorded, as of their last segment: kept in memory only (the clock can still go valid
# in them), scanned again when a segment is added. They were scanned on every /footage while driving
_active_route_times: dict[str, list] = {}


def _time_plausible(t):
  return MIN_DATE.timestamp() < t < MAX_DATE.timestamp()


def _read_exact(f, n):
  buf = bytearray()
  while len(buf) < n:
    chunk = f.read(n - len(buf))
    if not chunk:
      raise EOFError("log truncated")
    buf += chunk
  return bytes(buf)


def _read_event(f):
  """Read exactly one capnp message from a stream, so a log is only decompressed as far as needed."""
  head = _read_exact(f, 4)
  nseg = struct.unpack("<I", head)[0] + 1
  if nseg > 512:
    raise ValueError("not a capnp message")
  sizes = _read_exact(f, 4 * nseg)
  pad = _read_exact(f, 4) if nseg % 2 == 0 else b""  # segment table is padded to 8 bytes
  body_len = 8 * sum(struct.unpack(f"<{nseg}I", sizes))
  if body_len > MAX_EVENT_BYTES:
    raise ValueError("first event too large")
  data = head + sizes + pad + _read_exact(f, body_len)
  for event in log.Event.read_multiple_bytes(data):
    return event
  raise ValueError("empty message")


def _segment_clock_from(f):
  init = _read_event(f)  # loggerd writes initData first
  if init.which() != "initData":
    raise ValueError("no initData")
  mono0, wall0 = init.logMonoTime, init.initData.wallTimeNanos / 1e9
  try:
    for _ in range(MAX_SCAN_EVENTS):
      event = _read_event(f)
      if event.which() == "clocks":
        # back-date to the segment start with the monotonic clock, in case the time was set in between
        return event.clocks.wallTimeNanos / 1e9 - (event.logMonoTime - mono0) / 1e9, event.valid
  except (EOFError, ValueError, capnp.KjException, zstd.ZstdError, OSError):  # end of a (still growing) log
    pass
  return wall0, None


def segment_clock(segment):
  """(wall time the segment started, valid) where valid is True/False from timed's clocks message,
     or None when the log has none; returns None if the segment has no readable log."""
  seg_dir = os.path.join(Paths.log_root(), segment)
  for name in LOG_NAMES:
    fn = os.path.join(seg_dir, name)
    if not os.path.isfile(fn):
      continue
    try:
      with open(fn, "rb") as raw:
        if name.endswith(".zst"):
          with zstd.ZstdDecompressor().stream_reader(raw, read_across_frames=True) as f:
            return _segment_clock_from(f)
        elif name.endswith(".bz2"):
          with bz2.open(raw, "rb") as f:
            return _segment_clock_from(f)
        return _segment_clock_from(raw)
    except Exception:  # empty or corrupt: try the next log
      continue
  return None


def route_start_time(segments):
  """Route start (epoch s), or None if the clock was never valid during the route."""
  fallback = None
  looked = 0
  for segment in reversed(segments):  # newest first: the clock only goes invalid -> valid
    clock = segment_clock(segment)
    if clock is None:
      continue
    t, valid = clock
    start = t - segment_num(segment) * SEGMENT_SECONDS
    if valid is not None:
      return start if valid else None
    if fallback is None:
      fallback = start if _time_plausible(t) else False
    looked += 1
    if looked >= MAX_SEGMENTS_BACK:
      break
  return fallback or None


def _load_route_times():
  global _route_times
  if _route_times is None:
    try:
      with open(ROUTE_TIMES_PATH) as f:
        _route_times = {k: v for k, v in json.load(f).items() if isinstance(v, list) and len(v) == 2}
    except (OSError, ValueError, AttributeError):
      _route_times = {}
  return _route_times


def _save_route_times(times):
  try:
    os.makedirs(os.path.dirname(ROUTE_TIMES_PATH), exist_ok=True)
    tmp = ROUTE_TIMES_PATH + ".tmp"
    with open(tmp, "w") as f:
      json.dump(times, f)
    os.replace(tmp, ROUTE_TIMES_PATH)
  except OSError:
    pass  # cache only


def routes_by_time():
  """[(route, start epoch or None)], newest first; routes with no valid clock go last. TOP (B-58): the logs are scanned
  outside _route_times_lock, by one request at a time (_route_scan_lock): one coming during a scan gets None for the
  routes not known yet. A route being recorded is known as of its last segment (_active_route_times)."""
  index = route_index()
  with _route_times_lock:
    known = dict(_load_route_times())
  known_active = dict(_active_route_times)
  scanning = _route_scan_lock.acquire(blocking=False)
  found: dict[str, list] = {}
  active: dict[str, list] = {}
  routes = []
  try:
    for route, segments in index.items():
      last = segment_num(segments[-1])
      finished = not os.path.exists(os.path.join(Paths.log_root(), segments[-1], "rlog.lock"))
      cached = known.get(route) if finished else known_active.get(route)
      if cached is not None and cached[0] == last:
        start = cached[1]
      elif scanning:
        start = route_start_time(segments)
        (found if finished else active)[route] = [last, start]
      else:
        start = None  # being scanned by another request
      routes.append((route, start))
  finally:
    if scanning:
      _route_scan_lock.release()
  if scanning:
    with _route_times_lock:
      times = _load_route_times()
      gone = [r for r in times if r not in index]
      for route in gone:
        del times[route]
      times.update(found)
      if found or gone:
        _save_route_times(times)
    for route in [r for r in _active_route_times if r not in index or r in found]:
      del _active_route_times[route]
    _active_route_times.update(active)
  routes.sort(key=lambda r: (r[1] is not None, r[1] or 0, r[0]), reverse=True)
  return routes


def route_time_utc(start):
  """Server-side text; the page rewrites it in the browser's local time zone."""
  if start is None:
    return "unknown time"
  return datetime.datetime.fromtimestamp(start, datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")


# ---- thumbnails ----
# The device ffmpeg is now comma-deps-ffmpeg (v0.11.2): no gif encoder/muxer, so make a jpeg (mjpeg + image2).
THUMBNAIL_NAMES = ("preview.jpg", "preview.gif")  # preview.gif: made by older builds' full ffmpeg
# TOP (B-58): 2 thumbnails made at once, each waiting for a turn up to THUMBNAIL_WAIT s, with at most THUMBNAIL_QUEUE
# waiting (each holds a server thread): past either, ThumbnailBusy (503, the page asks again). They waited without
# a limit, as many as came. A browser has up to 6 requests going: 2 made, 4 waiting
THUMBNAIL_WAIT = 30.
THUMBNAIL_QUEUE = 4
_thumbnail_turns = Turns(2, wait=THUMBNAIL_WAIT, queue=THUMBNAIL_QUEUE)


class ThumbnailBusy(Exception):
  pass


def route_thumbnail(route, make=True):
  """Path to the route's thumbnail, made from its first segment's qcamera on first request; None if impossible. TOP: make False,
  while driving: only one that's there"""
  segments = segments_in_route(route)
  if not segments:
    return None
  seg_dir = os.path.join(Paths.log_root(), segments[0])
  out = os.path.join(seg_dir, THUMBNAIL_NAMES[0])

  def existing():
    for name in THUMBNAIL_NAMES:
      fn = os.path.join(seg_dir, name)
      if os.path.isfile(fn) and os.path.getsize(fn) > 0:
        return fn
    return None

  if (fn := existing()) is not None:
    return fn
  if not make:
    return None
  src = os.path.join(seg_dir, "qcamera.ts")
  if not os.path.isfile(src):
    return None
  turn = _thumbnail_turns.take()
  if turn is None:
    raise ThumbnailBusy(route)
  try:
    if (fn := existing()) is not None:  # made by a concurrent request
      return fn
    tmp = out + ".tmp"
    try:
      for ss in ("5", "0"):  # 0: segment shorter than 5 s
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", ss, "-i", src,
                        "-frames:v", "1", "-q:v", "5", "-f", "image2", "-c:v", "mjpeg", tmp],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        # exit code is unreliable here: some ffmpeg builds exit 0 when nothing was written
        if os.path.isfile(tmp) and os.path.getsize(tmp) > 0:
          os.replace(tmp, out)
          return out
    except (OSError, subprocess.SubprocessError):
      pass
    finally:
      if os.path.exists(tmp):
        os.remove(tmp)
  finally:
    turn.release()
  return None


# ---- rlog download ----
RLOG_NAMES = ("rlog.zst", "rlog.bz2", "rlog")
RLOG_CHUNK_SIZE = 1024 * 1024


def rlog_path(segment):
  """Path to the segment's rlog, or None if missing or still being written."""
  root = Paths.log_root()
  try:
    if segment not in os.listdir(root):  # also blocks path traversal
      return None
  except OSError:
    return None
  seg_dir = os.path.join(root, segment)
  if os.path.exists(os.path.join(seg_dir, "rlog.lock")):
    return None
  for name in RLOG_NAMES:
    fn = os.path.join(seg_dir, name)
    if os.path.isfile(fn):
      return fn
  return None


def rlogs_in_route(route):
  """[(path, arcname)] for every finished rlog in the route, device layout: <segment>/rlog.zst"""
  segments = sorted(segments_in_route(route), key=lambda s: int(s.rsplit("--", 1)[1]))
  files = []
  for segment in segments:
    fn = rlog_path(segment)
    if fn is not None:
      files.append((fn, segment + "/" + os.path.basename(fn)))
  return files


def dongle_prefix():
  dongle_id = params.get("DongleId")
  return f"{dongle_id}_" if dongle_id else ""


def file_stream(fn, chunk_size=RLOG_CHUNK_SIZE):
  with open(fn, "rb") as f:
    while chunk := f.read(chunk_size):
      yield chunk


class _ZipSink(io.RawIOBase):
  """Write-only, unseekable buffer: zipfile falls back to data descriptors, so the zip can be streamed."""
  def __init__(self):
    self._buf = bytearray()

  def writable(self):
    return True

  def write(self, b):
    self._buf += b
    return len(b)

  def drain(self):
    data = bytes(self._buf)
    self._buf.clear()
    return data


def zip_stream(files, chunk_size=RLOG_CHUNK_SIZE):
  """Stream a ZIP_STORED archive (rlogs are already compressed) without temp files."""
  sink = _ZipSink()
  with zipfile.ZipFile(sink, mode="w", compression=zipfile.ZIP_STORED) as zf:
    for fn, arcname in files:
      zinfo = zipfile.ZipInfo.from_file(fn, arcname)
      zinfo.compress_type = zipfile.ZIP_STORED
      with open(fn, "rb") as src, zf.open(zinfo, mode="w") as dst:
        while chunk := src.read(chunk_size):
          dst.write(chunk)
          yield sink.drain()
  yield sink.drain()  # central directory


# comma-deps-ffmpeg has no concat: protocol and no aac_adtstoasc bsf, so:
# - full routes are byte-concatenated into stdin (what the concat: protocol did)
# - qcamera audio (RecordAudio, ADTS in .ts) is re-encoded to AAC for mp4; video is still copied
REMUX_CODECS = ["-map", "0", "-c:v", "copy", "-c:a", "aac"]


def _feed_files(stdin, files, chunk_size):
  try:
    for fn in files:
      with open(fn, "rb") as f:
        while chunk := f.read(chunk_size):
          stdin.write(chunk)
  except (OSError, ValueError):  # ffmpeg exited / client went away
    pass
  finally:
    try:
      stdin.close()
    except OSError:
      pass


def ffmpeg_mp4_concat_wrap_process_builder(files, cameratype, chunk_size=1024*512):
  command_line = ["ffmpeg", "-loglevel", "error"]
  if not cameratype == "qcamera":
    command_line += ["-f", "hevc"]
  command_line += ["-r", "20"]
  command_line += ["-i", "pipe:0"]
  command_line += REMUX_CODECS
  if not cameratype == "qcamera":
    command_line += ["-vtag", "hvc1"]
  command_line += ["-f", "mp4"]
  command_line += ["-movflags", "empty_moov"]
  command_line += ["-"]
  process = subprocess.Popen(
    command_line, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    bufsize=chunk_size
  )
  threading.Thread(target=_feed_files, args=(process.stdin, files, chunk_size), daemon=True).start()
  return process


def ffmpeg_mp4_wrap_process_builder(filename):
  """Returns a process that will wrap the given filename
     inside a mp4 container, for easier playback by browsers
     and other devices. Primary use case is streaming segment videos
     to the vidserver tool.
     filename is expected to be a pathname to one of the following
       /path/to/a/qcamera.ts
       /path/to/a/dcamera.hevc
       /path/to/a/ecamera.hevc
       /path/to/a/fcamera.hevc
  """
  basename = filename.rsplit("/")[-1]
  extension = basename.rsplit(".")[-1]
  command_line = ["ffmpeg"]
  if extension == "hevc":
    command_line += ["-f", "hevc"]
  command_line += ["-r", "20"]
  command_line += ["-i", filename]
  command_line += REMUX_CODECS
  if extension == "hevc":
    command_line += ["-vtag", "hvc1"]
  command_line += ["-f", "mp4"]
  command_line += ["-movflags", "empty_moov"]
  command_line += ["-"]
  return subprocess.Popen(
    command_line, stdout=subprocess.PIPE
  )


def ffplay_mp4_wrap_process_builder(file_name):
  command_line = ["ffmpeg"]
  command_line += ["-i", file_name]
  command_line += ["-c", "copy"]
  command_line += ["-map", "0"]
  command_line += ["-f", "mp4"]
  command_line += ["-movflags", "empty_moov"]
  command_line += ["-"]
  return subprocess.Popen(
    command_line, stdout=subprocess.PIPE
  )
