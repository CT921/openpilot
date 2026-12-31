"""TOP: navigation from a phone, on the opview server (/nav page, /api/nav/*), so it works without comma prime.

The destination goes in NavDestination, as comma connect's (athenad's setNavDestination): navd routes it whichever
set it. A place is found from:
  - coordinates ("25.0330, 121.5654"),
  - a Google Maps or Apple Maps link (a shared short link is followed to the full one, on Google's and Apple's hosts
    only). A Google link without coordinates (what a shared short link leads to: the place's name and its feature id)
    is read from the place's Google Maps page, else placed by its feature id (the cell its first half names),
  - a search on Mapbox, with the user's own public token (NavMapboxToken), which also routes and maps when comma
    won't (top/selfdrive/navigation/sources.py).
Recent and favorite places are kept in NavPlaces. The token is never sent back whole, nor logged.

With Taiwan's maps, also the traffic ahead on its freeways (top/mapd/freeway_traffic): on or off, and the user's own TDX key, which is
never sent back at all.
"""
import json
import math
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import requests

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd.freeway_traffic.sources import key_answer
from openpilot.top.navd.helpers import coordinate_from_param
from openpilot.top.selfdrive.navigation.mapd_offline import mapd_maps_present
from openpilot.top.selfdrive.navigation.sources import MAPBOX_HOST, REFUSED, TOKEN_PARAM, mask_token, offline_map_path, user_token, valid_token
from openpilot.top.system.opview_api.errors import ApiError

PLACES_PARAM = "NavPlaces"
DESTINATION_PARAM = "NavDestination"
ENABLED_PARAM = "NavigationEnabled"
FREEWAY_PARAM = "FreewayTraffic"
TDX_PARAMS = ("TdxClientId", "TdxClientSecret")
TDX_KEY_RE = re.compile(r"[\x21-\x7e]{8,200}")
TDX_REFUSALS = {  # its reasons that are the key's
  "invalid_client": ("tdx_invalid", "TDX knows no such Client Id, or the key isn't saved in its member centre yet"),
  "unauthorized_client": ("tdx_secret", "TDX says the Client Secret isn't this Client Id's"),
}
MAX_RECENT = 10
MAX_FAVORITES = 20
MAX_QUERY = 256  # sent to Mapbox
MAX_LINK = 4096  # a Google Maps place link with its encoded name and data runs past 400
LINK_RE = re.compile(r"https?://[^\s<>\"']+")  # a link in shared text ("<place>\nhttps://maps.app.goo.gl/…")
MAX_NAME = 120
SEARCH_LIMIT = 5
TIMEOUT = 10
LINK_TIME = 20  # s for a map link, its redirects and its page together: the phone waits for it
MAX_REDIRECTS = 5
SEARCH_URL = MAPBOX_HOST + "/search/searchbox/v1/forward"
TOKEN_CHECK_URL = MAPBOX_HOST + "/tokens/v2"

COORDINATES_RE = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,，\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
PLACE_RE = re.compile(r"!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)")  # the place itself in a Google link's data
AT_RE = re.compile(r"/@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)")  # the view's center, near it
PAIR_RE = re.compile(r"^(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)$")
LINK_QUERY_KEYS = ("q", "query", "destination", "daddr", "ll", "sll", "center", "coordinate")
# Google Maps' own (google.com, google.com.tw, google.co.jp, google.de), not every site under google.*
GOOGLE_HOST_RE = re.compile(r"^((www|maps)\.)?google\.(com|cat|[a-z]{2}|com?\.[a-z]{2})$")
SHORT_HOSTS = ("maps.app.goo.gl", "goo.gl")
APPLE_HOSTS = ("maps.apple.com",)
# a Google place's feature id, 0x<S2 cell>:0x<id>: in a link's data (!1s) or its ftid
FEATURE_RE = re.compile(r"(?:!1s|[?&]ftid=)(0x[0-9a-fA-F]{1,16}):0x[0-9a-fA-F]{1,16}")
# a Google Maps page's place: its link's data, its preview's static map (marker, else center); the view's center
PAGE_PLACE_RES = (
  PLACE_RE,
  re.compile(r"staticmap\?[^\"'<>]*?markers=(-?\d+(?:\.\d+)?)(?:%2C|,)(-?\d+(?:\.\d+)?)"),
  re.compile(r"staticmap\?[^\"'<>]*?center=(-?\d+(?:\.\d+)?)(?:%2C|,)(-?\d+(?:\.\d+)?)"),
)
PAGE_VIEW_RE = re.compile(r"APP_INITIALIZATION_STATE=\[\[\[-?\d+(?:\.\d+)?,(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)\]")  # lon, lat
MAX_PAGE = 4 * 1024 * 1024  # bytes read of a page
NEAR_FEATURE_M = 5000  # a page's place this far from where the feature id says: not it
PAGE_HEADERS = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36",
                "Accept-Language": "en"}


