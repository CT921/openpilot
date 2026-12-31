"""
TOP: a release downloaded and got ready while driving, and put in place on the next boot (opview_api/update.py has it done, asked for by the
phone).

updated (openpilot/system/updated/updated.py) only runs with the car off. Many devices have no power then (no comma power), and the others
turn themselves off some minutes later, with the phone and its hotspot gone. So nothing here needs the car to be off:
1. download: only what the release has and the installed one doesn't (23 MB from TOP1001 to TOP1002)
2. its AGNOS, if that's another one: its images (some 1 GB, in as many drives as it takes), then flashed to the slot that isn't in use. Over a
   metered connection, a phone's hotspot, they're downloaded only once the driver said yes to that
3. prepare: the release next to the installed one, whole and checked, and only then said to be ready
launch_chffrplus.sh (install_ahead) puts it in place on the next boot, and its AGNOS after that as ever (agnos_init). The power can go at any
time: what isn't ready isn't used, and is gone on with on the next drive.

It's for what the others leave: processes of their own (this file's main()) with the lowest priority, on the slow cores, writing slowly while
driving (Pace). Nothing in /data/openpilot is touched. If the installed TOP changes meanwhile, what was made for the other one isn't used.

/data/top_update:
- wanted.json: the release the driver said yes to, and how far it is
- repo: a bare repository with it, that borrows the installed one's objects (alternates)
- agnos: its AGNOS's manifests and images, *.part for one that isn't whole yet
- finalized: what will be /data/openpilot. The one it was, after that
- ready: finalized is. The installed commit it's for, and its own
"""
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from typing import IO

from openpilot.common.basedir import BASEDIR

ROOT = os.getenv("TOP_UPDATE_ROOT", "/data/top_update")
STALL_S = 60  # not a byte for this long: git gives up, and it's tried again
STEP_S = 0.5
MIN_FREE = 2 * 1024 ** 3  # bytes that stay free: the release takes some 700 MB
SLOW_CORES = "0-3"
AGNOS_RE = re.compile(r'^\s*export AGNOS_VERSION="(?P<version>[\d.]+)"', re.MULTILINE)
PROGRESS_RE = re.compile(rb"Receiving objects:\s+(?P<percent>\d+)%")  # as git says it, and what runs here does
MANIFESTS = ("agnos.json", "agnos_tici.json")
MANIFEST_DIR = "openpilot/common/hardware/comma"
CHUNK = 128 * 1024  # what's lost at most of a download that's cut off
REFUSED = 3  # the exit status for one that isn't for this device: it won't be another time either
PACE_STEP = 8 * 1024 ** 2  # bytes that are written before it waits for the disk
COPY_STEP = 4 * 1024 ** 2  # bytes of a file in the memory at a time
PACE_RATE = 12 * 1024 ** 2  # bytes/s while driving: loggerd writes some 4 MB/s to the same disk


@dataclass
class Wanted:
  branch: str
  commit: str  # as it was asked for, the first 7 digits
  full: str = ""  # from here on once it's downloaded
  message: str = ""  # the commit's
  date: int = 0
  agnos: str = ""  # the AGNOS it runs on
  base: str = ""  # the installed commit it was downloaded for, as openpilot knows it (GitCommit)
  images: list[dict] | None = None  # {"url", "size"} of the AGNOS images that it takes. None: not known yet
  metered: bool = False  # they may be downloaded over a metered connection
  flashed: bool = False
  tries: int = 0  # it was ready for a boot
  fails: int = 0  # it couldn't be flashed or prepared


class Stopped(Exception):
  """not wanted any more, or something else goes first"""


class Gone(Exception):
  """the branch has another commit by now"""


class Refused(Exception):
  """it isn't for this device"""


class NoSpace(OSError):
  pass


