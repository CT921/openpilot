#!/usr/bin/env python3
import os
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
# RM0468 4.5.1: FLASH_CR and FLASH_OPTCR only unlock with these keys
FLASH_KEYS = (0x45670123, 0xCDEF89AB)
OPT_KEYS = (0x08192A3B, 0x4C5D6E7F)


def word(w):
  return struct.pack("<I", w)


class TestBuild(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    # debug and release build in copies, board/obj is left alone
    files = [f for f in subprocess.check_output(["git", "ls-files"], cwd=ROOT, encoding="utf8").split() if os.path.isfile(os.path.join(ROOT, f))]
    env = {k: v for k, v in os.environ.items() if k not in ("RELEASE", "CERT")}
    cls.tmp = {}
    for release in (False, True):
      d = cls.tmp[release] = tempfile.mkdtemp()
      for f in files:
        os.makedirs(os.path.dirname(f"{d}/{f}"), exist_ok=True)
        shutil.copy2(f"{ROOT}/{f}", f"{d}/{f}")
      release_env = {"RELEASE": "1", "CERT": f"{d}/board/crypto/certs/debug"} if release else {}
      subprocess.check_call(["scons", "-u", "board/obj/panda_h7.bin.signed", "board/obj/bootstub.panda_h7.bin",
                             # TOP: the comma three's
                             "board/obj/panda.bin.signed", "board/obj/bootstub.panda.bin"], cwd=d, env=env | release_env, stdout=subprocess.DEVNULL)

  @classmethod
  def tearDownClass(cls):
    for d in cls.tmp.values():
      shutil.rmtree(d)

  def _read(self, release, fn):
    with open(f"{self.tmp[release]}/board/obj/{fn}", "rb") as f:
      return f.read()

  def _has_symbol(self, release, elf, name, project="panda_h7"):
    # the pip toolchain has no nm, symbol names are null terminated in the ELF string table
    return f"\0{name}\0".encode() in self._read(release, f"{project}/{elf}")

  def test_release_has_no_debug_features(self):
    # each is only compiled with ALLOW_DEBUG, the debug build checks the name still exists
    for sym in ("self_test_inject", "relay_readback_inject", "stop_mode_requested"):
      assert self._has_symbol(False, "main.elf", sym), sym
      assert not self._has_symbol(True, "main.elf", sym), sym

  def test_only_bootstub_programs_flash(self):
    for release in (False, True):
      for func in ("flash_unlock", "flash_erase_sector", "flash_write_word"):
        assert self._has_symbol(release, "bootstub.elf", func), func
        assert not self._has_symbol(release, "main.elf", func), func
      assert not any(word(k) in self._read(release, "panda_h7/main.bin") for k in FLASH_KEYS)

  def test_option_bytes_never_unlocked(self):
    for release in (False, True):
      for fn in ("panda_h7/main.bin", "bootstub.panda_h7.bin"):
        assert not any(word(k) in self._read(release, fn) for k in OPT_KEYS), (release, fn)

  # TOP: the comma three's (dos) panda
  def test_f4_self_tests(self):
    for release in (False, True):
      for sym in ("cpu_test", "fpu_test", "self_test_init", "self_test_tick"):
        assert self._has_symbol(release, "main.elf", sym, "panda"), sym
        assert not self._has_symbol(release, "bootstub.elf", sym, "panda"), sym

  # TOP: the version kept for the comma 3X and four (H7_VERSION in SConscript) is that commit's firmware, to the bit
  def test_h7_firmware_is_its_version(self):
    h7 = self._read(False, "panda_h7.bin.signed")
    commit = h7.split(b"DEV-")[1].split(b"-DEBUG")[0].decode()
    if subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=ROOT, stderr=subprocess.DEVNULL).returncode != 0:
      self.skipTest(f"not kept, or no commit {commit} in this clone")
    with tempfile.TemporaryDirectory() as d:
      subprocess.check_call(["git", "clone", "-q", "--shared", "--no-checkout", ROOT, d])
      subprocess.check_call(["git", "checkout", "-q", commit], cwd=d, stderr=subprocess.DEVNULL)
      images = ("panda_h7.bin.signed", "bootstub.panda_h7.bin")
      subprocess.check_call(["scons", "-u", *(f"board/obj/{fn}" for fn in images)], cwd=d, stdout=subprocess.DEVNULL,
                            env={k: v for k, v in os.environ.items() if k not in ("RELEASE", "CERT")})
      for fn in images:
        with open(f"{d}/board/obj/{fn}", "rb") as f:
          assert f.read() == self._read(False, fn), fn

  # TOP: work on the comma three's panda must not have the comma 3X's and four's flashed, whatever the panda commit
  def test_f4_change_keeps_h7_firmware(self):
    h7 = self._read(False, "panda_h7.bin.signed")
    if b"-unknown-" in h7:
      self.skipTest("the H7 firmware's version isn't kept (H7_VERSION in SConscript)")
    with tempfile.TemporaryDirectory() as d:
      shutil.copytree(self.tmp[False], d, dirs_exist_ok=True)
      git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
      subprocess.check_call([*git, "init", "-q"], cwd=d)

      def build(change):
        with open(f"{d}/{change}", "a") as f:
          f.write("\n// changed\n")
        subprocess.check_call([*git, "add", "-A"], cwd=d)
        subprocess.check_call([*git, "commit", "-q", "-m", change], cwd=d)
        subprocess.check_call(["scons", "-u", "board/obj/panda_h7.bin.signed", "board/obj/panda.bin.signed"], cwd=d, stdout=subprocess.DEVNULL,
                              env={k: v for k, v in os.environ.items() if k not in ("RELEASE", "CERT")})
        commit = subprocess.check_output(["git", "rev-parse", "--short=8", "HEAD"], cwd=d).strip()
        with open(f"{d}/board/obj/panda_h7.bin.signed", "rb") as f, open(f"{d}/board/obj/panda.bin.signed", "rb") as f4:
          assert commit in f4.read()
          return f.read(), commit

      for change in ("board/stm32f4/self_test.h", "board/boards/dos.h"):
        assert build(change)[0] == h7, change
      # their own changes do get a new version
      changed, commit = build("board/drivers/fan.h")
      assert changed != h7 and commit in changed


if __name__ == "__main__":
  unittest.main()
