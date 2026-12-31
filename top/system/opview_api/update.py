"""
TOP: software updates from the phone (server.py's /api/update): whether there's a newer TOP, and installing it.

Which is the newest: TOP's releases are branches (TOP1001), each one commit whose title has the version ("Update to T.O.P
v1.0.0.1 DEV. - 2026.12.24", tools/release/build_release.sh). Only those commits are fetched (a few 100 KB), into a folder of
their own: nothing in /data/openpilot is touched. By the version in the title, not the branch's name (TOP010110 is 0.10.1.10).
From the repository this TOP came from: ct921's for the users, tto1979's for the test one. A newer commit on the branch it's on
is an update too (a release built again, a development branch).

Installing is updated's (openpilot/system/updated/updated.py), as from the device's Software page: the branch to get, its
SIGHUP to download it, and a reboot, on which launch_chffrplus.sh puts it in place. Only what was found here can be installed, and only
while the car is off. updated runs only then: a car started meanwhile ends the download, and the TOP that's on it stays.

"later" is for a device that's on with the car only: a release is downloaded and got ready while driving, its AGNOS too if that's another
one, and it's put in place on the next boot (update_ahead.py), without updated. If the device stays on with the car off (comma power), it
restarts for it then. Asked for once, it goes on over as many drives as it takes, until it's installed, called off, or failed.

The topview it goes with (top/TOPVIEW) is told of the TOP that's installed, not of a newer one: the app asks for its own update
once the device has its.
"""
import os
import re
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from openpilot.common.basedir import BASEDIR
from openpilot.common.hardware import HARDWARE
from openpilot.common.hardware.comma.agnos import known_hardware
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.top.system import update_ahead
from openpilot.top.system.opview_api.errors import ApiError
from openpilot.top.system.opview_api.home import OFFROAD_MODE
from openpilot.top.system.update_ahead import Ahead, Wanted

UPDATER = "openpilot.system.updated.updated"
TOPVIEW_FILE = "top/TOPVIEW"  # as it is in the release's commit

RELEASE_RE = re.compile(r"TOP\d+")  # a branch. Not the ones for one device (TOP01019-C3)
TITLE_RE = re.compile(r"Update to T\.O\.P v(?P<title>(?P<version>\d+(?:\.\d+){1,3})\b.*)")  # not "For C3X Only, Update to..."
TOPVIEW_RE = re.compile(r"^topview (?P<version>\d+(?:\.\d+){1,3}):?\s+(?P<url>https://github\.com/[\w.-]+/[\w.-]+)\s*$", re.MULTILINE)
VERSION_RE = re.compile(r"\d+(?:\.\d+)+")
HEAD_RE = re.compile(r"(?P<commit>[0-9a-f]{40})\s+refs/heads/(?P<branch>\S+)")
TAG_RE = re.compile(r"\srefs/tags/v(?P<version>\d+(?:\.\d+){1,3})$", re.MULTILINE)

GIT_TIMEOUT_S = 60.
CHECK_AGAIN_S = 3600.  # asked for the status, the repository is looked at again after this
CHECK_FAILED_S = 60.
CHECK_AT_ONCE_S = 5.  # asked to look again sooner than this after the last time: it isn't
STEP_S = 1.
ANSWER_S = 20.  # for updated to do what it was asked
SETTLED_S = 10.  # idle for as long, what it says it has is what it has: it says so some seconds after it's idle
DOWNLOAD_LIMIT_S = 3 * 3600.  # for all of it, a new AGNOS with it (GBs): updated still there, but stuck
FAILED_S = 5.  # it failed, and didn't begin again: it does at once if it was busy with something else as it was asked
SIGNALS = 3
STATES = {"downloading...": "downloading", "finalizing update...": "finalizing"}  # updated's UpdaterState, here
RESTART_IN_S = 5.  # for the app to be told
LATER_STEP_S = 1.
LATER_PARKED_S = 10.  # the car off for as long
LATER_AGAIN_S = 60.  # after a step that failed: no internet, most likely
LATER_TRIES = 2  # it was ready for a boot, and isn't installed: not got ready, and the device restarted, for good
LATER_FAILS = 3  # it couldn't be got ready
COMMIT_RE = re.compile(r"[0-9a-f]{7}")