class NavError(ApiError):
  pass


def valid_coordinate(lat: Any, lon: Any) -> tuple[float, float] | None:
  try:
    lat, lon = float(lat), float(lon)
  except (TypeError, ValueError, OverflowError):
    return None
  if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
    return None
  return lat, lon


def parse_coordinates(text: str) -> tuple[float, float] | None:
  """latitude, longitude as Google Maps copies them"""
  m = COORDINATES_RE.match(text)
  return valid_coordinate(m[1], m[2]) if m else None


def map_link_host(url: str) -> str | None:
  """A Google Maps or Apple Maps link's host, None for anything else (not fetched): no other port, nor a name before an @"""
  try:
    parsed = urlparse(url.strip())
    host, port = (parsed.hostname or "").lower(), parsed.port
  except ValueError:
    return None
  if parsed.scheme not in ("http", "https") or port not in (None, 443) or "@" in parsed.netloc:
    return None
  if host in SHORT_HOSTS or host in APPLE_HOSTS or GOOGLE_HOST_RE.search(host):
    return host
  return None


def parse_map_link(url: str) -> tuple[tuple[float, float] | None, str]:
  """The place a full map link names: its coordinates (None if it has none) and its name ('' if none)"""
  parsed = urlparse(url)
  text = unquote(url)
  if (m := PLACE_RE.search(text)) and (c := valid_coordinate(m[1], m[2])):
    coordinates = c
  else:
    coordinates = None
  query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
  name = ""
  for key in LINK_QUERY_KEYS:
    value = query.get(key, "").strip()
    if not value:
      continue
    if (m := PAIR_RE.match(value)) and (c := valid_coordinate(m[1], m[2])):
      coordinates = coordinates or c
    elif key in ("q", "query", "destination", "daddr") and not name:
      name = value
  if (m := re.search(r"/maps/place/([^/@]+)", parsed.path)) is not None:
    place = unquote(m[1]).replace("+", " ").strip()
    if (pm := PAIR_RE.match(place)) and (c := valid_coordinate(pm[1], pm[2])):
      coordinates = coordinates or c
    elif not name:
      name = place
  if coordinates is None and (m := AT_RE.search(text)):
    coordinates = valid_coordinate(m[1], m[2])
  return coordinates, name[:MAX_NAME]


# *** a Google feature id's cell (S2, as s2geometry's S2CellId: face, Hilbert curve position) ***
_S2_LOOKUP_BITS = 4
_S2_SWAP, _S2_INVERT = 1, 2
_S2_POS_TO_IJ = ((0, 1, 3, 2), (0, 2, 3, 1), (3, 2, 0, 1), (3, 1, 0, 2))
_S2_POS_TO_ORIENTATION = (_S2_SWAP, 0, 0, _S2_INVERT | _S2_SWAP)
_S2_LOOKUP_IJ = [0] * (1 << (2 * _S2_LOOKUP_BITS + 2))


def _s2_init(level: int, i: int, j: int, orig: int, pos: int, orientation: int) -> None:
  if level == _S2_LOOKUP_BITS:
    _S2_LOOKUP_IJ[(pos << 2) + orig] = (((i << _S2_LOOKUP_BITS) + j) << 2) + orientation
    return
  r = _S2_POS_TO_IJ[orientation]
  for index in range(4):
    _s2_init(level + 1, (i << 1) + (r[index] >> 1), (j << 1) + (r[index] & 1), orig, (pos << 2) + index,
             orientation ^ _S2_POS_TO_ORIENTATION[index])


for _orientation in range(4):
  _s2_init(0, 0, 0, _orientation, 0, _orientation)


