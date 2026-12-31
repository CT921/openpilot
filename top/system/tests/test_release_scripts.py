"""TOP: tools/release/build_release.sh, remote_release.sh and device_release.sh, the parts that run without a comma device"""
import fcntl
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

from openpilot.common.basedir import BASEDIR
from openpilot.top.system.opview_api import update

RELEASE = os.path.join(BASEDIR, "tools", "release")
# build_release.sh leaves tools/release/ out of release branches: these tests are for the main branches
RELEASE_TOOLS = os.path.isfile(os.path.join(RELEASE, "build_release.sh"))
NO_RELEASE_TOOLS = "tools/release/ isn't in release branches"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}



def load(name: str) -> types.ModuleType:
  if not RELEASE_TOOLS:
    return types.ModuleType(name)
  spec = importlib.util.spec_from_file_location(name, os.path.join(RELEASE, f"{name}.py"))
  assert spec is not None and spec.loader is not None
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return module


release_names = load("release_names")
check_release = load("check_release")
make_installer = load("make_installer")

# a comma device for remote_release.sh: ssh and scp run here, with /data/ in FAKE_DEVICE
FAKE_SSH = """#!/usr/bin/env python3
import os, subprocess, sys
args = sys.argv[1:]
while args and args[0].startswith("-"):
  if args.pop(0) in ("-o", "-p", "-i", "-l", "-F", "-J") and args:
    args.pop(0)
args.pop(0)  # the device
dev = os.environ["FAKE_DEVICE"]
cmd = " ".join(args)
with open(dev + "/ssh.log", "a") as log:
  log.write(cmd + "\\n")
local = cmd.replace("/data/", dev + "/data/")
if cmd.endswith("bash -s"):  # a script on stdin: its /data/ too
  script = sys.stdin.read().replace("/data/", dev + "/data/")
  sys.exit(subprocess.run(["bash", "-c", local], input=script, text=True).returncode)
sys.exit(subprocess.call(["bash", "-c", local]))
"""
# ldd on the device, for the generic installer: FAKE_LDD_MISSING has a library missing
FAKE_LDD = """#!/bin/sh
if [ -n "$FAKE_LDD_MISSING" ]; then
  echo "\\tlibzmq.so.5 => not found"
else
  echo "\\tlinux-vdso.so.1"
fi
"""
FAKE_SCP = """#!/usr/bin/env python3
import os, shutil, sys
src, dst = [a for a in sys.argv[1:] if not a.startswith("-")]
src = src.split(":", 1)[1].replace("/data/", os.environ["FAKE_DEVICE"] + "/data/")
if not os.path.isfile(src) or os.environ.get("FAKE_SCP_FAILS"):
  sys.exit(1)
shutil.copy(src, dst)
"""


