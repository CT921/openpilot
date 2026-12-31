"""
TOP: where tw_limits' files come from, and downloading them. data.gov.tw is asked for each file's address first: some
change with every release (the cameras', daily). Its last known one otherwise. A list that's a page of a site is looked for in the
site's own index of them.
"""
import datetime
import functools
import json
import math
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.ssl_ import create_urllib3_context

from openpilot.common.swaglog import cloudlog
from openpilot.top.mapd.tw_limits import ENFORCEMENT
from openpilot.top.mapd.tw_limits.check import date_problem
from openpilot.top.mapd.tw_limits.enforcement import LISTS, Copy
from openpilot.top.selfdrive.modeld.driving_models import GITHUB_REMOTE_RE

DATASET_API = "https://data.gov.tw/api/v2/rest/dataset/{}"
# what it is: no browser. 彰化縣's and 嘉義市's sites answered 400 to "openpilot-TOP (Taiwan speed limit data update)" (Dec 2026)
HEADERS = {"User-Agent": "openpilot-TOP/1.0"}
# 嘉義縣's (Dec 2026): DH_KEY_TOO_SMALL, 1024 bits. What Python offers by itself, with RSA's key exchange for DHE
WEAK_DHE = ("https://ws-tm.cyhg.gov.tw/",)
NO_DHE = "ECDHE+AESGCM:ECDHE+CHACHA20:ECDHE+AES:RSA+AESGCM:RSA+AES:!aNULL:!eNULL:!SHA1"
CONNECT_TIMEOUT_S = 10.
READ_TIMEOUT_S = 30.
FILE_TIMEOUT_S = 180.  # a whole file, however slowly it comes
TRIES = 2
RETRY_WAIT_S = 3.
MAX_REDIRECTS = 5
DATASET_MAX_BYTES = 1024 * 1024  # data.gov.tw's answer: some kB
INDEX_MAX_BYTES = 2 * 1024 * 1024

# the only sites asked, for every address and every redirect: data.gov.tw's answer names where a file is, and a site where it
# went, neither is to send the device anywhere else (its own network, a site without TLS)
HOSTS = re.compile(r"([a-z0-9-]+\.)*gov\.tw|([a-z0-9-]+\.)*gov\.taipei|data\.taipei|www\.tgos\.tw")
# where everybody's repos are: a copy is only asked for by its own address there, no redirect followed
COPY_HOST = "raw.githubusercontent.com"

# 公路局's site asks who it takes for a robot to show they're a person (hCaptcha), a device at home too (Dec 2026): 省道's data is
# also kept on this branch of the repo the device was installed from (GitRemote, as the driving models' list). Its README says how
COPY_BRANCH = "tw-limits"
COPY_FILE = "tw_limits.json.gz"
COPY_MAX_BYTES = 4 * 1024 * 1024


class DownloadError(Exception):
  """offline: no connection at all, not the site's answer. refused: the site doesn't give the file now, not asked again"""
  def __init__(self, message: str, offline: bool = False, refused: bool = False):
    super().__init__(message)
    self.offline = offline
    self.refused = refused


@dataclass(frozen=True)
class Source:
  group: str
  title: str
  url: str  # the last known address
  dataset: str = ""  # data.gov.tw's number, "" if the file isn't there
  match: str = ""  # in the description of the one wanted, of a dataset with several, or in its title in the index: a pattern
  page: bool = False  # what's wanted is a page, not a file
  index: str = ""  # a page too, and this the one that links to it, the newest first
  max_mb: int = 24
  latest: bool = False  # of several files that match, the newest one (_newest). Else it has to be the only one
  copy: str = ""  # its name in LISTS_COPY


# touror-data (Dec 2026), an open platform that collects the police's lists of the counties, corrects and publishes them, has the
# files as they came (raw/), renewed weekly: for a list that its own site doesn't give now. Somebody's own repo, that changes without
# anybody here looking at it: a copy is only taken if it's newer and mostly what's known (enforcement.copy_problem). These only warn:
# no limit is from there
LISTS_COPY = "https://raw.githubusercontent.com/reegggllllaaaaa-cpu/touror-data/main/raw/speedcams/"
LISTS_COPY_MANIFEST = "https://raw.githubusercontent.com/reegggllllaaaaa-cpu/touror-data/main/manifest.json"  # says when that was
LIST_TIMEOUT_S = 75.  # one of enforcement.LISTS, its address and its copy too: they're small
COPIES_DAY_S = 20.  # and the manifest of the copies, once