@dataclass(frozen=True)
class Commit:
  """the last one of a branch"""
  branch: str
  commit: str
  date: int  # s since 1970
  summary: str  # its title
  version: str = ""  # "1.0.0.1 DEV. - 2026.12.24", "" for one that isn't a release's
  model: str = ""

  @property
  def release(self) -> bool:
    return bool(self.version and RELEASE_RE.fullmatch(self.branch))


def numbers(version: str) -> tuple[int, ...]:
  """"1.0.0.1 DEV. - 2026.12.24 (Scarab Model)" -> (1, 0, 0, 1), to compare"""
  m = VERSION_RE.search(version or "")
  parts = [int(p) for p in m[0].split(".")] if m else []
  return tuple((parts + [0] * 4)[:4])


def topview_of(text: str) -> tuple[str, str]:
  """(version, where to get it)"""
  m = TOPVIEW_RE.search(text)
  return (m["version"], m["url"]) if m else ("", "")


def commit_of(branch: str, commit: str, date: int, message: str) -> Commit:
  paragraphs = [p.strip() for p in message.strip().split("\n\n")]
  summary = paragraphs[0].split("\n")[0][:120]
  m = TITLE_RE.fullmatch(summary)
  model = paragraphs[1] if m and len(paragraphs) > 1 and "\n" not in paragraphs[1] and ":" not in paragraphs[1] else ""
  return Commit(branch, commit, date, summary, m["title"].strip() if m else "", model[:60])


def why(exception: str) -> str:
  """updated's LastUpdateException, the command and all it printed, in a line: git's "fatal: ...", else the last"""
  lines = [line.strip() for line in exception.split("\n") if line.strip()]
  return next((line for line in lines if line.startswith("fatal:")), lines[-1] if lines else "")[:200]


