#!/usr/bin/env python3
"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

TOP: mapd ships with TOP (third_party/mapd_pfeiferj/mapd), nothing downloads it: sunnypilot's installer here had no
caller, marked the new version even when every download failed, and never checked what it got. What's left is the
version of the bundled binary, written for the settings page only once that binary is there and is the one TOP ships.
"""
import hashlib
import os

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd import MAPD_PATH

VERSION = "v2.5.0-top2"
# sha256 of the bundled mapd, the same as top/mapd/tests/mapd_hash (top/mapd/update_version.py writes both)
MAPD_SHA256 = "65a6d16db19dda1cb80d15271252431e66a50e8fe02bd6de7dba317645e227ec"


def mapd_sha256(path: str = MAPD_PATH) -> str | None:
  try:
    h = hashlib.sha256()
    with open(path, "rb") as f:
      for block in iter(lambda: f.read(1 << 20), b""):
        h.update(block)
    return h.hexdigest()
  except OSError:
    return None


_hash_cache: dict[str, tuple[tuple[int, int, int, int], str | None]] = {}


def mapd_ok(path: str = MAPD_PATH) -> bool:
  """the bundled mapd is there, runs, and is the one TOP ships. TOP (B-32): read for the offroad alert every second,
  the hash is taken again only when the file changed (inode, size, mtime, ctime)"""
  if not os.access(path, os.X_OK):
    return False
  try:
    st = os.stat(path)
  except OSError:
    return False
  key = (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
  cached = _hash_cache.get(path)
  if cached is None or cached[0] != key:
    cached = (key, mapd_sha256(path))
    _hash_cache[path] = cached
  return cached[1] == MAPD_SHA256


def update_installed_version(version: str, params: Params | None = None, path: str = MAPD_PATH) -> bool:
  """MapdVersion for the settings page: the version when the binary checks out, removed otherwise"""
  if params is None:
    params = Params()
  if mapd_ok(path):
    params.put("MapdVersion", version)
    return True
  cloudlog.error(f"mapd: {path} is missing, not executable or not the mapd {version} TOP ships")
  params.remove("MapdVersion")
  return False