SOURCES = {
  "signs": Source("provincial", "交通部公路局 省道速限圖資",
                  "https://www.thb.gov.tw/Common/ThbOpenDataService.ashx?SN=488&format=4&rel=156903", "105021"),
  "posts": Source("provincial", "交通部公路局 省道里程坐標(里程牌標誌)",
                  "https://www.thb.gov.tw/Common/ThbOpenDataService.ashx?SN=484&format=4&rel=156905", "7040"),
  "freeway_limits": Source("freeway", "交通部高速公路局 國道各主要路段速限表",
                           "https://www.freeway.gov.tw/Upload/DownloadFiles/" +
                           "%e5%9c%8b%e9%81%93%e5%90%84%e4%b8%bb%e8%a6%81%e8%b7%af%e6%ae%b5%e9%80%9f%e9%99%90.csv", "40476"),
  "freeway_posts": Source("freeway", "交通部高速公路局 國道交通標誌位置", "https://www.freeway.gov.tw/UserFiles/國道交通標誌位.csv", "98447"),
  "cameras": Source("cameras", "內政部警政署 測速執法設置點",
                    "https://opdadm.moi.gov.tw/api/v1/no-auth/resource/api/dataset/EA5E6FCD-B82D-43B7-A5CF-E9893253187E/resource/" +
                    "1E0C74CB-1ECD-4919-966F-A2D9CFA27C91/download", "7320"),
  "taipei": Source("taipei", "臺北市交通管制工程處 市區道路速限",
                   "https://data.taipei/api/dataset/ba35cc86-d2b7-4367-ab26-d0032967050f/resource/bf38a8ff-8af3-447d-a1b4-962019fb10cb/download",
                   "121671", "50公里"),
  "mobile_ntpc": Source("mobile_ntpc", "新北市政府警察局交通警察大隊 移動式科學儀器執法設備設置地點",
                        "https://www.traffic.police.ntpc.gov.tw/cp-3313-97704-27.html", match="移動式科學儀器執法設備設置地點",
                        index="https://www.traffic.police.ntpc.gov.tw/lp-3313-27-1-60.html", max_mb=4),
  "mobile_taichung": Source("mobile_taichung", "臺中市政府警察局 移動式測速照相取締地點",
                            "https://newdatacenter.taichung.gov.tw/api/v1/no-auth/resource.download?rid=98a68386-8664-4004-a00b-5318e826646e",
                            "170672", max_mb=4),
  # it sends to tra6.hccp.gov.tw now (Dec 2026)
  "mobile_hsinchu": Source("mobile_hsinchu", "新竹市警察局 科學儀器(移動式)取締地點", "https://tra.hccp.gov.tw/pages/camera", page=True, max_mb=4),
}

# enforcement.LISTS': (data.gov.tw's number, which of its files, its name in LISTS_COPY)
_LISTS = {
  "freeway": ("13940", "", "highway_13940.zip"),
  "freeway_ramps": ("100856", "", "national_redlight_100856.csv"),
  "freeway_interchanges": ("100855", "", ""),
  "keelung": ("178159", "", "keelung_tech_178159.csv"),
  "taipei": ("130111", "^(?!.*件數)", "taipei_130111.csv"),
  "taipei_tech": ("135957", "", "taipei_tech_135957.csv"),
  "ntpc": ("123740", "", "newtaipei_123740.csv"),
  "taoyuan": ("25935", "", "taoyuan_fixed_25935.csv"),
  "taoyuan_tech": ("178168", "", "taoyuan_tech_178168.csv"),
  "taoyuan_sections": ("171463", "", "taoyuan_section_171463_2024h2.csv"),
  "hsinchu": ("67491", "", "hsinchucity_67491.csv"),
  "hsinchu_tech": ("178144", "", "hsinchucity_tech_178144.csv"),
  "hsinchu_county": ("173211", "", "hsinchucounty_173211.csv"),
  "miaoli_tech": ("172178", "", "miaoli_tech_172178.csv"),
  "miaoli_sections": ("172952", "", "miaoli_section_172952.csv"),
  "taichung": ("83881", "", ""),
  "taichung_tech": ("170673", "", "taichung_tech_170673.csv"),
  "changhua": ("27969", "", "changhua_fixed_27969.csv"),
  "changhua_tech": ("172905", "", ""),
  "nantou": ("38357", "", "nantou_38357.csv"),
  "yunlin": ("178358", "", "yunlin_178358.csv"),
  "yunlin_tech": ("178357", "", ""),
  "chiayi": ("52544", "", "chiayicity_52544.csv"),
  "chiayi_tech": ("161852", "", ""),
  "chiayi_county": ("178143", "", "chiayicounty_178143.csv"),
  "chiayi_county_tech": ("178140", "", ""),
  "tainan_tech": ("139129", "", ""),
  "kaohsiung": ("176549", "", "kaohsiung_tech_115.csv"),
  "kaohsiung_sections": ("169081", "", ""),
  "kaohsiung_junctions": ("176561", "", ""),
  "kaohsiung_transport": ("176558", "", ""),
  "kaohsiung_pedestrian": ("176555", "", ""),
  "kaohsiung_rented": ("177827", "", ""),
  "kaohsiung_red_light": ("169077", "", ""),
  "kaohsiung_parking": ("169078", "", ""),
  "kaohsiung_banned": ("176551", "", ""),
  "kaohsiung_light_rail": ("176560", "", ""),
  "pingtung": ("146681", "", "pingtung_fixed_146681.csv"),
  "pingtung_tech": ("159972", "", ""),
  "taitung": ("179389", "^(?!.*(?:科技|區間))", ""),
  "taitung_tech": ("179389", "科技執法", ""),
  "taitung_sections": ("179389", "區間平均", ""),
  "yilan": ("128438", "", ""),
  "penghu": ("156415", "", "penghu_fixed_156415.csv"),
  "penghu_tech": ("172940", "", "penghu_tech_172940.csv"),
  "kinmen_tech": ("178121", "", ""),
}
SOURCES |= {f"{ENFORCEMENT}.{name}": Source(ENFORCEMENT, LISTS[name].title, "", dataset, match, max_mb=4, latest=True, copy=copy)
            for name, (dataset, match, copy) in _LISTS.items()}


