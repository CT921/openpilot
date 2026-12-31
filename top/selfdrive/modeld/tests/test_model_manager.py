import hashlib
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.modeld import driving_models as dm
from openpilot.top.selfdrive.modeld import model_manager as mm
from openpilot.top.selfdrive.modeld.tests.test_driving_models import FakeParams, entry, make_model, use_models_dir

DATA = b"onnx" * 1000
SHA = hashlib.sha256(DATA).hexdigest()


def model_entry(**kw) -> dict:
  return entry(sha256=SHA, size=len(DATA)) | kw


class FakeSM(dict):
  def __init__(self, device: bool, started: bool, metered: bool, enabled: bool, lat: bool, standstill: bool):
    super().__init__(deviceState=SimpleNamespace(started=started, networkMetered=metered),
                     selfdriveState=SimpleNamespace(enabled=enabled), carControl=SimpleNamespace(latActive=lat),
                     carState=SimpleNamespace(standstill=standstill))
    self.alive = {'deviceState': device, 'selfdriveState': True, 'carControl': True, 'carState': True}


def status(params) -> dict:
  """DrivingModelStatus without when it was written"""
  return {k: v for k, v in params.values["DrivingModelStatus"].items() if k != "t"}


def make(**kw) -> dm.DrivingModel:
  return make_model(**({"sha256": SHA, "size": len(DATA)} | kw))


class FakeResponse:
  def __init__(self, data: bytes, fail: bool = False):
    self.data, self.fail = data, fail

  def __enter__(self):
    return self

  def __exit__(self, *args):
    return False

  def raise_for_status(self):
    if self.fail:
      raise RuntimeError("404")

  def iter_content(self, size):
    for i in range(0, len(self.data), 100):
      yield self.data[i:i + 100]


class FakePreparer:
  """Finishes on the next update: writes the compiled file, or fails."""
  fail = False
  started: list = []

  def __init__(self, model):
    self.model = model
    self.ok = not self.fail
    self.status = {"id": model.id, "state": "compiling", "progress": 0}
    self.cancelled = False
    self._alive = True
    FakePreparer.started.append(model.id)

  def start(self):
    pass

  def set_state(self, onroad, engaged, metered=False):
    if self._alive and self.ok:
      dm.pkl_path(self.model).write_bytes(b"pkl")
      self.status = {"id": self.model.id, "state": "ready", "progress": 100}
    elif self._alive:
      self.status = {"id": self.model.id, "state": "failed", "progress": 0, "error": "boom"}

  def is_alive(self):
    alive, self._alive = self._alive, False
    return alive

  def cancel(self):
    self.cancelled = True

  def join(self, timeout=None):
    pass


def models_dir():
  with tempfile.TemporaryDirectory() as d:
    yield Path(d)


