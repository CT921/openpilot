import datetime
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
from openpilot.system.webrtc.webrtcd import WebrtcdHandler, WebrtcdHTTPServer
from openpilot.top.system.opview_api import osm, server
from openpilot.top.system.opview_api.pairing import pairing_code
from openpilot.top.system.opview_api.settings import SettingsAPI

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
    patcher = mock.patch.object(osm, "fetch_locations", side_effect=lambda url, first: COUNTRIES if url == osm.NATIONS_URL else STATES)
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
    assert data["top"]["hud"] == {"is_metric": False, "speed_limit_mode": 2, "tim_signals": True, "personality_wheel": False}

  @parameterized.expand([("/api/settings",), ("/api/files",), ("/api/routes",), (f"/media/{ROUTE}--0/qcamera.ts",),
                         (f"/download/{ROUTE}--0/fcamera.hevc",), ("/api/settings/params/QuietDrive",)])
  def test_needs_pairing_code(self, path):
    resp, _ = self.request("GET", path, auth=False)
    assert resp.status == 401
    resp, _ = self.request("GET", path, auth=False, params={"token": "000000" if self.code != "000000" else "111111"})
    assert resp.status == 401
    resp, _ = self.request("GET", path, auth=False, params={"token": self.code})
    assert resp.status == 200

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

  def test_onroad_locks_restart_settings(self):
    self.params.put_bool("IsOffroad", False, block=True)
    status, data = self.put("NNFF", True)
    assert status == 409 and data["error"]
    assert not self.params.get_bool("NNFF")
    assert self.put("QuietDrive", True)[0] == 200  # plain toggles still work while driving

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

  # *** OSM ***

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

  def test_unknown_paths(self):
    assert self.request("GET", "/api/nope")[0].status == 404
    assert self.request("POST", "/api/routes")[0].status == 405
    assert self.request("GET", "/stream")[0].status == 405  # webrtcd's own routes still work
