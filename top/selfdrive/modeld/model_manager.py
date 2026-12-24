#!/usr/bin/env python3
"""
TOP: gets the driving model picked in settings ready for modeld (see driving_models.py).
Fetches the model list, downloads the picked ONNX (sha256 checked, not over a metered connection) and compiles it with
this branch's tinygrad. Once it's ready, onroad with openpilot not engaged and the car stopped, it restarts onroad so
modeld loads it. Offroad, the next drive loads it.

The compile only starts while openpilot isn't engaged and is paused (SIGSTOP) while it is. It runs at the lowest
priority, onroad only on the little cores, and is the first thing the OOM killer takes.
"""
import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import requests

from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.top.selfdrive.modeld.driving_models import ACTIVE_PARAM, ACTIVE_STOCK, COMPILE_ENV, COMPILE_SCRIPT, LIST_PARAM, \
  MAX_MANIFEST_BYTES, STATUS_PARAM, TINYGRAD_DIR, DrivingModel, is_compiled, load_manifest, manifest_url, models_root, onnx_path, parse_manifest, \
  compile_failed_marker, compile_given_up, failed_marker, gave_up, note_compile_failure, pkl_path, selected_model

MANIFEST_DELAY = 10            # first fetch after start
MANIFEST_INTERVAL = 60 * 60
MANIFEST_RETRY = 5 * 60        # after a failed fetch
RETRY_AFTER_FAILURE = 15 * 60  # download or compile failed: try again later, or when another model is picked
COMPILE_TIMEOUT = 60 * 60      # compile time, not counting pauses
COMPILE_PID = "compile.pid"    # TOP (B-76): the running compile's process group (it's in a session of its own)
STATUS_REFRESH_S = 30.         # TOP (B-76): the status written again while busy (power_monitoring's BUSY_MODEL_STALE_S)
BUSY_STATES = ("downloading", "compiling", "paused")
ONROAD_CORES = {1, 2, 3}       # the realtime processes run on 0 (ui) and 4-7
CHUNK = 1 << 20
SLOW_WINDOW = 5 * 60           # TOP: a download (or the list) that gets under SLOW_BYTES in this long is given up, tried
SLOW_BYTES = 1 << 20           # again later (RETRY_AFTER_FAILURE): ~3.5 KB/s, ~100 MB in eight hours
COMPILE_LOG = "compile.log"
WORK_DIR = "work"              # compile_onnx.py's cwd: it puts its temp file there


class Cancelled(Exception):
  pass


class CompileFailed(RuntimeError):
  """TOP: the compiler's own error (it exited with one) or too long: counted, and kept (note_compile_failure). Not one
  killed by a signal (out of memory, the device shutting down): only tried again later"""


def file_sha256(path: Path, cancelled: threading.Event) -> str:
  h = hashlib.sha256()
  with open(path, "rb") as f:
    while chunk := f.read(CHUNK):
      if cancelled.is_set():
        raise Cancelled
      h.update(chunk)
  return h.hexdigest()


def durable_replace(tmp: Path, dest: Path) -> None:
  """os.replace that a power cut right after (the car turned off) doesn't undo or leave empty: data, then rename, on disk."""
  with open(tmp, "rb") as f:
    os.fsync(f.fileno())
  os.replace(tmp, dest)
  fd = os.open(dest.parent, os.O_RDONLY)
  try:
    os.fsync(fd)
  finally:
    os.close(fd)


def chunks(r, size: int, clock: Callable[[], float] | None = None, window: float = SLOW_WINDOW,
           min_bytes: int = SLOW_BYTES) -> Iterator[bytes]:
  """TOP: the body as it comes (each read returns what came, up to size, after one read of the socket), given up with
  TimeoutError when under min_bytes came in window seconds. iter_content waited for size bytes: data dripping in (a
  byte a minute, under the read timeout) never made a chunk, so no cancel, no metered check and no end"""
  read1 = getattr(getattr(r, "raw", None), "read1", None)  # urllib3's
  source = r.iter_content(size) if read1 is None else iter(lambda: read1(size, decode_content=True) or b"", b"")
  clock = clock or time.monotonic
  start, got = clock(), 0
  for chunk in source:
    yield chunk
    got += len(chunk)
    now = clock()
    if now - start >= window:
      if got < min_bytes:
        raise TimeoutError(f"under {min_bytes} bytes in {window:.0f} s")
      start, got = now, 0


class Metered(Exception):
  """TOP: the network turned metered (cellular) during a download: wait for Wi-Fi and start over"""


