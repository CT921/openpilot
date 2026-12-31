"""
TOP: the freeways' traffic now, from two public sources, one standing in for the other:

- 高速公路局's traffic database (tisvcloud.freeway.gov.tw), no key, new every minute. It answers in Taiwan only
- 交通部's TDX (tdx.transportdata.tw), with the user's own key (a free membership's: 5 requests a minute)

The speeds are 高速公路局's, TDX's without them. What happened (accidents, roadworks) TDX's, which says which lanes are
blocked by a published standard, 高速公路局's without a key. What they answer isn't trusted: sizes, times and numbers are checked.
"""
import datetime
import email.utils
import gzip
import io
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from typing import NamedTuple

import requests

from openpilot.top.mapd.freeway_traffic.ahead import CLOSED, Event
from openpilot.top.mapd.freeway_traffic.roads import network

HEADERS = {"User-Agent": "openpilot-TOP (Taiwan freeway traffic)", "Accept-Encoding": "gzip"}
BUREAU = "https://tisvcloud.freeway.gov.tw/history/"
BUREAU_SPEEDS = BUREAU + "motc20/LiveTraffic.xml"
BUREAU_EVENTS = BUREAU + "1min_incident_data_1968.xml"
TDX = "https://tdx.transportdata.tw/"
TDX_TOKEN = TDX + "auth/realms/TDXConnect/protocol/openid-connect/token"
TDX_SPEEDS = TDX + "api/basic/v2/Road/Traffic/Live/Freeway?$format=JSON"
TDX_EVENTS = TDX + "api/basic/v1/Traffic/RoadEvent/LiveEvent/Freeway?$top=1000&$format=JSON"  # 30 without $top

CONNECT_TIMEOUT_S, READ_TIMEOUT_S = 8., 12.
FILE_TIMEOUT_S = 30.
MAX_BYTES = 6 * 1024 * 1024  # unpacked. Dec 2026: 0.3 MB
PERIOD_S = 120.  # both: the speeds are 5 minutes' averages, and the file 0.3 MB if it comes unpacked
RETRY_S, RETRY_MAX_S = 30., 600.  # after an error, twice as long each time
REFUSED_S = 1800.  # after the site said no (not a failure): not asked again soon
STALE_S = 600.  # data older than this isn't the traffic now
AHEAD_S = 300.  # the sites' clock, and this one's
TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
MIN_SECTIONS = 0.2  # of the freeways' sections: with fewer known, no queue ahead says nothing. At night some have no cars to time
MAX_KPH = 160.
CLOSED_KPH = 250.  # 高速公路局's speed for a section that's closed


class SourceError(Exception):
  """refused: the site said no (a wrong key, not from here): not asked again soon. reason: why, by OAuth's name for it"""
  def __init__(self, message: str, refused: bool = False, reason: str = ""):
    super().__init__(message)
    self.refused = refused
    self.reason = reason


def wall_time() -> float:
  """the time of day, as the data has it: how old it is"""
  return time.time()  # noqa: TID251


# ---- what they say

def number(value) -> float | None:
  try:
    x = float(str(value).strip())
  except ValueError:
    return None
  return x if math.isfinite(x) else None


def when(value) -> float | None:
  """a time, "2026-10-21T06:26:23+08:00" or without the zone (Taiwan's), as time.time()"""
  try:
    t = datetime.datetime.fromisoformat(str(value).strip().replace("/", "-"))
  except ValueError:
    return None
  try:
    return (t if t.tzinfo else t.replace(tzinfo=TAIPEI)).timestamp()
  except (OverflowError, ValueError):
    return None


def section_speed(kph, congestion) -> float | None:
  """km/h, CLOSED, None if it isn't known"""
  speed, congestion_level = number(kph), str(congestion or "").strip()
  if congestion_level == "-1" or (speed == CLOSED_KPH and congestion_level != "-99"):
    return CLOSED
  if congestion_level == "-99" or speed is None:
    return None
  return speed if 0. < speed <= MAX_KPH else None


def speeds_of(records: list[dict], updated: float | None) -> tuple[float, dict[str, float]]:
  """(when they're from, km/h by section). An error with too few of the freeways' (MIN_SECTIONS): what isn't known isn't free traffic,
  and the other source may have them"""
  speeds: dict[str, float] = {}
  times = []
  for r in records:
    t = when(r.get("DataCollectTime")) or updated
    if t is not None:
      times.append(t)
    if t is None or (updated is not None and updated - t > STALE_S):
      continue  # a section whose detector stopped
    if (speed := section_speed(r.get("TravelSpeed"), r.get("CongestionLevel"))) is not None:
      speeds[str(r.get("SectionID") or "").strip()] = speed
  if not records or not times:
    raise SourceError("no sections in it")
  sections = network().section_ids
  if (known := len(sections & speeds.keys())) < MIN_SECTIONS * len(sections):
    raise SourceError(f"{known} of {len(sections)} sections")
  return updated if updated is not None else max(times), speeds