def allowed(url: str) -> bool:
  """https, on one of HOSTS"""
  try:
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.port in (None, 443) and "@" not in parts.netloc and \
      HOSTS.fullmatch(parts.hostname or "") is not None
  except ValueError:
    return False


class _NoDhe(HTTPAdapter):
  """to a site whose Diffie-Hellman key is too small for OpenSSL to take: with the other key exchanges it has. Its certificate is checked
  as any other's"""
  def init_poolmanager(self, *args, **kwargs):
    super().init_poolmanager(*args, ssl_context=create_urllib3_context(ciphers=NO_DHE), **kwargs)


def new_session() -> requests.Session:
  session = requests.Session()
  for site in WEAK_DHE:
    session.mount(site, _NoDhe())
  return session


def _open(session: requests.Session, url: str, may_ask: Callable[[str], bool]) -> requests.Response:
  """the site's answer, its redirects followed while it may_ask() where they go: a plain http one by https instead"""
  for _ in range(MAX_REDIRECTS + 1):
    if not may_ask(url):
      raise DownloadError(f"not asked: {url[:100]}")
    response = session.get(url, headers=HEADERS, timeout=(CONNECT_TIMEOUT_S, READ_TIMEOUT_S), stream=True, allow_redirects=False)
    target = session.get_redirect_target(response)
    if target is None:
      return response
    response.close()
    url = urljoin(url, target)
    if url.startswith("http://") and may_ask(by_tls := "https://" + url.removeprefix("http://")):
      url = by_tls
  raise DownloadError(f"more than {MAX_REDIRECTS} redirects")


def _get(session: requests.Session, url: str, max_bytes: int, page: bool = False, copy: bool = False, until: float = math.inf) -> bytes:
  """the file, or an error by FILE_TIMEOUT_S and until, whatever the site does: a read waits READ_TIMEOUT_S for each few bytes, and one
  that sends those now and then would hold up the whole update, to where it's stopped with nothing of it kept. In a thread, then, whose
  connection is shut at the end"""
  now = time.monotonic()
  if now >= until:
    raise DownloadError("no time left")
  deadline = min(now + FILE_TIMEOUT_S, until)
  found: list[bytes | Exception] = []
  answers: list[requests.Response] = []

  def fetch() -> None:
    try:
      found.append(_fetch(session, url, max_bytes, page, (lambda to: to == url) if copy else allowed, deadline, answers))
    except Exception as e:
      found.append(e)

  thread = threading.Thread(target=fetch, daemon=True)
  thread.start()
  thread.join(deadline - now)
  if not found:
    for answer in answers:  # else it goes on reading, for as long as the site sends a byte now and then
      try:
        answer.raw.shutdown()  # close() would wait for that read
      except Exception as e:  # an older urllib3 hasn't it, or it ended just now: the thread doesn't keep the process
        cloudlog.warning(f"tw_limits: {url[:100]} left reading: {type(e).__name__}")
    raise DownloadError(f"not whole in {deadline - now:.0f} s")
  if isinstance(found[0], Exception):
    raise found[0]
  return found[0]


