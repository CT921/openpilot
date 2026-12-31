"""TOP: the update of Taiwan's limits: what's downloaded and from where, what's kept when a file can't be had or isn't
whole, and mapd_manager running it"""
import datetime
import gzip
import json
import os
import socket
import ssl
import sys
import tempfile
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from unittest import mock

import requests
from urllib3 import HTTPResponse

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import tw_limits
from openpilot.top.mapd.tests.tw_limits_data import whole
from openpilot.top.mapd.tw_limits import build, check, enforcement, sources, update
from openpilot.top.mapd.tw_limits.sources import SOURCES, DownloadError, Source


TODAY = datetime.date.today().isoformat()


class Site(BaseHTTPRequestHandler):
  files: dict[str, tuple[int, bytes]] = {}
  asked: list[tuple[str, str]] = []

  def do_GET(self):
    Site.asked.append((self.path, self.headers["User-Agent"]))
    status, body = Site.files.get(self.path, (404, b"no"))
    if status == 302:
      self.send_response(302)
      self.send_header("Location", body.decode())
      self.end_headers()
      return
    self.send_response(status)
    self.send_header("Content-Length", str(len(body)))
    self.end_headers()
    self.wfile.write(body)

  def log_message(self, format, *args):  # noqa: A002 - its name there
    pass


def start_site(test) -> tuple[str, requests.Session]:
  server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
  threading.Thread(target=server.serve_forever, daemon=True).start()
  test.addCleanup(server.server_close)
  test.addCleanup(server.shutdown)
  Site.files, Site.asked = {}, []
  session = requests.Session()
  session.trust_env = False
  test.addCleanup(session.close)
  return f"http://127.0.0.1:{server.server_port}", session