_DIGITS = "零一二三四五六七八九十"


def road_named(name: str) -> str | None:
  """"國道一號", "國道3號", "國道三甲", "國1高架" as roads.py has them. None for the others (快速公路, 南港聯絡道)"""
  m = re.fullmatch(r"國(?:道)?(\d+|[一二三四五六七八九十])(號|甲線?|高架)?(.*)", re.sub(r"\s", "", str(name or "")))
  if m is None:
    return None
  digits = m[1] if m[1].isdigit() else str(_DIGITS.index(m[1]))
  if "高架" in (m[2] or "") + m[3]:
    return "1H" if digits == "1" else None
  if m[3] and not m[3].startswith(("(", "（")):
    return None
  return digits + ("A" if (m[2] or "").startswith("甲") else "")


def kilometre(value) -> float | None:
  """"67K+500", "12.0", "12.0K" in m"""
  m = re.fullmatch(r"(\d+(?:\.\d+)?)K?(?:\+(\d+(?:\.\d+)?))?", str(value if value is not None else "").upper().replace(" ", ""))
  if m is None:
    return None
  return float(m[1]) * 1000. + float(m[2] or 0.)


def lanes_blocked(value) -> str | None:
  """"2,RS" (from the inside 1, 2, 3; LS, RS the shoulders), "all", "" if none are, None if it isn't said. TDX counts from 0"""
  parts = [p for p in re.split(r"[,，;\s]+", str(value if value is not None else "").upper()) if p]
  if parts == ["-1"]:
    return ""
  if "999" in parts:
    return "all"
  lanes, shoulders = set(), []
  for p in parts:
    if p in ("LS", "RS"):
      shoulders.append(p)
    elif p.isdigit() and int(p) < 10:
      lanes.add(int(p) + 1)
    else:
      return None
  if not lanes and not shoulders:
    return None
  return ",".join([*(["LS"] if "LS" in shoulders else []), *(str(n) for n in sorted(lanes)), *(["RS"] if "RS" in shoulders else [])])


def bureau_lanes_blocked(value) -> str | None:
  """高速公路局's: a digit for each lane, "01000000000000000000", 1 if it's blocked. "" if none are. Which digit is which lane isn't
  published: None, not said, for the others"""
  return "" if re.fullmatch(r"0+", str(value if value is not None else "").strip()) else None


# what's in the words is looked at first: they say more than the type's number
_WORDS = (("closed", ("封閉",)), ("obstacle", ("散落物", "掉落物", "落石", "障礙物", "動物")), ("breakdown", ("故障", "拋錨")),
          ("accident", ("事故", "車禍", "追撞", "翻車", "火燒車")), ("disaster", ("災", "坍", "崩塌")),
          ("weather", ("濃霧", "強風", "積水", "豪雨", "天候", "氣候", "結冰")), ("roadwork", ("施工", "養護", "工程")), ("control", ("管制",)))
_TYPES = {1: "accident", 2: "roadwork", 4: "control", 5: "weather", 6: "disaster", 7: "other", 8: "other"}


def event_kind(words: str, type_: int | None = None) -> str | None:
  if "壅塞" in words or type_ == 3:  # the speeds say where it's slow, but for an exit's queue
    return "exitJam" if "出口" in words else None
  if any(w in words for w in ("解除", "已排除", "匝道")):
    return None  # over, or not on the road itself
  shoulder_open = "路肩" in words and "開放" in words  # to traffic: a lane more, and nothing else happened. Comes as a restriction
  for kind, known in _WORDS:
    if any(w in words for w in known) and not (kind == "control" and shoulder_open):
      # a lane closed for roadworks isn't the road closed
      return kind if kind != "closed" else "roadwork" if "施工" in words else "control"
  return None if shoulder_open else _TYPES.get(type_ or 0)


def as_event(kind: str | None, road: str | None, up: bool | None, first: float | None, last: float | None, lanes: str | None,
             place: str = "", closed: bool = False) -> Event | None:
  if kind is None or road is None or up is None or first is None:
    return None
  if kind in ("roadwork", "control", "other") and lanes is not None and not re.search(r"\d|all", lanes) and not closed:
    return None  # beside the road, or on its shoulder: nothing to do about it
  if closed or (lanes == "all" and kind != "exitJam"):
    kind = "closed"
  last = first if last is None else last
  if abs(last - first) > 60000.:
    last = first
  return Event(kind, road, up, min(first, last), max(first, last), lanes or "", place)


