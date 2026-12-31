"""TOP: a release and its AGNOS downloaded and got ready while driving, put in place on the next boot (top/system/update_ahead.py)"""
import ctypes
import fcntl
import hashlib
import http.server
import io
import json
import lzma
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import requests

from openpilot.common.basedir import BASEDIR
from openpilot.common.hardware.comma import agnos
from openpilot.top.system import exchange, update_ahead
from openpilot.top.system.update_ahead import Ahead, Gone, Pace, Refused, Stopped, Wanted

GIT_ENV = {"GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@x", "GIT_COMMITTER_NAME": "x", "GIT_COMMITTER_EMAIL": "x@x", "GIT_CONFIG_GLOBAL": "/dev/null"}
MANIFEST_DIR = os.path.join(BASEDIR, update_ahead.MANIFEST_DIR)


def never() -> bool:
  return False


class Repositories(unittest.TestCase):
  """an origin with two releases, and a device that has the first"""
  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    for patch in (mock.patch.dict(os.environ, GIT_ENV), mock.patch.object(update_ahead, "MIN_FREE", 0),
                  mock.patch.object(update_ahead, "driving", return_value=False)):
      patch.start()
      self.addCleanup(patch.stop)
    self.origin, self.device = os.path.join(self.tmp, "origin"), os.path.join(self.tmp, "device")
    os.makedirs(self.origin)
    self.git("init", "-q", "-b", "TOP1001")
    self.git("config", "uploadpack.allowReachableSHA1InWant", "true")
    self.big = os.urandom(300_000)  # what both have
    self.first = self.release("TOP1001", "1.0.0.1", b"one")
    self.second = self.release("TOP1002", "1.0.0.2", b"two" * 1000)
    subprocess.run(["git", "clone", "-q", "--depth=1", "-b", "TOP1001", "file://" + self.origin, self.device], check=True, capture_output=True)
    self.ahead = Ahead(os.path.join(self.tmp, "ahead"), self.device)
    self.wanted = Wanted("TOP1002", self.second[:7])

  def git(self, *args, cwd: str = "") -> str:
    return subprocess.run(["git", *args], cwd=cwd or self.origin, check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()

  def release(self, branch: str, version: str, content: bytes, agnos_version: str = "20.8") -> str:
    """one commit without a parent, as remote_release.sh pushes it"""
    self.git("checkout", "-q", "--orphan", "work")
    self.git("rm", "-rfq", "--ignore-unmatch", ".")
    files = {"big": self.big, "openpilot/run.sh": b"#!/bin/sh\n",
             "gone in 2" if version == "1.0.0.1" else "new/in 2 \u8eca": version.encode(),
             "openpilot/common/version.h": f'#define COMMA_VERSION "{version}"\n'.encode(), "content": content,
             "launch_env.sh": f'if [ -z "$AGNOS_VERSION" ]; then\n  export AGNOS_VERSION="{agnos_version}"\nfi\n'.encode(),
             **{f"{update_ahead.MANIFEST_DIR}/{name}": open(os.path.join(MANIFEST_DIR, name), "rb").read() for name in update_ahead.MANIFESTS}}
    for name, data in files.items():
      os.makedirs(os.path.dirname(os.path.join(self.origin, name)), exist_ok=True)
      with open(os.path.join(self.origin, name), "wb") as f:
        f.write(data)
    os.chmod(os.path.join(self.origin, "openpilot/run.sh"), 0o755)
    os.symlink("openpilot/run.sh", os.path.join(self.origin, "link"))
    self.git("add", "-A")
    self.git("commit", "-q", "-m", f"Update to T.O.P v{version} DEV.\n\nScarab Model")
    self.git("branch", "-f", branch)
    self.git("checkout", "-q", branch)
    self.git("branch", "-D", "work")
    return self.git("rev-parse", branch)


class TestRelease(Repositories):
  def test_only_what_is_new_and_nothing_written_into_the_installed_one(self):
    before = {f: os.stat(os.path.join(d, f)).st_mtime_ns for d, _, files in os.walk(self.device) for f in files}
    found = self.ahead.download(self.wanted, self.first, never)
    self.assertEqual((found.full, found.base, found.agnos, found.images), (self.second, self.first, "20.8", None))
    self.assertEqual(found.message, "Update to T.O.P v1.0.0.2 DEV.\n\nScarab Model")
    self.assertEqual(found.date, int(self.git("show", "-s", "--format=%ct", "TOP1002")))
    self.assertTrue(self.ahead.downloaded(found, self.first))
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(os.path.join(self.ahead.repo, "objects")) for f in files)
    self.assertLess(size, 100_000)  # not the big one, which the device has
    self.assertEqual({f: os.stat(os.path.join(d, f)).st_mtime_ns for d, _, files in os.walk(self.device) for f in files}, before)
    self.assertEqual(self.ahead.percent, None)
    # another TOP was installed meanwhile: it was made for the one before
    self.assertFalse(self.ahead.downloaded(found, self.second))

  def test_kept(self):
    self.assertIsNone(self.ahead.wanted())
    self.ahead.want(self.wanted)
    found = self.ahead.download(self.wanted, self.first, never)
    self.ahead.want(found)
    again = Ahead(self.ahead.root, self.device)
    self.assertEqual(again.wanted(), found)
    self.assertTrue(again.downloaded(found, self.first))
    shutil.rmtree(self.ahead.repo)
    self.assertFalse(Ahead(self.ahead.root, self.device).downloaded(found, self.first))
    for broken in ("{", "[]", '{"x": 1}'):
      with open(os.path.join(self.ahead.root, "wanted.json"), "w") as f:
        f.write(broken)
      self.assertIsNone(self.ahead.wanted())
    self.ahead.discard()
    self.assertTrue(not os.path.exists(self.ahead.root) and self.ahead.left())
    self.ahead.want(self.wanted)  # another one, before that's deleted
    self.ahead.discard()
    self.ahead.empty_trash()
    self.assertFalse(self.ahead.left())
    self.ahead.discard()
    self.ahead.empty_trash()

  def test_not_there_any_more(self):
    self.release("TOP1002", "1.0.0.2", b"again")
    for wanted in (self.wanted, Wanted("TOP1003", self.second[:7])):
      with self.assertRaises(Gone):
        self.ahead.download(wanted, self.first, never)

  def test_no_internet(self):
    os.rename(self.origin, self.origin + "x")
    with self.assertRaises(subprocess.CalledProcessError) as e:
      self.ahead.download(self.wanted, self.first, never)
    self.assertIn("origin", e.exception.stderr)

  def test_no_room(self):
    with mock.patch.object(update_ahead, "MIN_FREE", 1 << 60), self.assertRaises(update_ahead.NoSpace):
      self.ahead.download(self.wanted, self.first, never)

  def test_stopped(self):
    fake = os.path.join(self.tmp, "bin")
    os.makedirs(fake)
    with open(os.path.join(fake, "git"), "w") as f:
      f.write(f'#!/bin/sh\nprintf "Receiving objects:  45%% (9/20)\\rReceiving objects:  50%% (10/20)" >&2\nsleep 60 & echo $! > {self.tmp}/pid\nwait\n')
    os.chmod(os.path.join(fake, "git"), 0o755)
    seen = []

    def stop() -> bool:
      seen.append(self.ahead.percent)
      return len(seen) > 2
    start = time.monotonic()
    with mock.patch.dict(os.environ, PATH=fake + ":" + os.environ["PATH"]), self.assertRaises(Stopped):
      self.ahead.download(self.wanted, self.first, stop)
    self.assertLess(time.monotonic() - start, 10.)
    self.assertEqual((seen[1:], self.ahead.percent), ([50, 50], None))
    with open(os.path.join(self.tmp, "pid")) as f:
      pid = int(f.read())
    for _ in range(50):  # what git started ended with it
      try:
        with open(f"/proc/{pid}/stat") as f:
          if f.read().split()[2] == "Z":
            break
      except FileNotFoundError:
        break
      time.sleep(0.05)
    else:
      self.fail("still running")