def git(*args: str, cwd: str) -> str:
  """never asks for anything, and ends in time, with what it started (git-remote-https)"""
  env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=10", "LC_ALL": "C"}
  process = subprocess.Popen(["git", *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True)
  try:
    out, err = process.communicate(timeout=GIT_TIMEOUT_S)
  except subprocess.TimeoutExpired:
    os.killpg(process.pid, signal.SIGKILL)
    process.communicate()
    raise
  if process.returncode != 0:
    raise subprocess.CalledProcessError(process.returncode, args[0], stderr=err.decode("utf-8", "replace")[-500:])
  return out.decode("utf-8", "replace")


def topviews(url: str) -> set[str]:
  """the versions of topview that are out, by their tags. Without an answer none: the app then opens the page with all of them"""
  try:
    return {m["version"] for m in TAG_RE.finditer(git("ls-remote", "--tags", "--refs", url, cwd=tempfile.gettempdir()))}
  except (OSError, subprocess.SubprocessError):
    return set()


def look(branch: str, installed: str, basedir: str = BASEDIR) -> list[Commit]:
  """the releases there are, and the last commit of the branch this TOP is on if it isn't the one installed"""
  remote = git("remote", "get-url", "origin", cwd=basedir).strip()
  heads = {m["branch"]: m["commit"] for m in HEAD_RE.finditer(git("ls-remote", "--heads", "origin", cwd=basedir))}
  wanted = [b for b in heads if RELEASE_RE.fullmatch(b)]
  if branch in heads and heads[branch] != installed and branch not in wanted:
    wanted.append(branch)
  if not wanted:
    return []
  with tempfile.TemporaryDirectory(prefix="top_releases") as repo:
    git("init", "-q", "--bare", cwd=repo)
    git("remote", "add", "origin", remote, cwd=repo)
    git("fetch", "-q", "--depth=1", "--filter=tree:0", "--no-tags", "origin", *(f"+refs/heads/{b}:refs/found/{b}" for b in wanted), cwd=repo)
    listed = git("for-each-ref", "--format=%(refname)%00%(objectname)%00%(committerdate:unix)%00%(contents)%01", "refs/found", cwd=repo)
  found = []
  for entry in listed.split("\x01"):
    if entry.strip():
      ref, commit, date, message = entry.lstrip("\n").split("\x00", 3)
      found.append(commit_of(ref.removeprefix("refs/found/"), commit, int(date), message))
  return found


def updaters() -> Iterator[int]:
  """updated's pid. Not a child of its own that is about to be git"""
  for pid in filter(str.isdigit, os.listdir("/proc")):
    try:
      with open(f"/proc/{pid}/cmdline", "rb") as f:
        if UPDATER.encode() in f.read() and os.getpgid(int(pid)) == int(pid):
          yield int(pid)
    except (OSError, ValueError):
      continue


def updater_running() -> bool:
  return any(True for _ in updaters())


def updater_signal(sig: signal.Signals) -> bool:
  """sent to updated, once it takes it: just started, it would end by it. False without one"""
  for pid in updaters():
    try:
      with open(f"/proc/{pid}/status") as f:
        caught = int(next(line for line in f if line.startswith("SigCgt:")).split()[1], 16)
      if caught >> (sig - 1) & 1:
        os.kill(pid, sig)
        return True
    except (OSError, StopIteration, ValueError):
      continue
  return False


def not_with_the_next_boot() -> None:
  """what updated has finalized isn't swapped in (launch_chffrplus.sh) until it has finalized one again"""
  from openpilot.system.updated.updated import set_consistent_flag
  set_consistent_flag(False)


class UpdateAPI:
  def __init__(self, params: Params, basedir: str = BASEDIR, send: Callable[[signal.Signals], bool] = updater_signal,
               now: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
               drop: Callable[[], None] = not_with_the_next_boot, running: Callable[[], bool] = updater_running, ahead: Ahead | None = None,
               agnos: Callable[[], str] = HARDWARE.get_os_version, may_start: Callable[[], bool] = lambda: True):
    self.params = params
    self.basedir = basedir
    self._send = send
    self._now = now
    self._sleep = sleep
    self._drop = drop
    self._running = running
    self._lock = threading.Lock()
    self._found: list[Commit] = []
    self._topviews: set[str] = set()  # the versions that are out
    self._checking = False
    self._checked_t: float | None = None  # the last time it worked
    self._asked_t: float | None = None
    self._check_failed = False
    self._job = ""  # what an update asked for here is at: starting, downloading, finalizing, parking, restarting. "" for none
    self._job_branch = ""
    self._job_commit = ""
    self._failed = ""  # the last one's: a code, and what git or AGNOS's flashing said
    self._error = ""
    self.ahead = ahead or Ahead(basedir=basedir)
    self._agnos = agnos
    self._may_start = may_start  # HomeAPI's
    self._later_running = False
    self._later_state = ""  # downloading, preparing. "" while it waits: for the internet, a yes, or the next boot
    self._later_yes = False  # just said, to a metered connection: wanted.json is the thread's to write once it's there
    self._later_error = ""  # what it waits for that doesn't come by itself: space
    self._later_now = False  # by hand, with the car off or openpilot kept offroad
    if self.ahead.left():  # of before the restart
      self._later_start()

  # *** what there is ***

  @property
  def offroad(self) -> bool:
    return self.params.get_bool("IsOffroad")

  def _topview(self) -> tuple[str, str]:
    try:
      with open(os.path.join(self.basedir, TOPVIEW_FILE)) as f:
        return topview_of(f.read())
    except OSError:
      return "", ""

  def installed(self) -> dict:
    """topview_out: whether the one it goes with can be downloaded"""
    topview, url = self._topview()
    return {"version": self.params.get("Version") or "", "branch": self.params.get("GitBranch") or "",
            "commit": (self.params.get("GitCommit") or "")[:7], "topview": topview, "topview_url": url, "topview_out": topview in self._topviews}

  def updates(self) -> list[tuple[str, Commit]]:
    """a newer release first, then a newer commit of the branch it's on"""
    version, branch, commit = (self.params.get(k) or "" for k in ("Version", "GitBranch", "GitCommit"))
    updates = []
    newest = max((c for c in self._found if c.release), key=lambda c: (numbers(c.version), c.date), default=None)
    if newest is not None and numbers(newest.version) > numbers(version):
      updates.append(("release", newest))
    same = next((c for c in self._found if c.branch == branch), None)
    if same is not None and commit and same.commit != commit and all(c is not same for _, c in updates):
      updates.append(("branch", same))
    return updates

  def ready(self) -> dict | None:
    """what updated has downloaded, for the next boot"""
    if not self.params.get_bool("UpdateAvailable"):
      return None
    parts = [p.strip() for p in (self.params.get("UpdaterNewDescription") or "").split(" / ")]  # version / branch / commit / date
    return {"version": parts[0], "branch": parts[1], "commit": parts[2]} if len(parts) == 4 else None

  def status(self) -> dict:
    self._check_if_due()
    state = self._job or ("starting" if self._later_now else "")
    if not state and self.offroad:  # what it's doing by itself, or asked on the device. Onroad it isn't running, whatever it said last
      state = STATES.get(self.params.get("UpdaterState") or "", "")
      if state and not self._running():  # nor once it's gone
        state = ""
    return {
      "offroad": self.offroad,
      "disabled": self.params.get_bool("DisableUpdates"),
      "metered": self.params.get_bool("NetworkMetered"),
      "installed": self.installed(),
      "updates": [{"kind": kind, "branch": c.branch, "commit": c.commit[:7], "version": c.version, "model": c.model, "date": c.date,
                   "summary": c.summary, "release": c.release} for kind, c in self.updates()],
      "checking": self._checking,
      "checked_ago": round(self._now() - self._checked_t) if self._checked_t is not None else None,
      "check_failed": self._check_failed,
      "state": state,
      "target": self._job_branch,
      "target_commit": self._job_commit,
      "ready": self.ready(),
      "failed": self._failed,
      "error": self._error,
      "later": self.later_status(),
    }

  def actions(self) -> dict[str, Callable[[dict], dict]]:
    return {"check": self.check, "start": self.start, "install": self.install, "later": self.later, "cancel": self.cancel}

  # *** looking for one ***

  def _check_if_due(self) -> None:
    """not while driving: it can wait"""
    if not self.offroad or self._job:
      return
    ago = self._now() - self._asked_t if self._asked_t is not None else None
    if ago is None or ago > (CHECK_FAILED_S if self._check_failed else CHECK_AGAIN_S):
      self._check()

  def check(self, body: dict) -> dict:
    """not while driving, it can wait: each time git asks the repository and fetches what's new"""
    if not self.offroad:
      raise ApiError(409, "onroad", "not while driving")
    if not self._job and (self._asked_t is None or self._now() - self._asked_t >= CHECK_AT_ONCE_S):
      self._check()
    return self.status()

  def _check(self) -> None:
    with self._lock:
      if self._checking:
        return
      self._checking = True
      self._asked_t = self._now()
    threading.Thread(target=self._look, daemon=True, name="opview_update_check").start()

  def _look(self) -> None:
    try:
      self._found = look(self.params.get("GitBranch") or "", self.params.get("GitCommit") or "", self.basedir)
      if url := self._topview()[1]:
        self._topviews = topviews(url)
      self._checked_t, self._check_failed = self._now(), False
    except (OSError, ValueError, subprocess.SubprocessError) as e:
      self._check_failed = True
      cloudlog.warning(f"opview: looking for updates failed: {type(e).__name__} {getattr(e, 'stderr', '') or ''}")
    finally:
      self._checking = False

  # *** installing it ***

  def _begin(self, state: str, branch: str, commit: str) -> None:
    """one at a time, and only parked"""
    with self._lock:
      if self._job:
        raise ApiError(409, "update_busy", "an update is being installed")
      if not self.offroad:
        raise ApiError(409, "onroad", "not while driving")
      self._job, self._job_branch, self._job_commit, self._failed, self._error = state, branch, commit, "", ""

  def _end(self, failed: str = "", error: str = "") -> None:
    if failed:
      cloudlog.warning(f"opview: update to {self._job_branch}: {failed} {error}")
    self._failed, self._error, self._job = failed, error, ""

  def start(self, body: dict) -> dict:
    """{"branch", "commit"}, one of the updates found: downloaded, then the device restarts with it. The one that's ready for the next boot:
    right now"""
    later = self.later_status()
    if later is not None and later["ready"] and (later["branch"], later["commit"]) == (body.get("branch"), body.get("commit")):
      if not self.offroad:
        raise ApiError(409, "onroad", "not while driving")
      self._later_now = True
      return self.status()
    asked = next((c for _, c in self.updates() if c.branch == body.get("branch") and c.commit[:7] == body.get("commit")), None)
    if asked is None:
      raise ApiError(409, "update_gone", "not one of the updates found, look again")
    if self.params.get_bool("DisableUpdates"):
      raise ApiError(409, "update_disabled", "updates are turned off on this device")
    self._begin("starting", asked.branch, asked.commit[:7])
    cloudlog.info(f"opview: update to {asked.branch} {asked.commit[:7]} asked for")
    self._start_thread(self._update, asked)
    return self.status()

  def install(self, body: dict) -> dict:
    """what's downloaded already: the device restarts with it. {"branch", "commit"}: the one the app shows (an older
    app doesn't say)"""
    if (ready := self.ready()) is None:
      raise ApiError(409, "update_gone", "nothing is downloaded")
    if any(body.get(k) not in (None, ready[k]) for k in ("branch", "commit")):
      raise ApiError(409, "update_gone", "another one was downloaded since, look again")
    if self.params.get_bool("DisableUpdates"):
      raise ApiError(409, "update_disabled", "updates are turned off on this device")
    self._begin("restarting", ready["branch"], ready["commit"])
    self._start_thread(self._restart, ready["branch"], ready["commit"], False)
    return self.status()

  def _start_thread(self, run: Callable, *args) -> None:
    def guarded() -> None:
      try:
        run(*args)
      except Exception as e:
        cloudlog.exception("opview: update")
        self._end("update_failed", type(e).__name__)
    threading.Thread(target=guarded, daemon=True, name="opview_update").start()

  def _is_ready(self, asked: Commit, downloaded: bool) -> bool:
    """the one asked for, or, pushed again meanwhile, what was downloaded since from its branch"""
    ready = self.ready()
    return ready is not None and ready["branch"] == asked.branch and (downloaded or ready["commit"] == asked.commit[:7])

  def _update(self, asked: Commit) -> None:
    if not self._is_ready(asked, False):
      if (failed := self._download(asked)) is not None:
        self._undo(asked.branch)
        return self._end(*failed)
    self._restart(asked.branch, asked.commit[:7], True)

  def _undo(self, branch: str) -> None:
    """as it was: updated goes on with the branch the device is on, and what it got of another one, only for this, isn't installed
    with the next boot. The device's own one is kept up with by updated, as ever, and one chosen on the device meanwhile stays"""
    own = self.params.get("GitBranch") or ""
    if self.params.get("UpdaterTargetBranch") == branch:
      self.params.put("UpdaterTargetBranch", own, block=True)
    ready = self.ready()
    if ready is not None and ready["branch"] == branch != own:
      self._drop()
      self.params.put_bool("UpdateAvailable", False, block=True)

  def _download(self, asked: Commit) -> tuple[str, str] | None:
    """why it failed"""
    def ask() -> bool:
      self.params.put("UpdaterTargetBranch", asked.branch, block=True)
      return self._send(signal.SIGHUP)

    self.params.remove("LastUpdateException")
    signals, busy, idle_t = int(ask()), False, self._now()
    asked_t = running_t = self._now()
    while True:
      self._sleep(STEP_S)
      if not self.offroad:
        return "update_onroad", ""
      if self._now() - asked_t > DOWNLOAD_LIMIT_S:
        return "update_no_answer", ""
      if self._running():
        running_t = self._now()
      state = self.params.get("UpdaterState") or "idle"
      if state != "idle":
        # updated gone while it was busy (it crashed, or was killed: nothing starts it again before the next drive) leaves this for
        # good: it was waited for as long, and every update after it refused, one going on
        if self._now() - running_t > ANSWER_S:
          return "update_no_answer", ""
        idle_t = self._now()
        busy = busy or state == "downloading..."
        self._job = STATES.get(state) or self._job
        continue
      # another commit of its branch only once updated is done: it says it's idle before it says what it has now, and goes on at
      # once with what it was asked while it was busy with one before that
      if self._is_ready(asked, busy and self._now() - idle_t > SETTLED_S):
        return None
      error = why(self.params.get("LastUpdateException") or "")
      if error and self._now() - idle_t > FAILED_S:
        return "update_failed", error
      if self._now() - idle_t > ANSWER_S:
        if signals >= SIGNALS:
          return "update_no_answer", ""
        # it isn't up yet (just parked), or was busy with something else as it was asked
        signals, idle_t = signals + 1, self._now()
        ask()

  def _stopped(self, branch: str, commit: str, asked_for: bool) -> bool:
    """whether it isn't to be installed after all: updates were turned off during the download, or what's downloaded isn't what the
    driver said yes to. updated gets the branch, and it may have been pushed again since it was looked at: then it's asked again,
    among the updates once they're looked at again"""
    ready = self.ready()
    if ready is None:  # updated began to download again meanwhile
      self._end("update_failed", "not downloaded any more")
      return True
    if self.params.get_bool("DisableUpdates"):
      failed = "update_disabled", ""
    elif (ready["branch"], ready["commit"]) != (branch, commit):
      self._asked_t = None
      failed = "update_changed", f"{ready['branch']} {ready['commit']}, not {commit}"
    else:
      return False
    if asked_for:
      self._undo(branch)
    self._end(*failed)
    return True

  def _restart(self, branch: str, commit: str, asked_for: bool) -> None:
    """asked_for: it was downloaded for this, not by updated itself or from the device's settings"""
    if self._stopped(branch, commit, asked_for):
      return
    parked = False
    while not parked:
      self._wait_for_park()
      self._job = "restarting"
      self._sleep(RESTART_IN_S)
      if self._stopped(branch, commit, asked_for):  # before the car: what's left there is installed with the next boot
        return
      if not self.offroad:  # started just now: with that boot then
        return self._end("update_onroad")
      parked = self._may_start()
    cloudlog.warning(f"opview: restarting to install {self._job_branch}")
    self.params.put_bool("DoReboot", True, block=True)

  def _wait_for_park(self) -> None:
    """kept offroad with the car on, openpilot is there again after the restart, and ALKA steers as soon as the car moves: only in P, as
    topview's way back from offroad mode is (home.py). The driver may have gone on in the minutes the download took"""
    while self.offroad and not self._may_start():
      self._job = "parking"
      self._sleep(STEP_S)

  # *** later: downloaded while driving, installed with the car off ***

  def later(self, body: dict) -> dict:
    """{"branch", "commit"} of a release, that the phone may have found itself. Whether it is one, and newer, is seen once it's here.
    "metered": the driver says yes to AGNOS's images (1 GB) over a metered connection"""
    branch, commit = body.get("branch"), body.get("commit")
    if not isinstance(branch, str) or not isinstance(commit, str) or not RELEASE_RE.fullmatch(branch) or not COMMIT_RE.fullmatch(commit):
      raise ApiError(409, "update_gone", "not a release")
    if self.params.get_bool("DisableUpdates"):
      raise ApiError(409, "update_disabled", "updates are turned off on this device")
    if self._job:
      raise ApiError(409, "update_busy", "an update is being installed")
    with self._lock:
      wanted = self.ahead.wanted()
      if wanted is None or (wanted.branch, wanted.commit) != (branch, commit):
        cloudlog.info(f"opview: {branch} {commit} asked for, later")
        self._failed = self._error = ""
        self._later_yes = self._later_now = False
        self._later_error = ""
        self.ahead.want(Wanted(branch, commit, metered=body.get("metered") is True))
      elif body.get("metered") is True and not wanted.metered:
        self._later_yes = True
    self._later_start()
    return self.status()

  def cancel(self, body: dict) -> dict:
    """not once it's being installed"""
    if self._job and self.ahead.wanted() is not None:
      raise ApiError(409, "update_busy", "it is being installed")
    with self._lock:
      self.ahead.forget()
    return self.status()

  def _later_keep(self, wanted: Wanted) -> None:
    """how far it is, unless it was called off, or another one asked for, meanwhile"""
    with self._lock:
      now = self.ahead.wanted()
      if now is not None and (now.branch, now.commit) == (wanted.branch, wanted.commit):
        self.ahead.want(wanted)

  def later_status(self) -> dict | None:
    """state: waiting, downloading, preparing, installing (it restarts). ready: installed with the next boot. agnos: AGNOS changes with it,
    bytes: of its images still to come (None: not known yet), ask: they wait for a yes, the connection is metered"""
    wanted = self.ahead.wanted()
    if wanted is None:
      return None
    commit = commit_of(wanted.branch, wanted.full, wanted.date, wanted.message)
    agnos = self._other_agnos(wanted)
    ask = agnos and wanted.images is not None and not self._images_here(wanted) and not self._may_download(wanted)
    state = "installing" if self._job and self._job_branch == wanted.branch else self._later_state or "waiting"
    return {"branch": wanted.branch, "commit": wanted.commit, "version": commit.version, "model": commit.model,
            "ready": self.ahead.ready(wanted, self._installed()), "state": state, "percent": self.ahead.percent, "agnos": agnos,
            "bytes": self.ahead.missing_bytes(wanted) if agnos and wanted.images is not None else None, "ask": ask, "error": self._later_error}

  def _installed(self) -> str:
    return self.params.get("GitCommit") or ""

  def _other_agnos(self, wanted: Wanted) -> bool:
    """another device keeps the AGNOS it has (launch_chffrplus.sh)"""
    return bool(wanted.agnos) and wanted.agnos != self._agnos() and known_hardware()

  def _images_here(self, wanted: Wanted) -> bool:
    return wanted.flashed or (wanted.images is not None and not self.ahead.missing(wanted))

  def _may_download(self, wanted: Wanted) -> bool:
    return wanted.metered or self._later_yes or not self.params.get_bool("NetworkMetered")

  def _later_start(self) -> None:
    with self._lock:
      if self._later_running:
        return
      self._later_running = True
    threading.Thread(target=self._later_run, daemon=True, name="opview_update_later").start()

  def _later_run(self) -> None:
    parked_t: float | None = None  # since when the car is off
    tried = False  # since then
    again_t: dict[str, float] = {}  # not before that, each of the downloads: it failed, or didn't come to what it should have
    asked: tuple[str, str] | None = None
    while True:
      with self._lock:  # one asked for right now has this go on
        wanted = self.ahead.wanted()
        if wanted is None:
          self.ahead.discard()
          self._later_running = False
          break
      try:
        if (wanted.branch, wanted.commit) != asked:
          asked, tried, again_t = (wanted.branch, wanted.commit), False, {}
        if self._later_yes:
          self._later_yes, wanted.metered = False, True
          self._later_keep(wanted)
        if not self.offroad or self.params.get_bool(OFFROAD_MODE):  # kept offroad with the car on isn't parked
          parked_t, tried = None, False
        elif parked_t is None:
          parked_t = self._now()
        if self._later_over(wanted):
          self.ahead.forget()
        elif self._job:
          pass  # started by hand
        elif self.ahead.ready(wanted, self._installed()):
          if self._later_now or (parked_t is not None and not tried and self._now() - parked_t >= LATER_PARKED_S):
            tried = True
            self._later_restart(wanted)
            self._later_now = False
        elif not self.ahead.downloaded(wanted, self._installed()):
          self._later_step("release", wanted, self._later_release, again_t)
        elif self._other_agnos(wanted) and not wanted.flashed:
          if wanted.images is None:
            self._later_step("plan", wanted, self._later_plan, again_t)
          elif self._images_here(wanted):
            self._later_step("flash", wanted, self._later_flash, again_t)
          elif self._may_download(wanted):
            self._later_step("images", wanted, self._later_images, again_t)
        elif wanted.tries >= LATER_TRIES:
          self._later_failed("update_failed", "not installed after the restart")
        else:
          self._later_step("prepare", wanted, self._later_prepare, again_t)
      except Exception:
        cloudlog.exception("opview: update, later")
      self._later_state = ""
      self._sleep(LATER_STEP_S)
    self.ahead.empty_trash()

  def _later_over(self, wanted: Wanted) -> bool:
    """installed, or it makes no sense any more"""
    if (self.params.get("GitCommit") or "").startswith(wanted.commit) or self.params.get_bool("DisableUpdates"):
      return True
    commit = commit_of(wanted.branch, wanted.full, wanted.date, wanted.message)
    return bool(wanted.full) and not (commit.release and self._is_newer(commit))

  def _is_newer(self, commit: Commit) -> bool:
    """by its version, or the same release built again"""
    version, installed = numbers(commit.version), numbers(self.params.get("Version") or "")
    return version > installed or (version == installed and commit.branch == self.params.get("GitBranch"))

  def _later_step(self, what: str, wanted: Wanted, do: Callable[[Wanted, Callable[[], bool]], None], again_t: dict[str, float]) -> None:
    """[what] at most once every LATER_AGAIN_S after the last one ended"""
    if self._now() < again_t.get(what, 0.):
      return
    ours = what in ("flash", "prepare")
    self._later_state = "preparing" if ours else "downloading"

    def stop() -> bool:
      now = self.ahead.wanted()
      return now is None or (now.branch, now.commit) != (wanted.branch, wanted.commit) or bool(self._job) or self.params.get_bool("DisableUpdates")

    try:
      do(wanted, stop)
      self._later_error = ""
    except update_ahead.Stopped:
      pass
    except update_ahead.NoSpace:
      cloudlog.warning(f"opview: {wanted.branch} ahead, {what}: not enough space")
      self._later_error = "space"
    except update_ahead.Gone:
      cloudlog.warning(f"opview: {wanted.branch} {wanted.commit} isn't there any more")
      self._later_failed("update_gone")
    except update_ahead.Refused as e:
      cloudlog.warning(f"opview: {wanted.branch} isn't for this device: {e}")
      self._later_failed("update_failed", str(e)[:200])
    except (OSError, ValueError, subprocess.SubprocessError) as e:
      error = (getattr(e, "stderr", "") or str(e)).strip().split("\n")[-1][:200]
      cloudlog.warning(f"opview: {wanted.branch} ahead, {what} failed: {type(e).__name__} {error}")
      if ours:  # not for want of the internet
        wanted.fails += 1
        if wanted.fails >= LATER_FAILS:
          return self._later_failed("update_failed", error)
        if what == "prepare":
          wanted.full = ""  # it may be what was downloaded
        self._later_keep(wanted)
    finally:
      again_t[what] = self._now() + LATER_AGAIN_S

  def _later_release(self, wanted: Wanted, stop: Callable[[], bool]) -> None:
    found = self.ahead.download(wanted, self._installed(), stop)
    commit = commit_of(found.branch, found.full, found.date, found.message)
    if not (commit.release and self._is_newer(commit)):
      cloudlog.warning(f"opview: {commit.branch} {commit.commit[:7]} isn't a newer release: {commit.summary}")
      return self._later_failed("update_gone")
    cloudlog.info(f"opview: {commit.branch} {commit.commit[:7]} is downloaded")
    self._later_keep(found)

  def _later_plan(self, wanted: Wanted, stop: Callable[[], bool]) -> None:
    self._later_keep(self.ahead.plan_images(wanted, stop))

  def _later_images(self, wanted: Wanted, stop: Callable[[], bool]) -> None:
    self.ahead.get_images(wanted, lambda: stop() or not self._may_download(wanted))  # from the Wi-Fi at home to the hotspot
    cloudlog.info(f"opview: AGNOS {wanted.agnos} for {wanted.branch} is downloaded")

  def _later_flash(self, wanted: Wanted, stop: Callable[[], bool]) -> None:
    self.ahead.flash_images(stop)
    cloudlog.info(f"opview: AGNOS {wanted.agnos} is in the other slot")
    wanted.flashed = True
    self._later_keep(wanted)

  def _later_prepare(self, wanted: Wanted, stop: Callable[[], bool]) -> None:
    self.ahead.prepare(wanted, stop)
    with self._lock:
      if stop():  # called off as it was done
        return
      wanted.tries += 1  # before it's ready: from then on the power may go, and it's installed
      self.ahead.want(wanted)
      self.ahead.mark_ready(wanted)
    cloudlog.info(f"opview: {wanted.branch} {wanted.commit} is ready, installed with the next boot")

  def _later_failed(self, code: str, error: str = "") -> None:
    self._failed, self._error = code, error
    with self._lock:
      self.ahead.forget()

  def _later_restart(self, wanted: Wanted) -> None:
    """the car is off, and the device still on: right now, not on the next drive"""
    try:
      self._begin("restarting", wanted.branch, wanted.commit)
    except ApiError:  # started right now, by the driver or by hand
      return
    parked = False
    while not parked:
      self._wait_for_park()
      self._job = "restarting"
      self._sleep(RESTART_IN_S)
      if not self.offroad or self.params.get_bool("DisableUpdates") or not self.ahead.ready(wanted, self._installed()):
        return self._end()
      parked = self._may_start()
    cloudlog.warning(f"opview: restarting to install {wanted.branch} {wanted.commit}")
    self.params.put_bool("DoReboot", True, block=True)
