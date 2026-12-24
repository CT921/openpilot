"""
TOP: Taiwan's speed limits from the government's open data, for liveMapDataTOP instead of OpenStreetMap's.

- sources.py: where each file comes from (data.gov.tw and the agencies), and downloading it
- build.py: the files read and checked, into the data below
- check.py: what 省道's data has to be, for the copy of it that comes from the repo's tw-limits branch too
- update.py: the update, a process of its own that mapd_manager starts (the navigation maps page's button)
- limits.py: the limit where the car is, and the one ahead

The data: JSON, gzipped. Its groups are updated and kept on their own (one source that can't be had keeps its last data):
- provincial: 省道 and 快速公路 (公路局): each road's line with its kilometres (里程牌, and the signs themselves) and its
  speed limit signs (限5), by direction
- freeway: 國道 (高速公路局): the same, from its table of limits and its sections' shapes
- cameras: the fixed speed cameras (警政署), each with its road's limit
- taipei: 臺北市's streets with a limit other than 50
"""
import gzip
import json
import os
import zlib
from typing import BinaryIO

from openpilot.common.hardware.hw import Paths
from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd.tw_limits.check import MAX_JSON_BYTES, VERSION

GROUPS = ("provincial", "freeway", "cameras", "taipei")

SHIPPED_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tw_limits.json.gz")


def installed_path() -> str:
  """the updated data: next to mapd's maps, not among them (deleting the maps keeps it)"""
  return os.path.join(Paths.mapd_root(), "tw_limits.json.gz")


def read_data(path: str | BinaryIO) -> dict | None:
  """the data in a file, None if it isn't there or isn't the data (cut short, another version's)"""
  try:
    with gzip.open(path, "rb") as f:
      raw = f.read(MAX_JSON_BYTES + 1)
    data = json.loads(raw) if len(raw) <= MAX_JSON_BYTES else None
  except FileNotFoundError:
    return None
  except (OSError, EOFError, ValueError, zlib.error, RecursionError):
    cloudlog.exception(f"tw_limits: can't read {path}")
    return None
  if not isinstance(data, dict) or data.get("version") != VERSION or not all(isinstance(data.get(g), dict) for g in GROUPS):
    cloudlog.warning(f"tw_limits: {path} isn't version {VERSION}'s data")
    return None
  return data


def _date(group: dict) -> str:
  """"" for a group with nothing in it, whatever its date: it's no newer than one that has something"""
  return str(group.get("date", "")) if any(group.get(content) for content in ("routes", "list", "streets")) else ""


def newest_data() -> dict | None:
  """each group's newest, of the updated data and the one shipped with this branch: a branch updated since may have newer
  ones, or none at all of a group the update had"""
  found = [d for d in (read_data(installed_path()), read_data(SHIPPED_PATH)) if d is not None]
  if not found:
    return None
  newest = {g: max((d[g] for d in found), key=_date) for g in GROUPS}
  return newest | {"version": VERSION, "built": max(str(d.get("built", "")) for d in found)}


def write_data(data: dict, path: str) -> None:
  """whole or not at all: another file, moved over the old one"""
  tmp = f"{path}.{os.getpid()}.tmp"
  raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
  try:
    with open(tmp, "wb") as f:
      f.write(gzip.compress(raw, 9, mtime=0))
      f.flush()
      os.fsync(f.fileno())
    os.replace(tmp, path)
  finally:
    if os.path.exists(tmp):
      os.remove(tmp)
