"""TOP (B-58): limits on what the device's HTTP servers (webrtcd with the opview API, the fleet manager) hold for their
clients: a thread per connection, and the files or ffmpeg each answer takes.

Each connection had a thread of its own however many came in (ThreadingHTTPServer, werkzeug's threaded server): a
client opening connections, or many slow ones, could take as many threads as it liked, onroad too. Past
`connection_slots` a server answers 503 and closes the connection at once. The answers that hold a file or a process
for as long as the client takes to read them (downloads, videos, thumbnails) each have a few turns of their own
(Turns), so they can't take every connection between them and leave none for the API or the live view.
"""
import threading
from http.server import BaseHTTPRequestHandler

BUSY_RESPONSE = b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nRetry-After: 1\r\nConnection: close\r\n\r\n"


class ConnectionLimit(BaseHTTPRequestHandler):
  """A handler serving at most connection_slots connections at once (a BoundedSemaphore set on each handler class)"""
  connection_slots: threading.BoundedSemaphore

  def handle(self) -> None:
    if not self.connection_slots.acquire(blocking=False):
      self.close_connection = True
      try:
        self.connection.sendall(BUSY_RESPONSE)
      except OSError:
        pass
      return
    try:
      super().handle()
    finally:
      self.connection_slots.release()


class Turn:
  """A turn taken from Turns, given back by the first release() however many come (the answer's generator ending
  and its response closing both call it: werkzeug skips the close when draining the socket after a dropped answer
  fails, and a turn that wasn't given back was gone for good)"""
  def __init__(self, sem: threading.BoundedSemaphore):
    self._sem = sem
    self._lock = threading.Lock()
    self._released = False

  def release(self) -> None:
    with self._lock:
      if self._released:
        return
      self._released = True
    self._sem.release()


class Turns:
  """At most `jobs` at once. take() gives a Turn at once, or after waiting up to `wait` s with at most `queue` others
  waiting (each holds a server thread), else None: busy."""
  def __init__(self, jobs: int, wait: float = 0., queue: int = 0):
    self._sem = threading.BoundedSemaphore(jobs)
    self.wait = wait
    self.queue = queue
    self.waiting = 0
    self._lock = threading.Lock()

  def take(self) -> Turn | None:
    if self._sem.acquire(blocking=False):
      return Turn(self._sem)
    if self.wait <= 0.:
      return None
    with self._lock:
      if self.waiting >= self.queue:
        return None
      self.waiting += 1
    try:
      return Turn(self._sem) if self._sem.acquire(timeout=self.wait) else None
    finally:
      with self._lock:
        self.waiting -= 1


def released(chunks, release):
  """The chunks of an answer, calling release() when they end or are cut. Close the response with release() too: a
  generator closed before its first chunk runs no finally"""
  try:
    yield from chunks
  finally:
    release()
