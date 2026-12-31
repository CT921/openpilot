import ast
import json
import os
import re
import tempfile
from pathlib import Path
from unittest import mock

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.modeld import driving_models as dm, model_list

SHA = "ab" * 32


def entry(**kw) -> dict:
  return {"id": "m1", "name": "Model 1", "generation": dm.GENERATION, "sha256": SHA, "size": 1000,
          "urls": ["https://example.com/m1.onnx"], "description": "desc"} | kw


def make_model(**kw) -> dm.DrivingModel:
  model = dm.parse_model(entry(**kw))
  assert model is not None
  return model


class FakeParams:
  def __init__(self, **values):
    self.values = dict(values)

  def get(self, key, block=False, return_default=False):
    return self.values.get(key)

  def put(self, key, value, block=False):
    self.values[key] = value

  def put_bool(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


def models_dir():
  with tempfile.TemporaryDirectory() as d:
    yield Path(d)


def use_models_dir(test, path: Path) -> None:
  """Models in path for this test (openpilot's monkeypatch fixture has no setenv)."""
  patcher = mock.patch.dict(os.environ, {"DRIVING_MODELS_ROOT": str(path)})
  patcher.start()
  test.addCleanup(patcher.stop)


class TestDrivingModels(OpenpilotTestCase):
  """TOP: the driving model list picked from in settings (top/selfdrive/modeld)"""

  def test_parse_entry(self):
    m = dm.parse_model(entry())
    assert m is not None and m.urls == ("https://example.com/m1.onnx",)
    assert dm.parse_model(m.to_dict()) == m

  def test_malformed_entries_skipped(self):
    bad = [entry(sha256="xyz"), entry(urls=["http://example.com/a.onnx"]), entry(urls=[]), entry(size=True), entry(size=0),
           entry(id="stock"), entry(id="a b"), entry(name=" "), entry(generation="1"), "not a dict", {"id": "x"}]
    assert dm.parse_manifest({"models": bad}) == []

  def test_limits(self):
    # TOP (B-68): what the list puts in params and the settings panel is bounded
    m = make_model(description="x" * 5000)
    assert len(m.description) == model_list.MAX_DESCRIPTION and m.description.endswith("…")
    assert dm.parse_model(m.to_dict()) == m  # stored and read back the same
    assert make_model(description="short").description == "short"
    urls = [f"https://example.com/{i}.onnx" for i in range(model_list.MAX_URLS)]
    assert make_model(urls=urls).urls == tuple(urls)
    assert dm.parse_model(entry(urls=urls + ["https://example.com/one-more.onnx"])) is None
    assert dm.parse_model(entry(urls=["https://example.com/" + "a" * model_list.MAX_URL_LENGTH])) is None

  def test_generation_and_duplicates(self):
    models = dm.parse_manifest({"models": [entry(), entry(id="m2", generation=dm.GENERATION + 1), entry(name="Other"),
                                           entry(id="m3"), entry(id="m4", name="Model 4")]})
    assert models is not None and [m.id for m in models] == ["m1", "m4"]

  def test_not_a_list(self):
    not_lists: list[object] = [None, [], {"models": {}}, "x"]
    for data in not_lists:
      assert dm.parse_manifest(data) is None

  def test_manifest_url_follows_the_installed_repo(self):
    # devices installed from the public repo fetch its list, test devices the test repo's: no repo in the code
    for remote in ("https://github.com/owner-1/openpilot.git", "https://github.com/owner-1/openpilot",
                   "git@github.com:owner-1/openpilot.git", "ssh://git@github.com/owner-1/openpilot.git"):
      assert dm.manifest_url(remote) == "https://raw.githubusercontent.com/owner-1/openpilot/models/driving_models.json", remote
    assert dm.manifest_url("https://github.com/a/op.fork.git") == "https://raw.githubusercontent.com/a/op.fork/models/driving_models.json"
    for remote in (None, "", "/data/openpilot", "https://gitlab.com/a/openpilot.git", "https://github.com/a",
                   "https://github.com/a/b/c", "https://github.com/a b/openpilot.git", "https://github.com.evil/a/openpilot"):
      assert dm.manifest_url(remote) is None, remote

  def test_no_repo_in_the_code(self):
    # the only list URL is the one made from GitRemote
    assert re.findall(r"githubusercontent\.com/[^{]", Path(dm.__file__).read_text()) == []

  def test_bundled_list(self):
    data = json.loads(dm.BUNDLED_MANIFEST.read_text())
    models = dm.parse_manifest(data)
    assert models is not None and len(models) == len(data["models"]), "every bundled entry should be valid for this branch"

  def test_fetched_list_wins(self):
    params = FakeParams(DrivingModelList={"models": [entry()]})
    assert [m.id for m in dm.load_manifest(params)] == ["m1"]
    assert dm.load_manifest(FakeParams(DrivingModelList={"bad": 1})) == dm.parse_manifest(json.loads(dm.BUNDLED_MANIFEST.read_text()))

  def test_selected_model(self):
    assert dm.selected_model(FakeParams()) is None
    assert dm.selected_model(FakeParams(DrivingModel=entry())) == make_model()
    # a pick made for another modeld (before an update) falls back to the stock model
    assert dm.selected_model(FakeParams(DrivingModel=entry(generation=dm.GENERATION + 1))) is None

  def test_empty_compiled_file_isnt_ready(self, models_dir):
    use_models_dir(self, models_dir)
    model = make_model()
    assert not dm.is_compiled(model)
    dm.pkl_path(model).write_bytes(b"")
    assert not dm.is_compiled(model) and dm.compiled_model(FakeParams(DrivingModel=entry())) is None
    dm.pkl_path(model).write_bytes(b"x")
    assert dm.is_compiled(model)

  def test_compiled_model(self, models_dir):
    use_models_dir(self, models_dir)
    params = FakeParams(DrivingModel=entry())
    assert dm.compiled_model(params) is None
    model = make_model()
    dm.pkl_path(model).write_bytes(b"x")
    assert dm.compiled_model(params) == (model, dm.pkl_path(model))
    assert dm.pkl_path(model).name == f"{SHA}_{dm.compile_key()}.pkl"

  def test_failed_compile_compiled_again_once(self, models_dir):
    # TOP (F-09): a damaged compiled file counted as ready for good, never loaded, never compiled again
    use_models_dir(self, models_dir)
    model = make_model()
    dm.pkl_path(model).write_bytes(b"damaged")
    assert dm.discard_failed_compile(model)
    assert not dm.is_compiled(model) and dm.failed_marker(model).exists()  # model_manager compiles it again
    # the new one doesn't load either: it stays, the stock model runs, no compile after compile
    dm.pkl_path(model).write_bytes(b"compiled again")
    assert not dm.discard_failed_compile(model)
    assert dm.is_compiled(model)
    # loaded fine at last: a later failure is compiled again once more
    dm.compile_loaded(model)
    assert not dm.failed_marker(model).exists()
    assert dm.discard_failed_compile(model) and not dm.is_compiled(model)

  def test_picked_again_after_giving_up(self, models_dir):
    # TOP: picked again in settings after modeld gave up on it: loaded once more with the file it has; failing again
    # gives it up again, no compile
    use_models_dir(self, models_dir)
    model = make_model()
    params = FakeParams(DrivingModel=entry())
    dm.pkl_path(model).write_bytes(b"compiled again")
    dm.failed_marker(model).write_text(dm.GAVE_UP)
    assert dm.compiled_model(params) is None
    dm.retry_given_up(model)
    assert not dm.gave_up(model) and dm.compiled_model(params) == (model, dm.pkl_path(model))
    assert not dm.discard_failed_compile(model) and dm.gave_up(model) and dm.is_compiled(model)
    # one that wasn't given up: left as it is
    dm.compile_loaded(model)
    dm.retry_given_up(model)
    assert not dm.failed_marker(model).exists()

  def test_settings_retry_a_given_up_model(self):
    # both settings panels pick through pick_driving_model, the same model again too: it retries before the pick
    # (read from the source: the UI needs raylib)
    path = os.path.join(BASEDIR, "openpilot", "selfdrive", "ui", "layouts", "settings", "top_common.py")
    tree = ast.parse(open(path).read())
    pick = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "pick_driving_model")
    calls = [n for n in ast.walk(pick) if isinstance(n, ast.Call)]
    names = [c.func.id if isinstance(c.func, ast.Name) else c.func.attr for c in calls if isinstance(c.func, (ast.Name, ast.Attribute))]
    assert "retry_given_up" in names and names.index("retry_given_up") < names.index("put"), names
    texts = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "driving_model_texts")
    states = {n.value for n in ast.walk(texts) if isinstance(n, ast.Constant)}
    assert "given_up" in states and "compile_failed" in states  # TOP: model_manager's state once its compile gave up

  def test_failed_compile_that_cant_be_removed(self, models_dir, mocker):
    # the marker came first: a file that couldn't be removed then was never compiled again
    use_models_dir(self, models_dir)
    model = make_model()
    dm.pkl_path(model).write_bytes(b"damaged")
    mocker.patch.object(dm.Path, "unlink", side_effect=PermissionError)
    assert not dm.discard_failed_compile(model)
    assert not dm.failed_marker(model).exists()  # tried again next time

  def test_compile_flags_match_sconscript(self):
    sconscript = (Path(BASEDIR) / "openpilot" / "selfdrive" / "modeld" / "SConscript").read_text()
    assert f"'{dm.QCOM_COMPILE_FLAGS}'" in sconscript, "keep QCOM_COMPILE_FLAGS in sync with the modeld SConscript"


class FakeResponse:
  def __init__(self, body: bytes):
    self.body = body

  def __enter__(self):
    return self

  def __exit__(self, *a):
    pass

  def iter_content(self, chunk_size=1):
    for i in range(0, len(self.body), chunk_size):
      yield self.body[i:i + chunk_size]


class TestFetchManifest(OpenpilotTestCase):
  """TOP (B-68): the list fetched up to MAX_MANIFEST_BYTES: the whole of it was read, and stored in params"""

  def _fetch(self, body: bytes):
    from openpilot.top.selfdrive.modeld import model_manager as mm
    manager = object.__new__(mm.ModelManager)
    manager.params = FakeParams(GitRemote="https://github.com/someone/openpilot.git")
    with mock.patch.object(mm.requests, "get", return_value=FakeResponse(body)) as get:
      try:
        return manager._fetch_manifest()
      finally:
        assert get.call_args.kwargs.get("stream") is True

  def test_list(self):
    data = {"models": [entry()]}
    assert self._fetch(json.dumps(data).encode()) == data

  def test_too_big(self):
    body = json.dumps({"models": [entry(description="x" * dm.MAX_MANIFEST_BYTES)]}).encode()
    with self.assertRaisesRegex(ValueError, "model list over"):
      self._fetch(body)