def read(path: str) -> str:
  with open(path) as f:
    return f.read()


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestBuildRelease(unittest.TestCase):
  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    self.source = os.path.join(self.tmp, "source")
    os.makedirs(os.path.join(self.source, "tools", "release"))
    for script in ("build_release.sh", "identity.sh", "root_version.sh"):
      shutil.copy(os.path.join(RELEASE, script), os.path.join(self.source, "tools", "release"))
    self.env = {**os.environ, **GIT_ENV}
    subprocess.run(["git", "init", "-q", self.source], env=self.env, check=True)

  def build(self, build_dir: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", os.path.join(self.source, "tools", "release", "build_release.sh")],
                          env={**self.env, "BUILD_DIR": build_dir}, capture_output=True, text=True)

  def test_build_dir_isnt_the_source(self):
    # TOP (B-93): run from /data/openpilot itself, it emptied the source, the script and the installed openpilot
    outside = os.path.join(self.tmp, "build")
    for build_dir in (self.source, os.path.join(self.source, "."), os.path.join(self.source, "build"), self.tmp, "/"):
      proc = self.build(build_dir)
      self.assertEqual(proc.returncode, 1, build_dir)
      self.assertIn("holds the source", proc.stdout, build_dir)
      self.assertTrue(os.path.isfile(os.path.join(self.source, "tools", "release", "build_release.sh")), build_dir)
    # one apart goes on (to the comma device check, off one)
    if not os.path.exists("/AGNOS"):
      proc = self.build(outside)
      self.assertNotIn("holds the source", proc.stdout)
      self.assertIn("must run on a comma device", proc.stdout)

  def test_no_big_model(self):
    # TOP: refused before anything (BUILD_DIR untouched): the big model's LFS file isn't in a TOP release
    outside = os.path.join(self.tmp, "build")
    proc = subprocess.run(["bash", os.path.join(self.source, "tools", "release", "build_release.sh")],
                          env={**self.env, "BUILD_DIR": outside, "INCLUDE_BIG_MODEL": "1"}, capture_output=True, text=True)
    self.assertEqual(proc.returncode, 1)
    self.assertIn("INCLUDE_BIG_MODEL", proc.stdout)
    self.assertFalse(os.path.exists(outside))
    if not os.path.exists("/AGNOS"):  # set but empty is unset, as release_files.py reads it
      proc = subprocess.run(["bash", os.path.join(self.source, "tools", "release", "build_release.sh")],
                            env={**self.env, "BUILD_DIR": outside, "INCLUDE_BIG_MODEL": ""}, capture_output=True, text=True)
      self.assertIn("must run on a comma device", proc.stdout)

  def test_a_link_to_the_source(self):
    link = os.path.join(self.tmp, "link")
    os.symlink(self.source, link)
    proc = self.build(link)
    self.assertEqual(proc.returncode, 1)
    self.assertIn("holds the source", proc.stdout)


  def test_root_version_failure_stops_the_build(self):
    # TOP (B-87): its call sat in echo's argument, where set -e doesn't see a failure: the release went out with the
    # root version.h the source had. The step as it is in the script, run with a root_version.sh that fails
    script = read(os.path.join(RELEASE, "build_release.sh"))
    step = re.search(r"\n(# a plain version in the root common/version\.h.*?)\n# make sure LFS objects", script, re.S)
    assert step is not None
    stub = os.path.join(self.tmp, "stub")
    os.makedirs(stub)
    with open(os.path.join(stub, "root_version.sh"), "w") as f:
      f.write("#!/bin/sh\necho 'no x.y.z' >&2\nexit 1\n")
    os.chmod(os.path.join(stub, "root_version.sh"), 0o755)
    proc = subprocess.run(["bash", "-c", "set -e\n" + step.group(1) + "\necho after"], capture_output=True, text=True,
                          env={**os.environ, "DIR": stub, "BUILD_DIR": self.tmp})
    self.assertNotEqual(proc.returncode, 0)
    self.assertNotIn("after", proc.stdout)


  def topview(self) -> None:
    """top/TOPVIEW in the source"""
    os.makedirs(os.path.join(self.tmp, "top"))
    with open(os.path.join(self.tmp, "top", "TOPVIEW"), "w") as f:
      f.write("topview 0.9.8:\nhttps://github.com/CT921/opview\n")

  def test_install_url(self):
    # bit.ly/top1000 was taken: a release's link is bit.ly/ct921_ and its branch in lower case. The naming step as it
    # is in the script, on a version.h of each kind
    script = read(os.path.join(RELEASE, "build_release.sh"))
    step = re.search(r"\n(VERSION=\$\(cat .*?)\necho \"\[-\] \$RELEASE_BRANCH", script, re.S)
    assert step is not None
    version_h = os.path.join(self.tmp, "openpilot", "common", "version.h")
    os.makedirs(os.path.dirname(version_h))
    self.topview()
    env = {k: v for k, v in os.environ.items() if k not in ("RELEASE_BRANCH", "INSTALL_URL")}
    for version, extra, branch, url in (
        ("1.0.0.0 DEV. - 2026.12.17 (Scarab Model)", {}, "TOP1000", "https://bit.ly/ct921_top1000"),
        ("1.0.0.1 DEV. - 2026.12.24 (Scarab Model)", {}, "TOP1001", "https://bit.ly/ct921_top1001"),
        ("1.0.0.2 DEV. - 2026.12.30 (Scarab Model)", {}, "TOP1002", "https://bit.ly/ct921_top1002"),
        ("0.11.0.0 DEV._C3 - 2026.11.26 (CH Model)", {}, "TOP01100-C3", "https://bit.ly/ct921_top01100-c3"),
        ("1.0.0.0 DEV. - 2026.12.17 (Scarab Model)", {"INSTALL_URL": "https://example.com/top"}, "TOP1000", "https://example.com/top"),
    ):
      with open(version_h, "w") as f:
        f.write(f'#define COMMA_VERSION "{version}"\n')
      proc = subprocess.run(["bash", "-c", step.group(1) + '\necho "$RELEASE_BRANCH $INSTALL_URL"'], capture_output=True,
                            text=True, env={**env, "SOURCE_DIR": self.tmp, **extra})
      self.assertEqual(proc.stdout.split(), [branch, url], proc.stderr)

  def test_commit_message(self):
    # as git has it: the version, the model, the install link and the topview it goes with, a paragraph each
    script = read(os.path.join(RELEASE, "build_release.sh"))
    step = re.search(r"\n(VERSION=\$\(cat .*?)\necho \"\[-\] \$RELEASE_BRANCH", script, re.S)
    assert step is not None
    version_h = os.path.join(self.tmp, "openpilot", "common", "version.h")
    os.makedirs(os.path.dirname(version_h))
    self.topview()
    with open(version_h, "w") as f:
      f.write('#define COMMA_VERSION "1.0.0.1 DEV. - 2026.12.24 (Scarab Model)"\n')
    env = {k: v for k, v in os.environ.items() if k not in ("RELEASE_BRANCH", "INSTALL_URL")}
    code = "set -e\n" + step.group(1) + '\ngit init -q . && git commit -q --allow-empty "${COMMIT_MESSAGE[@]}" && git log -1 --format=%B'
    proc = subprocess.run(["bash", "-c", code], capture_output=True, text=True, cwd=self.tmp, env={**env, **GIT_ENV, "SOURCE_DIR": self.tmp})
    self.assertEqual(proc.returncode, 0, proc.stderr)
    message = "Update to T.O.P v1.0.0.1 DEV. - 2026.12.24\n\nScarab Model\n\nInstall URL:\nhttps://bit.ly/ct921_top1001\n\n" + \
              "topview 0.9.8:\nhttps://github.com/CT921/opview"
    self.assertEqual(proc.stdout.strip(), message)
    # and the phone app finds in it what it looks for (top/system/opview_api/update.py)
    self.assertEqual(update.commit_of("TOP1001", "a", 5, proc.stdout).version, "1.0.0.1 DEV. - 2026.12.24")
    self.assertTrue(update.commit_of("TOP1001", "a", 5, proc.stdout).release)

  def test_what_its_built_from(self):
    # the step as it is in the script: the source's branch and commit, and what was changed in it without a commit
    script = read(os.path.join(RELEASE, "build_release.sh"))
    step = re.search(r"\n(# TOP: what it's built from.*?)\n# in the directory", script, re.S)
    assert step is not None
    self.assertLess(step.end(), script.index("git add -f ."))
    build = os.path.join(self.tmp, "build")
    os.makedirs(os.path.join(build, "top"))

    def git(*args: str) -> str:
      return subprocess.run(["git", *args], cwd=self.source, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def write(name: str, text: str) -> None:
      with open(os.path.join(self.source, name), "w") as f:
        f.write(text)
    write(".gitattributes", "*.onnx filter=lfs diff=lfs merge=lfs -text\n")
    for name in ("a.py", "b c.py", "model.onnx"):
      write(name, "pointer\n")
    git("checkout", "-q", "-b", "main-1.0.0.1")
    git("-c", "filter.lfs.clean=cat", "add", ".")
    git("commit", "-q", "-m", "x")
    commit = git("rev-parse", "HEAD")
    write("model.onnx", "the model\n")  # as git lfs pull leaves it, without git-lfs' filter
    write("untracked.py", "x\n")
    for key, value in (("process", "git-lfs filter-process"), ("clean", "git-lfs clean -- %f"), ("required", "true")):
      git("config", f"filter.lfs.{key}", value)  # as AGNOS has it, without git-lfs
    for changed in ((), ("a.py", "b c.py")):
      for name in changed:
        write(name, "work\n")
      proc = subprocess.run(["bash", "-c", "set -e\n" + step.group(1) + "\necho on"], capture_output=True, text=True, cwd=self.source,
                            env={**self.env, "BUILD_DIR": build})
      self.assertEqual(proc.returncode, 0, proc.stderr)
      self.assertEqual("aren't committed" in proc.stdout, bool(changed))
      self.assertTrue(proc.stdout.endswith("on\n"))
      self.assertEqual(read(os.path.join(build, "top", "SOURCE")).splitlines(), [f"main-1.0.0.1 {commit}", *(["changed since:", *changed] if changed else [])])

  def test_release_branch_name_checked_before_anything(self):
    # TOP (B-90): a prebuilt force-pushed to gh-pages, models or main-... had nothing in the way
    script = read(os.path.join(RELEASE, "build_release.sh"))
    check = script.index('python3 "$DIR/release_names.py" "$RELEASE_BRANCH"')
    self.assertLess(check, script.index('rm -rf "$BUILD_DIR"'))
    self.assertGreater(check, script.index('RELEASE_BRANCH="${RELEASE_BRANCH:-'))

  def test_generic_installer_that_cant_start_isnt_kept(self):
    # TOP (B-91): the step as it is in the script, with scons making the installer and ldd finding a library missing
    script = read(os.path.join(RELEASE, "build_release.sh"))
    step = re.search(r"\n(INSTALLER_DIR=/data/top_installer\n.*?)\nrm -rf openpilot/selfdrive/ui/installer/installers", script, re.S)
    assert step is not None
    stubs = os.path.join(self.tmp, "stubs")
    os.makedirs(stubs)
    for name, body in (("scons", 'mkdir -p "$(dirname "$2")"; echo installer > "$2"'),
                       ("ldd", 'if [ -n "$MISSING" ]; then echo "libzmq.so.5 => not found"; else echo "libc.so.6"; fi')):
      with open(os.path.join(stubs, name), "w") as f:
        f.write(f"#!/bin/sh\n{body}\n")
      os.chmod(os.path.join(stubs, name), 0o755)
    installer_dir = os.path.join(self.tmp, "top_installer")
    code = step.group(1).replace("/data/top_installer", installer_dir) + '\necho "note: $INSTALLER_NOTE"'
    for missing, kept in (("", True), ("1", False)):
      proc = subprocess.run(["bash", "-c", "set -e\n" + code], capture_output=True, text=True, cwd=self.tmp,
                            env={**os.environ, "PATH": stubs + os.pathsep + os.environ["PATH"], "MISSING": missing})
      self.assertEqual(proc.returncode, 0, proc.stderr)
      self.assertEqual(os.path.isfile(os.path.join(installer_dir, "installer_openpilot")), kept, proc.stdout)
      self.assertEqual("not kept" in proc.stdout, not kept, proc.stdout)

  def test_build_stamp_last(self):
    # TOP (B-90): the stamp remote_release.sh push goes by: gone at the start, written once every check passed
    script = read(os.path.join(RELEASE, "build_release.sh"))
    written = script.index('echo "$RELEASE_BRANCH $BUILT_COMMIT" > "$BUILD_STAMP"')
    self.assertLess(script.index('rm -f "$BUILD_STAMP"'), script.index('rm -rf "$BUILD_DIR"'))
    for check in ("LFS_POINTERS", "submodules found", "BIG_FILES", "test_onroad.py", 'git commit --amend'):
      self.assertLess(script.index(check), written, check)
    self.assertGreater(script.index('if [ -n "$PUSH" ]'), written)


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestReleaseNames(unittest.TestCase):
  def test_release_branches(self):
    for name in ("TOP01130", "TOP01130-C3", "TOP99999", "c4-test", "TOP0.11_x", "a" * release_names.MAX_BYTES):
      self.assertIsNone(release_names.release_problem(name), name)

  def test_refused(self):
    # TOP (B-90, B-94): what the scripts each refused, or not, in one list
    for name in ("gh-pages", ".nojekyll", "installer_openpilot", "models", "tw-limits", "main", "main-0.11.3-dev", "main-1.0.0.1", "release3",
                 "release3-staging", "release-tici", "nightly", "nightly-dev", "master", "feature/x", "-x", "", "a..b",
                 "x.lock", "x.", "TOP 1", "TOP'x", "TOP;x", "a" * (release_names.MAX_BYTES + 1)):
      self.assertIsNotNone(release_names.release_problem(name), name)

  def test_development_branches_can_have_an_installer(self):
    self.assertIsNone(release_names.installer_problem("main-0.11.3-dev"))
    self.assertIsNotNone(release_names.installer_problem("gh-pages"))

  def test_same_room_as_the_installer(self):
    self.assertEqual(release_names.MAX_BYTES, len(make_installer.placeholder(make_installer.GENERIC_BRANCH)) - 1)

  def test_cli(self):
    script = os.path.join(RELEASE, "release_names.py")
    self.assertEqual(subprocess.run([sys.executable, script, "TOP01130"], capture_output=True).returncode, 0)
    proc = subprocess.run([sys.executable, script, "TOP01130", "gh-pages"], capture_output=True, text=True)
    self.assertEqual(proc.returncode, 1)
    self.assertIn("'gh-pages'", proc.stderr)
    self.assertEqual(subprocess.run([sys.executable, script, "--installer", "main-0.11.3-dev"]).returncode, 0)


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestRemotePush(unittest.TestCase):
  """TOP (B-90): remote_release.sh push, with a stand-in device (ssh and scp run here) and GitHub repos that are local"""
  BRANCH = "TOP01130"

  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    self.github = os.path.join(self.tmp, "github.git")  # PUSH_REMOTE
    config = os.path.join(self.tmp, "gitconfig")
    with open(config, "w") as f:
      f.write(f'[url "{self.github}"]\n\tinsteadOf = https://github.com/test-owner/openpilot.git\n')
    self.device = os.path.join(self.tmp, "device")
    self.home = os.path.join(self.tmp, "home")
    bin_dir = os.path.join(self.tmp, "bin")
    os.makedirs(bin_dir)
    for name, text in (("ssh", FAKE_SSH), ("scp", FAKE_SCP), ("ldd", FAKE_LDD)):
      with open(os.path.join(bin_dir, name), "w") as f:
        f.write(text)
      os.chmod(os.path.join(bin_dir, name), 0o755)
    self.env = {**os.environ, **GIT_ENV, "GIT_CONFIG_GLOBAL": config, "PATH": bin_dir + os.pathsep + os.environ["PATH"],
                "GIT_SSH_COMMAND": os.path.join(bin_dir, "ssh"), "FAKE_DEVICE": self.device, "DEVICE": "comma@device",
                "SRC_BRANCH": "main-0.11.3-dev", "PUSH_REMOTE": "https://github.com/test-owner/openpilot.git"}
    self.env.pop("RELEASE_BRANCH", None)
    self.git("init", "-q", "--bare", self.github)

    # this checkout: the release tools and the version remote_release.sh reads
    os.makedirs(os.path.join(self.home, "tools", "release"))
    for script in os.listdir(RELEASE):
      if script.endswith((".sh", ".py")):
        shutil.copy(os.path.join(RELEASE, script), os.path.join(self.home, "tools", "release"))
    os.makedirs(os.path.join(self.home, "openpilot", "common"))
    with open(os.path.join(self.home, "openpilot", "common", "version.h"), "w") as f:
      f.write('#define COMMA_VERSION "0.11.3.0 DEV. - 2026.12.15 (CH3 Model)"\n')
    self.git("init", "-q", self.home)

    # the device: a finished build of BRANCH, its stamp and the generic installer
    self.built = self.device_build(self.BRANCH)
    os.makedirs(os.path.join(self.device, "data", "top_installer"))
    with open(os.path.join(self.device, "data", "top_installer", "installer_openpilot"), "wb") as f:
      f.write(b"\x7fELF\2\1\1" + bytes(9) + b"\3\0\xb7\0" + make_installer.placeholder(make_installer.GENERIC_REPO) + b"\0" +
              make_installer.placeholder(make_installer.GENERIC_BRANCH) + b"\0")  # an aarch64 PIE's header

  def git(self, *args: str, cwd: str | None = None) -> str:
    return subprocess.check_output(["git", *args], env=self.env, text=True, cwd=cwd).strip()

  def device_build(self, branch: str, prebuilt: bool = True, title: str = "Update to T.O.P v0.11.3.0 DEV. - 2026.12.15",
                   stamp: bool = True) -> str:
    repo = os.path.join(self.device, "data", "openpilot")
    if not os.path.isdir(repo):
      os.makedirs(repo)
      self.git("init", "-q", repo)
    exists = subprocess.run(["git", "-C", repo, "rev-parse", "-q", "--verify", f"refs/heads/{branch}"], env=self.env,
                            capture_output=True).returncode == 0
    self.git("-C", repo, "checkout", "-q", *((branch,) if exists else ("--orphan", branch)))
    self.git("-C", repo, "rm", "-rqf", "--ignore-unmatch", ".")
    with open(os.path.join(repo, "README"), "w") as f:
      f.write(branch + title)
    if prebuilt:
      open(os.path.join(repo, "prebuilt"), "w").close()
    self.git("-C", repo, "add", "-A")
    self.git("-C", repo, "commit", "-q", "--allow-empty", "-m", title, "-m", "CH3 Model")
    commit = self.git("-C", repo, "rev-parse", "HEAD")
    if stamp:
      with open(os.path.join(self.device, "data", "top_release_build"), "w") as f:
        f.write(f"{branch} {commit}\n")
    return commit

  def push(self, **env: str) -> subprocess.CompletedProcess:
    script = os.path.join(self.home, "tools", "release", "remote_release.sh")
    return subprocess.run(["bash", script, "push"], env={**self.env, **env}, capture_output=True, text=True, cwd=self.home)

  def pushed(self) -> dict[str, str]:
    out = self.git("--git-dir", self.github, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads/")
    return dict(line.split() for line in out.splitlines())

  def test_the_build_goes_out(self):
    proc = self.push()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.pushed()[self.BRANCH], self.built)

  def test_not_once_the_device_moved_on(self):
    # switched to another branch, or updated by updated, since the build: its HEAD isn't what was checked
    self.device_build(self.BRANCH, stamp=False)
    proc = self.push()
    self.assertEqual(proc.returncode, 1)
    self.assertIn("not the build", proc.stderr)
    self.assertEqual(self.pushed(), {})

  def test_not_without_a_finished_build(self):
    os.remove(os.path.join(self.device, "data", "top_release_build"))  # a build that failed, or none yet
    proc = self.push()
    self.assertEqual(proc.returncode, 1)
    self.assertIn("no finished build", proc.stderr)
    self.assertEqual(self.pushed(), {})

  def test_not_under_another_name(self):
    proc = self.push(RELEASE_BRANCH="TOP01120")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("not TOP01120", proc.stderr)
    self.assertEqual(self.pushed(), {})

  def test_not_to_a_reserved_name(self):
    for branch in ("main-0.11.3-dev", "gh-pages", "models", "tw-limits", "master"):
      with self.subTest(branch):
        self.device_build(branch)
        proc = self.push()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not a release branch name", proc.stderr)
        self.assertEqual(self.pushed(), {})

  def test_not_what_isnt_a_prebuilt(self):
    for name, build in (("no prebuilt file", lambda: self.device_build(self.BRANCH, prebuilt=False)),
                        ("another title", lambda: self.device_build(self.BRANCH, title="WIP"))):
      with self.subTest(name):
        build()
        proc = self.push()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("check_release:", proc.stderr)
        self.assertEqual(self.pushed(), {})

  def test_not_another_versions_build(self):
    self.device_build("TOP01120")  # RELEASE_BRANCH=TOP01120 with 0.11.3.0's source
    proc = self.push()
    self.assertEqual(proc.returncode, 1)
    self.assertIn("its version is v0.11.3.0, whose branch is TOP01130", proc.stderr)
    self.assertEqual(self.pushed(), {})

  def test_not_over_what_came_meanwhile(self):
    # pushed there between the check and the push: it was overwritten
    git, meanwhile = shutil.which("git"), os.path.join(self.tmp, "bin", "git")
    theirs = self.git("-C", self.home, "commit-tree", self.git("-C", self.home, "hash-object", "-t", "tree", "-w", "/dev/null"), "-m", "their work")
    with open(meanwhile, "w") as f:
      f.write(f'#!/bin/bash\n[[ " $* " != *" --force-with-lease"* ]] || "{git}" -C "{self.home}" push -q -f "{self.github}" ' +
              f'{theirs}:refs/heads/{self.BRANCH}\nexec "{git}" "$@"\n')
    os.chmod(meanwhile, 0o755)
    for before in (False, True):  # a new branch, and one with a release
      if before:
        self.git("-C", os.path.join(self.device, "data", "openpilot"), "push", "-q", "-f", self.github, f"{self.built}:refs/heads/{self.BRANCH}")
        self.device_build(self.BRANCH, title="Update to T.O.P v0.11.3.0 DEV. - 2026.12.16")
      proc = self.push()
      self.assertNotEqual(proc.returncode, 0)
      self.assertIn("stale info", proc.stderr)
      self.assertEqual(self.pushed(), {self.BRANCH: theirs})
      self.git("--git-dir", self.github, "update-ref", "-d", f"refs/heads/{self.BRANCH}")

  def test_not_over_a_development_branch(self):
    # a branch on PUSH_REMOTE that isn't a prebuilt (someone's work) isn't overwritten, a prebuilt one is
    other = os.path.join(self.tmp, "other")
    self.git("init", "-q", other)
    self.git("-C", other, "commit", "-q", "--allow-empty", "-m", "work in progress")
    self.git("-C", other, "push", "-q", self.github, f"HEAD:refs/heads/{self.BRANCH}")
    work = self.pushed()[self.BRANCH]
    proc = self.push()
    self.assertEqual(proc.returncode, 1)
    self.assertIn("isn't a prebuilt release", proc.stderr)
    self.assertEqual(self.pushed()[self.BRANCH], work)

    self.git("-C", other, "commit", "-q", "--allow-empty", "-m", "Update to T.O.P v0.11.3.0 DEV. - 2026.12.01")
    open(os.path.join(other, "prebuilt"), "w").close()
    self.git("-C", other, "add", "prebuilt")
    self.git("-C", other, "commit", "-q", "-m", "Update to T.O.P v0.11.3.0 DEV. - 2026.12.01")
    self.git("-C", other, "push", "-q", "-f", self.github, f"HEAD:refs/heads/{self.BRANCH}")
    proc = self.push()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.pushed()[self.BRANCH], self.built)

  def pages(self) -> list[str]:
    return self.git("--git-dir", self.github, "ls-tree", "--name-only", "gh-pages").split()

  def test_installer_published_with_the_new_generic(self):
    proc = self.push()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn(self.BRANCH, self.pages())

  def test_generic_that_doesnt_come_over(self):
    # TOP (B-92): scp failed, taken for no generic: the installer was made from gh-pages' older one
    self.publish_old_generic()
    proc = self.push(FAKE_SCP_FAILS="1")
    self.assertEqual(proc.returncode, 0, proc.stderr)  # the branch is out, its installer isn't
    self.assertIn("couldn't copy the device's generic installer", proc.stderr)
    self.assertNotIn(self.BRANCH, self.pages())

  def test_generic_that_cant_start(self):
    # TOP (B-91): a build_release.sh that only noted it: it became every branch's generic installer
    self.publish_old_generic()
    pages = self.pages()
    proc = self.push(FAKE_LDD_MISSING="1")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn("can't start there", proc.stderr)
    self.assertEqual(self.pages(), pages)

  def test_device_without_a_generic(self):
    # a main-0.11.2 build makes none: gh-pages' is used
    self.publish_old_generic()
    os.remove(os.path.join(self.device, "data", "top_installer", "installer_openpilot"))
    proc = self.push()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn(self.BRANCH, self.pages())

  def publish_old_generic(self) -> None:
    old = os.path.join(self.tmp, "old_generic")
    shutil.copy(os.path.join(self.device, "data", "top_installer", "installer_openpilot"), old)
    script = os.path.join(self.home, "tools", "release", "publish_installers.sh")
    subprocess.run(["bash", script, "-g", old, self.env["PUSH_REMOTE"], "TOP01120"], env=self.env, check=True,
                   capture_output=True, cwd=self.home)


