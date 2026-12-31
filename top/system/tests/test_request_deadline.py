"""TOP (F-25): a request gets a deadline to come in and start being answered; the answer itself has none"""
import socket
import threading
import time
from http.server import ThreadingHTTPServer
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system.request_deadline import RequestDeadline

DEADLINE = 0.4


class Handler(RequestDeadline):
  protocol_version = "HTTP/1.1"
  timeout = 5.
  handled: list[str] = []

  def do_GET(self):
    Handler.handled.append(self.path)
    if self.path == "/slow-start":
      time.sleep(DEADLINE * 2)  # handled past the deadline before answering
    self.send_response(200)
    self.send_header("Content-Length", "4")
    self.end_headers()
    if self.path == "/slow-answer":
      time.sleep(DEADLINE * 2)  # the answer started: no deadline for the rest
    self.wfile.write(b"done")

  def log_message(self, format, *args):  # noqa: A002 - the name BaseHTTPRequestHandler gives it
    pass


class Server(ThreadingHTTPServer):
  errors: list = []

  def handle_error(self, request, client_address):  # what printed a traceback for each request cut
    Server.errors.append(client_address)


class TestRequestDeadline(OpenpilotTestCase):
  def setup_method(self):
    Handler.handled = []
    patcher = mock.patch.object(Handler, "request_deadline", DEADLINE)
    patcher.start()
    self.addCleanup(patcher.stop)
    Server.errors = []
    self.server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=self.server.serve_forever, daemon=True).start()
    self.addCleanup(self.server.server_close)
    self.addCleanup(self.server.shutdown)

  def _connect(self) -> socket.socket:
    conn = socket.create_connection(("127.0.0.1", self.server.server_address[1]), timeout=5)
    self.addCleanup(conn.close)
    return conn

  def _answer(self, conn: socket.socket) -> bytes:
    data = b""
    while chunk := conn.recv(4096):
      data += chunk
      if data.endswith(b"done"):
        break
    return data

  def test_trickled_request_cut(self):
    # each byte well within the socket timeout: only the deadline ends it
    conn = self._connect()
    conn.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n")
    t0 = time.monotonic()
    closed = False
    while not closed and time.monotonic() - t0 < DEADLINE * 5:
      try:
        conn.sendall(b"X")
        conn.settimeout(0.05)
        closed = conn.recv(1024) == b""
      except TimeoutError:
        pass
      except OSError:
        closed = True
    assert closed and time.monotonic() - t0 < DEADLINE * 3
    time.sleep(0.1)
    assert Handler.handled == []  # what came of it before the cut isn't handled
    assert Server.errors == []  # and nothing to log

  def test_slow_start_cut(self):
    conn = self._connect()
    conn.sendall(b"GET /slow-start HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
    assert self._answer(conn) == b""
    time.sleep(0.1)
    assert Server.errors == []

  def test_answer_not_cut(self):
    conn = self._connect()
    conn.sendall(b"GET /slow-answer HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
    assert self._answer(conn).endswith(b"\r\n\r\ndone")
    # and the next request on the connection gets its own deadline
    conn.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
    assert self._answer(conn).endswith(b"\r\n\r\ndone")
