"""TOP: SSH with a phone's own key (opview_api/ssh.py), allowed on the device's screen"""
import base64
import hashlib
import hmac
import os
import tempfile
import time
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import top
from openpilot.selfdrive.ui.layouts.settings.top_common import PHONE_SSH_ENDED, PhoneSsh
from openpilot.selfdrive.ui.mici.layouts.settings import top as mici_top
from openpilot.selfdrive.ui.widgets import ssh_key
from openpilot.selfdrive.ui.widgets.ssh_key import SshKeyAction, SshKeyActionState, SshKeyFetcher
from openpilot.system.ui.widgets import DialogResult
from openpilot.top.system.opview_api import ssh
from openpilot.top.system.opview_api.errors import ApiError
from openpilot.top.system.opview_api.pairing import device_key, reset_pairing_code

GITHUB = "ssh-rsa AAAAB3NzaC1yc2E tim@pc"


def make_key(n: int) -> str:
  blob = (11).to_bytes(4, "big") + b"ssh-ed25519" + (32).to_bytes(4, "big") + bytes([n]) * 32
  return "ssh-ed25519 " + base64.b64encode(blob).decode()


class TestPhoneSsh(OpenpilotTestCase):
  def setup_method(self):
    self.params = Params()
    self.params.put_bool("IsOffroad", True, block=True)
    self.api = ssh.SshAPI(self.params)

  def _refused(self, code: str, action, body: dict) -> None:
    with self.assertRaises(ApiError) as e:
      action(body)
    assert e.exception.code == code

  def _allow(self, key: str, name: str) -> None:
    """asked for on the phone, and allowed on the device"""
    self.api.request({"key": key, "name": name})
    assert ssh.allow(self.params, key)

  def test_only_keys(self):
    key = make_key(1)
    assert ssh.parse_key(key) == ssh.parse_key(f"  {key}   some comment \n") == key
    blob = base64.b64decode(key.split()[1])
    # nothing that could be another line, an option or a command in sshd's list
    for bad in (None, 5, {}, "", "ssh-ed25519", GITHUB, "x" * 5000, key.replace("ssh-ed25519", "ssh-rsa"), 'command="reboot" ' + key,
                "ssh-ed25519 " + base64.b64encode(blob[:-1]).decode(), "ssh-ed25519 " + base64.b64encode(blob + b"x").decode(),
                "ssh-ed25519 " + base64.b64encode(b"x" * len(blob)).decode(), "ssh-ed25519 !!!!"):
      assert ssh.parse_key(bad) is None, bad
      self._refused("ssh_key", self.api.request, {"key": bad})
    assert ssh.clean_name("Tim's <b>Pixel</b>\n 8 \t Pro\x00") == "Tims bPixelb 8 Pro"
    assert ssh.clean_name("手機") == "手機" and ssh.clean_name(None) == "" and len(ssh.clean_name("a" * 99)) == ssh.NAME_CHARS

  def test_allowed_on_the_device_only(self):
    key, other = make_key(1), make_key(2)
    self.params.put(ssh.KEYS_PARAM, GITHUB, block=True)  # as GitHub's are kept: no newline at the end
    assert self.api.key({"key": key})["state"] == "none"
    answer = self.api.request({"key": key + " comment", "name": "Pixel 8\nssh-rsa AAAA"})
    assert (answer["state"], answer["enabled"]) == ("waiting", False)
    assert answer["code"] == ssh.check_code(key) != ssh.check_code(other)
    assert len(answer["code"]) == 14
    # asking changes nothing, however often
    assert self.api.request({"key": key})["state"] == "waiting"
    assert self.params.get(ssh.KEYS_PARAM) == GITHUB and not self.params.get_bool("SshEnabled")
    # another's doesn't take its place on the screen
    self._refused("ssh_busy", self.api.request, {"key": other})
    request = ssh.pending(self.params)
    assert request is not None and request["key"] == key

    assert not ssh.allow(self.params, other) and str(self.params.get(ssh.KEYS_PARAM)) == GITHUB  # that one didn't ask
    assert ssh.allow(self.params, key)
    assert str(self.params.get(ssh.KEYS_PARAM)).splitlines() == [GITHUB, f"{key} topview Pixel 8ssh-rsa AAAA"]
    assert self.params.get_bool("SshEnabled") and ssh.pending(self.params) is None
    assert self.api.request({"key": key})["state"] == "allowed" and ssh.pending(self.params) is None
    assert len(ssh.phone_keys(self.params)) == 1

    # a phone forgets its own only
    self._allow(other, "")
    assert self.api.forget({"key": key})["state"] == "none"
    assert str(self.params.get(ssh.KEYS_PARAM)).splitlines() == [GITHUB, f"{other} topview topview"]
    ssh.remove_phone_keys(self.params)
    assert str(self.params.get(ssh.KEYS_PARAM)).splitlines() == [GITHUB] and self.params.get_bool("SshEnabled")

  def test_ssh_goes_off_with_the_last_key(self):
    # allow turned it on. With GitHub's left (test_allowed_on_the_device_only) it stays on
    for remove in (lambda: self.api.forget({"key": make_key(1)}), lambda: ssh.remove_phone_keys(self.params)):
      self._allow(make_key(1), "Pixel 8")
      assert self.params.get_bool("SshEnabled")
      remove()
      assert not self.params.get(ssh.KEYS_PARAM) and not self.params.get_bool("SshEnabled")
    # one that has no key here changes nothing, SSH that was turned on by hand neither, and isn't told of another's
    self.params.put_bool("SshEnabled", True, block=True)
    self._allow(make_key(1), "Pixel 8")
    keys = self.params.get(ssh.KEYS_PARAM)
    assert "Pixel" not in str(self.api.forget({"key": make_key(2)})) and self.params.get(ssh.KEYS_PARAM) == keys and self.params.get_bool("SshEnabled")
    self.params.remove(ssh.KEYS_PARAM)
    self.api.forget({"key": make_key(1)})
    assert self.params.get_bool("SshEnabled")

  def test_one_request_doesnt_go_on(self):
    # 10 minutes from the first time, however often it's asked for or taken back, then a minute for another phone
    start = time.monotonic()

    def at(t: float):
      return mock.patch.object(ssh.time, "monotonic", return_value=start + t)
    with at(0.):
      self.api.request({"key": make_key(1), "name": "a"})
    asked = self.params.get(ssh.REQUEST_PARAM)
    with at(300.):
      self.api.request({"key": make_key(1), "name": "b"})
      assert self.params.get(ssh.REQUEST_PARAM) == asked
      self.api.forget({"key": make_key(1)})
      assert self.api.request({"key": make_key(1)})["state"] == "waiting"
    with at(ssh.REQUEST_VALID_S - 1.):
      assert self.api.key({"key": make_key(1)})["state"] == "waiting"
      self._refused("ssh_busy", self.api.request, {"key": make_key(2)})
    with at(ssh.REQUEST_VALID_S + 1.):
      assert self.api.key({"key": make_key(1)})["state"] == "none"
      self._refused("ssh_wait", self.api.request, {"key": make_key(1)})
      assert self.api.request({"key": make_key(2)})["state"] == "waiting"
      self.api.forget({"key": make_key(2)})
    with at(ssh.REQUEST_VALID_S + 2.):
      assert self.api.request({"key": make_key(1)})["state"] == "waiting"  # another had its turn
    api = ssh.SshAPI(self.params)
    self.params.remove(ssh.REQUEST_PARAM)
    with at(0.):
      api.request({"key": make_key(1)})
    with at(ssh.REQUEST_VALID_S + ssh.REQUEST_PAUSE_S + 1.):
      assert api.request({"key": make_key(1)})["state"] == "waiting"
    # and one that was allowed and removed asks as a new one
    api = ssh.SshAPI(self.params)
    self.params.remove(ssh.REQUEST_PARAM)
    with at(0.):
      api.request({"key": make_key(1)})
      assert ssh.allow(self.params, make_key(1))
      api.forget({"key": make_key(1)})
    with at(ssh.REQUEST_VALID_S - 1.):
      assert api.request({"key": make_key(1)})["state"] == "waiting"
    with at(ssh.REQUEST_VALID_S + 100.):
      assert api.key({"key": make_key(1)})["state"] == "waiting"

  def test_new_pairing_code(self):
    # who asked with the old one doesn't wait on the device any more; who was allowed there stays so
    self._allow(make_key(1), "Pixel 8")
    self.api.request({"key": make_key(2)})
    reset_pairing_code(self.params)
    assert ssh.pending(self.params) is None and not ssh.allow(self.params, make_key(2)) and len(ssh.phone_keys(self.params)) == 1

  def test_request_ends(self):
    self.api.request({"key": make_key(1)})
    for ahead, there in ((ssh.REQUEST_VALID_S - 5, True), (ssh.REQUEST_VALID_S + 1, False), (-5, False)):
      with mock.patch.object(ssh.time, "monotonic", return_value=time.monotonic() + ahead):
        assert (ssh.pending(self.params) is not None) == there, ahead
    for bad in ({}, {"key": make_key(1)}, {"key": "x", "time": time.monotonic()}, [1]):
      self.params.put(ssh.REQUEST_PARAM, bad, block=True)
      assert ssh.pending(self.params) is None, bad
    self.params.put_bool("IsOffroad", False, block=True)
    self._refused("onroad", self.api.request, {"key": make_key(1)})
    # taken back
    self.params.put_bool("IsOffroad", True, block=True)
    self.api.request({"key": make_key(1)})
    assert self.api.forget({"key": make_key(1)})["state"] == "none" and ssh.pending(self.params) is None

  def test_host_key_is_the_devices(self):
    with tempfile.TemporaryDirectory() as d, mock.patch.object(ssh, "HOST_KEY_PATH", os.path.join(d, "key.pub")):
      assert not self.api.status()["ready"]
      self._refused("ssh_off", self.api.host, {"nonce": "a" * 32})
      with open(ssh.HOST_KEY_PATH, "w") as f:
        f.write(make_key(7) + " root@comma\n")
      assert self.api.status()["ready"]
      for bad in (None, "", "a" * 31, "A" * 32, 5):
        self._refused("nonce", self.api.host, {"nonce": bad})
      answer = self.api.host({"nonce": "ab" * 16})
      assert answer["host_key"] == make_key(7)
      expected = hmac.new(bytes.fromhex(device_key(self.params)), f"opview ssh {'ab' * 16} {make_key(7)}".encode(), hashlib.sha256).hexdigest()
      assert answer["proof"] == expected

  def test_github_keys_leave_the_phones(self):
    self._allow(make_key(1), "Pixel 8")
    fetcher = SshKeyFetcher(self.params)
    with mock.patch("openpilot.selfdrive.ui.widgets.ssh_key.requests.get", return_value=mock.Mock(text=GITHUB + "\n")):
      fetcher._fetch_thread("tim")
    assert str(self.params.get(ssh.KEYS_PARAM)).splitlines() == [GITHUB, f"{make_key(1)} topview Pixel 8"]
    fetcher.clear()  # REMOVE: GitHub's
    assert ssh.phone_keys(self.params) == [f"{make_key(1)} topview Pixel 8"] and not ssh.other_keys(self.params) and not self.params.get("GithubUsername")
    ssh.remove_phone_keys(self.params)
    self.params.put(ssh.KEYS_PARAM, GITHUB, block=True)
    fetcher.clear()
    assert self.params.get(ssh.KEYS_PARAM) is None

  def test_github_button(self):
    # the comma 3/3X's SSH Keys: ADD without GitHub's, however many phones there are, and REMOVE leaves the phones
    def state():
      with mock.patch.multiple(ssh_key, Keyboard=mock.DEFAULT, Button=mock.DEFAULT, gui_app=mock.DEFAULT):
        return SshKeyAction()
    assert state()._state == SshKeyActionState.ADD
    self._allow(make_key(1), "Pixel 8")
    assert state()._state == SshKeyActionState.ADD
    self.params.put(ssh.KEYS_PARAM, ssh.with_phone_keys(self.params, GITHUB), block=True)
    button = state()
    assert button._state == SshKeyActionState.REMOVE
    button._handle_button_click()
    assert button._state == SshKeyActionState.ADD and len(ssh.phone_keys(self.params)) == 1

  def test_screens(self):
    phone = PhoneSsh(self.params)
    phone.update(0.)
    assert not phone.shown
    self.api.request({"key": make_key(1), "name": "Pixel 8"})
    phone.update(0.5)
    assert not phone.shown  # once a second
    phone.update(1.5)
    assert phone.shown and phone.code == ssh.check_code(make_key(1)) and phone.code in phone.description() and "Pixel 8" in phone.description()

    page = cast(Any, SimpleNamespace(_phone_ssh=phone))
    offroad = SimpleNamespace(is_offroad=lambda: self.params.get_bool("IsOffroad"))
    with mock.patch.multiple(top, gui_app=mock.DEFAULT, ConfirmDialog=mock.DEFAULT, ui_state=offroad) as mocks:
      top.TopLayout._phone_ssh_prompt(page)
      (text, _), callback = mocks["ConfirmDialog"].call_args.args, mocks["ConfirmDialog"].call_args.kwargs["callback"]
      assert phone.code in text and "Pixel 8" in text
      callback(DialogResult.CANCEL)
      self.params.put_bool("IsOffroad", False, block=True)
      callback(DialogResult.CONFIRM)
      assert not ssh.phone_keys(self.params)
      self.params.put_bool("IsOffroad", True, block=True)
      # the one that was shown ran out, or another's asking since: nothing's allowed, and that one still waits
      ended = mock.call(top.tr(PHONE_SSH_ENDED))
      with mock.patch.object(top, "alert_dialog") as alert, mock.patch.object(ssh.time, "monotonic", return_value=time.monotonic() + ssh.REQUEST_VALID_S):
        callback(DialogResult.CONFIRM)
        assert alert.call_args == ended and not ssh.phone_keys(self.params) and not self.params.get_bool("SshEnabled")
      self.api.forget({"key": make_key(1)})
      self.api.request({"key": make_key(2), "name": "other"})
      with mock.patch.object(top, "alert_dialog") as alert:
        callback(DialogResult.CONFIRM)
        assert alert.call_args == ended and not ssh.phone_keys(self.params)
      request = ssh.pending(self.params)
      assert request is not None and request["key"] == make_key(2)
      self.api.forget({"key": make_key(2)})
      self.api.request({"key": make_key(1), "name": "Pixel 8"})
      with mock.patch.object(top, "alert_dialog") as alert:
        callback(DialogResult.CONFIRM)
        assert not alert.called and ssh.phone_keys(self.params) == [f"{make_key(1)} topview Pixel 8"]
    phone.update(9.)
    assert phone.shown and phone.request is None and "Pixel 8" in phone.description()
    with mock.patch.multiple(mici_top, gui_app=mock.DEFAULT, BigConfirmationDialog=mock.DEFAULT, ui_state=offroad) as mocks:
      mici_top.TopLayoutMici._phone_ssh_prompt(page)
      assert mocks["BigConfirmationDialog"].call_args.kwargs["red"] is True
      mocks["BigConfirmationDialog"].call_args.args[2]()
    phone.update(99.)
    assert not phone.shown and not ssh.phone_keys(self.params)
    self.api.request({"key": make_key(3), "name": "C4"})
    phone.update(999.)
    with mock.patch.multiple(mici_top, gui_app=mock.DEFAULT, BigConfirmationDialog=mock.DEFAULT, ui_state=offroad) as mocks:
      mici_top.TopLayoutMici._phone_ssh_prompt(page)
      assert phone.code in mocks["BigConfirmationDialog"].call_args.args[0]
      confirmed = mocks["BigConfirmationDialog"].call_args.args[2]
      with mock.patch.object(mici_top, "BigDialog") as told, mock.patch.object(ssh.time, "monotonic", return_value=time.monotonic() + ssh.REQUEST_VALID_S):
        confirmed()
        assert told.call_args == mock.call("", mici_top.tr(PHONE_SSH_ENDED)) and not ssh.phone_keys(self.params)
      confirmed()
    assert ssh.phone_keys(self.params) == [f"{make_key(3)} topview C4"]
