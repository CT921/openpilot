import errno

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system.hardware import tici_lite


class TestTiciLite(OpenpilotTestCase):
  """TOP: only a comma three whose speaker amplifier doesn't answer is a lite unit (no driver camera, no modem)"""

  def _probe(self, mocker, slave_error: int | None = None, read_error: int | None = None, open_error: int | None = None):
    calls = []

    def ioctl(fd, request, arg):
      calls.append(request)
      # an address passed as an int overflows ioctl()'s C int: the struct goes in as a buffer
      assert request != tici_lite.I2C_SMBUS or isinstance(arg, tici_lite.I2cSmbusIoctlData)
      if request == tici_lite.I2C_SLAVE and slave_error is not None:
        raise OSError(slave_error, "slave")
      if request == tici_lite.I2C_SMBUS and read_error is not None:
        raise OSError(read_error, "read")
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

  def test_driver_owns_the_address(self, mocker):
    present, calls = self._probe(mocker, slave_error=errno.EBUSY)
    assert present is True
    assert calls == [tici_lite.I2C_SLAVE]

  def test_unprobed_is_a_full_unit(self, mocker):
    # no bus, no permission, a bus that isn't I2C: never take driver monitoring away on a guess
    for kwargs in ({"open_error": errno.ENOENT}, {"open_error": errno.EACCES}, {"slave_error": errno.ENOTTY},
                   {"read_error": errno.EINVAL}):
      present, _ = self._probe(mocker, **kwargs)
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
