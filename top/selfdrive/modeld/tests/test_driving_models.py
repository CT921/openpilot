import json
import os
import re
import tempfile
from pathlib import Path
from unittest import mock

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.modeld import driving_models as dm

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

  def test_compile_flags_match_sconscript(self):
    sconscript = (Path(BASEDIR) / "openpilot" / "selfdrive" / "modeld" / "SConscript").read_text()
    assert f"'{dm.QCOM_COMPILE_FLAGS}'" in sconscript, "keep QCOM_COMPILE_FLAGS in sync with the modeld SConscript"
