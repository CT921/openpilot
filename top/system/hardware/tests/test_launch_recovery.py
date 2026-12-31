import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from openpilot.common import time_helpers
from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase

LAUNCH = Path(BASEDIR) / "launch_chffrplus.sh"
COMMIT_TIME = 1_800_000_000  # 2027-01-15
BOOT_TEXT_STARTS = "".join(re.findall(r"^BOOT_TEXT_STARTS=\d+\n", LAUNCH.read_text(), re.M))


def launch_text() -> str:
  return LAUNCH.read_text()


def launch_function(name: str) -> str:
  m = re.search(rf"^function {name} {{\n.*?^}}\n", launch_text(), re.M | re.S)
  assert m, name
  return m.group(0)


class TestClockFloor(OpenpilotTestCase):
  """TOP: a clock behind the checkout's last commit is moved up to it, never back"""

  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    t = Path(self.tmp.name)
    self.repo, self.bin, self.log, self.floor = t / "repo", t / "bin", t / "log", t / "clock_floor"
    self.repo.mkdir()
    self.bin.mkdir()
    env = {**os.environ, "GIT_COMMITTER_DATE": f"@{COMMIT_TIME} +0000", "GIT_AUTHOR_DATE": f"@{COMMIT_TIME} +0000",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
    subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=env)
    # date: FAKE_NOW for +%s, -s is recorded, the rest is the real one
    (self.bin / "date").write_text(f"""#!/bin/bash
case "$*" in
  "+%s") echo "$FAKE_NOW" ;;
  *-s*) echo "date $*" >> {self.log} ;;
  *) exec /bin/date "$@" ;;
esac
""")
    (self.bin / "sudo").write_text('#!/bin/bash\n"$@"\n')
    for f in self.bin.iterdir():
      f.chmod(0o755)

  def teardown_method(self):
    self.tmp.cleanup()

  def _run(self, now: int, repo: Path | None = None) -> str:
    script = f'CLOCK_FLOOR="{self.floor}"\n' + launch_function("clock_floor") + "clock_floor\n"
    env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "FAKE_NOW": str(now), "DIR": str(repo or self.repo)}
    subprocess.run(["bash", "-c", script], check=True, env=env, capture_output=True)
    return self.log.read_text() if self.log.exists() else ""

  def test_behind(self):
    # e.g. a comma three back from a power cut on its AGNOS image's time
    assert self._run(COMMIT_TIME - 128 * 86400) == f"date -u -s @{COMMIT_TIME + 1}\n"
    # noted for system_time_valid() (test_time_helpers.py): what the clock was set to, and the uptime
    floor, uptime = map(float, self.floor.read_text().split())
    assert floor == COMMIT_TIME + 1 and 0 <= time.clock_gettime(time.CLOCK_BOOTTIME) - uptime < 30

  def test_ahead_or_equal(self):
    assert self._run(COMMIT_TIME + 3600) == ""
    assert self._run(COMMIT_TIME) == ""
    assert not self.floor.exists()

  def test_clock_not_set(self):
    (self.bin / "sudo").write_text("#!/bin/bash\nexit 1\n")
    assert self._run(0) == "" and not self.floor.exists()

  def test_where_its_read(self):
    m = re.search(r"^CLOCK_FLOOR=(\S+)$", LAUNCH.read_text(), re.M)
    assert m and Path(m[1]) == time_helpers.CLOCK_FLOOR

  def test_no_git(self):
    assert self._run(0, repo=Path(self.tmp.name) / "nowhere") == ""


class TestBuildRecovery(OpenpilotTestCase):
  """TOP: a build cut by a power cut doesn't leave partly written SCons cache files for the next one"""

  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    t = Path(self.tmp.name)
    self.dir, self.cache, self.marker, self.manager = t / "op", t / "scons_cache", t / "top_build.interrupted", t / "manager"
    for d in (self.dir, self.cache / "ab", self.manager):
      d.mkdir(parents=True)

  def teardown_method(self):
    self.tmp.cleanup()

  def _build(self, build_py: str) -> None:
    """build_openpilot with build.py doing build_py"""
    (self.manager / "build.py").write_text("#!/bin/bash\n" + build_py + "\n")
    (self.manager / "build.py").chmod(0o755)
    fn = launch_function("build_openpilot")
    script = f'BUILD_MARKER="{self.marker}"\nSCONS_CACHE="{self.cache}"\n{fn}build_openpilot\n'
    subprocess.run(["bash", "-c", script], check=True, cwd=self.manager, env={**os.environ, "DIR": str(self.dir)},
                   capture_output=True)

  def _cache(self, name: str) -> Path:
    f = self.cache / "ab" / name
    f.write_text(name)
    return f

  def test_clean_build(self):
    old = self._cache("old")
    self._build(f'echo new > "{self.cache}/ab/new"')
    assert not self.marker.exists()
    assert old.exists() and (self.cache / "ab" / "new").exists()

  def test_power_cut_then_next_boot(self):
    old = self._cache("old")
    (self.dir / ".sconsign.dblite").write_text("x")
    time.sleep(0.05)
    # the build writes to the cache, then the power goes (build.py never returns 0)
    self._build(f'echo partial > "{self.cache}/ab/partial"; echo tmp > "{self.cache}/ab/x.tmp42"; exit 1')
    assert self.marker.exists()
    # next boot: what it wrote goes, with SCons's record of the tree; the older cache stays
    self._build("[ ! -e ../op/.sconsign.dblite ] || exit 1")
    assert old.exists()
    assert not (self.cache / "ab" / "partial").exists() and not (self.cache / "ab" / "x.tmp42").exists()
    assert not (self.dir / ".sconsign.dblite").exists()
    assert not self.marker.exists()

  def test_failed_build_keeps_the_marker(self):
    # a build that fails is cleaned up the same way at the next boot
    self._build("exit 1")
    assert self.marker.exists()

  def test_clock_went_back(self):
    # a marker from the future: no telling which cache files are newer, all of them go
    old = self._cache("old")
    self.marker.touch()
    future = self.marker.stat().st_mtime + 3600
    os.utime(self.marker, (future, future))
    self._build("exit 0")
    assert not old.exists()
    assert not self.marker.exists()


