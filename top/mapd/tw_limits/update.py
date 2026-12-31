"""
TOP: the update of tw_limits' data, from the government's sites: mapd_manager runs it (UpdateRunner) when the settings
ask for it (TwLimitsUpdate), as a process of its own: reading the files takes a few seconds of a core. How it goes is in
TwLimitsStatus, for the settings on the device and in the app.

With --ship, on a computer: the data shipped with this branch, made anew (python -m openpilot.top.mapd.tw_limits.update --ship).
"""
import datetime
import io
import math
import os
import subprocess
import sys
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

import requests

from openpilot.common.swaglog import cloudlog
from openpilot.common.time_helpers import system_time_valid
from openpilot.top.mapd.tw_limits import ENFORCEMENT, GROUPS, MOBILE, SHIPPED_PATH, VERSION, build, enforcement, installed_path, mobile, newest_data, \
  read_data, write_data
from openpilot.top.mapd.tw_limits.check import COPY_GROUP, copy_problem, date_problem, limit_count, routes_problem, shape_problem
from openpilot.top.mapd.tw_limits.sources import COPY_MAX_BYTES, SOURCES, DownloadError, copy_url, download, get, new_session

if TYPE_CHECKING:
  from openpilot.common.params import Params

DATE_PARAM = "TwLimitsDate"
UPDATE_PARAM = "TwLimitsUpdate"
STATUS_PARAM = "TwLimitsStatus"
TIMEOUT_S = 15 * 60.  # the whole update
# a file much shorter than the last one's isn't whole: the last data is kept
MIN_SHARE = 0.7
DOWNLOAD_S = 12 * 60.  # of it for the files: what hasn't come by then keeps its last data, and the rest is written
LISTS_TIME_S = 6 * 60.  # for ENFORCEMENT's lists, the same
READ_S = 60.  # after DOWNLOAD_S, for the last of it to be read, and 省道's copy to come

READERS: dict[str, Callable[..., dict]] = {"provincial": build.provincial, "freeway": build.freeway, "cameras": build.cameras,
                                           "taipei": build.taipei, "mobile_ntpc": mobile.ntpc, "mobile_taichung": mobile.taichung,
                                           "mobile_hsinchu": mobile.hsinchu}


def size(name: str, group: dict) -> int:
  """how much there is of a group. 省道's limits are counted: a copy that said it had more than it did kept every update after
  it out, as not whole"""
  return limit_count(group) if name == COPY_GROUP and group.get("routes") else group.get("count", 0)


def usable(data: dict | None, today: datetime.date) -> dict | None:
  """the data there is, to go on from: without 省道's that can't be used (from a copy, before they were checked), and without
  a date it can't have, which nothing newer would come after"""
  if data is None:
    return None
  out = dict(data)
  for name, group in data.items():
    if name in GROUPS and "date" in group and date_problem(group["date"], today) is not None:
      out[name] = {key: value for key, value in group.items() if key != "date"}
  if COPY_GROUP in data and routes_problem(data[COPY_GROUP]) is not None:  # whatever it says it has: none is as it was before any
    out[COPY_GROUP] = {"count": 0}
  return out


def updated_lists(fetch: Callable[[str], bytes], keys: list[str], current: dict, today: str, step: Callable[[int], None], until: float) -> dict:
  """ENFORCEMENT's: each of its lists that came and was read by until, the last ones of the others. An error only if none was"""
  files: dict[str, bytes] = {}
  error: Exception = build.BuildError("no list")
  offline, started = True, time.monotonic()
  for n, key in enumerate(keys):
    step(n)
    try:
      if time.monotonic() - started > LISTS_TIME_S:
        raise DownloadError("no time left")
      files[key.removeprefix(f"{ENFORCEMENT}.")] = fetch(key)
    except DownloadError as e:
      cloudlog.warning(f"tw_limits: {key} not updated: {e}")
      offline, error = offline and e.offline, e
    except Exception as e:  # whatever is wrong with one is no reason to go without the others
      cloudlog.exception(f"tw_limits: {key}")
      offline, error = False, e
  if not files:
    raise DownloadError(str(error), offline=offline)
  started = time.monotonic()
  group, failed = enforcement.lists(files, current, today, until)
  cloudlog.warning(f"tw_limits: {len(files) - len(failed)} of {len(files)} lists read in {time.monotonic() - started:.1f} s")
  if len(failed) == len(files):
    raise build.BuildError("none of its lists can be read")
  return group


