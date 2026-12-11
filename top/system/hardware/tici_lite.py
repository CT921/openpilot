#!/usr/bin/env python3
"""TOP: is this comma three a lite unit (no speaker amplifier, driver camera or modem)?

launch_chffrplus.sh used `i2cget -y 0 0x10 0x00` and took any failure for a lite unit. AGNOS 20 dropped i2c-tools,
so every comma three came up as lite: no driver camera, so no driver monitoring, and no registration. This reads
the amplifier's register 0x00 the same way (an SMBus byte read on /dev/i2c-0) with the kernel's ioctl, and only a
device that doesn't answer makes a lite unit. If the bus can't be probed at all the unit counts as a full one:
taking driver monitoring away from a unit that has it is the worse mistake.

Exit status: LITE_EXIT (10) for a lite unit, anything else (a crash included) is a full unit.
"""
import ctypes
import errno
import fcntl
import os
import sys

I2C_BUS = "/dev/i2c-0"
AMPLIFIER_ADDRESS = 0x10

I2C_SLAVE = 0x0703
I2C_SMBUS = 0x0720
I2C_SMBUS_READ = 1
I2C_SMBUS_BYTE_DATA = 2
I2C_SMBUS_BLOCK_MAX = 32

LITE_EXIT = 10

# what a missing device answers with: no ACK for its address
NO_DEVICE = {errno.ENXIO, errno.EREMOTEIO, errno.EIO, errno.ETIMEDOUT}


class I2cSmbusIoctlData(ctypes.Structure):
  _fields_ = [("read_write", ctypes.c_uint8), ("command", ctypes.c_uint8), ("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def amplifier_present(bus: str = I2C_BUS, address: int = AMPLIFIER_ADDRESS, register: int = 0x00) -> bool | None:
  """True if the amplifier answered, False if nothing's at its address, None if the bus couldn't be probed"""
  try:
    fd = os.open(bus, os.O_RDWR)
  except OSError:
    return None
  try:
    try:
      fcntl.ioctl(fd, I2C_SLAVE, address)
    except OSError as e:
      # a kernel driver owns the address: something's there
      return True if e.errno == errno.EBUSY else None
    data = ctypes.create_string_buffer(I2C_SMBUS_BLOCK_MAX + 2)
    args = I2cSmbusIoctlData(I2C_SMBUS_READ, register, I2C_SMBUS_BYTE_DATA, ctypes.addressof(data))
    try:
      # the struct itself as the buffer: ioctl() would truncate an address passed as an int to a C int
      fcntl.ioctl(fd, I2C_SMBUS, args)
    except OSError as e:
      return False if e.errno in NO_DEVICE else None
    return True
  finally:
    os.close(fd)


def is_lite() -> bool:
  return amplifier_present() is False


def main() -> int:
  try:
    present = amplifier_present()
  except Exception as e:  # never a lite unit on a guess
    print(f"speaker amplifier probe failed: {e!r}", file=sys.stderr)
    return 0
  print(f"speaker amplifier at {I2C_BUS} 0x{AMPLIFIER_ADDRESS:02x}: {'not probed' if present is None else present}", file=sys.stderr)
  return LITE_EXIT if present is False else 0


if __name__ == "__main__":
  sys.exit(main())