def _one(value) -> dict:
  """a segment, or the first of several"""
  value = value[0] if isinstance(value, list) and value else value
  return value if isinstance(value, dict) else {}


UP_WORDS = {"南": True, "東": True, "北": False, "西": False}


def tdx_event(e: dict, now: float) -> Event | None:
  location, impact = _one(e.get("Location")), _one(e.get("Impact"))
  at = _one(location.get("FreeExpressHighway"))
  words = f"{e.get('EventTitle') or ''} {e.get('Description') or ''}"
  type_ = number(e.get("EventType"))
  kind = event_kind(words, int(type_) if type_ is not None else None)
  expires, starts = when(e.get("ExpireTime")), when(e.get("EffectiveTime"))
  if (expires is not None and expires < now) or (starts is not None and starts > now + AHEAD_S):
    return None
  if number(e.get("LocationType")) not in (None, 0.) and kind != "exitJam":
    return None  # on a ramp
  regulations = impact.get("Regulations")
  regulations = regulations if isinstance(regulations, list) else []
  closed = kind != "exitJam" and (1 in regulations or number(impact.get("Severity")) == 2.)
  direction = str(at.get("Direction") or "")[:1]
  return as_event(kind, road_named(at.get("Road") or ""), UP_WORDS.get(direction), kilometre(at.get("StartKM")), kilometre(at.get("EndKM")),
                  lanes_blocked(impact.get("BlockedLanes")), str(at.get("Interchange") or "")[:12], closed)


def bureau_event(e: dict[str, str]) -> list[Event]:
  """1968's: the road and the way by numbers, the kilometres in m"""
  road = {"1H": "1H", "N1H": "1H", "3A": "3A", "N3A": "3A", "2A": "2A", "N2A": "2A"}.get(e.get("freewayId", "").upper(), e.get("freewayId", ""))
  words = f"{e.get('inc_type_name', '')} {e.get('inc_name', '')}"
  if when(e.get("inc_end_time", "")) is not None:
    return []  # it's over
  first, last = number(e.get("from_milepost")), number(e.get("to_milepost"))
  first = number(e.get("inc_location")) if first is None else first
  place = e.get("interchange", "")
  events = []
  for up in {"1": (True,), "2": (False,), "3": (True,), "4": (False,), "5": (True, False), "6": (True, False)}.get(e.get("directionId", ""), ()):
    event = as_event(event_kind(words), road if road in ROADS else None, up, first, last,
                     bureau_lanes_blocked(e.get("inc_blockage")),
                     "" if place == "NA" else place[:12])
    if event is not None:
      events.append(event)
  return events


ROADS = ("1", "1H", "2", "2A", "3", "3A", "4", "5", "6", "8", "10")


# ---- their files

def xml_records(file: bytes, item: str) -> tuple[ET.Element, list[dict[str, str]]]:
  """(the whole, each <item>: its attributes, and what's in the elements in it)"""
  text = file.decode("utf-8-sig", "replace").lstrip()
  if re.search(r"<!(DOCTYPE|ENTITY)", text, re.IGNORECASE):
    raise SourceError("not the file")
  if re.match(r"(<\?xml[^>]*>\s*)?<html", text, re.IGNORECASE):
    raise SourceError("a web page, not the file", refused=True)
  try:
    root = ET.fromstring(text)
  except (ET.ParseError, ValueError) as e:
    raise SourceError(f"not XML: {e}") from e
  records = []
  for element in root.iter():
    element.tag = element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""
    if element.tag == item:
      records.append({**element.attrib, **{c.tag.rpartition("}")[2]: (c.text or "").strip() for c in element if isinstance(c.tag, str)}})
  return root, records


def parse_bureau_speeds(file: bytes, now: float) -> tuple[float, dict[str, float]]:
  root, records = xml_records(file, "LiveTraffic")
  return speeds_of(records, when(root.findtext("UpdateTime") or root.get("UpdateTime")))


def bureau_records(file: bytes) -> tuple[float | None, list[dict[str, str]]]:
  """(when it's from, its events as they came). Their element isn't the same as in its other files: found by what every one has (its
  number and its road)"""
  root, _ = xml_records(file, "")
  records, newest = [], None
  for element in root.iter():
    record = {**element.attrib, **{c.tag: (c.text or "").strip() for c in element if len(c) == 0}}
    if "freewayId" in record and "incidentId" in record:
      records.append(record)
    if (t := when(record.get("time") or record.get("updatetime"))) is not None:
      newest = max(t, newest or t)
  if not records and root.tag.lower() == "html":
    raise SourceError("a web page, not the file", refused=True)
  if not records and len(root) > 0 and newest is None:
    raise SourceError("no events in it that are known")
  return newest, records