POINTER = "version https://git-lfs.github.com/spec/v1\noid sha256:{}\nsize 2048\n".format("0" * 64)
GETENT = "getent hosts huggingface.co"
DOWNLOADING = "First start of this version: downloading its models and fonts, up to 1 GB"
NO_NETWORK = "No network. Turn on a Wi-Fi or phone hotspot this device knows, to download this version's models and fonts"
NO_WIFI = "The Wi-Fi didn't start. Unplug the device, wait at least a minute, then plug it in again"
WIFI_UP = "function wait_wifi_start { :; }\n"  # TestWaitWifiStart has the real one


class TestFetchLfs(OpenpilotTestCase):
  """TOP: LFS files an older updater's stock git-lfs left as pointers (.lfsconfig's fetchexclude) are fetched before the build"""

  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    t = Path(self.tmp.name)
    self.dir, self.bin, self.log = t / "op", t / "bin", t / "log"
    (self.dir / "tools").mkdir(parents=True)
    self.bin.mkdir()
    subprocess.run(["git", "init", "-q", str(self.dir)], check=True)
    (self.dir / ".gitattributes").write_text("*.onnx filter=lfs diff=lfs merge=lfs -text\n")
    self.model, self.small = self.dir / "model.onnx", self.dir / "small.onnx"
    self.model.write_bytes(os.urandom(2048))
    self.small.write_bytes(b"a real file under 1 KiB")
    (self.dir / "notes.txt").write_text(POINTER)  # not an LFS file, whatever it says
    subprocess.run(["git", "-C", str(self.dir), "-c", "filter.lfs.process=", "-c", "filter.lfs.clean=", "-c", "filter.lfs.required=false",
                    "add", "-A"], check=True)
    (self.bin / "sleep").write_text(f'#!/bin/bash\necho "sleep $*" >> {self.log}\n')
    (self.bin / "sleep").chmod(0o755)

  def teardown_method(self):
    self.tmp.cleanup()

  def _fetch(self, fails: int = 0, offline: int = 0, wlan: bool = True, no_answer: int = 0, answer_s: int = 0,
             has_curl: bool = True, up_at: int = 0) -> list[str]:
    """fetch_lfs with the bucket's host not resolving the first `offline` times (but the `up_at`th), not answering the first `no_answer` times it does (after
    `answer_s` s) and tools/lfs.sh failing the first
    `fails` pulls (a traceback on stderr), then filling in model.onnx. Its output in self.out, what the screen said in self.screen"""
    lfs_sh = self.dir / "tools/lfs.sh"
    lfs_sh.write_text(f"""#!/bin/bash
echo "lfs.sh $*" >> {self.log}
echo "fetching model.onnx"
[ "$(grep -c '^lfs.sh' {self.log})" -gt {fails} ] || {{ printf 'Traceback (most recent call last):\\n  File "lfs.py"\\nURLError: no network\\n' >&2; exit 1; }}
head -c 2048 /dev/urandom > {self.model}
""")
    lfs_sh.chmod(0o755)
    getent = self.bin / "getent"
    getent.write_text(f'#!/bin/bash\necho "getent $*" >> {self.log}\nn=$(grep -c \'^getent\' {self.log})\n[ "$n" -gt {offline} ] || [ "$n" -eq {up_at} ]\n')
    getent.chmod(0o755)
    asked = Path(self.tmp.name) / "asked"
    curl = self.bin / "curl"
    curl.write_text(f'#!/bin/bash\necho "$*" >> {asked}\n[ "$(grep -c . {asked})" -gt {no_answer} ] || {{ /bin/sleep {answer_s}; exit 28; }}\n')
    curl.chmod(0o755)
    text = launch_text()
    limits = re.findall(r"^LFS_(?:HOST|TRIES|ANYWAY_S)=.*\n", text, re.M)
    assert len(limits) == 3
    wlan0 = Path(self.tmp.name) / "wlan0"
    if wlan:
      wlan0.touch()
    screen = Path(self.tmp.name) / "screen"
    functions = "".join(launch_function(f) for f in ("lfs_pointers_left", "lfs_host_answers", "lfs_pull", "fetch_lfs"))
    functions = functions.replace("/sys/class/net/wlan0", str(wlan0))
    functions = functions if has_curl else functions.replace("command -v curl", "command -v no_such_curl")
    script = f"""{"".join(limits)}{functions}
function boot_text {{ [ "$(tail -n 1 {screen} 2> /dev/null)" = "$1" ] || echo "$1" >> {screen}; }}
function boot_text_stop {{ echo "stop" >> {screen}; }}
fetch_lfs
"""
    proc = subprocess.run(["bash", "-c", script], check=True, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "DIR": str(self.dir)})
    self.out = proc.stdout + proc.stderr
    self.screen = screen.read_text().splitlines() if screen.exists() else []
    self.asked = asked.read_text().splitlines() if asked.exists() else []
    return self.log.read_text().splitlines() if self.log.exists() else []

  def test_nothing_left(self):
    # an LFS file under 1 KiB that isn't a pointer, and a pointer-looking file that isn't an LFS file
    assert self._fetch() == [] and self.screen == []

  def test_pointer_fetched(self):
    self.model.write_text(POINTER)
    assert self._fetch() == [GETENT, "lfs.sh pull"]
    assert "waiting for the network" not in self.out and self.screen == [DOWNLOADING, "stop"]
    assert self.model.stat().st_size == 2048

  def test_retries(self):
    self.model.write_text(POINTER)
    assert self._fetch(fails=2) == [GETENT, "lfs.sh pull", "sleep 10"] * 2 + [GETENT, "lfs.sh pull"]
    assert self.model.stat().st_size == 2048

  def test_gives_up(self):
    # with a network, but a file that can't be had: on to the build, which says what's missing
    self.model.write_text(POINTER)
    assert self._fetch(fails=99) == [GETENT, "lfs.sh pull", "sleep 10"] * 10
    assert self.screen == [DOWNLOADING, "stop"] and "the build will fail" in self.out

  def test_waits_for_the_network(self):
    # the first boot after an install: Wi-Fi comes up a few seconds after the launch
    self.model.write_text(POINTER)
    assert self._fetch(offline=5) == [GETENT, "sleep 1"] * 5 + [GETENT, "lfs.sh pull"]
    assert self.out.count("waiting for the network") == 1 and self.screen == [DOWNLOADING, "stop"]
    assert self.model.stat().st_size == 2048

  def test_no_network_for_long(self):
    # it went on to a build that can't work after a minute: it says what to do, and goes on when there's a network
    self.model.write_text(POINTER)
    log = self._fetch(offline=300, fails=3)
    pulls = [log[:i].count("sleep 1") + 1 for i, line in enumerate(log) if line == "lfs.sh pull"]
    assert log.count("sleep 1") == 300 and pulls == [15, 135, 255, 301]  # anyway, now and then
    assert self.screen == [DOWNLOADING, NO_NETWORK, DOWNLOADING, "stop"]
    assert self.model.stat().st_size == 2048 and "the build will fail" not in self.out

  def test_names_resolve_without_a_network(self):
    # a hotspot whose data is off, Wi-Fi that wants a sign-in: it took that for a network, and gave up after 10 pulls that couldn't work
    self.model.write_text(POINTER)
    log = self._fetch(no_answer=40, fails=1)
    assert log.count("sleep 1") == 40 and log.count("lfs.sh pull") == 2 and "sleep 10" not in log
    assert self.screen == [DOWNLOADING, NO_NETWORK, DOWNLOADING, "stop"] and self.model.stat().st_size == 2048
    assert all("https://huggingface.co" in a and "--max-time" in a for a in self.asked) and "the build will fail" not in self.out
    # the time it's waited for an answer counts: 15 s after the start it says so, not after 15 tries of 10 s
    self.model.write_text(POINTER)
    for f in (self.log, Path(self.tmp.name) / "asked", Path(self.tmp.name) / "screen"):
      f.unlink()
    log = self._fetch(no_answer=6, fails=1, answer_s=2)
    assert 4 <= log.index("lfs.sh pull") // 2 <= 5 and self.screen == [DOWNLOADING, NO_NETWORK, DOWNLOADING, "stop"], log

  def test_only_curl_fails(self):
    # its server doesn't answer curl (a proxy, its certificates), the pull works: it waited for good
    self.model.write_text(POINTER)
    log = self._fetch(no_answer=9999, fails=1)
    assert log.count("sleep 1") == 134 and log.count("lfs.sh pull") == 2 and self.screen == [DOWNLOADING, NO_NETWORK, "stop"]
    assert self.model.stat().st_size == 2048 and "the build will fail" not in self.out

  def test_network_there_for_a_moment(self):
    # gone again: the wait starts over, the pull that's tried anyway too (it was 2 min after the last one)
    self.model.write_text(POINTER)
    log = self._fetch(offline=9999, up_at=20, fails=2)
    pulls = [log[:i].count("sleep 1") for i, line in enumerate(log) if line == "lfs.sh pull"]
    assert pulls == [14, 19, 19 + 14] and log.count("sleep 10") == 1 and self.model.stat().st_size == 2048

  def test_no_curl(self):
    # as before then: a name that resolves is a network
    self.model.write_text(POINTER)
    assert self._fetch(no_answer=99, has_curl=False) == [GETENT, "lfs.sh pull"] and not self.asked

  def test_kept_files_need_no_network(self):
    # back on a version it had: .git/lfs has them
    self.model.write_text(POINTER)
    log = self._fetch(offline=9999)
    assert log == [GETENT, "sleep 1"] * 14 + [GETENT, "lfs.sh pull"] and self.screen == [DOWNLOADING, "stop"]
    assert self.model.stat().st_size == 2048

  def test_wifi_chip_stuck(self):
    self.model.write_text(POINTER)
    self._fetch(offline=100, fails=1, wlan=False)
    assert self.screen == [DOWNLOADING, NO_NETWORK, NO_WIFI, DOWNLOADING, "stop"]

  def test_texts_are_translated(self):
    texts = set(re.findall(r'boot_text "([^"$]+)"', launch_text()))
    assert texts == {DOWNLOADING, NO_NETWORK, NO_WIFI}
    spinner = (Path(BASEDIR) / "openpilot/system/ui/spinner.py").read_text()
    assert texts == set(re.findall(r'tr_noop\("([^"]+)"\)', spinner.split("LAUNCH_TEXTS = (")[1].split("\n)")[0]))

  def test_shows_the_errors_last_line(self):
    # lfs.py's traceback on a failed pull: its last line only; what it prints on stdout as it is
    self.model.write_text(POINTER)
    self._fetch(fails=1)
    assert self.out.count("URLError: no network") == 1
    assert "Traceback" not in self.out and "lfs.py" not in self.out
    assert self.out.count("fetching model.onnx") == 2

  def test_many_pointers_no_sigpipe(self):
    # grep -q stops at the first pointer: the grep -l still writing gets SIGPIPE, and xargs said so on the screen
    for i in range(3000):
      (self.dir / f"m{i}.onnx").write_text(POINTER)
    subprocess.run(["git", "-C", str(self.dir), "-c", "filter.lfs.process=", "-c", "filter.lfs.clean=", "-c", "filter.lfs.required=false",
                    "add", "-A"], check=True)
    proc = subprocess.run(["bash", "-c", launch_function("lfs_pointers_left") + "lfs_pointers_left\n"], capture_output=True, text=True,
                          env={**os.environ, "DIR": str(self.dir)})
    assert proc.returncode == 0 and proc.stderr == ""

  def test_deleted_lfs_file(self):
    self.model.unlink()
    assert self._fetch() == []

  def test_no_lfs_files(self):
    # a release branch
    (self.dir / ".gitattributes").write_text("")
    self.model.write_text(POINTER)
    assert self._fetch() == []


