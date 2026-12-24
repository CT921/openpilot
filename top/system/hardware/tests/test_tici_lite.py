import errno
import io
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system.hardware import tici_lite


class TestTiciLite(OpenpilotTestCase):
  """TOP: only a comma three whose speaker amplifier doesn't answer is a lite unit (no driver camera, no modem)"""

  def _probe(self, mocker, slave_error: int | None = None, read_error: int | None = None, open_error: int | None = None,
             read_errors: list[int] | None = None):
    calls = []
    read_errors = list(read_errors or [])  # one per read, then read_error
    mocker.patch.object(tici_lite.time, "sleep")

    def ioctl(fd, request, arg):
      calls.append(request)
      # an address passed as an int overflows ioctl()'s C int: the struct goes in as a buffer
      assert request != tici_lite.I2C_SMBUS or isinstance(arg, tici_lite.I2cSmbusIoctlData)
      if request == tici_lite.I2C_SLAVE and slave_error is not None:
        raise OSError(slave_error, "slave")
      if request == tici_lite.I2C_SMBUS and (read_errors or read_error is not None):
        raise OSError(read_errors.pop(0) if read_errors else read_error, "read")
      return 0

    def os_open(path, flags):
      if open_error is not None:
        raise OSError(open_error, path)
      return 99

    mocker.patch.object(tici_lite.os, "open", side_effect=os_open)
    mocker.patch.object(tici_lite.os, "close")
    mocker.patch.object(tici_lite.fcntl, "ioctl", side_effect=ioctl)
    return tici_lite.amplifier_present(), calls

  def test_amplifier_answers(self, mocker):
    present, calls = self._probe(mocker)
    assert present is True
    assert calls == [tici_lite.I2C_SLAVE, tici_lite.I2C_SMBUS]
    assert not tici_lite.is_lite()

  def test_nothing_at_the_address(self, mocker):
    for e in (errno.ENXIO, errno.EREMOTEIO, errno.EIO):
      present, _ = self._probe(mocker, read_error=e)
      assert present is False
    assert tici_lite.is_lite()

  def test_bus_hiccup_on_a_full_unit(self, mocker):
    # EIO / ETIMEDOUT are read again: a full unit that answers the next time is no lite unit
    for e in (errno.EIO, errno.ETIMEDOUT):
      present, calls = self._probe(mocker, read_errors=[e, e])
      assert present is True
      assert calls.count(tici_lite.I2C_SMBUS) == 3

  def test_bus_errors_read_for_a_second(self, mocker):
    # TOP (F-35): a bus busy for a moment longer than 0.1 s took a full unit's driver monitoring away until the next boot
    present, calls = self._probe(mocker, read_errors=[errno.EIO] * (tici_lite.READ_TRIES - 1))
    assert present is True and calls.count(tici_lite.I2C_SMBUS) == tici_lite.READ_TRIES
    assert (tici_lite.READ_TRIES - 1) * tici_lite.RETRY_DELAY >= 0.9
    # still failing after all of them: nothing there
    present, calls = self._probe(mocker, read_error=errno.ETIMEDOUT)
    assert present is False and calls.count(tici_lite.I2C_SMBUS) == tici_lite.READ_TRIES

  def test_every_errno_logged(self, mocker):
    # TOP (F-35): each read's errno, also when it answers in the end, to collect what lite and full units answer
    def log(**probe) -> str:
      err = io.StringIO()
      with mock.patch.object(tici_lite.sys, "stderr", err):
        self._probe(mocker, **probe)
      return err.getvalue()
    assert "answered after EIO, ETIMEDOUT" in log(read_errors=[errno.EIO, errno.ETIMEDOUT])
    assert "speaker amplifier read: EIO, EIO, ENXIO (" in log(read_errors=[errno.EIO, errno.EIO], read_error=errno.ENXIO)
    assert log() == ""  # answered the first time: nothing to tell
    # the bus that didn't open, the address that couldn't be taken (a driver has it: present)
    assert log(open_error=errno.EACCES) == f"speaker amplifier bus {tici_lite.I2C_BUS}: EACCES\n"
    assert log(slave_error=errno.EBUSY) == f"speaker amplifier address {tici_lite.AMPLIFIER_ADDRESS:#x}: EBUSY\n"
    assert log(slave_error=errno.ENOTTY) == f"speaker amplifier address {tici_lite.AMPLIFIER_ADDRESS:#x}: ENOTTY\n"

  def test_no_ack_isnt_read_again(self, mocker):
    present, calls = self._probe(mocker, read_error=errno.ENXIO)
    assert present is False and calls.count(tici_lite.I2C_SMBUS) == 1

  def test_driver_owns_the_address(self, mocker):
    present, calls = self._probe(mocker, slave_error=errno.EBUSY)
    assert present is True
    assert calls == [tici_lite.I2C_SLAVE]

  def test_unprobed_is_a_full_unit(self, mocker):
    # no bus, no permission, a bus that isn't I2C: never take driver monitoring away on a guess
    for probe in (lambda: self._probe(mocker, open_error=errno.ENOENT), lambda: self._probe(mocker, open_error=errno.EACCES),
                  lambda: self._probe(mocker, slave_error=errno.ENOTTY), lambda: self._probe(mocker, read_error=errno.EINVAL)):
      present, _ = probe()
      assert present is None
      assert not tici_lite.is_lite()

  def test_ioctl_struct_matches_the_kernel(self):
    # struct i2c_smbus_ioctl_data on a 64 bit kernel: u8, u8, u32 at 4, pointer at 8
    assert tici_lite.ctypes.sizeof(tici_lite.I2cSmbusIoctlData) == 16
    assert tici_lite.I2cSmbusIoctlData.size.offset == 4
    assert tici_lite.I2cSmbusIoctlData.data.offset == 8

  def test_exit_status(self, mocker):
    mocker.patch.object(tici_lite, "amplifier_present", return_value=False)
    assert tici_lite.main() == tici_lite.LITE_EXIT
    for present in (True, None):
      mocker.patch.object(tici_lite, "amplifier_present", return_value=present)
      assert tici_lite.main() == 0

  def test_crash_is_a_full_unit(self, mocker):
    mocker.patch.object(tici_lite, "amplifier_present", side_effect=OverflowError("signed integer is greater than maximum"))
    assert tici_lite.main() == 0
