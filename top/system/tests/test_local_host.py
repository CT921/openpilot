"""TOP (F-27): the device's web services answer requests made to its address or name, not to a web page's own name"""
import unittest
from unittest import mock

from openpilot.top.system import local_host
from openpilot.top.system.local_host import host_allowed, request_allowed


class TestLocalHost(unittest.TestCase):
  def setUp(self):
    patcher = mock.patch.object(local_host.socket, "gethostname", return_value="comma-1ca5073d")
    patcher.start()
    self.addCleanup(patcher.stop)

  def test_hosts(self):
    for host in ("192.168.1.213:5001", "192.168.1.213", "127.0.0.1:8082", "[fe80::1]:5001", "[::1]", "fe80::1%wlan0",
                 "localhost:5001", "comma-1ca5073d:8082", "COMMA-1ca5073d.local:8082", "comma-1ca5073d.local.",
                 "comma-1ca5073d.lan:8082", "comma-1ca5073d.home", "comma-1ca5073d.home.arpa", None):
      assert host_allowed(host), host
    # a web page's name pointed at the device (DNS rebinding), and what isn't a host at all
    for host in ("evil.example:5001", "192.168.1.213.evil.example", "localhost.evil.example", "comma-1ca5073devil.example",
                 "evil-comma-1ca5073d.local", "comma-1ca5073d.evil.example", "comma-1ca5073d.local.evil.example",
                 "comma-1ca5073d.lan.evil", "", " ", "[fe80::1", "[]:5001", "999.1.1.1:5001"):
      assert not host_allowed(host), host

  def test_no_hostname(self):
    with mock.patch.object(local_host.socket, "gethostname", return_value=""):
      assert not host_allowed(".local") and not host_allowed("evil.example") and host_allowed("192.168.1.213")

  def test_origin(self):
    # the opview app, athenad and curl send none; a browser on the device's own page sends the device
    assert request_allowed("192.168.1.213:5001", None)
    assert request_allowed("192.168.1.213:8082", "http://192.168.1.213:8082")
    assert request_allowed("Comma-1ca5073d.local:8082", "http://comma-1ca5073d.local:8082")
    # a page elsewhere posting to the device
    for origin in ("http://evil.example", "http://192.168.1.50", "http://192.168.1.213:8082", "null", "file://",
                   "chrome-extension://abc", ""):
      assert not request_allowed("192.168.1.213:5001", origin), origin
    # the same place written another way: an IPv6 zone, the default port
    assert request_allowed("[fe80::1]:5001", "http://[fe80::1%25wlan0]:5001")
    assert request_allowed("[fe80::1%wlan0]:5001", "http://[fe80::1]:5001")
    assert request_allowed("192.168.1.213", "http://192.168.1.213")
    assert request_allowed("192.168.1.213:80", "http://192.168.1.213")
    for origin in ("http://[fe80::2]:5001", "http://[fe80::1]:5002", "https://192.168.1.213", "http://192.168.1.213:x"):
      assert not request_allowed("[fe80::1]:5001" if "fe80" in origin else "192.168.1.213", origin), origin
    assert not request_allowed(None, "http://192.168.1.213:5001")
    assert not request_allowed("evil.example:5001", None)


if __name__ == "__main__":
  unittest.main()