@dataclass
class Ahead:
  root: str = ROOT
  basedir: str = BASEDIR
  percent: int | None = field(default=None, init=False)  # of what's going on
  _seen: str = field(default="", init=False)  # the commit that's known to be here: git isn't asked every second of the drive

  def _path(self, name: str) -> str:
    return os.path.join(self.root, name)

  @property
  def repo(self) -> str:
    return self._path("repo")

  @property
  def images(self) -> str:
    return self._path("agnos")

  # *** what's wanted ***

  def wanted(self) -> Wanted | None:
    try:
      with open(self._path("wanted.json")) as f:
        return Wanted(**json.load(f))
    except (OSError, ValueError, TypeError):
      return None

  def want(self, wanted: Wanted) -> None:
    os.makedirs(self.root, exist_ok=True)
    write_whole(self._path("wanted.json"), json.dumps(asdict(wanted)))

  def forget(self) -> None:
    """nor is it put in place any more"""
    for name in ("ready", "wanted.json"):
      try:
        os.unlink(self._path(name))
      except FileNotFoundError:
        pass

  @property
  def trash(self) -> str:
    return self.root + ".old"

  def left(self) -> bool:
    """something to go on with, or to delete"""
    return os.path.isdir(self.root) or os.path.isdir(self.trash)

  def discard(self) -> None:
    """out of the way at once, for empty_trash(): the openpilot that was replaced too. Not while something here runs"""
    if os.path.isdir(self.root):
      os.makedirs(self.trash, exist_ok=True)
      os.rename(self.root, os.path.join(self.trash, str(time.time_ns())))

  def empty_trash(self) -> None:
    """some 10000 files"""
    if os.path.isdir(self.trash):
      self._slowly("rm", "-rf", self.trash, cwd="/", stop=lambda: False, errors=os.devnull)

  def downloaded(self, wanted: Wanted, installed: str) -> bool:
    """for the TOP that's installed"""
    if not wanted.full or wanted.base != installed:
      return False
    if self._seen != wanted.full and has(self.repo, wanted.full):
      self._seen = wanted.full
    return self._seen == wanted.full

  def ready(self, wanted: Wanted, installed: str) -> bool:
    try:
      with open(self._path("ready")) as f:
        return bool(wanted.full) and f.read().split() == [installed, wanted.full]
    except OSError:
      return False

  # *** getting it ***

  def _space(self, more: int = 0) -> None:
    if shutil.disk_usage(self.root).free < MIN_FREE + more:
      raise NoSpace("not enough space")

  @staticmethod
  def _git(*args: str, cwd: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60).stdout

  def _remote_git(self, *args: str, cwd: str, stop: Callable[[], bool]) -> str:
    return self._slowly("git", *args, cwd=cwd, stop=stop)

  def _slowly(self, *command: str, cwd: str, stop: Callable[[], bool], errors: str = "") -> str:
    """after everything else that runs, and ended with [stop], what it started (git-remote-https, index-pack) too"""
    slow = [["nice", "-n", "19"], ["ionice", "-c", "3"], ["taskset", "-c", SLOW_CORES]] if os.path.isfile("/AGNOS") else []
    cmd = [part for tool in slow if shutil.which(tool[0]) for part in tool]
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=10", "LC_ALL": "C",
           "GIT_HTTP_LOW_SPEED_LIMIT": "1", "GIT_HTTP_LOW_SPEED_TIME": str(STALL_S)}
    errors = errors or self._path("errors.txt")
    self.percent = None
    try:
      with open(errors, "wb") as err:
        process = subprocess.Popen([*cmd, *command], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err, start_new_session=True)
        try:
          while True:
            try:
              out, _ = process.communicate(timeout=STEP_S)
              break
            except subprocess.TimeoutExpired:
              if stop():
                raise Stopped from None
              self.percent = self._percent(errors) or self.percent
        finally:
          if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
      if process.returncode != 0:
        with open(errors, "rb") as err:
          raise subprocess.CalledProcessError(process.returncode, command[0], stderr=err.read()[-500:].decode("utf-8", "replace"))
      return out.decode("utf-8", "replace")
    finally:
      self.percent = None

  @staticmethod
  def _percent(errors: str) -> int | None:
    with open(errors, "rb") as f:
      f.seek(max(0, os.path.getsize(errors) - 500))
      found = PROGRESS_RE.findall(f.read())
    return int(found[-1]) if found else None

  def _own(self, what: str, *args: str, stop: Callable[[], bool]) -> str:
    """main(), in a process of its own"""
    try:
      return self._slowly(sys.executable, "-m", "openpilot.top.system.update_ahead", what, *args, cwd=self.basedir, stop=stop)
    except subprocess.CalledProcessError as e:
      if e.returncode == REFUSED:
        raise Refused(e.stderr.strip().split("\n")[-1]) from None
      raise

  def download(self, wanted: Wanted, installed: str, stop: Callable[[], bool]) -> Wanted:
    """[wanted] with all that's known of it once it's here. Raises Stopped, Gone, and what git and the disk raise"""
    os.makedirs(self.root, exist_ok=True)
    ref = f"refs/heads/{wanted.branch}"
    head = self._remote_git("ls-remote", "origin", ref, cwd=self.basedir, stop=stop).split()
    if not head or not head[0].startswith(wanted.commit):
      raise Gone
    self._space()

    self._seen = ""
    shutil.rmtree(self.repo, ignore_errors=True)
    self._git("init", "-q", "--bare", self.repo, cwd=self.root)
    with open(os.path.join(self.repo, "objects", "info", "alternates"), "w") as f:
      f.write(git_path(self.basedir, "objects") + "\n")
    if os.path.isfile(shallow := git_path(self.basedir, "shallow")):  # else git misses the parents of what's installed
      shutil.copy(shallow, os.path.join(self.repo, "shallow"))
    origin = self._git("remote", "get-url", "origin", cwd=self.basedir).strip()
    # a pack in any case, by one thread, and big files not read into the memory
    self._remote_git("-c", "fetch.unpackLimit=1", "-c", "pack.threads=1", "-c", "core.bigFileThreshold=8m", "-c", "gc.auto=0",
                     "fetch", "--progress", "--no-tags", "--depth=1", origin, f"+{ref}:{ref}", cwd=self.repo, stop=stop)
    commit, date, message = self._git("show", "-s", "--format=%H%n%ct%n%B", ref, cwd=self.repo).split("\n", 2)
    if commit != head[0]:  # pushed again in between
      raise Gone
    m = AGNOS_RE.search(self._git("show", f"{commit}:launch_env.sh", cwd=self.repo))
    os.makedirs(self.images, exist_ok=True)
    for name in MANIFESTS:
      with open(os.path.join(self.images, name), "w") as f:
        f.write(self._git("show", f"{commit}:{MANIFEST_DIR}/{name}", cwd=self.repo))
    return replace(wanted, full=commit, message=message.strip(), date=int(date), agnos=m["version"] if m else "", base=installed, images=None,
                   flashed=False)

  # *** its AGNOS ***

  def plan_images(self, wanted: Wanted, stop: Callable[[], bool]) -> Wanted:
    """which of them the device doesn't have in its other slot already, and how big they are"""
    return replace(wanted, images=json.loads(self._own("--plan", self.images, stop=stop)))

  def missing(self, wanted: Wanted) -> list[dict]:
    return [i for i in wanted.images or [] if not is_whole(os.path.join(self.images, os.path.basename(i["url"])), i["size"])]

  def missing_bytes(self, wanted: Wanted) -> int:
    def here(image: dict) -> int:
      try:
        return os.path.getsize(os.path.join(self.images, os.path.basename(image["url"])) + ".part")
      except OSError:
        return 0
    return sum(max(i["size"] - here(i), 0) for i in self.missing(wanted))

  def get_images(self, wanted: Wanted, stop: Callable[[], bool]) -> None:
    """goes on where the last one stopped"""
    self._space(self.missing_bytes(wanted))
    self._own("--get", self.images, json.dumps(wanted.images), stop=stop)

  def flash_images(self, stop: Callable[[], bool]) -> None:
    """to the slot that isn't in use. One that isn't what the manifest says is deleted, to be downloaded again"""
    self._own("--flash", self.images, stop=stop)

  # *** what's put in place ***

  def prepare(self, wanted: Wanted, stop: Callable[[], bool]) -> None:
    """it's on the disk then, for mark_ready()"""
    self._space()
    self._own("--prepare", self.basedir, self.root, wanted.branch, wanted.full, stop=stop)
    os.sync()

  def mark_ready(self, wanted: Wanted) -> None:
    write_whole(self._path("ready"), f"{wanted.base}\n{wanted.full}\n")


