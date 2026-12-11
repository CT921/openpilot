"""TOP: tools/release/make_installer.py fills the repo and branch into the generic installer_openpilot"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

from openpilot.common.basedir import BASEDIR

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


def read(*path: str) -> str:
  with open(os.path.join(*path)) as f:
    return f.read()


def generic() -> bytes:
  return (mi.ELF_MAGIC + b"\0head\0" + mi.placeholder(mi.GENERIC_REPO) + b"\0" +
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
    for repo in ("git@github.com:test-owner/openpilot.git", "git@github.com:test-owner/openpilot", TOP_REPO):
      with self.subTest(repo):
        self.assertEqual(mi.clone_url(repo), TOP_REPO)
        self.assertIn(TOP_REPO.encode() + b"?", mi.make_installer(generic(), repo, "TOP01130"))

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
    self.repo = os.path.join(self.tmp, "repo")
    self.env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    self.git("init", "-q", "--bare", self.remote)
    self.git("init", "-q", self.repo)
    self.git("-C", self.repo, "remote", "add", "origin", self.remote)
    os.makedirs(os.path.join(self.repo, "tools", "release"))
    for script in ("publish_installers.sh", "make_installer.py"):
      shutil.copy(os.path.join(BASEDIR, "tools", "release", script), os.path.join(self.repo, "tools", "release"))
    self.generic = os.path.join(self.tmp, "installer_openpilot")
    with open(self.generic, "wb") as f:
      f.write(generic())

  def git(self, *args: str) -> str:
    return subprocess.check_output(["git", *args], env=self.env, text=True)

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

    proc = self.publish(self.remote, "TOP01120")  # by URL, as remote_release.sh passes PUSH_REMOTE
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(set(self.pages()), {".nojekyll", "installer_openpilot", "TOP01130", "TOP01120"})
    self.assertEqual(self.served("TOP01120"), mi.make_installer(generic(), self.remote, "TOP01120"))
    self.assertEqual(self.served("TOP01130"), mi.make_installer(generic(), self.remote, "TOP01130"))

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

  def test_refuses_the_generic_name_as_a_branch(self):
    proc = self.publish("-g", self.generic, "origin", "installer_openpilot")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("generic installer's name", proc.stderr)


@unittest.skipUnless(RELEASE_TOOLS, NO_RELEASE_TOOLS)
class TestMirrorRelease(unittest.TestCase):
  # tools/release/mirror_release.sh: branches tested on one repo (the test one) go to another (the public one) with installers
  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.tmp)
    self.env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    self.test_repo = os.path.join(self.tmp, "test.git")
    self.public = os.path.join(self.tmp, "public.git")
    self.repo = os.path.join(self.tmp, "home")
    for bare in (self.test_repo, self.public):
      self.git("init", "-q", "--bare", bare)
    self.git("init", "-q", self.repo)
    os.makedirs(os.path.join(self.repo, "tools", "release"))
    for script in ("mirror_release.sh", "publish_installers.sh", "make_installer.py"):
      shutil.copy(os.path.join(BASEDIR, "tools", "release", script), os.path.join(self.repo, "tools", "release"))
    # the test repo: two release branches, and gh-pages with the generic installer (pushed by remote_release.sh)
    self.heads = {}
    for branch in ("TOP01130", "TOP01120"):
      self.git("-C", self.repo, "commit", "-q", "--allow-empty", "-m", f"Update to {branch}")
      self.heads[branch] = self.git("-C", self.repo, "rev-parse", "HEAD").strip()
      self.git("-C", self.repo, "push", "-q", self.test_repo, f"HEAD:refs/heads/{branch}")
    generic_path = os.path.join(self.tmp, "installer_openpilot")
    with open(generic_path, "wb") as f:
      f.write(generic())
    self.publish_generic = lambda: self.run_script("publish_installers.sh", "-g", generic_path, self.test_repo, "TOP01130")

  def git(self, *args: str) -> str:
    return subprocess.check_output(["git", *args], env=self.env, text=True)

  def run_script(self, script: str, *args: str) -> subprocess.CompletedProcess:
    path = os.path.join(self.repo, "tools", "release", script)
    return subprocess.run(["bash", path, *args], env=self.env, capture_output=True, text=True)

  def mirror(self, *branches: str) -> subprocess.CompletedProcess:
    return self.run_script("mirror_release.sh", self.test_repo, self.public, *branches)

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
      self.assertEqual(served, mi.make_installer(generic(), self.public, branch))  # clones from the public repo
    generic_served = subprocess.check_output(["git", "--git-dir", self.public, "show", "gh-pages:installer_openpilot"],
                                             env=self.env)
    self.assertEqual(generic_served, generic())
    self.assertEqual(self.git("-C", self.repo, "for-each-ref", "refs/top-mirror/").strip(), "")  # scratch refs gone

  def test_a_new_build_replaces_the_public_branch(self):
    self.assertEqual(self.publish_generic().returncode, 0)
    self.assertEqual(self.mirror("TOP01120").returncode, 0)
    self.git("-C", self.repo, "commit", "-q", "--allow-empty", "-m", "Update to TOP01120, again")
    rebuilt = self.git("-C", self.repo, "rev-parse", "HEAD").strip()
    self.git("-C", self.repo, "push", "-q", "-f", self.test_repo, "HEAD:refs/heads/TOP01120")
    proc = self.mirror("TOP01120")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.public_branches()["TOP01120"], rebuilt)
    self.assertIn("already has", proc.stdout)  # same installer: nothing to change on gh-pages

  def test_a_future_branch_name(self):
    self.assertEqual(self.publish_generic().returncode, 0)
    self.git("-C", self.repo, "push", "-q", self.test_repo, "HEAD:refs/heads/TOP99999")
    proc = self.mirror("TOP99999")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertIn("TOP99999", self.public_branches())
    served = subprocess.check_output(["git", "--git-dir", self.public, "show", "gh-pages:TOP99999"], env=self.env)
    self.assertEqual(served, mi.make_installer(generic(), self.public, "TOP99999"))

  def push_model_list(self) -> str:
    tree = subprocess.check_output(["git", "-C", self.repo, "mktree"], input="", env=self.env, text=True).strip()
    commit = self.git("-C", self.repo, "commit-tree", tree, "-m", "driving model list").strip()
    self.git("-C", self.repo, "push", "-q", self.test_repo, f"{commit}:refs/heads/models")
    return commit

  def test_the_model_list_goes_along(self):
    # devices fetch the driving model list from the repo they were installed from (top/selfdrive/modeld)
    self.assertEqual(self.publish_generic().returncode, 0)
    models = self.push_model_list()
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 0, proc.stderr)
    branches = self.public_branches()
    self.assertEqual(branches["models"], models)
    self.assertEqual(branches["TOP01130"], self.heads["TOP01130"])
    pages = self.git("--git-dir", self.public, "ls-tree", "--name-only", "gh-pages").split()
    self.assertNotIn("models", pages)  # the list isn't a release: no installer for it

  def test_only_the_model_list(self):
    models = self.push_model_list()
    proc = self.mirror()  # no generic installer needed, no branch or installer pushed
    self.assertEqual(proc.returncode, 0, proc.stderr)
    self.assertEqual(self.public_branches(), {"models": models})

  def test_no_model_list_and_no_branch(self):
    proc = self.mirror()
    self.assertEqual(proc.returncode, 1)
    self.assertIn("no models branch", proc.stderr)
    self.assertEqual(self.public_branches(), {})

  def test_models_is_not_a_release_branch(self):
    self.push_model_list()
    proc = self.mirror("models")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("not a release branch", proc.stderr)
    self.assertEqual(self.public_branches(), {})

  def test_nothing_is_pushed_when_a_branch_is_missing(self):
    self.assertEqual(self.publish_generic().returncode, 0)
    proc = self.mirror("TOP01130", "TOP09999")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("doesn't have all of", proc.stderr)
    self.assertEqual(self.public_branches(), {})

  def test_nothing_is_pushed_without_a_generic_installer(self):
    proc = self.mirror("TOP01130")
    self.assertEqual(proc.returncode, 1)
    self.assertIn("no generic installer", proc.stderr)
    self.assertEqual(self.public_branches(), {})


if __name__ == "__main__":
  unittest.main()