class TestKnownHardware(OpenpilotTestCase):
  """TOP (as StarPilot): this branch's AGNOS goes only on a comma three, 3X or four, any other device keeps its own"""

  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    t = Path(self.tmp.name)
    self.dir, self.bin, self.log = t / "op", t / "bin", t / "log"
    agnos_py = self.dir / "openpilot/common/hardware/comma/agnos.py"
    agnos_py.parent.mkdir(parents=True)
    self.bin.mkdir()
    # agnos.py --verify: not flashed yet, so the updater runs
    agnos_py.write_text(f'#!/bin/bash\necho "agnos.py $*" >> {self.log}\nexit 1\n')
    (self.bin / "sudo").write_text(f'#!/bin/bash\necho "sudo $*" >> {self.log}\n')
    for f in (agnos_py, self.bin / "sudo"):
      f.chmod(0o755)

  def teardown_method(self):
    self.tmp.cleanup()

  def _boot(self, model: str | None, installed: str = "20.6", wanted: str = "20.8", verified: bool = False,
            reboot_ok: bool = True) -> tuple[str, str]:
    t = Path(self.tmp.name)
    (t / "VERSION").write_text(installed)
    if model is not None:
      (t / "model").write_bytes(model.encode() + b"\0")
    agnos_py = self.dir / "openpilot/common/hardware/comma/agnos.py"
    agnos_py.write_text(f'#!/bin/bash\necho "agnos.py $*" >> {self.log}\nexit {0 if verified else 1}\n')
    fail = '[ "$1" = reboot ] && exit 1\n' if not reboot_ok else ""
    (self.bin / "sudo").write_text(f'#!/bin/bash\necho "sudo $*" >> {self.log}\n{fail}')
    (self.bin / "sleep").write_text(f'#!/bin/bash\necho "sleep $*" >> {self.log}\n')
    (self.bin / "sleep").chmod(0o755)
    script = "".join(launch_function(f) for f in ("device_model", "known_hardware", "agnos_reboot", "agnos_init")) + WIFI_UP
    script = script.replace("while true; do sleep 60; done", "return 0")
    script = script.replace("/sys/firmware/devicetree/base/model", str(t / "model")).replace("/VERSION", str(t / "VERSION"))
    script = script.replace("/data/", f"{t}/data/")
    script += f'function agnos_update {{ echo "agnos_update" >> {self.log}; }}\nagnos_init\n'
    env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "DIR": str(self.dir), "AGNOS_VERSION": wanted}
    # what launch does next: openpilot starts (no set -e there, agnos_init's status is unused)
    out = subprocess.run(["bash", "-c", script + "echo starting openpilot\n"], env=env, capture_output=True, text=True).stdout
    assert out.endswith("starting openpilot\n"), out
    return out, self.log.read_text() if self.log.exists() else ""

  def test_known(self):
    for model in ("comma tici", "comma tizi", "comma mici"):
      self.log.unlink(missing_ok=True)
      out, log = self._boot(model)
      assert "agnos.py --verify" in log and "agnos_update" in log, model
      assert "keeping AGNOS" not in out

  def test_unknown(self):
    for model in ("", "comma", "comma tici extra", "comma five", None):
      self.log.unlink(missing_ok=True)
      out, log = self._boot(model)
      assert "agnos.py" not in log and "agnos_update" not in log, model
      assert "keeping AGNOS 20.6" in out
      assert "sudo abctl --set_success" in log  # the rest of agnos_init still runs

  def test_same_version(self):
    out, log = self._boot("comma five", installed="20.8")
    assert "keeping AGNOS" not in out and "agnos.py" not in log

  def test_flashed_already(self):
    # the other slot has this AGNOS (verified): reboot into it, no flash
    _, log = self._boot("comma tici", verified=True)
    manifest = self.dir / "openpilot/system/hardware/comma/agnos.json"
    assert log.splitlines()[-2:] == [f"agnos.py --verify {manifest}", "sudo reboot"]
    assert "agnos_update" not in log

  def test_flashed_already_reboot_fails(self):
    # TOP (B-74): a reboot that failed went on to agnos_update, which flashed the whole AGNOS again
    out, log = self._boot("comma tici", verified=True, reboot_ok=False)
    assert "agnos_update" not in log
    assert log.splitlines()[-6:] == ["sudo reboot", "sleep 5"] * 3, log
    assert "couldn't reboot into AGNOS 20.8: starting openpilot on AGNOS 20.6" in out