# the source branch's build_release.sh, on the stand-in device: what it got, and a release branch in /data/openpilot
STUB_BUILD = """#!/bin/sh
set -e
printf '%s|%s|%s\\n' "$RELEASE_BRANCH" "$INSTALL_URL" "$(cat which_repo)" > ../build_args
rm -rf ../openpilot
git init -q ../openpilot
git -C ../openpilot checkout -q -b "$RELEASE_BRANCH"
git -C ../openpilot commit -q --allow-empty -m "Update to T.O.P v test"
"""


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestRemoteBuild(unittest.TestCase):
  """remote_release.sh build on a stand-in device: the build script it sends runs here, /data in a scratch dir"""
  SRC_BRANCH = "main-0.11.3-dev"

  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    self.device = os.path.join(self.tmp, "device")
    os.makedirs(os.path.join(self.device, "data"))
    self.home = os.path.join(self.tmp, "home")
    bin_dir = os.path.join(self.tmp, "bin")
    os.makedirs(bin_dir)
    for name, text in (("ssh", FAKE_SSH), ("sudo", '#!/bin/sh\nexec "$@"\n'), ("systemctl", "#!/bin/sh\n")):
      with open(os.path.join(bin_dir, name), "w") as f:
        f.write(text)
      os.chmod(os.path.join(bin_dir, name), 0o755)
    config = os.path.join(self.tmp, "gitconfig")
    self.sources = {}
    with open(config, "w") as f:
      for name in ("a", "b"):
        self.sources[name] = os.path.join(self.tmp, f"source-{name}.git")
        f.write(f'[url "{self.sources[name]}"]\n\tinsteadOf = https://github.com/test-owner/source-{name}.git\n')
    self.env = {**os.environ, **GIT_ENV, "GIT_CONFIG_GLOBAL": config, "PATH": bin_dir + os.pathsep + os.environ["PATH"],
                "FAKE_DEVICE": self.device, "DEVICE": "comma@device", "SRC_BRANCH": self.SRC_BRANCH,
                "RELEASE_BRANCH": "TOP01130", "SRC_REPO": "https://github.com/test-owner/source-a.git"}
    os.makedirs(os.path.join(self.home, "tools", "release"))
    for script in os.listdir(RELEASE):
      if script.endswith((".sh", ".py")):
        shutil.copy(os.path.join(RELEASE, script), os.path.join(self.home, "tools", "release"))
    os.makedirs(os.path.join(self.home, "openpilot", "common"))
    with open(os.path.join(self.home, "openpilot", "common", "version.h"), "w") as f:
      f.write('#define COMMA_VERSION "0.11.3.0 DEV. - 2026.12.15 (CH3 Model)"\n')
    for name in ("a", "b"):
      self.make_source(name, self.SRC_BRANCH)

  def git(self, *args: str) -> str:
    return subprocess.check_output(["git", *args], env=self.env, text=True).strip()

  def make_source(self, name: str, branch: str) -> None:
    work = os.path.join(self.tmp, f"work-{name}")
    if not os.path.isdir(work):
      self.git("init", "-q", "--bare", self.sources[name])
      os.makedirs(os.path.join(work, "tools", "release"))
      self.git("init", "-q", work)
      files = {"which_repo": (name + "\n", 0o644), "lfs.py": ("#!/bin/sh\n", 0o755),
               "tools/release/build_release.sh": (STUB_BUILD, 0o755)}
      for path, (text, mode) in files.items():
        with open(os.path.join(work, path), "w") as f:
          f.write(text)
        os.chmod(os.path.join(work, path), mode)
      self.git("-C", work, "add", "-A")
      self.git("-C", work, "commit", "-q", "-m", f"source {name}")
    self.git("-C", work, "push", "-q", self.sources[name], f"HEAD:refs/heads/{branch}")

  def build(self, **env: str) -> subprocess.CompletedProcess:
    script = os.path.join(self.home, "tools", "release", "remote_release.sh")
    return subprocess.run(["bash", script, "build"], env={**self.env, **env}, capture_output=True, text=True, cwd=self.home)

  def build_args(self) -> str:
    return read(os.path.join(self.device, "data", "build_args")).rstrip("\n")

  def test_a_build(self):
    proc = self.build()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.build_args(), "TOP01130||a")
    stamp = read(os.path.join(self.device, "data", "top_release_build")).split()
    self.assertEqual(stamp[0], "TOP01130")  # recorded for push (B-90), whichever build_release.sh built it

  def test_source_branch_by_default(self):
    # this checkout's branch if the source repo has it, else its version's: all four numbers (main-1.0.0.1, it was taken for
    # main-1.0.0), or three (main-0.11.0)
    self.git("init", "-q", self.home)
    version_h = os.path.join(self.home, "openpilot", "common", "version.h")
    for has, version, checkout, branch in ((("main-1.0.0.1", "main-1.0.0"), "1.0.0.1", "main-1.0.0.1", "main-1.0.0.1"),
                                           (("main-1.0.0.1", "main-1.0.0"), "1.0.0.1", "map", "main-1.0.0.1"),
                                           (("main-0.11.0",), "0.11.0.0", "map", "main-0.11.0"),
                                           (("main-0.11.0", "x/map"), "0.11.0.0", "map", "main-0.11.0"),
                                           (("test", "main-1.0.0.1"), "1.0.0.1", "test", "test")):
      for name in self.git("--git-dir", self.sources["a"], "for-each-ref", "--format=%(refname)", "refs/heads/").split():
        self.git("--git-dir", self.sources["a"], "update-ref", "-d", name)
      for name in has:
        self.make_source("a", name)
      with open(version_h, "w") as f:
        f.write(f'#define COMMA_VERSION "{version} DEV. - 2026.12.24 (Scarab Model)"\n')
      self.git("-C", self.home, "symbolic-ref", "HEAD", f"refs/heads/{checkout}")
      proc = self.build(SRC_BRANCH="")
      self.assertEqual(proc.returncode, 0, proc.stderr)
      self.assertIn(f"source branch: {branch}\n", proc.stdout, (has, version, checkout))
      source = os.path.join(self.device, "data", "openpilot_source")
      self.assertEqual(self.git("-C", source, "rev-parse", "--abbrev-ref", "HEAD"), branch)

  def test_values_reach_the_device_as_they_are(self):
    # TOP (B-97): put between single quotes in the ssh command line: a ' in one ended the quote, the rest ran there
    pwned = os.path.join(self.tmp, "pwned")
    branch = "x';touch${IFS}" + pwned + ";'"
    self.make_source("a", branch)
    url = "https://bit.ly/top01130?a='$(touch${IFS}" + pwned + ")'&b=`id`"
    proc = self.build(SRC_BRANCH=branch, INSTALL_URL=url)
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertFalse(os.path.exists(pwned))
    self.assertEqual(self.build_args(), f"TOP01130|{url}|a")
    log = read(os.path.join(self.device, "ssh.log")).splitlines()
    self.assertEqual(log[0], "bash -s")  # nothing of theirs in the command line

  def test_prebuilt_isnt_a_source(self):
    # TOP: run from a checkout of a release branch, SRC_BRANCH is that prebuilt: refused before openpilot is stopped
    with open(os.path.join(self.tmp, "bin", "systemctl"), "w") as f:
      f.write(f'#!/bin/sh\necho "$@" >> {self.tmp}/systemctl.log\n')
    work = os.path.join(self.tmp, "work-a")
    self.git("-C", work, "checkout", "-q", "-b", "release")
    with open(os.path.join(work, "prebuilt"), "w"):
      pass
    self.git("-C", work, "add", "prebuilt")
    self.git("-C", work, "commit", "-q", "-m", "Update to T.O.P v test")
    self.git("-C", work, "push", "-q", self.sources["a"], "HEAD:refs/heads/TOP01130")
    proc = self.build(SRC_BRANCH="TOP01130")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("prebuilt release, not a source branch", proc.stderr)
    self.assertIn("wasn't stopped", proc.stderr)
    self.assertFalse(os.path.exists(os.path.join(self.tmp, "systemctl.log")))
    self.assertFalse(os.path.exists(os.path.join(self.device, "data", "build_args")))
    # the source branch still builds, and stops openpilot for it
    self.git("-C", work, "checkout", "-q", "-")
    proc = self.build()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn("stop comma", read(os.path.join(self.tmp, "systemctl.log")))

  def test_names_checked_here(self):
    for env in ({"RELEASE_BRANCH": "gh-pages"}, {"SRC_BRANCH": "a..b"}):
      with self.subTest(**env):
        proc = self.build(**env)
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(os.path.exists(os.path.join(self.device, "ssh.log")))

  def test_another_source_repo(self):
    # TOP (B-88): the source on the device kept the origin it was first cloned from: a build with another SRC_REPO
    # built the old repo's branch
    self.assertEqual(self.build().returncode, 0)
    self.assertEqual(self.build_args(), "TOP01130||a")
    proc = self.build(SRC_REPO="https://github.com/test-owner/source-b.git")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.build_args(), "TOP01130||b")
    source = os.path.join(self.device, "data", "openpilot_source")
    self.assertEqual(self.git("-C", source, "config", "--get", "remote.origin.url"), "https://github.com/test-owner/source-b.git")


  def test_bad_submodule_pin_in_history(self):
    # TOP: a commit in the branch's history with a submodule pin to no commit (4cf97dddc's opendbc, a mistyped hash) failed
    # the next build: fetch also got each new commit's submodule commit ("not our ref"). The built commit's own pins do
    with open(self.env["GIT_CONFIG_GLOBAL"], "a") as f:
      f.write('[protocol "file"]\n\tallow = always\n')
    sub_work, sub = os.path.join(self.tmp, "sub-work"), os.path.join(self.tmp, "sub.git")
    self.git("init", "-q", sub_work)
    pins = []
    for i in range(2):
      self.git("-C", sub_work, "commit", "-q", "--allow-empty", "-m", f"sub {i}")
      pins.append(self.git("-C", sub_work, "rev-parse", "HEAD"))
    self.git("clone", "-q", "--bare", sub_work, sub)
    work = os.path.join(self.tmp, "work-a")
    self.git("-C", work, "submodule", "add", "-q", sub, "sub")
    self.git("-C", work, "update-index", "--cacheinfo", f"160000,{pins[0]},sub")
    self.git("-C", work, "commit", "-q", "-m", "sub at its first commit")
    self.git("-C", work, "push", "-q", self.sources["a"], f"HEAD:refs/heads/{self.SRC_BRANCH}")
    self.assertEqual(self.build().returncode, 0)

    # a submodule commit the device hasn't got (made after its first build): the submodule update fetches it, as the
    # recursing fetch did
    self.git("-C", sub_work, "commit", "-q", "--allow-empty", "-m", "sub 2")
    pins.append(self.git("-C", sub_work, "rev-parse", "HEAD"))
    self.git("-C", sub_work, "push", "-q", sub, "HEAD:refs/heads/" + self.git("-C", sub_work, "branch", "--show-current"))
    source = os.path.join(self.device, "data", "openpilot_source")
    with self.assertRaises(subprocess.CalledProcessError):
      self.git("-C", os.path.join(source, "sub"), "cat-file", "-e", pins[2] + "^{commit}")
    bad = pins[2][:6] + ("0" if pins[2][6] != "0" else "1") + pins[2][7:]  # one character off
    for pin, message in ((bad, "a pin to no commit"), (pins[2], "the pin fixed")):
      self.git("-C", work, "update-index", "--cacheinfo", f"160000,{pin},sub")
      self.git("-C", work, "commit", "-q", "-m", message)
    self.git("-C", work, "push", "-q", self.sources["a"], f"HEAD:refs/heads/{self.SRC_BRANCH}")
    proc = self.build()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.git("-C", os.path.join(source, "sub"), "rev-parse", "HEAD"), pins[2])
    self.assertEqual(self.git("-C", source, "log", "-1", "--format=%s"), "the pin fixed")


