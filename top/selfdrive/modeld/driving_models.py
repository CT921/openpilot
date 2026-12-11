"""
TOP: driving models to pick from in settings. The stock model ships with the branch, the others are listed in a JSON
on the models branch of the GitHub repo the device was installed from (manifest_url(), with a copy in
driving_models.json for a device that hasn't fetched it yet). Each entry points
at an ONNX file: model_manager.py downloads the picked one and compiles it with this branch's tinygrad, and modeld
loads it the next time it starts.

Only the list needs maintaining. A model made for the same modeld inputs and outputs as the stock one (the same
GENERATION) works as is. When a merge of upstream changes them, bump GENERATION here and in the list's entries
that fit the new modeld.
"""
import functools
import hashlib
import json
import os
import platform
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

from openpilot.common.basedir import BASEDIR
from openpilot.common.hardware import AGNOS, PC
from openpilot.common.hardware.hw import Paths

# the list is on the models branch of the repo the device was installed from (GitRemote), so devices installed from the
# public repo fetch its list and test devices the test repo's, and no repo is written in the code
MANIFEST_BRANCH = "models"
MANIFEST_FILE = "driving_models.json"
GITHUB_REMOTE_RE = re.compile(r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$")
BUNDLED_MANIFEST = Path(__file__).with_name("driving_models.json")

# the inputs and outputs of this branch's modeld: upstream's combined driving model (supercombo) with action_t
GENERATION = 1

# params
SELECTED_PARAM = "DrivingModel"         # the picked entry (JSON), removed for the stock model
ACTIVE_PARAM = "DrivingModelActive"     # what modeld loaded this drive: an entry id or ACTIVE_STOCK
STATUS_PARAM = "DrivingModelStatus"     # model_manager's progress for the settings panel
LIST_PARAM = "DrivingModelList"         # the last list fetched from manifest_url()
ACTIVE_STOCK = "stock"

TINYGRAD_DIR = Path(BASEDIR) / "tinygrad_repo"
COMPILE_SCRIPT = TINYGRAD_DIR / "examples" / "openpilot" / "compile_onnx.py"
# the same flags as the driving model in openpilot/selfdrive/modeld/SConscript, so it loads like the stock one
QCOM_COMPILE_FLAGS = 'DEV=QCOM IMAGE=1 FLOAT16=1 NOLOCALS=1 JIT_BATCH_SIZE=0 OPENPILOT_HACKS=1'
if AGNOS:
  COMPILE_FLAGS = QCOM_COMPILE_FLAGS
elif platform.system() == "Darwin":
  COMPILE_FLAGS = 'DEV=METAL HCQ_RUNTIME_DEV=CPU:CLANG JIT=2'
else:
  COMPILE_FLAGS = 'DEV=CPU:LLVM'
COMPILE_ENV = dict(flag.split("=", 1) for flag in COMPILE_FLAGS.split())

ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class DrivingModel:
  id: str
  name: str
  generation: int
  sha256: str
  size: int
  urls: tuple[str, ...]
  description: str = ""

  def to_dict(self) -> dict[str, Any]:
    return asdict(self) | {"urls": list(self.urls)}


def manifest_url(remote: str | None) -> str | None:
  """The list on the models branch of the GitHub repo at remote (GitRemote), None if it isn't one."""
  m = GITHUB_REMOTE_RE.match(remote or "")
  return f"https://raw.githubusercontent.com/{m[1]}/{m[2]}/{MANIFEST_BRANCH}/{MANIFEST_FILE}" if m else None


def parse_model(entry: Any) -> DrivingModel | None:
  """One list entry, None if it's malformed."""
  if not isinstance(entry, dict):
    return None
  try:
    urls = entry["urls"]
    model = DrivingModel(id=entry["id"], name=entry["name"], generation=entry["generation"], sha256=entry["sha256"],
                         size=entry["size"], urls=tuple(urls) if isinstance(urls, list) else (), description=entry.get("description", ""))
  except (KeyError, TypeError):
    return None
  ok = (isinstance(model.id, str) and ID_RE.match(model.id) is not None and model.id != ACTIVE_STOCK and
        isinstance(model.name, str) and 0 < len(model.name.strip()) <= 80 and
        isinstance(model.generation, int) and not isinstance(model.generation, bool) and
        isinstance(model.sha256, str) and SHA256_RE.match(model.sha256) is not None and
        isinstance(model.size, int) and not isinstance(model.size, bool) and 0 < model.size <= 1 << 30 and
        len(model.urls) > 0 and all(isinstance(u, str) and u.startswith("https://") for u in model.urls) and
        isinstance(model.description, str))
  return model if ok else None


def parse_manifest(data: Any) -> list[DrivingModel] | None:
  """The entries for this branch's GENERATION, in list order. None if it isn't a model list at all."""
  if not isinstance(data, dict) or not isinstance(data.get("models"), list):
    return None
  models: list[DrivingModel] = []
  for entry in data["models"]:
    model = parse_model(entry)
    # the settings dialog picks by name: the first of a repeated id or name wins
    if model is None or model.generation != GENERATION or any(m.id == model.id or m.name == model.name for m in models):
      continue
    models.append(model)
  return models


def load_manifest(params) -> list[DrivingModel]:
  """The last list fetched from GitHub, else the copy in this branch."""
  try:
    fetched = parse_manifest(params.get(LIST_PARAM))
  except Exception:
    fetched = None
  if fetched is not None:
    return fetched
  try:
    return parse_manifest(json.loads(BUNDLED_MANIFEST.read_text())) or []
  except (OSError, ValueError):
    return []


def selected_model(params) -> DrivingModel | None:
  """The picked model, None for the stock one (or a pick made for another GENERATION, like before an update)."""
  try:
    model = parse_model(params.get(SELECTED_PARAM))
  except Exception:
    return None
  return model if model is not None and model.generation == GENERATION else None


def models_root() -> Path:
  if root := os.environ.get("DRIVING_MODELS_ROOT"):
    return Path(root)
  return Path(Paths.comma_home()) / "media" / "0" / "driving_models" if PC else Path("/data/media/0/driving_models")


def onnx_path(model: DrivingModel) -> Path:
  return models_root() / f"{model.sha256}.onnx"


def pkl_path(model: DrivingModel) -> Path:
  return models_root() / f"{model.sha256}_{compile_key()}.pkl"


@functools.cache
def compile_key() -> str:
  """Changes with the tinygrad sources or the compile flags: a tinygrad update compiles the models again."""
  h = hashlib.sha256(COMPILE_FLAGS.encode())
  files = sorted((TINYGRAD_DIR / "tinygrad").rglob("*.py")) + sorted((TINYGRAD_DIR / "examples" / "openpilot").glob("*.py"))
  for f in files:
    h.update(str(f.relative_to(TINYGRAD_DIR)).encode() + b"\0")
    h.update(f.read_bytes())
  return h.hexdigest()[:16]


def is_compiled(model: DrivingModel) -> bool:
  """model_manager compiled model for this tinygrad: the file is there and not empty. model_manager and modeld both go
  by this, so an empty file (e.g. a write cut short) is compiled again instead of counting as ready but never loaded."""
  path = pkl_path(model)
  try:
    return path.is_file() and path.stat().st_size > 0
  except OSError:
    return False


def compiled_model(params) -> tuple[DrivingModel, Path] | None:
  """The picked model and its compiled file, if model_manager has compiled it for this tinygrad."""
  if (model := selected_model(params)) is None:
    return None
  return (model, pkl_path(model)) if is_compiled(model) else None
