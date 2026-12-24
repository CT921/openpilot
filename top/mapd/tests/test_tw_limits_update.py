"""TOP: the update of Taiwan's limits: what's downloaded and from where, what's kept when a file can't be had or isn't
whole, and mapd_manager running it"""
import datetime
import gzip
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from unittest import mock

import requests

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import tw_limits
from openpilot.top.mapd.tests.tw_limits_data import whole
from openpilot.top.mapd.tw_limits import build, sources, update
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
                "https://data.taipei/api/dataset/x/download", "https://tcgbusfs.blob.gov.taipei/x", "https://raw.githubusercontent.com/a/b/c", "HTTPS://WWW.FREEWAY.GOV.TW/x"):
      assert self.allowed(url), url
    for url in ("http://www.thb.gov.tw/x", "https://192.168.1.1/x", "https://localhost/x", "https://127.0.0.1:8082/x", "https://thb.gov.tw.evil.com/x",
                "https://evilgov.tw/x", "https://data.gov.tw:8443/x", "https://data.gov.tw@evil.com/x", "https://user@data.gov.tw/x", "https://evil.taipei/x",
                "file:///data/params/d/x", "ftp://data.gov.tw/x", "https://data.gov.tw:x/", "https://[::1]/x", "https:///x", "/x", ""):
      assert not self.allowed(url), url
    for source in SOURCES.values():
      assert self.allowed(source.url), source.url
    assert self.allowed(sources.DATASET_API.format(1).replace(self.root, "https://data.gov.tw")) and self.allowed(str(sources.copy_url("https://github.com/a/b")))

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
      sources._open(session, "https://www.thb.gov.tw/a")
    assert [call.args[0] for call in session.get.call_args_list] == ["https://www.thb.gov.tw/a", "https://www.thb.gov.tw/b"]
    assert all(call.kwargs["allow_redirects"] is False for call in session.get.call_args_list)

  def test_refused(self):
    # a page asking for a browser (公路局's, 200) or a refusal: not asked again, nor at the other address
    source = Source("cameras", "", self.root + "/old", "7")
    Site.files["/old"] = (200, b"old")
    page = b'\xef\xbb\xbf\r\n<html>\n<head>\n<META NAME="robots" CONTENT="noindex,nofollow">\n<script src="/_Incapsula_Resource?x">'
    for reply, why in (((200, page), "a web page"), ((200, page[5:]), "a web page"), ((403, b"no"), "403"), ((429, b"no"), "429")):
      Site.files["/new"], Site.asked = reply, []
      with mock.patch.object(sources, "address", lambda session, source: self.root + "/new"), self.assertRaisesRegex(DownloadError, why) as e:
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
    for files in ((), (("http://new/50", "CSV", "50公里"),), (("https://192.168.1.1/50", "CSV", "50公里"),),
                  (("https://a", "CSV", "50公里"), ("https://b", "CSV", "50公里"))):
      self._dataset(*files)
      with mock.patch.object(sources, "allowed", lambda url: url.startswith((self.root, "https://a", "https://b"))):
        assert sources.address(self.session, source) == "https://old", files
    for reply in ((500, b""), (200, b"<html>"), (200, b"{}"), (200, b'{"result": null}'), (200, b"[]")):
      Site.files["/dataset/7"] = reply
      assert sources.address(self.session, source) == "https://old", reply
    Site.asked = []
    assert sources.address(self.session, Source("freeway", "", "https://old")) == "https://old" and not Site.asked

  def test_old_address(self):
    # data.gov.tw's address that doesn't work: the last known one
    source = Source("cameras", "", self.root + "/old", "7")
    Site.files["/old"] = (200, b"old")
    with mock.patch.object(sources, "address", lambda session, source: self.root + "/new"):
      assert sources.download(self.session, source) == b"old"
      Site.files["/new"] = (200, b"new")
      assert sources.download(self.session, source) == b"new"
    with mock.patch.object(sources, "address", lambda session, source: source.url):
      Site.files["/old"], Site.asked = (404, b""), []
      with self.assertRaises(DownloadError):
        sources.download(self.session, source)
      assert len(Site.asked) == sources.TRIES

  def test_known(self):
    for key, source in SOURCES.items():
      assert source.url.startswith("https://") and source.group in tw_limits.GROUPS, key
    assert {s.group for s in SOURCES.values()} == set(tw_limits.GROUPS) == set(update.READERS)