class TestAgnosFlash(OpenpilotTestCase):
  """TOP: AGNOS flashed without a screen: retries wait longer and longer, a few times a boot, and never two flashes at once"""

  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    t = Path(self.tmp.name)
    self.bin, self.log, self.agnos_py = t / "bin", t / "log", t / "agnos.py"
    self.bin.mkdir()
    (t / "VERSION").write_text("20.6")
    (self.bin / "sudo").write_text(f'#!/bin/bash\necho "sudo $*" >> {self.log}\n')
    self.procs: list[subprocess.Popen] = []

  def teardown_method(self):
    for p in self.procs:
      p.kill()
      p.wait()
    self.tmp.cleanup()

  def _flash(self, failures: int, tries: int | str | None = None, reboot_ok: bool = True) -> list[str]:
    count = Path(self.tmp.name) / "count"
    count.unlink(missing_ok=True)
    self.log.unlink(missing_ok=True)
    self.args = Path(self.tmp.name) / "args"
    self.args.unlink(missing_ok=True)
    self.agnos_py.write_text(f"""#!/bin/bash
echo "$*" >> {self.args}
n=$(( $(cat {count} 2>/dev/null || echo 0) + 1 )); echo $n > {count}
[ $n -gt {failures} ]
""")
    self.agnos_py.chmod(0o755)
    (self.bin / "sleep").write_text(f'#!/bin/bash\necho "sleep $*" >> {self.log}\n')
    (self.bin / "sleep").chmod(0o755)
    fail = '[ "$1" = reboot ] && exit 1\n' if not reboot_ok else ""
    (self.bin / "sudo").write_text(f'#!/bin/bash\necho "sudo $*" >> {self.log}\n{fail}')
    (self.bin / "sudo").chmod(0o755)
    script = (WIFI_UP + launch_function("agnos_reboot") + launch_function("agnos_flash")).replace("while true; do sleep 60; done", "return 0")
    script = script.replace("/VERSION", str(Path(self.tmp.name) / "VERSION")) + "agnos_flash\n"
    env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "AGNOS_PY": str(self.agnos_py), "MANIFEST": "m.json"}
    env.pop("AGNOS_FLASH_TRIES", None)
    if tries is not None:
      env["AGNOS_FLASH_TRIES"] = str(tries)
    r = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=30)
    self.code, self.out = r.returncode, r.stdout
    self.tries = int(count.read_text())
    return self.log.read_text().splitlines() if self.log.exists() else []

  def test_flashed_first_time(self):
    assert self._flash(0) == ["sudo reboot"] and self.code == 0

  def test_retries_wait_longer(self):
    # each failed try can download a partition again: 10 s, doubling, at most 10 min
    log = self._flash(5)
    assert log == [f"sleep {s}" for s in (10, 20, 40, 80, 160)] + ["sudo reboot"], log
    assert self.tries == 6 and self.code == 0  # the last of the 6 tries a boot

  def test_waits_at_most_10_minutes(self):
    log = self._flash(100, tries=10)
    assert log == [f"sleep {s}" for s in (10, 20, 40, 80, 160, 320, 600, 600, 600)], log
    assert self.tries == 10 and self.code == 1

  def test_one_flash_per_try(self):
    # agnos.py's own flashes (3) times these tries (6) were up to 18 downloads behind the boot logo
    self._flash(100)
    assert self.args.read_text().splitlines() == ["--swap --flash-tries 1 m.json"] * 6

  def test_try_count_not_a_number(self):
    # the comparison failed every time: tries forever (also past bash's integers)
    for tries in ("abc", "0", "-1", "", "1000", "99999999999999999999"):
      log = self._flash(100, tries=tries)
      assert self.code == 1 and self.tries == 6, (tries, self.tries)
      assert log == [f"sleep {s}" for s in (10, 20, 40, 80, 160)], (tries, log)

  def test_gives_up_and_boots_the_agnos_it_has(self):
    # TOP (F-10): it tried forever, behind the boot logo, until reflashed over USB. The flash writes the other slot,
    # so the running AGNOS is untouched: openpilot starts on it, the next boot tries again
    log = self._flash(100)
    assert self.code == 1 and self.tries == 6
    assert log == [f"sleep {s}" for s in (10, 20, 40, 80, 160)], log  # no wait after the last try, no reboot

  def test_reboot_fails(self):
    # TOP (B-74): it waited for good behind the boot logo. Tried twice more, then openpilot on the AGNOS this boot has;
    # the flashed slot is the boot slot, so the next boot is on the new AGNOS
    log = self._flash(0, reboot_ok=False)
    assert log == ["sudo reboot", "sleep 5"] * 3, log
    assert self.code == 1 and "couldn't reboot into AGNOS" in self.out and "AGNOS 20.6" in self.out

  def test_reboot_fails_once(self):
    count = Path(self.tmp.name) / "reboots"
    (self.bin / "sudo").write_text(f"""#!/bin/bash
echo "sudo $*" >> {self.log}
n=$(( $(cat {count} 2>/dev/null || echo 0) + 1 )); echo $n > {count}
[ $n -gt 1 ]
""")
    script = (WIFI_UP + launch_function("agnos_reboot") + "agnos_reboot\n").replace("while true; do sleep 60; done", "return 0")
    env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"}
    (self.bin / "sleep").write_text(f'#!/bin/bash\necho "sleep $*" >> {self.log}\n')
    for f in ("sudo", "sleep"):
      (self.bin / f).chmod(0o755)
    assert subprocess.run(["bash", "-c", script], env=env, capture_output=True, timeout=30).returncode == 0
    assert self.log.read_text().splitlines() == ["sudo reboot", "sleep 5", "sudo reboot"]

  def _flasher(self, ignore_term: bool) -> subprocess.Popen:
    self.agnos_py.write_text("#!/bin/bash\n" + ("trap '' TERM\n" if ignore_term else "") + "while true; do sleep 0.1; done\n")
    self.agnos_py.chmod(0o755)
    p = subprocess.Popen([str(self.agnos_py), "--swap", "m.json"])
    self.procs.append(p)
    time.sleep(0.3)
    return p

  def _stop(self, script: str = "stop_agnos_flash\n", wait_s: int | str = 5, fast_sleep: bool = False) -> tuple[str, float]:
    env = {**os.environ, "AGNOS_PY": str(self.agnos_py), "AGNOS_STOP_WAIT": str(wait_s)}
    if fast_sleep:  # its waits 1/50 as long: 30 s in 0.6 s
      fast = Path(self.tmp.name) / "fast"
      fast.mkdir(exist_ok=True)
      (fast / "sleep").write_text("#!/bin/bash\nexec /bin/sleep \"$(awk -v s=\"$1\" 'BEGIN { print s / 50 }')\"\n")
      (fast / "sleep").chmod(0o755)
      env["PATH"] = f"{fast}:{env['PATH']}"
    t0 = time.monotonic()
    out = subprocess.run(["bash", "-c", launch_function("stop_agnos_flash") + script], check=True, env=env,
                         capture_output=True, text=True, timeout=30).stdout
    return out, time.monotonic() - t0

  def test_waits_for_the_old_flash_to_end(self):
    p = self._flasher(ignore_term=False)
    out, took = self._stop()
    assert p.poll() is not None and took < 3 and "killing" not in out

  def test_kills_a_flash_that_doesnt_stop(self):
    # one that ignores SIGTERM: SIGKILL after AGNOS_STOP_WAIT, and only then the next flash may start
    p = self._flasher(ignore_term=True)
    out, took = self._stop(wait_s=1)
    assert p.poll() is not None and "killing" in out and took < 5

  def test_stop_wait_not_a_number(self):
    # TOP (B-73): it never matched the count, so a flash that ignores SIGTERM was waited for for good: 30 s instead
    for wait_s in ("abc", "0", "-1", "", "1.5", "10000"):
      p = self._flasher(ignore_term=True)
      out, took = self._stop(wait_s=wait_s, fast_sleep=True)
      assert p.poll() is not None and "killing it" in out and "after 30s" in out, (wait_s, out)
      assert took < 10, (wait_s, took)

  def test_stops_the_updater_too(self):
    out, took = self._stop('sleep 100 & pid=$!\nstop_agnos_flash "$pid"\nkill -0 "$pid" 2> /dev/null && echo alive\necho done\n')
    assert out.strip().endswith("done") and "alive" not in out and took < 3

  def test_nothing_running(self):
    _, took = self._stop()
    assert took < 2


