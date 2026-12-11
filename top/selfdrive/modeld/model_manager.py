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
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests

from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.top.selfdrive.modeld.driving_models import ACTIVE_PARAM, ACTIVE_STOCK, COMPILE_ENV, COMPILE_SCRIPT, LIST_PARAM, \
  STATUS_PARAM, TINYGRAD_DIR, DrivingModel, is_compiled, load_manifest, manifest_url, models_root, onnx_path, parse_manifest, \
  pkl_path, selected_model

MANIFEST_DELAY = 10            # first fetch after start
MANIFEST_INTERVAL = 60 * 60
MANIFEST_RETRY = 5 * 60        # after a failed fetch
RETRY_AFTER_FAILURE = 15 * 60  # download or compile failed: try again later, or when another model is picked
COMPILE_TIMEOUT = 60 * 60      # compile time, not counting pauses
ONROAD_CORES = {1, 2, 3}       # the realtime processes run on 0 (ui) and 4-7
CHUNK = 1 << 20
COMPILE_LOG = "compile.log"
WORK_DIR = "work"              # compile_onnx.py's cwd: it puts its temp file there


class Cancelled(Exception):
  pass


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


def download(model: DrivingModel, dest: Path, progress: Callable[[int], None], cancelled: threading.Event, get=requests.get) -> None:
  """The model's ONNX to dest, trying its urls in order. Only a file with the listed size and sha256 ends up at dest."""
  tmp = dest.with_name(f"{dest.name}.{threading.get_ident()}.part")
  errors = []
  for url in model.urls:
    try:
      h, size = hashlib.sha256(), 0
      with get(url, stream=True, timeout=(15, 60)) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
          for chunk in r.iter_content(CHUNK):
            if cancelled.is_set():
              raise Cancelled
            size += len(chunk)
            if size > model.size:
              raise ValueError("bigger than the list says")
            f.write(chunk)
            h.update(chunk)
            progress(size * 100 // model.size)
      if size != model.size or h.hexdigest() != model.sha256:
        raise ValueError(f"got {size} bytes with sha256 {h.hexdigest()[:12]}, the list says {model.size} and {model.sha256[:12]}")
      durable_replace(tmp, dest)
      return
    except Cancelled:
      tmp.unlink(missing_ok=True)
      raise
    except Exception as e:
      cloudlog.exception(f"driving model {model.id}: download from {url} failed")
      errors.append(str(e))
  tmp.unlink(missing_ok=True)
  raise RuntimeError("download failed: " + "; ".join(errors))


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
        while self._metered.is_set():  # ~100 MB: not over cellular
          if self._cancel.is_set():
            raise Cancelled
          self._set("waiting_network")
          time.sleep(1)
        self._set("downloading")
        download(self.model, onnx, lambda p: self._set("downloading", p), self._cancel)
      self._compile(onnx)
      self.ok = True
      self._set("ready", 100)
      cloudlog.warning(f"driving model {self.model.id} ready")
    except Cancelled:
      self._set("cancelled")
    except Exception as e:
      cloudlog.exception(f"driving model {self.model.id} failed")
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
      cores = self._cores()
      lower_priority(proc.pid, cores)
      paused, compile_time, last = False, 0., time.monotonic()
      try:
        while proc.poll() is None:
          if self._cancel.is_set():
            raise Cancelled
          if self._engaged.is_set() != paused:
            paused = not paused
            os.killpg(proc.pid, signal.SIGSTOP if paused else signal.SIGCONT)
            self._set("paused" if paused else "compiling")
          if (new_cores := self._cores()) != cores:
            cores = new_cores
            set_affinity(proc.pid, cores)
          now = time.monotonic()
          if not paused:
            compile_time += now - last
          last = now
          if compile_time > COMPILE_TIMEOUT:
            raise RuntimeError("compile timed out")
          time.sleep(0.5)
      finally:
        if proc.poll() is None:
          os.killpg(proc.pid, signal.SIGKILL)  # stopped or not
          proc.wait()
          tmp.unlink(missing_ok=True)

    if proc.returncode != 0:
      tmp.unlink(missing_ok=True)
      raise RuntimeError(f"compile exited with {proc.returncode}: {last_line(log_path)}")
    durable_replace(tmp, pkl)


class ModelManager:
  def __init__(self, params, fetch: Callable[[], Any] | None = None):
    self.params = params
    self._fetch = fetch or self._fetch_manifest
    self.preparer: Preparer | None = None
    self.retry_at: dict[str, float] = {}     # model id -> when to try again after a failure
    self.last_status: dict[str, Any] = {}
    self.picked: str | None = None
    self.restarted_for: str | None = None    # the model an onroad restart was asked for (once per pick)
    self.loaded_with: tuple[str, bool] | None = None  # (pick, ready) when modeld loaded its model this drive
    self.manifest_at = time.monotonic() + MANIFEST_DELAY
    self.manifest_thread: threading.Thread | None = None
    self.fetched: Any = None
    self.prune()

  # *** model list ***

  def _fetch_manifest(self) -> Any:
    url = manifest_url(self.params.get("GitRemote"))
    if url is None:
      raise ValueError("not installed from a GitHub repo, no model list to fetch")
    return requests.get(url, timeout=15).json()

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
    if self.preparer is not None or not root.is_dir():
      return
    models = load_manifest(self.params)
    if (picked := selected_model(self.params)) is not None:
      models.append(picked)
    keep = {COMPILE_LOG, WORK_DIR} | {onnx_path(m).name for m in models} | {pkl_path(m).name for m in models}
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
    if picked != self.picked:
      self.picked = picked
      self.restarted_for = None
      if model is not None:
        self.retry_at.pop(model.id, None)  # picking it again retries now

    # stop working on a model that's no longer picked
    if self.preparer is not None and self.preparer.model != model:
      self.preparer.cancel()
      self.preparer.join(timeout=10)
      self.preparer = None
      self.prune()

    ready = model is None or is_compiled(model)
    if model is not None and not ready and self.preparer is None and now >= self.retry_at.get(model.id, 0):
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
        ready = model is None or is_compiled(model)
    elif not ready:
      status = self.last_status if self.last_status.get("id") == picked else {"id": picked, "state": "failed"}
    if status != self.last_status:
      self.params.put(STATUS_PARAM, status)
      self.last_status = status

    # restart onroad so modeld loads the picked model, once it's ready (a model still compiling keeps the current one).
    # Not when modeld started with it already ready and still has another: it failed to load and fell back to stock
    active = self.params.get(ACTIVE_PARAM)  # None until modeld has loaded a model this drive
    if not onroad or active is None:
      self.loaded_with = None
    elif self.loaded_with is None:
      self.loaded_with = (picked, ready)
    if (onroad and ready and active is not None and active != picked and self.loaded_with != (picked, True)
        and self.restarted_for != picked and not engaged and standstill):
      cloudlog.warning(f"driving model {picked} ready, restarting onroad (modeld has {active})")
      self.params.put_bool("OnroadCycleRequested", True)
      self.restarted_for = picked


def main() -> None:
  import openpilot.cereal.messaging as messaging
  params = Params()
  sm = messaging.SubMaster(['deviceState', 'selfdriveState', 'carState', 'carControl'], poll='deviceState')
  manager = ModelManager(params)
  while True:
    sm.update(1000)
    onroad = sm['deviceState'].started
    # steering without engaging (Lateral Controls Always On) counts too, and so does no selfdriveState: don't compile or restart
    engaged = onroad and (not sm.alive['selfdriveState'] or sm['selfdriveState'].enabled or
                          (sm.alive['carControl'] and sm['carControl'].latActive))
    standstill = sm.alive['carState'] and sm['carState'].standstill
    manager.update(onroad, engaged, standstill, sm['deviceState'].networkMetered)


if __name__ == "__main__":
  main()
