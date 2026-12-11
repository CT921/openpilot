"""
TOP: webrtcd helpers for the opview app's live view (system/webrtc/webrtcd.py calls these).
"""
import ipaddress
import os
import struct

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

_shared_submasters: dict[tuple[str, ...], tuple[dict[str, list[str]], messaging.SubMaster]] = {}


def opview_enabled(params: Params) -> bool:
  return params.get_bool("dp_dev_opview")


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
  import teleoprtc.stream as teleoprtc_stream
  from teleoprtc.builder import WebRTCAnswerBuilder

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


def msgq_reader_slot_free(service: str) -> bool:
  """Whether one more subscriber fits in a msgq queue. msgq has 15 reader slots per queue: a 16th subscriber
  evicts all of them, they reconnect and evict each other again, so the processes keep losing messages
  (commIssue). Counts the live subscribers of other processes from the queue header (thread id in the low 32
  bits of each reader uid). Unknown (ZMQ, queue not created yet) counts as free."""
  if "ZMQ" in os.environ:
    return True
  prefix = os.environ.get("OPENPILOT_PREFIX")
  path = "/dev/shm/msgq_" + (f"{prefix}/" if prefix else "") + service
  n_fields = 3 + 3 * MSGQ_NUM_READERS  # num_readers, write_pointer, write_uid, read_pointers, read_valids, read_uids
  try:
    with open(path, "rb") as f:
      header = struct.unpack(f"<{n_fields}Q", f.read(8 * n_fields))
  except (OSError, struct.error):
    return True
  num_readers = min(header[0], MSGQ_NUM_READERS)
  read_uids = header[3 + 2 * MSGQ_NUM_READERS:]
  live_tids = set()
  for uid in read_uids[:num_readers]:
    tid = uid & 0xFFFFFFFF
    # closed sockets keep their slot until the next eviction: skip our own (old sessions) and dead threads
    if uid and not os.path.exists(f"/proc/self/task/{tid}") and os.path.exists(f"/proc/{tid}"):
      live_tids.add(tid)
  return len(live_tids) < MSGQ_NUM_READERS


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
  """One SubMaster per service set for the whole webrtcd process, created on first use, and the names to send each
  service's messages as (see resolve_services). Services without a free msgq reader slot are left out: subscribing
  anyway would make openpilot's own processes lose messages."""
  key = tuple(sorted(set(services)))
  if key not in _shared_submasters:
    names = resolve_services(list(key))
    for s in [s for s in names if not msgq_reader_slot_free(s)]:
      cloudlog.warning(f"webrtcd: no free msgq reader slot, not streaming {s}")
      del names[s]
    _shared_submasters[key] = (names, messaging.SubMaster(list(names)))
  return _shared_submasters[key]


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