def _fetch(session: requests.Session, url: str, max_bytes: int, page: bool, may_ask: Callable[[str], bool], deadline: float,
           answers: list[requests.Response]) -> bytes:
  with _open(session, url, may_ask) as response:
    answers.append(response)
    if response.status_code != 200:
      raise DownloadError(f"HTTP {response.status_code}", refused=response.status_code in (401, 403, 429))
    chunks, size = [], 0
    for chunk in response.iter_content(64 * 1024):
      chunks.append(chunk)
      size += len(chunk)
      if size > max_bytes:
        raise DownloadError(f"more than {max_bytes} bytes")
      if time.monotonic() > deadline:
        raise DownloadError("not whole in time")
    if not size:
      raise DownloadError("empty")
    file = b"".join(chunks)
    if not page and file[:64].lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<"):
      # 公路局's site asks who it takes for a robot to show it's a browser (Dec 2026, after many downloads in an hour)
      raise DownloadError("a web page, not the file", refused=True)
    return file


def get(session: requests.Session, url: str, max_bytes: int, page: bool = False, tries: int = TRIES, copy: bool = False,
        until: float = math.inf) -> bytes:
  """the file (or the page it is), tried again unless the site refuses it or it's until (time.monotonic()). DownloadError says why not
  (never the TLS check left out). copy: on COPY_HOST, asked for at this address alone"""
  for n in range(tries):
    try:
      return _get(session, url, max_bytes, page, copy, until)
    except DownloadError as e:
      if e.refused:
        raise
      error = e
    except requests.exceptions.SSLError as e:  # a ConnectionError too, but the site did answer
      error = DownloadError(f"TLS: {e}")
    except (requests.exceptions.ConnectionError, requests.exceptions.ConnectTimeout) as e:
      error = DownloadError(type(e).__name__, offline=True)
    except requests.exceptions.RequestException as e:
      error = DownloadError(type(e).__name__)
    if n + 1 == tries or time.monotonic() + RETRY_WAIT_S >= until:
      break
    time.sleep(RETRY_WAIT_S)
  raise error


def copy_url(remote: str | None) -> str | None:
  m = GITHUB_REMOTE_RE.match(remote or "")
  return f"https://{COPY_HOST}/{m[1]}/{m[2]}/{COPY_BRANCH}/{COPY_FILE}" if m else None


class _Links(HTMLParser):
  """[(address, text)] of a page's links"""
  def __init__(self):
    super().__init__()
    self.found: list[tuple[str, str]] = []
    self._open = False

  def handle_starttag(self, tag, attrs):
    if tag == "a":
      self.found.append((dict(attrs).get("href") or "", ""))
      self._open = True

  def handle_endtag(self, tag):
    self._open = self._open and tag != "a"

  def handle_data(self, data):
    if self._open:
      href, text = self.found[-1]
      self.found[-1] = href, text + data


_TITLE_DATE = re.compile(r"(?<!\d)(1\d\d)[-./年]?(\d\d)[-./月]?(\d\d)(?!\d)")  # 1151126, 115.11.26


def indexed(session: requests.Session, source: Source, until: float = math.inf) -> str:
  """a page's address in its site's index, the last known one if it isn't there: the newest by the date in its title, the first of
  those without one"""
  links = _Links()
  try:
    links.feed(_get(session, source.index, INDEX_MAX_BYTES, page=True, until=until).decode("utf-8", "replace"))
    titled = [(found.groups() if (found := _TITLE_DATE.search(text)) else (), href) for href, text in links.found if re.search(source.match, text)]
    url = urljoin(source.index, max(titled, key=lambda title: title[0])[1].strip()) if titled else ""
  except (DownloadError, requests.exceptions.RequestException, ValueError) as e:
    cloudlog.warning(f"tw_limits: {source.index}: {type(e).__name__}, its last known address")
    return source.url
  return url or source.url  # download() asks the known one if this isn't one of HOSTS


_ANNOUNCEMENT = re.compile(r"第\s*(\d+)\s*次")
_OF_WHEN = re.compile(r"(?<!\d)(20\d\d|1\d\d)(?=\s*[年./-]|\s*[上下]半)\s*[年度./-]*\s*(?:(\d{1,2})(?!\d)|([上下])半年?)?\s*[月./-]?\s*(\d{1,2}(?!\d))?")


def _said_when(text: str) -> tuple[int, int, int, int]:
  """(year, month, day, announcement) of a file, by its description: 114年第4次公告, 2024下半年, 自115.12.1更新. 0 for what it doesn't say"""
  number = int((_ANNOUNCEMENT.search(text) or [0, 0])[1])
  text = _ANNOUNCEMENT.sub("", text)
  if (m := _OF_WHEN.search(text)) is None:
    return 0, 0, 0, number
  year, month, half, day = m.groups()
  return int(year) + (1911 if int(year) < 1911 else 0), int(month or {"上": 6, "下": 12}.get(half, 0)), int(day or 0), number