class TestModelManager(OpenpilotTestCase):
  """TOP: model_manager downloads, compiles and swaps in the driving model picked in settings"""

  def setup_method(self):
    FakePreparer.fail = False
    FakePreparer.started = []

  def _manager(self, monkeypatch, models_dir, **params):
    use_models_dir(self, models_dir)
    monkeypatch.setattr(mm, "Preparer", FakePreparer)
    self.params = FakeParams(**params)
    return mm.ModelManager(self.params, fetch=lambda: {"models": []})

  def _update(self, manager, onroad=True, engaged=False, standstill=True, times=2):
    for _ in range(times):
      manager.update(onroad, engaged, standstill)

  # *** download ***

  def test_download(self, models_dir):
    model = make(urls=["https://a/x", "https://b/x"])
    dest = models_dir / "x.onnx"
    urls = []

    def get(url, **kw):
      urls.append(url)
      return FakeResponse(DATA, fail=url.startswith("https://a"))
    progress: list[int] = []
    mm.download(model, dest, progress.append, threading.Event(), get=get)
    assert urls == ["https://a/x", "https://b/x"], "the second url after the first fails"
    assert dest.read_bytes() == DATA and progress[-1] == 100
    assert list(models_dir.iterdir()) == [dest]

  def test_download_wrong_file(self, models_dir):
    model = make()
    dest = models_dir / "x.onnx"
    for data in (DATA[:-1], DATA + b"x", b"x" * len(DATA)):
      with self.assertRaises(RuntimeError):
        mm.download(model, dest, lambda p: None, threading.Event(), get=lambda url, d=data, **kw: FakeResponse(d))
      assert list(models_dir.iterdir()) == [], "nothing is left behind"

  def test_download_cancel(self, models_dir):
    model = make()
    cancelled = threading.Event()
    cancelled.set()
    with self.assertRaises(mm.Cancelled):
      mm.download(model, models_dir / "x.onnx", lambda p: None, cancelled, get=lambda url, **kw: FakeResponse(DATA))
    assert list(models_dir.iterdir()) == []

  def test_download_stops_on_cellular(self, models_dir):
    # TOP (M21): metered checked all along the download, not only before it
    model = make()
    metered = threading.Event()

    def get(url, **kw):
      response = FakeResponse(DATA)
      chunks = response.iter_content

      def iter_content(size):
        for i, chunk in enumerate(chunks(size)):
          if i == 3:
            metered.set()  # the phone's hotspot took over from Wi-Fi
          yield chunk
      response.iter_content = iter_content
      return response
    with self.assertRaises(mm.Metered):
      mm.download(model, models_dir / "x.onnx", lambda p: None, threading.Event(), get=get, metered=metered)
    assert list(models_dir.iterdir()) == []

  def test_cancelled_download_not_put_back(self, models_dir):
    # TOP (M21): cancelled after the last chunk (the manager gave up waiting and pruned): the file doesn't appear
    model = make()
    cancelled = threading.Event()

    def get(url, **kw):
      response = FakeResponse(DATA)
      chunks = response.iter_content

      def iter_content(size):
        yield from chunks(size)
        cancelled.set()
      response.iter_content = iter_content
      return response
    with self.assertRaises(mm.Cancelled):
      mm.download(model, models_dir / "x.onnx", lambda p: None, cancelled, get=get)
    assert list(models_dir.iterdir()) == []

  def test_preparer_waits_for_wifi_again(self, monkeypatch, models_dir):
    # TOP (M21): on cellular mid download, back to waiting, then the whole download once on Wi-Fi
    use_models_dir(self, models_dir)
    fake = models_dir / "fake_compile.py"
    fake.write_text("import sys; open(sys.argv[2], 'wb').write(b'pkl')\n")
    monkeypatch.setattr(mm, "COMPILE_SCRIPT", fake)
    calls = []

    def download(model, dest, progress, cancelled, metered=None):
      calls.append(metered)
      if len(calls) == 1:
        assert metered is not None
        metered.set()
        raise mm.Metered
      dest.write_bytes(DATA)
    monkeypatch.setattr(mm, "download", download)
    preparer = mm.Preparer(make())
    preparer.set_state(False, False)
    preparer.start()
    time.sleep(1.5)
    assert preparer.status["state"] == "waiting_network" and len(calls) == 1
    preparer.set_state(False, False, metered=False)
    preparer.join(timeout=30)
    assert preparer.ok and len(calls) == 2 and calls[1] is calls[0]

  def test_signal_group_exited(self):
    # TOP (M21): the compile exited between poll and the signal: no ProcessLookupError in place of Cancelled
    with mock.patch.object(mm.os, "killpg", side_effect=ProcessLookupError):
      mm.signal_group(12345, 9)

  # *** main loop ***

  def test_stock(self, monkeypatch, models_dir):
    manager = self._manager(monkeypatch, models_dir, DrivingModelActive="stock")
    self._update(manager)
    assert FakePreparer.started == []
    assert status(self.params) == {"id": "stock", "state": "ready", "progress": 100}
    assert "OnroadCycleRequested" not in self.params.values

  def test_prepare_then_restart_once(self, monkeypatch, models_dir):
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="stock")
    self._update(manager, times=3)
    assert FakePreparer.started == ["m1"]
    assert self.params.values["DrivingModelStatus"]["state"] == "ready"
    assert self.params.values.pop("OnroadCycleRequested")
    # modeld didn't load it (fell back to stock): no restart loop
    self._update(manager, times=3)
    assert "OnroadCycleRequested" not in self.params.values

  def test_empty_compiled_file_compiled_again(self, monkeypatch, models_dir):
    # a compile cut short by a power loss: modeld wouldn't load it, so it isn't ready
    use_models_dir(self, models_dir)
    dm.pkl_path(make()).write_bytes(b"")
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="stock")
    self._update(manager, times=3)
    assert FakePreparer.started == ["m1"]
    assert dm.pkl_path(make()).read_bytes() == b"pkl"

  def test_chunks_too_slow(self):
    # TOP: under min_bytes in a window: given up (TimeoutError), checked as each chunk comes
    t = [0.]

    def clock():
      return t[0]

    class Drip:
      def iter_content(self, size):
        for _ in range(20):
          t[0] += 59.  # a byte a minute, under the read timeout
          yield b"x"
    got = []
    try:
      for chunk in mm.chunks(Drip(), mm.CHUNK, clock=clock):
        got.append(chunk)
      raise AssertionError("not given up")
    except TimeoutError:
      pass
    assert len(got) == 6  # 6 x 59 s > 5 min
    t[0] = 0.

    class Steady:  # enough in every window: not given up
      def iter_content(self, size):
        for _ in range(30):
          t[0] += 59.
          yield b"x" * (mm.SLOW_BYTES // 4)
    assert sum(len(c) for c in mm.chunks(Steady(), mm.CHUNK, clock=clock)) == 30 * (mm.SLOW_BYTES // 4)

  def test_download_too_slow(self, models_dir):
    model = make()
    dest = models_dir / "x.onnx"
    t = [0.]

    class Drip(FakeResponse):
      def iter_content(self, size):
        for i in range(len(self.data)):
          t[0] += 59.
          yield self.data[i:i + 1]
    with mock.patch.object(mm.time, "monotonic", lambda: t[0]):
      try:
        mm.download(model, dest, lambda p: None, threading.Event(), get=lambda url, **kw: Drip(DATA))
        raise AssertionError("not given up")
      except RuntimeError as e:
        assert "under" in str(e)
    assert list(models_dir.iterdir()) == []  # the part file removed too

  def test_chunks_as_they_come(self):
    # TOP: from a real connection (urllib3's read1), each chunk as it comes: iter_content(1 MB) waited for all of it
    import requests
    import socket
    body = b"y" * 5000
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    go_on = threading.Event()

    def serve():
      conn, _ = srv.accept()
      with conn:
        conn.recv(65536)
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body[:10])
        go_on.wait(10)
        conn.sendall(body[10:])
    th = threading.Thread(target=serve, daemon=True)
    th.start()
    try:
      session = requests.Session()
      self.addCleanup(session.close)
      session.trust_env = False  # no proxy for 127.0.0.1
      with session.get(f"http://127.0.0.1:{srv.getsockname()[1]}/x", stream=True, timeout=(5, 5)) as r:
        it = mm.chunks(r, mm.CHUNK)
        first = next(it)  # before the rest is sent: it would time out waiting for 1 MB
        assert first == body[:10]
        go_on.set()
        assert first + b"".join(it) == body
    finally:
      go_on.set()
      srv.close()
      th.join(5)

  def test_download_written_durably(self, models_dir):
    synced: list[str] = []
    real_fsync = os.fsync

    def fsync(fd):
      synced.append(os.readlink(f"/proc/self/fd/{fd}"))
      real_fsync(fd)

    dest = models_dir / "x.onnx"
    with mock.patch.object(mm.os, "fsync", fsync):
      mm.download(make(), dest, lambda p: None, threading.Event(), get=lambda url, **kw: FakeResponse(DATA))
    assert synced[0].endswith(".part") and synced[1] == str(models_dir.resolve()), synced  # the data, then the rename

  def test_restart_waits(self, monkeypatch, models_dir):
    # modeld started this drive with stock, the picked model gets ready meanwhile
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="stock")
    self._update(manager, engaged=True)
    assert self.params.values["DrivingModelStatus"]["state"] == "ready"
    self._update(manager, standstill=False)
    assert "OnroadCycleRequested" not in self.params.values
    self._update(manager)
    assert self.params.values["OnroadCycleRequested"]

  def test_no_restart_offroad(self, monkeypatch, models_dir):
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="stock")
    self._update(manager, onroad=False, times=4)
    assert self.params.values["DrivingModelStatus"]["state"] == "ready"
    assert "OnroadCycleRequested" not in self.params.values

  def test_no_restart_before_modeld_loads(self, monkeypatch, models_dir):
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry())
    self._update(manager, times=4)
    assert "OnroadCycleRequested" not in self.params.values

  def test_no_restart_after_failed_load(self, monkeypatch, models_dir):
    # modeld started with the pick already compiled and runs stock: it failed to load it (like after a reboot)
    use_models_dir(self, models_dir)
    dm.pkl_path(make()).write_bytes(b"pkl")
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="stock")
    self._update(manager, times=3)
    assert FakePreparer.started == [] and "OnroadCycleRequested" not in self.params.values

  def test_given_up_model(self, monkeypatch, models_dir):
    # TOP (B-07): modeld gave up on it (failed, compiled again, failed again): not compiled again, not waited for
    use_models_dir(self, models_dir)
    dm.pkl_path(make()).write_bytes(b"pkl")
    dm.failed_marker(make()).write_text(dm.GAVE_UP)
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="stock")
    self._update(manager, times=3)
    assert FakePreparer.started == [] and "OnroadCycleRequested" not in self.params.values
    assert self.params.values["DrivingModelStatus"]["state"] == "given_up"

  def test_picked_while_modeld_loads(self, monkeypatch, models_dir):
    # TOP (B-65): picked (already compiled) while modeld loaded: it read the pick before, ran stock, and that was taken
    # for a failed load of this one: never restarted, the settings showed it picked while stock drove
    use_models_dir(self, models_dir)
    dm.pkl_path(make()).write_bytes(b"pkl")
    manager = self._manager(monkeypatch, models_dir)
    self._update(manager)  # onroad, modeld loading (no active model yet)
    self.params.values["DrivingModel"] = model_entry()
    self._update(manager)
    self.params.values["DrivingModelActive"] = "stock"  # it had read the pick before
    self._update(manager)
    assert self.params.values.pop("OnroadCycleRequested")
    # once: modeld comes back with stock again (it failed to load this one): no restart loop
    self.params.remove("DrivingModelActive")
    self._update(manager)
    self.params.values["DrivingModelActive"] = "stock"
    self._update(manager, times=3)
    assert "OnroadCycleRequested" not in self.params.values

  def test_picked_while_modeld_loads_it(self, monkeypatch, models_dir):
    # it read the new pick: loaded, nothing to restart for
    use_models_dir(self, models_dir)
    dm.pkl_path(make()).write_bytes(b"pkl")
    manager = self._manager(monkeypatch, models_dir)
    self._update(manager)
    self.params.values["DrivingModel"] = model_entry()
    self._update(manager)
    self.params.values["DrivingModelActive"] = "m1"
    self._update(manager, times=3)
    assert "OnroadCycleRequested" not in self.params.values

  def test_read_state(self):
    # TOP (B-66): no deviceState yet, or a stale one: its zeros (offroad, not metered) started a download over cellular
    # and a compile on all cores while driving
    def sm(device: bool, started=True, metered=False, enabled=False, lat=False, standstill=True):
      return FakeSM(device, started, metered, enabled, lat, standstill)

    assert mm.read_state(sm(False, started=False)) == (True, True, False, True)
    assert mm.read_state(sm(True, started=False)) == (False, False, True, False)
    assert mm.read_state(sm(True, metered=True)) == (True, False, True, True)
    assert mm.read_state(sm(True, enabled=True))[1] and mm.read_state(sm(True, lat=True))[1]

  def test_picked_again_after_giving_up(self, monkeypatch, models_dir):
    # TOP: modeld loaded it, it failed while driving (compiled again before: given up now), modeld runs stock. Picked
    # again in settings: one more restart this drive, at a stop; failing again gives it up again, no restart loop
    use_models_dir(self, models_dir)
    dm.pkl_path(make()).write_bytes(b"pkl")
    dm.failed_marker(make()).touch()  # failed once, compiled again
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="m1")
    self._update(manager)
    dm.discard_failed_compile(make())  # modeld: failed while driving, the stock model in its place
    self.params.values["DrivingModelActive"] = "stock"
    self._update(manager, times=3)
    assert status(self.params)["state"] == "given_up" and "OnroadCycleRequested" not in self.params.values
    dm.retry_given_up(make())  # picked again
    self._update(manager, standstill=False)
    assert status(self.params)["state"] == "ready" and "OnroadCycleRequested" not in self.params.values
    self._update(manager)
    assert self.params.values.pop("OnroadCycleRequested") and FakePreparer.started == []
    dm.discard_failed_compile(make())  # failed again
    self._update(manager, times=3)
    assert status(self.params)["state"] == "given_up" and "OnroadCycleRequested" not in self.params.values
    assert FakePreparer.started == [] and dm.is_compiled(make())

  def test_back_to_stock_restarts(self, monkeypatch, models_dir):
    use_models_dir(self, models_dir)
    dm.pkl_path(make()).write_bytes(b"pkl")
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="m1")
    self._update(manager)
    assert "OnroadCycleRequested" not in self.params.values
    self.params.remove("DrivingModel")
    self._update(manager)
    assert self.params.values["OnroadCycleRequested"]

  def test_failure_retries_later(self, monkeypatch, models_dir):
    FakePreparer.fail = True
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="stock")
    self._update(manager, times=4)
    assert FakePreparer.started == ["m1"]
    assert self.params.values["DrivingModelStatus"]["state"] == "failed"
    assert "OnroadCycleRequested" not in self.params.values, "a model that isn't ready keeps the current one"
    # picking it again tries again now
    self.params.remove("DrivingModel")
    self._update(manager, times=1)
    self.params.values["DrivingModel"] = model_entry()
    self._update(manager, times=1)
    assert FakePreparer.started == ["m1", "m1"]

  def test_pick_change_cancels(self, monkeypatch, models_dir):
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry())
    manager.update(False, False, True)
    preparer = manager.preparer
    assert preparer is not None
    self.params.values["DrivingModel"] = model_entry(id="m2", name="Model 2", sha256="cd" * 32)
    manager.update(False, False, True)
    assert preparer.cancelled and FakePreparer.started == ["m1", "m2"]  # m1's had stopped: m2's starts at once

  def test_prune_after_cancelled_finished(self, monkeypatch, models_dir):
    # TOP (M21): a cancelled preparer still running could write its file after a prune: pruned once it finished
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry())
    manager.update(False, False, True)
    old = manager.preparer
    assert old is not None
    vars(old).update(is_alive=lambda: True)  # still running after the join timed out
    old_onnx = dm.onnx_path(old.model)
    self.params.values["DrivingModel"] = model_entry(id="m2", name="Model 2", sha256="cd" * 32)
    manager.update(False, False, True)
    assert manager.stopping == [old]
    old_onnx.write_bytes(b"late")  # what it put there after the cancel
    manager.update(False, False, True)
    assert old_onnx.exists(), "not pruned while it may still write"
    # TOP (F-75): nor m2's started meanwhile: two at once, or the same model's files written by both if picked back
    assert FakePreparer.started == ["m1"] and manager.preparer is None
    assert status(self.params) == {"id": "m2", "state": "waiting", "progress": 0}
    vars(old).update(is_alive=lambda: False)
    manager.update(False, False, True)
    assert manager.stopping == [] and not old_onnx.exists()
    assert FakePreparer.started == ["m1", "m2"]

  def test_list_fetch(self, monkeypatch, models_dir):
    manager = self._manager(monkeypatch, models_dir)
    for data, stored in (({"models": [entry()]}, True), ({"oops": 1}, False)):
      self.params.remove("DrivingModelList")
      manager._fetch = lambda d=data: d
      manager.manifest_at = 0.
      manager.update(False, False, True)
      manager.manifest_thread.join()
      manager.update(False, False, True)
      assert (self.params.values.get("DrivingModelList") == data) == stored

  def test_list_from_the_installed_repo(self, monkeypatch, models_dir):
    self._manager(monkeypatch, models_dir)
    fetched: list[str] = []

    class Response:  # read as a stream, up to MAX_MANIFEST_BYTES (B-68)
      def __enter__(self):
        return self

      def __exit__(self, *a):
        pass

      def iter_content(self, chunk_size=1):
        yield b'{"models": []}'

    monkeypatch.setattr(mm.requests, "get", lambda url, timeout, stream: fetched.append(url) or Response())
    for remote, owner in (("https://github.com/public-owner/openpilot.git", "public-owner"), ("git@github.com:test-owner/openpilot.git", "test-owner")):
      manager = mm.ModelManager(FakeParams(GitRemote=remote))
      assert manager._fetch() == {"models": []}
      assert fetched[-1] == f"https://raw.githubusercontent.com/{owner}/openpilot/models/driving_models.json"
    manager = mm.ModelManager(FakeParams(GitRemote="/data/openpilot"))
    with self.assertRaises(ValueError):  # not installed from GitHub: the bundled or last fetched list stays
      manager._fetch()
    assert len(fetched) == 2

  def test_prune(self, monkeypatch, models_dir):
    use_models_dir(self, models_dir)
    picked = make()
    listed = make_model(id="m2", name="Model 2", sha256="cd" * 32)
    # F-09: the picked model's failed marker stays, else a model that doesn't load is compiled again and again
    keep = [dm.onnx_path(picked), dm.pkl_path(picked), dm.failed_marker(picked), dm.onnx_path(listed), models_dir / mm.COMPILE_LOG,
            dm.compile_failed_marker(picked)]  # TOP: and its compile failures, else compiled again at every boot
    drop = [models_dir / f"{'ef' * 32}.onnx", models_dir / f"{SHA}_oldtinygrad.pkl", models_dir / "x.onnx.1.part",
            models_dir / f"{SHA}_oldtinygrad.pkl.compile_failed"]
    for f in keep + drop:
      f.write_bytes(b"x")
    self._manager(monkeypatch, models_dir, DrivingModel=picked.to_dict(), DrivingModelList={"models": [listed.to_dict()]})
    assert sorted(models_dir.iterdir()) == sorted(keep)

  # *** compile ***

  def _compile(self, monkeypatch, models_dir, script: str, engaged_for: float = 0.) -> mm.Preparer:
    use_models_dir(self, models_dir)
    fake = models_dir / "fake_compile.py"
    fake.write_text(script)
    monkeypatch.setattr(mm, "COMPILE_SCRIPT", fake)
    model = make()
    dm.onnx_path(model).write_bytes(DATA)
    preparer = mm.Preparer(model)
    preparer.set_state(True, engaged_for > 0)
    preparer.start()
    if engaged_for:
      time.sleep(engaged_for)
      assert preparer.status["state"] == "paused"
      preparer.set_state(True, False)
    preparer.join(timeout=30)
    assert not preparer.is_alive()
    return preparer

  def test_compile(self, monkeypatch, models_dir):
    script = "import sys, time; time.sleep(0.5); open(sys.argv[2], 'wb').write(b'pkl')\n"
    preparer = self._compile(monkeypatch, models_dir, script, engaged_for=1.5)
    assert preparer.ok and preparer.status["state"] == "ready"
    assert dm.pkl_path(preparer.model).read_bytes() == b"pkl"
    assert not (models_dir / mm.COMPILE_PID).exists()  # B-76: written while it ran

  def test_status_written_again_while_busy(self, monkeypatch, models_dir):
    # TOP (B-76): with when, and again every STATUS_REFRESH_S while busy: power_monitoring keeps the device on for a
    # busy model_manager, not for the status a dead one left
    class Compiling(FakePreparer):
      def set_state(self, onroad, engaged, metered=False):
        pass

      def is_alive(self):
        return True

    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry())
    monkeypatch.setattr(mm, "Preparer", Compiling)
    for now, t in ((1000., 1000.), (1000. + mm.STATUS_REFRESH_S - 1, 1000.), (1000. + mm.STATUS_REFRESH_S, 1000. + mm.STATUS_REFRESH_S)):
      with mock.patch.object(mm.time, "monotonic", return_value=now):
        manager.update(False, False, True)
      assert status(self.params)["state"] == "compiling" and self.params.values["DrivingModelStatus"]["t"] == t, now

  def test_compile_left_by_a_dead_model_manager(self, monkeypatch, models_dir):
    # TOP (B-76): in a session of its own, it ran on (or stayed stopped) next to the new model_manager's compile
    use_models_dir(self, models_dir)
    fake = models_dir / "fake_compile.py"
    fake.write_text("import time; time.sleep(60)\n")
    monkeypatch.setattr(mm, "COMPILE_SCRIPT", fake)
    procs = [subprocess.Popen([sys.executable, str(fake), "x", "y"], start_new_session=True) for _ in range(2)]
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
    try:
      time.sleep(0.5)
      os.kill(procs[1].pid, signal.SIGSTOP)  # paused when it died
      for proc in procs:
        (models_dir / mm.COMPILE_PID).write_text(str(proc.pid))
        mm.ModelManager(FakeParams(), fetch=lambda: {"models": []})
        assert proc.wait(timeout=10) == -signal.SIGKILL and not (models_dir / mm.COMPILE_PID).exists()
      # the pid is another process by now: left alone
      (models_dir / mm.COMPILE_PID).write_text(str(other.pid))
      mm.ModelManager(FakeParams(), fetch=lambda: {"models": []})
      assert other.poll() is None and not (models_dir / mm.COMPILE_PID).exists()
    finally:
      for proc in (*procs, other):
        proc.kill()
        proc.wait()

  def test_compile_fails(self, monkeypatch, models_dir):
    preparer = self._compile(monkeypatch, models_dir, "import sys; print('bad op Foo'); sys.exit(3)\n")
    assert not preparer.ok and preparer.status["state"] == "failed"
    assert "exited with 3: bad op Foo" in preparer.status["error"]
    assert not dm.pkl_path(preparer.model).exists()
    assert [f.name for f in models_dir.glob("*.tmp")] == []

  def test_compile_failure_kept(self, monkeypatch, models_dir):
    # TOP: the compiler's error counted in a marker (across restarts), not one killed by a signal (out of memory, shutdown)
    preparer = self._compile(monkeypatch, models_dir, "import sys; sys.exit(3)\n")
    assert not preparer.ok and dm.compile_failures(preparer.model) == 1
    preparer = self._compile(monkeypatch, models_dir, "import os, signal; os.kill(os.getpid(), signal.SIGKILL)\n")
    assert not preparer.ok and "exited with -9" in preparer.status["error"]
    assert dm.compile_failures(preparer.model) == 1  # not counted
    preparer = self._compile(monkeypatch, models_dir, "import sys; sys.exit(1)\n")
    assert dm.compile_failures(preparer.model) == 2 and dm.compile_given_up(preparer.model)
    # compiled: the failures before don't count (compiled again later, one more failure isn't the second)
    preparer = self._compile(monkeypatch, models_dir, "import sys; open(sys.argv[2], 'wb').write(b'pkl')\n")
    assert preparer.ok and not dm.compile_failed_marker(preparer.model).exists()

  def test_compile_timeout_kept(self, monkeypatch, models_dir):
    monkeypatch.setattr(mm, "COMPILE_TIMEOUT", 0.3)
    preparer = self._compile(monkeypatch, models_dir, "import time; time.sleep(30)\n")
    assert "timed out" in preparer.status["error"] and dm.compile_failures(preparer.model) == 1

  def test_compile_given_up(self, monkeypatch, models_dir):
    # TOP: its compile failed COMPILE_TRIES times (before a restart): not compiled again at boot, until picked again,
    # then right away (not after RETRY_AFTER_FAILURE)
    use_models_dir(self, models_dir)
    dm.compile_failed_marker(make()).write_text(str(dm.COMPILE_TRIES))
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="stock")
    self._update(manager, times=3)
    assert FakePreparer.started == [] and status(self.params)["state"] == "compile_failed"
    manager.retry_at[make().id] = time.monotonic() + 1000  # from the failure before
    dm.retry_given_up(make())  # picked again (the same one)
    assert not dm.compile_failed_marker(make()).exists()
    self._update(manager, times=1)
    assert FakePreparer.started == [make().id]
    # one failure: tried again (once more)
    FakePreparer.started.clear()
    dm.pkl_path(make()).unlink(missing_ok=True)  # the fake compiled it
    dm.compile_failed_marker(make()).write_text("1")
    manager = self._manager(monkeypatch, models_dir, DrivingModel=model_entry(), DrivingModelActive="stock")
    self._update(manager, times=1)
    assert FakePreparer.started == [make().id]

  def test_compile_failures_read(self, models_dir):
    use_models_dir(self, models_dir)
    model = make()
    assert dm.compile_failures(model) == 0 and not dm.compile_given_up(model)
    for text, n in (("", 0), ("x", 0), ("-3", 0), ("1", 1), ("7", 7)):
      dm.compile_failed_marker(model).write_text(text)
      assert dm.compile_failures(model) == n, text
    dm.compile_failed_marker(model).write_text("1")
    dm.note_compile_failure(model)
    assert dm.compile_given_up(model)

  def test_compile_uses_this_python(self, monkeypatch, models_dir):
    script = f"import sys; assert sys.executable == {sys.executable!r}; open(sys.argv[2], 'wb').write(b'pkl')\n"
    assert self._compile(monkeypatch, models_dir, script).ok

  def test_compile_stops_while_engaged(self, monkeypatch, models_dir):
    use_models_dir(self, models_dir)
    fake = models_dir / "fake_compile.py"
    fake.write_text("import sys, time; time.sleep(1.5); open(sys.argv[2], 'wb').write(b'pkl')\n")
    monkeypatch.setattr(mm, "COMPILE_SCRIPT", fake)
    model = make()
    dm.onnx_path(model).write_bytes(DATA)
    preparer = mm.Preparer(model)
    preparer.set_state(True, False)
    preparer.start()
    while preparer.pid is None:
      time.sleep(0.05)
    preparer.set_state(True, True)
    time.sleep(2.5)  # longer than the compile: it only finishes if it wasn't stopped
    assert preparer.status["state"] == "paused" and preparer.is_alive()
    assert Path(f"/proc/{preparer.pid}/stat").read_text().split(") ")[1][0] == "T"
    preparer.set_state(True, False)
    preparer.join(timeout=30)
    assert preparer.ok

  def test_download_waits_for_wifi(self, monkeypatch, models_dir):
    use_models_dir(self, models_dir)
    fake = models_dir / "fake_compile.py"
    fake.write_text("import sys; open(sys.argv[2], 'wb').write(b'pkl')\n")
    monkeypatch.setattr(mm, "COMPILE_SCRIPT", fake)
    monkeypatch.setattr(mm, "download", lambda model, dest, progress, cancelled, **kw: dest.write_bytes(DATA))
    preparer = mm.Preparer(make())
    preparer.set_state(False, False, metered=True)
    preparer.start()
    time.sleep(1.5)
    assert preparer.status["state"] == "waiting_network" and not dm.onnx_path(preparer.model).exists()
    preparer.set_state(False, False, metered=False)
    preparer.join(timeout=30)
    assert preparer.ok and dm.pkl_path(preparer.model).exists()
