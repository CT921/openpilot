"""TOP (B-58): servers take at most so many connections at once, and turns for what holds a file or a process"""
import socket
import threading
import time
from http.server import ThreadingHTTPServer

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.webrtc.webrtcd import MAX_CONNECTIONS, WebrtcdHandler
from openpilot.top.system.connection_limit import ConnectionLimit, Turns, released


def free_slots(sem: threading.BoundedSemaphore) -> int:
  n = 0
  while sem.acquire(blocking=False):
    n += 1
  for _ in range(n):
    sem.release()
  return n


class TestConnectionLimit(OpenpilotTestCase):
  def setup_method(self):
    self.go = threading.Event()

    class Handler(ConnectionLimit):
      protocol_version = "HTTP/1.1"
      connection_slots = threading.BoundedSemaphore(1)
      go = self.go

      def do_GET(self):
        self.go.wait(5)
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

      def log_message(self, format, *args):  # noqa: A002  # stdlib override
        pass

    self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    self.server.daemon_threads = True
    threading.Thread(target=self.server.serve_forever, daemon=True).start()
    self.addCleanup(self.server.server_close)
    self.addCleanup(self.server.shutdown)

  def _get(self) -> socket.socket:
    conn = socket.create_connection(("127.0.0.1", self.server.server_address[1]), timeout=5)
    conn.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    return conn

  def test_one_past_the_limit_told_busy_at_once(self):
    # each connection had a thread, as many as came in
    first = self._get()
    time.sleep(0.1)
    second = self._get()
    t0 = time.monotonic()
    assert second.recv(1024).startswith(b"HTTP/1.1 503") and time.monotonic() - t0 < 1.
    second.close()
    self.go.set()
    assert first.recv(1024).startswith(b"HTTP/1.1 200")  # served
    first.close()
    time.sleep(0.1)
    third = self._get()  # its slot given back
    assert third.recv(1024).startswith(b"HTTP/1.1 200")
    third.close()

  def test_webrtcd_limited(self):
    assert issubclass(WebrtcdHandler, ConnectionLimit) and free_slots(WebrtcdHandler.connection_slots) == MAX_CONNECTIONS


class TestTurns(OpenpilotTestCase):
  def test_take_and_give_back_once(self):
    turns = Turns(1)
    turn = turns.take()
    assert turn is not None and turns.take() is None
    turn.release()
    turn.release()  # a second release gives nothing more back (BoundedSemaphore would raise)
    assert turns.take() is not None and turns.take() is None

  def test_waiting_limited(self):
    turns = Turns(1, wait=0.2, queue=1)
    held = turns.take()
    assert held is not None
    t0 = time.monotonic()
    assert turns.take() is None and 0.15 < time.monotonic() - t0 < 2.  # waited, not for good
    results = []
    waiter = threading.Thread(target=lambda: results.append(turns.take()))
    waiter.start()
    while turns.waiting < 1:
      time.sleep(0.01)
    t0 = time.monotonic()
    assert turns.take() is None and time.monotonic() - t0 < 0.1  # the queue full: at once
    held.release()
    waiter.join()
    assert results[0] is not None

  def test_released_when_the_chunks_end_or_are_cut(self):
    turns = Turns(1)
    turn = turns.take()
    assert turn is not None
    assert list(released(iter([b"a", b"b"]), turn.release)) == [b"a", b"b"]
    turn = turns.take()
    assert turn is not None
    chunks = released(iter([b"a", b"b"]), turn.release)
    next(chunks)
    chunks.close()  # cut mid answer
    assert turns.take() is not None
