"""
TOP: the driving model list (driving_models.py), what an entry has to be. Nothing of openpilot's here: the release scripts
check the list with it, as devices will, before it's published (tools/release/mirror_release.sh)

  python3 -I top/selfdrive/modeld/model_list.py [REPLACED] < driving_models.json

REPLACED: a file with the list it's to replace, if there is one
"""
import json
import re
import sys
from dataclasses import asdict, dataclass
from typing import Any

# the inputs and outputs of this branch's modeld: upstream's combined driving model (supercombo) with action_t
GENERATION = 1

ACTIVE_STOCK = "stock"  # DrivingModelActive's for the stock model: no entry's id

ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
# TOP (B-68): limits on what the list can put in params and the settings panel (it comes from the repo, a mistake there
# included): a longer description is cut, more or longer URLs make the entry malformed, a bigger list isn't read
MAX_DESCRIPTION = 500
MAX_URLS = 8
MAX_URL_LENGTH = 2048
MAX_MANIFEST_BYTES = 1 << 20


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


def parse_model(entry: Any) -> DrivingModel | None:
  """One list entry, None if it's malformed."""
  if not isinstance(entry, dict):
    return None
  try:
    urls = entry["urls"]
    description = entry.get("description", "")
    if isinstance(description, str) and len(description) > MAX_DESCRIPTION:
      description = description[:MAX_DESCRIPTION - 1].rstrip() + "…"
    model = DrivingModel(id=entry["id"], name=entry["name"], generation=entry["generation"], sha256=entry["sha256"],
                         size=entry["size"], urls=tuple(urls) if isinstance(urls, list) else (), description=description)
  except (KeyError, TypeError):
    return None
  ok = (isinstance(model.id, str) and ID_RE.match(model.id) is not None and model.id != ACTIVE_STOCK and
        isinstance(model.name, str) and 0 < len(model.name.strip()) <= 80 and
        isinstance(model.generation, int) and not isinstance(model.generation, bool) and
        isinstance(model.sha256, str) and SHA256_RE.match(model.sha256) is not None and
        isinstance(model.size, int) and not isinstance(model.size, bool) and 0 < model.size <= 1 << 30 and
        0 < len(model.urls) <= MAX_URLS and
        all(isinstance(u, str) and u.startswith("https://") and len(u) <= MAX_URL_LENGTH for u in model.urls) and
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


def generations(raw: bytes) -> set[int]:
  """the generations a list has a model for that devices take. None from what they'd not read"""
  if len(raw) > MAX_MANIFEST_BYTES:
    return set()
  try:
    data = json.loads(raw)
  except (ValueError, RecursionError):
    return set()
  if parse_manifest(data) is None:
    return set()
  return {model.generation for entry in data["models"] if (model := parse_model(entry)) is not None}


def problems(raw: bytes) -> list[str]:
  """what devices would leave out of it, or not take at all"""
  if len(raw) > MAX_MANIFEST_BYTES:
    return [f"over {MAX_MANIFEST_BYTES} bytes"]
  try:
    data = json.loads(raw)
  except (ValueError, RecursionError) as e:
    return [f"not JSON: {type(e).__name__}"]
  if parse_manifest(data) is None:
    return ["not a model list"]
  if not data["models"]:
    return ["no model in it"]  # a device takes it: every model but the stock one gone from its settings
  found, seen = [], set()
  for n, entry in enumerate(data["models"], 1):
    model = parse_model(entry)
    if model is None:
      found.append(f"entry {n} isn't a model devices take")
      continue
    for name in ((model.generation, "id", model.id), (model.generation, "name", model.name)):
      if name in seen:
        found.append(f"entry {n}'s {name[1]} is another's too: {name[2]}")
      seen.add(name)
  return found


def main(argv: list[str]) -> int:
  raw = sys.stdin.buffer.read(MAX_MANIFEST_BYTES + 1)
  if found := problems(raw):
    print("\n".join(found), file=sys.stderr)
    return 1
  models = parse_manifest(json.loads(raw)) or []
  if argv:
    # what devices have to pick from now, whatever their version's generation: none of them is left without any
    with open(argv[0], "rb") as f:
      gone = generations(f.read(MAX_MANIFEST_BYTES + 1)) - generations(raw)
    if gone:
      print(f"no model of generation {', '.join(map(str, sorted(gone)))} any more, which the list it replaces has: devices with a modeld " +
            "of that generation would have none left to pick. To retire them, push the models branch by hand", file=sys.stderr)
      return 1
  print(f"driving model list, {len(models)} for this modeld (generation {GENERATION})")
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
