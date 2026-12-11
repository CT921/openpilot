import io
import socket
import struct

from openpilot.common.test import OpenpilotTestCase
from openpilot.common.hardware.comma import hardware
from openpilot.common.hardware.comma.hardware import HardwareComma, wireless_signal_level

PROC_NET_WIRELESS = """Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE
 face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22
 wlan0: 0000   58.  -52.  -256        0      0      0      0      0        0
"""


class TestTiciNetwork(OpenpilotTestCase):
  """TOP: AGNOS 20 has no ifconfig: the Wi-Fi address and signal come from the kernel"""

  def test_ip_address(self, mocker):
    ifreq = struct.pack("16sH2s4s8s", b"wlan0", socket.AF_INET, b"\0\0", socket.inet_aton("192.168.1.23"), b"").ljust(256, b"\0")
    ioctl = mocker.patch.object(hardware.fcntl, "ioctl", return_value=ifreq)
    assert HardwareComma().get_ip_address() == "192.168.1.23"
    assert ioctl.call_args[0][1] == hardware.SIOCGIFADDR

  def test_no_ip_address(self, mocker):
    # no wlan0, or wlan0 without an address
    mocker.patch.object(hardware.fcntl, "ioctl", side_effect=OSError(99, "Cannot assign requested address"))
    assert HardwareComma().get_ip_address() == "--"

  def test_signal_level(self, mocker):
    mocker.patch("builtins.open", return_value=io.StringIO(PROC_NET_WIRELESS))
    assert wireless_signal_level() == -52
    mocker.patch("builtins.open", return_value=io.StringIO(PROC_NET_WIRELESS))
    assert wireless_signal_level("wlan1") is None

  def test_no_signal_level(self, mocker):
    mocker.patch("builtins.open", side_effect=FileNotFoundError)
    assert wireless_signal_level() is None

  def test_strength_without_wpa_supplicant(self, mocker):
    mocker.patch.object(hardware, "wpa_supplicant_cmd", side_effect=FileNotFoundError)
    mocker.patch.object(hardware, "wireless_signal_level", return_value=-52)
    strength = HardwareComma().get_network_strength(hardware.NetworkType.wifi)
    assert strength == hardware.NetworkStrength.good