# GitHub over SSH: the repo of that name in FAKE_GITHUB, and who came is written down
FAKE_GITHUB_SSH = """#!/usr/bin/env python3
import os, re, subprocess, sys
github, args = os.environ["FAKE_GITHUB"], sys.argv[1:]
options = [args[i + 1] for i, a in enumerate(args) if a == "-o"]
at = args.index("git@github.com")
assert "StrictHostKeyChecking=yes" in options
with open(next(o for o in options if o.startswith("UserKnownHostsFile=")).split("=", 1)[1]) as f:
  assert f.read().startswith("github.com ssh-ed25519 ")
command = " ".join(args[at + 1:])
with open(github + "/ssh.log", "a") as f:
  f.write(command + "\\n")
what, repo = re.fullmatch(r"(git-[a-z-]+) '(.*)'", command).groups()
sys.exit(subprocess.call([what, github + "/" + repo]))
"""

# a finished release, or one that fails halfway, with openpilot gone already
STUB_RELEASE = """#!/bin/sh
set -e
rm -rf ../openpilot
if [ -f ../fails ]; then
  echo "it broke here"
  exit 2
fi
git init -q ../openpilot
git -C ../openpilot checkout -q -b TOP1003
mkdir ../openpilot/top
echo "$(git rev-parse --abbrev-ref HEAD) $(git rev-parse HEAD)" > ../openpilot/top/SOURCE
cp big ../openpilot/big
touch ../openpilot/prebuilt
git -C ../openpilot add -A
git -C ../openpilot commit -q -m "Update to T.O.P v1.0.0.3 DEV. - 2026.12.31"
"""


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestDeviceRelease(unittest.TestCase):
  """device_release.sh: a release built and pushed on the device itself, /data in a scratch dir and GitHub a local repo"""
  SOURCE = "main-1.0.0.3"

  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    self.data, bin_dir = (os.path.join(self.tmp, name) for name in ("data", "bin"))
    self.bin_dir = bin_dir
    self.github, self.public = (os.path.join(self.tmp, "github", owner, "openpilot.git") for owner in ("tester", "everybody"))
    os.makedirs(os.path.join(self.data, "params", "d"))
    os.makedirs(bin_dir)
    for name, text in (("sudo", '#!/bin/sh\nexec "$@"\n'), ("systemctl", f'#!/bin/sh\necho "$@" >> {self.tmp}/systemctl\n')):
      with open(os.path.join(bin_dir, name), "w") as f:
        f.write(text)
      os.chmod(os.path.join(bin_dir, name), 0o755)
    config = os.path.join(self.tmp, "gitconfig")
    with open(config, "w") as f:
      f.write(f'[url "file://{self.tmp}/github/"]\n\tinsteadOf = https://github.com/\n')
    self.env = {**os.environ, **GIT_ENV, "GIT_CONFIG_GLOBAL": config, "PATH": bin_dir + os.pathsep + os.environ["PATH"], "DATA": self.data,
                "FAKE_GITHUB": os.path.join(self.tmp, "github"), "REPO": "https://github.com/tester/openpilot.git",
                "PUBLIC": "https://github.com/everybody/openpilot.git"}
    for name in ("RELEASE_BRANCH", "SRC_BRANCH", "SRC_REPO", "INSTALL_URL", "DEVICE", "SSH_AUTH_SOCK"):
      self.env.pop(name, None)
    for repo in (self.github, self.public):
      self.git("init", "-q", "--bare", repo)
      self.git("-C", repo, "config", "uploadpack.allowFilter", "true")
      self.git("-C", repo, "config", "uploadpack.allowAnySHA1InWant", "true")
    self.big = os.urandom(300000)
    tools = {f"tools/release/{name}": read(os.path.join(RELEASE, name)) for name in os.listdir(RELEASE) if name.endswith((".sh", ".py"))}
    self.source = self.branch(self.SOURCE, {**tools, "tools/release/build_release.sh": STUB_RELEASE, "lfs.py": "#!/bin/sh\n", "big": self.big,
                                            "top/selfdrive/modeld/model_list.py": "", "top/mapd/tw_limits/check.py": "",
                                            "openpilot/common/version.h": '#define COMMA_VERSION "1.0.0.3 DEV. - 2026.12.31 (Scarab Model)"\n'})
    self.script = shutil.copy(os.path.join(RELEASE, "device_release.sh"), self.data)
    self.offroad(True)
    # what the device has
    os.makedirs(os.path.join(self.data, "openpilot"))
    with open(os.path.join(self.data, "openpilot", "installed"), "w") as f:
      f.write("before")

  def git(self, *args: str) -> str:
    return subprocess.check_output(["git", *args], env=self.env, text=True).strip()

  def branch(self, name: str, files: dict, repo: str | None = None) -> str:
    """pushed to GitHub as it is, by itself"""
    work = tempfile.mkdtemp(dir=self.tmp)
    for path, data in files.items():
      os.makedirs(os.path.dirname(os.path.join(work, path)), exist_ok=True)
      with open(os.path.join(work, path), "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
      os.chmod(os.path.join(work, path), 0o755)
    self.git("init", "-q", work)
    self.git("-C", work, "add", "-A")
    self.git("-C", work, "commit", "-q", "-m", "Update to T.O.P v1.0.0.3 DEV. - 2026.12.30" if "prebuilt" in files else name)
    self.git("-C", work, "push", "-q", "-f", repo or self.github, f"HEAD:refs/heads/{name}")
    return self.git("-C", work, "rev-parse", "HEAD")

  def offroad(self, offroad: bool) -> None:
    with open(os.path.join(self.data, "params", "d", "IsOffroad"), "w") as f:
      f.write(str(int(offroad)))

  def run_script(self, *args: str, says: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(["bash", self.script, *args], env=self.env, capture_output=True, text=True, timeout=60, input=says)

  def systemctl(self) -> list[str]:
    path = os.path.join(self.tmp, "systemctl")
    return read(path).splitlines() if os.path.exists(path) else []

  def keep_offroad(self) -> None:
    """with the car on"""
    with open(os.path.join(self.data, "params", "d", "dp_device_offroad"), "w") as f:
      f.write("1")

  def reads(self, ignition: bool | None, parked: bool) -> None:
    """the installed openpilot, from the car"""
    home = "class HomeAPI:\n  def __init__(self, params): pass\n  def may_start(self): return True\n"
    home += f"  def ignition(self): return {ignition}\n  def parked(self): return {parked}\n"
    for name, text in (("common/params.py", "Params = dict\n"), ("top/system/opview_api/home.py", home)):
      path = os.path.join(self.data, "openpilot", "openpilot", name)
      os.makedirs(os.path.dirname(path), exist_ok=True)
      with open(path, "w") as f:
        f.write(text)
    for d, _, _ in os.walk(os.path.join(self.data, "openpilot", "openpilot")):  # before the one the tests run from
      with open(os.path.join(d, "__init__.py"), "w"):
        pass

  def installed(self) -> str | None:
    path = os.path.join(self.data, "openpilot", "installed")
    return read(path) if os.path.exists(path) else None

  def on_github(self, branch: str = "TOP1003", repo: str | None = None) -> str:
    return self.git("--git-dir", repo or self.github, "for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}")

  def size(self, repo: str) -> int:
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(os.path.join(repo, "objects")) for f in files)

  def ssh_key(self) -> None:
    """one in the agent"""
    for name, text in (("ssh-add", "#!/bin/sh\necho '256 SHA256:x (ED25519)'\n"), ("ssh", FAKE_GITHUB_SSH)):
      with open(os.path.join(self.bin_dir, name), "w") as f:
        f.write(text)
      os.chmod(os.path.join(self.bin_dir, name), 0o755)

  def test_built_and_pushed_over_the_last_one(self):
    old = self.branch("TOP1003", {"prebuilt": "", "big": self.big, "old": os.urandom(300000)})
    proc = self.run_script("build", self.SOURCE)
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn("\u2713 \u7de8\u8b6f\u5b8c\u6210\uff1aTOP1003 ", proc.stdout.splitlines()[-1])
    branch, commit = read(os.path.join(self.data, "top_release_build")).split()
    self.assertEqual((branch, self.git("-C", os.path.join(self.data, "openpilot"), "rev-parse", "HEAD")), ("TOP1003", commit))
    self.assertEqual(read(os.path.join(self.data, "openpilot", "top", "SOURCE")).split(), [self.SOURCE, self.source])
    self.assertFalse(os.path.exists(os.path.join(self.data, "openpilot_before")))
    self.assertEqual(read(os.path.join(self.tmp, "systemctl")).split("\n")[:2], ["stop comma", "start comma"])
    self.assertEqual(self.run_script("log").stdout.splitlines()[-1], proc.stdout.splitlines()[-1])

    proc = self.run_script("push")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertNotEqual(old, commit)
    self.assertEqual(self.on_github(), commit)
    self.assertIn(f"TOP1003 {commit[:9]}", proc.stdout)
    self.git("--git-dir", self.github, "fsck", "--connectivity-only")
    self.assertFalse(os.path.exists(os.path.join(self.data, "top_release_push")))
    proc = self.run_script("push")  # again: it's there
    self.assertEqual((proc.returncode, self.on_github()), (0, commit), proc.stderr)

  def test_pushed_as_a_new_branch(self):
    self.run_script("build", self.SOURCE)
    proc = self.run_script("push")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.on_github(), read(os.path.join(self.data, "top_release_build")).split()[1])
    self.assertIn("RELEASE_BRANCH=TOP1003 ./tools/release/remote_release.sh installer", proc.stdout)

  def generic(self) -> bytes:
    return b"\x7fELF\2\1\1" + bytes(9) + b"\3\0\xb7\0" + make_installer.placeholder(make_installer.GENERIC_REPO) + b"\0" + \
      make_installer.placeholder(make_installer.GENERIC_BRANCH) + b"\0"

  def test_published(self):
    # with the build on the device, or anywhere else. The last one there is only looked at: what they have in common isn't sent
    self.branch("gh-pages", {"installer_openpilot": self.generic()})
    last = self.branch("TOP1001", {"prebuilt": "", "big": self.big}, self.public)
    self.run_script("build", self.SOURCE)
    self.run_script("push")
    commit = self.on_github()
    for here in (True, False):
      if not here:
        shutil.rmtree(os.path.join(self.data, "openpilot"))
        for branch in ("TOP1003", "gh-pages"):
          self.git("--git-dir", self.public, "update-ref", "-d", f"refs/heads/{branch}")
        self.git("--git-dir", self.public, "gc", "-q", "--prune=now")
      before = self.size(self.public)
      proc = self.run_script("publish", "TOP1003")
      self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
      self.assertEqual((self.on_github(repo=self.public), self.on_github("TOP1001", self.public)), (commit, last))
      self.assertLess(self.size(self.public) - before, len(self.big) // 2)
      self.git("--git-dir", self.public, "fsck", "--connectivity-only")
      self.assertFalse(os.path.exists(os.path.join(self.data, "top_release_tools")))  # 200 MB
      installer = subprocess.check_output(["git", "--git-dir", self.public, "cat-file", "blob", "gh-pages:TOP1003"], env=self.env)
      self.assertIn(b"https://github.com/everybody/openpilot.git?", installer)  # as anyone clones it, without an account or a key
    proc = self.run_script("publish", "TOP1003")  # again
    self.assertEqual((proc.returncode, self.on_github(repo=self.public)), (0, commit), proc.stderr)

  def test_not_published(self):
    self.branch("gh-pages", {"installer_openpilot": self.generic()})
    for args in ((), ("TOP1009",), (self.SOURCE,)):
      self.assertEqual(self.run_script("publish", *args).returncode, 1, args)
    # not over what isn't a release
    self.run_script("build", self.SOURCE)
    self.run_script("push")
    there = self.branch("TOP1003", {"README": "a source"}, self.public)
    self.assertEqual(self.run_script("publish", "TOP1003").returncode, 1)
    self.assertEqual((self.on_github(repo=self.public), self.on_github("gh-pages", self.public)), (there, ""))

  def test_with_an_ssh_key(self):
    self.branch("gh-pages", {"installer_openpilot": self.generic()})
    self.run_script("build", self.SOURCE)
    self.assertIn("token", self.run_script("push").stdout)
    self.git("--git-dir", self.github, "update-ref", "-d", "refs/heads/TOP1003")
    self.ssh_key()
    commit = read(os.path.join(self.data, "top_release_build")).split()[1]
    for args, repo in ((("push",), self.github), (("publish", "TOP1003"), self.public)):
      proc = self.run_script(*args)
      self.assertEqual((proc.returncode, self.on_github(repo=repo)), (0, commit), proc.stdout + proc.stderr)
      self.assertNotIn("token", proc.stdout)
    # only what it's for: everything else is read as anyone does
    self.assertEqual(read(os.path.join(self.tmp, "github", "ssh.log")).splitlines(),
                     ["git-receive-pack 'tester/openpilot.git'", "git-receive-pack 'everybody/openpilot.git'"])
    installer = subprocess.check_output(["git", "--git-dir", self.public, "cat-file", "blob", "gh-pages:TOP1003"], env=self.env)
    self.assertIn(b"https://github.com/everybody/openpilot.git?", installer)

  def test_a_build_that_fails(self):
    with open(os.path.join(self.data, "fails"), "w"):
      pass
    proc = self.run_script("build", self.SOURCE)
    self.assertIn("it broke here", proc.stdout)
    self.assertIn("\u2717", proc.stdout.splitlines()[-1])
    self.assertEqual(self.installed(), "before")  # as it was, and running
    self.assertEqual(read(os.path.join(self.tmp, "systemctl")).split("\n")[-2], "restart comma")
    self.assertFalse(os.path.exists(os.path.join(self.data, "openpilot_before")))
    self.assertEqual(self.run_script("push").returncode, 1)
    self.assertEqual(self.on_github(), "")

  def test_kept_offroad_with_the_car_on(self):
    # ALKA steers as soon as it moves: openpilot is stopped only in P, and not started by itself minutes later
    self.keep_offroad()
    for ignition in (True, None):
      self.reads(ignition, False)
      for says in ("", "n\n"):
        self.assertEqual(self.run_script("build", self.SOURCE, says=says).returncode, 1)
    self.assertEqual((self.installed(), self.systemctl()), ("before", []))
    self.reads(True, True)
    proc = self.run_script("build", self.SOURCE)
    self.assertIn("TOP1003 ", proc.stdout.splitlines()[-1], proc.stderr)
    self.assertIn(" start", proc.stdout.splitlines()[-1])
    self.assertEqual(self.systemctl(), ["stop comma"])
    # nothing reads the car by now
    self.assertEqual((self.run_script("start").returncode, self.systemctl()), (1, ["stop comma"]))
    self.assertEqual((self.run_script("start", says="y\n").returncode, self.systemctl()), (0, ["stop comma", "start comma"]))

  def test_kept_offroad_and_it_fails(self):
    self.keep_offroad()
    with open(os.path.join(self.data, "fails"), "w"):
      pass
    proc = self.run_script("build", self.SOURCE, says="y\n")  # an openpilot that can't read it: the driver says so
    self.assertIn(" start", proc.stdout.splitlines()[-1])
    self.assertEqual((self.installed(), self.systemctl()), ("before", ["stop comma"]))

  def test_cut_off(self):
    # the device lost its power halfway: openpilot isn't whole, the one from before is
    shutil.move(os.path.join(self.data, "openpilot"), os.path.join(self.data, "openpilot_before"))
    os.makedirs(os.path.join(self.data, "openpilot"))
    with open(os.path.join(self.data, "top_release.log"), "w") as f:
      f.write("scons\n")
    self.assertIn("restore", self.run_script("log").stdout)
    proc = self.run_script("build", self.SOURCE)  # it would be taken for the one from before
    self.assertEqual((proc.returncode, "restore" in proc.stderr), (1, True))
    self.offroad(False)
    self.assertEqual((self.run_script("restore").returncode, self.installed()), (1, None))
    self.offroad(True)
    self.keep_offroad()
    self.assertEqual((self.run_script("restore").returncode, self.installed(), self.systemctl()), (1, None, []))
    proc = self.run_script("restore", says="y\n")
    self.assertEqual((proc.returncode, self.installed()), (0, "before"), proc.stderr)
    self.assertEqual(self.run_script("restore").returncode, 1)
    self.assertEqual(self.installed(), "before")

  def test_not_built(self):
    self.branch("TOP1001", {"prebuilt": ""})
    for args, offroad in ((("build",), True), (("build", self.SOURCE), False), (("build", "nothing"), True), (("build", "TOP1001"), True), ((), True)):
      self.offroad(offroad)
      self.assertEqual(self.run_script(*args).returncode, 1, args)
      self.assertEqual(self.installed(), "before", args)
      self.assertFalse(os.path.exists(os.path.join(self.tmp, "systemctl")), args)

  def test_one_at_a_time(self):
    with open(os.path.join(self.data, "top_release.lock"), "w") as lock:
      fcntl.flock(lock, fcntl.LOCK_EX)
      for args in (("build", self.SOURCE), ("push",), ("restore",)):
        self.assertEqual(self.run_script(*args).returncode, 1, args)

  def test_not_pushed(self):
    self.run_script("build", self.SOURCE)
    # not over what isn't a release
    self.branch("TOP1003", {"README": "a source"})
    there = self.on_github()
    self.assertEqual((self.run_script("push").returncode, self.on_github()), (1, there))
    self.git("--git-dir", self.github, "update-ref", "-d", "refs/heads/TOP1003")
    # nor what the device has by now
    self.git("-C", os.path.join(self.data, "openpilot"), "commit", "-q", "--allow-empty", "-m", "another one")
    self.assertEqual((self.run_script("push").returncode, self.on_github()), (1, ""))


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestCheckRelease(unittest.TestCase):
  def test_the_versions_branch(self):
    # what's on GitHub, and what isn't its version's
    for branch, version in (("TOP010110", "0.10.1.10 DEV. - 2026.11.16"), ("TOP010110-C3", "0.10.1.10 DEV._C3 - 2026.11.16"),
                            ("TOP1001", "1.0.0.1 DEV. - 2026.12.24"), ("TOP1001-test", "1.0.0.1 DEV. - 2026.12.24"), ("TOP1001", "1.0.0.1"),
                            ("sng-t", "1.0.0.1 DEV. - 2026.12.24"), ("TOPtest", "1.0.0.1 DEV.")):
      self.assertIsNone(check_release.version_problem(branch, check_release.TITLE + version), branch)
    for branch, version, own in (("TOP01120", "0.11.3.0 DEV. - 2026.12.10", "TOP01130"), ("TOP1001", "1.0.0.10 DEV.", "TOP10010"),
                                 ("TOP10010", "1.0.0.1 DEV.", "TOP1001"), ("TOP010110", "0.10.1.10 DEV._C3 - 2026.11.16", "TOP010110-C3"),
                                 ("TOP1001", "", "TOP")):
      self.assertIn(f"whose branch is {own}", check_release.version_problem(branch, check_release.TITLE + version) or "", branch)

  def test_big_file(self):
    with tempfile.TemporaryDirectory() as tmp:
      env = {**os.environ, **GIT_ENV}
      subprocess.run(["git", "init", "-q", tmp], env=env, check=True)
      for name, size in (("prebuilt", 0), ("model.bin", 2048)):
        with open(os.path.join(tmp, name), "wb") as f:
          f.write(b"x" * size)
      subprocess.run(["git", "-C", tmp, "add", "-A"], env=env, check=True)
      subprocess.run(["git", "-C", tmp, "commit", "-q", "-m", "Update to T.O.P v0.11.3.0"], env=env, check=True)
      cwd = os.getcwd()
      os.chdir(tmp)
      try:
        self.assertEqual(check_release.commit_problems("HEAD"), [])
        with mock.patch.object(check_release, "MAX_FILE", 1024):
          self.assertIn("model.bin", " ".join(check_release.commit_problems("HEAD")))
      finally:
        os.chdir(cwd)


if __name__ == "__main__":
  unittest.main()