class TestWaitWifiStart(OpenpilotTestCase):
  """TOP: no reboot while the Wi-Fi chip starts: it's stuck then, through reboots, until the device is unplugged"""

  def _reboot(self, wlan_after: int | None, uptime: float) -> tuple[list[str], str]:
    """agnos_reboot `uptime` s after the kernel's start, wlan0 there after wlan_after waits (None: never). A wait is 1 s"""
    with tempfile.TemporaryDirectory() as tmp:
      t = Path(tmp)
      (t / "bin").mkdir()
      (t / "uptime").write_text(f"{uptime} 1.0\n")
      (t / "bin/sleep").write_text(f"""#!/bin/bash
echo "sleep $*" >> {t}/log
awk '{{ print $1 + 1, $2 }}' {t}/uptime > {t}/u && mv {t}/u {t}/uptime
[ "$(grep -c '^sleep' {t}/log)" = "{wlan_after}" ] && touch {t}/wlan0
exit 0
""")
      (t / "bin/sudo").write_text(f'#!/bin/bash\necho "sudo $*" >> {t}/log\n')
      for f in (t / "bin").iterdir():
        f.chmod(0o755)
      if wlan_after == 0:
        (t / "wlan0").touch()
      script = (launch_function("wait_wifi_start") + launch_function("agnos_reboot") + "agnos_reboot\n").replace("while true; do sleep 60; done", "return 0")
      script = script.replace("/sys/class/net/wlan0", f"{t}/wlan0").replace("/proc/uptime", f"{t}/uptime")
      subprocess.run(["bash", "-c", script], check=True, env={**os.environ, "PATH": f"{t}/bin:{os.environ['PATH']}"}, timeout=30)
      return (t / "log").read_text().splitlines(), (t / "uptime").read_text().split()[0]

  def test_waits_for_it(self):
    log, _ = self._reboot(wlan_after=5, uptime=9.3)
    assert log == ["sleep 0.1"] * 5 + ["sudo reboot"]

  def test_there_already(self):
    assert self._reboot(wlan_after=0, uptime=9.3)[0] == ["sudo reboot"]

  def test_not_for_long(self):
    # no Wi-Fi at all, or stuck already: 30 s after the kernel's start at the most
    log, uptime = self._reboot(wlan_after=None, uptime=9.3)
    assert log == ["sleep 0.1"] * 21 + ["sudo reboot"] and float(uptime) < 31
    assert self._reboot(wlan_after=None, uptime=400.)[0] == ["sudo reboot"]  # a flash came first

  def test_every_reboot_of_the_launch_script(self):
    reboots = [line for line in launch_text().splitlines() if "sudo reboot" in line and not line.lstrip().startswith("#")]
    assert len(reboots) == 2 and reboots[0] in launch_function("agnos_reboot") and "wait_wifi_start && sudo reboot" in reboots[1]


