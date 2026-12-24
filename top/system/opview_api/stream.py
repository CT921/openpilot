"""
TOP: webrtcd helpers for the opview app's live view (system/webrtc/webrtcd.py calls these).
"""
import ipaddress
import os
import struct
from typing import Any

import capnp

from openpilot.cereal import messaging
from openpilot.cereal.services import SERVICE_LIST
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog

MSGQ_NUM_READERS = 15  # NUM_READERS in msgq_repo/msgq/msgq.h

# cereal services upstream renamed in 0.11.2 (#38585, #38601): the opview app still asks for the old names, so it
# keeps working with 0.11.0 and 0.11.1 too
RENAMED_SERVICES = {
  "roadCameraState": "narrowRoadCameraState",
  "driverCameraState": "cabinCameraState",
  "liveCalibration": "extrinsicsCalibration",
  "livePose": "deviceMotion",
  "liveParameters": "vehicleParameters",
  "liveTorqueParameters": "lateralTorqueParameters",
  "liveDelay": "lateralDelay",
  "liveTracks": "radarTracks",
}

# TOP (B-57): webrtcd's one msgq socket per service (and per conflate: the live view's latest, the raw bridge's every
# message) for its whole run, shared by every session. A SubMaster per requested service set, never dropped, took a
# reader slot on each of its services' queues for each new set: a client asking for other sets again and again
# pushed queues past their 15 slots, evicting openpilot's own subscribers (commIssue). Now a queue holds at most one
# of webrtcd's readers per kind, whatever sets are asked for
_service_socks: dict[tuple[str, bool], Any] = {}


def opview_enabled(params: Params) -> bool:
  return params.get_bool("dp_dev_opview")


def bind_host(params: Params) -> str:
  """webrtcd's address: the LAN with opview on, this device only (athenad, comma connect) with it off"""
  return "0.0.0.0" if opview_enabled(params) else "127.0.0.1"


def lan_client(client_ip: str) -> bool:
  """Whether a /stream request comes from another device on the LAN (the opview app), not from athenad on this
  device (comma connect)."""
  try:
    return not ipaddress.ip_address(client_ip).is_loopback
  except ValueError:
    return False


def lan_answer_builder(offer_sdp: str, local_ip: str):
  """WebRTCAnswerBuilder for the opview app on the LAN: ICE only on the address the app reached webrtcd on, and no
  STUN server. teleoprtc always adds stun.l.google.com, and libdatachannel holds the answer until STUN is done:
  with no internet, or STUN blocked, that is ~25 s, longer than the app waits for /stream (10 s), so the live view
  never connects (0.11.1's aiortc gave up on STUN after 5 s). A peer on the LAN only needs the host candidate."""
  import teleoprtc.stream
  from teleoprtc.builder import WebRTCAnswerBuilder
  # a function in place of its PeerConnection class for one call (below): typed as Any, that's not a class
  teleoprtc_stream: Any = teleoprtc.stream

  class LanAnswerBuilder(WebRTCAnswerBuilder):
    def stream(self):
      # teleoprtc sets the STUN server right before creating the PeerConnection: drop it there. Synchronous, and
      # webrtcd creates every session on its event loop thread, so no other session sees the swap.
      make_peer_connection = teleoprtc_stream.PeerConnection

      def peer_connection(config):
        config.ice_servers = []
        return make_peer_connection(config)

      teleoprtc_stream.PeerConnection = peer_connection
      try:
        return super().stream()
      finally:
        teleoprtc_stream.PeerConnection = make_peer_connection

  return LanAnswerBuilder(offer_sdp, bind_address=local_ip)


def _other_readers(service: str) -> int:
  """The live subscribers of other processes in a msgq queue, from its header (thread id in the low 32 bits of each
  reader uid). 0 when unknown (ZMQ, queue not created yet)."""
  if "ZMQ" in os.environ:
    return 0
  prefix = os.environ.get("OPENPILOT_PREFIX")
  path = "/dev/shm/msgq_" + (f"{prefix}/" if prefix else "") + service
  n_fields = 3 + 3 * MSGQ_NUM_READERS  # num_readers, write_pointer, write_uid, read_pointers, read_valids, read_uids
  try:
    with open(path, "rb") as f:
      header = struct.unpack(f"<{n_fields}Q", f.read(8 * n_fields))
  except (OSError, struct.error):
    return 0
  num_readers = min(header[0], MSGQ_NUM_READERS)
  read_uids = header[3 + 2 * MSGQ_NUM_READERS:]
  live_tids = set()
  for uid in read_uids[:num_readers]:
    tid = uid & 0xFFFFFFFF
    # skip our own (counted in msgq_reader_slot_free) and dead threads (a closed socket keeps its slot until the
    # next eviction)
    if uid and not os.path.exists(f"/proc/self/task/{tid}") and os.path.exists(f"/proc/{tid}"):
      live_tids.add(tid)
  return len(live_tids)


def msgq_reader_slot_free(service: str) -> bool:
  """Whether one more subscriber fits in a msgq queue. msgq has 15 reader slots per queue: a 16th subscriber
  evicts all of them, they reconnect and evict each other again, so the processes keep losing messages
  (commIssue). Other processes' live subscribers, and (B-57) the ones webrtcd holds itself (_service_socks)."""
  own = sum(1 for (s, _) in _service_socks if s == service)
  return _other_readers(service) + own < MSGQ_NUM_READERS


