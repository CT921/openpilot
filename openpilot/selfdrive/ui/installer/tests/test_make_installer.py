"""TOP: tools/release/make_installer.py fills the repo and branch into the generic installer_openpilot"""
import datetime
import gzip
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from typing import Any, cast

from openpilot.common.basedir import BASEDIR
from openpilot.top.mapd.tests.tw_limits_data import whole
from openpilot.top.selfdrive.modeld.model_list import GENERATION, MAX_MANIFEST_BYTES

INSTALLER_DIR = os.path.join(BASEDIR, "openpilot", "selfdrive", "ui", "installer")
SCRIPT = os.path.join(BASEDIR, "tools", "release", "make_installer.py")
TOP_REPO = "https://github.com/test-owner/openpilot.git"

# build_release.sh leaves tools/release/ out of release branches: these tests are for the main branches
RELEASE_TOOLS = os.path.isfile(SCRIPT)
NO_RELEASE_TOOLS = "tools/release/ isn't in release branches"
if RELEASE_TOOLS:
  _spec = importlib.util.spec_from_file_location("make_installer", SCRIPT)
  assert _spec is not None and _spec.loader is not None
  mi = importlib.util.module_from_spec(_spec)
  _spec.loader.exec_module(mi)
else:
  mi = types.ModuleType("make_installer")

CXX = shutil.which("clang++") or shutil.which("c++")


def break_branch(bare: str, branch: str, env: dict[str, str]) -> None:
  """a branch that's there (ls-remote lists it) but can't be fetched: a file added elsewhere whose object is gone"""
  with tempfile.TemporaryDirectory() as other:
    def git(*args: str) -> str:
      return subprocess.check_output(["git", "-C", other, *args], env=env, text=True).strip()
    git("init", "-q")
    git("fetch", "-q", bare, f"refs/heads/{branch}")
    git("checkout", "-q", "FETCH_HEAD")
    with open(os.path.join(other, "lost"), "w") as f:
      f.write(f"only on {bare}\n")
    git("add", "lost")
    git("commit", "-q", "-m", "a file whose object goes")
    blob = git("rev-parse", "HEAD:lost")
    git("push", "-q", bare, f"HEAD:refs/heads/{branch}")
  os.remove(os.path.join(bare, "objects", blob[:2], blob[2:]))


def github_remotes(tmp: str, **repos: str) -> dict[str, str]:
  """git's environment for the scripts, with each https://github.com/test-owner/<name>.git (what the installer takes,
  B-95) sent to the local bare repo given for it"""
  config = os.path.join(tmp, "gitconfig")
  with open(config, "w") as f:
    for name, path in repos.items():
      f.write(f'[url "{path}"]\n\tinsteadOf = https://github.com/test-owner/{name}.git\n')
  return {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
          "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": config, "GIT_CONFIG_NOSYSTEM": "1"}


def read(*path: str) -> str:
  with open(os.path.join(*path)) as f:
    return f.read()


def elf_header(machine: int = 183, elf_class: int = 2, e_type: int = 3) -> bytes:
  # e_ident (64-bit, little-endian, version 1), e_type, e_machine: what check_generic reads
  return b"\x7fELF" + bytes([elf_class, 1, 1]) + bytes(9) + struct.pack("<HH", e_type, machine)