class TestBootText(OpenpilotTestCase):
  """TOP: what the screen says before openpilot is built"""

  def _run(self, spinner: str, script: str) -> tuple[str, str]:
    with tempfile.TemporaryDirectory() as tmp:
      ui = Path(tmp) / "openpilot/system/ui"
      ui.mkdir(parents=True)
      (ui / "spinner.py").write_text(f"#!/bin/bash\nlog={tmp}/log\n" + spinner)
      (ui / "spinner.py").chmod(0o755)
      proc = subprocess.run(["bash", "-c", BOOT_TEXT_STARTS + launch_function("boot_text") + launch_function("boot_text_stop") + script + "\necho went on\n"],
                            capture_output=True, text=True, env={**os.environ, "DIR": tmp}, timeout=30)
      log = Path(tmp) / "log"
      return log.read_text() if log.exists() else "", proc.stdout + proc.stderr

  def test_one_spinner_shows_them_all(self):
    log, out = self._run("trap 'echo restored >> $log; exit' TERM\necho start >> $log\nwhile true; do read -r -t 0.05 l && echo \"$l\" >> $log; done\n",
                         "boot_text 'one text'; boot_text 'and another'; sleep 0.5; p=$BOOT_TEXT_PID; boot_text_stop; kill -0 $p 2> /dev/null && echo alive")
    assert log.splitlines() == ["start", "one text", "and another", "restored"] and out == "went on\n", (log, out)

  def test_a_spinner_that_died(self):
    # a write to its closed pipe is a SIGPIPE, which would end the launch script
    _, out = self._run("exit 1\n", "boot_text one; sleep 0.3; boot_text two; boot_text three; boot_text_stop")
    assert out == "went on\n", out

  def test_started_again_after_it_died(self):
    # the display not there yet, say: it said nothing from then on. And one that can't be started isn't for good
    starts = 'echo start >> $log\n'
    again = "for t in a b c d e f g h i j; do boot_text $t; sleep 0.15; done; p=$BOOT_TEXT_PID; boot_text_stop; kill -0 $p 2> /dev/null && echo alive"
    log, out = self._run(starts + '[ "$(grep -c start $log)" -lt 3 ] && exit 1\nwhile read -r l; do echo "$l" >> $log; done\n', again)
    assert log.split() == ["start"] * 3 + list("cdefghij") and out == "went on\n", (log, out)
    log, out = self._run(starts + "exit 1\n", again)
    assert log.split() == ["start"] * 5 and out == "went on\n", (log, out)

  def test_one_that_doesnt_stop(self):
    _, out = self._run("trap '' TERM\nwhile true; do sleep 0.1; done\n",
                       "boot_text one; sleep 0.3; p=$BOOT_TEXT_PID; boot_text_stop; sleep 0.1; kill -0 $p 2> /dev/null && echo alive")
    assert out == "went on\n", out

  def test_nothing_shown(self):
    assert self._run("", "boot_text_stop")[1] == "went on\n"