class TestUpdated(OpenpilotTestCase):
  def _updated(self, fetch=lambda key: b"", current=None, readers=None):
    readers = {g: (lambda *files, g=g: {"count": 100, "files": len(files), "name": g}) for g in tw_limits.GROUPS} | (readers or {})
    steps = []
    with mock.patch.object(update, "READERS", readers):
      return *update.updated(fetch, current, "2026-12-23", lambda done, total: steps.append((done, total))), steps

  def test_all(self):
    data, failed, offline, steps = self._updated()
    assert not failed and not offline and data["version"] == tw_limits.VERSION and data["built"] == "2026-12-23"
    assert {g: data[g]["files"] for g in tw_limits.GROUPS} == {"provincial": 2, "freeway": 2, "cameras": 1, "taipei": 1}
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
    assert steps[-1] == (5, 6) and steps == sorted(steps)
    data, failed, *_ = self._updated(fetch)  # none kept: there wasn't any
    assert data["freeway"] == {"count": 0}

  def test_not_whole(self):
    current = {g: {"count": 100, "date": "2026-11-01"} for g in tw_limits.GROUPS} | {"cameras": {"count": 143}}
    data, failed, *_ = self._updated(current=current)
    assert set(failed) == {"cameras"} and data["cameras"] == {"count": 143}
    assert not self._updated(current=current | {"cameras": {"count": 142}})[1]

  def test_nothing(self):
    def fetch(offline):
      def fail(key):
        raise DownloadError("", offline=offline)
      return fail
    for offline in (True, False):
      data, failed, no_connection, _ = self._updated(fetch(offline))
      assert data is None and len(failed) == 4 and no_connection == offline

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

  def test_goes_on_from_what_can_be_used(self):
    had = {g: {"count": 5, "date": "2026-12-20"} for g in tw_limits.GROUPS} | {"version": 1, "built": "", "provincial": whole("2099-01-01")}
    asked = []
    with mock.patch.object(update, "newest_data", lambda: had), mock.patch.object(update, "updated", lambda *args: asked.append(args[1]) or (None, {}, True)), \
         mock.patch.object(update, "system_time_valid", lambda: True), mock.patch("openpilot.common.params.Params", FakeParams):
      update.main()
    assert asked == [update.usable(had, datetime.date.today())] and "date" not in asked[0]["provincial"]

  def test_status(self):
    data: dict = {g: {"count": 1} for g in tw_limits.GROUPS} | {"version": tw_limits.VERSION, "built": "2026-12-23"}
    assert self._main((data, {}, False)) == ({"state": "done", "failed": [], "refused": [], "kept": {}}, data)
    data["provincial"]["date"] = "2026-11-20"
    for group in ("freeway", "cameras"):
      data[group]["date"] = TODAY
    failed = {"taipei": DownloadError("HTTP 500"), "provincial": DownloadError("a web page", refused=True), "cameras": build.BuildError("columns")}
    status = self._main((data, failed, False))[0]
    assert status == {"state": "done", "failed": ["cameras", "provincial", "taipei"], "refused": ["provincial"], "kept": {"provincial": "2026-11-20"}}
    # 省道's copy instead: not failed, its day told unless it's today's
    for date, kept in (("2026-12-05", {"provincial": "2026-12-05"}), ("2026-11-01", {"provincial": "2026-11-20"}), (TODAY, {})):
      copy = {"count": 5, "date": date}
      status, written = self._main((data, dict(failed), False), copy=copy)
      assert status == {"state": "done", "failed": ["cameras", "taipei"], "refused": [], "kept": kept}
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
    with mock.patch.object(update, "READERS", readers):
      new, failed, _ = update.updated(lambda key: b"", self._data(said), "2026-12-23", lambda done, total: None)
      assert not failed and new is not None and new["provincial"]["count"] == 9000
      readers["provincial"] = lambda *files: {"count": 9000, "routes": dict(list(whole()["routes"].items())[:40])}
      assert set(update.updated(lambda key: b"", self._data(said), "2026-12-23", lambda done, total: None)[1]) == {"provincial"}


class TestCopy(OpenpilotTestCase):
  """省道 from the tw-limits branch, when 公路局 doesn't give it"""
  def setUp(self):
    super().setUp()
    self.root, self.session = start_site(self)
    for target, name, value in ((update, "copy_url", lambda remote: remote and self.root + "/copy"),
                                (sources, "allowed", lambda url: url.startswith(self.root))):
      patch = mock.patch.object(target, name, value)
      patch.start()
      self.addCleanup(patch.stop)

  def _copy(self, group, version=tw_limits.VERSION):
    raw = json.dumps({g: {"count": 0} for g in tw_limits.GROUPS} | {"version": version, "built": "", "provincial": group}).encode()
    Site.files["/copy"] = (200, gzip.compress(raw))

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
      Site.files["/copy"] = reply
      with mock.patch.object(sources, "RETRY_WAIT_S", 0.):
        assert update.copied(self.session, "x", current) is None, reply[0]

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
    # stuck: stopped, and the settings say so
    runner.update(update.TIMEOUT_S + 1., "")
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