def parse_bureau_events(file: bytes, now: float) -> tuple[float | None, list[Event]]:
  newest, records = bureau_records(file)
  return newest, [event for record in records for event in bureau_event(record)]


def tdx_records(file: bytes, wrapper: str) -> tuple[dict, list[dict]]:
  try:
    data = json.loads(file)
  except ValueError as e:
    raise SourceError(f"not JSON: {e}") from e
  records = data.get(wrapper) if isinstance(data, dict) else data
  if not isinstance(records, list):
    raise SourceError(f"no {wrapper} in it")
  return data if isinstance(data, dict) else {}, [r for r in records if isinstance(r, dict)]


def parse_tdx_speeds(file: bytes, now: float) -> tuple[float, dict[str, float]]:
  data, records = tdx_records(file, "LiveTraffics")
  return speeds_of(records, when(data.get("SrcUpdateTime")) or when(data.get("UpdateTime")))


def parse_tdx_events(file: bytes, now: float) -> tuple[float | None, list[Event]]:
  data, records = tdx_records(file, "LiveEvents")
  events = [event for e in records if (event := tdx_event(e, now)) is not None]
  return when(data.get("UpdateTime")), events


# ---- getting them

def refusal(answer: bytes) -> str:
  """{"error": "invalid_client", ...}: its name, "" if it isn't one"""
  try:
    reason = json.loads(answer)["error"]
  except (ValueError, KeyError, TypeError):
    return ""
  return reason if isinstance(reason, str) and re.fullmatch(r"[a-z_]{1,40}", reason) else ""


class Answer(NamedTuple):
  file: bytes
  modified: float | None  # when the site last wrote it, time.time(), None if it doesn't say


def last_modified(header) -> float | None:
  try:
    return email.utils.parsedate_to_datetime(header).timestamp()
  except (TypeError, ValueError, OverflowError):
    return None


def request(session: requests.Session, method: str, url: str, **kwargs) -> Answer:
  """the answer, unpacked. No redirects: neither site has any"""
  headers = {**HEADERS, **kwargs.pop("headers", {})}
  deadline = time.monotonic() + FILE_TIMEOUT_S
  try:
    with session.request(method, url, headers=headers, timeout=(CONNECT_TIMEOUT_S, READ_TIMEOUT_S), stream=True,
                         allow_redirects=False, **kwargs) as response:
      if response.status_code != 200:
        refused = response.status_code in (400, 401, 403)
        reason = refusal(next(iter(response.iter_content(4096)), b"")) if refused else ""
        raise SourceError(f"HTTP {response.status_code}", refused, reason)
      modified = last_modified(response.headers.get("Last-Modified"))
      chunks, size = [], 0
      for chunk in response.iter_content(64 * 1024):
        chunks.append(chunk)
        size += len(chunk)
        if size > MAX_BYTES or time.monotonic() > deadline:
          raise SourceError("too big" if size > MAX_BYTES else "too slow")
  except requests.exceptions.RequestException as e:
    raise SourceError(type(e).__name__) from e  # not its text: a request's has its address
  file = b"".join(chunks)
  if file[:2] == b"\x1f\x8b":  # packed as a file, not on the way
    try:
      with gzip.open(io.BytesIO(file)) as f:
        file = f.read(MAX_BYTES + 1)
    except (OSError, EOFError) as e:
      raise SourceError("not gzip") from e
    if len(file) > MAX_BYTES:
      raise SourceError("too big")
  return Answer(file, modified)


class TdxKey:
  """a token for the user's key, got again when it runs out or the key was changed"""
  def __init__(self, credentials: Callable[[], tuple[str, str]]):
    self.credentials = credentials
    self.key: tuple[str, str] = ("", "")
    self.token = ""
    self.until = 0.

  @property
  def given(self) -> bool:
    return all(self.credentials())

  def headers(self, session: requests.Session) -> dict[str, str]:
    key = self.credentials()
    if not all(key):
      raise SourceError("no key", refused=True)
    if key != self.key or time.monotonic() > self.until or not self.token:
      self.key, self.token = key, ""
      answer = request(session, "POST", TDX_TOKEN, data={"grant_type": "client_credentials", "client_id": key[0], "client_secret": key[1]}).file
      try:
        reply = json.loads(answer)
        token, lasts = str(reply["access_token"]), min(float(reply.get("expires_in", 600)), 86400.)
      except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise SourceError("no token in the answer") from e
      if not re.fullmatch(r"[\x21-\x7e]{1,8192}", token):
        raise SourceError("no token in the answer")
      self.token, self.until = token, time.monotonic() + max(lasts - 120., 60.)
    return {"Authorization": f"Bearer {self.token}"}

  def forget(self) -> None:
    self.token = ""


