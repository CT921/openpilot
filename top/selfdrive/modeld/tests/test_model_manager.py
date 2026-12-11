import hashlib
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.modeld import driving_models as dm
from openpilot.top.selfdrive.modeld import model_manager as mm
from openpilot.top.selfdrive.modeld.tests.test_driving_models import FakeParams, entry, make_model, use_models_dir

DATA = b"onnx" * 1000
SHA = hashlib.sha256(DATA).hexdigest()


def model_entry(**kw) -> dict:
  return entry(sha256=SHA, size=len(DATA)) | kw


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

  # *** main loop ***

  def test_stock(self, monkeypatch, models_dir):
    manager = self._manager(monkeypatch, models_dir, DrivingModelActive="stock")
    self._update(manager)
    assert FakePreparer.started == []
    assert self.params.values["DrivingModelStatus"] == {"id": "stock", "state": "ready", "progress": 100}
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
    assert preparer.cancelled and FakePreparer.started == ["m1", "m2"]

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

    class Response:
      def json(self):
        return {"models": []}

    monkeypatch.setattr(mm.requests, "get", lambda url, timeout: fetched.append(url) or Response())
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
    keep = [dm.onnx_path(picked), dm.pkl_path(picked), dm.onnx_path(listed), models_dir / mm.COMPILE_LOG]
    drop = [models_dir / f"{'ef' * 32}.onnx", models_dir / f"{SHA}_oldtinygrad.pkl", models_dir / "x.onnx.1.part"]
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

  def test_compile_fails(self, monkeypatch, models_dir):
    preparer = self._compile(monkeypatch, models_dir, "import sys; print('bad op Foo'); sys.exit(3)\n")
    assert not preparer.ok and preparer.status["state"] == "failed"
    assert "exited with 3: bad op Foo" in preparer.status["error"]
    assert not dm.pkl_path(preparer.model).exists()
    assert [f.name for f in models_dir.glob("*.tmp")] == []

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
    monkeypatch.setattr(mm, "download", lambda model, dest, progress, cancelled: dest.write_bytes(DATA))
    preparer = mm.Preparer(make())
    preparer.set_state(False, False, metered=True)
    preparer.start()
    time.sleep(1.5)
    assert preparer.status["state"] == "waiting_network" and not dm.onnx_path(preparer.model).exists()
    preparer.set_state(False, False, metered=False)
    preparer.join(timeout=30)
    assert preparer.ok and dm.pkl_path(preparer.model).exists()