def generic() -> bytes:
  return (elf_header() + b"\0head\0" + mi.placeholder(mi.GENERIC_REPO) + b"\0" +
          mi.placeholder(mi.GENERIC_BRANCH) + b"\0release3\0tail")


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestMakeInstaller(unittest.TestCase):
  def test_placeholders_match_installer_source(self):
    # the script only works while installer.cc and SConscript keep these exact literals
    pad = " " * mi.PADDING
    src = read(INSTALLER_DIR, "installer.cc")
    self.assertIn(f'get_str("{mi.GENERIC_REPO}" "?{pad}")', src)
    self.assertIn(f'get_str(BRANCH "?{pad}")', src)
    sconscript = read(INSTALLER_DIR, "..", "SConscript")
    self.assertIn(f'release = "{mi.GENERIC_BRANCH}"', sconscript)
    self.assertIn('("openpilot", release)', sconscript)

  def test_any_top_branch_name(self):
    # names to come work the same: the installer only carries the name
    for branch in ("TOP99999", "TOP01130-C3", "c4-test", "main-0.11.3-dev"):
      with self.subTest(branch):
        self.assertIn(b"\0" + branch.encode() + b"?", mi.make_installer(generic(), TOP_REPO, branch))

  def test_migrated_branch_names_are_refused(self):
    # every name installer.cc's branchMigration() rewrites, read from the source, is refused
    src = read(INSTALLER_DIR, "installer.cc")
    listed = re.search(r"tici_prebuilt_branches = \{(.*?)\};", src)
    assert listed is not None
    migrated = set(re.findall(r'"([^"]+)"', listed.group(1))) | set(re.findall(r'BRANCH_STR == "([^"]+)"', src))
    self.assertTrue(migrated)
    self.assertLessEqual(migrated, set(mi.MIGRATED_BRANCHES))
    for branch in migrated:
      with self.subTest(branch), self.assertRaises(ValueError):
        mi.make_installer(generic(), TOP_REPO, branch)

  def test_fills_repo_and_branch(self):
    data = generic()
    out = mi.make_installer(data, TOP_REPO, "c4-test")
    self.assertEqual(len(out), len(data))
    self.assertIn(b"\0head\0" + TOP_REPO.encode() + b"?", out)
    self.assertIn(b"\0c4-test?" + b" " * 60, out)
    self.assertTrue(out.endswith(b"\0release3\0tail"))  # other "release3" strings are left alone
    self.assertNotIn(mi.GENERIC_REPO.encode(), out)

  def test_push_url_becomes_clone_url(self):
    # remote_release.sh passes its push remote: the installer clones it over https, without keys
    for repo in ("git@github.com:test-owner/openpilot.git", "git@github.com:test-owner/openpilot", TOP_REPO,
                 "https://github.com/test-owner/openpilot", "ssh://git@github.com/test-owner/openpilot.git",
                 "ssh://git@github.com/test-owner/openpilot"):
      with self.subTest(repo):
        self.assertEqual(mi.clone_url(repo), TOP_REPO)
        self.assertIn(TOP_REPO.encode() + b"?", mi.make_installer(generic(), repo, "TOP01130"))

  def test_only_github_repos(self):
    # TOP (B-95): installer.cc puts the repo into a shell command (popen): what isn't a GitHub owner/repo is refused,
    # ssh:// too was left as it was (no keys on the device: the clone failed)
    for repo in ("https://github.com/a/b;reboot", "https://github.com/a/$(id)", "https://github.com/a/`id`",
                 "https://github.com/a/b|sh", "https://github.com/a/b&&x", "git@github.com:a/b';x;'",
                 "https://gitlab.com/a/b.git", "http://github.com/a/b.git", "https://github.com/a/b/c.git",
                 "https://github.com/-a/b.git", "https://github.com/a/...git", "/tmp/repo.git", "origin",
                 "ssh://git@github.com:22/a/b.git", "https://user@github.com/a/b.git", ""):
      with self.subTest(repo), self.assertRaises(ValueError):
        mi.make_installer(generic(), repo, "TOP01130")

  def test_repo_is_required(self):
    with tempfile.TemporaryDirectory() as tmp:
      src = os.path.join(tmp, "installer_openpilot")
      with open(src, "wb") as f:
        f.write(generic())
      proc = subprocess.run([sys.executable, SCRIPT, src, os.path.join(tmp, "out"), "TOP01130"], capture_output=True, text=True)
      self.assertNotEqual(proc.returncode, 0)
      self.assertIn("--repo", proc.stderr)

  def test_longest_branch_fits(self):
    longest = "b" * (len(mi.GENERIC_BRANCH) + mi.PADDING)
    out = mi.make_installer(generic(), TOP_REPO, longest)
    self.assertIn(b"\0" + longest.encode() + b"?\0", out)
    with self.assertRaises(ValueError):
      mi.make_installer(generic(), TOP_REPO, longest + "b")

  def test_rejects(self):
    bad = {
      "not ELF": (b"MZ" + generic()[4:], TOP_REPO, "TOP01130"),
      "already filled": (mi.make_installer(generic(), TOP_REPO, "TOP01130"), TOP_REPO, "TOP01120"),
      "two placeholders": (generic() + mi.placeholder(mi.GENERIC_BRANCH), TOP_REPO, "TOP01130"),
      "slash in branch": (generic(), TOP_REPO, "feature/x"),
      "question mark in branch": (generic(), TOP_REPO, "TOP?"),
      "empty branch": (generic(), TOP_REPO, ""),
      "space in repo": (generic(), "https://github.com/a b/c.git", "TOP01130"),
      "repo too long": (generic(), "https://github.com/" + "a" * 100 + ".git", "TOP01130"),
    }
    for name, args in bad.items():
      with self.subTest(name), self.assertRaises(ValueError):
        mi.make_installer(*args)

  def test_generic_is_a_comma_devices_program(self):
    # TOP (B-91): only its placeholders were checked: a generic built for another machine went to every branch
    mi.check_generic(generic())
    body = generic()[20:]
    for name, header in (("x86-64", elf_header(machine=62)), ("32-bit", elf_header(elf_class=1)),
                         ("an object file", elf_header(e_type=1)), ("too short", b"\x7fELF\2\1")):
      with self.subTest(name), self.assertRaises(ValueError):
        mi.check_generic(header + body)
    with tempfile.TemporaryDirectory() as tmp:
      src = os.path.join(tmp, "installer_openpilot")
      with open(src, "wb") as f:
        f.write(elf_header(machine=62) + body)
      proc = subprocess.run([sys.executable, SCRIPT, src, os.path.join(tmp, "out"), "TOP01130", "--repo", TOP_REPO],
                            capture_output=True, text=True)
      self.assertEqual(proc.returncode, 1)
      self.assertIn("aarch64", proc.stderr)
      self.assertFalse(os.path.exists(os.path.join(tmp, "out")))

  def test_cli_writes_one_executable_per_branch(self):
    with tempfile.TemporaryDirectory() as tmp:
      src = os.path.join(tmp, "installer_openpilot")
      with open(src, "wb") as f:
        f.write(generic())
      out = os.path.join(tmp, "site")
      proc = subprocess.run([sys.executable, SCRIPT, src, out, "TOP01130", "c4-test", "--repo", TOP_REPO],
                            capture_output=True, text=True)
      self.assertEqual(proc.returncode, 0, proc.stderr)
      self.assertEqual(sorted(os.listdir(out)), ["TOP01130", "c4-test"])
      for branch in ("TOP01130", "c4-test"):
        self.assertTrue(os.access(os.path.join(out, branch), os.X_OK))

      proc = subprocess.run([sys.executable, SCRIPT, os.path.join(out, "c4-test"), os.path.join(tmp, "again"), "x",
                             "--repo", TOP_REPO], capture_output=True, text=True)
      self.assertEqual(proc.returncode, 1)
      self.assertIn("not a generic installer_openpilot", proc.stderr)
      self.assertFalse(os.path.exists(os.path.join(tmp, "again")))

  @unittest.skipUnless(sys.platform.startswith("linux") and CXX, "needs a C++ compiler that makes ELF binaries")
  def test_compiled_literals(self):
    # installer.cc's own literals, compiled with SConstruct's flags: the filled binary must print the new values
    assert CXX is not None
    src = read(INSTALLER_DIR, "installer.cc")
    literals = src[src.index("std::string get_str("):src.index("#define GIT_SSH_URL")]
    with tempfile.TemporaryDirectory() as tmp:
      prog = os.path.join(tmp, "literals.cc")
      with open(prog, "w") as f:
        f.write("#include <cassert>\n#include <cstdio>\n#include <string>\n" + literals +
                '\nint main() { printf("%s %s\\n", GIT_URL.c_str(), BRANCH_STR.c_str()); }\n')
      binary = os.path.join(tmp, "installer_openpilot")
      subprocess.run([CXX, "-O2", "-std=c++1z", f'-DBRANCH="{mi.GENERIC_BRANCH}"', prog, "-o", binary], check=True)
      with open(binary, "rb") as f:
        data = f.read()
      self.assertEqual(subprocess.check_output([binary], text=True).split(), [mi.GENERIC_REPO, mi.GENERIC_BRANCH])

      for branch in ("TOP01130", "TOP99999", "c4-test", "main-0.11.3-dev"):
        filled = os.path.join(tmp, branch)
        with open(filled, "wb") as f:
          f.write(mi.make_installer(data, TOP_REPO, branch))
        os.chmod(filled, 0o755)
        self.assertEqual(subprocess.check_output([filled], text=True).split(), [TOP_REPO, branch])


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestPublishInstallers(unittest.TestCase):
  # tools/release/publish_installers.sh, run from a scratch repo with a local bare remote
  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    self.remote = os.path.join(self.tmp, "remote.git")
    self.url = "https://github.com/test-owner/pages.git"  # self.remote, to git
    self.repo = os.path.join(self.tmp, "repo")
    self.env = github_remotes(self.tmp, pages=self.remote)
    self.git("init", "-q", "--bare", self.remote)
    self.git("init", "-q", self.repo)
    self.git("-C", self.repo, "remote", "add", "origin", self.url)
    os.makedirs(os.path.join(self.repo, "tools", "release"))
    for script in ("publish_installers.sh", "make_installer.py", "release_names.py"):
      shutil.copy(os.path.join(BASEDIR, "tools", "release", script), os.path.join(self.repo, "tools", "release"))
    self.generic = os.path.join(self.tmp, "installer_openpilot")
    with open(self.generic, "wb") as f:
      f.write(generic())

  def git(self, *args: str, input_text: str | None = None) -> str:
    return subprocess.check_output(["git", *args], env=self.env, text=True, input=input_text)

  def publish(self, *args: str) -> subprocess.CompletedProcess:
    script = os.path.join(self.repo, "tools", "release", "publish_installers.sh")
    return subprocess.run(["bash", script, *args], env=self.env, capture_output=True, text=True)

  def pages(self) -> dict[str, str]:
    tree = self.git("--git-dir", self.remote, "ls-tree", "gh-pages")
    return {line.split("\t")[1]: line.split()[0] for line in tree.splitlines()}

  def served(self, name: str) -> bytes:
    return subprocess.check_output(["git", "--git-dir", self.remote, "show", f"gh-pages:{name}"], env=self.env)

  def commits(self) -> int:
    return len(self.git("--git-dir", self.remote, "rev-list", "gh-pages").split())

  def test_generic_is_kept_for_later_branches(self):
    # a main-0.11.3-dev release brings the generic installer; a main-0.11.2 one is filled in from it later
    proc = self.publish("-g", self.generic, "origin", "TOP01130")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.pages(), {".nojekyll": "100644", "installer_openpilot": "100755", "TOP01130": "100755"})
    self.assertEqual(self.served("installer_openpilot"), generic())

    proc = self.publish(self.url, "TOP01120")  # by URL, as remote_release.sh passes PUSH_REMOTE
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(set(self.pages()), {".nojekyll", "installer_openpilot", "TOP01130", "TOP01120"})
    self.assertEqual(self.served("TOP01120"), mi.make_installer(generic(), self.url, "TOP01120"))
    self.assertEqual(self.served("TOP01130"), mi.make_installer(generic(), self.url, "TOP01130"))

    proc = self.publish("origin", "TOP01120")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn("already has", proc.stdout)
    self.assertEqual(self.commits(), 2)

  def test_needs_a_generic_installer(self):
    proc = self.publish("origin", "TOP01120")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("no generic installer", proc.stderr)
    self.assertEqual(self.git("--git-dir", self.remote, "branch", "--list", "gh-pages").strip(), "")

  def test_refuses_a_filled_installer_as_generic(self):
    filled = os.path.join(self.tmp, "TOP01130")
    with open(filled, "wb") as f:
      f.write(mi.make_installer(generic(), TOP_REPO, "TOP01130"))
    proc = self.publish("-g", filled, "origin", "TOP01120")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("not a generic installer_openpilot", proc.stderr)
    self.assertEqual(self.git("--git-dir", self.remote, "branch", "--list", "gh-pages").strip(), "")

  def test_the_remote_as_configured(self):
    # TOP (B-95): the installer gets the remote's URL as configured, not as this machine's insteadOf rewrites it (to
    # a local path here, ssh with keys elsewhere): refused before, the device couldn't clone it
    proc = self.publish("-g", self.generic, "origin", "TOP01130")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.served("TOP01130"), mi.make_installer(generic(), self.url, "TOP01130"))

  def test_a_remote_that_isnt_github(self):
    self.git("-C", self.repo, "remote", "add", "local", self.remote)
    proc = self.publish("-g", self.generic, "local", "TOP01130")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("not a GitHub repo", proc.stderr)
    self.assertEqual(self.git("--git-dir", self.remote, "branch", "--list", "gh-pages").strip(), "")

  def test_a_fetch_elsewhere_meanwhile(self):
    # TOP (B-96): it built on FETCH_HEAD, which any other fetch in the repo meanwhile changes (a mirror, another
    # publish): the commit then sat on another repo's gh-pages. Here every fetch is followed by another one's
    self.assertEqual(self.publish("-g", self.generic, "origin", "TOP01130").returncode, 0)
    empty_tree = self.git("-C", self.repo, "hash-object", "-t", "tree", "-w", "--stdin", input_text="").strip()
    other = self.git("-C", self.repo, "commit-tree", empty_tree, "-m", "another repo's gh-pages").strip()
    real_git = shutil.which("git")
    assert real_git is not None
    shim = os.path.join(self.tmp, "bin")
    os.makedirs(shim)
    with open(os.path.join(shim, "git"), "w") as f:
      f.write("\n".join([
        "#!/bin/sh",
        f'"{real_git}" "$@"; ret=$?',
        f'case " $* " in *" fetch "*) echo "{other}\tbranch gh-pages of elsewhere" > "$("{real_git}" rev-parse --git-dir)/FETCH_HEAD";; esac',
        "exit $ret",
      ]) + "\n")
    os.chmod(os.path.join(shim, "git"), 0o755)
    before = self.git("--git-dir", self.remote, "rev-parse", "gh-pages").strip()
    script = os.path.join(self.repo, "tools", "release", "publish_installers.sh")
    proc = subprocess.run(["bash", script, "origin", "TOP01120"], env={**self.env, "PATH": shim + os.pathsep + self.env["PATH"]},
                          capture_output=True, text=True, cwd=self.repo)
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.git("--git-dir", self.remote, "rev-parse", "gh-pages^").strip(), before)
    self.assertEqual(self.git("-C", self.repo, "for-each-ref", "refs/top-publish/").strip(), "")  # its own ref gone

  def test_a_gh_pages_that_cant_be_fetched(self):
    # TOP (B-92): taken for none, a new gh-pages was started without the other installers
    self.assertEqual(self.publish("-g", self.generic, "origin", "TOP01130").returncode, 0)
    break_branch(self.remote, "gh-pages", self.env)
    proc = self.publish("-g", self.generic, "origin", "TOP01120")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("can't be fetched", proc.stderr)

  def test_refuses_the_generic_name_as_a_branch(self):
    proc = self.publish("-g", self.generic, "origin", "installer_openpilot")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("generic installer's name", proc.stderr)

  def test_refuses_names_that_are_something_else_on_gh_pages(self):
    # TOP (B-94): gh-pages got an installer cloning the pages, .nojekyll's empty file was replaced (GitHub Pages then
    # ran Jekyll, which hides dotfiles): only installer_openpilot was refused
    self.assertEqual(self.publish("-g", self.generic, "origin", "TOP01130").returncode, 0)
    before = self.pages()
    for branch in ("gh-pages", ".nojekyll", "models", "tw-limits", "release3", "a" * 73):
      with self.subTest(branch):
        proc = self.publish("origin", "TOP01120", branch)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not a release branch name", proc.stderr)
        self.assertEqual(self.pages(), before)
    self.assertEqual(self.served(".nojekyll"), b"")

  def test_a_development_branch_can_have_an_installer(self):
    proc = self.publish("-g", self.generic, "origin", "main-0.11.3-dev")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn("main-0.11.3-dev", self.pages())


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestMirrorRelease(unittest.TestCase):
  # tools/release/mirror_release.sh: branches tested on one repo (the test one) go to another (the public one) with installers
  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    self.test_repo = os.path.join(self.tmp, "test.git")
    self.public = os.path.join(self.tmp, "public.git")
    # the URLs the scripts get, as remote_release.sh gives them: GitHub's, which the installers clone (B-95)
    self.test_url = "https://github.com/test-owner/test.git"
    self.public_url = "https://github.com/test-owner/public.git"
    self.env = github_remotes(self.tmp, test=self.test_repo, public=self.public)
    self.repo = os.path.join(self.tmp, "home")
    for bare in (self.test_repo, self.public):
      self.git("init", "-q", "--bare", bare)
    self.git("init", "-q", self.repo)
    os.makedirs(os.path.join(self.repo, "tools", "release"))
    for script in ("mirror_release.sh", "publish_installers.sh", "make_installer.py", "release_names.py", "check_release.py"):
      shutil.copy(os.path.join(BASEDIR, "tools", "release", script), os.path.join(self.repo, "tools", "release"))
    for path in (("top", "mapd", "tw_limits", "check.py"), ("top", "selfdrive", "modeld", "model_list.py")):
      os.makedirs(os.path.join(self.repo, *path[:-1]))
      shutil.copy(os.path.join(BASEDIR, *path), os.path.join(self.repo, *path))
    # the test repo: two release branches, and gh-pages with the generic installer (pushed by remote_release.sh)
    self.heads = {}
    for branch in ("TOP01130", "TOP01120"):
      self.heads[branch] = self.push_release(branch)
    generic_path = os.path.join(self.tmp, "installer_openpilot")
    with open(generic_path, "wb") as f:
      f.write(generic())
    self.publish_generic = lambda: self.run_script("publish_installers.sh", "-g", generic_path, self.test_url, "TOP01130")

  def git(self, *args: str) -> str:
    return subprocess.check_output(["git", *args], env=self.env, text=True)

  def push_files(self, branch: str, message: str, files: dict[str, bytes], repo: str | None = None) -> str:
    """a commit without a parent with these files at its root, as branch of the test repo"""
    tree = ""
    for name, data in files.items():
      blob = subprocess.check_output(["git", "-C", self.repo, "hash-object", "-w", "--stdin"], input=data, env=self.env).decode().strip()
      tree += f"100644 blob {blob}\t{name}\n"
    tree = subprocess.check_output(["git", "-C", self.repo, "mktree"], input=tree, env=self.env, text=True).strip()
    commit = self.git("-C", self.repo, "commit-tree", tree, "-m", message).strip()
    self.git("-C", self.repo, "push", "-q", "-f", repo or self.test_repo, f"{commit}:refs/heads/{branch}")
    return commit

  def push_release(self, branch: str, note: str = "") -> str:
    """as build_release.sh leaves one"""
    return self.push_files(branch, f"Update to T.O.P v{branch} DEV.{note}", {"prebuilt": b""})

  def run_script(self, script: str, *args: str) -> subprocess.CompletedProcess:
    path = os.path.join(self.repo, "tools", "release", script)
    return subprocess.run(["bash", path, *args], env=self.env, capture_output=True, text=True)

  def mirror(self, *branches: str) -> subprocess.CompletedProcess:
    return self.run_script("mirror_release.sh", self.test_url, self.public_url, *branches)

  def public_branches(self) -> dict[str, str]:
    out = self.git("--git-dir", self.public, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads/")
    return dict(line.split() for line in out.splitlines())

  def test_branches_and_installers_land_on_the_public_repo(self):
    self.assertEqual(self.publish_generic().returncode, 0)
    proc = self.mirror("TOP01130", "TOP01120")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    branches = self.public_branches()
    self.assertEqual(branches["TOP01130"], self.heads["TOP01130"])
    self.assertEqual(branches["TOP01120"], self.heads["TOP01120"])
    for branch in ("TOP01130", "TOP01120"):
      served = subprocess.check_output(["git", "--git-dir", self.public, "show", f"gh-pages:{branch}"], env=self.env)
      self.assertEqual(served, mi.make_installer(generic(), self.public_url, branch))  # clones from the public repo
    generic_served = subprocess.check_output(["git", "--git-dir", self.public, "show", "gh-pages:installer_openpilot"],
                                             env=self.env)
    self.assertEqual(generic_served, generic())
    self.assertEqual(self.git("-C", self.repo, "for-each-ref", "refs/top-mirror/").strip(), "")  # scratch refs gone

  def test_another_mirror_running(self):
    # TOP (B-96): it used and deleted the whole of refs/top-mirror/, another run's refs in the middle of its run too
    self.assertEqual(self.publish_generic().returncode, 0)
    theirs = "refs/top-mirror/tmp.another-run/TOP01120"
    self.git("-C", self.repo, "update-ref", theirs, self.heads["TOP01120"])
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.git("-C", self.repo, "for-each-ref", "--format=%(refname)", "refs/top-mirror/").split(), [theirs])

  def test_a_new_build_replaces_the_public_branch(self):
    self.assertEqual(self.publish_generic().returncode, 0)
    self.assertEqual(self.mirror("TOP01120").returncode, 0)
    rebuilt = self.push_release("TOP01120", ", again")
    proc = self.mirror("TOP01120")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.public_branches()["TOP01120"], rebuilt)
    self.assertIn("already has", proc.stdout)  # same installer: nothing to change on gh-pages

  def test_a_future_branch_name(self):
    self.assertEqual(self.publish_generic().returncode, 0)
    self.push_release("TOP99999")
    proc = self.mirror("TOP99999")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn("TOP99999", self.public_branches())
    served = subprocess.check_output(["git", "--git-dir", self.public, "show", "gh-pages:TOP99999"], env=self.env)
    self.assertEqual(served, mi.make_installer(generic(), self.public_url, "TOP99999"))

  def test_what_isnt_a_release(self):
    # FROM's branch overwritten with something else (a development branch pushed under its name): it went out as it was
    self.assertEqual(self.publish_generic().returncode, 0)
    for message, files, why in (("work", {"README.md": b"x"}, "no prebuilt file"), ("Update to T.O.P v1", {"README.md": b"x"}, "no prebuilt file"),
                                ("work", {"prebuilt": b""}, "its title is 'work'"),
                                # another version's release
                                ("Update to T.O.P v0.11.3.0 DEV. - 2026.12.10", {"prebuilt": b""}, "its version is v0.11.3.0, whose branch is TOP01130")):
      with self.subTest(message=message, files=files):
        self.push_files("TOP01120", message, files)
        proc = self.mirror("TOP01130", "TOP01120")
        self.assertEqual(proc.returncode, 1)
        self.assertIn(why, proc.stderr)
        self.assertIn("TOP01120 isn't a release that can go to", proc.stderr)
        self.assertEqual(self.public_branches(), {})
    self.assertEqual(self.git("-C", self.repo, "for-each-ref", "refs/top-mirror/", "refs/top-check/").strip(), "")

  def test_not_over_what_isnt_a_release(self):
    # a branch of the public repo by that name that isn't a release: not overwritten
    self.assertEqual(self.publish_generic().returncode, 0)
    theirs = self.push_files("TOP01130", "someone's work", {"README.md": b"x"}, self.public)
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("not overwriting it", proc.stderr)
    self.assertEqual(self.public_branches(), {"TOP01130": theirs})

  def test_changed_meanwhile(self):
    # someone pushes to the public repo between the checks and the push: it isn't overwritten, and nothing else lands. It was, unseen
    self.assertEqual(self.publish_generic().returncode, 0)
    self.push_model_list()
    git, bin_dir = shutil.which("git", path=self.env["PATH"]), os.path.join(self.tmp, "bin")
    os.makedirs(bin_dir)
    meanwhile = os.path.join(self.tmp, "meanwhile")
    with open(os.path.join(bin_dir, "git"), "w") as f:
      f.write(f'#!/bin/bash\n[[ " $* " != *" push --atomic "* ]] || bash "{meanwhile}" >&2\nexec "{git}" "$@"\n')
    os.chmod(os.path.join(bin_dir, "git"), 0o755)
    env = {**self.env, "PATH": bin_dir + os.pathsep + self.env["PATH"]}
    script = os.path.join(self.repo, "tools", "release", "mirror_release.sh")
    for there in (False, True):
      for branch in ("TOP01130", "models"):
        with self.subTest(branch=branch, there=there):
          if there:
            self.push_files(branch, "Update to T.O.P v0.11.3.0 DEV. older", {"prebuilt": b""}, self.public)
          theirs = self.push_files("theirs", f"their work {branch} {there}", {"README.md": b"x"})
          with open(meanwhile, "w") as f:
            f.write(f'"{git}" -C "{self.repo}" push -q -f "{self.public}" {theirs}:refs/heads/{branch}\n')
          proc = subprocess.run(["bash", script, self.test_url, self.public_url, "TOP01130"], env=env, capture_output=True, text=True)
          self.assertNotEqual(proc.returncode, 0)
          self.assertIn("stale info", proc.stderr)
          self.assertEqual(self.public_branches(), {branch: theirs})
          self.git("--git-dir", self.public, "update-ref", "-d", f"refs/heads/{branch}")

  def push_model_list(self, data: bytes | None = None, name: str = "driving_models.json") -> str:
    if data is None:
      with open(os.path.join(BASEDIR, "top", "selfdrive", "modeld", "driving_models.json"), "rb") as f:
        data = f.read()
    return self.push_files("models", "driving model list", {name: data})

  def test_a_model_list_that_cant_be_used(self):
    # as devices check it: they'd take none of it, or leave an entry out, and nobody would know
    self.assertEqual(self.publish_generic().returncode, 0)
    entry = {"id": "a", "name": "A", "generation": 1, "sha256": "0" * 64, "size": 5, "urls": ["https://x/y"]}
    for how, why in (({"name": "README.md"}, "not JSON"), ({"data": b""}, "not JSON"), ({"data": b"<html>"}, "not JSON"),
                     ({"data": b"[]"}, "not a model list"), ({"data": b'{"models": []}'}, "no model in it"),
                     ({"data": json.dumps({"models": [entry]}).encode() + b" " * MAX_MANIFEST_BYTES}, f"over {MAX_MANIFEST_BYTES} bytes"),
                     ({"data": json.dumps({"models": [entry, {**entry, "id": "b", "name": "B", "sha256": "0"}]}).encode()}, "entry 2 isn't a model"),
                     ({"data": json.dumps({"models": [entry, {**entry, "id": "b"}]}).encode()}, "entry 2's name is another's too: A")):
      with self.subTest(**how):
        self.push_model_list(**cast(Any, how))
        proc = self.mirror("TOP01130")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("no driving model list that can be used", proc.stderr)
        self.assertIn(why, proc.stderr)
        self.assertEqual(self.public_branches(), {})

  def test_a_model_list_that_takes_them_all_away(self):
    # a generation's all gone: the devices of its version, which may not be this one, would have no model left to pick
    self.assertEqual(self.publish_generic().returncode, 0)
    entry = {"id": "a", "name": "A", "generation": GENERATION, "sha256": "0" * 64, "size": 5, "urls": ["https://x/y"]}
    ours, others = (json.dumps({"models": [e]}).encode() for e in (entry, {**entry, "generation": GENERATION + 1}))
    theirs = self.push_files("models", "driving model list", {"driving_models.json": ours}, self.public)
    self.push_model_list(others)
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 1)
    self.assertIn(f"no model of generation {GENERATION} any more", proc.stderr)
    self.assertEqual(self.public_branches(), {"models": theirs})
    both = json.dumps({"models": [entry, {**entry, "id": "b", "name": "B", "generation": GENERATION + 1}]}).encode()
    theirs = self.push_files("models", "driving model list", {"driving_models.json": both}, self.public)
    self.push_model_list(ours)
    proc = self.mirror()
    self.assertEqual(proc.returncode, 1)
    self.assertIn(f"no model of generation {GENERATION + 1} any more", proc.stderr)
    self.assertEqual(self.public_branches(), {"models": theirs})
    # with none to lose it goes: a new generation's first release, no list there, or nothing a device can read
    # too long a list isn't read by devices either, and this doesn't read all of it
    long = {"driving_models.json": ours + b" " * MAX_MANIFEST_BYTES}
    for there in (None, {"driving_models.json": others}, {"driving_models.json": b"<html>"}, {"README.md": b"x"}, long):
      with self.subTest(there=there):
        self.git("--git-dir", self.public, "update-ref", "-d", "refs/heads/models")
        if there is not None:
          self.push_files("models", "driving model list", there, self.public)
        models = self.push_model_list(others)
        proc = self.mirror()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("0 for this modeld", proc.stdout)
        self.assertEqual(self.public_branches(), {"models": models})
    self.assertEqual(self.git("-C", self.repo, "for-each-ref", "refs/top-mirror/").strip(), "")

  def test_the_model_list_goes_along(self):
    # devices fetch the driving model list from the repo they were installed from (top/selfdrive/modeld)
    self.assertEqual(self.publish_generic().returncode, 0)
    models = self.push_model_list()
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    branches = self.public_branches()
    self.assertEqual(branches["models"], models)
    self.assertRegex(proc.stdout, r"models: \w+ \(driving model list, \d+ for this modeld")
    self.assertEqual(branches["TOP01130"], self.heads["TOP01130"])
    pages = self.git("--git-dir", self.public, "ls-tree", "--name-only", "gh-pages").split()
    self.assertNotIn("models", pages)  # the list isn't a release: no installer for it

  def test_a_model_list_that_cant_be_fetched(self):
    # TOP (B-92): taken for no model list, the branches went without it and nothing was said
    self.assertEqual(self.publish_generic().returncode, 0)
    self.push_model_list()
    break_branch(self.test_repo, "models", self.env)
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("can't be fetched", proc.stderr)
    self.assertEqual(self.public_branches(), {})

  def test_only_the_model_list(self):
    models = self.push_model_list()
    proc = self.mirror()  # no generic installer needed, no branch or installer pushed
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.public_branches(), {"models": models})

  def push_tw_limits(self, data: bytes | None = None, days: int = 0, name: str = "tw_limits.json.gz") -> str:
    """the test repo's tw-limits branch, its data days old"""
    if data is None:
      date = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
      data = gzip.compress(json.dumps({"version": 1, "provincial": whole(date, count=11524)}).encode())
    return self.push_files("tw-limits", "speed limits", {name: data})

  def test_the_speed_limits_go_along(self):
    # 省道's speed limits (top/mapd/tw_limits), read by devices from the repo they were installed from too
    self.assertEqual(self.publish_generic().returncode, 0)
    models, limits = self.push_model_list(), self.push_tw_limits()
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    branches = self.public_branches()
    self.assertEqual({b: branches[b] for b in ("models", "tw-limits", "TOP01130")},
                     {"models": models, "tw-limits": limits, "TOP01130": self.heads["TOP01130"]})
    self.assertIn(f"{datetime.date.today().isoformat()}, 11524 signs)", proc.stdout)
    self.assertNotIn("tw-limits", self.git("--git-dir", self.public, "ls-tree", "--name-only", "gh-pages").split())
    # newer ones alone, over the public repo's, whatever it had
    limits = self.push_tw_limits(days=1)
    proc = self.mirror()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.public_branches(), {**branches, "tw-limits": limits})

  def test_only_the_speed_limits(self):
    limits = self.push_tw_limits(days=60)
    proc = self.mirror()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.public_branches(), {"tw-limits": limits})
    self.assertNotIn("days old", proc.stdout)

  def test_old_speed_limits(self):
    # published all the same, but it says that they're old
    limits = self.push_tw_limits(days=61)
    proc = self.mirror()
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn("61 days old", proc.stdout)
    self.assertEqual(self.public_branches(), {"tw-limits": limits})

  def test_speed_limits_that_cant_be_read(self):
    self.assertEqual(self.publish_generic().returncode, 0)
    for how in ({"name": "README.md"}, {"data": b""}, {"data": b"<html>"}, {"data": gzip.compress(b"{}")},
                {"data": gzip.compress(b'{"version": 1, "provincial": {"count": 0}}')},
                {"data": gzip.compress(json.dumps({"version": 1, "provincial": whole("2099-01-01")}).encode())}):  # as devices check it
      with self.subTest(**how):
        self.push_tw_limits(**cast(Any, how))
        proc = self.mirror("TOP01130")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("no speed limits that can be used", proc.stderr)
        self.assertEqual(self.public_branches(), {})

  def test_speed_limits_that_cant_be_fetched(self):
    self.assertEqual(self.publish_generic().returncode, 0)
    self.push_model_list()
    self.push_tw_limits()
    break_branch(self.test_repo, "tw-limits", self.env)
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("tw-limits branch that can't be fetched", proc.stderr)
    self.assertEqual(self.public_branches(), {})

  def test_no_data_branch_and_no_branch(self):
    proc = self.mirror()
    self.assertEqual(proc.returncode, 1)
    self.assertIn("none of the data branches (models tw-limits)", proc.stderr)
    self.assertEqual(self.public_branches(), {})

  def test_data_branches_arent_release_branches(self):
    self.push_model_list()
    self.push_tw_limits()
    for branch in ("models", "tw-limits"):
      proc = self.mirror(branch)
      self.assertEqual(proc.returncode, 1)
      self.assertIn("not a release branch", proc.stderr)
      self.assertEqual(self.public_branches(), {})

  def test_names_that_arent_release_branches(self):
    # TOP (B-94): the names remote_release.sh push refuses, refused here too: it force-pushes them to the public repo
    self.assertEqual(self.publish_generic().returncode, 0)
    for branch in ("main-0.11.3-dev", "release3", ".nojekyll", "gh-pages", "a" * 73):
      with self.subTest(branch):
        proc = self.mirror("TOP01130", branch)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not a release branch name", proc.stderr)
        self.assertEqual(self.public_branches(), {})

  def test_nothing_is_pushed_when_a_branch_is_missing(self):
    self.assertEqual(self.publish_generic().returncode, 0)
    proc = self.mirror("TOP01130", "TOP09999")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("doesn't have all of", proc.stderr)
    self.assertEqual(self.public_branches(), {})

  def test_nothing_is_pushed_when_the_installers_cant_be_made(self):
    # TOP (B-89): the branches went first, alone: when the installers then failed, the public branches were new and
    # their installers missing (or the old ones)
    self.assertEqual(self.publish_generic().returncode, 0)
    proc = self.run_script("mirror_release.sh", self.test_url, self.public, "TOP01130")  # the installer can't clone it
    self.assertEqual(proc.returncode, 1)
    self.assertIn("not a GitHub repo", proc.stderr)
    self.assertEqual(self.public_branches(), {})

  def test_nothing_is_pushed_without_a_git_identity(self):
    # gh-pages' commit needs one: it failed after the branches had gone
    self.assertEqual(self.publish_generic().returncode, 0)
    with open(self.env["GIT_CONFIG_GLOBAL"], "a") as f:
      f.write("[user]\n\tuseConfigOnly = true\n")
    env = {k: v for k, v in self.env.items() if not k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))}
    path = os.path.join(self.repo, "tools", "release", "mirror_release.sh")
    proc = subprocess.run(["bash", path, self.test_url, self.public_url, "TOP01130"], env=env, capture_output=True, text=True)
    self.assertEqual(proc.returncode, 1)
    self.assertIn("no git identity", proc.stderr)
    self.assertEqual(self.public_branches(), {})

  def test_all_or_nothing(self):
    # the public repo refuses gh-pages' update: the branches don't land either (one atomic push)
    self.assertEqual(self.publish_generic().returncode, 0)
    hook = os.path.join(self.public, "hooks", "update")
    with open(hook, "w") as f:
      f.write('#!/bin/sh\n[ "$1" != refs/heads/gh-pages ]\n')
    os.chmod(hook, 0o755)
    proc = self.mirror("TOP01130", "TOP01120")
    self.assertNotEqual(proc.returncode, 0)
    self.assertEqual(self.public_branches(), {})

  def test_nothing_is_pushed_without_a_generic_installer(self):
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("no generic installer", proc.stderr)
    self.assertEqual(self.public_branches(), {})


if __name__ == "__main__":
  unittest.main()
