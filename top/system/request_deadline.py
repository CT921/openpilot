"""TOP (F-25): a request gets REQUEST_DEADLINE to come in and be handled up to the start of its answer.

A connection that sent its request a byte at a time kept a server thread for as long as it liked: webrtcd's socket
timeout only cuts one that goes quiet, the fleet manager had none (one that never sent a request kept its thread too).
Downloads aren't cut: the deadline ends when the answer starts (send_response), however long the answer then takes."""
import socket
import threading
from http.server import BaseHTTPRequestHandler

# s: longer than the slowest answer takes to start: webrtcd's /stream waits up to 30 s for the session's answer, the
# fleet manager up to 30 s for an ffmpeg turn (FFMPEG_WAIT), and a thumbnail's ffmpeg up to 30 s
REQUEST_DEADLINE = 60.


class RequestDeadline(BaseHTTPRequestHandler):
  """A BaseHTTPRequestHandler with the deadline; also before werkzeug's WSGIRequestHandler in a handler's bases"""
  request_deadline = REQUEST_DEADLINE

  def handle_one_request(self) -> None:
    timer = threading.Timer(self.request_deadline, self._cut_request)
    timer.daemon = True
    self._request_timer = timer
    self._request_cut = False
    timer.start()
    try:
      super().handle_one_request()
    except OSError:
      if not self._request_cut:
        raise
      self.close_connection = True  # cut: its 400 for the half request doesn't go out either, nothing to log
    finally:
      timer.cancel()

  def parse_request(self) -> bool:
    # a request cut while it came in isn't handled, whatever of it was read before the cut, and the connection ends
    parsed = super().parse_request()
    if self._request_cut:
      self.close_connection = True
      return False
    return parsed

  def send_response(self, *args, **kwargs) -> None:
    timer = getattr(self, "_request_timer", None)
    if timer is not None:
      timer.cancel()  # the answer starts: no deadline for the rest of it
    super().send_response(*args, **kwargs)

  def _cut_request(self) -> None:
    # the handler thread blocked reading the request gets its end, and the connection closes
    self._request_cut = True
    try:
      self.connection.shutdown(socket.SHUT_RDWR)
    except OSError:
      pass