# what a file is of, by the words of its description: 固定式測速照相設置地點 and 測速照相地點一覽表 are the same, 科技執法設置地點 isn't
_WHAT = tuple(re.compile(words) for words in ("區[間段]|平均", "科技", "非固定|移動|流動", "闖紅|紅燈", "測速|超速", "停車|違停",
                                               "行人|斑馬線", "匝道|交流道", "件數|數量|統計|舉發"))


def _newest(files: list[dict]) -> dict:
  """the first one with the highest announcement, or the newest of those that are of the same: 桃園市's 2024上半年 comes before its
  2024下半年. Not a newer one that's something else. One that doesn't say when it's of is the one that's kept up to date"""
  def text(file: dict) -> str:
    return str(file.get("resourceDescription", ""))

  def what(file: dict) -> list[bool]:
    return [words.search(text(file)) is not None for words in _WHAT]

  first = max(files, key=lambda file: _said_when(text(file))[3])  # max(): the first of the same
  if not any(_said_when(text(first))):
    return first
  return max([first, *(file for file in files if what(file) == what(first))], key=lambda file: _said_when(text(file)))


def address(session: requests.Session, source: Source, until: float = math.inf) -> str:
  """the file's address now, data.gov.tw's; the last known one if it can't tell"""
  if source.index:
    return indexed(session, source, until)
  if not source.dataset:
    return source.url
  try:
    reply = json.loads(_get(session, DATASET_API.format(source.dataset), DATASET_MAX_BYTES, until=until))
    files = [f for f in reply["result"]["distribution"]
             if str(f.get("resourceFormat", "")).upper() == "CSV" and re.search(source.match, str(f.get("resourceDescription", "")))]
    url = str(_newest(files)["resourceDownloadUrl"]).strip() if len(files) == 1 or (files and source.latest) else ""
  except (DownloadError, requests.exceptions.RequestException, ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
    cloudlog.warning(f"tw_limits: data.gov.tw's {source.dataset}: {type(e).__name__}, its last known address")
    return source.url
  if not allowed(url):
    cloudlog.warning(f"tw_limits: data.gov.tw's {source.dataset}: {len(files)} files, {url[:100]!r}, its last known address")
    return source.url
  return url


@functools.lru_cache(maxsize=1)
def copies_date(session: requests.Session) -> str:
  """the day the platform last took the files, "" if it doesn't say, or one that can't be: a list of a day to come would keep every
  newer one out. Asked once"""
  try:
    manifest = json.loads(get(session, LISTS_COPY_MANIFEST, DATASET_MAX_BYTES, tries=1, copy=True,
                              until=time.monotonic() + COPIES_DAY_S))
    date = datetime.date.fromisoformat(manifest["generated"][:10]).isoformat()
    if (problem := date_problem(date, datetime.date.today())) is not None:
      raise ValueError(problem)
    return date
  except (DownloadError, ValueError, KeyError, TypeError, RecursionError) as e:
    cloudlog.warning(f"tw_limits: the copies' day: {type(e).__name__}: {e}")
    return ""


def download_list(session: requests.Session, source: Source, until: float = math.inf) -> bytes:
  """one of enforcement.LISTS, once: there are many. From the platform if its own site doesn't give it: an enforcement.Copy"""
  until = min(until, time.monotonic() + LIST_TIMEOUT_S)
  url = address(session, source, until)
  try:
    if not url:
      raise DownloadError("no address")
    return get(session, url, source.max_mb * 1024 * 1024, tries=1, until=until)
  except DownloadError as e:
    if not source.copy or time.monotonic() >= until or not (date := copies_date(session)):
      raise
    cloudlog.warning(f"tw_limits: {source.title}: {e}, its copy")
    return Copy(get(session, LISTS_COPY + source.copy, source.max_mb * 1024 * 1024, tries=1, copy=True, until=until), date)


def download(session: requests.Session, source: Source, until: float = math.inf) -> bytes:
  """until: time.monotonic(), when the update has to have it all"""
  if source.group == ENFORCEMENT:
    return download_list(session, source, until)
  url = address(session, source, until)
  max_bytes = source.max_mb * 1024 * 1024
  page = source.page or bool(source.index)
  try:
    return get(session, url, max_bytes, page, until=until)
  except DownloadError as e:
    if url == source.url or e.offline or e.refused:
      raise
    return get(session, source.url, max_bytes, page, until=until)