class TestLiteEnv(OpenpilotTestCase):
  """TOP (F-71): LITE set to anything made a lite unit, 0 too (getenv("LITE") everywhere)"""

  def _lite(self, value: str | None) -> str:
    env = {k: v for k, v in os.environ.items() if k != "LITE"}
    if value is not None:
      env["LITE"] = value
    script = launch_function("lite_env") + 'lite_env\necho "${LITE-unset}"\n'
    return subprocess.run(["bash", "-c", script], env=env, check=True, capture_output=True, text=True).stdout.strip()

  def test_lite_env(self):
    for value, expected in ((None, "unset"), ("", "unset"), ("0", "unset"), ("1", "1"), ("yes", "yes")):
      assert self._lite(value) == expected, value

  def test_before_anything_reads_it(self):
    src = LAUNCH.read_text()
    main = src[src.index("  lite_env\n"):]
    assert main.index("lite_env") < main.index("set_tici_hw") < main.index("set_lite_hw")


class TestTiciGpios(OpenpilotTestCase):
  """TOP: the pins AGNOS 20 doesn't set up on a comma three: its USB hub's reset, the u-blox's, and the power alert"""

  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    t = Path(self.tmp.name)
    self.bin, self.sys, self.log = t / "bin", t / "sys", t / "log"
    self.gpio, self.usb = self.sys / "class/gpio", self.sys / "bus/usb/devices/usb1/power/control"
    self.bin.mkdir()
    self.gpio.mkdir(parents=True)
    self.usb.parent.mkdir(parents=True)
    self.usb.write_text("auto\n")
    # sudo tee: what's written where, and a pin exported shows up (not the ones in NO_PIN)
    (self.bin / "sudo").write_text(f"""#!/bin/bash
if [ "$1" = tee ]; then
  v="$(cat)"
  echo "${{2#{self.sys}/}} $v" >> {self.log}
  if [ "$2" != {self.gpio}/export ]; then echo "$v" > "$2"
  elif [[ " $NO_PIN " != *" $v "* ]]; then mkdir {self.gpio}/gpio$v && touch {self.gpio}/gpio$v/{{active_low,direction,edge,value}}; fi
elif [ "$1" = systemctl ]; then
  echo "$*" >> {self.log}
fi
""")
    (self.bin / "systemctl").write_text("""#!/bin/bash
case "$1" in
  cat) [ -z "$NO_SERVICE" ] ;;
  is-active) [ -n "$ACTIVE" ] ;;
  *) exit 1 ;;
esac
""")
    (self.bin / "sleep").write_text("#!/bin/bash\n")
    for f in self.bin.iterdir():
      f.chmod(0o755)

  def teardown_method(self):
    self.tmp.cleanup()

  def _run(self, **env: str) -> list[str]:
    script = "function tici_modem_service { echo modem >> " + str(self.log) + "; }\n" + launch_function("tici_power_drop") + \
             launch_function("set_tici_gpios") + "set_tici_gpios\n"
    self.log.write_text("")
    subprocess.run(["bash", "-c", script.replace("/sys/", f"{self.sys}/")], check=True, capture_output=True,
                   env={**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", **env})
    return self.log.read_text().splitlines()

  RESTART = ["systemctl reset-failed power_drop_monitor.service", "systemctl restart --no-block power_drop_monitor.service"]
  # the hub is let out last, with the modem's service set up and the root hub awake
  HUB = ["modem", "bus/usb/devices/usb1/power/control on", "class/gpio/gpio30/direction high"]

  def test_agnos_20(self):
    pins = ["30", "32", "33", "1264"]  # HUB_RST_N, the u-blox's reset and safeboot, POWER ALERT
    assert self._run() == [f"class/gpio/export {p}" for p in pins] + self.RESTART + self.HUB
    # openpilot started again: all there, the service running
    assert self._run(ACTIVE="1") == self.HUB

  def test_power_drop_monitor_not_there(self):
    assert not set(self._run(NO_SERVICE="1")) & set(self.RESTART)

  def test_no_power_alert_pin(self):
    # it'd fail again without the pin
    log = self._run(NO_PIN="1264")
    assert not set(log) & set(self.RESTART) and log[-3:] == self.HUB

  def test_no_root_hub(self):
    self.usb.unlink()
    assert self._run()[-2:] == [self.HUB[0], self.HUB[2]]

  def test_only_on_a_comma_three(self):
    # none of the comma three's setup on a comma 3X or four
    model = self.sys / "firmware/devicetree/base/model"
    model.parent.mkdir(parents=True)
    names = ("set_tici_hw", "set_lite_hw", "mount_nvme")
    stubs = "".join(f"function {f} {{ echo {f} >> {self.log}; }}\n" for f in ("set_tici_gpios", "set_tici_display", "set_aux_panda", "python3", "sudo"))
    script = (stubs + "".join(map(launch_function, names)) + "\n".join(names) + f'\necho "TICI_HW=$TICI_HW LITE=$LITE" >> {self.log}\n')
    script = script.replace("/dev/nvme0n1", f"{self.bin}/nvme0n1")  # not this machine's: GitHub's runners have one
    env = {k: v for k, v in os.environ.items() if k not in ("TICI_HW", "LITE")}

    def run(name: str) -> list[str]:
      model.write_text(f"{name}\0")
      self.log.write_text("")
      subprocess.run(["bash", "-c", script.replace("/sys/", f"{self.sys}/")], check=True, capture_output=True,
                     env={**env, "PATH": f"{self.bin}:{env['PATH']}"})
      return self.log.read_text().splitlines()

    for name in ("comma tizi", "comma mici"):
      assert run(name) == ["TICI_HW= LITE="], name
    assert run("comma tici") == ["set_tici_gpios", "set_tici_display", "set_aux_panda", "python3", "TICI_HW=1 LITE="]