def download(model: DrivingModel, dest: Path, progress: Callable[[int], None], cancelled: threading.Event, get=requests.get,
             metered: threading.Event | None = None) -> None:
  """The model's ONNX to dest, trying its urls in order. Only a file with the listed size and sha256 ends up at dest.
  Stops with Metered as soon as metered is set: ~100 MB not over cellular."""
  tmp = dest.with_name(f"{dest.name}.{threading.get_ident()}.part")
  errors = []
  for url in model.urls:
    try:
      h, size = hashlib.sha256(), 0
      with get(url, stream=True, timeout=(15, 60)) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
          for chunk in chunks(r, CHUNK):
            if cancelled.is_set():
              raise Cancelled
            if metered is not None and metered.is_set():
              raise Metered
            size += len(chunk)
            if size > model.size:
              raise ValueError("bigger than the list says")
            f.write(chunk)
            h.update(chunk)
            progress(size * 100 // model.size)
      if size != model.size or h.hexdigest() != model.sha256:
        raise ValueError(f"got {size} bytes with sha256 {h.hexdigest()[:12]}, the list says {model.size} and {model.sha256[:12]}")
      if cancelled.is_set():  # not put back after the manager gave up waiting for this one and pruned
        raise Cancelled
      durable_replace(tmp, dest)
      return
    except (Cancelled, Metered):
      tmp.unlink(missing_ok=True)
      raise
    except Exception as e:
      cloudlog.exception(f"driving model {model.id}: download from {url} failed")
      errors.append(str(e))
  tmp.unlink(missing_ok=True)
  raise RuntimeError("download failed: " + "; ".join(errors))


def signal_group(pid: int, sig: int) -> None:
  """TOP: a compile that just exited is no error: ProcessLookupError used to replace the Cancelled being raised"""
  try:
    os.killpg(pid, sig)
  except ProcessLookupError:
    pass


def set_affinity(pid: int, cores: set[int]) -> None:
  # every thread of the process; threads started later inherit it
  try:
    for tid in os.listdir(f"/proc/{pid}/task"):
      os.sched_setaffinity(int(tid), cores)
  except (OSError, AttributeError):
    pass


def lower_priority(pid: int, cores: set[int]) -> None:
  # right after the start, before the compiler starts its threads (they inherit nice and affinity)
  try:
    with open(f"/proc/{pid}/oom_score_adj", "w") as f:
      f.write("1000")
  except OSError:
    pass
  try:
    os.setpriority(os.PRIO_PROCESS, pid, 19)
  except OSError:
    pass
  set_affinity(pid, cores)


def kill_orphan_compile(root: Path) -> None:
  """TOP (B-76): a compile left by a model_manager that died (restarted now): in a session of its own, it ran on (or
  stayed stopped, paused) next to the one the new model_manager starts. Only if it's still a compile: the pid can be
  another process by now"""
  path = root / COMPILE_PID
  try:
    pid = int(path.read_text())
  except (OSError, ValueError):
    return
  try:
    cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
  except OSError:
    cmdline = b""
  if os.fsencode(str(COMPILE_SCRIPT)) in cmdline.split(b"\0"):
    cloudlog.warning(f"driving model: stopping the compile left running ({pid})")
    signal_group(pid, signal.SIGKILL)  # a stopped one too
  path.unlink(missing_ok=True)


def last_line(path: Path) -> str:
  try:
    lines = [line for line in path.read_text(errors="replace").splitlines() if line.strip()]
  except OSError:
    return ""
  return lines[-1][-200:] if lines else ""


class Preparer(threading.Thread):
  """Downloads and compiles one model in the background. The main loop feeds it onroad/engaged and reads status."""

  def __init__(self, model: DrivingModel):
    super().__init__(daemon=True)
    self.model = model
    self.status: dict[str, Any] = {"id": model.id, "state": "downloading", "progress": 0}
    self.ok = False
    self.pid: int | None = None  # the compile's
    self._cancel = threading.Event()
    self._engaged = threading.Event()
    self._onroad = threading.Event()
    self._metered = threading.Event()

  def set_state(self, onroad: bool, engaged: bool, metered: bool = False) -> None:
    (self._onroad.set if onroad else self._onroad.clear)()
    (self._engaged.set if engaged else self._engaged.clear)()
    (self._metered.set if metered else self._metered.clear)()

  def cancel(self) -> None:
    self._cancel.set()

  def _set(self, state: str, progress: int = 0, error: str = "") -> None:
    self.status = {"id": self.model.id, "state": state, "progress": progress} | ({"error": error} if error else {})

  def run(self) -> None:
    try:
      models_root().mkdir(parents=True, exist_ok=True)
      onnx = onnx_path(self.model)
      if not (onnx.is_file() and onnx.stat().st_size == self.model.size and file_sha256(onnx, self._cancel) == self.model.sha256):
        while True:
          while self._metered.is_set():  # ~100 MB: not over cellular
            if self._cancel.is_set():
              raise Cancelled
            self._set("waiting_network")
            time.sleep(1)
          self._set("downloading")
          try:
            download(self.model, onnx, lambda p: self._set("downloading", p), self._cancel, metered=self._metered)
            break
          except Metered:
            cloudlog.warning(f"driving model {self.model.id}: on cellular now, waiting for Wi-Fi")
      self._compile(onnx)
      try:
        compile_failed_marker(self.model).unlink(missing_ok=True)  # TOP: compiled now: its failures before don't count
      except OSError:
        pass
      self.ok = True
      self._set("ready", 100)
      cloudlog.warning(f"driving model {self.model.id} ready")
    except Cancelled:
      self._set("cancelled")
    except Exception as e:
      cloudlog.exception(f"driving model {self.model.id} failed")
      if isinstance(e, CompileFailed):
        note_compile_failure(self.model)
      self._set("failed", error=str(e)[:300])

  def _cores(self) -> set[int]:
    all_cores = set(range(os.cpu_count() or 1))
    return (ONROAD_CORES & all_cores or all_cores) if self._onroad.is_set() else all_cores

  def _compile(self, onnx: Path) -> None:
    # start only while openpilot isn't engaged
    while self._engaged.is_set():
      if self._cancel.is_set():
        raise Cancelled
      self._set("paused")
      time.sleep(0.5)

    pkl = pkl_path(self.model)
    tmp = pkl.with_name(f"{pkl.name}.{threading.get_ident()}.tmp")
    work = models_root() / WORK_DIR
    work.mkdir(parents=True, exist_ok=True)
    log_path = models_root() / COMPILE_LOG
    pythonpath = os.pathsep.join(p for p in (str(TINYGRAD_DIR), BASEDIR, os.environ.get("PYTHONPATH", "")) if p)
    cmd = [sys.executable, str(COMPILE_SCRIPT), str(onnx), str(tmp), "--out-of-band", "--benchmark-runs", "1"]
    self._set("compiling")
    with open(log_path, "wb") as log:
      proc = subprocess.Popen(cmd, cwd=work, env=os.environ | COMPILE_ENV | {"PYTHONPATH": pythonpath},
                              stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
      self.pid = proc.pid
      pid_path = models_root() / COMPILE_PID
      pid_path.write_text(str(proc.pid))
      cores = self._cores()
      lower_priority(proc.pid, cores)
      paused, compile_time, last = False, 0., time.monotonic()
      try:
        while proc.poll() is None:
          if self._cancel.is_set():
            raise Cancelled
          if self._engaged.is_set() != paused:
            paused = not paused
            signal_group(proc.pid, signal.SIGSTOP if paused else signal.SIGCONT)
            self._set("paused" if paused else "compiling")
          if (new_cores := self._cores()) != cores:
            cores = new_cores
            set_affinity(proc.pid, cores)
          now = time.monotonic()
          if not paused:
            compile_time += now - last
          last = now
          if compile_time > COMPILE_TIMEOUT:
            raise CompileFailed("compile timed out")
          time.sleep(0.5)
      finally:
        if proc.poll() is None:
          signal_group(proc.pid, signal.SIGKILL)  # stopped or not
          proc.wait()
          tmp.unlink(missing_ok=True)
        pid_path.unlink(missing_ok=True)

    if proc.returncode != 0:
      tmp.unlink(missing_ok=True)
      error = CompileFailed if proc.returncode > 0 else RuntimeError
      raise error(f"compile exited with {proc.returncode}: {last_line(log_path)}")
    if self._cancel.is_set():  # as in download: nothing put back once cancelled
      tmp.unlink(missing_ok=True)
      raise Cancelled
    durable_replace(tmp, pkl)


class ModelManager:
  def __init__(self, params, fetch: Callable[[], Any] | None = None):
    self.params = params
    self._fetch = fetch or self._fetch_manifest
    self.preparer: Preparer | None = None
    self.stopping: list[Preparer] = []      # cancelled, not finished yet: no pruning until they are
    self.retry_at: dict[str, float] = {}     # model id -> when to try again after a failure
    self.last_status: dict[str, Any] = {}
    self.status_at = 0.
    self.picked: str | None = None
    self.restarted_for: str | None = None    # the model an onroad restart was asked for (once per pick)
    self.loaded_with: tuple[str | None, bool] | None = None  # (pick, ready) when modeld loaded its model this drive
    self.picked_while_loading = False  # TOP (B-65): the pick changed while modeld loaded (no active model yet)
    self.given_up_pick: str | None = None  # the pick modeld had given up on at the last update
    self.compile_stopped_pick: str | None = None  # TOP: the pick whose compile was given up at the last update
    self.manifest_at = time.monotonic() + MANIFEST_DELAY
    self.manifest_thread: threading.Thread | None = None
    self.fetched: Any = None
    kill_orphan_compile(models_root())
    self.prune()

  # *** model list ***

  def _fetch_manifest(self) -> Any:
    url = manifest_url(self.params.get("GitRemote"))
    if url is None:
      raise ValueError("not installed from a GitHub repo, no model list to fetch")
    # TOP (B-68): read up to MAX_MANIFEST_BYTES: the whole of it was read, and stored in params
    body = b""
    with requests.get(url, timeout=15, stream=True) as r:
      for chunk in chunks(r, 1 << 16):
        body += chunk
        if len(body) > MAX_MANIFEST_BYTES:
          raise ValueError(f"model list over {MAX_MANIFEST_BYTES} bytes")
    return json.loads(body)

  def _refresh_manifest(self, now: float) -> None:
    # the fetch runs in a thread, params are written here
    if (data := self.fetched) is not None:
      self.fetched = None
      try:
        current = self.params.get(LIST_PARAM)
      except Exception:
        current = None
      if data != current:
        self.params.put(LIST_PARAM, data)
        cloudlog.warning("driving model list updated")
        self.prune()
    if now < self.manifest_at or (self.manifest_thread is not None and self.manifest_thread.is_alive()):
      return

    def fetch():
      try:
        data = self._fetch()
        if parse_manifest(data) is None:
          raise ValueError("not a model list")
        self.fetched = data
        self.manifest_at = time.monotonic() + MANIFEST_INTERVAL
      except Exception:
        cloudlog.exception("driving model list fetch failed")
        self.manifest_at = time.monotonic() + MANIFEST_RETRY

    self.manifest_at = float("inf")  # the thread sets the next time
    self.manifest_thread = threading.Thread(target=fetch, daemon=True)
    self.manifest_thread.start()

  def prune(self) -> None:
    """Drop files of models no longer listed or picked, compiles for another tinygrad, and leftovers."""
    root = models_root()
    if self.preparer is not None or self.stopping or not root.is_dir():
      return
    models = load_manifest(self.params)
    if (picked := selected_model(self.params)) is not None:
      models.append(picked)
    # TOP (F-09): with a model's failed marker, else a model that doesn't load is compiled again and again
    keep = {COMPILE_LOG, WORK_DIR} | {onnx_path(m).name for m in models} | {pkl_path(m).name for m in models} | \
           {failed_marker(m).name for m in models} | {compile_failed_marker(m).name for m in models}
    for f in root.iterdir():
      if f.name not in keep and f.is_file():
        f.unlink(missing_ok=True)
    for f in (root / WORK_DIR).glob("*"):
      if f.is_file():
        f.unlink(missing_ok=True)

  # *** main loop ***

  def update(self, onroad: bool, engaged: bool, standstill: bool, metered: bool = False) -> None:
    now = time.monotonic()
    self._refresh_manifest(now)

    model = selected_model(self.params)
    picked = model.id if model is not None else ACTIVE_STOCK
    picked_changed = self.picked is not None and picked != self.picked
    if picked != self.picked:
      self.picked = picked
      self.restarted_for = None
      if model is not None:
        self.retry_at.pop(model.id, None)  # picking it again retries now

    # stop working on a model that's no longer picked
    if self.preparer is not None and self.preparer.model != model:
      self.preparer.cancel()
      self.preparer.join(timeout=10)
      self.stopping.append(self.preparer)
      self.preparer = None
    # TOP: prune once the cancelled ones finished, a download or compile still running could write after it
    if self.stopping:
      self.stopping = [p for p in self.stopping if p.is_alive()]
      if not self.stopping:
        self.prune()

    # TOP (B-07): one modeld gave up on (it failed, was compiled again, failed again) isn't compiled again nor waited for
    given_up = model is not None and gave_up(model)
    if self.given_up_pick == picked and not given_up:
      # picked again in settings (retry_given_up): one more onroad restart this drive to load it, at a stop as always
      self.restarted_for = None
      if self.loaded_with is not None:
        self.loaded_with = (None, self.loaded_with[1])
    self.given_up_pick = picked if given_up else None
    # TOP: one whose compile failed COMPILE_TRIES times (kept across restarts) isn't compiled again at every boot, until
    # it's picked again (retry_given_up clears it): then now, not after RETRY_AFTER_FAILURE
    compile_stopped = model is not None and not is_compiled(model) and compile_given_up(model)
    if self.compile_stopped_pick == picked and not compile_stopped and model is not None:
      self.retry_at.pop(model.id, None)
    self.compile_stopped_pick = picked if compile_stopped else None
    ready = model is None or (is_compiled(model) and not given_up)
    # TOP (F-75): not while a cancelled one is still stopping (its join timed out): both ran at once, two downloads or
    # compiles, and the model picked back while its old preparer still went wrote the same files as that one
    if (model is not None and not ready and not given_up and not compile_stopped and self.preparer is None and
        not self.stopping and now >= self.retry_at.get(model.id, 0)):
      cloudlog.warning(f"driving model {model.id}: preparing")
      self.preparer = Preparer(model)
      self.preparer.set_state(onroad, engaged, metered)
      self.preparer.start()

    status: dict[str, Any] = {"id": picked, "state": "ready", "progress": 100}
    if self.preparer is not None:
      self.preparer.set_state(onroad, engaged, metered)
      status = self.preparer.status
      if not self.preparer.is_alive():
        if not self.preparer.ok:
          self.retry_at[self.preparer.model.id] = now + RETRY_AFTER_FAILURE
        self.preparer = None
        self.prune()
        ready = model is None or (is_compiled(model) and not given_up)
    elif given_up:
      status = {"id": picked, "state": "given_up", "progress": 0}  # settings: pick it again to retry
    elif compile_stopped:
      status = {"id": picked, "state": "compile_failed", "progress": 0}  # TOP: settings, pick it again to retry
    elif not ready and self.stopping:
      status = {"id": picked, "state": "waiting", "progress": 0}  # for the cancelled one to stop (shown as the model's name)
    elif not ready:
      status = self.last_status if self.last_status.get("id") == picked else {"id": picked, "state": "failed"}
    # TOP (B-76): with when, and again while busy: one a dead model_manager left isn't busy for good (power_monitoring)
    if status != self.last_status or (status.get("state") in BUSY_STATES and now - self.status_at >= STATUS_REFRESH_S):
      self.params.put(STATUS_PARAM, status | {"t": now})
      self.last_status = status
      self.status_at = now

    # restart onroad so modeld loads the picked model, once it's ready (a model still compiling keeps the current one).
    # Not when modeld started with it already ready and still has another: it failed to load and fell back to stock
    active = self.params.get(ACTIVE_PARAM)  # None until modeld has loaded a model this drive
    if not onroad or active is None:
      self.loaded_with = None
      # TOP (B-65): modeld may have read the pick before this one: it loaded that, not a failed load of this one
      self.picked_while_loading = onroad and (self.picked_while_loading or picked_changed)
    elif self.loaded_with is None:
      # which pick modeld read isn't known then: (None, ...) allows the one restart (restarted_for); a failed load of
      # this one was compiled again or given up meanwhile (F-09, B-07), no restart loop either way
      self.loaded_with = (None, ready) if self.picked_while_loading else (picked, ready)
      self.picked_while_loading = False
    if (onroad and ready and active is not None and active != picked and self.loaded_with != (picked, True)
        and self.restarted_for != picked and not engaged and standstill):
      cloudlog.warning(f"driving model {picked} ready, restarting onroad (modeld has {active})")
      self.params.put_bool("OnroadCycleRequested", True)
      self.restarted_for = picked


def read_state(sm) -> tuple[bool, bool, bool, bool]:
  """(onroad, engaged, standstill, metered) for ModelManager.update"""
  # TOP (B-66): no deviceState yet (its zeros: offroad, not metered) or a stale one isn't Wi-Fi and parked: no download
  # (cellular), no compile on all cores, no restart until it's there. The others were checked for alive, this one wasn't
  if not sm.alive['deviceState']:
    return True, True, False, True
  onroad = sm['deviceState'].started
  # steering without engaging (Lateral Controls Always On) counts too, and so does no selfdriveState: don't compile or restart
  engaged = onroad and (not sm.alive['selfdriveState'] or sm['selfdriveState'].enabled or
                        (sm.alive['carControl'] and sm['carControl'].latActive))
  standstill = sm.alive['carState'] and sm['carState'].standstill
  return onroad, engaged, standstill, sm['deviceState'].networkMetered


def main() -> None:
  import openpilot.cereal.messaging as messaging
  params = Params()
  sm = messaging.SubMaster(['deviceState', 'selfdriveState', 'carState', 'carControl'], poll='deviceState')
  manager = ModelManager(params)
  while True:
    sm.update(1000)
    manager.update(*read_state(sm))


if __name__ == "__main__":
  main()