def s2_cell_center(cell: int) -> tuple[float, float] | None:
  """latitude, longitude of an S2 cell id's leaf, None if it isn't one"""
  face = cell >> 61
  if not 0 < cell < 1 << 64 or face > 5 or (cell & -cell) & 0x1555555555555555 == 0:
    return None
  i = j = 0
  bits = face & _S2_SWAP
  for k in range(7, -1, -1):
    nbits = 30 - 7 * _S2_LOOKUP_BITS if k == 7 else _S2_LOOKUP_BITS
    bits += ((cell >> (k * 2 * _S2_LOOKUP_BITS + 1)) & ((1 << (2 * nbits)) - 1)) << 2
    bits = _S2_LOOKUP_IJ[bits]
    i += (bits >> (_S2_LOOKUP_BITS + 2)) << (k * _S2_LOOKUP_BITS)
    j += ((bits >> 2) & ((1 << _S2_LOOKUP_BITS) - 1)) << (k * _S2_LOOKUP_BITS)
    bits &= _S2_SWAP | _S2_INVERT

  def uv(st: float) -> float:
    return (4 * st * st - 1) / 3 if st >= 0.5 else (1 - 4 * (1 - st) * (1 - st)) / 3
  u, v = uv((i + 0.5) / (1 << 30)), uv((j + 0.5) / (1 << 30))
  x, y, z = ((1, u, v), (-u, 1, v), (-u, -v, 1), (-1, -v, -u), (v, -1, -u), (v, u, -1))[face]
  return math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))


def feature_location(url: str) -> tuple[float, float] | None:
  """Where a Google link's feature id says the place is: about (where it was first put; most within meters, some
  hundreds off)"""
  m = FEATURE_RE.search(unquote(url))
  if m is None or (c := s2_cell_center(int(m[1], 16))) is None:
    return None
  return valid_coordinate(*c)


def distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
  lat = math.radians((a[0] + b[0]) / 2)
  return math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(lat)) * 111_320


def page_place(page: str, near: tuple[float, float] | None) -> tuple[float, float] | None:
  """A Google Maps page's place; its view's center only next to where its feature id says (a search's view isn't it)"""
  found = []
  for pattern in PAGE_PLACE_RES:
    found += [c for m in pattern.finditer(page) if (c := valid_coordinate(m[1], m[2])) is not None][:1]
  if near is not None:
    found += [c for m in PAGE_VIEW_RE.finditer(page) if (c := valid_coordinate(m[2], m[1])) is not None][:1]
    found = [c for c in found if distance_m(c, near) <= NEAR_FEATURE_M]
  return found[0] if found else None


def names_one_place(url: str) -> bool:
  """A Google link to one place (its feature id, or a place's page), not a search's (Mapbox searches its name)"""
  host = map_link_host(url) or ""
  return bool(GOOGLE_HOST_RE.search(host)) and (FEATURE_RE.search(unquote(url)) is not None or "/maps/place/" in urlparse(url).path)


def _ask(session, url: str, deadline: float, **kwargs):
  """A map link's answer, not its page yet: always by https, which all of the map hosts have, and before the deadline"""
  left = deadline - time.monotonic()
  if left <= 0:
    raise requests.Timeout(f"{LINK_TIME} s")
  return session.get(re.sub(r"^http://", "https://", url, flags=re.IGNORECASE), allow_redirects=False, stream=True,
                     timeout=min(TIMEOUT, left), **kwargs)


def _read(response, deadline: float) -> str:
  """What there is of a page by MAX_PAGE and the deadline: the rest isn't downloaded"""
  page = bytearray()
  for chunk in response.iter_content(64 * 1024):
    page += chunk
    if len(page) >= MAX_PAGE or time.monotonic() > deadline:
      break
  return page[:MAX_PAGE].decode("utf-8", "replace")


def google_page(url: str, session=requests, deadline: float | None = None) -> str:
  """A Google Maps page (redirects followed on Google's hosts only), '' if it can't be read"""
  deadline = time.monotonic() + LINK_TIME if deadline is None else deadline
  for _ in range(MAX_REDIRECTS):
    host = map_link_host(url)
    if host is None or not GOOGLE_HOST_RE.search(host):
      return ""
    try:
      with _ask(session, url, deadline, headers=PAGE_HEADERS) as response:
        location = response.headers.get("Location")
        if response.status_code in (301, 302, 303, 307, 308) and location:
          url = urljoin(url, location)
          continue
        return _read(response, deadline) if response.status_code == 200 else ""
    except requests.RequestException:
      return ""
  return ""


