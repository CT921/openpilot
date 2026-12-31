"""TOP: the fleet manager runs on the Flask in third_party/flask, nothing installed on the device"""
import importlib
import importlib.metadata
import io
import os
import time
import threading
import re
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from typing import cast
from unittest import mock

from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.common.prefix import OpenpilotPrefix
from openpilot.selfdrive.ui.translations.potools import parse_po
from openpilot.system.fleetmanager import fleet_manager as fm
from openpilot.top.system.opview_api.i18n import Translator

FLASK_DIR = os.path.join(BASEDIR, "third_party", "flask")
PACKAGES = ("flask", "werkzeug", "jinja2", "markupsafe", "itsdangerous", "click", "blinker")


ONROAD = fm.onroad  # as it is, TestFleetManager replaces it


class TestFleetManager(unittest.TestCase):
  def setUp(self):
    self.client = fm.app.test_client()
    for name in ("pairing_required", "onroad"):  # TestPairing has it on; parked
      patch = mock.patch.object(fm, name, return_value=False)
      patch.start()
      self.addCleanup(patch.stop)

  def test_bundled_flask(self):
    assert fm.FLASK_DIR == FLASK_DIR
    for name in PACKAGES:
      path = (sys.modules.get(name) or importlib.import_module(name)).__file__
      assert path is not None and os.path.realpath(path).startswith(os.path.realpath(FLASK_DIR) + os.sep), (name, path)

  def test_readme_lists_each_package_with_its_license_and_metadata(self):
    readme = open(os.path.join(FLASK_DIR, "README.md")).read()
    listed = dict(re.findall(r"^\| (\w+) \| ([\d.]+) \|", readme, re.MULTILINE))
    assert sorted(listed) == sorted(PACKAGES)
    for name, version in listed.items():
      assert os.path.isfile(os.path.join(FLASK_DIR, name, "__init__.py")), name
      assert os.path.isfile(os.path.join(FLASK_DIR, "LICENSES", f"{name}.txt")), name
      # werkzeug reads its version for every response's Server header: without the metadata, no page is served
      dist = importlib.metadata.distribution(name)
      assert dist.version == version, (name, dist.version)
      assert os.path.realpath(str(dist.locate_file(""))) == os.path.realpath(FLASK_DIR), name

  def test_server_starts(self):
    # what app.run() makes on the device; it reads werkzeug's version when it starts
    serving = importlib.import_module("werkzeug.serving")  # from third_party/flask, which ty doesn't see
    server = serving.make_server("127.0.0.1", 0, fm.app)
    try:
      assert server._server_version == "Werkzeug/3.1.9", server._server_version  # every response's Server header
    finally:
      server.server_close()

  def test_pages(self):
    for page in ("/", "/about"):
      response = self.client.get(page)
      assert response.status_code == 200, page
      assert b"<html" in response.data.lower(), page

  def test_pages_in_the_phones_language(self):
    # TOP: a phone in Traditional Chinese gets the pages in it (its browser's Accept-Language), others in English
    zh = Translator("zh-CHT")
    page = self.client.get("/", headers={"Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8"}).get_data(as_text=True)
    assert 'lang="zh-Hant"' in page
    for text in ("View Dashcam Footage", "Access Error Logs", "Toggle Dark Mode"):
      assert zh(text) != text and zh(text) in page, text
    page = self.client.get("/", headers={"Accept-Language": "en-US,en;q=0.9"}).get_data(as_text=True)
    assert 'lang="en"' in page and "View Dashcam Footage" in page
    # ?lang= picks one
    page = self.client.get("/?lang=zh-CHT", headers={"Accept-Language": "en-US"}).get_data(as_text=True)
    assert zh("View Dashcam Footage") in page

  def test_messages_in_the_phones_language(self):
    zh = Translator("zh-CHT")
    response = self.client.get("/footage/full/xcamera/route", headers={"Accept-Language": "zh-Hant-TW"})
    assert response.status_code == 404
    assert zh("unknown camera: {}").format("xcamera") in response.get_data(as_text=True)

  def test_every_page_text_in_traditional_chinese(self):
    # {{ tr("...") }} in the templates and tr() here are in the .po files (update_translations.py), each translated
    _, entries = parse_po(os.path.join(BASEDIR, "openpilot", "selfdrive", "ui", "translations", "app_zh-CHT.po"))
    zh = {e.msgid: e.msgstr for e in entries}
    texts = set(re.findall(r'tr\("((?:[^"\\]|\\.)*)"\)', open(fm.__file__, encoding="utf-8").read()))
    templates = os.path.join(os.path.dirname(fm.__file__), "templates")
    for name in os.listdir(templates):
      texts |= set(re.findall(r'tr\("((?:[^"\\]|\\.)*)"\)', open(os.path.join(templates, name), encoding="utf-8").read()))
    assert texts
    missing = sorted(t for t in texts if not zh.get(t))
    assert not missing, missing

  def test_error_logs(self):
    with tempfile.TemporaryDirectory() as d:
      with mock.patch.object(fm.fleet, "ERROR_LOGS_PATH", d + os.sep):
        assert b"no error logs found" in self.client.get("/error_logs").data
        with open(os.path.join(d, "error.log"), "w") as f:
          f.write("Traceback <b>x</b>")
        assert b"error.log" in self.client.get("/error_logs").data
        response = self.client.get("/error_logs/error.log")
        assert response.status_code == 200 and b"Traceback" in response.data


  def test_error_log_only_from_the_list(self):
    with tempfile.TemporaryDirectory() as d:
      with mock.patch.object(fm.fleet, "ERROR_LOGS_PATH", os.path.join(d, "crashes", "")):
        os.makedirs(os.path.join(d, "crashes"))
        with open(os.path.join(d, "secret"), "w") as f:
          f.write("secret")
        for name in ("secret", "..", "nope.log"):
          response = self.client.get(f"/error_logs/{name}")
          assert response.status_code == 404 and b"secret" not in response.data, name

  def test_url_isnt_html_on_the_pages(self):
    # TOP (F-24): what comes from the URL went into the pages as it was (|safe, autoescape false)
    payload = "<img src=x onerror=1>"
    route = (payload + "x" * 20)[:20]
    with mock.patch.object(fm.fleet, "segments_in_route", create=True, return_value=["00000001--0123456789--0"]), \
         mock.patch.object(fm.fleet, "rlog_path", create=True, return_value="/x"), \
         mock.patch.object(fm.fleet, "route_start_time", create=True, return_value=None), \
         mock.patch.object(fm.fleet, "route_time_utc", create=True, return_value="unknown time"), \
         mock.patch.object(fm.fleet, "rlogs_in_route", create=True, return_value=[]):
      for url in (f"/footage/{route}?0,qcamera</script><script>alert(1)//", f"/footage/{route}?</script>,x",
                  f"/footage/{route}?1", f"/rlog/full/{route}"):
        response = self.client.get(url)
        assert response.status_code == 200, url
        assert b"<img src=x" not in response.data and b"<script>alert" not in response.data, url
        assert b"&lt;img src=x" in response.data, url
      page = self.client.get(f"/footage/{route}?0,fcamera").data.decode()
      assert 'var query_type = "fcamera";' in page and 'var q_segment = 0;' in page
      assert 'var segments = ["00000001--0123456789--0"];' in page
      assert '?0,fcamera">00000001--0123456789--0</a> - <a href="/rlog/00000001--0123456789--0">rlog</a>' in page
      # an unknown camera, a segment that isn't a number (or is one int() can't take): the first segment's qcamera
      for query in ("x;y,\"camera", "%C2%B2,qcamera", "9" * 5000 + ",qcamera"):
        response = self.client.get(f"/footage/{route}?{query}")
        page = response.data.decode()
        assert response.status_code == 200 and 'var q_segment = 0;' in page, query[:20]
        assert 'var query_type = "qcamera";' in page, query[:20]
      assert self.client.get(f"/footage/full/x<b>/{route}").status_code == 404

  def test_ffmpeg_jobs_limited(self):
    # TOP (F-25): every video request started an ffmpeg and read a segment into memory, however many came in
    started = []

    class FakeProcess:
      def __init__(self, *a, **kw):
        started.append(self)
        self.stdout = io.BytesIO(b"mp4" * 10)
        self.killed = self.waited = False

      def kill(self):
        self.killed = True

      def wait(self):
        self.waited = True

    def free_jobs():
      taken = 0
      while fm._ffmpeg_sem.acquire(blocking=False):
        taken += 1
      for _ in range(taken):
        fm._ffmpeg_sem.release()
      return taken

    with mock.patch.object(fm, "FFMPEG_WAIT", 0.01), \
         mock.patch.object(fm.fleet, "segments_in_route", create=True, return_value=["00000001--0123456789--0"]), \
         mock.patch.object(fm.fleet, "is_valid_segment", create=True, return_value=True), \
         mock.patch.object(fm.os.path, "isfile", return_value=True), \
         mock.patch.object(fm.fleet, "ffmpeg_mp4_concat_wrap_process_builder", create=True, side_effect=FakeProcess), \
         mock.patch.object(fm.fleet, "ffmpeg_mp4_wrap_process_builder", create=True, side_effect=FakeProcess):
      full, one = "/footage/full/fcamera/0123456789abcdefghij", "/footage/fcamera/00000001--0123456789--0"
      assert free_jobs() == fm.FFMPEG_JOBS
      for url in (full, one):
        response = self.client.get(url)
        assert response.status_code == 200 and response.data == b"mp4" * 10, url
        response.close()  # what the server does once the response is sent
        assert started[-1].killed and started[-1].waited, url
        assert free_jobs() == fm.FFMPEG_JOBS, url  # its turn given back
      # all taken: busy, no ffmpeg started
      for _ in range(fm.FFMPEG_JOBS):
        fm._ffmpeg_sem.acquire()
      try:
        n = len(started)
        for url in (full, one):
          assert self.client.get(url).status_code == 503, url
        assert len(started) == n
      finally:
        for _ in range(fm.FFMPEG_JOBS):
          fm._ffmpeg_sem.release()
      # streamed, not read into memory first (one segment was)
      for view, args in ((fm.full, ("fcamera", "0123456789abcdefghij")), (fm.fcamera, ("fcamera", "00000001--0123456789--0"))):
        with fm.app.test_request_context():
          response = view(*args)
        try:
          assert response.is_streamed, view.__name__
        finally:
          response.close()
        assert free_jobs() == fm.FFMPEG_JOBS, view.__name__
      # a download closed before it was read (the browser went away) gives its turn back, its ffmpeg killed
      for url in (full, one):
        response = self.client.get(url, buffered=False)
        assert free_jobs() == fm.FFMPEG_JOBS - 1, url
        response.close()
        assert free_jobs() == fm.FFMPEG_JOBS, url
      assert all(p.killed and p.waited for p in started)

  def test_ffmpeg_waiting_limited(self):
    # each request waiting for a turn holds a server thread for up to FFMPEG_WAIT: past FFMPEG_QUEUE, busy at once
    results: list[bool] = []

    def waiter():
      got = fm.take_ffmpeg_turn()
      results.append(got)
      if got:
        fm._ffmpeg_sem.release()  # its video done

    for _ in range(fm.FFMPEG_JOBS):  # both turns taken
      fm._ffmpeg_sem.acquire()
    held = fm.FFMPEG_JOBS
    try:
      with mock.patch.object(fm, "FFMPEG_WAIT", 5.):
        waiters = [threading.Thread(target=waiter) for _ in range(fm.FFMPEG_QUEUE)]
        for t in waiters:
          t.start()
        deadline = time.monotonic() + 2.
        while fm._ffmpeg_waiting < fm.FFMPEG_QUEUE and time.monotonic() < deadline:
          time.sleep(0.01)
        assert fm._ffmpeg_waiting == fm.FFMPEG_QUEUE
        t0 = time.monotonic()
        assert not fm.take_ffmpeg_turn()  # told busy at once, not after FFMPEG_WAIT
        assert time.monotonic() - t0 < 1.
        while held:  # the turns come free: every waiter gets one in turn
          fm._ffmpeg_sem.release()
          held -= 1
        for t in waiters:
          t.join(10)
      assert results == [True] * fm.FFMPEG_QUEUE and fm._ffmpeg_waiting == 0
    finally:
      for _ in range(held):
        fm._ffmpeg_sem.release()

  def test_never_the_debugger(self):
    # TOP (F-45): app.run() turns the debugger on from FLASK_DEBUG when debug isn't given; it runs code sent to it
    with mock.patch.dict(os.environ, {"FLASK_DEBUG": "1"}), mock.patch.object(fm.app, "run") as run, \
         mock.patch.object(fm, "set_core_affinity"):
      fm.main()
    assert run.call_args.kwargs.get("debug") is False

  def test_no_interactive_debugger(self):
    # TOP (B-64): left out of third_party/flask (README): a server started with the debugger on fails to start rather
    # than serve its console, which runs the code it's sent
    debug = importlib.import_module("werkzeug.debug")
    assert not hasattr(debug, "DebuggedApplication")
    for left_out in ("__init__.py", os.path.join("shared", "debugger.js")):
      assert not os.path.exists(os.path.join(FLASK_DIR, "werkzeug", "debug", left_out)), left_out
    serving = importlib.import_module("werkzeug.serving")
    with self.assertRaises(ImportError):
      serving.run_simple("127.0.0.1", 0, fm.app, use_debugger=True)

  def test_request_error_still_logged(self):
    # the server logs a request's error with werkzeug.debug.tbtools, kept
    import http.client
    serving = importlib.import_module("werkzeug.serving")

    def broken(environ, start_response):
      raise RuntimeError("broken app")

    server = serving.make_server("127.0.0.1", 0, broken)
    logged: list[str] = []
    log = mock.patch.object(server, "log", side_effect=lambda kind, message, *args: logged.append(f"{kind}: {message % args if args else message}"))
    thread = threading.Thread(target=server.handle_request, daemon=True)
    try:
      with log:
        thread.start()
        conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
        conn.request("GET", "/")
        assert conn.getresponse().status == 500
        conn.close()
        thread.join(10)
    finally:
      server.server_close()
    errors = [m for m in logged if m.startswith("error: Error on request")]
    assert errors and "RuntimeError: broken app" in errors[0], logged

  def test_external_resources_pinned(self):
    # TOP (B-63): a script or style sheet from another site only with its integrity: a CDN or DNS that served something
    # else ran it on these pages, which read every drive. UIkit's JS (no page uses it) is left out
    templates = os.path.join(os.path.dirname(fm.__file__), "templates")
    external = 0
    for name in sorted(os.listdir(templates)):
      html = open(os.path.join(templates, name)).read()
      for tag in re.findall(r"<(?:script|link)\b[^>]*>", html, re.IGNORECASE):
        url = re.search(r'\b(?:src|href)="([^"]*)"', tag)
        if url is None or not re.match(r"(?:https?:)?//", url.group(1)):
          continue
        external += 1
        assert re.search(r'\bintegrity="sha(?:256|384|512)-[A-Za-z0-9+/=]+"', tag), (name, tag)
        assert re.search(r'\bcrossorigin="anonymous"', tag), (name, tag)
      assert "uikit.min.js" not in html and "uikit-icons" not in html, name
    assert external == 3  # bootstrap's CSS and JS, UIkit's CSS
    page = self.client.get("/about").data.decode()
    assert 'uikit.min.css" integrity="sha384-' in page

  def test_request_deadline(self):
    # TOP (F-25): a request sent bit by bit, or never, held a server thread for good
    from openpilot.top.system.request_deadline import RequestDeadline
    with mock.patch.object(fm.app, "run") as run, mock.patch.object(fm, "set_core_affinity"):
      fm.main()
    handler = run.call_args.kwargs.get("request_handler")
    assert handler is fm.FleetRequestHandler and issubclass(handler, RequestDeadline)
    # TOP (B-58): and a limit on an answer's write: without one, a paused video (or a download nobody reads) held its
    # thread and its ffmpeg turn for good. And at most MAX_CONNECTIONS at once
    from openpilot.top.system.connection_limit import ConnectionLimit
    assert handler.timeout == fm.SOCKET_TIMEOUT and issubclass(handler, ConnectionLimit)
    taken = 0
    while handler.connection_slots.acquire(blocking=False):
      taken += 1
    for _ in range(taken):
      handler.connection_slots.release()
    assert taken == fm.MAX_CONNECTIONS

  def test_internal_error_without_the_traceback(self):
    with mock.patch.object(fm.fleet, "list_file", side_effect=RuntimeError("secret in the traceback")):
      response = self.client.get("/error_logs")
    assert response.status_code == 500
    assert b"secret" not in response.data and b"Traceback" not in response.data

  def test_nav(self):
    # TOP: navigation from the phone, linked from the pages the device's QR code opens; the opview /nav page and API
    self.client = fm.app.test_client(use_cookies=False)  # each request with its own code (TestPairing: the cookie)
    from openpilot.top.system.opview_api.nav import NavAPI
    from openpilot.top.system.opview_api.pairing import WRONG_LIMIT
    from openpilot.top.system.tests.test_opview_nav import FakeParams, FakeSession
    params = FakeParams(OpviewPairingCode="123456")
    with mock.patch.object(fm, "_nav", NavAPI(cast(Params, params), FakeSession())), mock.patch.object(fm, "_pairing", None):
      page = self.client.get("/nav")
      assert page.status_code == 200 and page.mimetype == "text/html" and page.headers["Cache-Control"] == "no-store"
      assert b'<body data-home="/">' in page.data and b"/api/nav" in page.data  # the page itself: no data in it
      # reading needs the pairing code too (where the car goes: the destination, recent and favorite places), and the
      # refusal has none of it
      params.values["NavDestination"] = {"latitude": 25.033, "longitude": 121.565, "name": "home"}
      for headers in ({}, {"X-Opview-Token": "654321"}):
        refused = self.client.get("/api/nav", headers=headers)
        assert refused.status_code == 401 and refused.get_json() == {"error": "pairing code required", "code": "unpaired"}
      status = self.client.get("/api/nav", query_string={"token": "123456"}).get_json()
      assert status["destination"]["latitude"] == 25.033 and "position" not in status  # nor the car's position
      del params.values["NavDestination"]
      # a change needs it (the page's header, or ?token=): no code, a wrong one, and nothing changed
      for headers in ({}, {"X-Opview-Token": "654321"}, {"X-Opview-Token": ""}):
        refused = self.client.post("/api/nav/enabled", json={"enabled": True}, headers=headers)
        assert refused.status_code == 401 and refused.get_json()["code"] == "unpaired", headers
      assert self.client.post("/api/nav/unknown", json={}).status_code == 401  # nor which actions there are
      assert self.client.post("/api/nav/token", json={"token": "pk.x"}, query_string={"token": "1234567"}).status_code == 401
      assert "NavigationEnabled" not in params.values and "NavMapboxToken" not in params.values
      assert self.client.post("/api/nav/destination/clear", json={}, query_string={"token": "123456"}).status_code == 200
      self.client.environ_base["HTTP_X_OPVIEW_TOKEN"] = "123456"
      found = self.client.post("/api/nav/search", json={"query": "25.0330, 121.5654"})
      assert found.status_code == 200
      place = found.get_json()["results"][0]
      assert self.client.post("/api/nav/destination", json=place).status_code == 200
      assert params.values["NavDestination"]["latitude"] == 25.033
      assert self.client.get("/api/nav").get_json()["recent"][0]["latitude"] == 25.033
      assert self.client.post("/api/nav/enabled", json={"enabled": True}).get_json() == {"enabled": True}
      assert params.values["NavigationEnabled"] is True and params.values["dp_dev_opview"] is True  # as the toggle: opview on
      assert self.client.post("/api/nav/destination/clear", json={}).status_code == 200 and "NavDestination" not in params.values
      # refusals as on the opview server: the code for the page's text
      refused = self.client.post("/api/nav/search", json={"query": "Taipei 101"})
      assert refused.status_code == 409 and refused.get_json()["code"] == "needs_token"
      assert self.client.post("/api/nav/search", data="not json", content_type="application/json").status_code == 400
      assert self.client.post("/api/nav/search", json=["a list"]).status_code == 400
      assert self.client.post("/api/nav/search", data="x" * (fm.NAV_MAX_BODY + 1), content_type="application/json").status_code == 413
      assert self.client.get("/api/nav/search").status_code == 405
      assert self.client.post("/api/nav/unknown", json={}).status_code == 404
      # another site's page can't change it (F-27)
      other = self.client.post("/api/nav/enabled", json={"enabled": False}, headers={"Host": "192.168.1.213:8082", "Origin": "http://evil.example"})
      assert other.status_code == 403 and params.values["NavigationEnabled"] is True
    # made once, when first used
    # opview's code couldn't be tried on the opview server for long, but here without a limit: the same one here
    api = NavAPI(cast(Params, params), FakeSession())
    with mock.patch.object(fm, "_nav", api), mock.patch.object(fm, "_pairing", None):
      for n in range(WRONG_LIMIT):
        path, ask = ("/api/nav", self.client.get) if n % 2 else ("/api/nav/enabled", self.client.post)
        assert ask(path, headers={fm.NAV_TOKEN_HEADER: f"x{n}"}).status_code == 401
      right = {fm.NAV_TOKEN_HEADER: "123456"}
      for refused in (self.client.get("/api/nav", headers=right), self.client.post("/api/nav/enabled", json={"enabled": True}, headers=right)):
        assert refused.status_code == 429 and refused.get_json()["code"] == "too_many_attempts"
        assert refused.headers["Retry-After"] == str(refused.get_json()["retry_after"])
      other = self.client.get("/api/nav", headers=right, environ_overrides={"REMOTE_ADDR": "192.168.43.20"})
      assert other.status_code == 200  # another phone
    with mock.patch.object(fm, "_nav", None), mock.patch("openpilot.top.system.opview_api.nav.NavAPI") as made:
      assert fm.nav_api() is fm.nav_api() and made.call_count == 1
    # the way to it from the pages
    for page in ("/", "/about"):
      assert b'href="/nav"' in self.client.get(page).data or b"href='/nav'" in self.client.get(page).data, page
    footage = open(os.path.join(os.path.dirname(fm.__file__), "templates", "footage.html")).read()
    assert 'href="/nav"' in footage  # the page the QR code opens

  def test_only_by_address_or_name(self):
    # TOP (F-27): a web page's own name pointed at the device (DNS rebinding), or a request from another site
    assert self.client.get("/about", headers={"Host": "evil.example:8082"}).status_code == 403
    assert self.client.get("/about", headers={"Host": "192.168.1.213:8082", "Origin": "http://evil.example"}).status_code == 403
    assert self.client.get("/about", headers={"Host": "192.168.1.213:8082"}).status_code == 200
    assert self.client.get("/about", headers={"Host": "192.168.1.213:8082", "Origin": "http://192.168.1.213:8082"}).status_code == 200

  def test_rlog_downloads_limited(self):
    # TOP (B-58): each held a server thread and its files for as long as the client took, as many as came
    with tempfile.TemporaryDirectory() as tmp:
      fn = os.path.join(tmp, "rlog.zst")
      with open(fn, "wb") as f:
        f.write(b"x" * 1000)
      with mock.patch.object(fm.fleet, "rlog_path", return_value=fn), mock.patch.object(fm.fleet, "dongle_prefix", return_value=""):
        url = "/rlog/00000001--0123456789--0"
        taken = [fm._rlog_turns.take() for _ in range(fm.RLOG_JOBS)]
        try:
          assert self.client.get(url).status_code == 503
        finally:
          for turn in taken:
            assert turn is not None
            turn.release()
        response = self.client.get(url)
        assert response.status_code == 200 and response.data == b"x" * 1000
        response.close()  # read to the end, then closed: its turn given back once
        response = self.client.get(url, buffered=False)  # closed before it was read
        response.close()
        taken = [fm._rlog_turns.take() for _ in range(fm.RLOG_JOBS)]
        assert fm._rlog_turns.take() is None
        for turn in taken:
          assert turn is not None
          turn.release()

  def test_not_while_driving(self):
    # loggerd writes to the same disk, and ffmpeg takes the CPU: as on the opview server. The pages, the low resolution video of a
    # minute and the thumbnails that are there stay
    route = "00000001--0123456789"
    big = [f"/footage/full/{camera}/{route}" for camera in fm.CAMERAS] + [f"/rlog/{route}--0", f"/rlog/full/{route}"] + \
          [f"/footage/{camera}/{route}--0" for camera in fm.CAMERAS if camera != "qcamera"]
    small = ["/", "/footage", f"/footage/{route}", f"/footage/qcamera/{route}--0", f"/thumbnail/{route}", "/error_logs", "/about"]
    for onroad in (True, False):
      with mock.patch.object(fm, "onroad", return_value=onroad), mock.patch.object(fm, "take_ffmpeg_turn", return_value=False) as ffmpeg, \
           mock.patch.object(fm.fleet, "route_thumbnail", return_value=None) as thumbnail, \
           mock.patch.object(fm.fleet, "rlog_path", return_value=None) as rlog, mock.patch.object(fm.fleet, "rlogs_in_route", return_value=[]) as rlogs, \
           mock.patch.object(fm.fleet, "routes_by_time", return_value=[]), mock.patch.object(fm.fleet, "segments_in_route", return_value=[]):
        for page in big:
          answer = self.client.get(page, headers={"Accept-Language": "zh-TW"})
          assert (answer.status_code == 409) == onroad, page
          assert not onroad or Translator("zh-CHT")("Not available while driving.") in answer.get_data(as_text=True), page
        assert ffmpeg.called == rlog.called == rlogs.called == (not onroad)
        for page in small:
          assert self.client.get(page).status_code != 409, page
        thumbnail.assert_called_once_with(route, make=not onroad)

  def test_onroad(self):
    from openpilot.top.system.tests.test_opview_nav import FakeParams
    for offroad in (True, False):
      with mock.patch.object(fm, "device_params", return_value=FakeParams(IsOffroad=offroad)):
        assert ONROAD() == (not offroad)

  def test_thumbnail_busy(self):
    # TOP (B-58): thumbnails waiting for a turn are limited: past it, 503 and the page asks again
    with mock.patch.object(fm.fleet, "route_thumbnail", side_effect=fm.fleet.ThumbnailBusy("r")):
      response = self.client.get("/thumbnail/0123456789abcdefghij")
    assert response.status_code == 503 and response.headers["Retry-After"] == "2"