def service_socket(service: str, conflate: bool):
  """TOP (B-57): webrtcd's socket for a service (see _service_socks), subscribed on first use. None while its queue
  has no free reader slot, and not remembered: asked again it's tried again (the next session), where one left out
  stayed out until webrtcd restarted."""
  key = (service, conflate)
  if key not in _service_socks:
    if not msgq_reader_slot_free(service):
      cloudlog.warning(f"webrtcd: no free msgq reader slot, not streaming {service}")
      return None
    _service_socks[key] = messaging.sub_sock(service, conflate=conflate)
  return _service_socks[key]


class SharedSubMaster(messaging.SubMaster):
  """TOP (B-57): a SubMaster over webrtcd's sockets (service_socket) instead of its own: one per session, none of
  them subscribing to anything. Services with no socket (no free reader slot) are left out. Each is received as
  SubMaster's non-polled ones are (update(0), as the live view takes them)."""
  def __init__(self, services: list[str]):
    super().__init__([], frequency=MAX_RATE_HZ)  # SubMaster's state, without sockets
    for s in services:
      sock = service_socket(s, conflate=True)
      if sock is None:
        continue
      self.services.append(s)
      self.sock[s] = sock
      self.non_polled_services.add(s)
      self.seen[s] = self.updated[s] = False
      self.recv_time[s], self.recv_frame[s], self.logMonoTime[s] = 0., 0, 0
      on_demand = SERVICE_LIST[s].frequency <= 1e-5
      if not on_demand:
        self.static_freq_services.add(s)
      self.alive[s] = self.freq_ok[s] = self.valid[s] = on_demand
      try:
        data = messaging.new_message(s)
      except capnp.lib.capnp.KjException:
        data = messaging.new_message(s, 0)  # lists
      self.data[s] = getattr(data.as_reader(), s)
      self.freq_tracker[s] = messaging.FrequencyTracker(SERVICE_LIST[s].frequency, self.update_freq, False)


def resolve_services(services: list[str]) -> dict[str, list[str]]:
  """Service to subscribe to -> the names the client asked for it by (old names in RENAMED_SERVICES map to the
  current ones). Unknown services are left out: SubMaster would raise and fail the whole live view."""
  names: dict[str, list[str]] = {}
  for requested in dict.fromkeys(services):
    service = RENAMED_SERVICES.get(requested, requested)
    if service not in SERVICE_LIST:
      cloudlog.warning(f"webrtcd: unknown service {requested}, not streaming it")
      continue
    names.setdefault(service, []).append(requested)
  return names


def shared_submaster(services: list[str]) -> tuple[dict[str, list[str]], messaging.SubMaster]:
  """A session's SharedSubMaster for the services it asked for, and the names to send each service's messages as (see
  resolve_services). Services without a free msgq reader slot are left out: subscribing anyway would make openpilot's
  own processes lose messages."""
  names = resolve_services(services)
  sm = SharedSubMaster(list(names))
  return {s: n for s, n in names.items() if s in sm.sock}, sm


def raw_sockets(services: list[str]) -> tuple[list[str], list]:
  """TOP (B-57): the raw bridge's sockets, webrtcd's own as the live view's (service_socket), for the services that
  have one: each session subscribed to its services again"""
  pairs = [(s, sock) for s in dict.fromkeys(services) if s in SERVICE_LIST and (sock := service_socket(s, conflate=False)) is not None]
  return [s for s, _ in pairs], [sock for _, sock in pairs]


# The live view's data channel (webrtcd's CerealOutgoingMessageProxy). 0.11.2 sent every message in full: ~20 Mbit/s
# of JSON next to ~2 Mbit/s of video on the same connection, serialized on the event loop that also sends the video,
# and parsed by the app: lag and dropped frames. 0.11.1 limited it, the 0.11.2 merge lost that.
MAX_RATE_HZ = 25.  # per service: carState and friends are 100 Hz, the app draws at 20 Hz
MAX_BUFFERED_BYTES = 128 * 1024  # a channel with more queued gets nothing new until it drains


def rate_limited(service: str) -> bool:
  return SERVICE_LIST[service].frequency > MAX_RATE_HZ


def round_floats(obj, ndigits: int):
  if isinstance(obj, float):
    return round(obj, ndigits)
  if isinstance(obj, list):
    return [round_floats(v, ndigits) for v in obj]
  if isinstance(obj, dict):
    return {k: round_floats(v, ndigits) for k, v in obj.items()}
  return obj


def model_for_display(model) -> dict:
  """modelV2 with only what the opview app draws, in cm: the rest (meta, orientation, velocity, stds, ...) is most of
  the message, and modelV2 was most of the data channel."""
  def xyz(d, keys=("x", "y", "z")):
    return {k: list(getattr(d, k)) for k in keys}

  return round_floats({
    "position": xyz(model.position),
    "acceleration": xyz(model.acceleration, ("x",)),
    "laneLines": [xyz(line) for line in model.laneLines],
    "laneLineProbs": list(model.laneLineProbs),
    "roadEdges": [xyz(edge) for edge in model.roadEdges],
    "roadEdgeStds": list(model.roadEdgeStds),
    "leadsV3": [{"prob": lead.prob, "x": list(lead.x), "y": list(lead.y), "a": list(lead.a)} for lead in model.leadsV3],
  }, 3)