class TestSources(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.root, self.session = start_site(self)
    self.allowed = sources.allowed
    for name, value in (("RETRY_WAIT_S", 0.), ("DATASET_API", self.root + "/dataset/{}"),
                        ("allowed", lambda url: url.startswith((self.root + "/", "https://new/", "https://old")))):
      patch = mock.patch.object(sources, name, value)
      patch.start()
      self.addCleanup(patch.stop)

  def _dataset(self, *files):
    Site.files["/dataset/7"] = (200, json.dumps({"success": True, "result": {"distribution": [
      {"resourceDownloadUrl": url, "resourceFormat": kind, "resourceDescription": title} for url, kind, title in files]}}).encode())

  def test_file(self):
    Site.files |= {"/a": (200, b"x" * 200_000), "/moved": (302, b"/a"), "/empty": (200, b""), "/error": (503, b"busy")}
    assert sources.get(self.session, self.root + "/a", 1 << 20) == b"x" * 200_000
    assert sources.get(self.session, self.root + "/moved", 1 << 20) == b"x" * 200_000  # 公路局's
    assert all("openpilot" in agent and "Mozilla" not in agent for _, agent in Site.asked)  # says what it is
    for path, limit, why in (("/none", 1 << 20, "404"), ("/error", 1 << 20, "503"), ("/empty", 1 << 20, "empty"), ("/a", 100_000, "more than")):
      Site.asked = []
      with self.assertRaisesRegex(DownloadError, why) as e:
        sources.get(self.session, self.root + path, limit)
      assert not e.exception.offline and len(Site.asked) == sources.TRIES, path

  def test_allowed(self):
    # data.gov.tw's answer and a site's redirect say where to go next: only to the government's sites, only by TLS
    for url in ("https://www.thb.gov.tw/Common/x?SN=488&format=4", "https://data.gov.tw/api", "https://opdadm.moi.gov.tw:443/a", "https://gov.tw/",
                "https://data.taipei/api/dataset/x/download", "https://tcgbusfs.blob.gov.taipei/x", "https://www.tgos.tw/x", "HTTPS://WWW.FREEWAY.GOV.TW/x"):
      assert self.allowed(url), url
    for url in ("http://www.thb.gov.tw/x", "https://192.168.1.1/x", "https://localhost/x", "https://127.0.0.1:8082/x", "https://thb.gov.tw.evil.com/x",
                "https://evilgov.tw/x", "https://data.gov.tw:8443/x", "https://data.gov.tw@evil.com/x", "https://user@data.gov.tw/x", "https://evil.taipei/x",
                "https://raw.githubusercontent.com/a/b/c",
                "file:///data/params/d/x", "ftp://data.gov.tw/x", "https://data.gov.tw:x/", "https://[::1]/x",
                "https:///x", "/x", ""):
      assert not self.allowed(url), url
    for source in SOURCES.values():
      assert self.allowed(source.url) if source.group != tw_limits.ENFORCEMENT else not source.url and source.dataset, source
    assert self.allowed(sources.DATASET_API.format(1).replace(self.root, "https://data.gov.tw"))

  def test_copies_only_from_where_they_are(self):
    # GitHub has whatever anybody puts there: not asked for an address that data.gov.tw or a site names, nor for any but the copy's own
    raw, site = "https://raw.githubusercontent.com/a/b/c", "https://www.thb.gov.tw/a"
    copy = sources.copy_url("https://github.com/tto1979/openpilot") or ""
    assert copy == "https://raw.githubusercontent.com/tto1979/openpilot/tw-limits/tw_limits.json.gz"
    session = mock.MagicMock()
    session.get_redirect_target.side_effect = lambda response: to.pop(0)
    with mock.patch.object(sources, "allowed", self.allowed):
      for first, then, is_copy, asked in ((raw, None, False, 0), (site, raw, False, 1), (copy, site, True, 1), (copy, raw, True, 1),
                                          (copy, copy.replace("tw_limits.json.gz", "README.md"), True, 1),  # another file of the same branch
                                          (copy, copy.replace("tto1979", "evil"), True, 1), (copy, copy.replace("/tw-limits/", "/main/"), True, 1)):
        to: list = [then, None]
        session.get.reset_mock()
        with self.assertRaisesRegex(DownloadError, "not asked"):
          sources.get(session, first, 100, tries=1, copy=is_copy)
        assert session.get.call_count == asked, (first, then)
      self._dataset((raw, "CSV", "清單"))
      with mock.patch.object(sources, "_get", return_value=Site.files["/dataset/7"][1]):
        assert sources.address(self.session, Source("cameras", "", "https://old", "7")) == "https://old"

  def test_a_trickle(self):
    # a site that never ends what it says, each time before a read's timeout: not waited for longer than there is
    for slow in ("headers", "body"):
      with socket.create_server(("127.0.0.1", 0)) as server:
        stop = threading.Event()

        def trickle(server=server, slow=slow, stop=stop):
          connection, _ = server.accept()
          with connection:
            connection.recv(4096)
            connection.sendall(b"HTTP/1.1 200 OK\r\n" + (b"Content-Length: 100000\r\n\r\n" if slow == "body" else b""))
            while not stop.wait(0.05):
              try:
                connection.sendall(b"x" if slow == "body" else b"X-More: 1\r\n")
              except OSError:
                return
        thread = threading.Thread(target=trickle, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.getsockname()[1]}/"
        started, before = time.monotonic(), set(threading.enumerate())
        with mock.patch.object(sources, "allowed", lambda _: True), self.assertRaisesRegex(DownloadError, "not whole in 0 s"):
          sources.get(requests.Session(), url, 1 << 20, tries=1, until=time.monotonic() + 0.4)
        assert time.monotonic() - started < 2., slow
        if slow == "body" and hasattr(HTTPResponse, "shutdown"):  # nor left reading: the site still sends. From urllib3 2.3 on, else it ends with the update
          for left in set(threading.enumerate()) - before:
            left.join(2.)
            assert not left.is_alive()
          assert thread.is_alive() or time.monotonic() - started < 3.
        stop.set()
        thread.join()

  def test_no_time_to_try_again(self):
    # the wait before the next try doesn't go over the end, nor hide what was wrong with the first
    session = mock.MagicMock()
    session.get.side_effect = requests.exceptions.ReadTimeout
    started = time.monotonic()
    for until, asked in ((started + 2.5, 1), (started + 60., 2)):
      session.get.reset_mock()
      with mock.patch.object(sources, "RETRY_WAIT_S", 3.), mock.patch.object(sources.time, "sleep") as sleep, \
           self.assertRaisesRegex(DownloadError, "ReadTimeout"):
        sources.get(session, "https://new/a", 100, until=until)
      assert session.get.call_count == asked and sleep.call_count == asked - 1

  def test_the_newest_file(self):
    # by when the descriptions say they're of, of those that are of the same
    source = Source("cameras", "", "", "7", latest=True)
    for titles, newest in ((("桃園市區間測速地點及舉發數量(2024上半年)", "桃園市區間測速地點及舉發數量(2024下半年)"), 1),
                           (("第1次公告", "第4次公告", "第3次公告"), 1),
                           (("114年第4次公告", "115年第1次公告"), 1), (("115年第2次公告", "115年第1次公告", "114年第4次公告"), 0),
                           (("2024年", "114年"), 1), (("設置地點", "設置地點 113年"), 0),
                           (("設置地點(自114.12.1更新)", "設置地點(自115.1.15更新)", "舉發件數(自115.12.1更新)"), 1),
                           (("", "科技執法(自115.12.1更新)"), 0), (("甲", "乙"), 0),
                           # in other words, and what isn't the same
                           (("固定式測速照相設置地點(113年)", "115年測速照相設備地點一覽表"), 1), (("測速照相(113年)", "非固定式測速照相(115年)"), 0),
                           (("固定式測速照相(113年)", "固定式超速照相設備(115年)"), 1),
                           (("流動式測速(113年)", "移動式測速(115年)", "固定式測速(115年)"), 1),
                           (("違停科技執法(113年)", "違規停車科技執法(115年)", "闖紅燈科技執法(115年)"), 1),
                           (("區間測速(113年)", "平均速率執法(超速)(115年)"), 1),
                           (("固定式測速(113年)", "區間測速(115年)"), 0), (("固定式測速(113年)", "平均速率超速執法(115年)"), 0),
                           (("測速照相(113年)", "闖紅燈照相(115年)", "測速照相件數(115年)", "測速照相(114年)"), 3)):
      self._dataset(*((f"https://new/{i}", "CSV", title) for i, title in enumerate(titles)))
      assert sources.address(self.session, source) == f"https://new/{newest}", titles
    # 臺東縣's three in one, 臺北市's two
    titles = "", "CSV-臺東縣警察局科技執法偵測設置地點一覽表 (自115.12.1更新)", "CSV-臺東縣警察局區間平均速率執法設備設置地點一覽表 (自115.12.1更新)"
    self._dataset(*((f"https://new/{i}", "CSV", title) for i, title in enumerate(titles)))
    names = "taitung", "taitung_tech", "taitung_sections"
    assert [sources.address(self.session, replace(SOURCES[f"enforcement.{name}"], dataset="7")) for name in names] == [f"https://new/{i}" for i in range(3)]
    self._dataset(*((f"https://new/{i}", "CSV", title) for i, title in enumerate(titles) if title))  # none of the cameras: not another's
    assert [sources.address(self.session, replace(SOURCES[f"enforcement.{name}"], dataset="7")) for name in names] == ["", "https://new/1", "https://new/2"]
    titles = "臺北市政府警察局區間測速設備取締件數統計表", "臺北市政府警察局固定式違規照相設備及區間測速裝置設置地點一覽表"
    self._dataset(*((f"https://new/{i}", "CSV", title) for i, title in enumerate(titles)))
    assert sources.address(self.session, replace(SOURCES["enforcement.taipei"], dataset="7")) == "https://new/1"

  def test_until(self):
    # the update's time: nothing is asked after it, nor tried again, and a file isn't waited for longer
    Site.files["/a"] = (200, b"x" * 200_000)
    now = time.monotonic()
    for source in (Source("cameras", "", self.root + "/a"), Source("cameras", "", self.root + "/a", "7"),
                   Source("mobile_ntpc", "", self.root + "/a", match="x", index=self.root + "/a"), Source("enforcement", "", "", "7", latest=True, copy="x")):
      with self.assertRaises(DownloadError) as e:
        sources.download(self.session, source, now)
      assert not Site.asked and not e.exception.offline and not sources.copies_date.cache_info().currsize, source
    assert sources.download(self.session, Source("cameras", "", self.root + "/a"), now + 60.) == b"x" * 200_000

    def busy(wait):
      def asked(*args):
        time.sleep(wait)
        raise DownloadError("HTTP 503")
      return asked
    for wait, tries in ((0.05, 1), (0., sources.TRIES)):
      with mock.patch.object(sources, "_get", side_effect=busy(wait)) as asked, self.assertRaisesRegex(DownloadError, "503"):
        sources.get(self.session, self.root + "/a", 1 << 20, until=time.monotonic() + 0.04)
      assert asked.call_count == tries, wait

  def test_redirects(self):
    def redirected(path, to):
      Site.files[path], Site.asked = (302, to.encode()), []
    Site.files["/a"] = (200, b"file")
    other, _ = start_site(self)  # as another machine of the network
    Site.files |= {"/a": (200, b"file"), "/secret": (200, b"secret")}
    redirected("/away", other + "/secret")
    with self.assertRaisesRegex(DownloadError, "not asked"):
      sources.get(self.session, self.root + "/away", 1 << 20)
    assert [path for path, _ in Site.asked] == ["/away"] * sources.TRIES
    redirected("/loop", "/loop")
    with self.assertRaisesRegex(DownloadError, "redirects"):
      sources._get(self.session, self.root + "/loop", 1 << 20)
    assert len(Site.asked) == sources.MAX_REDIRECTS + 1
    # to plain http: by https all the same
    session = mock.MagicMock()
    session.get_redirect_target.side_effect = ["http://www.thb.gov.tw/b", None]
    with mock.patch.object(sources, "allowed", self.allowed):
      sources._open(session, "https://www.thb.gov.tw/a", sources.allowed)
    assert [call.args[0] for call in session.get.call_args_list] == ["https://www.thb.gov.tw/a", "https://www.thb.gov.tw/b"]
    assert all(call.kwargs["allow_redirects"] is False for call in session.get.call_args_list)

  def test_refused(self):
    # a page asking for a browser (公路局's, 200) or a refusal: not asked again, nor at the other address
    source = Source("cameras", "", self.root + "/old", "7")
    Site.files["/old"] = (200, b"old")
    page = b'\xef\xbb\xbf\r\n<html>\n<head>\n<META NAME="robots" CONTENT="noindex,nofollow">\n<script src="/_Incapsula_Resource?x">'
    for reply, why in (((200, page), "a web page"), ((200, page[5:]), "a web page"), ((403, b"no"), "403"), ((429, b"no"), "429")):
      Site.files["/new"], Site.asked = reply, []
      with mock.patch.object(sources, "address", lambda session, source, until: self.root + "/new"), self.assertRaisesRegex(DownloadError, why) as e:
        sources.download(self.session, source)
      assert not e.exception.offline and [path for path, _ in Site.asked] == ["/new"], reply

  def test_too_slow(self):
    Site.files["/a"] = (200, b"x" * 200_000)
    with mock.patch.object(sources, "FILE_TIMEOUT_S", -1.), self.assertRaisesRegex(DownloadError, "not whole"):
      sources.get(self.session, self.root + "/a", 1 << 20)

  def test_offline(self):
    session = mock.MagicMock()
    for error, offline in ((requests.exceptions.ConnectionError(), True), (requests.exceptions.ConnectTimeout(), True),
                           (requests.exceptions.SSLError("certificate"), False), (requests.exceptions.ReadTimeout(), False)):
      session.get.side_effect = error
      with self.assertRaises(DownloadError) as e:
        sources.get(session, "https://old", 1)
      assert e.exception.offline == offline, error

  def test_address(self):
    # data.gov.tw's, when it has one file like it, https. The last known one otherwise
    source = Source("cameras", "", "https://old", "7", "50公里")
    self._dataset(("https://new/30", "CSV", "速限(30公里)"), ("https://new/50", "csv", "速限(50公里)"), ("https://new/50.json", "JSON", "速限(50公里)"))
    assert sources.address(self.session, source) == "https://new/50"
    self._dataset(("https://new/50\r\r\n", "CSV", "速限(50公里)"))  # 臺東縣's, that its site answers with an error
    assert sources.address(self.session, source) == "https://new/50"
    for files in ((), (("http://new/50", "CSV", "50公里"),), (("https://192.168.1.1/50", "CSV", "50公里"),),
                  (("https://a", "CSV", "50公里"), ("https://b", "CSV", "50公里"))):
      self._dataset(*files)
      with mock.patch.object(sources, "allowed", lambda url: url.startswith((self.root, "https://a", "https://b"))):
        assert sources.address(self.session, source) == "https://old", files
    for reply in ((500, b""), (200, b"<html>"), (200, b"{}"), (200, b'{"result": null}'), (200, b"[]"), (200, b"[" * 100_000)):
      Site.files["/dataset/7"] = reply
      assert sources.address(self.session, source) == "https://old", reply
    Site.asked = []
    assert sources.address(self.session, Source("freeway", "", "https://old")) == "https://old" and not Site.asked

  def test_weak_key(self):
    # 嘉義縣's site without DHE, all the others as they are. Its certificate is checked all the same
    with sources.new_session() as session:
      weak, other = session.get_adapter(sources.WEAK_DHE[0] + "001/a.csv"), session.get_adapter("https://data.gov.tw/")
      assert isinstance(weak, sources._NoDhe) and not isinstance(other, sources._NoDhe)
      assert all(self.allowed(site) for site in sources.WEAK_DHE)
      context = weak.poolmanager.connection_pool_kw["ssl_context"]
      ciphers = {cipher["name"] for cipher in context.get_ciphers()}
      assert {"AES256-GCM-SHA384", "ECDHE-RSA-AES256-GCM-SHA384"} <= ciphers and not any(name.startswith(("DHE", "ADH")) for name in ciphers), ciphers
      assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname

  def test_a_page(self):
    # 新北市's list is a page: the newest of them in the site's index, and it isn't taken for a refusal
    source = Source("mobile_ntpc", "", self.root + "/site/cp-1.html", match="移動式", index=self.root + "/site/lp-1.html")
    index = """<html><a href="cp-9.html">「固定式」1151221</a>移動式<li><a class=x href=' cp-3.html '><b>移動式</b>設置地點1151126</a> 115-11-26
               <a href="cp-2.html">移動式設置地點1141126</a>移動式<a name="top"></a></html>"""
    Site.files |= {"/site/lp-1.html": (200, index.encode()), "/site/cp-3.html": (200, b"<html>new"), "/site/cp-1.html": (200, b"<html>known")}
    assert sources.download(self.session, source) == b"<html>new"
    # the last known one: without the index, one that names none, or one somewhere else
    for reply in ((404, b""), (200, b"<html></html>"), (200, "<a href='https://elsewhere/'>移動式</a>".encode()), (200, b"\xff\xfe<a")):
      Site.files["/site/lp-1.html"] = reply
      assert sources.download(self.session, source) == b"<html>known", reply
    # the newest by its title, wherever it is, and the first of those that don't say
    for links, page in ((("1:移動式1141126", "3:移動式1151126", "4:移動式1150301"), b"<html>new"), (("3:移動式115年11月26日", "1:移動式"), b"<html>new"),
                        (("1:移動式", "3:移動式"), b"<html>known"), (("1:移動式", "3:移動式114.01.02"), b"<html>new")):
      Site.files["/site/lp-1.html"] = (200, "".join(f"<a href='cp-{link[0]}.html'>{link[2:]}</a>" for link in links).encode())
      assert sources.download(self.session, source) == page, links
    Site.files |= {"/site/lp-1.html": (200, index.encode()), "/site/cp-3.html": (404, b"")}
    assert sources.download(self.session, source) == b"<html>known"
    Site.files["/site/cp-3.html"] = (403, b"<html>")
    with self.assertRaises(DownloadError) as e:
      sources.download(self.session, source)
    assert e.exception.refused

  def test_a_page_of_its_own(self):
    # 新竹市's: always at this address, that sends to another. A page is what a file never is
    source = Source("mobile_hsinchu", "", self.root + "/site/camera", page=True)
    Site.files |= {"/site/camera": (302, self.root.encode() + b"/site/now"), "/site/now": (200, b"<!DOCTYPE html><html>")}
    assert sources.download(self.session, source) == b"<!DOCTYPE html><html>"
    with self.assertRaises(DownloadError) as e:
      sources.download(self.session, replace(source, page=False))
    assert e.exception.refused
    assert SOURCES["mobile_hsinchu"].page and not SOURCES["mobile_taichung"].page and self.allowed(SOURCES["mobile_hsinchu"].url)

  def test_old_address(self):
    # data.gov.tw's address that doesn't work: the last known one
    source = Source("cameras", "", self.root + "/old", "7")
    Site.files["/old"] = (200, b"old")
    with mock.patch.object(sources, "address", lambda session, source, until: self.root + "/new"):
      assert sources.download(self.session, source) == b"old"
      Site.files["/new"] = (200, b"new")
      assert sources.download(self.session, source) == b"new"
    with mock.patch.object(sources, "address", lambda session, source, until: source.url):
      Site.files["/old"], Site.asked = (404, b""), []
      with self.assertRaises(DownloadError):
        sources.download(self.session, source)
      assert len(Site.asked) == sources.TRIES

  def test_known(self):
    for key, source in SOURCES.items():
      lists = source.group == tw_limits.ENFORCEMENT  # data.gov.tw says where each is
      assert (source.url.startswith("https://") or lists) and source.group in tw_limits.GROUPS, key
      assert lists == key.startswith("enforcement.") and (not lists or key.removeprefix("enforcement.") in enforcement.LISTS), key
    assert {s.group for s in SOURCES.values()} == set(tw_limits.GROUPS) == {*update.READERS, tw_limits.ENFORCEMENT}
    # every list there is comes from somewhere: a file, or known_places()
    asked = {key.removeprefix("enforcement.") for key in SOURCES if key.startswith("enforcement.")}
    assert asked | set(enforcement.known_places()[1]) == set(enforcement.LISTS) and not asked & set(enforcement.known_places()[1])
    assert len({s.dataset + s.match for s in SOURCES.values() if s.dataset}) == len([s for s in SOURCES.values() if s.dataset])

  def test_a_list(self):
    # the newest announcement of the dataset; once; its copy when its site doesn't have it, and no other site's
    source = Source(tw_limits.ENFORCEMENT, "", "", "7", latest=True, copy="taitung.csv")
    self._dataset((self.root + "/2", "CSV", "第 2 次公告"), (self.root + "/10", "CSV", "第10次公告"), (self.root + "/9.json", "JSON", "第11次公告"))
    Site.files |= {"/2": (200, b"second"), "/10": (200, b"tenth"), "/o/r/main/taitung.csv": (200, b"copy")}
    manifest = (200, b'{"schema": 1, "generated": "2026-12-20T19:10:36Z", "files": []}')
    Site.files["/o/r/main/manifest.json"] = manifest
    self.addCleanup(sources.copies_date.cache_clear)
    with mock.patch.multiple(sources, LISTS_COPY=self.root + "/o/r/main/", LISTS_COPY_MANIFEST=self.root + "/o/r/main/manifest.json"):
      found = sources.download(self.session, source)
      assert found == b"tenth" and not isinstance(found, enforcement.Copy)
      # not a copy of a day nobody says
      for reply in ((404, b""), (200, b"[]"), (200, b"{}"), (200, b'{"generated": "soon"}'), (200, b'{"generated": 7}'),
                    (200, b'{"generated": "9999-12-31T00:00:00Z"}'), (200, b"[" * 100_000)):  # nor of one to come: no list after it would be newer
        Site.files |= {"/10": (404, b""), "/o/r/main/manifest.json": reply}
        sources.copies_date.cache_clear()
        with self.assertRaisesRegex(DownloadError, "404"):
          sources.download(self.session, source)
      Site.files["/o/r/main/manifest.json"] = manifest
      sources.copies_date.cache_clear()
      copy = sources.download(self.session, source)
      assert isinstance(copy, enforcement.Copy) and (copy, copy.date) == (b"copy", "2026-12-20")
      assert [path for path, _ in Site.asked].count("/o/r/main/manifest.json") == 8
      for reply in ((503, b"busy"), (404, b""), (403, b"no"), (200, b""), (200, b"<html>an error")):
        Site.files["/10"], Site.asked = reply, []
        assert sources.download(self.session, source) == b"copy", reply
        assert [path for path, _ in Site.asked] == ["/dataset/7", "/10", "/o/r/main/taitung.csv"], reply
      self._dataset((self.root + "/2", "CSV", "地點"), (self.root + "/10", "CSV", "地點"))  # none says which: the first
      assert sources.download(self.session, source) == b"second"
      with self.assertRaisesRegex(DownloadError, "403"):
        Site.files["/2"] = (403, b"no")
        sources.download(self.session, Source(tw_limits.ENFORCEMENT, "", "", "7", latest=True))
      for reply in ((500, b""), (200, b"{}")):  # data.gov.tw doesn't say where it is
        Site.files["/dataset/7"] = reply
        assert sources.download(self.session, source) == b"copy", reply
        with self.assertRaisesRegex(DownloadError, "no address"):
          sources.download(self.session, Source(tw_limits.ENFORCEMENT, "", "", "7", latest=True))


class TestUpdated(OpenpilotTestCase):
  def _updated(self, fetch=lambda key: b"", current=None, readers=None, lists=lambda files, current, today, until: ({"count": 100, "date": today}, {})):
    readers = {g: (lambda *files, g=g: {"count": 100, "files": len(files), "name": g}) for g in tw_limits.GROUPS} | (readers or {})
    steps = []
    with mock.patch.object(update, "READERS", readers), mock.patch.object(enforcement, "lists", lists):
      return *update.updated(fetch, current, "2026-12-23", lambda done, total: steps.append((done, total)), 77.), steps

  def test_all(self):
    data, failed, offline, steps = self._updated()
    assert not failed and not offline and data["version"] == tw_limits.VERSION and data["built"] == "2026-12-23"
    assert {g: data[g]["files"] for g in update.READERS} == {"provincial": 2, "freeway": 2, "cameras": 1, "taipei": 1, "mobile_ntpc": 2, "mobile_taichung": 2,
                                                                "mobile_hsinchu": 2}
    assert all(data[g]["date"] == "2026-12-23" for g in tw_limits.GROUPS)
    assert steps == [(n, len(SOURCES)) for n in range(len(SOURCES))]

  def test_one_that_fails(self):
    # its last data is kept, the others are new
    def fetch(key):
      if key == "freeway_posts":
        raise DownloadError("HTTP 403")
      return b""

    def bad(*files):
      raise build.BuildError("columns")

    def crash(*files):
      raise IndexError

    current = {g: {"count": 100, "date": "2026-11-01"} for g in tw_limits.GROUPS}
    data, failed, offline, steps = self._updated(fetch, current, {"cameras": bad, "taipei": crash})
    assert set(failed) == {"freeway", "cameras", "taipei"} and not offline
    assert data["provincial"]["date"] == data["built"] == "2026-12-23"
    assert all(data[g] == current[g] for g in failed)
    assert steps[-1] == (len(SOURCES) - 1, len(SOURCES)) and steps == sorted(steps)
    data, failed, *_ = self._updated(fetch)  # none kept: there wasn't any
    assert data["freeway"] == {"count": 0}

  def test_not_whole(self):
    current = {g: {"count": 100, "date": "2026-11-01"} for g in tw_limits.GROUPS} | {"cameras": {"count": 143}}
    data, failed, *_ = self._updated(current=current)
    assert set(failed) == {"cameras"} and data["cameras"] == {"count": 143}
    assert not self._updated(current=current | {"cameras": {"count": 142}})[1]
    # 國道's cameras aren't in the count
    def cameras(freeway: int, others: int = 0) -> dict:
      return {"count": 100, "more": [[24900000, 121200000, 100, 0, "國1", 0, 0, ""]] * freeway + [[24900000, 121200000, 50, 0, "", 0, 0, ""]] * others}
    for now, enough in ((cameras(0, 200), False), (cameras(69, 200), False), (cameras(70), True), (cameras(120), True)):
      data, failed, *_ = self._updated(current=current | {"cameras": cameras(100)}, readers={"cameras": lambda *files, now=now: now})
      assert set(failed) == (set() if enough else {"cameras"}), len(now["more"])
      assert data["cameras"].get("more") == (now if enough else cameras(100))["more"]

  def test_not_rows(self):
    # what was made of a file that the car couldn't use: the last ones are kept
    current = {g: {"count": 100, "date": "2026-11-01"} for g in tw_limits.GROUPS}
    for row, bad in (([24900000, 121200000, 50, 0, "", 0, 0, ""], False), ([24900000, 121200000, 52, 0, "", 0, 0, ""], True), ([1], True)):
      made = {"count": 100, "list": [row] * 100}
      data, failed, *_ = self._updated(current=current, readers={"cameras": lambda *files, made=made: made})
      assert set(failed) == ({"cameras"} if bad else set()) and data["cameras"]["date"] == ("2026-11-01" if bad else "2026-12-23"), row

  def test_mobile_on_the_roads(self):
    # by 省道's lines: the new ones, or the ones there are if they didn't come
    asked = []
    new_line, old_line = ({"line": [[[0, 24900000, 121200000], [m, 24909000, 121200000]]], "up": [], "down": []} for m in (1000, 1001))

    def mobile(page, lines):
      asked.append((page, lines))
      return {"count": 100}

    def provincial(*files):
      return {"count": 100, "routes": {"台9": new_line}}

    def fetch(key):
      if key == "signs" and not new:
        raise DownloadError("a web page", refused=True)
      return key.encode()

    current = {g: {"count": 100, "date": "2026-11-01"} for g in tw_limits.GROUPS} | {"provincial": {"count": 100, "routes": {"台9": old_line}}}
    for new, lines in ((True, {"台9": new_line}), (False, {"台9": old_line})):
      asked.clear()
      _, failed, *_ = self._updated(fetch, current, {"provincial": provincial, "mobile_ntpc": mobile, "mobile_taichung": mobile})
      assert asked == [(b"mobile_ntpc", lines), (b"mobile_taichung", lines)] and set(failed) == (set() if new else {"provincial"})
    asked.clear()
    self._updated(fetch, None, {"mobile_ntpc": mobile, "mobile_taichung": mobile})
    assert [lines for _, lines in asked] == [{}, {}]

  def test_lists(self):
    # one that fails is no reason to stop the others: its last data is kept. None at all is
    lists = [key for key in SOURCES if key.startswith("enforcement.")]
    asked: list = []

    def fetch(key):
      if key in failing:
        raise DownloadError("HTTP 404") if failing.index(key) % 2 else RecursionError("whatever else is wrong with it")
      return key.encode()

    def read(files, current, today, until):
      assert until == 77.
      asked.append((files, current))
      return {"count": 100, "date": today}, {key: build.BuildError("columns") for key in unread if key in files}

    current = {g: {"count": 100, "date": "2026-11-01"} for g in tw_limits.GROUPS}
    names = [key.removeprefix("enforcement.") for key in lists]
    for failing, unread, fails in ((lists[:1], [], False), (lists[1:], [], False), ([], names[1:], False), (lists, [], True), ([], names, True),
                                   (lists[:3], names[3:], True)):
      asked.clear()
      data, failed, offline, steps = self._updated(fetch, current, lists=read)
      assert set(failed) == ({"enforcement"} if fails else set()) and not offline, (failing, unread)
      assert data["enforcement"] == (current["enforcement"] if fails else {"count": 100, "date": "2026-12-23"})
      assert steps == [(n, len(SOURCES)) for n in range(len(SOURCES))]
      if len(failing) < len(lists):
        assert asked == [({name: key.encode() for name, key in zip(names, lists, strict=True) if key not in failing}, current["enforcement"])]
    # not for longer than there's time for, with what has come till then
    failing, unread, now = [], [], [0.]

    def slow(key):
      now[0] += 70. if key.startswith("enforcement.") else 0.
      return key.encode()
    asked.clear()
    with mock.patch.object(update.time, "monotonic", lambda: now[0]):
      assert not self._updated(slow, current, lists=read)[1] and list(asked[0][0]) == names[:6]

  def test_nothing(self):
    def fetch(offline):
      def fail(key):
        raise DownloadError("", offline=offline)
      return fail
    for offline in (True, False):
      data, failed, no_connection, _ = self._updated(fetch(offline))
      assert data is None and set(failed) == set(tw_limits.GROUPS) and no_connection == offline

    # all the counties' lists offline after a site that answered: there is a connection
    def one(*keys, offline):
      """these otherwise than offline (True) or not (False)"""
      def fail(key):
        if key in keys and offline is None:
          return b""
        raise DownloadError("", offline=(key not in keys))
      return fail
    # a site that answered, first or last, or a file that came: there is a connection
    for keys, how in ((("signs",), False), (("taipei",), False), (("signs", "freeway_limits"), None)):
      assert self._updated(one(*keys, offline=how))[2] is False, keys


class FakeParams(dict):
  def put(self, key, value, block=False):
    self[key] = value

  def put_bool(self, key, value, block=False):
    self[key] = value

  def get_bool(self, key):
    return bool(self.get(key))

  def remove(self, key):
    self.pop(key, None)


class TestMain(OpenpilotTestCase):
  def _main(self, result, clock=True, write=None, copy=None):
    params = FakeParams()
    with tempfile.TemporaryDirectory() as folder:
      path = os.path.join(folder, "osm", "tw_limits.json.gz")
      with mock.patch("openpilot.common.params.Params", lambda: params), mock.patch.object(update, "updated", lambda *args: result), \
           mock.patch.object(update, "installed_path", lambda: path), mock.patch.object(update, "newest_data", dict), \
           mock.patch.object(update, "system_time_valid", lambda: clock), mock.patch.object(update, "write_data", write or tw_limits.write_data), \
           mock.patch.object(update, "copied", mock.MagicMock(side_effect=copy if copy is AssertionError else None, return_value=copy)):
        update.main()
      return params[update.STATUS_PARAM], tw_limits.read_data(path)

  def test_done_before_it_is_stopped(self):
    # the runner stops it at TIMEOUT_S, and what had come by then was lost: the files are to be there well before
    until: list = []

    def updated(fetch, *args):
      fetch("signs")
      until.append(args[-1])
      return None, {"provincial": DownloadError("")}, False
    with mock.patch.object(update, "updated", updated), mock.patch.object(update, "newest_data", dict), \
         mock.patch.object(update, "download", lambda session, source, t: until.append(t)), \
         mock.patch.object(update, "copied", lambda session, remote, current, t: until.append(t)), \
         mock.patch.object(update, "system_time_valid", lambda: True), mock.patch("openpilot.common.params.Params", FakeParams), \
         mock.patch.object(update.time, "monotonic", lambda: 1000.):
      update.main()
    assert until == [1000. + update.DOWNLOAD_S, 1060. + update.DOWNLOAD_S, 1060. + update.DOWNLOAD_S] and update.READ_S == 60.
    stall = sources.CONNECT_TIMEOUT_S + sources.READ_TIMEOUT_S  # of the last one asked, more than its time
    assert update.LISTS_TIME_S < update.DOWNLOAD_S and update.DOWNLOAD_S + 60. + stall < update.TIMEOUT_S - 60.

  def test_how_many_lists(self):
    def lists(**dates):
      return {"enforcement": {"lists": {name: {"list": [], "date": date} for name, date in dates.items()}}}
    before = lists(keelung="2026-11-01", yilan="2026-11-01", taipei="2026-12-23", sections="2026-11-01")
    now = lists(keelung="2026-12-20", yilan="2026-11-01", taipei="2026-12-23", sections="2026-12-23", ntpc="2026-12-23")
    assert update.lists_updated(now, "2026-12-23", before)[0] == 3  # keelung's from a copy, taipei's again the same day, ntpc's is new
    assert update.lists_updated(now, "2026-12-23")[0] == update.lists_updated(now, "2026-12-23", None)[0] == 2

  def test_goes_on_from_what_can_be_used(self):
    had = {g: {"count": 5, "date": "2026-12-20"} for g in tw_limits.GROUPS} | {"version": 1, "built": "", "provincial": whole("2099-01-01")}
    asked = []
    with mock.patch.object(update, "newest_data", lambda: had), mock.patch.object(update, "updated", lambda *args: asked.append(args[1]) or (None, {}, True)), \
         mock.patch.object(update, "system_time_valid", lambda: True), mock.patch("openpilot.common.params.Params", FakeParams):
      update.main()
    assert asked == [update.usable(had, datetime.date.today())] and "date" not in asked[0]["provincial"]

  def test_status(self):
    data: dict = {g: {"count": 1} for g in tw_limits.GROUPS} | {"version": tw_limits.VERSION, "built": "2026-12-23"}
    asked = sum(source.group == "enforcement" for source in SOURCES.values())
    lists = {"lists": [0, asked]}
    assert self._main((data, {}, False)) == ({"state": "done", "failed": [], "refused": [], "kept": {}} | lists, data)
    some = {"lists": {name: {"list": [], "date": day} for name, day in (("keelung", TODAY), ("yilan", "2026-11-20"), ("sections", TODAY))}, "count": 3}
    assert self._main((data | {"enforcement": some}, {}, False))[0]["lists"] == [1, asked]  # sections isn't one that's asked for
    data["provincial"]["date"] = "2026-11-20"
    for group in ("freeway", "cameras"):
      data[group]["date"] = TODAY
    failed = {"taipei": DownloadError("HTTP 500"), "provincial": DownloadError("a web page", refused=True), "cameras": build.BuildError("columns")}
    status = self._main((data, failed, False))[0]
    assert status == {"state": "done", "failed": ["cameras", "provincial", "taipei"], "refused": ["provincial"], "kept": {"provincial": "2026-11-20"}} | lists
    # 省道's copy instead: not failed, its day told unless it's today's
    for date, kept in (("2026-12-05", {"provincial": "2026-12-05"}), ("2026-11-01", {"provincial": "2026-11-20"}), (TODAY, {})):
      copy = {"count": 5, "date": date}
      status, written = self._main((data, dict(failed), False), copy=copy)
      assert status == {"state": "done", "failed": ["cameras", "taipei"], "refused": [], "kept": kept} | lists
      assert written["provincial"] == (copy if date > "2026-11-20" else data["provincial"])
    # nothing else was new
    status, written = self._main((None, dict(failed), False), copy={"count": 5, "date": "2026-12-05"})
    assert status["state"] == "done" and written["provincial"]["count"] == 5
    status, written = self._main((None, dict(failed), False), copy={"count": 5, "date": ""})  # nor the copy
    assert status == {"state": "failed", "reason": "sources", "failed": sorted(failed)} and written is None
    # no copy asked for: 省道 is new, or there's no connection
    self._main((data, {"taipei": DownloadError("")}, False), copy=AssertionError)
    self._main((None, dict.fromkeys(tw_limits.GROUPS, ""), True), copy=AssertionError)
    assert self._main((None, dict.fromkeys(tw_limits.GROUPS, ""), True))[0]["reason"] == "offline"
    assert self._main((None, dict.fromkeys(tw_limits.GROUPS, ""), False))[0]["reason"] == "sources"
    assert self._main((data, {}, False), clock=False) == ({"state": "failed", "reason": "time"}, None)
    assert self._main((data, {}, False), write=mock.MagicMock(side_effect=OSError)) == ({"state": "failed", "reason": "storage"}, None)


class TestUsable(OpenpilotTestCase):
  """data from before copies were checked: it goes with the next update"""
  TODAY = datetime.date(2026, 12, 23)

  def _data(self, provincial, **groups):
    return {g: {"count": 5, "date": "2026-12-20"} for g in tw_limits.GROUPS} | {"version": 1, "built": "", "provincial": provincial} | groups

  def test_good(self):
    data = self._data(whole())
    assert update.usable(data, self.TODAY) == data and update.usable(None, self.TODAY) is None
    shipped = tw_limits.read_data(tw_limits.SHIPPED_PATH)
    assert update.usable(shipped, datetime.date.today()) == shipped

  def test_date_from_the_future(self):
    data = update.usable(self._data(whole("2099-01-01"), cameras={"count": 5, "date": "20261205"}), self.TODAY)
    assert data is not None and "date" not in data["provincial"] and data["provincial"]["routes"] and data["cameras"] == {"count": 5}
    copy = whole("2026-12-22")
    assert (update.with_copy(None, data, copy) or {})["provincial"] == copy  # it kept every newer one out

  def test_no_roads(self):
    for count in (11524, 0, None, "0"):
      data = update.usable(self._data({"count": count, "date": "2026-12-22", "routes": {}}), self.TODAY)
      assert data is not None and data["provincial"] == {"count": 0}, count

  def test_count_that_isnt(self):
    # one that says it has more than it does: every whole update after it was "not whole"
    said = whole() | {"count": 10 ** 6}
    readers: dict[str, Any] = {g: (lambda *files, g=g: whole() if g == "provincial" else {"count": 5}) for g in tw_limits.GROUPS}
    with mock.patch.object(update, "READERS", readers), mock.patch.object(enforcement, "lists", lambda *args: ({"count": 5}, {})):
      new, failed, _ = update.updated(lambda key: b"", self._data(said), "2026-12-23", lambda done, total: None)
      assert not failed and new is not None and new["provincial"]["count"] == 9000
      readers["provincial"] = lambda *files: {"count": 9000, "routes": dict(list(whole()["routes"].items())[:40])}
      assert set(update.updated(lambda key: b"", self._data(said), "2026-12-23", lambda done, total: None)[1]) == {"provincial"}


class TestCopy(OpenpilotTestCase):
  """省道 from the tw-limits branch, when 公路局 doesn't give it"""
  def setUp(self):
    super().setUp()
    self.root, self.session = start_site(self)
    for target, name, value in ((update, "copy_url", lambda remote: remote and self.root + "/o/r/tw-limits/copy"),
                                (sources, "allowed", lambda url: url.startswith(self.root))):
      patch = mock.patch.object(target, name, value)
      patch.start()
      self.addCleanup(patch.stop)

  def _copy(self, group, version=tw_limits.VERSION):
    raw = json.dumps({g: {"count": 0} for g in tw_limits.GROUPS} | {"version": version, "built": "", "provincial": group}).encode()
    Site.files["/o/r/tw-limits/copy"] = (200, gzip.compress(raw))

  def test_url(self):
    for remote in ("https://github.com/me/openpilot.git", "https://github.com/me/openpilot", "git@github.com:me/openpilot.git"):
      assert sources.copy_url(remote) == "https://raw.githubusercontent.com/me/openpilot/tw-limits/tw_limits.json.gz"
    assert sources.copy_url(None) is sources.copy_url("") is sources.copy_url("https://gitlab.com/me/openpilot") is None

  def test_copied(self):
    good = whole()
    current = {"provincial": whole("2026-11-20")}
    self._copy(good)
    assert update.copied(self.session, "x", current) == update.copied(self.session, "x", None) == good
    Site.asked = []
    assert update.copied(self.session, None, current) is None and not Site.asked  # not installed from GitHub
    for bad in (whole("2099-01-01"), whole("20261205"), good | {"date": None}, good | {"routes": {}}, good | {"routes": []}, good | {"count": "80"},
                whole(台9={"line": [], "up": [], "down": []}), {"count": 0}, {}):  # test_tw_limits_check.py has them all
      self._copy(bad)
      assert update.copied(self.session, "x", current) is None and update.copied(self.session, "x", None) is None, str(bad)[:60]
    # much less than what's there, by what's really in both
    longer = whole("2026-11-20", count=99)
    for n in range(1, 40):
      longer["routes"][f"台{n}乙"] = longer["routes"]["台9"]
    self._copy(good)
    assert update.copied(self.session, "x", {"provincial": longer}) is None
    assert update.copied(self.session, "x", {"provincial": {"count": 10 ** 6, "date": "2026-11-20"}}) == good
    self._copy(good, version=tw_limits.VERSION + 1)
    assert update.copied(self.session, "x", current) is None
    for reply in ((404, b"Not Found"), (200, b"<html>"), (200, b"x" * 100), (200, gzip.compress(b"[]")), (200, b"x" * (sources.COPY_MAX_BYTES + 1))):
      Site.files["/o/r/tw-limits/copy"] = reply
      with mock.patch.object(sources, "RETRY_WAIT_S", 0.):
        assert update.copied(self.session, "x", current) is None, reply[0]
    # moved, whatever is there
    self._copy(good)
    Site.files["/o/r/tw-limits/new"] = Site.files["/o/r/tw-limits/copy"]
    Site.files["/o/r/tw-limits/copy"] = (302, b"/o/r/tw-limits/new")
    with mock.patch.object(sources, "RETRY_WAIT_S", 0.):
      assert update.copied(self.session, "x", current) is None
    # more than the car could use: it would be kept, and the shipped one used for good
    self._copy(good)
    with mock.patch.object(check, "MAX_ROAD_LIMITS", check.limit_count(good) - 1):
      assert update.copied(self.session, "x", current) is None

  def test_with_copy(self):
    def day(provincial, built="2026-12-20"):
      return {g: {"count": 1, "date": built} for g in tw_limits.GROUPS} | {"version": 1, "built": built, "provincial": {"count": 1, "date": provincial}}
    copy = {"count": 2, "date": "2026-12-05"}
    new, old = day("2026-11-20", "2026-12-23"), day("2026-11-20", "2026-12-01")
    assert update.with_copy(new, old, copy) == new | {"provincial": copy}
    assert update.with_copy(None, old, copy) == old | {"provincial": copy, "built": "2026-12-05"}
    alone = update.with_copy(None, None, copy)
    assert alone == {g: {"count": 0} for g in tw_limits.GROUPS} | {"version": tw_limits.VERSION, "built": "2026-12-05", "provincial": copy}
    for date in ("2026-12-05", "2026-12-20"):  # no newer one: what's there stays
      data = day(date)
      assert update.with_copy(data, old, copy) is data and update.with_copy(None, data, copy) is None


class TestRunner(OpenpilotTestCase):
  def _run(self, runner, code):
    """runner starts python with this code instead of the update"""
    popen = update.subprocess.Popen
    with mock.patch.object(update.subprocess, "Popen", lambda args, **kwargs: popen([args[0], "-c", code], **kwargs)):
      runner.update(0., "")

  def _wait(self, runner):
    process = runner.process
    assert process is not None
    process.wait(20)

  def test_asked(self):
    params = FakeParams()
    runner = update.UpdateRunner(cast(Any, params))
    runner.update(0., "2026-12-01")
    assert runner.process is None and params == {"TwLimitsDate": "2026-12-01"}
    with mock.patch.object(params, "put") as put:  # once
      runner.update(1., "2026-12-01")
    put.assert_not_called()
    params["TwLimitsUpdate"] = True
    self._run(runner, "")
    assert not params["TwLimitsUpdate"] and params["TwLimitsStatus"]["state"] == "running" and params["TwLimitsStatus"]["total"] == len(SOURCES)
    self._wait(runner)
    params["TwLimitsStatus"] = {"state": "done"}  # the update's
    runner.update(5., "2026-12-23")
    assert runner.process is None and params["TwLimitsStatus"] == {"state": "done"} and params["TwLimitsDate"] == "2026-12-23"

  def test_one_at_a_time(self):
    params = FakeParams(TwLimitsUpdate=True)
    runner = update.UpdateRunner(cast(Any, params))
    self._run(runner, "import time; time.sleep(60)")
    first = runner.process
    assert first is not None
    params["TwLimitsUpdate"] = True
    runner.update(10., "")
    assert runner.process is first and params["TwLimitsUpdate"]
    params["TwLimitsUpdate"] = False
    # stuck: stopped without waiting for its end (the cameras' warnings come from the same loop), and the settings say so then
    with mock.patch.object(first, "wait", side_effect=AssertionError("waited")):
      runner.update(update.TIMEOUT_S + 1., "")
    self._wait(runner)
    runner.update(update.TIMEOUT_S + 2., "")
    assert runner.process is None and first.returncode not in (None, 0) and params["TwLimitsStatus"]["state"] == "failed"

  def test_crashed(self):
    params = FakeParams(TwLimitsUpdate=True)
    runner = update.UpdateRunner(cast(Any, params))
    self._run(runner, "raise SystemExit(3)")
    self._wait(runner)
    runner.update(5., "")
    assert params["TwLimitsStatus"] == {"state": "failed", "reason": "sources"}

  def test_left_running(self):
    for state, kept in (("running", False), ("done", True)):
      params = FakeParams(TwLimitsStatus={"state": state})
      update.UpdateRunner(cast(Any, params))
      assert ("TwLimitsStatus" in params) == kept

  def test_priority(self):
    if sys.platform != "linux":
      self.skipTest("Linux's schedulers")
    process = update.subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
      update.lower_priority(process.pid)
      assert os.getpriority(os.PRIO_PROCESS, process.pid) == 19 and os.sched_getscheduler(process.pid) == os.SCHED_OTHER
    finally:
      process.kill()
      process.wait()

  def test_the_module(self):
    # what the runner starts is there, and is the update: without a clock that's set it says so and ends
    code = "import runpy, sys, openpilot.common.time_helpers as t; t.system_time_valid = lambda: False; " + \
           "runpy.run_module('openpilot.top.mapd.tw_limits.update', run_name='__main__')"
    done = update.subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert (self._params().get("TwLimitsStatus") or {}).get("reason") == "time"

  def _params(self):
    from openpilot.common.params import Params
    deadline = time.monotonic() + 5.
    while Params().get("TwLimitsStatus") is None and time.monotonic() < deadline:
      time.sleep(0.05)
    return Params()