class TestPairing(unittest.TestCase):
  """TOP (B-06): anyone on the network could watch and download every drive, and its rlogs with where the car was"""
  CODE = "482913"

  def setUp(self):
    from openpilot.top.system.tests.test_opview_nav import FakeParams
    self.params = FakeParams(OpviewPairingCode=self.CODE, IsOffroad=True)
    for name, value in (("device_params", lambda: self.params), ("_pairing", None)):
      patch = mock.patch.object(fm, name, value)
      patch.start()
      self.addCleanup(patch.stop)
    self.client = fm.app.test_client()

  def _cookie(self, client=None):
    cookie = (client or self.client).get_cookie(fm.PAIRING_COOKIE)
    return cookie.value if cookie is not None else None

  def _pair(self, code, back="/footage", client=None, **kwargs):
    return (client or self.client).post("/pair", data={"code": code, "back": back}, **kwargs)

  def test_every_page(self):
    # by the routes there are: one added without the check fails here
    values = {"cameratype": "fcamera", "route": "0" * 20, "segment": "0" * 20 + "--0", "file_name": "x", "action": "enabled",
              "key": "QuietDrive"}
    pages = [rule for rule in fm.app.url_map.iter_rules() if rule.endpoint not in ("static", "pair", "nav_page")]
    assert len(pages) >= 12
    with mock.patch.object(fm, "_nav", SimpleNamespace(params=self.params)), mock.patch.object(fm, "take_ffmpeg_turn") as ffmpeg:
      for rule in pages:
        path = re.sub(r"<(?:\w+:)?(\w+)>", lambda m: values[m[1]], rule.rule)
        for headers in ({}, {"X-Opview-Token": "000000"}, {"Cookie": f"{fm.PAIRING_COOKIE}=000000"}):
          for method in rule.methods - {"OPTIONS"}:
            response = self.client.open(path, method=method, headers=headers)
            assert response.status_code == 401, (path, method, headers)
            assert "Set-Cookie" not in response.headers
      assert not ffmpeg.called
    for path in ("/static/top.png", "/nav"):
      assert self.client.get(path).status_code == 200
    assert self.client.get("/none").status_code == 404

  def test_asked_once(self):
    page = self.client.get("/footage/0000002a--b4c8e1f2d3?3,fcamera").get_data(as_text=True)
    assert 'action="/pair"' in page and 'value="/footage/0000002a--b4c8e1f2d3?3,fcamera"' in page and self.CODE not in page and "Wrong" not in page
    wrong = self._pair("111111", "/about")
    assert wrong.status_code == 401 and "Wrong pairing code." in wrong.get_data(as_text=True) and 'value="/about"' in wrong.get_data(as_text=True)
    assert self._cookie() is None
    right = self._pair(self.CODE, "/about")
    assert (right.status_code, right.headers["Location"]) == (303, "/about")
    kept = right.headers["Set-Cookie"]
    assert "HttpOnly" in kept and "SameSite=Lax" in kept and f"Max-Age={fm.PAIRING_COOKIE_S}" in kept and "Path=/" in kept
    for path in ("/", "/about", "/error_logs"):
      response = self.client.get(path)
      assert response.status_code == 200 and "Set-Cookie" not in response.headers, path
    assert fm.app.test_client().get("/about").status_code == 401  # another phone

  def test_as_typed(self):
    for code in (" 482 913 ", "４８２９１３"):
      assert self._pair(code, client=fm.app.test_client()).status_code == 303, code
    for code in ("", "   "):
      page = self._pair(code)
      assert page.status_code == 401 and "Wrong" not in page.get_data(as_text=True)
    assert self.client.post("/pair", data="x" * (fm.PAIRING_MAX_BODY + 1), content_type="application/x-www-form-urlencoded").status_code == 413
    assert self.client.get("/pair").headers["Location"] == "/"

  def test_back_to_a_page_here_only(self):
    for back in ("//evil.example", "https://evil.example", "/\\evil.example", "\\\\evil.example", "javascript:alert(1)", "", "/a\r\nX: y", "evil"):
      assert self._pair(self.CODE, back).headers["Location"] == "/", back
    for back in ("/rlog/full/0000002a--b4c8e1f2d3", "/footage/x?3,fcamera"):
      assert self._pair(self.CODE, back).headers["Location"] == back

  def test_qr_code(self):
    # the device's QR code brings it along: not left in the address, nor asked for
    opened = self.client.get(f"/?token={self.CODE}")
    assert (opened.status_code, opened.headers["Location"]) == (302, "/") and self._cookie() == self.CODE
    assert self.client.get("/").status_code == 200
    # on any page a browser opens, with the rest of its address as it was
    for page, there in (("/settings", "/settings"), ("/settings?lang=en&", "/settings?lang=en"), ("/footage/x?3,fcamera&", "/footage/x?3,fcamera")):
      browser = fm.app.test_client()
      opened = browser.get(f"{page}{'' if '?' in page else '?'}token={self.CODE}", headers={"Accept": "text/html,*/*;q=0.8"})
      assert (opened.status_code, opened.headers["Location"]) == (302, there) and self._cookie(browser) == self.CODE, page
      assert self.CODE not in browser.get(there).get_data(as_text=True)
    # the navigation page, that asks for it by itself: with a wrong one it's there all the same
    browser = fm.app.test_client()
    opened = browser.get(f"/nav?token={self.CODE}&lang=en")
    assert (opened.status_code, opened.headers["Location"]) == (302, "/nav?lang=en") and self._cookie(browser) == self.CODE
    with mock.patch.object(fm, "_nav", SimpleNamespace(params=self.params, status=dict)):
      assert browser.get("/nav").status_code == browser.get("/api/nav").status_code == 200
    browser = fm.app.test_client()
    assert browser.get("/nav?token=111111").status_code == 200 and self._cookie(browser) is None
    # and only to a page here, from a browser that's paired too: not to //another.site
    for page in ("//evil.example/", "//evil.example/settings", "/none"):
      opened = self.client.get(f"{page}?token=1", base_url="http://127.0.0.1:8082", headers={"Accept": "text/html"})
      assert "evil" not in opened.headers.get("Location", "").removeprefix("http://127.0.0.1:8082"), (page, opened.status_code, opened.headers.get("Location"))
    # a wrong one isn't sent on
    assert fm.app.test_client().get("/settings?token=111111", headers={"Accept": "text/html"}).status_code == 401
    # an old photo of it
    other = fm.app.test_client()
    page = other.get("/?token=111111")
    assert page.status_code == 401 and 'value="/"' in page.get_data(as_text=True) and "111111" not in page.get_data(as_text=True)
    # with a program: no redirect to follow
    assert other.get("/about", query_string={"token": self.CODE}).status_code == 200
    assert fm.app.test_client().get("/about", headers={"X-Opview-Token": self.CODE}).status_code == 200

  def test_body_in_chunks(self):
    # without a Content-Length: it was read whole, however long, on /pair by anyone
    import http.client
    import threading
    from werkzeug.serving import make_server
    httpd = make_server("127.0.0.1", 0, fm.app, threaded=True, request_handler=fm.FleetRequestHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
      for path, headers in (("/pair", {"Content-Type": "application/x-www-form-urlencoded"}),
                            ("/api/settings/params/QuietDrive", {"Content-Type": "application/json", "X-Opview-Token": self.CODE})):
        conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
        conn.putrequest("POST", path)
        for name, value in {**headers, "Transfer-Encoding": "chunked"}.items():
          conn.putheader(name, value)
        conn.endheaders()  # the answer comes before any of it is read
        assert conn.getresponse().status == 411, path
        conn.close()
    finally:
      httpd.shutdown()
      httpd.server_close()

  def test_new_code(self):
    self._pair(self.CODE)
    self.params.values["OpviewPairingCode"] = "777777"
    for _ in range(50):  # a page of thumbnails
      assert self.client.get("/about").status_code == 401  # the same old one: one try
    assert self._pair("777777").status_code == 303 and self._cookie() == "777777" and self.client.get("/about").status_code == 200

  def test_navigation_with_it(self):
    # paired on either, for both; the page's stored code may be the old one
    from openpilot.top.system.opview_api.nav import NavAPI
    from openpilot.top.system.tests.test_opview_nav import FakeSession
    with mock.patch.object(fm, "_nav", NavAPI(cast(Params, self.params), FakeSession())):
      assert self.client.get("/api/nav").status_code == 401
      # a phone's keyboard sends it: its own form, as the address and the token
      assert re.search(r'<form[^>]*id="pairForm"><input id="pairCode"', self.client.get("/nav").get_data(as_text=True))
      self._pair(self.CODE)
      assert self.client.get("/api/nav").status_code == self.client.get("/api/nav", headers={"X-Opview-Token": "111111"}).status_code == 200
      other = fm.app.test_client()
      assert other.get("/api/nav", headers={"X-Opview-Token": self.CODE}).status_code == 200 and self._cookie(other) == self.CODE
      assert other.get("/about").status_code == 200
      # the cookie, sent by the browser from another site's page: the page's name says it (local_only)
      forged = other.post("/api/nav/enabled", json={"enabled": True}, headers={"Origin": "http://evil.example"})
      assert forged.status_code == 403

  def _settings(self):
    from openpilot.top.system.opview_api.settings import WEB_READ_ONLY, SettingsAPI
    prefix = OpenpilotPrefix()  # params of its own: other tests run at the same time
    prefix.__enter__()
    self.addCleanup(prefix.__exit__, None, None, None)
    params = Params()
    for key, value in (("IsOffroad", True), ("NavigationEnabled", False), ("QuietDrive", False)):
      params.put_bool(key, value, block=True)
    for patch in (mock.patch.object(fm, "_settings", SettingsAPI(params, WEB_READ_ONLY)), mock.patch.object(SettingsAPI, "_cars_list", return_value=["TOYOTA_X"]),
                  mock.patch("openpilot.top.system.opview_api.osm.fetch_locations", side_effect=OSError)):
      patch.start()
      self.addCleanup(patch.stop)
    return params

  def _items(self, **kwargs):
    response = self.client.get("/api/settings", **kwargs)
    assert response.status_code == 200
    return {item["key"]: item for section in response.json["settings"] for item in section["settings"]}

  def test_settings(self):
    params = self._settings()
    self._pair(self.CODE)
    page = self.client.get("/settings", headers={"Accept-Language": "zh-TW"}).get_data(as_text=True)
    assert "裝置設定" in page and 'lang="zh-Hant"' in page and "https://" not in page  # works without the internet
    items = self._items(headers={"Accept-Language": "zh-TW"})
    assert items["LanguageSetting"]["title"] == "裝置語言" and items["QuietDrive"]["current_value"] is False
    answer = self.client.post("/api/settings/params/QuietDrive", json={"value": True})
    assert answer.status_code == 200 and answer.json == {"status": "success", "key": "QuietDrive", "value": True}
    assert params.get_bool("QuietDrive") and self._items()["QuietDrive"]["current_value"] is True
    for key, sent, status in (("QuietDrive", {"json": {"value": 1}}, 400), ("QuietDrive", {"json": {}}, 400), ("QuietDrive", {"json": [1]}, 400),
                              ("QuietDrive", {"data": '{"value": false}'}, 400),  # a form's, from another page
                              ("DongleId", {"json": {"value": "x"}}, 403), ("QuietDrive", {"data": "x" * (fm.SETTINGS_MAX_BODY + 1)}, 413)):
      assert self.client.post(f"/api/settings/params/{key}", **sent).status_code == status, (key, sent)
    assert self.client.post("/api/settings/params/QuietDrive", json={"value": False}, headers={"Origin": "http://evil.example"}).status_code == 403
    assert params.get_bool("QuietDrive")
    params.put_bool("IsOffroad", False, block=True)
    refused = self.client.post("/api/settings/params/NNFF", json={"value": True}, headers={"Accept-Language": "zh-TW"})
    assert refused.status_code == 409 and re.search("[\u4e00-\u9fff]", refused.json["error"])

  def test_settings_that_would_close_the_page(self):
    # the fleet manager's own; opview can be turned on and off here (not from the app), but not off with navigation
    params = self._settings()
    self._pair(self.CODE)
    assert self._items()["fleetmanager"]["enabled"] is False and self._items()["dp_dev_opview"]["enabled"] is True
    assert self.client.post("/api/settings/params/fleetmanager", json={"value": False}).status_code == 409
    params.put_bool("NavigationEnabled", True, block=True)
    item = self._items()["dp_dev_opview"]
    assert item["enabled"] is False and item["disabled_reason"]
    assert self.client.post("/api/settings/params/dp_dev_opview", json={"value": False}).status_code == 409

  def test_pairing_turned_off_on_the_device_only(self):
    # with the code, from a browser it was typed into once, the drives could be left open to the whole network
    params = self._settings()
    self._pair(self.CODE)
    for parent in ("fleetmanager", "dp_dev_opview"):
      params.put_bool(parent, True, block=True)
    for key in ("FleetManagerPairing", "OpviewStreamPairing"):
      params.put_bool(key, True, block=True)
      item = self._items(headers={"Accept-Language": "zh-TW"})[key]
      assert (item["current_value"], item["enabled"], item["disabled_reason"]) == (True, False, "為了安全，只能在裝置上關閉。"), key
      assert self.client.post(f"/api/settings/params/{key}", json={"value": False}).status_code == 409 and params.get(key) is True
      params.put_bool(key, False, block=True)
      assert self._items()[key]["enabled"] is True
      assert self.client.post(f"/api/settings/params/{key}", json={"value": True}).status_code == 200 and params.get(key) is True

  def test_settings_always_need_the_code(self):
    self._settings()
    self.params.values[fm.FLEETMANAGER_PAIRING_PARAM] = False
    page = self.client.get("/settings")
    assert page.status_code == 401 and 'action="/pair"' in page.get_data(as_text=True) and 'value="/settings"' in page.get_data(as_text=True)
    assert self.client.get("/api/settings").status_code == self.client.post("/api/settings/params/QuietDrive", json={"value": True}).status_code == 401
    self._pair(self.CODE, "/settings")
    assert self.client.get("/settings").status_code == self.client.get("/api/settings").status_code == 200

  def test_settings_without_the_ui(self):
    # ui_state subscribes to every message the UI shows: one more reader of each here, of the 25 msgq has
    code = "import sys; import openpilot.top.system.opview_api.settings; print([m for m in sys.modules if m.endswith(('.ui_state', 'raylib_nb'))])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=BASEDIR).stdout.strip().endswith("[]")

  def test_wrong_codes_limited(self):
    from openpilot.top.system.opview_api.pairing import WRONG_LIMIT
    for n in range(WRONG_LIMIT):
      path = (lambda c: self._pair(c), lambda c: self.client.get("/about", query_string={"token": c}),
              lambda c: self.client.get("/rlog/full/x", headers={"X-Opview-Token": c}))[n % 3]
      assert path(f"{n:06d}").status_code == 401
    page = self._pair(self.CODE)
    assert page.status_code == 429 and "Too many wrong pairing codes. Try again in 600 seconds." in page.get_data(as_text=True)
    assert page.headers["Retry-After"] == "600" and self._cookie() is None
    zh = self._pair(self.CODE, headers={"Accept-Language": "zh-TW"}).get_data(as_text=True)
    assert "配對碼猜錯太多次" in zh and "輸入一次" in zh

  def test_turned_off(self):
    self.params.values[fm.FLEETMANAGER_PAIRING_PARAM] = False
    assert self.client.get("/about").status_code == self.client.get("/?token=111111").status_code == 200
    assert self._cookie() is None
    self.client.get(f"/?token={self.CODE}")
    assert self._cookie() == self.CODE  # for the navigation page, which needs it all the same
    with mock.patch.object(fm, "_nav", SimpleNamespace(params=self.params)):
      assert fm.app.test_client().get("/api/nav").status_code == 401

  def test_on_by_default(self):
    # and where it can't be told
    assert Params().get_default_value(fm.FLEETMANAGER_PAIRING_PARAM) is True
    for value, required in ((None, True), (True, True), (False, False)):
      with mock.patch.object(fm, "device_params", lambda value=value: mock.Mock(get=mock.Mock(return_value=value))):
        assert fm.pairing_required() is required


class TestFleetHelpers(unittest.TestCase):
  """TOP (B-58): thumbnails' waiting limited, and the routes' start times scanned outside the lock, once at a time"""
  def setUp(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.addCleanup(self.tmp.cleanup)
    self.root = self.tmp.name
    for target, attr, value in ((fm.fleet.Paths, "log_root", lambda: self.root),
                                (fm.fleet, "ROUTE_TIMES_PATH", os.path.join(self.root, "cache", "route_times.json")),
                                (fm.fleet, "_route_times", None)):
      patcher = mock.patch.object(target, attr, value)
      patcher.start()
      self.addCleanup(patcher.stop)
    fm.fleet._active_route_times.clear()
    self.addCleanup(fm.fleet._active_route_times.clear)

  def test_segments_other_digits(self):
    # TOP: a folder ending in a digit int() can't read ("²", isdigit() takes it) gave a 500 for the route
    route = "00000001--0123456789"
    for n in ("1", "0", "²", "١", "10"):
      os.makedirs(os.path.join(self.root, f"{route}--{n}"), exist_ok=True)
    assert fm.fleet.segments_in_route(route) == [f"{route}--0", f"{route}--1", f"{route}--10"]

  def _segment(self, route, n, recording=False):
    d = os.path.join(self.root, f"{route}--{n}")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "qcamera.ts"), "wb") as f:
      f.write(b"x")
    if recording:
      open(os.path.join(d, "rlog.lock"), "w").close()
    return f"{route}--{n}"

  def test_thumbnail_while_driving(self):
    # the one that's there, none made
    route = "00000001--0123456789"
    os.makedirs(os.path.join(self.root, route + "--0"))
    open(os.path.join(self.root, route + "--0", "qcamera.ts"), "w").close()
    with mock.patch.object(fm.fleet.subprocess, "run") as ffmpeg:
      assert fm.fleet.route_thumbnail(route, make=False) is None
    ffmpeg.assert_not_called()
    with open(os.path.join(self.root, route + "--0", "preview.jpg"), "w") as f:
      f.write("jpg")
    assert fm.fleet.route_thumbnail(route, make=False).endswith("preview.jpg")

  def test_thumbnail_waiting_limited(self):
    seg = self._segment("00000001--0123456789", 0)
    turns = fm.fleet.Turns(1, wait=0.2, queue=1)

    def make(cmd, **kw):
      with open(cmd[-1], "wb") as f:
        f.write(b"jpg")

    with mock.patch.object(fm.fleet, "_thumbnail_turns", turns), mock.patch.object(fm.fleet.subprocess, "run", side_effect=make), \
         mock.patch.object(fm.fleet, "segments_in_route", return_value=[seg]):
      held = turns.take()  # one being made
      assert held is not None
      t0 = time.monotonic()
      with self.assertRaises(fm.fleet.ThumbnailBusy):  # waited its THUMBNAIL_WAIT, not for good
        fm.fleet.route_thumbnail("00000001--0123456789")
      assert 0.15 < time.monotonic() - t0 < 2.
      waiter = threading.Thread(target=lambda: self.assertRaises(fm.fleet.ThumbnailBusy, fm.fleet.route_thumbnail, "00000001--0123456789"))
      waiter.start()
      deadline = time.monotonic() + 2.
      while turns.waiting < 1 and time.monotonic() < deadline:
        time.sleep(0.01)
      t0 = time.monotonic()
      with self.assertRaises(fm.fleet.ThumbnailBusy):  # the queue full: at once
        fm.fleet.route_thumbnail("00000001--0123456789")
      assert time.monotonic() - t0 < 0.1
      waiter.join()
      held.release()
      assert fm.fleet.route_thumbnail("00000001--0123456789").endswith("preview.jpg")
      assert turns.take() is not None  # given back

  def test_routes_scanned_once_at_a_time(self):
    # the scan (reading logs) held _route_times_lock, every /footage behind it: one during a scan gets what's known
    finished = [self._segment("00000001--aaaaaaaaaa", i) for i in range(2)]
    index = {"00000001--aaaaaaaaaa": finished}
    with mock.patch.object(fm.fleet, "route_index", return_value=index), \
         mock.patch.object(fm.fleet, "route_start_time", return_value=1700000000.) as scan:
      with fm.fleet._route_scan_lock:  # another request scanning
        t0 = time.monotonic()
        assert fm.fleet.routes_by_time() == [("00000001--aaaaaaaaaa", None)]
        assert time.monotonic() - t0 < 0.5 and scan.call_count == 0
      assert fm.fleet.routes_by_time() == [("00000001--aaaaaaaaaa", 1700000000.)]
      assert fm.fleet.routes_by_time() == [("00000001--aaaaaaaaaa", 1700000000.)]
      assert scan.call_count == 1  # finished: kept
      assert fm.fleet._route_times_lock.acquire(blocking=False)  # not held during the scan, nor after
      fm.fleet._route_times_lock.release()

  def test_route_being_recorded_scanned_per_segment(self):
    # it was scanned on every /footage while driving
    route = "00000002--bbbbbbbbbb"
    segments = [self._segment(route, 0, recording=True)]
    index = {route: segments}
    with mock.patch.object(fm.fleet, "route_index", return_value=index), \
         mock.patch.object(fm.fleet, "route_start_time", return_value=None) as scan:
      for _ in range(3):
        fm.fleet.routes_by_time()
      assert scan.call_count == 1
      os.remove(os.path.join(self.root, segments[0], "rlog.lock"))
      segments.append(self._segment(route, 1, recording=True))  # a new segment: scanned again (the clock may be valid now)
      for _ in range(3):
        fm.fleet.routes_by_time()
      assert scan.call_count == 2
      os.remove(os.path.join(self.root, segments[1], "rlog.lock"))  # finished: scanned once more and kept
      for _ in range(3):
        fm.fleet.routes_by_time()
      assert scan.call_count == 3 and fm.fleet._route_times == {route: [1, None]}


if __name__ == "__main__":
  unittest.main()