def updated(fetch: Callable[[str], bytes], current: dict | None, today: str,
            step: Callable[[int, int], None], until: float = math.inf) -> tuple[dict | None, dict[str, Exception], bool]:
  """(the data, why each group that has no new one hasn't, whether there was no connection at all). None if nothing is new. until
  (time.monotonic()): for the lists to be read"""
  groups: dict[str, dict] = {}
  failed: dict[str, Exception] = {}
  offline = True
  done = 0
  for group in GROUPS:
    keys = [key for key, source in SOURCES.items() if source.group == group]
    try:
      if group == ENFORCEMENT:
        groups[group] = updated_lists(fetch, keys, (current or {}).get(group, {}), today, lambda n, before=done: step(before + n, len(SOURCES)), until)
        offline = False
        done += len(keys)
        continue
      files = []
      for key in keys:
        step(done, len(SOURCES))
        files.append(fetch(key))
        offline = False
        done += 1
      if group in MOBILE:  # by the kilometres of 省道's lines, the new ones if they came
        new = READERS[group](*files, (groups.get("provincial") or (current or {}).get("provincial") or {}).get("routes", {}))
      else:
        new = READERS[group](*files)
      if (problem := shape_problem(group, new)) is not None:
        raise build.BuildError(problem)
      found, had = size(group, new), size(group, (current or {}).get(group, {}))
      if found < MIN_SHARE * had:
        raise build.BuildError(f"{found} of {had}")
      if group == "cameras":  # with none of 國道's it was whole: they're a tenth of it, and not in its count
        found, had = build.freeway_cameras(new), build.freeway_cameras((current or {}).get(group, {}))
        if found < MIN_SHARE * had:
          raise build.BuildError(f"{found} of {had} on freeways")
      groups[group] = new | {"date": today}
    except (DownloadError, build.BuildError) as e:
      offline = offline and isinstance(e, DownloadError) and e.offline
      failed[group] = e
    except Exception as e:  # a file it can't read is no reason to stop the others
      cloudlog.exception(f"tw_limits: {group}")
      offline = False
      failed[group] = e
    if group in failed:
      cloudlog.warning(f"tw_limits: {group} not updated: {type(failed[group]).__name__}: {failed[group]}")
      done = sum(source.group in GROUPS[:GROUPS.index(group) + 1] for source in SOURCES.values())
  if not groups:
    return None, failed, offline
  return {g: (current or {}).get(g, {"count": 0}) for g in GROUPS} | groups | {"version": VERSION, "built": today}, failed, False


def copied(session: requests.Session, remote: str | None, current: dict | None, until: float = math.inf) -> dict | None:
  """COPY_GROUP as it's kept on the repo's tw-limits branch, None if it can't be had. Checked as what's made here is, and
  by what's in it, not by what it says of itself: it changes without a release"""
  url = copy_url(remote)
  if url is None:
    return None
  try:
    data = read_data(io.BytesIO(get(session, url, COPY_MAX_BYTES, copy=True, until=until)))
  except DownloadError as e:
    cloudlog.warning(f"tw_limits: no copy of {COPY_GROUP}: {e}")
    return None
  if data is None:
    return None
  group = data[COPY_GROUP]
  problem = copy_problem(group, datetime.date.today()) or shape_problem(COPY_GROUP, group)  # else it's kept, and not used
  if problem is None and limit_count(group) < MIN_SHARE * (had := limit_count((current or {}).get(COPY_GROUP))):
    problem = f"{limit_count(group)} of {had}"
  if problem is not None:
    cloudlog.warning(f"tw_limits: the copy of {COPY_GROUP} can't be used: {problem}")
    return None
  return group


def with_copy(data: dict | None, current: dict | None, copy: dict) -> dict | None:
  """updated()'s data (None: nothing new) with the copy in it, if it's newer than what's there"""
  base: dict = data or current or {g: {"count": 0} for g in GROUPS} | {"version": VERSION, "built": ""}
  if copy["date"] <= str(base[COPY_GROUP].get("date", "")):
    return data
  return base | {COPY_GROUP: copy, "built": max(str(base.get("built", "")), copy["date"])}


def ship() -> int:
  with new_session() as session:
    data, failed, _ = updated(lambda key: download(session, SOURCES[key]), read_data(SHIPPED_PATH), datetime.date.today().isoformat(),
                              lambda done, total: print(f"{done}/{total}", flush=True))
  if data is not None:
    write_data(data, SHIPPED_PATH)
    print({g: data[g]["count"] for g in GROUPS}, lists_updated(data, datetime.date.today().isoformat()))
  print("not updated:", failed)
  return 1 if failed else 0


