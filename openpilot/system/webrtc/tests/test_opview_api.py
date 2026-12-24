import datetime
import json
import os
import shutil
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
from openpilot.selfdrive.ui.layouts.settings.top_common import SUB_SETTINGS
from openpilot.system.webrtc import webrtcd
from openpilot.system.webrtc.webrtcd import WebrtcdHandler, WebrtcdHTTPServer, watch_opview_host
from openpilot.top.system.opview_api import osm, server
from openpilot.top.system.opview_api.pairing import WRONG_LIMIT, WRONG_WINDOW_S, pairing_code
from openpilot.top.system.opview_api.settings import SettingsAPI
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

  # *** pairing ***

  def test_pairing_code(self):
    assert len(self.code) == 6 and self.code.isdigit()
    assert pairing_code(self.params) == self.code

  def test_init_is_open(self):
    status, data = self.json("GET", "/api/init", auth=False)
    assert status == 200
    assert data["isOffroad"] is True
    assert data["top"]["api"] == server.API_VERSION

  def test_init_hud_settings(self):
    self.params.put_bool("IsMetric", False, block=True)
    self.params.put("SpeedLimitMode", 2, block=True)
    self.params.put_bool("TimSignals", True, block=True)
    self.params.put_bool("DrivingPersonalitiesUIWheel", False, block=True)
    status, data = self.json("GET", "/api/init", auth=False)
    assert status == 200
    assert data["top"]["hud"] == {"is_metric": False, "speed_limit_mode": 2, "tim_signals": True, "personality_wheel": False,
                                  "long_control": True}  # no car yet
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
    setting = self.settings()["OpviewStreamPairing"]
    assert setting["type"] == "toggle_item" and setting["enabled"] and self.put("OpviewStreamPairing", False)[0] == 200
    assert self.json("GET", "/api/init", auth=False)[1]["top"]["stream_pairing"] is False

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
    tw = self.settings(headers={"Accept-Language": "zh-TW,zh;q=0.9"})
    assert tw["dp_dev_opview"]["title"] == "啟用 opview"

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

  def test_navigation_on_the_maps_panel(self):
    # as the device's settings: navigation first on the maps panel (OSM), not on the TOP one; turning it on turns opview on
    status, data = self.json("GET", "/api/settings")
    assert status == 200
    sections = {section["title"]: [s["key"] for s in section["settings"]] for section in data["settings"]}
    assert sections["OSM"][0] == "NavigationEnabled" and "NavigationEnabled" not in sections["TOP"]
    assert sections["OSM"][1:3] == ["SmartCruiseControlNav", "NavTurnDesire"]  # TOP: then its options for driving
    status, data = self.json("GET", "/api/settings", params={"lang": "zh-CHT"})
    zh = {section["title"]: section["settings"] for section in data["settings"]}
    assert zh["導航地圖"][0]["title"] == "導航（alpha）" and "8082/nav" in zh["導航地圖"][0]["description"]
    assert [s["title"] for s in zh["導航地圖"][1:3]] == ["導航轉彎減速", "導航轉彎"]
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

  def test_route_manifest(self):
    resp, body = self.request("GET", "/api/manifest.m3u8", params={"route": ROUTE})
    assert resp.status == 200
    text = body.decode()
    assert text.count("#EXTINF") == 3 and text.count("#EXT-X-DISCONTINUITY") == 2 and text.endswith("#EXT-X-ENDLIST\n")
    seg_url = next(line for line in text.splitlines() if line.startswith("/media/"))
    resp, body = self.request("GET", seg_url, auth=False)  # players only have the URL: the token is in it
    assert resp.status == 200 and len(body) == 100
    assert self.request("GET", "/api/manifest.m3u8", params={"route": "nope"})[0].status == 404

  def test_file_manifest(self):
    resp, body = self.request("GET", "/api/manifest.m3u8", params={"file": f"{ROUTE}--0/qcamera.ts"})
    assert resp.status == 200 and f"/media/{ROUTE}--0/qcamera.ts?token={self.code}" in body.decode()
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