class TestPrepare(Repositories):
  def setUp(self):
    super().setUp()
    self.finalized = os.path.join(self.ahead.root, "finalized")

  def prepare(self, wanted: Wanted | None = None) -> Wanted:
    found = self.ahead.download(wanted or self.wanted, self.first, never)
    update_ahead.prepare(self.device, self.ahead.root, found.branch, found.full)
    return found

  def files(self, root: str) -> dict:
    return {os.path.relpath(os.path.join(d, f), root): (os.path.islink(p := os.path.join(d, f)), os.path.islink(p) or os.stat(p).st_mode & 0o777,
                                                       os.readlink(p) if os.path.islink(p) else open(p, "rb").read())
            for d, dirs, files in os.walk(root) if ".git" not in os.path.relpath(d, root).split(os.sep) for f in files}

  def test_as_git_would_have_it(self):
    self.prepare()
    fresh = os.path.join(self.tmp, "fresh")
    subprocess.run(["git", "clone", "-q", "--depth=1", "-b", "TOP1002", "file://" + self.origin, fresh], check=True, capture_output=True)
    self.assertEqual(self.files(self.finalized), self.files(fresh))
    self.assertIn("new/in 2 \u8eca", self.files(self.finalized))
    # it needs nothing of the installed one, nor of what it was downloaded to
    shutil.move(self.finalized, os.path.join(self.tmp, "alone"))
    shutil.rmtree(self.device)
    shutil.rmtree(self.ahead.root)
    alone = os.path.join(self.tmp, "alone")
    self.git("fsck", "--full", cwd=alone)
    self.assertEqual(self.git("status", "--porcelain", cwd=alone), "")
    self.assertEqual(self.git("rev-parse", "HEAD", "--abbrev-ref", "HEAD", "@{u}", cwd=alone).split(), [self.second, "TOP1002", "origin/TOP1002"])
    self.assertEqual(self.git("remote", "get-url", "origin", cwd=alone), "file://" + self.origin)
    # and goes on from there, by updated's commands and by this
    third = self.release("TOP1003", "1.0.0.3", b"three")
    self.git("fetch", "-q", "origin", "TOP1003", cwd=alone)
    self.device, self.first = alone, self.second
    self.ahead = Ahead(os.path.join(self.tmp, "ahead"), alone)
    self.prepare(Wanted("TOP1003", third[:7]))
    self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.finalized), third)

  def test_piece_by_piece(self):
    # the driving models are 80 MB: not all in the memory while they drive the car
    read, pieces = update_ahead.copy, []

    def copy(source, f, size, pace):
      read(source, f, size, mock.Mock(side_effect=lambda f, size: (pieces.append(size), pace(f, size))))
    with mock.patch.object(update_ahead, "COPY_STEP", 1000), mock.patch.object(update_ahead, "copy", copy):
      self.prepare()
    fresh = os.path.join(self.tmp, "fresh")
    subprocess.run(["git", "clone", "-q", "--depth=1", "-b", "TOP1002", "file://" + self.origin, fresh], check=True, capture_output=True)
    self.assertEqual(self.files(self.finalized), self.files(fresh))
    self.assertGreater(len(self.big), 1000)
    self.assertEqual(max(pieces), 1000)
    self.assertEqual(sum(pieces), sum(len(data) for link, _, data in self.files(fresh).values() if not link))

  def test_cut_short(self):
    with open(os.path.join(self.tmp, "out"), "wb") as f, self.assertRaisesRegex(OSError, "2 bytes are missing"):
      update_ahead.copy(io.BytesIO(b"abc"), f, 5, mock.Mock())

  def test_what_the_driver_changed_is_not_taken_along(self):
    # nor is the installed one changed by what's written into the new one
    with open(os.path.join(self.device, "big"), "r+b") as f:
      f.write(b"changed")
    with open(os.path.join(self.device, "of mine"), "w") as f:
      f.write("x")
    self.prepare()
    with open(os.path.join(self.finalized, "big"), "rb") as f:
      self.assertEqual(f.read(), self.big)
    self.assertFalse(os.path.exists(os.path.join(self.finalized, "of mine")))
    with open(os.path.join(self.finalized, "launch_env.sh"), "ab") as f:
      f.write(b"new")
    with open(os.path.join(self.device, "launch_env.sh"), "rb") as f:
      self.assertNotIn(b"new", f.read())

  def test_cut_off_and_again(self):
    os.makedirs(os.path.join(self.finalized, "half"))
    with open(os.path.join(self.finalized, "half", "big"), "wb") as f:
      f.write(b"x")
    self.test_as_git_would_have_it()

  def test_nothing_but_plain_files(self):
    self.git("update-index", "--add", "--cacheinfo", f"160000,{self.first},submodule")
    self.git("commit", "-q", "-m", "Update to T.O.P v1.0.0.2 DEV.")
    self.wanted = Wanted("TOP1002", self.git("rev-parse", "HEAD")[:7])
    with self.assertRaisesRegex(Refused, "submodule is a commit"):
      self.prepare()

  def test_in_a_process_of_its_own(self):
    found = self.ahead.download(self.wanted, self.first, never)
    self.ahead.basedir = BASEDIR  # where the process is from
    asked = []
    slowly = self.ahead._slowly

    def as_from_the_device(*command, **kwargs):
      asked.append(command)
      return slowly(*[self.device if part == BASEDIR else part for part in command], **kwargs)
    with mock.patch.object(self.ahead, "_slowly", as_from_the_device):
      self.ahead.prepare(found, never)
    self.assertFalse(self.ahead.ready(found, self.first))
    self.ahead.mark_ready(found)
    self.assertTrue(self.ahead.ready(found, self.first))
    self.assertFalse(self.ahead.ready(found, self.second))
    self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.finalized), self.second)
    self.ahead.forget()
    self.assertFalse(self.ahead.ready(found, self.first))


  def test_one_at_a_time(self):
    # webrtcd is gone, and what it had started goes on: the next one waits for that
    found = self.ahead.download(self.wanted, self.first, never)
    done = []
    with open(os.path.join(self.ahead.root, "lock"), "w") as lock, mock.patch.object(update_ahead, "prepare", lambda *args: done.append(args)):
      fcntl.flock(lock, fcntl.LOCK_EX)
      thread = threading.Thread(target=update_ahead.main, args=(["--prepare", self.device, self.ahead.root, found.branch, found.full],))
      thread.start()
      thread.join(0.3)
      self.assertEqual((thread.is_alive(), done), (True, []))
      fcntl.flock(lock, fcntl.LOCK_UN)
      thread.join(5.)
    self.assertEqual(done, [(self.device, self.ahead.root, found.branch, found.full)])