def main() -> None:
  from openpilot.common.params import Params
  params = Params()

  def status(state: str, **kwargs) -> None:
    params.put(STATUS_PARAM, {"state": state, **kwargs}, block=True)

  today = datetime.date.today().isoformat() if system_time_valid() else ""
  if not today:
    status("failed", reason="time")
    return
  until = time.monotonic() + DOWNLOAD_S
  current = usable(newest_data(), datetime.date.today())
  with new_session() as session:
    data, failed, offline = updated(lambda key: download(session, SOURCES[key], until), current, today,
                                    lambda done, total: status("running", done=done, total=total), until + READ_S)
    copy = copied(session, params.get("GitRemote"), current, until + READ_S) if COPY_GROUP in failed and not offline else None
  if copy is not None:
    data = with_copy(data, current, copy)
    if data is not None:
      del failed[COPY_GROUP]  # newer or not, it's the newest to be had
  if data is None:
    status("failed", reason="offline" if offline else "sources", failed=sorted(failed))
    return
  try:
    os.makedirs(os.path.dirname(installed_path()), exist_ok=True)
    write_data(data, installed_path())
  except OSError:
    cloudlog.exception("tw_limits: can't write the data")
    status("failed", reason="storage")
    return
  cloudlog.warning(f"tw_limits: updated, {({g: data[g]['count'] for g in GROUPS})}, not {sorted(failed)}")
  status("done", failed=sorted(failed), refused=sorted(g for g, e in failed.items() if isinstance(e, DownloadError) and e.refused),
         kept={g: data[g]["date"] for g in GROUPS if data[g].get("date", today) != today}, lists=lists_updated(data, today, current))


def lists_updated(data: dict, today: str, before: dict | None = None) -> list[int]:
  """[how many of ENFORCEMENT's lists came, how many there are to download]. before: the data there was. A copy isn't of today"""
  asked = [key.removeprefix(f"{ENFORCEMENT}.") for key, source in SOURCES.items() if source.group == ENFORCEMENT]
  found = data[ENFORCEMENT].get("lists", {})
  had = (before or data)[ENFORCEMENT].get("lists", {})
  return [sum(name in found and (found[name].get("date") == today or found[name] != had.get(name)) for name in asked), len(asked)]


def lower_priority(pid: int) -> None:
  """mapd_manager is a real time process and what it starts is too: the update runs when nothing else does"""
  try:
    if sys.platform == "linux":
      os.sched_setscheduler(pid, os.SCHED_OTHER, os.sched_param(0))
    os.setpriority(os.PRIO_PROCESS, pid, 19)
  except OSError:
    cloudlog.exception("tw_limits: can't lower the update's priority")


class UpdateRunner:
  """mapd_manager's: starts the update when it's asked for, one at a time, and says so if it ended without a word. And
  the date of the data in use, for the settings"""
  def __init__(self, params: "Params"):
    self.params = params
    self.process: subprocess.Popen | None = None
    self.started = 0.
    self.date: str | None = None
    status = params.get(STATUS_PARAM)
    if isinstance(status, dict) and status.get("state") == "running":
      params.remove(STATUS_PARAM)  # of a mapd_manager that's gone

  def update(self, now: float, date: str) -> None:
    if date != self.date:
      self.date = date
      self.params.put(DATE_PARAM, date)
    if self.process is not None:
      if self.process.poll() is None:
        if now - self.started >= TIMEOUT_S:
          self.process.kill()  # its end is seen the next time: waiting for it here held up the cameras' warnings
        return
      if self.process.returncode != 0:
        cloudlog.error(f"tw_limits: the update ended with {self.process.returncode}")
        self.params.put(STATUS_PARAM, {"state": "failed", "reason": "sources"})
      self.process = None
    if not self.params.get_bool(UPDATE_PARAM):
      return
    self.params.put_bool(UPDATE_PARAM, False, block=True)
    self.params.put(STATUS_PARAM, {"state": "running", "done": 0, "total": len(SOURCES)}, block=True)
    self.process = subprocess.Popen([sys.executable, "-m", "openpilot.top.mapd.tw_limits.update"], stdin=subprocess.DEVNULL)
    lower_priority(self.process.pid)
    self.started = now


if __name__ == "__main__":
  if "--ship" in sys.argv[1:]:
    sys.exit(ship())
  main()