def write_whole(path: str, content: str) -> None:
  """all of it or what was there before, whenever the power goes"""
  with open(path + ".tmp", "w") as f:
    f.write(content)
    f.flush()
    os.fsync(f.fileno())
  os.replace(path + ".tmp", path)
  directory = os.open(os.path.dirname(path), os.O_RDONLY)
  try:
    os.fsync(directory)
  finally:
    os.close(directory)


def git_path(repo: str, name: str) -> str:
  out = subprocess.run(["git", "rev-parse", "--git-path", name], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
  return os.path.abspath(os.path.join(repo, out))


def has(repo: str, commit: str) -> bool:
  try:
    return subprocess.run(["git", "cat-file", "-e", f"{commit}^{{tree}}"], cwd=repo, capture_output=True, stdin=subprocess.DEVNULL).returncode == 0
  except OSError:
    return False  # no repository


def is_whole(path: str, size: int) -> bool:
  return os.path.isfile(path) and os.path.getsize(path) == size


# *** the processes: the one with the live view and the API neither hashes partitions nor writes hundreds of MB ***

def driving() -> bool:
  from openpilot.common.params import Params
  return not Params().get_bool("IsOffroad")


class Pace:
  """told of all that's written: it doesn't pile up in the memory, and while driving the disk is left to the others most of the time"""
  def __init__(self, total: int):
    self.total, self.done, self.said = max(total, 1), 0, -1
    self.step, self.step_t = 0, time.monotonic()

  def __call__(self, f: IO[bytes] | None, size: int) -> None:
    self.done += size
    self.step += size
    if (percent := min(self.done * 100 // self.total, 100)) != self.said:
      self.said = percent
      print(f"Receiving objects: {percent}%", file=sys.stderr, flush=True)
    if self.step < PACE_STEP:
      return
    if f is not None:
      f.flush()
      os.fdatasync(f.fileno())
      os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    if driving():
      time.sleep(max(self.step / PACE_RATE - (time.monotonic() - self.step_t), 0.))
    self.step, self.step_t = 0, time.monotonic()


def load_manifest(directory: str) -> list[dict]:
  """raises what agnos.py does for an AGNOS that isn't for this device"""
  from openpilot.common.hardware.comma import agnos
  try:
    return agnos.load_manifest(os.path.join(directory, MANIFESTS[0]))
  except Exception as e:
    raise Refused(f"{type(e).__name__}: {e}") from e


def not_flashed(partitions: list[dict], slot: int) -> list[dict]:
  from openpilot.common.hardware.comma import agnos

  def there(partition: dict) -> bool:
    try:
      return agnos.verify_partition(slot, partition)
    except OSError:
      return False
  return [p for p in partitions if not there(p)]


def plan_images(directory: str) -> list[dict]:
  import requests

  from openpilot.common.hardware.comma import agnos

  images = []
  for partition in not_flashed(load_manifest(directory), agnos.get_target_slot_number()):
    r = requests.head(partition["url"], allow_redirects=True, headers={"Accept-Encoding": "identity"}, timeout=STALL_S)
    r.raise_for_status()
    images.append({"url": partition["url"], "size": int(r.headers["Content-Length"])})
  return images


def get_images(directory: str, images: list[dict]) -> None:
  import requests

  total, done, said = sum(i["size"] for i in images) or 1, 0, -1
  for image in images:
    url, size = image["url"], image["size"]
    path = os.path.join(directory, os.path.basename(url))
    part = path + ".part"
    if not is_whole(path, size):
      have = os.path.getsize(part) if os.path.isfile(part) else 0
      if have > size:
        have = 0
      if have < size:
        headers = {"Accept-Encoding": "identity", **({"Range": f"bytes={have}-"} if have else {})}
        with requests.get(url, stream=True, headers=headers, timeout=STALL_S) as r:
          r.raise_for_status()
          if have and r.status_code != 206:  # all of it again
            have = 0
          with open(part, "ab" if have else "wb") as f:
            for chunk in r.iter_content(CHUNK):
              f.write(chunk)
              have += len(chunk)
              if (percent := (done + have) * 100 // total) != said:
                said = percent
                print(f"Receiving objects: {percent}%", file=sys.stderr, flush=True)
            f.flush()
            os.fsync(f.fileno())
      if os.path.getsize(part) != size:  # its content is checked when it's flashed, by the manifest's hash
        os.unlink(part)
        raise OSError(f"{os.path.basename(url)} isn't {size} bytes")
      os.replace(part, path)
    done += size


def flash_images(directory: str) -> None:
  import logging

  from openpilot.common.hardware.comma import agnos

  partitions, slot = load_manifest(directory), agnos.get_target_slot_number()
  todo = not_flashed(partitions, slot)
  if not todo:
    return
  subprocess.run(["abctl", "--set_unbootable", str(slot)], check=False)  # not in use, and not whole from here on (as agnos.py)
  pace = Pace(sum(p["size"] for p in todo))
  for partition in todo:
    image = os.path.join(directory, os.path.basename(partition["url"]))
    if not os.path.isfile(image):
      raise OSError(f"no image of {partition['name']}")
    try:
      agnos.flash_partition(slot, partition, logging.getLogger("agnos"), pace=pace)
    except Exception:
      os.unlink(image)
      raise
  if left := not_flashed(partitions, slot):
    raise OSError(f"{[p['name'] for p in left]} don't verify")


def link_objects(objects: str, to: str) -> None:
  """git never writes into an object or a pack that's there: they may have two names"""
  for name in os.listdir(objects):
    if name != "pack" and not re.fullmatch(r"[0-9a-f]{2}", name):
      continue
    os.makedirs(os.path.join(to, name), exist_ok=True)
    for entry in os.scandir(os.path.join(objects, name)):
      target = os.path.join(to, name, entry.name)
      if entry.is_file() and not entry.name.startswith("tmp_") and not os.path.exists(target):
        os.link(entry.path, target)


def same_file(path: str, sha: str, size: int) -> bool:
  """whether the installed openpilot has it already"""
  try:
    if os.path.islink(path) or os.path.getsize(path) != size:
      return False
    digest = hashlib.sha1(b"blob %d\0" % size)
    with open(path, "rb") as f:
      while data := f.read(COPY_STEP):
        digest.update(data)
  except OSError:
    return False
  return digest.hexdigest() == sha


def copy(source: IO[bytes], f: IO[bytes], size: int, pace: Pace) -> None:
  """piece by piece: the driving models are 80 MB, too much to have in the memory while they drive the car"""
  while size > 0:
    data = source.read(min(size, COPY_STEP))
    if not data:
      raise OSError(f"{f.name}: {size} bytes are missing")
    f.write(data)
    pace(f, len(data))
    size -= len(data)


def prepare(basedir: str, root: str, branch: str, commit: str) -> None:
  """finalized: a repository of its own with [commit] checked out, as updated's would be. Nothing of it is shared with the installed one but
  git's objects, by hard links"""
  def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=new, check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout

  new, repo = os.path.join(root, "finalized"), os.path.join(root, "repo")
  shutil.rmtree(new, ignore_errors=True)
  os.makedirs(new, 0o755)
  git("init", "-q")
  objects = os.path.join(new, ".git", "objects")
  for source in (git_path(basedir, "objects"), os.path.join(repo, "objects")):
    link_objects(source, objects)
  if os.path.isfile(shallow := os.path.join(repo, "shallow")):
    shutil.copy(shallow, os.path.join(new, ".git", "shallow"))
  shutil.copy(git_path(basedir, "config"), os.path.join(new, ".git", "config"))
  # as updated.py's setup_git_options() and fetch_update() have it
  for option, value in (("core.trustctime", "false"), ("core.checkStat", "minimal"), ("protocol.version", "2"), ("gc.auto", "0"),
                        ("gc.autoDetach", "false"), ("remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*"),
                        (f"branch.{branch}.remote", "origin"), (f"branch.{branch}.merge", f"refs/heads/{branch}")):
    git("config", "--replace-all", option, value)
  for ref in (f"refs/heads/{branch}", f"refs/remotes/origin/{branch}"):
    git("update-ref", ref, commit)
  git("symbolic-ref", "HEAD", f"refs/heads/{branch}")
  git("read-tree", "HEAD")
  if git("ls-files", ":(attr:filter=lfs)"):  # TOP's releases have none (build_release.sh), and it takes the internet
    raise Refused("it has LFS files")

  files = []
  for entry in git("ls-tree", "-r", "-l", "-z", "HEAD").split("\0"):
    if entry:
      (mode, kind, sha, size), path = entry.split("\t", 1)[0].split(), entry.split("\t", 1)[1]
      if kind != "blob" or mode not in ("100644", "100755", "120000"):
        raise Refused(f"{path} is a {kind} {mode}")
      files.append((mode, sha, int(size), path))
  pace = Pace(sum(size for _, _, size, _ in files))
  cat = subprocess.Popen(["git", "cat-file", "--batch"], cwd=new, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
  assert cat.stdin is not None and cat.stdout is not None
  for mode, sha, size, path in files:
    installed, target = os.path.join(basedir, path), os.path.join(new, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    same = mode != "120000" and same_file(installed, sha, size)
    if not same:
      cat.stdin.write(f"{sha}\n".encode())
      cat.stdin.flush()
      if cat.stdout.readline().split()[1:] != [b"blob", str(size).encode()]:
        raise OSError(f"{path} isn't there")
    if mode == "120000":
      os.symlink(os.fsdecode(cat.stdout.read(size)), target)
    else:
      with open(target, "wb") as f:
        os.fchmod(f.fileno(), 0o755 if mode == "100755" else 0o644)
        if same:
          with open(installed, "rb") as source:
            copy(source, f, size, pace)
        else:
          copy(cat.stdout, f, size, pace)
    if not same:
      cat.stdout.read(1)
  cat.stdin.close()
  if cat.wait() != 0:
    raise OSError("git cat-file")

  # each of them read once more, by git: it's what openpilot will find
  git("update-index", "-q", "--refresh")
  if changed := git("status", "--porcelain", "--untracked-files=all"):
    raise OSError(f"not as in {commit[:7]}: {changed[:200]}")
  git("fsck", "--connectivity-only")


def main(argv: list[str]) -> int:
  what, directory, *rest = argv
  # one of them at a time: with webrtcd gone (it crashed, or opview was turned off and on) the last one goes on without it
  lock = open(os.path.join(rest[0] if what == "--prepare" else os.path.dirname(directory), "lock"), "w")
  fcntl.flock(lock, fcntl.LOCK_EX)
  try:
    match what:
      case "--plan":
        print(json.dumps(plan_images(directory)))
      case "--get":
        get_images(directory, json.loads(rest[0]))
      case "--flash":
        flash_images(directory)
      case "--prepare":
        prepare(directory, *rest)
      case _:
        raise ValueError(what)
  except Refused as e:
    print(e, file=sys.stderr)
    return REFUSED
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
