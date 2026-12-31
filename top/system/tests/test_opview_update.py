"""TOP: software updates from the phone (top/system/opview_api/update.py)"""
import dataclasses
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Callable
from typing import Any, cast
from unittest import mock

from openpilot.common.basedir import BASEDIR
from openpilot.top.system.opview_api import update
from openpilot.top.system.opview_api.errors import ApiError
from openpilot.top.system.opview_api.update import Commit, UpdateAPI, commit_of, numbers, topview_of
from openpilot.top.system.update_ahead import Ahead, Gone, NoSpace, Refused, Stopped

GIT_ENV = {"GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@x", "GIT_COMMITTER_NAME": "x", "GIT_COMMITTER_EMAIL": "x@x", "GIT_CONFIG_GLOBAL": "/dev/null"}


def release_message(version: str, model: str = "Scarab Model") -> str:
  """as tools/release/build_release.sh writes it"""
  return f"Update to T.O.P v{version}\n\n{model}\n\nInstall URL:\nhttps://bit.ly/x\n\ntopview 0.2.1:\nhttps://github.com/CT921/opview"


class FakeParams:
  def __init__(self, **values):
    self.values: dict[str, Any] = {"IsOffroad": True, **values}
    self.log: list[tuple[str, Any]] = []

  def get(self, key, **kwargs):
    return self.values.get(key)

  def get_bool(self, key):
    return self.values.get(key) is True

  def put(self, key, value, block=False):
    self.values[key] = value
    self.log.append((key, value))

  put_bool = put

  def remove(self, key):
    self.values.pop(key, None)


class TestVersions(unittest.TestCase):
  def test_numbers(self):
    order = ["0.9.9.9 Development", "0.10.0 Release - 2025.09.12", "0.10.0.1 DEV. - 2025.09.12", "0.10.1.9 DEV.", "0.10.1.10 DEV. - 2026.11.16",
             "0.11.3.0 DEV.", "1.0.0.0 DEV. - 2026.12.17 (Scarab Model)", "1.0.0.1 DEV. - 2026.12.24", "1.0.0.10", "1.0.1", "1.1", "2.0.0.0"]
    self.assertEqual(sorted(sorted(order), key=numbers), order)
    self.assertEqual(numbers("1.0"), numbers("1.0.0.0 DEV."))
    self.assertEqual(numbers(""), (0, 0, 0, 0))

  def test_releases_as_they_are_on_the_repository(self):
    # the titles of ct921's branches, Dec 2026
    for branch, message, version in (
      ("TOP1001", release_message("1.0.0.1 DEV. - 2026.12.24"), "1.0.0.1 DEV. - 2026.12.24"),
      ("TOP010110", "Update to T.O.P v0.10.1.10 DEV. - 2026.11.16", "0.10.1.10 DEV. - 2026.11.16"),
      ("TOP098", "Update to T.O.P v0.9.8 Release", "0.9.8 Release"),
      ("TOP01019", "For C3X Only, Update to T.O.P v0.10.1.9 DEV. - 2026.07.01", ""),  # not for every device
      ("TOP814", "update", ""), ("TOP095", "Update to TOP095 Release", ""), ("TOP01012", "Update latcontrol_torque.py", ""), ("TOP1", "", ""),
    ):
      commit = commit_of(branch, "a" * 40, 5, message)
      self.assertEqual((commit.version, commit.release), (version, bool(version)), branch)
    self.assertEqual(commit_of("TOP1001", "a", 5, release_message("1.0.0.1 DEV.")).model, "Scarab Model")
    self.assertEqual(commit_of("TOP1001", "a", 5, "Update to T.O.P v1.0\n\nInstall URL:\nhttps://bit.ly/x").model, "")
    development = commit_of("main-1.0.0.1", "a", 5, "Update to T.O.P v9.0.0.0")
    self.assertFalse(development.release)

  def test_why(self):
    for exception, line in (("command failed: ['git']\nwarning: x\nfatal: no space left\nand the repository exists.\n", "fatal: no space left"),
                            ("[Errno 28] No space left on device", "[Errno 28] No space left on device"), ("a\n b \n\n", "b"), ("", ""),
                            ("x" * 900, "x" * 200)):
      self.assertEqual(update.why(exception), line)

  def test_the_shipped_topview(self):
    with open(os.path.join(BASEDIR, update.TOPVIEW_FILE)) as f:
      text = f.read()
    version, url = topview_of(text)
    self.assertRegex(version, r"^\d+\.\d+\.\d+$")
    self.assertEqual(url, "https://github.com/CT921/opview")
    self.assertEqual(text, f"topview {version}:\n{url}\n")  # the last paragraph of a release's commit, nothing else
    for bad in ("", "topview:\nhttps://github.com/CT921/opview", "topview 0.2.1:\nhttps://example.com/a/b", "topview 0.2.1:\nhttps://github.com/a/b/c d"):
      self.assertEqual(topview_of(bad), ("", ""), bad)