class TestInstallAhead(Repositories):
  """launch_chffrplus.sh's part"""
  def setUp(self):
    super().setUp()
    self.found = self.ahead.download(self.wanted, self.first, never)
    update_ahead.prepare(self.device, self.ahead.root, self.found.branch, self.found.full)
    self.ahead.mark_ready(self.found)
    with open(os.path.join(BASEDIR, "launch_chffrplus.sh")) as f:
      self.launch = f.read()
    m = re.search(r"^function install_ahead \{\n.*?^\}\n", self.launch, re.S | re.M)
    assert m
    self.function = m.group(0)

  def boot(self, exchange_works: bool = True) -> int:
    script = self.function.replace("$DIR/top/system/exchange.py", os.path.join(BASEDIR, "top/system/exchange.py") if exchange_works else "/nowhere")
    return subprocess.run(["bash", "-c", f"{script}\ninstall_ahead"], env={**os.environ, "DIR": self.device, "TOP_UPDATE_ROOT": self.ahead.root},
                          capture_output=True).returncode

  def head(self, root: str = "") -> str:
    return self.git("rev-parse", "HEAD", cwd=root or self.device)

  def test_takes_its_place_once(self):
    self.assertEqual(self.boot(), 0)
    self.assertEqual((self.head(), self.git("status", "--porcelain", cwd=self.device)), (self.second, ""))
    self.assertEqual(self.head(os.path.join(self.ahead.root, "finalized")), self.first)
    self.assertEqual(self.boot(), 1)
    self.assertEqual(self.head(), self.second)

  def test_not_for_this_openpilot(self):
    # another one was installed since, by hand
    self.git("commit", "-q", "--allow-empty", "-m", "mine", cwd=self.device)
    mine = self.head()
    self.assertEqual(self.boot(), 1)
    self.assertEqual((self.head(), os.path.exists(os.path.join(self.ahead.root, "ready"))), (mine, False))

  def test_not_whole(self):
    for broken in (lambda: shutil.rmtree(os.path.join(self.ahead.root, "finalized")), lambda: os.truncate(os.path.join(self.ahead.root, "ready"), 0)):
      self.ahead.mark_ready(self.found)
      broken()
      self.assertEqual(self.boot(), 1)
      self.assertEqual(self.head(), self.first)

  def test_never_without_an_openpilot(self):
    # it can't be done in one step: not at all, and not tried on every boot
    self.assertEqual(self.boot(exchange_works=False), 1)
    self.assertEqual((self.head(), self.head(os.path.join(self.ahead.root, "finalized"))), (self.first, self.second))
    self.assertEqual(self.boot(), 1)
    self.assertNotRegex(self.function, r"\bmv\b")  # two of them leave none, with a power cut in between

  def test_in_one_step(self):
    one, two = os.path.join(self.tmp, "one"), os.path.join(self.tmp, "two")
    for path in (one, two):
      os.makedirs(os.path.join(path, os.path.basename(path)))

    class Libc:
      """without a name for it"""
      def __init__(self, libc):
        self.syscall = libc.syscall
    libc = ctypes.CDLL(None, use_errno=True)
    exchange.exchange(one, two)
    self.assertEqual((os.listdir(one), os.listdir(two)), (["two"], ["one"]))
    with mock.patch.object(exchange.ctypes, "CDLL", return_value=Libc(libc)):
      exchange.exchange(one, two)
    self.assertEqual((os.listdir(one), os.listdir(two)), (["one"], ["two"]))
    with self.assertRaises(FileNotFoundError):
      exchange.exchange(one, os.path.join(self.tmp, "three"))
    self.assertEqual(os.listdir(one), ["one"])

  def test_before_anything_else(self):
    launch = self.launch[self.launch.index("function launch {"):]
    self.assertLess(launch.index("if install_ahead; then"), launch.index("overlay_consistent"))
    self.assertRegex(launch, r'if install_ahead; then\n +cd "\$DIR"\n +unset AGNOS_VERSION\n +exec "\$\{BASH_SOURCE\[0\]\}"')


