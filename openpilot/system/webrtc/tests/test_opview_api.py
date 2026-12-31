import base64
import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from unittest import mock

import requests
import requests.structures

from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui import camera_voice, camera_voice_own
from openpilot.selfdrive.ui.layouts.settings.top_common import SUB_SETTINGS, TOP_TOGGLES
from openpilot.selfdrive.ui.lib import sound_volume
from openpilot.selfdrive.ui.tests.test_camera_voice_own import wav
from openpilot.system.ui.lib.multilang import multilang
from openpilot.system.webrtc import webrtcd
from openpilot.system.webrtc.webrtcd import WebrtcdHandler, WebrtcdHTTPServer, watch_opview_host
from openpilot.top.system.opview_api import osm, server, settings as opview_settings, update
from openpilot.top.system.opview_api.pairing import WRONG_LIMIT, WRONG_WINDOW_S, device_key, device_proof, pairing_code, reset_pairing_code
from openpilot.top.system.opview_api.settings import OPENPILOT_TOGGLES, SECTIONS, SettingsAPI
from openpilot.top.selfdrive.controls.lib.curve_speed.learned import CALIBRATION_SAMPLES, CURVATURES, LearnedCurve

CARS = ["TOYOTA_COROLLA_TSS2", "TOYOTA_RAV4_TSS2"]
COUNTRIES = [("== None ==", ""), ("Taiwan", "TW"), ("United States", "US")]
STATES = [("All States (~4.8 GB)", "All"), ("California", "CA")]
ROUTE = "0000002a--b4c8e1f2d3"


def make_drive(root):
  for seg in range(3):
    d = os.path.join(root, f"{ROUTE}--{seg}")
    os.makedirs(d)
    for name, size in (("qcamera.ts", 100), ("fcamera.hevc", 1000), ("qlog.zst", 10)):
      with open(os.path.join(d, name), "wb") as f:
        f.write(bytes(size))
  os.makedirs(os.path.join(root, "boot"))


@dataclass
class Response:
  status: int
  headers: requests.structures.CaseInsensitiveDict