def expand_link(url: str, session=requests, deadline: float | None = None) -> str:
  """A shared short link (maps.app.goo.gl) followed to the full link, only while it stays on Google's or Apple's map
  hosts"""
  deadline = time.monotonic() + LINK_TIME if deadline is None else deadline
  for _ in range(MAX_REDIRECTS):
    host = map_link_host(url)
    if host is None:
      raise NavError(400, "link_away", "the link leads away from Google Maps or Apple Maps")
    if host not in SHORT_HOSTS:
      return url
    try:
      with _ask(session, url, deadline) as response:
        location, status = response.headers.get("Location"), response.status_code
    except requests.RequestException as e:
      raise NavError(502, "link_failed", f"couldn't open the link ({type(e).__name__})") from None
    if status not in (301, 302, 303, 307, 308) or not location:
      raise NavError(400, "link_no_map", "the short link didn't lead to a map")
    url = urljoin(url, location)
  raise NavError(400, "link_no_map", "too many redirects")


def place(name: str, address: str, lat: float, lon: float) -> dict:
  return {"name": (name or address or f"{lat:.5f}, {lon:.5f}")[:MAX_NAME], "address": (address or "")[:MAX_NAME],
          "latitude": round(lat, 7), "longitude": round(lon, 7)}


class NavAPI:
  def __init__(self, params: Params | None = None, session=None):
    self.params = params or Params()
    self.session = session or requests.Session()

  # *** state ***

  def places(self) -> dict:
    value = self.params.get(PLACES_PARAM)
    try:
      data = json.loads(value) if isinstance(value, (str, bytes)) else value
      recent = [p for p in data.get("recent", []) if self._valid_place(p)][:MAX_RECENT]
      favorites = [p for p in data.get("favorites", []) if self._valid_place(p)][:MAX_FAVORITES]
    except (AttributeError, TypeError, ValueError):
      recent, favorites = [], []
    return {"recent": recent, "favorites": favorites}

  @staticmethod
  def _valid_place(p: Any) -> bool:
    return isinstance(p, dict) and isinstance(p.get("name"), str) and valid_coordinate(p.get("latitude"), p.get("longitude")) is not None

  def _save_places(self, places: dict) -> None:
    self.params.put(PLACES_PARAM, places, block=True)

  def destination(self) -> dict | None:
    value = self.params.get(DESTINATION_PARAM)
    try:
      data = json.loads(value) if isinstance(value, (str, bytes)) else value
      c = valid_coordinate(data["latitude"], data["longitude"])
    except (KeyError, TypeError, ValueError):
      return None
    if c is None:
      return None
    return {"latitude": c[0], "longitude": c[1], "name": str(data.get("place_name") or "")}

  def status(self) -> dict:
    token = user_token(self.params)
    path = offline_map_path()
    try:
      offline = {"present": path.is_file(), "size": path.stat().st_size if path.is_file() else 0}
    except OSError:
      offline = {"present": False, "size": 0}
    offline["mapd"] = mapd_maps_present()  # the maps picked under Offline maps: the map without an archive
    # TOP: not the car's position (LastGPSPositionLLK): neither the page nor the app shows it (search uses it here)
    return {
      "enabled": self.params.get_bool(ENABLED_PARAM),
      "destination": self.destination(),
      "token": mask_token(token),
      "offline_map": offline,
      "freeway": {
        "available": self.params.get("OsmLocationName") == "TW",
        "enabled": self.params.get_bool(FREEWAY_PARAM),
        "tdx_key": all(self.params.get(p) for p in TDX_PARAMS),
      },
      **self.places(),
    }

  # *** actions ***

  def set_destination(self, body: dict) -> dict:
    c = valid_coordinate(body.get("latitude"), body.get("longitude"))
    if c is None:
      raise NavError(400, "bad_coordinates", "latitude and longitude required")
    p = place(str(body.get("name") or ""), str(body.get("address") or ""), *c)
    self.params.put(DESTINATION_PARAM, {"latitude": p["latitude"], "longitude": p["longitude"], "place_name": p["name"]}, block=True)
    places = self.places()
    same = (p["latitude"], p["longitude"])
    places["recent"] = [p, *[r for r in places["recent"] if (r["latitude"], r["longitude"]) != same]][:MAX_RECENT]
    self._save_places(places)
    return p

  def clear_destination(self) -> None:
    self.params.remove(DESTINATION_PARAM)

  def set_enabled(self, body: dict) -> dict:
    """NavigationEnabled (the TOP toggle): navd and mapsd run with it, from the next drive or at once while driving. As the
    toggle, it turns opview on too (top_common.apply_toggle)"""
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
      raise NavError(400, "bad_value", "enabled: true or false")
    # imported here: the settings code is heavy, and the fleet manager (which serves this page too) needs it only for this
    from openpilot.selfdrive.ui.layouts.settings.top_common import apply_toggle
    apply_toggle(self.params, ENABLED_PARAM, enabled, block=True)
    return {"enabled": enabled}

  def actions(self) -> dict[str, Callable[[dict], dict]]:
    """POST /api/nav/<action> with a JSON object, on the opview server and the fleet manager"""
    return {
      "search": self.search,
      "destination": self.set_destination,
      "destination/clear": lambda body: self.clear_destination() or {},
      "favorite": self.favorite,
      "token": self.set_token,
      "enabled": self.set_enabled,
      "freeway": self.set_freeway,
      "tdx_key": self.set_tdx_key,
    }

  def favorite(self, body: dict) -> dict:
    places = self.places()
    if body.get("action") == "remove":
      c = valid_coordinate(body.get("latitude"), body.get("longitude"))
      if c is None:
        raise NavError(400, "bad_coordinates", "latitude and longitude required")
      places["favorites"] = [f for f in places["favorites"] if (f["latitude"], f["longitude"]) != (round(c[0], 7), round(c[1], 7))]
    else:
      c = valid_coordinate(body.get("latitude"), body.get("longitude"))
      if c is None:
        raise NavError(400, "bad_coordinates", "latitude and longitude required")
      p = place(str(body.get("name") or ""), str(body.get("address") or ""), *c)
      if len(places["favorites"]) >= MAX_FAVORITES and all((f["latitude"], f["longitude"]) != (p["latitude"], p["longitude"])
                                                          for f in places["favorites"]):
        raise NavError(409, "favorites_full", f"up to {MAX_FAVORITES} favorites")
      places["favorites"] = [p, *[f for f in places["favorites"] if (f["latitude"], f["longitude"]) != (p["latitude"], p["longitude"])]]
    self._save_places(places)
    return places

  def set_token(self, body: dict) -> dict:
    token = body.get("token")
    if token in ("", None):
      self.params.remove(TOKEN_PARAM)
      return {"token": ""}
    token = token.strip() if isinstance(token, str) else token
    if not valid_token(token):
      raise NavError(400, "token_format", "a Mapbox public token (pk.…) is needed")
    assert isinstance(token, str)
    verified = self._check_token(token)
    if verified is False:
      raise NavError(400, "token_invalid", "Mapbox says the token isn't valid")
    self.params.put(TOKEN_PARAM, token, block=True)
    cloudlog.info(f"opview: Mapbox token set ({mask_token(token)})")
    return {"token": mask_token(token), "verified": verified}

  def set_freeway(self, body: dict) -> dict:
    """FreewayTraffic, the toggle with Taiwan's maps in the OSM settings"""
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
      raise NavError(400, "bad_value", "enabled: true or false")
    self.params.put_bool(FREEWAY_PARAM, enabled, block=True)
    return {"enabled": enabled}

  def set_tdx_key(self, body: dict) -> dict:
    """the user's key of 交通部's TDX, both empty: removed. The answer says only that there's one"""
    key = tuple(str(body.get(name) or "").strip() for name in ("client_id", "client_secret"))
    if not any(key):
      for param in TDX_PARAMS:
        self.params.remove(param)
      return {"tdx_key": False}
    if not all(TDX_KEY_RE.fullmatch(part) for part in key):
      raise NavError(400, "tdx_format", "a TDX Client Id and Client Secret are needed")
    answer = key_answer(self.session, *key)
    if answer:
      cloudlog.warning(f"opview: TDX refused the key: {answer}")
      raise NavError(400, *TDX_REFUSALS.get(answer, ("tdx_refused", f"TDX refused, not necessarily because of the key ({answer})")))
    for param, part in zip(TDX_PARAMS, key, strict=True):
      self.params.put(param, part, block=True)
    cloudlog.info("opview: TDX key set")
    return {"tdx_key": True, "verified": True if answer == "" else None}

  def _check_token(self, token: str) -> bool | None:
    """True or False as Mapbox says, None when it couldn't be asked (saved then: no network on the hotspot yet)"""
    try:
      response = self.session.get(TOKEN_CHECK_URL, params={"access_token": token}, timeout=TIMEOUT)
      code = response.json().get("code")
    except (requests.RequestException, ValueError, AttributeError):
      return None
    if code == "TokenValid":
      return True
    if code in ("TokenInvalid", "TokenExpired", "TokenRevoked", "TokenMalformed") or response.status_code in REFUSED:
      return False
    return None

  def search(self, body: dict) -> dict:
    query = body.get("query")
    if not isinstance(query, str) or not query.strip():
      raise NavError(400, "query_required", "query required")
    query = query.strip()[:MAX_LINK]  # TOP: a link whole, cut it lost its coordinates (a 454-character Google link)
    if (c := parse_coordinates(query)) is not None:
      return {"source": "coordinates", "results": [place("", "", *c)]}
    link = LINK_RE.search(query)
    if link is not None and map_link_host(link[0]) is not None:
      deadline = time.monotonic() + LINK_TIME
      url = expand_link(link[0], self.session, deadline)
      coordinates, name = parse_map_link(url)
      if coordinates is None and names_one_place(url):
        coordinates = self._google_place(url, deadline)
      if coordinates is not None:
        # shared from Google Maps: its name first, then the link (whose name has the address before it)
        shared = query[:link.start()].strip().splitlines()
        title = shared[0].strip()[:MAX_NAME] if shared else ""
        # same_name: the text and its link are about the same place. The text can say anything, the phone shows another place first
        same_name = bool(title) and title in name
        if title and title != name:
          return {"source": "link", "same_name": same_name, "results": [place(title, name, *coordinates)]}
        return {"source": "link", "same_name": same_name, "results": [place(name, "", *coordinates)]}
      if not name:
        raise NavError(400, "link_no_place", "no place in the link")
      query = name  # a link with only the place's name: searched for
    return {"source": "mapbox", "results": self._mapbox_search(query[:MAX_QUERY], str(body.get("language") or ""))}

  def _google_place(self, url: str, deadline: float) -> tuple[float, float] | None:
    """A Google link without coordinates (a shared short link leads to one: the name and the feature id): its page's
    place, else where its feature id says"""
    near = feature_location(url)
    if (c := page_place(google_page(url, self.session, deadline), near)) is not None:
      cloudlog.info("nav: a Google link's place from its page")
      return c
    if near is not None:
      cloudlog.info("nav: a Google link's place from its feature id")
    return near

  def _mapbox_search(self, query: str, language: str) -> list[dict]:
    token = user_token(self.params)
    if token is None:
      raise NavError(409, "needs_token", "searching by name needs a Mapbox token; paste a Google Maps link or coordinates instead")
    params: dict[str, Any] = {"q": query, "access_token": token, "limit": SEARCH_LIMIT}
    position = coordinate_from_param("LastGPSPositionLLK", self.params)
    if position is not None:
      params["proximity"] = f"{position.longitude:.5f},{position.latitude:.5f}"
    if re.fullmatch(r"[a-z]{2}(-[A-Za-z]{2,4})?", language):
      params["language"] = language
    try:
      response = self.session.get(SEARCH_URL, params=params, timeout=TIMEOUT)
      if response.status_code == 422 and "language" in params:  # a language Mapbox doesn't search in
        params = {k: v for k, v in params.items() if k != "language"}
        response = self.session.get(SEARCH_URL, params=params, timeout=TIMEOUT)
    except requests.RequestException as e:
      raise NavError(502, "search_failed", f"Mapbox search failed ({type(e).__name__})") from None  # not the URL: it has the token
    if response.status_code in REFUSED:
      raise NavError(409, "token_refused", "Mapbox refused the token")
    if response.status_code != 200:
      raise NavError(502, "search_failed", f"Mapbox search failed ({response.status_code})")
    try:
      features = response.json().get("features", [])
    except (ValueError, AttributeError):
      raise NavError(502, "search_failed", "Mapbox search failed (not JSON)") from None
    results = []
    for f in features if isinstance(features, list) else []:
      try:
        lon, lat = f["geometry"]["coordinates"][:2]
        props = f.get("properties", {})
      except (KeyError, TypeError, ValueError, AttributeError):
        continue
      if (c := valid_coordinate(lat, lon)) is not None:
        results.append(place(str(props.get("name") or ""), str(props.get("full_address") or props.get("place_formatted") or ""), *c))
    return results