def key_answer(session: requests.Session, client_id: str, client_secret: str) -> str | None:
  """what TDX says to the key: "" it's good, "invalid_client" it knows no such id (also one that isn't saved yet in its member centre),
  "unauthorized_client" the secret isn't the id's, "HTTP 403" or another reason. None if it couldn't be asked (no network)"""
  try:
    TdxKey(lambda: (client_id, client_secret)).headers(session)
  except SourceError as e:
    return (e.reason or str(e)) if e.refused else None
  return ""


@dataclass
class Feed[T]:
  """one file of one source, asked for again and again"""
  source: str  # freewayBureau, tdx (FreewayTrafficTOP.Source)
  get: Callable[[], Answer]
  parse: Callable[[bytes, float], tuple[float | None, T]]
  period: float
  usable: Callable[[], bool] = lambda: True
  next_t: float = -math.inf  # time.monotonic()
  errors: int = 0
  error: str = ""  # the last one's, "" if it went well
  time: float = 0.  # what the data's from, time.time()
  data: T | None = None

  def fresh(self, wall: float) -> bool:
    return self.data is not None and -AHEAD_S <= wall - self.time <= STALE_S

  def take(self, answer: Answer, wall: float) -> None:
    """a file that doesn't say when it's from is from when the site wrote it: one it stopped writing was always from now"""
    said, self.data = self.parse(answer.file, wall)
    self.time = next((t for t in (said, answer.modified) if t is not None), wall)

  def update(self, now: float, wall: float) -> None:
    try:
      self.take(self.get(), wall)
      if not self.fresh(wall):
        raise SourceError(f"{(wall - self.time) / 60.:.0f} min old")
      self.errors, self.error, self.next_t = 0, "", now + self.period
    except SourceError as e:
      self.errors += 1
      self.error = str(e)
      self.next_t = now + (REFUSED_S if e.refused else max(min(RETRY_S * 2 ** (self.errors - 1), RETRY_MAX_S), self.period))


class Sources:
  def __init__(self, credentials: Callable[[], tuple[str, str]], session: requests.Session | None = None):
    self.session = session or requests.Session()
    self.key = TdxKey(credentials)
    self.asked_with: tuple[str, str] = ("", "")

    def bureau(url: str) -> Callable[[], Answer]:
      return lambda: request(self.session, "GET", url)

    def tdx(url: str) -> Callable[[], Answer]:
      def get() -> Answer:
        try:
          return request(self.session, "GET", url, headers=self.key.headers(self.session))
        except SourceError as e:
          if e.refused:
            self.key.forget()
          raise
      return get

    def given() -> bool:
      return self.key.given

    self.speeds: list[Feed[dict[str, float]]] = [
      Feed("freewayBureau", bureau(BUREAU_SPEEDS), parse_bureau_speeds, PERIOD_S),
      Feed("tdx", tdx(TDX_SPEEDS), parse_tdx_speeds, PERIOD_S, given)]
    self.events: list[Feed[list[Event]]] = [
      Feed("tdx", tdx(TDX_EVENTS), parse_tdx_events, PERIOD_S, given),
      Feed("freewayBureau", bureau(BUREAU_EVENTS), parse_bureau_events, PERIOD_S)]

  @property
  def feeds(self) -> "list[Feed]":
    return [*self.speeds, *self.events]

  def update(self) -> bool:
    """ask what's due, in each list the next one only if the one before it has nothing. True if anything was asked"""
    if (key := self.key.credentials()) != self.asked_with:  # another key: TDX's asked at once, whatever it said to the last
      self.asked_with = key
      for feed in self.feeds:
        if feed.source == "tdx":
          feed.next_t, feed.errors, feed.error, feed.data = -math.inf, 0, "", None
    asked = False
    for feeds in (self.speeds, self.events):
      for feed in feeds:
        if not feed.usable():
          continue
        if time.monotonic() >= feed.next_t:
          asked = True
          feed.update(time.monotonic(), wall_time())
        if feed.fresh(wall_time()):
          break
    return asked

  @staticmethod
  def best[T](feeds: list[Feed[T]]) -> Feed[T] | None:
    return next((f for f in feeds if f.fresh(wall_time())), None)