class TestOpviewAPI(OpenpilotTestCase):
  def setup_method(self):
    patcher = mock.patch.object(SettingsAPI, "_cars_list", return_value=CARS)
    patcher.start()
    self.addCleanup(patcher.stop)
    patcher = mock.patch.object(osm, "fetch_locations", side_effect=lambda menu, first: COUNTRIES if menu == osm.NATIONS_MENU else STATES)
    patcher.start()
    self.addCleanup(patcher.stop)
    self.params = Params()
    self.params.put_bool("IsOffroad", True, block=True)
    tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
    self.root = os.path.join(tmp, "realdata")
    os.makedirs(self.root)
    make_drive(self.root)
    # the API on webrtcd's own HTTP server, as on the device
    self.server = WebrtcdHTTPServer(("127.0.0.1", 0), WebrtcdHandler)
    self.server.opview_api = server.OpviewAPI(self.params, self.root)
    self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
    threading.Thread(target=self.server.serve_forever, daemon=True).start()
    self.addCleanup(self.server.server_close)
    self.addCleanup(self.server.shutdown)
    self.code = pairing_code(self.params)

  def request(self, method, path, auth=True, **kwargs):
    headers = ({server.TOKEN_HEADER: self.code} if auth else {}) | kwargs.pop("headers", {})
    resp = requests.request(method, self.base + path, headers=headers, timeout=10, **kwargs)
    return Response(resp.status_code, resp.headers), resp.content

  def json(self, method, path, auth=True, **kwargs):
    headers = ({server.TOKEN_HEADER: self.code} if auth else {}) | kwargs.pop("headers", {})
    resp = requests.request(method, self.base + path, headers=headers, timeout=10, **kwargs)
    return resp.status_code, resp.json()

  def settings(self, **kwargs):
    status, data = self.json("GET", "/api/settings", **kwargs)
    assert status == 200
    return {s["key"]: s for section in data["settings"] for s in section["settings"]}

  def put(self, key, value):
    return self.json("POST", f"/api/settings/params/{key}", json={"value": value})

  # *** opview off ***

  def test_road_level(self):
    # TOP: the road over or under the other one, the driver's choice: for mapd_manager, paired only
    for level in ("elevated", "surface"):
      status, body = self.json("POST", "/api/road_level", json={"level": level})
      assert status == 200 and body == {"status": "success", "level": level}
      asked = self.params.get("MapRoadLevel")
      assert asked["level"] == level and 0 <= time.monotonic() - asked["t"] < 5
    for bad in ({"level": "either"}, {"level": 1}, {"level": ["elevated"]}, {}, ["elevated"], "elevated"):
      assert self.json("POST", "/api/road_level", json=bad)[0] == 400, bad
    assert self.json("POST", "/api/road_level", data=b"{")[0] == 400
    assert self.json("GET", "/api/road_level")[0] == 405
    assert self.json("POST", "/api/road_level", auth=False, json={"level": "elevated"})[0] == 401
    assert self.params.get("MapRoadLevel")["level"] == "surface"

  def test_home_and_ssh(self):
    # TOP: topview's first page: with the code only (test_opview_ssh.py)
    assert self.json("GET", "/api/init", auth=False)[1]["top"]["home"] is True
    key = "ssh-ed25519 " + base64.b64encode(b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes(32)).decode()
    asked = {"key": key, "name": "phone", "enabled": True, "nonce": "a" * 32}
    paths = [("GET", "/api/home"), ("POST", "/api/home/offroad_mode"), ("GET", "/api/ssh")]
    paths += [("POST", f"/api/ssh/{action}") for action in ("key", "request", "forget", "host")]
    for method, path in paths:
      assert self.json(method, path, auth=False, json=asked)[0] == 401, path
    assert not self.params.get("OpviewSshRequest") and not self.params.get_bool("dp_device_offroad")
    assert self.json("POST", "/api/home/offroad_mode", json=asked) == (200, {"offroad": True, "offroad_mode": True, "car_model": "", "car": ""})
    status, body = self.json("POST", "/api/ssh/request", json=asked)
    assert status == 200 and body["state"] == "waiting" and not self.params.get("GithubSshKeys")
    assert self.json("POST", "/api/ssh/request", json={"key": "ssh-rsa AAAA"})[1]["code"] == "ssh_key"
    assert self.json("POST", "/api/ssh/allow", json=asked)[0] == 404  # on the device only

  def test_update(self):
    # TOP: a newer TOP, from the phone. With the code only, parked only, and only what was found (test_opview_update.py)
    api = self.server.opview_api.update
    for key, value in (("Version", "1.0.0.1 DEV."), ("GitBranch", "TOP1001"), ("GitCommit", "a" * 40), ("UpdaterState", "idle")):
      self.params.put(key, value, block=True)
    asked = {"branch": "TOP1002", "commit": "bbbbbbb"}
    with mock.patch.object(update, "look", return_value=[update.Commit("TOP1002", "b" * 40, 5, "x", "1.0.0.2 DEV.")]) as look, \
         mock.patch.object(update, "topviews", return_value=set()), mock.patch.object(api, "_start_thread") as run:
      for method, path in (("GET", "/api/update"), ("POST", "/api/update/check"), ("POST", "/api/update/start"), ("POST", "/api/update/install")):
        assert self.json(method, path, auth=False, json=asked)[0] == 401, path
      assert not look.called and not run.called
      assert self.json("POST", "/api/update/start", json=asked)[1]["code"] == "update_gone"  # not looked for yet
      status, body = self.json("GET", "/api/update")
      assert status == 200 and body["offroad"] is True and body["installed"]["topview"]
      for _ in range(100):
        if not (body := self.json("GET", "/api/update")[1])["checking"]:
          break
        time.sleep(0.02)
      assert [(u["kind"], u["branch"], u["commit"]) for u in body["updates"]] == [("release", "TOP1002", "bbbbbbb")]
      self.params.put_bool("IsOffroad", False, block=True)
      status, body = self.json("POST", "/api/update/start", json=asked)
      assert status == 409 and body["code"] == "onroad" and not run.called
      status, body = self.json("POST", "/api/update/check", json={})
      assert status == 409 and body["code"] == "onroad" and look.call_count == 1
      self.params.put_bool("IsOffroad", True, block=True)
      assert self.json("GET", "/api/update/start")[0] == 405 and self.json("POST", "/api/update", json={})[0] == 405
      assert self.json("POST", "/api/update/other", json={})[0] == 404 and self.json("POST", "/api/update/start", json=[1])[0] == 400
      assert self.json("POST", "/api/update/start", json={**asked, "branch": "main"})[1]["code"] == "update_gone" and not run.called
      status, body = self.json("POST", "/api/update/start", json=asked)
      assert status == 200 and body["state"] == "starting" and body["target"] == "TOP1002" and run.call_count == 1

  def test_lan_needs_opview_on(self):
    # TOP (M1): webrtcd runs on for livestream or notcar with opview off: nothing for the LAN then, on every request
    with mock.patch("openpilot.system.webrtc.webrtcd.lan_client", return_value=True):
      self.params.put_bool("dp_dev_opview", False, block=True)
      for method, path in (("GET", "/api/settings"), ("GET", f"/download/{ROUTE}--2/qcamera.ts"), ("POST", "/stream"),
                           ("GET", "/schema"), ("GET", "/api/init")):
        assert self.request(method, path)[0].status == 403, path
      self.params.put_bool("dp_dev_opview", True, block=True)
      assert self.request("GET", "/api/settings")[0].status == 200
    # this device itself (athenad, comma connect) with it off
    self.params.put_bool("dp_dev_opview", False, block=True)
    assert self.request("GET", "/api/settings")[0].status == 200

  def test_only_by_address_or_name(self):
    # TOP (F-27): a web page's own name pointed at the device (DNS rebinding), or a post from another site
    port = self.server.server_address[1]
    assert self.request("GET", "/api/init", headers={"Host": f"evil.example:{port}"})[0].status == 403
    assert self.request("POST", "/notify", json={}, headers={"Origin": "http://evil.example"})[0].status == 403
    assert self.request("GET", "/api/init", headers={"Host": f"localhost:{port}"})[0].status == 200
    assert self.request("GET", "/api/init", headers={"Origin": self.base})[0].status == 200

  def test_notify_from_this_device_only(self):
    # TOP: anyone on the LAN could send every live view a message, comma connect's too
    self.params.put_bool("dp_dev_opview", True, block=True)
    self.server.state = webrtcd.ServerState()
    with mock.patch.object(webrtcd, "handle_post_notify", mock.Mock()) as notify, \
         mock.patch.object(WebrtcdHandler, "_run", return_value=(200, b"OK", "text/plain")):
      with mock.patch.object(webrtcd, "lan_client", return_value=True):
        assert self.request("POST", "/notify", json={"type": "disconnect"})[0].status == 403 and not notify.called
      assert self.request("POST", "/notify", json={"type": "x"})[0].status == 200 and notify.called

  def test_request_body_limit(self):
    # TOP (F-25): webrtcd and the opview API read whatever Content-Length said into memory
    import http.client
    port = self.server.server_address[1]
    for length, status in ((str(webrtcd.MAX_BODY + 1), 413), ("10" * 20, 413), ("abc", 400), ("-1", 400)):
      conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
      conn.putrequest("POST", "/api/settings/params/QuietDrive")
      conn.putheader("Content-Length", length)
      conn.putheader(server.TOKEN_HEADER, self.code)
      conn.endheaders()  # no body: the answer comes before any of it is read
      assert conn.getresponse().status == status, length
      conn.close()
    assert self.put("QuietDrive", True)[0] == 200  # a body within the limit
    # in chunks it has no length: refused, not answered as if there was none and its rest taken for the next request
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.putrequest("POST", "/api/settings/params/QuietDrive")
    conn.putheader("Transfer-Encoding", "chunked")
    conn.putheader(server.TOKEN_HEADER, self.code)
    conn.endheaders()
    sock = conn.sock
    answer = conn.getresponse()
    assert answer.status == 411 and answer.read()
    assert sock.recv(1024) == b""  # closed
    conn.close()

  def test_failure_without_its_message(self):
    # what went wrong inside is for the log: paths, what was sent
    with mock.patch.object(self.server.opview_api.settings, "schema", side_effect=OSError(2, "gone", "/data/secret")), \
         mock.patch.object(server.cloudlog, "exception") as logged:
      status, body = self.json("GET", "/api/settings")
    assert (status, body) == (500, {"error": "FileNotFoundError"}) and logged.called
    # webrtcd's own
    self.server.state = webrtcd.ServerState()
    with mock.patch.object(webrtcd, "handle_get_schema", mock.Mock()), \
         mock.patch.object(WebrtcdHandler, "_run", side_effect=OSError(2, "gone", "/data/secret")), \
         self.assertLogs("webrtcd", "ERROR") as logs:
      status, body = self.json("GET", "/schema")
    assert (status, body) == (500, {"error": "exception", "message": "FileNotFoundError"}) and "/data/secret" in logs.output[0]

  def test_quiet_connection_closed(self):
    # TOP (F-25): a request sent bit by bit (or none) kept one of the server's threads for good
    import socket
    assert WebrtcdHandler.timeout == webrtcd.SOCKET_TIMEOUT == 60.
    with mock.patch.object(WebrtcdHandler, "timeout", 0.3):
      conn = socket.create_connection(("127.0.0.1", self.server.server_address[1]), timeout=5)
      conn.sendall(b"GET /api/init HTTP/1.1\r\nHost: 127.0.0.1\r\n")  # never finished
      t0 = time.monotonic()
      assert conn.recv(1024) == b""  # closed by the server
      assert time.monotonic() - t0 < 3
      conn.close()
    assert self.request("GET", "/api/init")[0].status == 200  # the server goes on

  def test_quiet_stalled_body(self):
    # TOP (F-25): a body that stops coming times the socket out inside the API: that's the client gone, as a cut
    # connection, not a failure to log with its traceback (and answer on the stalled socket)
    import socket
    with mock.patch.object(WebrtcdHandler, "timeout", 0.3), mock.patch.object(server.cloudlog, "exception") as logged:
      conn = socket.create_connection(("127.0.0.1", self.server.server_address[1]), timeout=5)
      head = f"POST /api/settings/params/QuietDrive HTTP/1.1\r\nHost: 127.0.0.1\r\n{server.TOKEN_HEADER}: {self.code}\r\n"
      conn.sendall((head + "Content-Type: application/json\r\nContent-Length: 20\r\n\r\n{\"value\"").encode())  # the rest never comes
      assert conn.recv(1024) == b""  # closed, no answer
      conn.close()
      time.sleep(0.2)  # the handler thread returns after the close
      logged.assert_not_called()
    assert self.request("GET", "/api/init")[0].status == 200  # the server goes on

  def test_trickled_request_cut(self):
    # TOP (F-25): a request sent a byte at a time, each within the socket timeout, kept a server thread for good
    import socket
    from openpilot.top.system.request_deadline import RequestDeadline
    assert issubclass(WebrtcdHandler, RequestDeadline)
    with mock.patch.object(WebrtcdHandler, "request_deadline", 0.5):
      conn = socket.create_connection(("127.0.0.1", self.server.server_address[1]), timeout=5)
      conn.sendall(f"POST /api/settings/params/QuietDrive HTTP/1.1\r\nHost: 127.0.0.1\r\n{server.TOKEN_HEADER}: {self.code}\r\n".encode())
      t0, closed = time.monotonic(), False
      while not closed and time.monotonic() - t0 < 3.:
        try:
          conn.sendall(b"X")
          conn.settimeout(0.05)
          closed = conn.recv(1024) == b""
        except TimeoutError:
          pass
        except OSError:
          closed = True
      conn.close()
      assert closed and time.monotonic() - t0 < 1.5
    assert self.request("GET", "/api/init")[0].status == 200  # the server goes on

  def test_host_follows_opview(self):
    # TOP (M1): webrtcd ends (manager starts it again) once its address doesn't match the toggle
    for opview, host, ends in ((True, "0.0.0.0", False), (False, "0.0.0.0", True), (False, "127.0.0.1", False),
                               (True, "127.0.0.1", True)):
      self.params.put_bool("dp_dev_opview", opview, block=True)
      shutdown = mock.Mock()
      assert watch_opview_host(host, self.params, shutdown) == ends, (opview, host)
      assert shutdown.called == ends

  def test_camera_voice(self):
    # TOP: the speed camera's words in the phone's voice (camera_voice_own.py). With the code only, parked only, whole or not at all
    self.params.put_bool("SpeedCameraVoice", True, block=True)
    self.params.put("LanguageSetting", "zh-CHT", block=True)
    path = "/api/camera_voice"
    assert self.json("GET", "/api/init", auth=False)[1]["top"]["camera_voice"] is True
    assert self.json("GET", path, auth=False)[0] == 401 and self.json("POST", f"{path}/reset", auth=False, json={})[0] == 401
    status, state = self.json("GET", path)
    assert status == 200 and state["voice"] is None and state["offroad"] and state["spoken"] and not state["incomplete"]
    assert state["sample"] == "前方五百公尺，測速照相，限速七十公里。"
    names = [s["name"] for s in state["sentences"]]
    assert {*names} == {*camera_voice.WORDS} and all(s["text"] for s in state["sentences"])

    sound = base64.b64encode(wav(1.5)).decode()
    assert self.json("POST", f"{path}/start", json={}) == (200, {"status": "success"})
    for name in names[:-1]:
      status, answer = self.json("POST", f"{path}/clip", json={"name": name, "wav": sound})
      assert status == 200 and answer["name"] == name and 0.9 < answer["seconds"] < 1.2
    status, answer = self.json("POST", f"{path}/save", json={"voice": "cmn-tw-x-ctc-local"})
    assert (status, answer["code"]) == (409, "voice_missing") and names[-1] in answer["error"]
    assert self.json("GET", path)[1]["voice"] is None

    for body, code in (({"name": "../x", "wav": sound}, "voice_name"), ({"name": ["ahead"], "wav": sound}, "voice_name"), ({}, "voice_name"),
                       ({"name": names[0]}, "voice_clip"), ({"name": names[0], "wav": 5}, "voice_clip"), ({"name": names[0], "wav": "%%"}, "voice_clip"),
                       ({"name": names[0], "wav": base64.b64encode(wav(1.5, loud=0.)).decode()}, "voice_silent")):
      status, answer = self.json("POST", f"{path}/clip", json=body)
      assert (status, answer["code"]) == (400, code), body

    # not while driving: soundd has its clips already
    self.params.put_bool("IsOffroad", False, block=True)
    for action, body in (("start", {}), ("clip", {"name": names[-1], "wav": sound}), ("save", {"voice": "x"}), ("reset", {})):
      status, answer = self.json("POST", f"{path}/{action}", json=body)
      assert (status, answer["code"]) == (409, "onroad"), action
    assert self.json("GET", path)[1]["offroad"] is False
    self.params.put_bool("IsOffroad", True, block=True)

    assert self.json("POST", f"{path}/clip", json={"name": names[-1], "wav": sound})[0] == 200
    status, state = self.json("POST", f"{path}/save", json={"voice": "cmn-tw-x-ctc-local"})
    assert status == 200 and state["voice"] == "cmn-tw-x-ctc-local" and not state["incomplete"] and state["missing"] == []
    with mock.patch.object(camera_voice_own, "missing", return_value=["mobile"]):
      assert self.json("GET", path)[1]["missing"] == ["常有移動測速，"]
    assert (camera_voice_own.load() or ("",))[0] == "cmn-tw-x-ctc-local"
    assert self.json("POST", f"{path}/save", json={"voice": "x"})[1]["code"] == "voice_missing"  # those were used
    # begun again: nothing of the last time in it
    self.json("POST", f"{path}/clip", json={"name": names[0], "wav": sound})
    self.json("POST", f"{path}/start", json={})
    assert names[0] in self.json("POST", f"{path}/save", json={})[1]["error"]

    self.params.put("LanguageSetting", "en", block=True)
    assert self.json("GET", path)[1]["spoken"] is False
    self.params.put("LanguageSetting", "zh-CHS", block=True)
    self.params.put_bool("SpeedCameraVoice", False, block=True)
    assert self.json("GET", path)[1]["spoken"] is False
    for _ in range(2):  # also with nothing there
      assert self.json("POST", f"{path}/reset", json={})[1]["voice"] is None
    assert camera_voice_own.load() is None

  # *** pairing ***

  def test_pairing_code(self):
    assert len(self.code) == 6 and self.code.isdigit()
    assert pairing_code(self.params) == self.code

  def test_init_is_open(self):
    status, data = self.json("GET", "/api/init", auth=False)
    assert status == 200
    assert data["isOffroad"] is True
    assert data["top"]["api"] == server.API_VERSION
    assert data["top"]["camera_switch"] is True  # topview asks for the other camera on the same connection
    assert data["top"]["live_picture"] is True  # and for no pictures behind another app

  def test_same_device(self):
    # TOP: a paired app sends its code only to the device it was paired with: another one can say it's this one, but not prove it
    nonce = "0123456789abcdef" * 2
    assert "proof" not in self.json("GET", "/api/init", auth=False)[1]["top"]  # older apps
    assert "proof" not in self.json("GET", "/api/init", auth=False, params={"nonce": "../x"})[1]["top"]
    assert self.json("GET", "/api/device_key", auth=False) == (401, {"error": "pairing code required", "code": "unpaired"})
    assert self.json("POST", "/api/device_key", json={})[0] == 405
    resp, body = self.request("GET", "/api/device_key")
    assert resp.status == 200 and resp.headers["Cache-Control"] == "no-store"
    key = json.loads(body)["key"]
    assert key == device_key(self.params) == self.params.get("OpviewDeviceKey")

    # the address is the one the app reached it at
    proof = self.json("GET", "/api/init", auth=False, params={"nonce": nonce})[1]["top"]["proof"]
    assert proof == device_proof(self.params, nonce, "127.0.0.1")
    if sys.platform == "linux":  # all of 127.0.0.0/8 is this computer there: the same server under two addresses, as on two networks
      both = WebrtcdHTTPServer(("0.0.0.0", 0), WebrtcdHandler)
      both.opview_api = self.server.opview_api
      threading.Thread(target=both.serve_forever, daemon=True).start()
      self.addCleanup(both.server_close)
      self.addCleanup(both.shutdown)
      for address in ("127.0.0.1", "127.0.0.2"):
        top = requests.get(f"http://{address}:{both.server_address[1]}/api/init", params={"nonce": nonce}, timeout=10).json()["top"]
        assert top["proof"] == device_proof(self.params, nonce, address), address
    assert key not in self.request("GET", "/api/init", auth=False, params={"nonce": nonce})[1].decode()

    reset_pairing_code(self.params)  # with another code it's another key
    assert self.json("GET", "/api/init", auth=False, params={"nonce": nonce})[1]["top"]["proof"] != proof
    assert self.json("GET", "/api/device_key")[0] == 401  # the old code doesn't get it

  def test_init_hud_settings(self):
    self.params.put_bool("IsMetric", False, block=True)
    self.params.put("SpeedLimitMode", 2, block=True)
    self.params.put_bool("TimSignals", True, block=True)
    self.params.put_bool("DrivingPersonalitiesUIWheel", False, block=True)
    status, data = self.json("GET", "/api/init", auth=False)
    assert status == 200
    assert data["top"]["hud"] == {"is_metric": False, "speed_limit_mode": 2, "speed_limit_sign": "cameras", "tim_signals": True,
                                  "personality_wheel": False, "long_control": True}  # no car yet
    self.params.put("SpeedLimitSign", 1, block=True)
    assert self.json("GET", "/api/init", auth=False)[1]["top"]["hud"]["speed_limit_sign"] == "always"
    # the acceleration personality's gauge isn't there on a car with its own cruise control, as on the device
    for CP, alpha, there in ((car.CarParams(openpilotLongitudinalControl=True), False, True), (car.CarParams(), False, False),
                             (car.CarParams(alphaLongitudinalAvailable=True), False, False), (car.CarParams(alphaLongitudinalAvailable=True), True, True)):
      self.params.put("CarParamsPersistent", CP.to_bytes(), block=True)
      self.params.put_bool("AlphaLongitudinalEnabled", alpha, block=True)
      _, data = self.json("GET", "/api/init", auth=False)
      assert data["top"]["hud"]["long_control"] == there, (CP, alpha)

  def test_acceleration_personality(self):
    # a tap on topview's gauge
    for value in (0, 1, 2, 3):
      status, data = self.json("POST", "/api/settings/params/AccelPersonality", json={"value": value})
      assert status == 200 and data["value"] == value and self.params.get("AccelPersonality") == value
    assert self.json("POST", "/api/settings/params/AccelPersonality", json={"value": 4})[0] == 400

  @parameterized.expand([("/api/settings",), ("/api/files",), ("/api/routes",), (f"/media/{ROUTE}--0/qcamera.ts",),
                         (f"/download/{ROUTE}--0/fcamera.hevc",), ("/api/settings/params/QuietDrive",)])
  def test_needs_pairing_code(self, path):
    resp, _ = self.request("GET", path, auth=False)
    assert resp.status == 401
    resp, _ = self.request("GET", path, auth=False, params={"token": "000000" if self.code != "000000" else "111111"})
    assert resp.status == 401
    resp, _ = self.request("GET", path, auth=False, params={"token": self.code})
    assert resp.status == 200

  def test_too_many_wrong_codes(self):
    # TOP: a 6 digit code could be found by trying them all
    wrong = [f"{(int(self.code) + n) % 10**6:06d}" for n in range(1, WRONG_LIMIT + 1)]
    for _ in range(3):  # none, and the same wrong one with every request (the device's code changed): not tries
      assert self.json("GET", "/api/settings", auth=False) == (401, {"error": "pairing code required", "code": "unpaired"})
      assert self.json("GET", "/api/routes", auth=False, params={"token": wrong[0]})[0] == 401
    for code in wrong[1:]:
      assert self.json("GET", "/api/settings", auth=False, headers={server.TOKEN_HEADER: code})[1]["code"] == "unpaired"
    resp, body = self.request("GET", "/api/settings")  # the right one isn't told from another then
    body = json.loads(body)
    assert resp.status == 429 and body["code"] == "too_many_attempts" and 0 < body["retry_after"] <= WRONG_WINDOW_S
    assert resp.headers["Retry-After"] == str(body["retry_after"])
    assert self.request("GET", f"/media/{ROUTE}--0/qcamera.ts", auth=False, params={"token": self.code})[0].status == 429
    assert self.json("GET", "/api/settings", auth=False)[0] == 401  # without a code: pair first, as ever
    assert self.json("GET", "/api/init", auth=False)[0] == 200

  def test_init_stream_pairing(self):
    for on in (False, True):
      self.params.put_bool("OpviewStreamPairing", on, block=True)
      assert self.json("GET", "/api/init", auth=False)[1]["top"]["stream_pairing"] is on
    self.params.remove("OpviewStreamPairing")  # by default
    assert self.json("GET", "/api/init", auth=False)[1]["top"]["stream_pairing"] is True
    self.params.put_bool("dp_dev_opview", True, block=True)
    self.params.put_bool("fleetmanager", True, block=True)
    for key in ("OpviewStreamPairing", "FleetManagerPairing"):
      # off is for the device only: whoever has the code once could leave the live view and the drives open to the whole network.
      # Nothing saved yet is on
      for saved in (None, True):
        if saved is None:
          self.params.remove(key)
        else:
          self.params.put_bool(key, saved, block=True)
        setting = self.settings(params={"lang": "en"})[key]
        assert (setting["type"], setting["current_value"], setting["enabled"]) == ("toggle_item", True, False), (key, saved)
        assert setting["disabled_reason"] == "For security, this can only be turned off on the device."
        assert self.settings(params={"lang": "zh-CHT"})[key]["disabled_reason"] == "為了安全，只能在裝置上關閉。"
        status, body = self.put(key, False)
        assert (status, body["error"]) == (409, self.settings()[key]["disabled_reason"])
        assert self.params.get(key) is saved
        for value in (0, "false", None):
          assert self.put(key, value)[0] == 409 and self.params.get(key) is saved, value
      # nor with its page off, where it isn't shown
      parent = "dp_dev_opview" if key == "OpviewStreamPairing" else "fleetmanager"
      self.params.put_bool(parent, False, block=True)
      assert key not in self.settings() and self.put(key, False)[0] == 409 and self.params.get(key) is True
      self.params.put_bool(parent, True, block=True)
      # turned off on the device: on again from the phone, and not off again
      self.params.put_bool(key, False, block=True)
      setting = self.settings()[key]
      assert (setting["current_value"], setting["enabled"], "disabled_reason" in setting) == (False, True, False), key
      for _ in range(2):  # and from a page that still has it off
        assert self.put(key, True)[0] == 200 and self.params.get(key) is True
      assert self.put(key, False)[0] == 409 and self.params.get(key) is True

  # *** settings ***

  def test_schema(self):
    s = self.settings()
    assert s["QuietDrive"]["type"] == "toggle_item" and s["QuietDrive"]["enabled"]
    assert s["CarModel"]["type"] == "select_item" and s["CarModel"]["options"][1:] == CARS
    assert s["LongitudinalPersonality"]["options"] == ["Aggressive", "Standard", "Relaxed"]
    assert s["LongitudinalPersonality"]["current_value"] == 1
    assert s["AccelPersonality"]["current_value"] == 3  # unset is stock
    assert s["SpeedLimitValueOffset"]["min_val"] == -30 and s["SpeedLimitValueOffset"]["max_val"] == 30
    assert s["dp_dev_opview"]["enabled"] is False  # would cut the app off

  def test_schema_translated(self):
    en = self.settings()
    zh = self.settings(params={"lang": "zh-CHT"})
    assert zh["dp_dev_opview"]["title"] == "啟用 opview"
    assert zh["LongitudinalPersonality"]["title"] != en["LongitudinalPersonality"]["title"]
    for key in ("SpeedLimitMode", "SpeedLimitPolicy", "SpeedLimitOffsetType"):  # a line for each option
      lines = zh[key]["description"].split("<br>")
      assert len(lines) == len(zh[key]["options"]) and all(re.search("[\u4e00-\u9fff]", line) for line in lines), lines
      assert en[key]["description"].count("<br>") == len(lines) - 1
    tw = self.settings(headers={"Accept-Language": "zh-TW,zh;q=0.9"})
    assert tw["dp_dev_opview"]["title"] == "啟用 opview"

  def test_sorted(self):
    # by what they're for, each once, none left out (at the end, under TOP's name), an option right after its setting
    api = SettingsAPI(self.params)
    with mock.patch.object(osm.OsmSettings, "keys", return_value=[osm.TW_SOURCE, osm.FREEWAY, *osm.KEYS]):
      sections = api.sections()
      assert sections[-1] == ("TOP", [])
      keys = [s.key for _, items in sections for s in items]
      assert sorted(keys) == sorted(key for _, section in SECTIONS for key in section) and len(set(keys)) == len(keys)
      assert {*OPENPILOT_TOGGLES, *(param for param, *_ in TOP_TOGGLES)} <= set(keys)
      for option, setting in SUB_SETTINGS.items():
        assert keys.index(option) == keys.index(setting) + 1, option
      for key in ("QuietDrive", "SpeedCameraVoice"):
        assert keys[keys.index(key) + 1] in (sound_volume.ALERTS, sound_volume.CAMERA)
      with mock.patch.object(opview_settings, "TOP_TOGGLES", [*TOP_TOGGLES, ("NewOne", "New", "", "road.png")]):
        title, items = api.sections()[-1]
        assert title == "TOP" and [s.key for s in items] == ["NewOne"]

  def test_sections(self):
    # what's shown now: no section with nothing in it
    def titles():
      sections = self.json("GET", "/api/settings", params={"lang": "zh-CHT"})[1]["settings"]
      assert all(section["settings"] for section in sections)
      return [section["title"] for section in sections]
    self.params.put("OsmLocationName", "US", block=True)
    without = titles()
    assert without == ["裝置", "加減速與跟車", "車輛", "轉向與變換車道", "彎道減速", "速限控制", "導航與路況", "地圖與速限資料", "警示、音量與螢幕",
                       "手機連線與行車檔案"]
    self.params.put("OsmLocationName", "TW", block=True)
    assert [title for title in titles() if title not in without] == ["測速與取締提示"]

  def test_device_language(self):
    # the device's own, not the phone's: the names are in their own languages, in the UI's order
    codes = list(multilang.languages.values())
    item = self.settings(params={"lang": "zh-CHT"})["LanguageSetting"]
    assert item["title"] == "裝置語言" and item["options"] == list(multilang.languages) and item["enabled"]
    assert item["current_value"] == codes.index("en")
    assert self.put("LanguageSetting", codes.index("zh-CHT")) == \
      (200, {"status": "success", "key": "LanguageSetting", "value": codes.index("zh-CHT")})
    assert self.params.get("LanguageSetting") == "zh-CHT"
    assert self.settings()["LanguageSetting"]["current_value"] == codes.index("zh-CHT")
    self.params.put("LanguageSetting", "main_ja", block=True)  # as older versions saved it
    assert self.settings()["LanguageSetting"]["current_value"] == codes.index("ja")
    for value in (len(codes), -1, "zh-CHT", True, None):
      assert self.put("LanguageSetting", value)[0] == 400, value
    self.params.put_bool("IsOffroad", False, block=True)
    item = self.settings()["LanguageSetting"]
    assert not item["enabled"] and item["disabled_reason"]
    assert self.put("LanguageSetting", 0)[0] == 409 and self.params.get("LanguageSetting") == "main_ja"

  def test_toggle(self):
    assert self.put("QuietDrive", True) == (200, {"status": "success", "key": "QuietDrive", "value": True})
    assert self.params.get_bool("QuietDrive")
    assert self.json("GET", "/api/settings/params/QuietDrive") == (200, {"key": "QuietDrive", "value": True})
    assert self.settings()["QuietDrive"]["current_value"] is True

  def test_nnff_side_effects(self):
    assert self.put("NNFF", True)[0] == 200
    assert self.params.get_bool("OnroadCycleRequested")
    assert self.params.get_bool("DisableLateralLagLearning")
    s = self.settings()["DisableLateralLagLearning"]
    assert not s["enabled"] and s["disabled_reason"]
    assert self.put("DisableLateralLagLearning", False)[0] == 409

  def test_curve_speed_reset(self):
    # TOP: right after Learn Turn Speeds, how much it learned and resetting it, with the car off only
    self.params.put_bool("CurveSpeedLearning", True, block=True)
    keys = [item["key"] for section in self.json("GET", "/api/settings")[1]["settings"] for item in section["settings"]]
    assert keys[keys.index("CurveSpeedLearning") + 1] == "CurveSpeedReset"
    item = self.settings()["CurveSpeedReset"]
    assert item["type"] == "button_item" and item["enabled"] and item["current_value"] == "0%" and item["button"] == "RESET"
    curve = LearnedCurve()
    for _ in range(CALIBRATION_SAMPLES * 12):
      curve.observe(CURVATURES[3], 2.3)
    self.params.put("CurveSpeedLearned", curve.document(), block=True)
    assert self.settings()["CurveSpeedReset"]["current_value"] == "4%"
    self.params.put_bool("IsOffroad", False, block=True)
    item = self.settings()["CurveSpeedReset"]
    assert not item["enabled"] and item["disabled_reason"]
    assert self.put("CurveSpeedReset", True)[0] == 409 and self.params.get("CurveSpeedLearned")
    self.params.put_bool("IsOffroad", True, block=True)
    assert self.put("CurveSpeedReset", True)[0] == 200
    assert self.params.get("CurveSpeedLearned") is None and self.settings()["CurveSpeedReset"]["current_value"] == "0%"
    self.params.put("CurveSpeedLearned", {"version": 9}, block=True)  # not one: shown as such, reset clears it
    assert self.settings()["CurveSpeedReset"]["current_value"] == "-"

  def test_options_of_a_setting(self):
    # TOP: there only while their setting is on, as on the device; the app reads the settings again after each change
    for sub, parent in SUB_SETTINGS.items():
      for on in (False, True):
        self.params.put_bool(parent, on, block=True)
        assert (sub in self.settings()) == on and parent in self.settings(), (sub, on)
      # an app that still shows it can write it
      self.params.put_bool(parent, False, block=True)
      assert self.put(sub, True)[0] == 200

  def test_onroad_locks_restart_settings(self):
    self.params.put_bool("IsOffroad", False, block=True)
    status, data = self.put("NNFF", True)
    assert status == 409 and data["error"]
    assert not self.params.get_bool("NNFF")
    assert self.put("QuietDrive", True)[0] == 200  # plain toggles still work while driving

  def test_car_model_while_driving(self):
    # TOP (F-14): it applies when the device starts (launch_env.sh), so not from the phone while driving
    self.params.put_bool("IsOffroad", False, block=True)
    item = self.settings()["CarModel"]
    assert not item["enabled"] and item["disabled_reason"] and "Reboot" in item["description"]
    assert self.put("CarModel", CARS[1])[0] == 409
    assert self.params.get("CarModel") != CARS[1]
    self.params.put_bool("IsOffroad", True, block=True)
    assert self.put("CarModel", CARS[1])[0] == 200

  def test_lock_param(self):
    self.params.put_bool("RecordFrontLock", True, block=True)
    assert self.put("RecordFront", True)[0] == 409

  def test_rejects(self):
    assert self.put("DongleId", "x")[0] == 403
    assert self.put("dp_dev_opview", False)[0] == 409
    assert self.put("QuietDrive", 1)[0] == 400
    assert self.put("LongitudinalPersonality", 3)[0] == 400
    assert self.put("LongitudinalPersonality", True)[0] == 400
    assert self.put("SpeedLimitValueOffset", 31)[0] == 400
    assert self.put("CarModel", "NOT_A_CAR")[0] == 400
    resp, _ = self.request("POST", "/api/settings/params/QuietDrive", data=b"nope")
    assert resp.status == 400

  def test_choices(self):
    assert self.put("LongitudinalPersonality", 0)[0] == 200
    assert self.params.get("LongitudinalPersonality") == 0
    assert self.put("SpeedLimitValueOffset", -5)[0] == 200
    assert self.params.get("SpeedLimitValueOffset") == -5
    assert self.put("CarModel", CARS[1])[0] == 200
    assert self.params.get("CarModel") == CARS[1]

  def test_experimental_mode(self):
    assert self.put("ExperimentalMode", True)[0] == 409  # car never seen
    CP = car.CarParams.new_message(openpilotLongitudinalControl=True)
    self.params.put("CarParamsPersistent", CP.to_bytes(), block=True)
    assert self.put("ExperimentalMode", True)[0] == 200
    assert self.params.get_bool("ExperimentalMode")

    CP = car.CarParams.new_message(openpilotLongitudinalControl=False)
    self.params.put("CarParamsPersistent", CP.to_bytes(), block=True)
    assert not self.settings()["ExperimentalMode"]["enabled"]
    assert self.put("ExperimentalMode", False)[0] == 409
    # TOP (B-53): kept on stock ACC (it was removed, for every car after), shown off there as it is
    assert self.params.get_bool("ExperimentalMode") and self.settings()["ExperimentalMode"]["current_value"] is False

  # *** OSM ***

  def test_navigation(self):
    # with its options right after it, apart from the maps' and TOP's others; turning it on turns opview on
    status, data = self.json("GET", "/api/settings")
    assert status == 200
    sections = {section["title"]: [s["key"] for s in section["settings"]] for section in data["settings"]}
    assert sections["Navigation and Traffic"][:4] == ["NavigationEnabled", "SmartCruiseControlNav", "NavTurnDesire", "MapAlwaysOn"]
    status, data = self.json("GET", "/api/settings", params={"lang": "zh-CHT"})
    zh = {section["title"]: section["settings"] for section in data["settings"]}
    assert zh["導航與路況"][0]["title"] == "導航（alpha）" and "8082/nav" in zh["導航與路況"][0]["description"]
    assert [s["title"] for s in zh["導航與路況"][1:3]] == ["導航轉彎減速", "導航轉彎"]
    self.params.put_bool("dp_dev_opview", False, block=True)
    with mock.patch("openpilot.system.webrtc.webrtcd.lan_client", return_value=False):
      assert self.put("NavigationEnabled", True)[0] == 200
    assert self.params.get_bool("NavigationEnabled") and self.params.get_bool("dp_dev_opview")
    assert self.put("dp_dev_opview", False)[0] == 409  # read only from the phone, as before

  def test_osm_items(self):
    self.params.put("MapdVersion", "v1.2.3", block=True)
    s = self.settings()
    assert s["MapdVersion"]["type"] == "text_item" and s["MapdVersion"]["current_value"] == "v1.2.3"
    assert s["OsmMaps"]["type"] == "button_item" and s["OsmMaps"]["button"] == "DELETE" and s["OsmMaps"]["confirm"]
    assert s["OsmLocationTitle"]["options"] == [c[0] for c in COUNTRIES]
    assert s["OsmLocationTitle"]["current_value"] == "== None =="
    assert "OsmDbUpdate" not in s and "OsmStateTitle" not in s  # like the panel: no country yet
    assert self.put("MapdVersion", "x")[0] == 409

  def test_osm_country_and_state(self):
    assert self.put("OsmLocationTitle", "United States")[0] == 200
    assert self.params.get("OsmLocationName") == "US" and self.params.get_bool("OsmLocal")
    s = self.settings()
    assert s["OsmStateTitle"]["options"] == [st[0] for st in STATES] and "OsmDbUpdate" in s
    assert self.put("OsmStateTitle", "California")[0] == 200
    assert self.params.get("OsmStateName") == "CA"

    assert self.put("OsmLocationTitle", "Taiwan")[0] == 200
    assert self.params.get("OsmLocationName") == "TW"
    assert self.params.get("OsmStateTitle") is None  # cleared outside the US
    assert "OsmStateTitle" not in self.settings()

    assert self.put("OsmLocationTitle", "== None ==")[0] == 200
    assert self.params.get("OsmLocationName") is None and self.params.get("OsmLocationTitle") is None
    assert self.put("OsmLocationTitle", "Atlantis")[0] == 400

  def test_osm_update_and_delete(self):
    self.put("OsmLocationTitle", "Taiwan")
    assert self.put("OsmDbUpdate", 1)[0] == 400
    assert self.put("OsmDbUpdate", True)[0] == 200
    assert self.params.get_bool("OsmDbUpdatesCheck")
    assert not self.settings()["OsmDbUpdate"]["enabled"]  # until mapd picks it up

    with mock.patch.object(osm.OsmState, "delete_maps") as delete_maps:
      assert self.put("OsmMaps", True)[0] == 200
      for _ in range(100):
        if delete_maps.called:
          break
        time.sleep(0.01)
      delete_maps.assert_called_once()

    self.params.put("OSMDownloadLocations", ["TW"], block=True)  # downloading
    s = self.settings()
    assert not s["OsmMaps"]["enabled"] and not s["OsmLocationTitle"]["enabled"]
    assert self.put("OsmLocationTitle", "United States")[0] == 409

  def test_osm_no_delete_with_the_car_on(self):
    # TOP: as on the device, maps not deleted while driving
    self.params.put_bool("IsOffroad", False, block=True)
    s = self.settings()
    assert not s["OsmMaps"]["enabled"] and s["OsmMaps"]["disabled_reason"] == osm.ONROAD_REASON
    with mock.patch.object(osm.OsmState, "delete_maps") as delete_maps:
      assert self.put("OsmMaps", True)[0] == 409
    delete_maps.assert_not_called()
    assert s["OsmLocationTitle"]["enabled"]  # the rest as before
    self.params.put_bool("IsOffroad", True, block=True)
    assert self.settings()["OsmMaps"]["enabled"]

  def test_osm_list_unavailable(self):
    with mock.patch.object(osm, "fetch_locations", side_effect=OSError("no internet")):
      s = self.settings()
    assert not s["OsmLocationTitle"]["enabled"]
    assert s["OsmLocationTitle"]["disabled_reason"] == osm.FETCH_FAILED

  # *** drives ***

  def test_files(self):
    status, data = self.json("GET", "/api/files", params={"path": "/"})
    assert status == 200 and data["path"] == ""
    names = [f["name"] for f in data["files"]]
    assert set(names) == {f"{ROUTE}--0", f"{ROUTE}--1", f"{ROUTE}--2", "boot"}
    assert all(f["is_dir"] for f in data["files"])
    status, data = self.json("GET", "/api/files", params={"path": f"{ROUTE}--1"})
    assert status == 200 and {f["name"]: f["size"] for f in data["files"]}["fcamera.hevc"] == 1000

  @parameterized.expand([("..",), ("../..",), ("/../../etc",), (f"{ROUTE}--1/../../",)])
  def test_files_stay_in_root(self, path):
    assert self.json("GET", "/api/files", params={"path": path})[0] == 404

  def test_routes(self):
    status, data = self.json("GET", "/api/routes")
    assert status == 200 and len(data["routes"]) == 1
    r = data["routes"][0]
    assert r["route"] == ROUTE and r["playable"]
    assert [s["index"] for s in r["segments"]] == [0, 1, 2]
    assert r["duration"] == 180 and r["size"] == 3 * 1110

  def test_routes_by_time_with_an_invalid_clock(self):
    # until GPS sets the clock after boot, segments get systemd's build time
    now = datetime.datetime.now().timestamp()
    invalid = datetime.datetime(2020, 1, 1).timestamp()
    drives = {
      "00000010--aaaaaaaaaa": [now - 3 * 86400 + 60 * (i + 1) for i in range(3)],
      "00000011--bbbbbbbbbb": [invalid, invalid, now - 2 * 86400 + 180],  # clock set during the third minute
      "00000012--cccccccccc": [invalid, invalid],  # no GPS fix the whole drive
    }
    for route, mtimes in drives.items():
      for i, mtime in enumerate(mtimes):
        d = os.path.join(self.root, f"{route}--{i}")
        os.makedirs(d)
        os.utime(d, (mtime, mtime))

    status, data = self.json("GET", "/api/routes")
    assert status == 200
    routes = {r["route"]: r for r in data["routes"]}
    # newest first; the drive without a time right after the one before it in route order
    assert [r["route"] for r in data["routes"]] == [ROUTE, "00000012--cccccccccc", "00000011--bbbbbbbbbb", "00000010--aaaaaaaaaa"]
    fmt = "%Y-%m-%d %H:%M"
    assert routes["00000011--bbbbbbbbbb"]["start"] == datetime.datetime.fromtimestamp(now - 2 * 86400).strftime(fmt)
    assert routes["00000010--aaaaaaaaaa"]["start"] == datetime.datetime.fromtimestamp(now - 3 * 86400).strftime(fmt)
    assert routes["00000012--cccccccccc"]["start"] == ""
    # as timestamps too, for the phone's time zone
    assert abs(routes["00000011--bbbbbbbbbb"]["start_time"] - (now - 2 * 86400)) < 1
    assert abs(routes["00000011--bbbbbbbbbb"]["end_time"] - (now - 2 * 86400 + 180)) < 1
    assert routes["00000012--cccccccccc"]["start_time"] is None and routes["00000012--cccccccccc"]["end_time"] is None

  def test_route_manifest(self):
    resp, body = self.request("GET", "/api/manifest.m3u8", auth=False, params={"route": ROUTE, "token": self.code})
    assert resp.status == 200
    text = body.decode()
    assert text.count("#EXTINF") == 3 and text.count("#EXT-X-DISCONTINUITY") == 2 and text.endswith("#EXT-X-ENDLIST\n")
    seg_url = next(line for line in text.splitlines() if line.startswith("/media/"))
    resp, body = self.request("GET", seg_url, auth=False)  # players only have the URL: the token is in it
    assert resp.status == 200 and len(body) == 100
    # one that sends it as a header does so with each segment too: it's in no address then
    text = self.request("GET", "/api/manifest.m3u8", params={"route": ROUTE})[1].decode()
    assert text.count("/media/") == 3 and "token" not in text and self.code not in text
    seg_url = next(line for line in text.splitlines() if line.startswith("/media/"))
    assert self.request("GET", seg_url)[0].status == 200 and self.request("GET", seg_url, auth=False)[0].status == 401
    assert self.request("GET", "/api/manifest.m3u8", params={"route": "nope"})[0].status == 404

  def test_file_manifest(self):
    file = {"file": f"{ROUTE}--0/qcamera.ts"}
    resp, body = self.request("GET", "/api/manifest.m3u8", auth=False, params=file | {"token": self.code})
    assert resp.status == 200 and f"/media/{ROUTE}--0/qcamera.ts?token={self.code}" in body.decode()
    assert f"\n/media/{ROUTE}--0/qcamera.ts\n" in self.request("GET", "/api/manifest.m3u8", params=file)[1].decode()
    assert self.request("GET", "/api/manifest.m3u8", params={"file": "../x"})[0].status == 400

  def test_download(self):
    resp, body = self.request("GET", f"/download/{ROUTE}--2/fcamera.hevc")
    assert resp.status == 200 and len(body) == 1000
    assert resp.headers["Content-Disposition"] == f'attachment; filename="{ROUTE}--2_fcamera.hevc"'
    assert self.request("GET", "/download/../secret")[0].status in (400, 404)

  def test_no_big_files_while_driving(self):
    self.params.put_bool("IsOffroad", False, block=True)
    assert self.request("GET", f"/download/{ROUTE}--2/qcamera.ts")[0].status == 409
    assert self.request("GET", f"/media/{ROUTE}--2/fcamera.hevc")[0].status == 409
    assert self.request("GET", f"/media/{ROUTE}--2/qcamera.ts")[0].status == 200  # watching the small video is fine

  def test_media_range(self):
    resp, body = self.request("GET", f"/media/{ROUTE}--0/qcamera.ts", headers={"Range": "bytes=10-19"})
    assert resp.status == 206 and len(body) == 10
    assert resp.headers["Content-Range"] == "bytes 10-19/100"
    resp, body = self.request("GET", f"/media/{ROUTE}--0/qcamera.ts", headers={"Range": "bytes=-5"})
    assert resp.status == 206 and len(body) == 5
    assert self.request("GET", f"/media/{ROUTE}--0/qcamera.ts", headers={"Range": "bytes=200-"})[0].status == 416

  def test_file_sends_limited(self):
    # TOP (B-58): each held a server thread and its file for as long as the client took, as many as came
    turns = self.server.opview_api.file_turns
    taken = [turns.take() for _ in range(server.FILE_JOBS)]
    try:
      resp, _ = self.request("GET", f"/media/{ROUTE}--0/qcamera.ts")
      assert resp.status == 503 and resp.headers["Retry-After"] == "1"
      assert self.request("HEAD", f"/media/{ROUTE}--0/qcamera.ts")[0].status == 200  # nothing sent: no turn
    finally:
      for turn in taken:
        turn.release()
    resp, body = self.request("GET", f"/download/{ROUTE}--2/fcamera.hevc")
    assert resp.status == 200 and len(body) == 1000
    # given back: the server thread releases its turn after the last chunk, which the client may have read first
    # (CI run 49936640341 took the turns before it did), so give it a moment
    taken = []
    deadline = time.monotonic() + 2.
    while len(taken) < server.FILE_JOBS and time.monotonic() < deadline:
      turn = turns.take()
      if turn is None:
        time.sleep(0.01)
      else:
        taken.append(turn)
    for turn in taken:
      turn.release()
    assert len(taken) == server.FILE_JOBS

  def test_unknown_paths(self):
    assert self.request("GET", "/api/nope")[0].status == 404
    assert self.request("POST", "/api/routes")[0].status == 405
    assert self.request("GET", "/stream")[0].status == 405  # webrtcd's own routes still work
