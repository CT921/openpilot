#!/usr/bin/env python3
"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import argparse
import os
import re
import shutil
import sys

from openpilot.top import get_file_hash
from openpilot.common.basedir import BASEDIR
from openpilot.top.mapd import MAPD_PATH

MAPD_HASH_PATH = os.path.join(BASEDIR, "top", "mapd", "tests", "mapd_hash")
MAPD_VERSION_PATH = os.path.join(BASEDIR, "top", "mapd", "mapd_installer.py")


class UpdateError(Exception):
  pass


def new_installer_source(src: str, mapd_hash: str, ver: str) -> str:
  """mapd_installer.py with the new hash and version. TOP (B-37): both found before anything is written (UpdateError
  if not): the hash file was written first, then a missing line left the two disagreeing, and still exit 0"""
  src, n_hash = re.subn(r'^MAPD_SHA256 = "[0-9a-f]*"$', f'MAPD_SHA256 = "{mapd_hash}"', src, count=1, flags=re.MULTILINE)
  if n_hash != 1:
    raise UpdateError(f"MAPD_SHA256 = \"...\" not found in {MAPD_VERSION_PATH}")
  src, n_ver = re.subn(r'^VERSION = "[^"\n]*"$', f'VERSION = "{ver}"', src, count=1, flags=re.MULTILINE)
  if n_ver != 1:
    raise UpdateError(f"VERSION = \"...\" not found in {MAPD_VERSION_PATH}")
  return src


def get_current_mapd_version(path: str) -> str:
  with open(path) as f:
    match = re.search(r'^VERSION\s*=\s*[\'"]([^\'"]+)[\'"]', f.read(), flags=re.MULTILINE)
  if match is None:
    raise UpdateError(f"VERSION not found in {path}")
  return match.group(1)


def _write(path: str, content: str) -> None:
  """TOP: replaced whole, with the file's mode: a new file's (644) took the executable bit off mapd_installer.py"""
  tmp = path + ".tmp"
  with open(tmp, "w") as f:
    f.write(content)
  if os.path.exists(path):
    shutil.copymode(path, tmp)
  os.replace(tmp, path)


def update(new_ver: str, installer_path: str = MAPD_VERSION_PATH, hash_path: str = MAPD_HASH_PATH,
           mapd_path: str = MAPD_PATH) -> None:
  """the binary's hash and the new version into mapd_installer.py, and the hash into tests/mapd_hash: all read and
  checked first, then each file replaced whole"""
  mapd_hash = get_file_hash(mapd_path)
  with open(installer_path) as f:
    new_src = new_installer_source(f.read(), mapd_hash, new_ver)
  _write(installer_path, new_src)
  _write(hash_path, mapd_hash)
  print(f'mapd {new_ver}, sha256 {mapd_hash}: {installer_path}, {hash_path}')


def main(argv: list[str] | None = None) -> int:
  parser = argparse.ArgumentParser(description="Update mapd version and hash")
  parser.add_argument("--new_ver", type=str, help="New mapd version")
  args = parser.parse_args(argv)

  if not args.new_ver:
    print("Warning: No new mapd version provided. Use --new_ver to specify")
    print("Example:")
    print("  python top/mapd/update_version.py --new_ver \"v2.5.0\"")
    print("Current mapd version and hash will not be updated! (aborted)")
    return 0

  try:
    current_ver = get_current_mapd_version(MAPD_VERSION_PATH)
    print(f'Current mapd version: "{current_ver}"')
    if current_ver == args.new_ver:
      print(f'Proposed mapd version: "{args.new_ver}"')
      confirm = input("Proposed mapd version is the same as the current mapd version. Confirm? (y/n): ").upper().strip()
      if confirm != "Y":
        print("Current mapd version and hash will not be updated! (aborted)")
        return 0
    update(args.new_ver)
  except (OSError, UpdateError) as e:
    print(f"[ERROR] {e}: nothing updated", file=sys.stderr)
    return 1
  return 0


if __name__ == "__main__":
  sys.exit(main())