class Server(http.server.BaseHTTPRequestHandler):
  files: dict[str, bytes] = {}
  ranges = True
  cut: int | None = None  # bytes until the connection ends
  asked: list[tuple[str, str, str | None]] = []

  def do_HEAD(self):
    self.do_GET()

  def do_GET(self):
    data, wanted = self.files.get(self.path), self.headers.get("Range")
    self.asked.append((self.command, self.path, wanted))
    if data is None:
      self.send_error(404)
      return
    start = int(wanted.split("=")[1].rstrip("-")) if wanted and self.ranges else 0
    self.send_response(206 if start else 200)
    self.send_header("Content-Length", str(len(data) - start))
    self.end_headers()
    if self.command == "GET":
      self.wfile.write(data[start:] if self.cut is None else data[start:start + self.cut])

  def log_message(self, format, *args):  # noqa: A002
    pass


class TestImages(unittest.TestCase):
  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    self.raw = {"boot": os.urandom(2_500_000), "system": b"s" * 5_000_000 + os.urandom(100_000)}
    self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=self.server.serve_forever, daemon=True).start()
    self.addCleanup(self.server.server_close)
    self.addCleanup(self.server.shutdown)
    Server.files, Server.asked, Server.ranges, Server.cut = {f"/{n}.img.xz": lzma.compress(d) for n, d in self.raw.items()}, [], True, None
    self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
    hashes = {n: hashlib.sha256(d).hexdigest() for n, d in self.raw.items()}
    self.manifest = [{"name": n, "url": f"{self.url}/{n}.img.xz", "hash": hashes[n], "hash_raw": hashes[n], "size": len(d), "sparse": False,
                      "full_check": True, "has_ab": True} for n, d in self.raw.items()]
    self.images = [{"url": f"{self.url}/{n}.img.xz", "size": len(Server.files[f"/{n}.img.xz"])} for n in self.raw]
    self.total = sum(len(data) for data in Server.files.values())
    self.ahead = Ahead(os.path.join(self.tmp, "ahead"))
    os.makedirs(self.ahead.images)
    no_proxy = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    for patch in (mock.patch.dict(os.environ, no_proxy, clear=True), mock.patch.object(update_ahead, "MIN_FREE", 0),
                  mock.patch.object(update_ahead, "driving", return_value=False), mock.patch.object(agnos, "AHEAD_IMAGES", self.ahead.images),
                  mock.patch.object(agnos, "get_partition_path", lambda slot, p: os.path.join(self.tmp, p["name"] + "_b"))):
      patch.start()
      self.addCleanup(patch.stop)
    self.wanted = Wanted("TOP1003", "ccccccc", images=self.images)
    for n in self.raw:  # the other slot
      with open(os.path.join(self.tmp, n + "_b"), "wb") as f:  # a file: opened to write it's emptied, a partition isn't (so full_check)
        f.write(b"\0" * len(self.raw[n]))

  def path(self, name: str) -> str:
    return os.path.join(self.ahead.images, f"{name}.img.xz")

  def test_which_and_how_big(self):
    with mock.patch.object(agnos, "load_manifest", return_value=self.manifest), mock.patch.object(agnos, "get_target_slot_number", return_value=1):
      self.assertEqual(update_ahead.plan_images(self.ahead.images), self.images)
      with open(os.path.join(self.tmp, "boot_b"), "wb") as f:  # there already
        f.write(self.raw["boot"])
      self.assertEqual(update_ahead.plan_images(self.ahead.images), self.images[1:])
    with mock.patch.object(agnos, "load_manifest", side_effect=Exception("abl 29fd7ed1c012 would not boot a comma three")), \
         self.assertRaisesRegex(Refused, "would not boot"):
      update_ahead.plan_images(self.ahead.images)

  def test_downloaded_in_a_process_of_its_own(self):
    self.assertEqual((self.ahead.missing(self.wanted), self.ahead.missing_bytes(self.wanted)), (self.images, self.total))
    self.ahead.get_images(self.wanted, never)
    self.assertEqual((self.ahead.missing(self.wanted), self.ahead.missing_bytes(self.wanted)), ([], 0))
    for name in self.raw:
      with open(self.path(name), "rb") as f:
        self.assertEqual(f.read(), Server.files[f"/{name}.img.xz"])
    with self.assertRaises(subprocess.CalledProcessError):
      self.ahead.get_images(Wanted("TOP1003", "ccccccc", images=[{"url": self.url + "/x", "size": 5}]), never)

  def test_an_agnos_that_is_not_for_it(self):
    # by its exit status, with why
    with mock.patch.object(sys, "executable", os.path.join(self.tmp, "python")):
      with open(sys.executable, "w") as f:
        f.write(f"#!/bin/sh\necho 'x\nException: would not boot' >&2\nexit {update_ahead.REFUSED}\n")
      os.chmod(sys.executable, 0o755)
      with self.assertRaisesRegex(Refused, "^Exception: would not boot$"):
        self.ahead.plan_images(self.wanted, never)
    with mock.patch.object(update_ahead, "plan_images", side_effect=Refused("no")), mock.patch("sys.stderr"):
      self.assertEqual(update_ahead.main(["--plan", self.ahead.images]), update_ahead.REFUSED)

  def test_goes_on_where_it_stopped(self):
    data = Server.files["/boot.img.xz"]
    Server.cut = 1_000_000
    with self.assertRaises((requests.RequestException, OSError)):
      update_ahead.get_images(self.ahead.images, self.images)
    have = os.path.getsize(self.path("boot") + ".part")
    self.assertTrue(0 < have <= 1_000_000)
    self.assertEqual(self.ahead.missing_bytes(self.wanted), self.total - have)
    Server.cut, Server.asked = None, []
    update_ahead.get_images(self.ahead.images, self.images)
    self.assertEqual(Server.asked[0], ("GET", "/boot.img.xz", f"bytes={have}-"))
    with open(self.path("boot"), "rb") as f:
      self.assertEqual(f.read(), data)
    # one that's there isn't asked for again, a server without ranges sends all of it
    os.rename(self.path("system"), self.path("system") + ".part")
    os.truncate(self.path("system") + ".part", 1000)
    Server.asked, Server.ranges = [], False
    update_ahead.get_images(self.ahead.images, self.images)
    self.assertEqual([path for _, path, _ in Server.asked], ["/system.img.xz"])
    with open(self.path("system"), "rb") as f:
      self.assertEqual(f.read(), Server.files["/system.img.xz"])

  def on_the_device(self):
    return (mock.patch.object(agnos, "load_manifest", return_value=self.manifest), mock.patch.object(agnos, "get_target_slot_number", return_value=1),
            mock.patch.object(agnos.time, "sleep"), mock.patch("builtins.print"), mock.patch.object(update_ahead.subprocess, "run"))

  def flash(self, by_updated: bool = False) -> None:
    manifest, slot, sleep, prints, run = self.on_the_device()
    with manifest, slot, sleep, prints, run as abctl:
      if by_updated:
        agnos.flash_agnos_update("agnos.json", 1, mock.Mock())
      else:
        update_ahead.flash_images(self.ahead.images)
        self.assertEqual(abctl.call_args_list[0].args[0], ["abctl", "--set_unbootable", "1"])  # and never set_active: that's the next boot's
        self.assertEqual(len(abctl.call_args_list), 1)
      self.assertTrue(agnos.verify_agnos_update("agnos.json", 1))
      abctl.reset_mock()
      update_ahead.flash_images(self.ahead.images)  # it's there already
      abctl.assert_not_called()
    for name, raw in self.raw.items():
      with open(os.path.join(self.tmp, name + "_b"), "rb") as f:
        self.assertEqual(f.read(len(raw)), raw)

  def test_flashed_without_the_internet(self):
    for by_updated in (False, True):  # or on the boot, if this didn't come to its end
      Server.files = {f"/{n}.img.xz": lzma.compress(d) for n, d in self.raw.items()}
      update_ahead.get_images(self.ahead.images, self.images)
      for n in self.raw:
        with open(os.path.join(self.tmp, n + "_b"), "wb") as f:
          f.write(b"\0" * len(self.raw[n]))
      Server.files, Server.asked = {}, []
      self.flash(by_updated)
      self.assertEqual(Server.asked, [])

  def test_flashed_from_the_internet_as_ever(self):
    self.flash(by_updated=True)
    self.assertEqual([path for _, path, _ in Server.asked], ["/boot.img.xz", "/system.img.xz"])

  def test_an_image_that_is_not_right(self):
    # the right size, and not what the manifest says: another content, or no xz
    for bad in (lzma.compress(os.urandom(2_500_000)), os.urandom(3_000_000)):
      update_ahead.get_images(self.ahead.images, self.images)
      with open(self.path("boot"), "wb") as f:
        f.write(bad)
      Server.asked = []
      manifest, slot, sleep, prints, run = self.on_the_device()
      with manifest, slot, sleep, prints, run, self.assertRaises((lzma.LZMAError, Exception)):
        update_ahead.flash_images(self.ahead.images)
      self.assertEqual(Server.asked, [])  # no GB from the hotspot without asking: it's downloaded again as before
      self.assertEqual([i["url"] for i in self.ahead.missing(self.wanted)], [self.url + "/boot.img.xz"])
      # updated gets it from the internet, as without it
      with open(self.path("boot"), "wb") as f:
        f.write(bad)
      self.flash(by_updated=True)
      self.assertEqual([path for _, path, _ in Server.asked], ["/boot.img.xz"])
      with open(os.path.join(self.tmp, "boot_b"), "wb") as f:
        f.write(b"\0" * len(self.raw["boot"]))
    with open(self.path("boot"), "wb") as f:
      f.write(b"x")
    Server.files = {}
    with self.assertRaisesRegex(Exception, "Maximum retries exceeded"):
      self.flash(by_updated=True)

  def test_an_image_is_not_all_in_the_memory(self):
    # a chunk of a sparse image is up to 252 MB
    raw = os.urandom(9 * 1024 * 1024)
    sparse = struct.pack("<IHHHHIIII", 0xed26ff3a, 1, 0, 28, 12, 4096, len(raw) // 4096, 2, 0) + struct.pack("<HHII", 0xcac1, 0, len(raw) // 4096, 0) + raw + \
             struct.pack("<HHII", 0xcac2, 0, 2, 16) + b"abcd"
    with open(self.path("sparse"), "wb") as f:
      f.write(lzma.compress(sparse, preset=0))
    pieces = list(agnos.unsparsify(agnos.StreamingDecompressor(self.url + "/sparse.img.xz")))
    self.assertEqual(b"".join(pieces), raw + b"abcd" * 2048)
    self.assertLessEqual(max(map(len, pieces)), 4 * 1024 * 1024)

  def test_pace(self):
    waited = []
    for drives in (True, False):
      waited.clear()
      with mock.patch.object(update_ahead, "driving", return_value=drives), mock.patch.object(update_ahead.time, "sleep", waited.append), \
           mock.patch("builtins.print"), open(os.path.join(self.tmp, "out"), "wb") as f:
        pace = Pace(64 * 1024 * 1024)
        for _ in range(64):
          f.write(b"x" * 1024 * 1024)
          pace(f, 1024 * 1024)
      expected = 64 * 1024 * 1024 / update_ahead.PACE_RATE if drives else 0.
      self.assertAlmostEqual(sum(waited), expected, delta=2. if drives else 0.)
      self.assertEqual((pace.said, len(waited)), (100, 8 if drives else 0))

  def test_the_real_manifests_are_told_apart_by_their_names(self):
    # ahead_image() goes by the last part of the url
    names: dict[str, str] = {}
    for name in update_ahead.MANIFESTS:
      with open(os.path.join(MANIFEST_DIR, name)) as f:
        for p in json.load(f):
          base = os.path.basename(p["url"])
          self.assertIn(p["hash_raw"], base)
          self.assertEqual(names.setdefault(base, p["hash_raw"]), p["hash_raw"])


if __name__ == "__main__":
  unittest.main()
