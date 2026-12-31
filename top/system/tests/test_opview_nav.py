"""TOP: navigation from the phone, on the opview server (top/system/opview_api/nav.py, nav.html)"""
import json
import math
import os
import re
import shutil
import tempfile
import threading
from types import SimpleNamespace
from typing import cast
from unittest import mock

import requests

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.webrtc.webrtcd import WebrtcdHandler, WebrtcdHTTPServer
from openpilot.top.system.opview_api import nav, server
from openpilot.top.system.opview_api.nav import (NavAPI, NavError, expand_link, map_link_host, parse_coordinates, parse_map_link,
                                                 valid_coordinate)
from openpilot.top.system.opview_api.pairing import pairing_code

TOKEN = "pk.eyJ1IjoidG9wIiwiYSI6ImNsdGVzdCJ9.abcdefghijklmnopqrstuv"
NAV_HTML = os.path.join(os.path.dirname(server.__file__), "nav.html")


class FakeParams:
  def __init__(self, **values):
    self.values = values

  def get(self, key, block=False, return_default=False):
    return self.values.get(key)

  def get_bool(self, key, block=False):
    return bool(self.values.get(key))

  def put_bool(self, key, value, block=False):
    self.values[key] = bool(value)

  def put(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


class FakeSession:
  def __init__(self, *responses):
    self.responses = list(responses)
    self.calls = []

  def get(self, url, **kwargs):
    self.calls.append((url, kwargs))
    response = self.responses.pop(0)
    if isinstance(response, Exception):
      raise response
    return response


class FakeResponse(SimpleNamespace):
  def __enter__(self):
    return self

  def __exit__(self, *args):
    return None


def response(status=200, body=None, location=None, text="", chunks=None):
  return FakeResponse(status_code=status, headers={"Location": location} if location else {},
                      json=lambda: body if body is not None else json.loads("x"), iter_content=lambda size: iter(chunks or [text.encode()]))


# what Google Maps' Share gives (2026-12-23): its short link leads to the place's name (the address, then the name)
# and its feature id, no coordinates; the browser adds them when it opens the page
SCHOOL = (25.0366541, 121.4537324)
SCHOOL_LINK = "".join([
  "https://www.google.com/maps/place/242%E6%96%B0%E5%8C%97%E5%B8%82%E6%96%B0%E8%8E%8A%E5%8D%80%E7%AB%8B%E4%BA%BA",
  "%E9%87%8C%E4%B8%AD%E6%AD%A3%E8%B7%AF108%E8%99%9F%E6%96%B0%E5%8C%97%E5%B8%82%E5%A4%A9%E4%B8%BB%E6%95%99%E6%81%86",
  "%E6%AF%85%E9%AB%98%E7%B4%9A%E4%B8%AD%E5%AD%B8/data=!4m2!3m1!1s0x3442a8717dc81743:0x32df4bb9bcd0bfc5",
  "?utm_source=mstt_1&entry=gps",
])
SCHOOL_SHARED = "新北市天主教恆毅高級中學\nhttps://maps.app.goo.gl/Ab12Cd"


class TestParsing(OpenpilotTestCase):
  def test_coordinates(self):
    assert parse_coordinates("25.0330, 121.5654") == (25.033, 121.5654)
    assert parse_coordinates(" 25.0330 121.5654 ") == (25.033, 121.5654)
    assert parse_coordinates("25.0330，121.5654") == (25.033, 121.5654)  # a full-width comma
    assert parse_coordinates("-33.86,151.21") == (-33.86, 151.21)
    for bad in ("91, 10", "25, 181", "0, 0", "taipei 101", "25.03"):
      assert parse_coordinates(bad) is None, bad
    assert valid_coordinate("nan", 1) is None and valid_coordinate(None, 1) is None

  def test_links(self):
    # the place itself (!3d!4d) over the view's center (@)
    url = "https://www.google.com/maps/place/Taipei+101/@25.0339,121.5644,17z/data=!3m1!4b1!4m6!3m5!1s0x0:0x0!8m2!3d25.033976!4d121.5645389"
    assert parse_map_link(url) == ((25.033976, 121.5645389), "Taipei 101")
    assert parse_map_link("https://www.google.com/maps/@25.04,121.51,15z") == ((25.04, 121.51), "")
    assert parse_map_link("https://maps.google.com/?q=25.0478,121.517") == ((25.0478, 121.517), "")
    assert parse_map_link("https://www.google.com/maps/search/?api=1&query=Taipei%20Main%20Station") == (None, "Taipei Main Station")
    assert parse_map_link("https://www.google.com/maps/dir/?api=1&destination=25.1,121.2") == ((25.1, 121.2), "")
    assert parse_map_link("https://maps.apple.com/?ll=25.0478,121.517&q=Station") == ((25.0478, 121.517), "Station")
    assert parse_map_link("https://www.google.com/maps/place/25.05,121.52") == ((25.05, 121.52), "")

  def test_hosts(self):
    for url in ("https://maps.app.goo.gl/abc", "https://www.google.com/maps/@1,2,3z", "https://www.google.com.tw/maps", "https://maps.apple.com/?q=x",
                "http://goo.gl/maps/abc", "https://maps.google.co.jp/x", "https://google.de/maps", "https://www.google.cat/maps",
                "https://www.google.com:443/maps"):
      assert map_link_host(url) is not None, url
    for url in ("https://evil.com/maps", "https://google.com.evil.com/x", "ftp://www.google.com/maps", "javascript:alert(1)",
                "https://maps.app.goo.gl.evil.com/x", "not a link", "https://sites.google.com/maps/x", "https://evil.google.com/maps",
                "https://www.google.com:8443/maps", "https://www.google.com:x/maps", "https://me@www.google.com/maps", "https://www.google.com@evil.com/maps",
                "https://google.zip/maps", "https://google.dev/maps", "https://google.com.evil/maps"):
      assert map_link_host(url) is None, url

  def test_short_link_followed_on_map_hosts_only(self):
    full = "https://www.google.com/maps/place/X/data=!3d25.1!4d121.5"
    session = FakeSession(response(302, location=full))
    assert expand_link("https://maps.app.goo.gl/abc", session) == full
    assert session.calls[0][1]["allow_redirects"] is False
    with self.assertRaises(NavError) as e:
      expand_link("https://maps.app.goo.gl/abc", FakeSession(response(302, location="https://evil.com/steal")))
    assert e.exception.code == "link_away"
    with self.assertRaises(NavError) as e:
      expand_link("https://maps.app.goo.gl/abc", FakeSession(response(200)))
    assert e.exception.code == "link_no_map"
    with self.assertRaises(NavError) as e:
      expand_link("https://maps.app.goo.gl/abc", FakeSession(*[response(302, location="https://maps.app.goo.gl/again")] * 6))
    assert e.exception.code == "link_no_map"
    with self.assertRaises(NavError) as e:
      expand_link("https://maps.app.goo.gl/abc", FakeSession(requests.ConnectionError("down")))
    assert e.exception.code == "link_failed"


  def test_by_tls_only(self):
    session = FakeSession(response(302, location="HTTP://www.google.com/maps/place/x"), response(200, text="page"))
    url = expand_link("http://maps.app.goo.gl/abc", session)
    assert nav.google_page(url, session) == "page"
    assert [u for u, _ in session.calls] == ["https://maps.app.goo.gl/abc", "https://www.google.com/maps/place/x"]
    assert all(kw["stream"] for _, kw in session.calls)

  def test_a_long_page_isnt_all_read(self):
    read = []

    def chunks():
      while len(read) < 1000:
        read.append(1)
        yield b"x" * 100_000
    page = nav.google_page("https://www.google.com/maps/place/x", FakeSession(response(200, chunks=chunks())))
    assert len(page) == nav.MAX_PAGE and len(read) == math.ceil(nav.MAX_PAGE / 100_000)

  def test_time_limit(self):
    # five redirects, then five of the page's, 10 s each and more: the phone waited close to 2 minutes
    clock = [1000.]

    class Slow(FakeSession):
      def get(self, url, **kwargs):
        assert 0 < kwargs["timeout"] <= 1000. + nav.LINK_TIME - clock[0]
        clock[0] += max(kwargs["timeout"] - 1., 0.1)
        return super().get(url, **kwargs)
    link = response(302, location="https://maps.app.goo.gl/again")
    with mock.patch.object(nav.time, "monotonic", lambda: clock[0]):
      session = Slow(*[link] * 9)
      with self.assertRaises(NavError) as e:
        expand_link("https://maps.app.goo.gl/abc", session)
      assert e.exception.code in ("link_failed", "link_no_map") and clock[0] <= 1000. + nav.LINK_TIME
      # the page has what's left of it, and what there is by then is used
      clock[0] = 1000.

      def chunks():
        for _ in range(100):
          clock[0] += 3.
          yield b"x"
      page = nav.google_page("https://www.google.com/maps/place/x", FakeSession(response(200, chunks=chunks())), 1000. + 10.)
      assert page == "xxxx" and clock[0] == 1012.
      api = NavAPI(cast(Params, FakeParams()), Slow(response(302, location=SCHOOL_LINK), requests.ReadTimeout("x")))
      clock[0] = 1000.
      (result,) = api.search({"query": SCHOOL_SHARED})["results"]  # by its feature id
      assert nav.distance_m((result["latitude"], result["longitude"]), SCHOOL) < 15 and clock[0] <= 1000. + nav.LINK_TIME


class TestGoogleLinkWithoutCoordinates(OpenpilotTestCase):
  def test_s2_cell_center(self):
    # leaf cells (s2geometry's S2CellId::FromLatLng) back to where they are
    for cell, where in ((0x3442abb6d95b89cd, (25.033976, 121.5645389)), (0x6b12ae66906dfdb7, (-33.8567844, 151.2152967))):
      center = nav.s2_cell_center(cell)
      assert center is not None and nav.distance_m(center, where) < 0.01, (hex(cell), center)
    for bad in (0, 7 << 61, 1 << 64, 0x3442a8717dc81742):  # none, face 7, too big, no level (an odd lowest bit)
      assert nav.s2_cell_center(bad) is None, hex(bad)

  def test_feature_location(self):
    near = nav.feature_location(SCHOOL_LINK)
    assert near is not None and nav.distance_m(near, SCHOOL) < 15  # this one put where the school is
    assert nav.feature_location("https://maps.google.com/?q=x&ftid=0x3442a8717dc81743:0x32df4bb9bcd0bfc5") == near
    assert nav.feature_location("https://www.google.com/maps/place/x") is None
    assert nav.feature_location("https://www.google.com/maps/place/x/data=!1s0x0:0x1234") is None

  def test_page_place(self):
    near = nav.feature_location(SCHOOL_LINK)
    static = '<meta content="https://maps.google.com/maps/api/staticmap?center=25.0366541%2C121.4537324&amp;zoom=17" property="og:image">'
    assert nav.page_place(static, near) == SCHOOL
    marker = "staticmap?center=25.1%2C121.5&amp;markers=25.0366541%2C121.4537324&amp;zoom=17"
    assert nav.page_place(marker, None) == SCHOOL  # the marker before the center
    assert nav.page_place("x !3d25.0366541!4d121.4537324 y", None) == SCHOOL
    view = ";window.APP_INITIALIZATION_STATE=[[[2735.4,121.4537324,25.0366541],[0,0,0],[1024,768],13.1]];"
    assert nav.page_place(view, near) == SCHOOL
    assert nav.page_place(view, None) is None  # a view's center alone: maybe the phone's area, not the place
    far = "staticmap?center=24.1%2C120.6&amp;zoom=17"
    assert nav.page_place(far, near) is None  # 100 km from where the feature id says: another place
    assert nav.page_place("", near) is None

  def test_search_shared_place(self):
    api_session = FakeSession(response(302, location=SCHOOL_LINK),
                              response(302, location="https://www.google.com/maps/place/x/data=!1s0x3442a8717dc81743:0x32df4bb9bcd0bfc5"),
                              response(200, text='<meta content="https://maps.google.com/maps/api/staticmap?center=25.0366541%2C121.4537324">'))
    api = NavAPI(cast(Params, FakeParams()), api_session)  # no token: Mapbox isn't asked
    assert api.search({"query": SCHOOL_SHARED}) == {"source": "link", "same_name": True, "results": [
      {"name": "新北市天主教恆毅高級中學", "address": "242新北市新莊區立人里中正路108號新北市天主教恆毅高級中學",
       "latitude": SCHOOL[0], "longitude": SCHOOL[1]}]}
    assert [url for url, _ in api_session.calls] == ["https://maps.app.goo.gl/Ab12Cd", SCHOOL_LINK,
                                                     "https://www.google.com/maps/place/x/data=!1s0x3442a8717dc81743:0x32df4bb9bcd0bfc5"]
    assert "Mozilla" in api_session.calls[1][1]["headers"]["User-Agent"]

  def test_search_shared_under_another_name(self):
    # the text can say anything: the phone shows the place that was found first, unless it's the one the text names
    link = "https://www.google.com/maps/place/Taipei+101/data=!3d25.033976!4d121.5645389"
    for text, same in ((f"Taipei 101\n{link}", True), (f"101\n{link}", True), (f"Home\n{link}", False), (link, False), (f"\n \n{link}", False),
                       ("Home\nhttps://maps.google.com/?q=25.1,121.5", False)):
      found = NavAPI(cast(Params, FakeParams()), FakeSession()).search({"query": text})
      assert (found["source"], found["same_name"]) == ("link", same), text

  def test_search_shared_place_page_unread(self):
    # the page can't be read (offline, refused, a redirect away from Google): placed by the feature id
    for page in (requests.ConnectionError("x"), response(403), response(302, location="https://evil.com/")):
      api = NavAPI(cast(Params, FakeParams()), FakeSession(response(302, location=SCHOOL_LINK), page))
      (result,) = api.search({"query": SCHOOL_SHARED})["results"]
      assert result["name"] == "新北市天主教恆毅高級中學"
      assert nav.distance_m((result["latitude"], result["longitude"]), SCHOOL) < 15

  def test_names_one_place(self):
    assert nav.names_one_place(SCHOOL_LINK)
    assert nav.names_one_place("https://maps.google.com/?q=x&ftid=0x3442a8717dc81743:0x32df4bb9bcd0bfc5")
    assert nav.names_one_place("https://www.google.com/maps/place/School")
    assert not nav.names_one_place("https://www.google.com/maps/search/?api=1&query=Taipei+Zoo")  # a search: Mapbox's
    assert not nav.names_one_place("https://maps.apple.com/?q=x")

  def test_search_name_only_link_without_feature(self):
    # no coordinates, no feature id, nothing on its page: searched for by name, as before
    features = {"features": [{"geometry": {"coordinates": [121.45, 25.03]}, "properties": {"name": "School"}}]}
    session = FakeSession(response(302, location="https://www.google.com/maps/place/School"), response(200, text="<html>"),
                          response(200, features))
    api = NavAPI(cast(Params, FakeParams(NavMapboxToken=TOKEN)), session)
    assert api.search({"query": "https://maps.app.goo.gl/x"})["source"] == "mapbox"
    assert session.calls[2][1]["params"]["q"] == "School"


class TestNotLogged(OpenpilotTestCase):
  def test_params_not_logged(self):
    """the destination and the places (where the user goes), the Mapbox token and the pairing code aren't in the logs'
    params (initData): loggerd leaves DONT_LOG params out (test_loggerd)"""
    from openpilot.common.basedir import BASEDIR
    with open(os.path.join(BASEDIR, "openpilot", "common", "params_keys.h"), encoding="utf-8") as f:
      keys = f.read()
    for key in ("NavDestination", "NavPlaces", "NavMapboxToken", "OpviewPairingCode", "OpviewDeviceKey", "NavMapLastPose"):
      flags = re.search(r'\{"' + key + r'", \{([^}]*)\}', keys)
      assert flags is not None and "DONT_LOG" in flags.group(1), key


class TestNavAPI(OpenpilotTestCase):
  def api(self, session=None, **values):
    params = FakeParams(**values)
    return NavAPI(cast(Params, params), session or FakeSession()), params

  def test_destination_and_recent(self):
    api, params = self.api()
    p = api.set_destination({"latitude": 25.033, "longitude": 121.5654, "name": "Taipei 101"})
    assert params.values["NavDestination"] == {"latitude": 25.033, "longitude": 121.5654, "place_name": "Taipei 101"}
    assert api.status()["destination"] == {"latitude": 25.033, "longitude": 121.5654, "name": "Taipei 101"}
    assert p["name"] == "Taipei 101"
    for i in range(12):
      api.set_destination({"latitude": 25 + i / 100, "longitude": 121.5, "name": f"place {i}"})
    recent = api.places()["recent"]
    assert len(recent) == nav.MAX_RECENT and recent[0]["name"] == "place 11" and "Taipei 101" not in [r["name"] for r in recent]
    api.set_destination(recent[4])  # again: to the top, once
    recent = api.places()["recent"]
    assert len(recent) == nav.MAX_RECENT and recent[0]["name"] == "place 7"
    assert [r["name"] for r in recent].count("place 7") == 1
    api.clear_destination()
    assert "NavDestination" not in params.values and api.status()["destination"] is None
    for bad in ({}, {"latitude": 95, "longitude": 1}, {"latitude": "x", "longitude": 1}):
      with self.assertRaises(NavError):
        api.set_destination(bad)

  def test_favorites(self):
    api, _ = self.api()
    place = {"latitude": 25.0478, "longitude": 121.517, "name": "Station"}
    api.favorite({"action": "add", **place})
    api.favorite({"action": "add", **place})  # once
    assert [f["name"] for f in api.places()["favorites"]] == ["Station"]
    api.favorite({"action": "remove", **place})
    assert api.places()["favorites"] == []
    with mock.patch.object(nav, "MAX_FAVORITES", 2):
      api.favorite({"latitude": 1, "longitude": 1})
      api.favorite({"latitude": 2, "longitude": 2})
      with self.assertRaises(NavError) as e:
        api.favorite({"latitude": 3, "longitude": 3})
      assert e.exception.code == "favorites_full"

  def test_corrupt_places(self):
    api, _ = self.api(NavPlaces="not json", NavDestination="{")
    assert api.places() == {"recent": [], "favorites": []} and api.destination() is None
    api, _ = self.api(NavPlaces={"recent": [{"name": "ok", "latitude": 1, "longitude": 1}, {"name": 3}, "x"], "favorites": "x"})
    assert [r["name"] for r in api.places()["recent"]] == ["ok"] and api.places()["favorites"] == []

  def test_token(self):
    session = FakeSession(response(200, {"code": "TokenValid"}), response(401, {"code": "TokenInvalid"}), requests.ConnectionError("x"))
    api, params = self.api(session)
    assert api.set_token({"token": f" {TOKEN} "}) == {"token": "pk.eyJ1…stuv", "verified": True}
    assert params.values["NavMapboxToken"] == TOKEN
    assert session.calls[0][1]["params"] == {"access_token": TOKEN}
    with self.assertRaises(NavError) as e:
      api.set_token({"token": TOKEN[:-1] + "X"})
    assert e.exception.code == "token_invalid" and params.values["NavMapboxToken"] == TOKEN
    assert api.set_token({"token": TOKEN})["verified"] is None  # no network on the hotspot yet: kept
    with self.assertRaises(NavError) as e:
      api.set_token({"token": "sk.eyJsecret.eyJsecretsecret"})
    assert e.exception.code == "token_format"
    assert TOKEN not in json.dumps(api.status()) and api.status()["token"] == "pk.eyJ1…stuv"
    assert api.set_token({"token": ""}) == {"token": ""} and "NavMapboxToken" not in params.values

  def test_tdx_key(self):
    # the user's own key of 交通部's TDX: asked about at TDX, kept, never sent back nor logged
    def answers(*replies):
      return mock.Mock(request=mock.Mock(side_effect=[
        r if isinstance(r, Exception) else mock.MagicMock(__enter__=lambda s, r=r: response(r[0], text=r[1])) for r in replies]))
    KEY = {"client_id": "user-1a2b3c4d-1a2b", "client_secret": "5e6f7a8b-secret-9c0d"}
    REFUSALS = [(400, '{"error":"invalid_client","error_description":"Invalid client credentials"}'), (401, '{"error": "unauthorized_client"}'),
                (403, "<html>Request Rejected</html>"), (400, '{"error": "invalid_request"}'), (400, '{"error": "x secret"}'), (400, "[1]"), (401, "")]
    session = answers((200, '{"access_token": "abc", "expires_in": 86400}'), *REFUSALS, requests.ConnectionError("x"))
    api, params = self.api(session, OsmLocationName="TW")
    assert api.status()["freeway"] == {"available": True, "enabled": False, "tdx_key": False}
    with mock.patch.object(nav, "cloudlog") as log:
      assert api.set_tdx_key({k: f" {v}\n" for k, v in KEY.items()}) == {"tdx_key": True, "verified": True}
      call = session.request.call_args
      assert call.args == ("POST", "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token")
      assert call.kwargs["data"] == {"grant_type": "client_credentials", **KEY} and call.kwargs["allow_redirects"] is False
      assert (params.values["TdxClientId"], params.values["TdxClientSecret"]) == tuple(KEY.values())
      for (status_code, _), code in zip(REFUSALS, ("tdx_invalid", "tdx_secret", *["tdx_refused"] * 5), strict=True):  # not all are the key's fault
        with self.assertRaises(NavError) as e:
          api.set_tdx_key({**KEY, "client_secret": "another-one"})
        assert (e.exception.status, e.exception.code) == (400, code) and params.values["TdxClientSecret"] == KEY["client_secret"]
        assert code != "tdx_refused" or f"HTTP {status_code}" in e.exception.message or "invalid_request" in e.exception.message
      assert api.set_tdx_key({**KEY, "client_secret": "no-network-now"}) == {"tdx_key": True, "verified": None}  # kept
      for bad in ({"client_id": KEY["client_id"]}, {"client_secret": "only-this-one"}, {**KEY, "client_id": "with a space"}, {**KEY, "client_id": "短"},
                  {**KEY, "client_secret": "x" * 201}, {**KEY, "client_id": 5}):
        with self.assertRaises(NavError) as e:
          api.set_tdx_key(bad)
        assert e.exception.code == "tdx_format", bad
    assert "1a2b" not in str(log.mock_calls) and "secret" not in str(log.mock_calls).lower()
    status = api.status()
    assert status["freeway"]["tdx_key"] is True and not any(v in json.dumps(status) for v in (*KEY.values(), "no-network-now"))
    assert api.set_tdx_key({"client_id": "", "client_secret": ""}) == {"tdx_key": False} and "TdxClientId" not in params.values
    assert "TdxClientSecret" not in params.values and session.request.call_count == 2 + len(REFUSALS)

  def test_freeway(self):
    api, params = self.api(OsmLocationName="JP")
    assert api.status()["freeway"]["available"] is False
    assert api.set_freeway({"enabled": True}) == {"enabled": True} and params.values["FreewayTraffic"] is True and api.status()["freeway"]["enabled"]
    with self.assertRaises(NavError):
      api.set_freeway({"enabled": "yes"})

  def test_search_without_token(self):
    api, _ = self.api()
    assert api.search({"query": "25.0330, 121.5654"}) == {"source": "coordinates", "results": [
      {"name": "25.03300, 121.56540", "address": "", "latitude": 25.033, "longitude": 121.5654}]}
    link = "https://www.google.com/maps/place/Taipei+101/data=!3d25.033976!4d121.5645389"
    assert api.search({"query": link})["results"][0]["name"] == "Taipei 101"
    with self.assertRaises(NavError) as e:
      api.search({"query": "Taipei 101"})
    assert e.exception.code == "needs_token"
    with self.assertRaises(NavError) as e:
      api.search({"query": "  "})
    assert e.exception.code == "query_required"

  def test_search_long_link(self):
    # a Google Maps place link from the phone (2026-12-20): 454 characters, its coordinates after the encoded name;
    # cut at 256 it was searched for by name, and needed a token
    link = "".join([
      "https://www.google.com/maps/place/241%E6%96%B0%E5%8C%97%E5%B8%82%E4%B8%89%E9%87%8D%E5%8D%80%E4%B8%AD%E5%B1%B1",
      "%E9%87%8C%E4%B8%AD%E6%AD%A3%E5%8C%97%E8%B7%AF17%E8%99%9F%E5%BE%B7%E5%84%80%E7%9A%AE%E8%86%9A%E5%B0%88%E7%A7%91",
      "%E8%A8%BA%E6%89%80%E4%B8%80%E6%A8%93/@25.0616845,121.492598,15z/data=!4m6!3m5!1s0x3442a91bcaf5b7c9:",
      "0xcda72e5efa0a76b7!8m2!3d25.0616845!4d121.492598!16s%2Fg%2F11jjj9rklq?utm_campaign=ml-ardl&g_ep=",
      "Eg1tbF8yMDI2MTIxNV8wIJvbDyoASAJQAQ%3D%3D",
    ])
    assert len(link) > nav.MAX_QUERY
    api, _ = self.api()  # no token, nothing fetched
    result = api.search({"query": link})
    assert result == {"source": "link", "same_name": False, "results": [  # nothing but a link: what it's for wasn't seen yet
      {"name": "241新北市三重區中山里中正北路17號德儀皮膚專科診所一樓", "address": "", "latitude": 25.0616845, "longitude": 121.492598}]}
    # shared as text: the place's name, then the short link
    session = FakeSession(response(302, location=link))
    api, _ = self.api(session)
    assert api.search({"query": "德儀皮膚專科診所\nhttps://maps.app.goo.gl/AbC123"})["results"][0]["latitude"] == 25.0616845
    assert session.calls[0][0] == "https://maps.app.goo.gl/AbC123"
    # a long name is still cut for Mapbox
    session = FakeSession(response(200, {"features": []}))
    api, _ = self.api(session, NavMapboxToken=TOKEN)
    api.search({"query": "x" * 1000})
    assert session.calls[0][1]["params"]["q"] == "x" * nav.MAX_QUERY

  def test_search_mapbox(self):
    features = {"features": [
      {"geometry": {"coordinates": [121.5645, 25.0339]}, "properties": {"name": "台北101", "full_address": "信義區市府路45號"}},
      {"geometry": {"coordinates": [999, 25]}, "properties": {"name": "bad"}},
      {"properties": {}},
    ]}
    session = FakeSession(response(422, {}), response(200, features))
    api, _ = self.api(session, NavMapboxToken=TOKEN, LastGPSPositionLLK='{"latitude": 25.04, "longitude": 121.51}')
    result = api.search({"query": "台北101", "language": "zh-Hant"})
    assert result == {"source": "mapbox", "results": [{"name": "台北101", "address": "信義區市府路45號", "latitude": 25.0339, "longitude": 121.5645}]}
    first, second = (kw["params"] for _, kw in session.calls)
    assert first["language"] == "zh-Hant" and "language" not in second  # a language Mapbox doesn't search in: again without
    assert first["proximity"] == "121.51000,25.04000" and first["q"] == "台北101" and first["access_token"] == TOKEN
    # a link with only a name: searched for
    session = FakeSession(response(302, location="https://www.google.com/maps/search/?api=1&query=Taipei+Zoo"), response(200, features))
    api, _ = self.api(session, NavMapboxToken=TOKEN)
    api.search({"query": "https://maps.app.goo.gl/xyz"})
    assert session.calls[1][1]["params"]["q"] == "Taipei Zoo"

  def test_search_errors_keep_token_out(self):
    for failure, code in ((requests.ConnectionError(f"url ...access_token={TOKEN}"), "search_failed"), (response(401, {}), "token_refused"),
                          (response(500, {}), "search_failed"), (response(200), "search_failed")):
      api, _ = self.api(FakeSession(failure), NavMapboxToken=TOKEN)
      with self.assertRaises(NavError) as e:
        api.search({"query": "somewhere"})
      assert e.exception.code == code and TOKEN not in e.exception.message, code

  def test_status(self):
    with mock.patch.object(nav, "offline_map_path", return_value=mock.Mock(is_file=lambda: True, stat=lambda: SimpleNamespace(st_size=123))), \
         mock.patch.object(nav, "mapd_maps_present", return_value=False):
      api, _ = self.api(NavigationEnabled=True, LastGPSPositionLLK='{"latitude": 25.04, "longitude": 121.51}')
      status = api.status()
    assert status["enabled"] and status["offline_map"] == {"present": True, "size": 123, "mapd": False}
    with mock.patch.object(nav, "mapd_maps_present", return_value=True):
      assert api.status()["offline_map"]["mapd"]  # the maps picked under Offline maps: the map without the file
    assert "position" not in status and status["token"] == ""  # not the car's position: neither the page nor the app shows it

  def test_enabled(self):
    api, params = self.api()
    assert api.set_enabled({"enabled": True}) == {"enabled": True} and params.values["NavigationEnabled"] is True
    assert params.values["dp_dev_opview"] is True  # as the toggle: opview on, for the topview app
    assert api.status()["enabled"]
    api.set_enabled({"enabled": False})
    assert params.values["NavigationEnabled"] is False
    for bad in ({}, {"enabled": "yes"}, {"enabled": 1}):
      with self.assertRaises(NavError) as e:
        api.set_enabled(bad)
      assert e.exception.code == "bad_value"
    # what both servers answer (the opview API, the fleet manager)
    assert set(api.actions()) == {"search", "destination", "destination/clear", "favorite", "token", "enabled", "freeway", "tdx_key"}
    assert api.actions()["destination/clear"]({}) == {}

  def test_page_has_every_error(self):
    # the page shows each error code in the phone's language (nav.html STRINGS.*.errors)
    with open(nav.__file__) as f:
      codes = set(re.findall(r'NavError\(\d+, "(\w+)"', f.read()))
    with open(NAV_HTML) as f:
      page = f.read()
    codes |= {"too_many_attempts", "unpaired"}  # pairing.py's
    assert codes and all(page.count(f"{code}:") == 3 for code in codes), [c for c in codes if page.count(f"{c}:") != 3]


class TestNavHTTP(OpenpilotTestCase):
  def setup_method(self):
    self.params = Params()
    self.params.put_bool("IsOffroad", True, block=True)
    tmp = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
    self.server = WebrtcdHTTPServer(("127.0.0.1", 0), WebrtcdHandler)
    self.server.opview_api = server.OpviewAPI(self.params, tmp)
    self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
    threading.Thread(target=self.server.serve_forever, daemon=True).start()
    self.addCleanup(self.server.server_close)
    self.addCleanup(self.server.shutdown)
    self.code = pairing_code(self.params)

  def call(self, method, path, auth=True, **kwargs):
    headers = {server.TOKEN_HEADER: self.code} if auth else {}
    return requests.request(method, self.base + path, headers=headers, timeout=10, **kwargs)

  def test_page_open_api_paired(self):
    page = self.call("GET", "/nav", auth=False)
    assert page.status_code == 200 and page.headers["Content-Type"].startswith("text/html") and b"/api/nav" in page.content
    assert self.code.encode() not in page.content  # a page, no data
    assert self.call("POST", "/nav").status_code == 405
    unpaired = self.call("GET", "/api/nav", auth=False)
    assert unpaired.status_code == 401 and unpaired.json()["code"] == "unpaired"
    assert self.call("POST", "/api/nav/destination", auth=False, json={"latitude": 1, "longitude": 1}).status_code == 401

  def test_destination_over_http(self):
    r = self.call("POST", "/api/nav/search", json={"query": "25.0330, 121.5654"})
    assert r.status_code == 200
    place = r.json()["results"][0]
    assert self.call("POST", "/api/nav/destination", json=place).status_code == 200
    assert self.params.get("NavDestination")["latitude"] == 25.033
    state = self.call("GET", "/api/nav").json()
    assert state["destination"]["latitude"] == 25.033 and state["recent"][0]["latitude"] == 25.033
    assert self.call("POST", "/api/nav/destination/clear", json={}).status_code == 200
    assert self.params.get("NavDestination") is None
    bad = self.call("POST", "/api/nav/search", json={"query": "Taipei 101"})
    assert bad.status_code == 409 and bad.json()["code"] == "needs_token"
    assert self.call("POST", "/api/nav/search", data=b"not json").status_code == 400
    assert self.call("POST", "/api/nav/search", json=["list"]).status_code == 400
    assert self.call("GET", "/api/nav/search").status_code == 405
    assert self.call("POST", "/api/nav/unknown", json={}).status_code == 404

  def test_navigation_toggle_from_the_page(self):
    # the page's switch (the TOP toggle), and the app's (the settings API)
    r = self.call("POST", "/api/nav/enabled", json={"enabled": True})
    assert r.status_code == 200 and r.json() == {"enabled": True} and self.params.get_bool("NavigationEnabled")
    bad = self.call("POST", "/api/nav/enabled", json={"enabled": "on"})
    assert bad.status_code == 400 and bad.json()["code"] == "bad_value"
    r = self.call("POST", "/api/settings/params/NavigationEnabled", json={"value": False})
    assert r.status_code == 200 and not self.params.get_bool("NavigationEnabled")
    page = self.call("GET", "/nav", auth=False).text
    assert 'api("/api/nav/enabled"' in page and "data-home" not in page.split("<body")[1][:20]  # no link to the fleet manager

  def test_unread_body_closes_connection(self):
    # an unpaired post (the page before its pairing code) and then the next request on the same connection
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
    body = json.dumps({"query": "25.03, 121.56"})
    conn.request("POST", "/api/nav/search", body=body, headers={"Content-Type": "application/json"})
    r = conn.getresponse()
    assert r.status == 401 and r.getheader("Connection") == "close"
    r.read()
    conn.request("GET", "/api/nav", headers={server.TOKEN_HEADER: self.code})  # reconnects
    r = conn.getresponse()
    assert r.status == 200 and "destination" in json.loads(r.read())
    # read bodies keep the connection
    conn.request("POST", "/api/nav/search", body=body, headers={server.TOKEN_HEADER: self.code})
    r = conn.getresponse()
    assert r.status == 200 and r.getheader("Connection") != "close"
    r.read()
    conn.close()
