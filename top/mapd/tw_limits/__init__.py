"""
TOP: Taiwan's speed limits from the government's open data, for liveMapDataTOP instead of OpenStreetMap's.

- sources.py: where each file comes from (data.gov.tw and the agencies), and downloading it
- build.py: the files read and checked, into the data below
- check.py: what 省道's data has to be, for the copy of it that comes from the repo's tw-limits branch too
- update.py: the update, a process of its own that mapd_manager starts (the navigation maps page's button)
- mobile.py: the lists of the places where the police often put a mobile speed camera, read as build.py does the others
- limits.py: the limit where the car is, and the one ahead

The data: JSON, gzipped. Its groups are updated and kept on their own (one source that can't be had keeps its last data):
- provincial: 省道 and 快速公路 (公路局): each road's line with its kilometres (里程牌, and the signs themselves) and its
  speed limit signs (限5), by direction
- freeway: 國道 (高速公路局): the same, from its table of limits and its sections' shapes
- cameras: the fixed speed cameras (警政署), each with its road's limit, and what's known of the stretches they're of (區間測速)
- taipei: 臺北市's streets with a limit other than 50
- mobile_ntpc, mobile_taichung, mobile_hsinchu: the places of mobile speed cameras, from 新北市's, 臺中市's and 新竹市's police.
  臺北市's isn't here: mobile_taipei.csv, that comes with the version
"""
import datetime
import gzip
import json
import os
import zlib
from typing import BinaryIO

from openpilot.common.hardware.hw import Paths
from openpilot.common.swaglog import cloudlog
from openpilot.common.time_helpers import system_time_valid
from openpilot.top.mapd.tw_limits.check import MAX_JSON_BYTES, VERSION, date_problem, shape_problem

MOBILE = ("mobile_ntpc", "mobile_taichung", "mobile_hsinchu")  # not in data from before there were any
ENFORCEMENT = "enforcement"  # nor this one: of many lists, each with a date of its own (enforcement.py)
GROUPS = ("provincial", "freeway", "cameras", "taipei", *MOBILE, ENFORCEMENT)  # MOBILE's are put on provincial's roads: after it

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
  if isinstance(data, dict):
    data = {group: {} for group in (*MOBILE, ENFORCEMENT)} | data
  if not isinstance(data, dict) or data.get("version") != VERSION or not all(isinstance(data.get(g), dict) for g in GROUPS):
    cloudlog.warning(f"tw_limits: {path} isn't version {VERSION}'s data")
    return None
  return data


NO_CLOCK = datetime.date(2100, 1, 1)  # today, for as long as the device doesn't know: only a date that never can be is one


def _dated(group: dict, today: datetime.date) -> dict:
  """without a date it can't have, of a day to come: nothing newer would come after it, not what's shipped with a later version either"""
  if "date" not in group or date_problem(group["date"], today) is None:
    return group
  return {key: value for key, value in group.items() if key != "date"}


def sound(data: dict) -> dict:
  """the data without the groups, and the lists of ENFORCEMENT, that can't be used: newer or not, the other data's are. And without
  the dates that can't be"""
  today = datetime.date.today() if system_time_valid() else NO_CLOCK
  out = dict(data)
  if date_problem(data.get("built"), today) is not None:
    out["built"] = ""  # only shown
  for name in GROUPS:
    if name == ENFORCEMENT:
      lists = data[name].get("lists")
      whole = {key: one for key, one in lists.items() if isinstance(one, dict)} if isinstance(lists, dict) else {}
      problems = {key: shape_problem(name, one) for key, one in whole.items()}
      out[name] = data[name] | {"lists": {key: _dated(one, today) for key, one in whole.items() if problems[key] is None}}
    else:
      problems = {name: shape_problem(name, data[name])}
      out[name] = _dated(data[name], today) if problems[name] is None else {}
    for key, problem in problems.items():
      if problem is not None:
        cloudlog.error(f"tw_limits: {key} can't be used: {problem}")
  return out


def _newness(group: dict) -> tuple[int, str]:
  """(what this version makes of its file, the file's date): the same file read anew has more in it (build.CAMERAS_FORM). (0, "")
  for a group with nothing in it, whatever its date: it's no newer than one that has something"""
  if not any(group.get(content) for content in ("routes", "list", "streets")):
    return 0, ""
  form = group.get("form", 0)
  return form if type(form) is int else 0, str(group.get("date", ""))


def newest_lists(groups: list[dict]) -> dict:
  """ENFORCEMENT's, of sound() data: the newest of each of its lists"""
  lists: dict[str, dict] = {}
  for group in groups:
    for name, one in group["lists"].items():
      if _newness(one) > _newness(lists.get(name, {})):
        lists[name] = one
  return {"lists": lists, "count": sum(len(one["list"]) for one in lists.values()),
          "date": max((str(one.get("date", "")) for one in lists.values()), default="")}


def newest_data() -> dict | None:
  """each group's newest, of the updated data and the one shipped with this branch: a branch updated since may have newer
  ones, or none at all of a group the update had"""
  found = [sound(d) for d in (read_data(installed_path()), read_data(SHIPPED_PATH)) if d is not None]
  if not found:
    return None
  newest = {g: max((d[g] for d in found), key=_newness) for g in GROUPS}
  newest[ENFORCEMENT] = newest_lists([d[ENFORCEMENT] for d in found])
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
