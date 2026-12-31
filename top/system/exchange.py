#!/usr/bin/env python3
"""
TOP: two directories change places in one step (launch_chffrplus.sh's install_ahead): with a power cut in between it's one or the other.
After one mv of two there'd be no /data/openpilot, and the device wouldn't start any more: that isn't done instead, if this can't be.
Only what python has: nothing else is set up yet
"""
import ctypes
import os
import platform
import sys

AT_FDCWD = -100
RENAME_EXCHANGE = 2
RENAMEAT2 = {"aarch64": 276, "x86_64": 316}  # the system call, for a libc without a name for it


def exchange(a: str, b: str) -> None:
  libc = ctypes.CDLL(None, use_errno=True)
  args = (AT_FDCWD, os.fsencode(a), AT_FDCWD, os.fsencode(b), RENAME_EXCHANGE)
  failed = libc.renameat2(*args) if hasattr(libc, "renameat2") else libc.syscall(RENAMEAT2[platform.machine()], *args)
  if failed != 0:
    error = ctypes.get_errno()
    raise OSError(error, os.strerror(error), a, None, b)


if __name__ == "__main__":
  exchange(*sys.argv[1:3])