class TestLook(unittest.TestCase):
  """with git, from a repository with branches as ct921's"""
  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    patch = mock.patch.dict(os.environ, GIT_ENV)
    patch.start()
    self.addCleanup(patch.stop)
    self.origin, self.device = os.path.join(self.tmp, "origin"), os.path.join(self.tmp, "device")
    os.makedirs(self.origin)
    self.git("init", "-q", "-b", "TOP1001")
    self.git("config", "uploadpack.allowFilter", "true")
    self.commits = {}
    for branch, message in (("TOP1001", release_message("1.0.0.1 DEV. - 2026.12.24")), ("TOP010110", release_message("0.10.1.10 DEV. - 2026.11.16")),
                            ("TOP814", "update"), ("TOP01019-C3", release_message("9.0.0.0")), ("main-1.0.0.1", "work"), ("gh-pages", "installers"),
                            ("TOP9999-old", release_message("9.9.9.9")), ("x/TOP7777", release_message("7.7.7.7"))):
      self.release(branch, message)
    subprocess.run(["git", "clone", "-q", "--depth=1", "-b", "TOP1001", "file://" + self.origin, self.device], check=True, capture_output=True)
    os.makedirs(os.path.join(self.device, "top"))
    self.params = FakeParams(Version="1.0.0.1 DEV. - 2026.12.24", GitBranch="TOP1001", GitCommit=self.commits["TOP1001"])
    self.topviews: set[str] = set()
    out = mock.patch.object(update, "topviews", lambda url: self.topviews if url else self.fail("no url"))
    out.start()
    self.addCleanup(out.stop)
    self.now = 1000.
    self.api = UpdateAPI(self.params, self.device, now=lambda: self.now)  # ty: ignore[invalid-argument-type]

  def git(self, *args) -> str:
    return subprocess.run(["git", *args], cwd=self.origin, check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()

  def release(self, branch: str, message: str) -> None:
    """one commit without a parent, over the last one, as remote_release.sh pushes it"""
    tree = self.git("mktree") if not self.commits else self.git("rev-parse", next(iter(self.commits.values())) + "^{tree}")
    self.commits[branch] = commit = self.git("commit-tree", tree, "-m", f"{message}")
    self.git("update-ref", f"refs/heads/{branch}", commit)

  def look(self) -> list[tuple[str, str]]:
    self.api._asked_t = self.now  # not by the status too
    self.api._look()
    self.assertFalse(self.api._check_failed)
    return [(kind, c.branch) for kind, c in self.api.updates()]

  def test_the_newest(self):
    before = {f: os.stat(os.path.join(d, f)).st_mtime_ns for d, _, files in os.walk(os.path.join(self.device, ".git")) for f in files}
    self.assertEqual(self.look(), [])
    self.release("TOP1002", release_message("1.0.0.2 DEV. - 2026.12.30", "Beetle Model"))
    self.release("TOP10010", release_message("1.0.0.10 DEV. - 2027.01.30", "Beetle Model"))
    self.assertEqual(self.look(), [("release", "TOP10010")])
    found, = self.api.status()["updates"]
    self.assertEqual({k: found[k] for k in ("kind", "branch", "commit", "version", "model", "release")},
                     {"kind": "release", "branch": "TOP10010", "commit": self.commits["TOP10010"][:7], "version": "1.0.0.10 DEV. - 2027.01.30",
                      "model": "Beetle Model", "release": True})
    self.assertEqual(found["date"], int(self.git("show", "-s", "--format=%ct", "TOP10010")))
    self.assertNotIn("topview", found)  # asked for once this TOP has that version
    # nothing written into the installed one: launch_chffrplus.sh doesn't install an update over a .git that changed
    self.assertEqual({f: os.stat(os.path.join(d, f)).st_mtime_ns for d, _, files in os.walk(os.path.join(self.device, ".git")) for f in files}, before)

  def test_the_same_release_built_again(self):
    self.release("TOP1001", release_message("1.0.0.1 DEV. - 2026.12.26"))
    self.assertEqual(self.look(), [("branch", "TOP1001")])
    self.assertTrue(self.api.status()["updates"][0]["release"])
    self.release("TOP1002", release_message("1.0.0.2 DEV. - 2026.12.30"))
    self.assertEqual(self.look(), [("release", "TOP1002"), ("branch", "TOP1001")])
    self.release("TOP1001", release_message("1.0.0.3 DEV. - 2027.01.02"))  # a newer one under the same name: once
    self.assertEqual(self.look(), [("release", "TOP1001")])
    self.release("TOP1001", release_message("1.0.0.1 DEV. - 2026.12.26"))
    self.params.values["GitCommit"] = ""  # not known: nothing to compare
    self.assertEqual(self.look(), [("release", "TOP1002")])

  def test_a_development_branch(self):
    self.params.values.update(GitBranch="main-1.0.0.1", GitCommit=self.commits["main-1.0.0.1"])
    self.assertEqual(self.look(), [])  # the release of the same version isn't newer
    self.release("main-1.0.0.1", "Freeway traffic: more\n\nabout it")
    self.assertEqual(self.look(), [("branch", "main-1.0.0.1")])
    found, = self.api.status()["updates"]
    self.assertEqual((found["version"], found["summary"], found["release"]), ("", "Freeway traffic: more", False))
    self.params.values["GitBranch"] = "gone"
    self.assertEqual(self.look(), [])

  def test_the_topview_of_the_installed_one(self):
    self.look()
    self.assertEqual({k: v for k, v in self.api.installed().items() if k.startswith("topview")}, {"topview": "", "topview_url": "", "topview_out": False})
    with open(os.path.join(self.device, update.TOPVIEW_FILE), "w") as f:
      f.write("topview 0.2.2:\nhttps://github.com/CT921/opview\n")
    for out in (set(), {"0.2.1"}, {"0.2.1", "0.2.2"}):
      self.topviews = out
      self.look()
      self.assertEqual(self.api.status()["installed"],
                       {"version": "1.0.0.1 DEV. - 2026.12.24", "branch": "TOP1001", "commit": self.commits["TOP1001"][:7],
                        "topview": "0.2.2", "topview_url": "https://github.com/CT921/opview", "topview_out": "0.2.2" in out})

  def test_no_answer(self):
    self.release("TOP1002", release_message("1.0.0.2 DEV."))
    self.assertEqual(self.look(), [("release", "TOP1002")])
    os.rename(self.origin, self.origin + "x")
    with mock.patch.object(update, "cloudlog"):
      self.api._look()
    status = self.api.status()
    self.assertTrue(status["check_failed"] and not status["checking"])
    self.assertEqual([u["branch"] for u in status["updates"]], ["TOP1002"])  # what was found before stays

  def test_asked_again_when(self):
    looked = []
    with mock.patch.object(threading.Thread, "start", lambda thread: looked.append(self.now)):
      self.params.values["IsOffroad"] = False
      self.api.status()
      self.assertEqual(looked, [])  # not while driving
      self.params.values["IsOffroad"] = True
      self.assertTrue(self.api.status()["checking"])
      self.api.check({})
      self.assertEqual(looked, [1000.])  # one at a time
      self.api._checking = False
      self.now += update.CHECK_AGAIN_S - 1
      self.api.status()
      self.assertEqual(len(looked), 1)
      self.now += 2
      self.api.status()
      self.assertEqual(len(looked), 2)
      self.api._checking, self.api._check_failed = False, True
      self.now += update.CHECK_FAILED_S + 1
      self.api.status()
      self.assertEqual(len(looked), 3)
      self.api._checking = False
      self.api.check({})  # tapped again and again: each would ask the repository
      self.assertEqual(len(looked), 3)
      self.now += update.CHECK_AT_ONCE_S
      self.api.check({})  # tapped: at once
      self.assertEqual(len(looked), 4)
      # not while driving, nor while one is installed
      self.api._checking = False
      self.now += 2 * update.CHECK_AGAIN_S
      self.params.values["IsOffroad"] = False
      with self.assertRaises(ApiError) as refused:
        self.api.check({})
      self.assertEqual(refused.exception.code, "onroad")
      self.params.values["IsOffroad"], self.api._job = True, "downloading"
      self.assertEqual(self.api.check({})["state"], "downloading")
      self.assertEqual(len(looked), 4)

  def test_git_ends_in_time(self):
    fake = os.path.join(self.tmp, "bin")
    os.makedirs(fake)
    with open(os.path.join(fake, "git"), "w") as f:
      f.write("#!/bin/sh\nsleep 30 &\nsleep 30\n")  # and a child that holds the pipe, as git-remote-https would
    os.chmod(os.path.join(fake, "git"), 0o755)
    start = time.monotonic()
    with mock.patch.object(update, "GIT_TIMEOUT_S", 0.3), mock.patch.dict(os.environ, PATH=fake + ":" + os.environ["PATH"]), \
         self.assertRaises(subprocess.TimeoutExpired):
      update.git("fetch", cwd=self.tmp)
    self.assertLess(time.monotonic() - start, 5.)


NEW = Commit("TOP1002", "b" * 40, 5, "Update to T.O.P v1.0.0.2", "1.0.0.2 DEV. - 2026.12.30")


class Updated:
  """updated.py's side: its params, second by second. script: (seconds from the signal it takes, what it does)"""
  def __init__(self, params: FakeParams, script: dict[float, Callable[[], None]] | None = None, takes: int = 1):
    self.params, self.script, self.takes = params, script or {}, takes
    self.now, self.asked_t, self.signals, self.there = 100., None, 0, True
    self.every: dict[float, Callable[[], None]] = {}

  def send(self, sig) -> bool:
    assert sig == signal.SIGHUP
    assert self.params.values["UpdaterTargetBranch"] == NEW.branch
    self.signals += 1
    if self.signals < self.takes:
      return False
    if self.asked_t is None:
      self.asked_t = self.now
    return True

  def sleep(self, seconds: float) -> None:
    last, self.now = self.now, self.now + seconds
    assert self.now < 100000., "it never ends"
    if self.asked_t is not None:
      for at, do in self.script.items():
        if last - self.asked_t < at <= self.now - self.asked_t:
          do()
    for at, do in self.every.items():
      if last - 100. < at <= self.now - 100.:
        do()

  def says(self, **values) -> Callable[[], None]:
    return lambda: self.params.values.update(values)


def ready(branch: str = NEW.branch, commit: str = NEW.commit) -> dict:
  return {"UpdateAvailable": True, "UpdaterNewDescription": f"1.0.0.2 DEV. - 2026.12.30 / {branch} / {commit[:7]} / Dec 30"}


class TestInstall(unittest.TestCase):
  def setUp(self):
    patch = mock.patch.object(update, "cloudlog")
    self.log = patch.start()
    self.addCleanup(patch.stop)
    self.params = FakeParams(Version="1.0.0.1 DEV.", GitBranch="TOP1001", GitCommit="a" * 40, UpdaterTargetBranch="TOP1001", UpdaterState="idle")
    self.updated = Updated(self.params)
    says = self.updated.says
    self.download = {2.: says(UpdaterState="checking..."), 5.: says(UpdaterState="downloading..."),
                     600.: says(UpdaterState="finalizing update..."), 660.: says(UpdaterState="idle"), 663.: says(**ready())}
    self.updated.script = self.download
    self.states: list[str] = []
    self.drop = mock.Mock()
    self.api = UpdateAPI(cast(Any, self.params), "/nowhere", self.updated.send, lambda: self.updated.now, self.sleep, self.drop,
                         lambda: self.updated.there)
    self.api._found = [NEW]
    self.api._asked_t = 1e9  # not looked for here
    self.api._start_thread = lambda run, *args: self.run_now(run, *args)
    self.running: list = []

  def run_now(self, run, *args) -> None:
    self.running.append((run, args))

  def sleep(self, seconds: float) -> None:
    self.updated.sleep(seconds)
    if (state := self.api.status()["state"]) != (self.states[-1] if self.states else None):
      self.states.append(state)

  def start(self) -> dict:
    self.assertEqual(self.api.start({"branch": NEW.branch, "commit": NEW.commit[:7]})["state"], "starting")
    run, args = self.running.pop()
    run(*args)
    return self.api.status()

  def rebooted(self) -> bool:
    return ("DoReboot", True) in self.params.log

  def assert_as_it_was(self, status: dict, failed: str) -> None:
    self.assertEqual((status["failed"], status["state"], self.rebooted()), (failed, "", False))
    self.assertEqual(self.params.values["UpdaterTargetBranch"], "TOP1001")

  def test_downloaded_then_restarted(self):
    status = self.start()
    self.assertEqual(self.states, ["starting", "downloading", "finalizing", "restarting"])
    self.assertTrue(self.rebooted())
    self.assertEqual((status["state"], status["target"], status["target_commit"], status["failed"]), ("restarting", "TOP1002", "bbbbbbb", ""))
    self.assertEqual((self.updated.signals, self.params.values["UpdaterTargetBranch"]), (1, "TOP1002"))

  def test_only_restarted_in_p(self):
    # kept offroad with the car on, and the driver went on while it downloaded: openpilot would be back in the middle of the road
    parked = {"is": False}
    self.api._may_start = lambda: parked["is"]
    self.updated.every = {2000.: lambda: parked.update({"is": True}), 2003.: lambda: parked.update({"is": False}), 3000.: lambda: parked.update({"is": True})}
    self.start()
    self.assertEqual(self.states, ["starting", "downloading", "finalizing", "parking", "restarting", "parking", "restarting"])
    self.assertTrue(self.rebooted())
    self.assertGreater(self.updated.now, 3100.)

  def test_downloaded_before(self):
    self.params.values.update(ready())
    self.start()
    self.assertTrue(self.rebooted())
    self.assertEqual(self.updated.signals, 0)

  def test_an_older_one_downloaded_before(self):
    # what's ready is what this TOP's branch had, or an earlier commit of the new one
    for other in (ready("TOP1001"), ready(commit="c" * 40)):
      self.setUp()
      self.params.values.update(other)
      self.start()
      self.assertEqual((self.updated.signals, self.rebooted()), (1, True))  # updated is idle 3 s before it says what it has now
      self.assertGreater(self.updated.now, 700.)
      self.assertFalse(self.drop.called)

  def test_pushed_again_while_it_downloads(self):
    # what the driver said yes to isn't what came: not installed, now or with the next boot. Asked again
    self.download[663.] = self.updated.says(**ready(commit="d" * 40))
    looked = []
    self.api._check = lambda: looked.append(self.updated.now)
    status = self.start()
    self.assert_as_it_was(status, "update_changed")
    self.assertEqual((status["error"], status["ready"], self.drop.call_count), ("TOP1002 ddddddd, not bbbbbbb", None, 1))
    self.assertNotIn("restarting", self.states)
    self.assertTrue(looked)  # again, for the new one to be among the updates
    # yes to that one
    self.api._found = [update.Commit(NEW.branch, "d" * 40, NEW.date, NEW.summary, NEW.version)]
    self.updated.asked_t = None
    self.api.start({"branch": NEW.branch, "commit": "ddddddd"})
    run, args = self.running.pop()
    run(*args)
    self.assertEqual((self.updated.signals, self.rebooted(), self.api.status()["failed"], self.drop.call_count), (2, True, "", 1))

  def test_pushed_again_on_the_branch_it_is_on(self):
    # updated keeps up with that one by itself, for the next boot: only not restarted for it
    self.params.values["GitBranch"] = NEW.branch
    self.download[663.] = self.updated.says(**ready(commit="d" * 40))
    status = self.start()
    self.assertEqual((status["failed"], self.rebooted(), self.drop.called), ("update_changed", False, False))
    self.assertEqual((status["ready"] or {}).get("commit"), "ddddddd")
    self.assertEqual(self.params.values["UpdaterTargetBranch"], NEW.branch)

  def test_another_one_in_the_seconds_before_the_restart(self):
    self.download[666.] = self.updated.says(**ready(commit="d" * 40))
    status = self.start()
    self.assertEqual(self.states[-1], "restarting")
    self.assert_as_it_was(status, "update_changed")
    self.assertEqual(self.drop.call_count, 1)
    # one the device downloaded by itself, or from its settings: what's chosen there stays
    self.setUp()
    self.params.values.update(ready("TOP1003"), UpdaterTargetBranch="TOP1003")
    self.api.install({"branch": "TOP1003", "commit": "bbbbbbb"})
    self.updated.every = {102. - 100.: self.updated.says(**ready("TOP1003", "d" * 40))}
    run, args = self.running.pop()
    run(*args)
    status = self.api.status()
    self.assertEqual((status["failed"], self.rebooted(), self.drop.called), ("update_changed", False, False))
    self.assertEqual((self.params.values["UpdaterTargetBranch"], (status["ready"] or {}).get("commit")), ("TOP1003", "ddddddd"))

  def test_dropped(self):
    # updated's own flag, that launch_chffrplus.sh swaps it in by
    from openpilot.system.updated import updated
    with tempfile.TemporaryDirectory() as finalized, mock.patch.object(updated, "FINALIZED", finalized):
      flag = os.path.join(finalized, ".overlay_consistent")
      updated.set_consistent_flag(True)
      self.assertTrue(os.path.exists(flag))
      for _ in range(2):  # or without one
        update.not_with_the_next_boot()
        self.assertFalse(os.path.exists(flag))
    with open(os.path.join(BASEDIR, "launch_chffrplus.sh")) as f:
      self.assertIn('if [ -f "${STAGING_ROOT}/finalized/.overlay_consistent" ]; then', f.read())

  def test_not_up_yet(self):
    self.updated.takes = 3  # just parked
    self.params.values["LastUpdateException"] = "from before"
    self.start()
    self.assertEqual((self.updated.signals, self.rebooted()), (3, True))

  def test_busy_with_its_own_branch(self):
    # asked while it downloads the branch it's on: on a metered connection the signal alone is forgotten after that
    says = self.updated.says
    self.params.values.update(UpdaterState="downloading...")
    self.updated.script = {}
    self.updated.every = {200.: says(UpdaterState="idle"), 202.: says(UpdaterNewDescription="1.0.0.1 / TOP1001 / eeeeeee / Dec 26"),
                          225.: lambda: self.updated.script.update(self.download) or setattr(self.updated, "asked_t", self.updated.now)}
    self.start()
    self.assertTrue(self.rebooted())
    self.assertEqual(self.updated.signals, 2)
    self.assertGreater(self.updated.now, 900.)

  def test_no_internet(self):
    says = self.updated.says
    self.updated.script = {2.: says(UpdaterState="checking..."), 4.: says(UpdaterState="idle"),
                           5.: says(LastUpdateException="command failed: ['git', 'ls-remote']\nfatal: unable to access: Could not resolve host\n" +
                                                        "\nPlease make sure\n")}
    self.params.values["LastUpdateException"] = "from before"
    status = self.start()
    self.assert_as_it_was(status, "update_failed")
    self.assertEqual(status["error"], "fatal: unable to access: Could not resolve host")
    # and again, with it
    self.updated.script, self.updated.asked_t = self.download, None
    self.assertEqual(self.start()["failed"], "")
    self.assertTrue(self.rebooted())

  def test_failed_and_begun_again_at_once(self):
    # busy with a check of its own as it was asked, that failed: it goes on with what was asked
    says = self.updated.says
    self.updated.script = {1.: says(LastUpdateException="x"), 4.: lambda: self.params.remove("LastUpdateException"),
                           **{t + 3.: do for t, do in self.download.items()}}
    self.start()
    self.assertTrue(self.rebooted())

  def test_no_answer(self):
    self.updated.takes = 99
    status = self.start()
    self.assert_as_it_was(status, "update_no_answer")
    self.assertEqual(self.updated.signals, 1 + update.SIGNALS)
    self.assertLess(self.updated.now, 100. + (1 + update.SIGNALS) * update.ANSWER_S + 10.)  # a minute and a half

  def test_updated_gone(self):
    # it crashed, or was killed, in the middle: what it was doing stays in UpdaterState. Waited for forever, and no other update
    # could be begun until the device was restarted
    for at, state in ((3., "checking..."), (300., "downloading"), (620., "finalizing")):
      self.updated.there, self.updated.asked_t, self.updated.now = True, None, 100.
      self.updated.script = {t: do for t, do in self.download.items() if t < at} | {at: lambda: vars(self.updated).update(there=False)}
      status = self.start()
      self.assert_as_it_was(status, "update_no_answer")
      self.assertLess(self.updated.now, 100. + at + update.ANSWER_S + 5., state)
      self.assertEqual(self.params.values["UpdaterState"], {3.: "checking...", 300.: "downloading...", 620.: "finalizing update..."}[at])
    # once it's there again (the next time the car is parked), the next one goes on
    self.updated.there, self.updated.asked_t, self.updated.now, self.updated.script = True, None, 100., self.download
    self.params.values["UpdaterState"] = "idle"
    self.start()
    self.assertTrue(self.rebooted())

  def test_started_again_in_time(self):
    self.updated.script = {**self.download, 300.: lambda: vars(self.updated).update(there=False),
                           310.: lambda: vars(self.updated).update(there=True)}
    self.start()
    self.assertTrue(self.rebooted())

  def test_stuck(self):
    # there, but it never ends
    self.updated.script = {2.: self.updated.says(UpdaterState="downloading...")}
    status = self.start()
    self.assertEqual((status["failed"], self.rebooted(), self.params.values["UpdaterTargetBranch"]), ("update_no_answer", False, "TOP1001"))
    self.assertEqual(status["state"], "downloading")  # as updated says
    self.assertLess(self.updated.now, 100. + update.DOWNLOAD_LIMIT_S + 5.)

  def test_the_car_started(self):
    self.download[300.] = self.updated.says(IsOffroad=False)
    status = self.start()
    self.assert_as_it_was(status, "update_onroad")
    self.assertLess(self.updated.now, 410.)  # the state it leaves behind isn't waited on
    # as it restarts: not over a car that's on. It's there for the next boot
    self.setUp()
    self.download[664.5] = self.updated.says(IsOffroad=False)
    status = self.start()
    self.assertEqual((status["failed"], status["state"], self.rebooted()), ("update_onroad", "", False))
    self.assertEqual((status["target"], status["target_commit"]), ("TOP1002", "bbbbbbb"))  # the app compares it with what's ready
    self.assertEqual(status["ready"], {"version": "1.0.0.2 DEV. - 2026.12.30", "branch": "TOP1002", "commit": "bbbbbbb"})

  def test_the_car_started_as_another_one_came(self):
    # pushed again, and driven off before that was told: it isn't installed with the next boot either
    self.download[663.] = self.updated.says(**ready(commit="d" * 40))
    self.download[668.] = self.updated.says(IsOffroad=False)
    status = self.start()
    self.assert_as_it_was(status, "update_onroad")
    self.assertEqual((status["ready"], self.drop.call_count), (None, 1))
    # what's downloaded of the device's own branch isn't this one's to undo
    self.setUp()
    self.params.values.update(ready("TOP1001"))
    self.download[300.] = self.updated.says(IsOffroad=False)
    status = self.start()
    self.assert_as_it_was(status, "update_onroad")
    self.assertEqual(((status["ready"] or {}).get("branch"), self.drop.called), ("TOP1001", False))

  def test_updates_turned_off_meanwhile(self):
    for at in (100., 666.):  # during the download, and in the seconds before the restart
      self.setUp()
      self.download[at] = self.updated.says(DisableUpdates=True)
      status = self.start()
      self.assert_as_it_was(status, "update_disabled")
      self.assertEqual((status["ready"], self.drop.call_count, "restarting" in self.states), (None, 1, at > 600.), at)
    # one the device had downloaded by itself: not restarted for it, and as it was
    self.setUp()
    self.params.values.update(ready())
    self.assertEqual((self.api.status()["target"], self.api.status()["target_commit"]), ("", ""))
    self.assertEqual(self.api.install({})["target_commit"], "bbbbbbb")
    self.updated.every = {2.: self.updated.says(DisableUpdates=True)}
    run, args = self.running.pop()
    run(*args)
    status = self.api.status()
    self.assertEqual((status["failed"], self.rebooted(), self.drop.called), ("update_disabled", False, False))
    self.assertEqual((status["ready"] or {}).get("commit"), "bbbbbbb")

  def test_the_car_started_in_the_seconds_before_the_restart(self):
    # with updates turned off in them too, or another one downloaded: it's not only not restarted, it isn't there for the next boot
    for meanwhile, failed in (({"DisableUpdates": True}, "update_disabled"), (ready(commit="d" * 40), "update_changed")):
      self.setUp()
      self.download[666.] = self.updated.says(IsOffroad=False, **meanwhile)
      status = self.start()
      self.assertEqual(self.states[-1], "restarting", failed)
      self.assert_as_it_was(status, failed)
      self.assertEqual((status["ready"], self.drop.call_count), (None, 1), failed)

  def test_another_branch_chosen_on_the_device_meanwhile(self):
    self.download[300.] = self.updated.says(UpdaterTargetBranch="TOP814", **ready("TOP814"))
    self.download[301.] = self.updated.says(IsOffroad=False)
    status = self.start()
    self.assertEqual((status["failed"], (status["ready"] or {}).get("branch"), self.drop.called), ("update_onroad", "TOP814", False))
    self.assertEqual(self.params.values["UpdaterTargetBranch"], "TOP814")

  def test_gone_before_the_restart(self):
    self.download[666.] = self.updated.says(UpdaterState="downloading...", UpdateAvailable=False)
    self.assertEqual(self.start()["failed"], "update_failed")
    self.assertFalse(self.rebooted())

  def test_only_what_was_found_and_parked(self):
    def refused(action, body) -> str:
      with self.assertRaises(ApiError) as e:
        action(body)
      self.assertEqual(e.exception.status, 409)
      return e.exception.code
    asked = {"branch": NEW.branch, "commit": NEW.commit[:7]}
    for body in ({}, {"branch": "TOP1002"}, {**asked, "branch": "evil"}, {**asked, "commit": "ccccccc"}, {"branch": ["TOP1002"], "commit": 5}):
      self.assertEqual(refused(self.api.start, body), "update_gone")
    self.assertEqual(refused(self.api.install, {}), "update_gone")
    self.params.values["DisableUpdates"] = True
    self.assertEqual(refused(self.api.start, asked), "update_disabled")
    self.params.values.update(ready())
    self.assertEqual(refused(self.api.install, {}), "update_disabled")
    self.params.values.update(DisableUpdates=False, IsOffroad=False, **ready())
    self.assertEqual(refused(self.api.start, asked), "onroad")
    self.assertEqual(refused(self.api.install, {}), "onroad")
    self.params.values["IsOffroad"] = True
    self.assertEqual((self.running, self.params.log), ([], []))
    for other in ({"branch": "TOP1002", "commit": "ccccccc"}, {"branch": "TOP1001", "commit": "bbbbbbb"}, {"commit": ["bbbbbbb"]}):
      self.assertEqual(refused(self.api.install, other), "update_gone")  # not the one the app showed
    self.assertEqual(self.api.install({})["state"], "restarting")  # an older app doesn't say
    self.assertEqual(refused(self.api.install, {}), "update_busy")
    self.assertEqual(refused(self.api.start, asked), "update_busy")
    run, args = self.running.pop()
    run(*args)
    self.assertTrue(self.rebooted())

  def test_what_the_device_does_by_itself(self):
    for state, told in (("idle", ""), ("checking...", ""), ("downloading...", "downloading"), ("finalizing update...", "finalizing")):
      self.params.values["UpdaterState"] = state
      self.assertEqual(self.api.status()["state"], told)
      self.updated.there = False  # it crashed: its last word stays
      self.assertEqual(self.api.status()["state"], "")
      self.updated.there = True
    self.params.values["IsOffroad"] = False  # stopped with the car, its last word stays
    self.assertEqual(self.api.status()["state"], "")

  def test_a_crash_ends_it(self):
    del self.api._start_thread  # the real one
    self.api._sleep = mock.Mock(side_effect=KeyError("x"))
    self.api.start({"branch": NEW.branch, "commit": NEW.commit[:7]})
    for _ in range(200):
      if not self.api._job:
        break
      time.sleep(0.02)
    self.assertEqual((self.api._failed, self.api._job), ("update_failed", ""))


class TestSignal(unittest.TestCase):
  """to a process named as manager names updated"""
  def updated(self, code: str) -> subprocess.Popen:
    process = subprocess.Popen([sys.executable, "-c", code + "\nprint('up', flush=True)\ntime.sleep(20)", update.UPDATER + ".test"],
                               stdout=subprocess.PIPE, text=True)
    self.addCleanup(process.wait)
    self.addCleanup(process.kill)
    assert process.stdout is not None
    self.addCleanup(process.stdout.close)
    self.assertEqual(process.stdout.readline(), "up\n")
    return process

  def test_only_once_it_takes_it(self):
    with mock.patch.object(update, "UPDATER", update.UPDATER + ".test"):
      self.assertFalse(update.updater_signal(signal.SIGHUP) or update.updater_running())
      child = self.updated("import signal, time\nsignal.signal(signal.SIGHUP, print)")  # of its own group's leader
      self.assertFalse(update.updater_running())
      early = self.updated("import os, time\nos.setpgrp()")
      self.assertTrue(update.updater_running())
      self.assertFalse(update.updater_signal(signal.SIGHUP))
      process = self.updated("import os, signal, time\nos.setpgrp()\nsignal.signal(signal.SIGHUP, lambda *_: os._exit(3))")  # it may still be printing
      self.assertTrue(update.updater_signal(signal.SIGHUP))
      self.assertEqual(process.wait(10), 3)
      self.assertEqual((early.poll(), child.poll()), (None, None))

  def test_the_name_manager_gives_it(self):
    with open(os.path.join(BASEDIR, "openpilot/system/manager/process_config.py")) as f:
      self.assertRegex(f.read(), rf'PythonProcess\("updated", "{re.escape(update.UPDATER)}", only_offroad')
    with open(os.path.join(BASEDIR, "openpilot/system/updated/updated.py")) as f:
      source = f.read()
    for state in ("downloading...", "finalizing update...", "idle"):
      self.assertIn(f'params.put("UpdaterState", "{state}"', source)
    self.assertIn("signal.signal(signal.SIGHUP, self.update_now)", source)
    self.assertIn('return f"{version} / {branch} / {commit} / {commit_date}"', source)


class Rebooted(BaseException):
  pass


class FakeAhead(Ahead):
  """what's downloaded and got ready without doing it: it takes some seconds, and the internet for some of it"""
  def __init__(self, root: str, later: "TestLater"):
    super().__init__(root, "/nowhere")
    self.later, self.internet, self.message, self.agnos = later, True, release_message("1.0.0.2 DEV. - 2026.12.31"), "20.8"
    self.fails: dict[str, Exception] = {}
    self.here: set[str] = set()
    self.calls: list[str] = []

  def _step(self, what: str, stop: Callable[[], bool], seconds: int = 20, internet: bool = True) -> None:
    self.calls.append(what)
    if what in self.fails:
      raise self.fails[what]
    if internet and not self.internet:
      raise subprocess.CalledProcessError(128, "git", stderr="fatal: unable to access")
    for _ in range(seconds):
      self.later.sleep(1.)
      if stop():
        raise Stopped

  def empty_trash(self):
    shutil.rmtree(self.trash, ignore_errors=True)

  def downloaded(self, wanted, installed):
    return bool(wanted.full) and wanted.base == installed

  def download(self, wanted, installed, stop):
    self._step("release", stop)
    return dataclasses.replace(wanted, full=wanted.commit + "0" * 33, message=self.message, date=5, agnos=self.agnos, base=installed, images=None,
                               flashed=False)

  def plan_images(self, wanted, stop):
    self._step("plan", stop, 2)
    return dataclasses.replace(wanted, images=[{"url": "https://x/system.img.xz", "size": 1000}])

  def missing(self, wanted):
    return [i for i in wanted.images or [] if i["url"] not in self.here]

  def missing_bytes(self, wanted):
    return sum(i["size"] for i in self.missing(wanted))

  def get_images(self, wanted, stop):
    self._step("images", stop, 100)
    self.here |= {i["url"] for i in wanted.images}

  def flash_images(self, stop):
    if "flash" in self.fails:
      self.here.clear()  # what isn't right is deleted
    self._step("flash", stop, 200, False)

  def prepare(self, wanted, stop):
    self._step("prepare", stop, 60, False)


class TestLater(unittest.TestCase):
  """asked for while driving, got ready while driving, and there on the next boot"""
  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp, True)
    for patch in (mock.patch.object(update, "cloudlog"), mock.patch.object(update, "known_hardware", return_value=True)):
      patch.start()
      self.addCleanup(patch.stop)
    self.params = FakeParams(IsOffroad=False, Version="1.0.0.1 DEV. - 2026.12.24 (Scarab Model)", GitBranch="TOP1001", GitCommit="a" * 40,
                             UpdaterTargetBranch="TOP1001", UpdaterState="idle")
    self.ahead = FakeAhead(os.path.join(self.tmp, "ahead"), self)
    self.device()

  def device(self) -> None:
    """as it starts"""
    self.updated = Updated(self.params)
    self.params.log.clear()
    self.at: dict[float, Callable[[], None]] = {}  # by the clock
    with mock.patch.object(threading, "Thread") as self.thread:
      self.api = UpdateAPI(cast(Any, self.params), "/nowhere", self.updated.send, lambda: self.updated.now, self.sleep, mock.Mock(),
                           lambda: self.params.values["IsOffroad"], self.ahead, lambda: "20.8")
    self.api._asked_t = 1e9
    self.states: list[tuple[str, bool]] = []

  def boot(self) -> bool:
    """the power was cut, and comes again. launch_chffrplus.sh first: whether it's the new one then"""
    wanted, there = self.ahead.wanted(), os.path.join(self.ahead.root, "ready")
    new = wanted is not None and self.ahead.ready(wanted, self.params.values["GitCommit"])
    if os.path.exists(there):
      os.unlink(there)
    if new:
      self.params.values.update(Version="1.0.0.2 DEV. - 2026.12.31", GitBranch=NEW.branch, GitCommit=NEW.commit)
    self.device()
    return new

  def sleep(self, seconds: float) -> None:
    last = self.updated.now
    self.updated.sleep(seconds)
    for at, do in list(self.at.items()):
      if last < at <= self.updated.now:
        do()
    later = self.api.status()["later"]
    if later is not None and (state := (later["state"], later["ready"])) != (self.states[-1] if self.states else None):
      self.states.append(state)
    if ("DoReboot", True) in self.params.log:
      raise Rebooted

  def ask(self, **more) -> dict:
    with mock.patch.object(threading, "Thread"):
      return self.api.later({"branch": NEW.branch, "commit": NEW.commit[:7], **more})["later"]

  def later(self) -> dict:
    return self.api.status()["later"]

  def run_for(self, seconds: float) -> bool:
    """whether it restarted"""
    class Enough(BaseException):
      pass

    def enough():
      raise Enough
    end = self.updated.now + seconds
    self.at[end] = enough
    try:
      self.api._later_run()
    except Enough:
      pass
    except Rebooted:
      return True
    finally:
      del self.at[end]
    return False

  def car(self, off: bool) -> None:
    self.params.values["IsOffroad"] = off

  def test_without_power_once_the_car_is_off(self):
    later = self.ask()
    self.assertEqual((later["branch"], later["commit"], later["version"], later["ready"], later["state"]), (NEW.branch, NEW.commit[:7], "", False, "waiting"))
    self.assertFalse(self.run_for(600))  # a drive
    self.assertEqual(self.states, [("downloading", False), ("waiting", False), ("preparing", False), ("waiting", True)])
    later = self.later()
    self.assertEqual((later["version"], later["model"], later["agnos"], later["ask"]), ("1.0.0.2 DEV. - 2026.12.31", "Scarab Model", False, False))
    self.assertEqual((self.updated.signals, self.ahead.calls), (0, ["release", "prepare"]))  # nothing of updated's
    self.assertTrue(self.boot())
    self.assertTrue(self.thread.called)
    self.assertFalse(self.run_for(600))
    self.assertIsNone(self.later())
    self.assertFalse(self.ahead.left())

  def test_the_power_goes_at_any_time(self):
    # a minute on each drive: it takes some of them, and comes to its end
    self.ahead.agnos = "21.0"
    self.ask()
    for _ in range(40):
      self.run_for(230)
      if self.boot():
        break
    else:
      self.fail("never installed")
    self.assertEqual(self.ahead.calls.count("release"), 1)  # what was done isn't done again
    self.assertEqual(self.ahead.calls[-1], "prepare")

  def test_with_power_it_restarts_once_the_car_is_off(self):
    self.ask()
    self.run_for(600)
    self.car(True)
    self.assertFalse(self.run_for(5))  # the driver goes on right away
    self.car(False)
    self.assertFalse(self.run_for(600))
    self.car(True)
    self.at[self.updated.now + update.LATER_PARKED_S + 3] = lambda: self.car(False)  # or as it's about to
    self.assertFalse(self.run_for(60))
    self.assertEqual((self.api.status()["state"], self.api.status()["failed"], self.later()["ready"]), ("", "", True))
    self.car(True)
    self.assertTrue(self.run_for(60))
    self.assertEqual(self.states[-1], ("installing", True))
    self.assertTrue(self.boot())

  def test_kept_offroad_is_not_parked(self):
    # by the driver, with the car on: no restart by itself, which would have openpilot back while driving
    self.ask()
    self.car(True)
    self.params.values["dp_device_offroad"] = True
    parked = {"is": False}
    self.api._may_start = lambda: parked["is"]
    self.assertFalse(self.run_for(1000))
    self.assertTrue(self.later()["ready"])
    # asked for by hand: once it's in P
    self.api.start({"branch": NEW.branch, "commit": NEW.commit[:7]})
    self.assertFalse(self.run_for(300))
    self.assertEqual(self.api.status()["state"], "parking")
    parked["is"] = True
    self.api._job = ""  # run_for() ended the loop in the middle of it
    self.api._later_now = True
    self.assertTrue(self.run_for(60))

  def test_no_space(self):
    # not "no internet": the driver can do something about it
    self.ahead.fails["prepare"] = NoSpace("not enough space")
    self.ask()
    self.run_for(1000)
    self.assertEqual((self.later()["error"], self.api.status()["failed"]), ("space", ""))
    self.ahead.fails.clear()
    self.run_for(200)
    self.assertEqual((self.later()["error"], self.later()["ready"]), ("", True))

  def test_goes_on_with_the_car_off(self):
    self.ask()
    self.car(True)
    self.assertTrue(self.run_for(600))

  def test_not_there_after_the_boot(self):
    # something else is in /data/openpilot, or it couldn't be put in place: not a restart each time the car is off, for good
    self.ask()
    self.car(True)
    restarts = 0
    for _ in range(5):
      restarts += self.run_for(600)
      if self.ahead.wanted() is None:
        break
      os.unlink(os.path.join(self.ahead.root, "ready"))
      self.device()
    self.assertEqual(restarts, update.LATER_TRIES)
    status = self.api.status()
    self.assertEqual((status["later"], status["failed"]), (None, "update_failed"))

  def test_another_openpilot_by_then(self):
    # updated's, or by hand: what was made for the other one isn't used
    self.ask()
    self.run_for(600)
    self.params.values["GitCommit"] = "e" * 40
    self.assertFalse(self.later()["ready"])
    self.assertFalse(self.boot())
    self.run_for(600)
    self.assertEqual((self.ahead.calls, self.later()["ready"]), (["release", "prepare"] * 2, True))

  def test_no_internet_for_a_while(self):
    self.ahead.internet = False
    self.ask()
    self.run_for(600)
    self.assertTrue(5 < len(self.ahead.calls) < 15)  # not all the time
    self.assertEqual((self.later()["state"], self.api.status()["failed"]), ("waiting", ""))
    self.boot()  # the next day
    self.ahead.internet = True
    self.run_for(120)
    self.assertTrue(self.later()["ready"])

  def test_another_agnos(self):
    self.ahead.agnos = "21.0"
    self.ask()
    self.run_for(600)
    self.assertEqual(self.ahead.calls, ["release", "plan", "images", "flash", "prepare"])
    later = self.later()
    self.assertEqual((later["agnos"], later["bytes"], later["ready"], later["ask"]), (True, 0, True, False))

  def test_another_agnos_over_a_hotspot(self):
    self.ahead.agnos = "21.0"
    self.params.values["NetworkMetered"] = True
    self.ask()
    self.run_for(600)
    self.assertEqual(self.ahead.calls, ["release", "plan"])  # the driver's asked first
    later = self.later()
    self.assertEqual((later["ask"], later["bytes"], later["ready"], later["state"]), (True, 1000, False, "waiting"))
    self.assertFalse(self.boot())  # not without its AGNOS
    # the Wi-Fi at home needs no yes, and stops with it
    self.params.values["NetworkMetered"] = False
    self.at[self.updated.now + 30] = lambda: self.params.values.update(NetworkMetered=True)
    self.run_for(60)
    self.assertEqual((self.ahead.calls[-1], self.ahead.here, self.later()["ask"]), ("images", set(), True))
    self.assertFalse(self.ask(metered=True)["ask"])
    self.run_for(600)
    self.assertTrue(self.later()["ready"])
    wanted = self.ahead.wanted()
    assert wanted is not None
    self.assertTrue(wanted.metered)  # over a boot too

  def test_an_agnos_for_another_device(self):
    self.ahead.agnos = "21.0"
    with mock.patch.object(update, "known_hardware", return_value=False):  # it keeps the one it has
      self.ask()
      self.run_for(100)
      self.assertEqual((self.ahead.calls, self.later()["ready"]), (["release", "prepare"], True))
    self.api.cancel({})
    self.run_for(5)
    self.ahead.fails["plan"] = Refused("abl would not boot a comma three")
    self.ask()
    self.run_for(100)
    status = self.api.status()
    self.assertEqual((status["later"], status["failed"], status["error"]), (None, "update_failed", "abl would not boot a comma three"))

  def test_what_is_no_newer_release(self):
    for message in (release_message("1.0.0.0 DEV."), "work", ""):
      self.ahead.message = message
      self.ahead.fails.clear()
      if not message:
        self.ahead.fails["release"] = Gone()
      self.ask()
      self.run_for(60)
      status = self.api.status()
      self.assertEqual((status["later"], status["failed"]), (None, "update_gone"), message)
    self.ahead.fails = {}
    # built again: the same version on the same branch
    self.params.values["GitBranch"] = NEW.branch
    self.ahead.message = release_message("1.0.0.1 DEV. - 2026.12.31")
    self.ask()
    self.run_for(200)
    self.assertTrue(self.later()["ready"])

  def test_refused(self):
    for branch, commit in ((None, None), ("main-1.0.0.2", "bbbbbbb"), ("TOP1002", "x"), ("TOP1002;x", "bbbbbbb"), (5, "bbbbbbb"), ("TOP1002", "b" * 40)):
      with self.assertRaises(ApiError) as e:
        self.api.later({"branch": branch, "commit": commit})
      self.assertEqual(e.exception.code, "update_gone", (branch, commit))
    self.params.values["DisableUpdates"] = True
    with self.assertRaises(ApiError) as e:
      self.ask()
    self.assertEqual(e.exception.code, "update_disabled")
    self.assertIsNone(self.ahead.wanted())

  def test_right_now(self):
    # parked in P with openpilot kept offroad: the one that's ready, without waiting for a moment
    self.ask()
    self.run_for(300)
    asked = {"branch": NEW.branch, "commit": NEW.commit[:7]}
    with self.assertRaises(ApiError) as e:
      self.api.start(asked)
    self.assertEqual(e.exception.code, "onroad")
    self.car(True)
    self.assertEqual(self.api.start(asked)["state"], "starting")  # for the app to know at once
    self.assertTrue(self.run_for(8))
    with self.assertRaises(ApiError) as e:  # another one than that: only what the device found
      self.api.start({"branch": NEW.branch, "commit": "ccccccc"})
    self.assertEqual(e.exception.code, "update_gone")

  def test_it_cannot_be_prepared(self):
    # downloaded anew, it may be that. A few times, not on every drive for good
    self.ahead.fails["prepare"] = subprocess.CalledProcessError(1, "python", stderr="Traceback\nOSError: big isn't there\n")
    self.ask()
    self.run_for(1000)
    status = self.api.status()
    self.assertEqual((status["later"], status["failed"], status["error"]), (None, "update_failed", "OSError: big isn't there"))
    self.assertEqual(self.ahead.calls, ["release", "prepare"] * update.LATER_FAILS)

  def test_an_image_that_is_not_right(self):
    self.ahead.agnos = "21.0"
    self.ahead.fails["flash"] = subprocess.CalledProcessError(1, "python", stderr="Exception: Raw hash mismatch")
    self.ask()
    self.at[self.updated.now + 200] = lambda: self.ahead.fails.clear()
    self.run_for(1000)
    self.assertEqual(self.ahead.calls, ["release", "plan", "images", "flash", "images", "flash", "prepare"])
    self.assertTrue(self.later()["ready"])

  def test_a_step_that_comes_to_nothing_is_not_repeated_at_once(self):
    # it says it's there, and it isn't
    self.ask()
    with mock.patch.object(self.ahead, "downloaded", return_value=False):
      self.run_for(600)
    self.assertLess(len(self.ahead.calls), 10)

  def test_called_off_as_it_is_done(self):
    # between the last look at that and writing down that it's here
    for step in ("download", "prepare"):
      self.ask()
      do = getattr(self.ahead, step)
      with mock.patch.object(self.ahead, step, lambda *args, do=do: (do(*args), self.api.cancel({}))[0]):
        self.run_for(200)
      self.assertIsNone(self.ahead.wanted())
      self.assertFalse(self.ahead.left(), step)

  def test_called_off(self):
    self.ask()
    self.at[self.updated.now + 10] = lambda: [self.api.cancel({})].clear()
    self.assertFalse(self.run_for(60))
    self.assertFalse(self.ahead.left())
    self.assertEqual((self.later(), self.api.status()["failed"]), (None, ""))
    # once it's ready too: not with the next boot any more
    self.ask()
    self.run_for(300)
    self.assertTrue(self.later()["ready"])
    self.api.cancel({})
    self.assertFalse(self.boot())
    # updates turned off on the device
    self.ask()
    self.run_for(300)
    self.params.values["DisableUpdates"] = True
    self.run_for(5)
    self.assertIsNone(self.later())
    self.params.values["DisableUpdates"] = False
    # not any more while it restarts
    self.ask()
    self.run_for(300)
    self.car(True)
    refused = []

    def cancel():
      with self.assertRaises(ApiError) as e:
        self.api.cancel({})
      refused.append(e.exception.code)
    self.at[self.updated.now + update.LATER_PARKED_S + 2] = cancel
    self.assertTrue(self.run_for(60))
    self.assertEqual(refused, ["update_busy"])

  def test_installed_by_hand_meanwhile(self):
    self.ask()
    self.at[self.updated.now + 5] = lambda: setattr(self.api, "_job", "downloading")
    self.run_for(100)
    self.assertEqual((self.ahead.calls, self.later()["ready"]), (["release"], False))  # stopped for it
    self.assertEqual(self.updated.signals, 0)

  def test_another_one_asked_for(self):
    self.ask()
    self.at[self.updated.now + 50] = lambda: [self.api.later({"branch": "TOP1003", "commit": "ccccccc"})].clear()
    self.ahead.message = release_message("1.0.0.3 DEV.")
    self.run_for(300)
    later = self.later()
    self.assertEqual((later["branch"], later["ready"], self.ahead.calls), ("TOP1003", True, ["release", "prepare"] * 2))


if __name__ == "__main__":
  unittest.main()
