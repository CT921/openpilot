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
import time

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
# a missing device, or a bus that had a moment: these are read again before they count, so a hiccup on a full unit
# doesn't take its driver monitoring away until the next boot. TOP (F-35): over about a second (it was 0.1 s), and the
# errno goes to the launch log, to tell a missing amplifier from a bus that stays busy
BUS_ERRORS = {errno.EIO, errno.ETIMEDOUT}
READ_TRIES = 10
RETRY_DELAY = 0.1  # s


class I2cSmbusIoctlData(ctypes.Structure):
  _fields_ = [("read_write", ctypes.c_uint8), ("command", ctypes.c_uint8), ("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _errno_name(e: OSError) -> str:
  return str(errno.errorcode.get(e.errno or 0, e.errno))


def amplifier_present(bus: str = I2C_BUS, address: int = AMPLIFIER_ADDRESS, register: int = 0x00) -> bool | None:
  """True if the amplifier answered, False if nothing's at its address, None if the bus couldn't be probed"""
  # TOP (F-35): opening the bus and taking the address log their errno too, like the reads below
  try:
    fd = os.open(bus, os.O_RDWR)
  except OSError as e:
    print(f"speaker amplifier bus {bus}: {_errno_name(e)}", file=sys.stderr)
    return None
  try:
    try:
      fcntl.ioctl(fd, I2C_SLAVE, address)
    except OSError as e:
      print(f"speaker amplifier address {address:#x}: {_errno_name(e)}", file=sys.stderr)
      # a kernel driver owns the address: something's there
      return True if e.errno == errno.EBUSY else None
    data = ctypes.create_string_buffer(I2C_SMBUS_BLOCK_MAX + 2)
    args = I2cSmbusIoctlData(I2C_SMBUS_READ, register, I2C_SMBUS_BYTE_DATA, ctypes.addressof(data))
    # TOP (F-35): every read's errno and the time they took go to the launch log, also when it answers in the end: what
    # a lite unit and a full one with a busy bus answer is to be collected from devices before the rules change
    errors: list[str] = []
    t0 = time.monotonic()
    for attempt in range(READ_TRIES):
      try:
        # the struct itself as the buffer: ioctl() would truncate an address passed as an int to a C int
        fcntl.ioctl(fd, I2C_SMBUS, args)
        if errors:
          print(f"speaker amplifier read: answered after {', '.join(errors)} ({time.monotonic() - t0:.2f} s)", file=sys.stderr)
        return True
      except OSError as e:
        errors.append(_errno_name(e))
        if e.errno in BUS_ERRORS and attempt < READ_TRIES - 1:
          time.sleep(RETRY_DELAY)
          continue
        print(f"speaker amplifier read: {', '.join(errors)} ({time.monotonic() - t0:.2f} s)", file=sys.stderr)
        return False if e.errno in NO_DEVICE else None
    return None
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
