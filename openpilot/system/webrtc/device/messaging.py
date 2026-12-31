import asyncio
import json
import logging
import time
from typing import Any

import capnp

from openpilot.cereal import messaging
from openpilot.top.system.opview_api.stream import MAX_BUFFERED_BYTES, MAX_RATE_HZ, message_for_display, model_for_display, rate_limited, \
                                                   raw_sockets, shared_submaster


class CerealOutgoingMessageProxy:
  def __init__(self, services: list[str], enabled: bool = True, raw: bool = False, display: bool = False):
    self.logger = logging.getLogger("webrtcd")
    self.raw = raw
    self.display = display  # TOP: for the opview app, only what it draws (message_for_display)
    # TOP (B-57): webrtcd's one socket per service (opview_api/stream.py), not the session's own: a reconnecting client
    # (opview switching camera), or one asking for other service sets, subscribing again pushed carState over msgq's
    # 15 reader slots and evicted openpilot's own subscribers
    if raw:
      self.services, self.socks = raw_sockets(services)
    else:
      self.names, self.sm = shared_submaster(services)
      self.services = list(self.names)
    self.channels = []
    self._enabled = enabled
    self.next_send: dict[str, float] = {}

  def add_channel(self, channel):
    self.channels.append(channel)

  def enable(self, enable: bool):
    self._enabled = enable

  def to_json(self, msg_content: Any):
    if isinstance(msg_content, capnp._DynamicStructReader):
      msg_dict = msg_content.to_dict()
    elif isinstance(msg_content, capnp._DynamicListReader):
      msg_dict = [self.to_json(msg) for msg in msg_content]
    elif isinstance(msg_content, bytes):
      msg_dict = msg_content.decode()
    else:
      msg_dict = msg_content

    return msg_dict

  def update_raw(self):
    for sock in self.socks:
      for dat in messaging.drain_sock_raw(sock):
        for channel in self.channels:
          if channel.is_open() and len(dat) <= channel.max_message_size():
            channel.send(dat)

  def update(self):
    if self.raw:
      self.update_raw()
      return

    # this is blocking in async context...
    self.sm.update(0)
    # TOP (opview_api/stream.py): each service at most MAX_RATE_HZ, nothing new for a channel that is backed up,
    # modelV2 only with what the app draws
    now = time.monotonic()
    channels = [c for c in self.channels if c.is_open() and c.buffered_amount() <= MAX_BUFFERED_BYTES]
    for service, updated in self.sm.updated.items():
      if not updated or now < self.next_send.get(service, 0.):
        continue  # the SubMaster is conflated: the next one sent is the newest
      if rate_limited(service):
        self.next_send[service] = now + 1. / MAX_RATE_HZ
      if not channels:
        continue
      msg = self.sm[service]
      if self.display:
        msg_dict = message_for_display(service, msg)
        if msg_dict is None:
          continue
      else:
        msg_dict = model_for_display(msg) if service == "modelV2" else self.to_json(msg)
      mono_time, valid = self.sm.logMonoTime[service], self.sm.valid[service]
      # TOP: as the name the client asked for (the opview app uses pre-0.11.2 names, see RENAMED_SERVICES)
      for name in self.names.get(service, [service]):
        outgoing_msg = {"type": name, "logMonoTime": mono_time, "valid": valid, "data": msg_dict}
        encoded_msg = json.dumps(outgoing_msg, separators=(",", ":") if self.display else None).encode()
        for channel in channels:
          channel.send(encoded_msg)

  async def run(self):
    while True:
      if not self._enabled:
        await asyncio.sleep(0.01)
        continue
      try:
        self.update()
      except Exception:
        self.logger.exception("Cereal outgoing proxy failure")
      await asyncio.sleep(0.01)


class CerealIncomingMessageProxy:
  def __init__(self, pm: messaging.PubMaster):
    self.pm = pm

  def send(self, message: bytes | str):
    msg_json = json.loads(message)
    msg_type, msg_data = msg_json["type"], msg_json["data"]
    size = None
    if not isinstance(msg_data, dict):
      size = len(msg_data)

    msg = messaging.new_message(msg_type, size=size)
    setattr(msg, msg_type, msg_data)
    self.pm.send(msg_type, msg)


class DynamicPubMaster(messaging.PubMaster):
  def __init__(self, *args, **kwargs):
    super().__init__(*args, **kwargs)
    self.lock = asyncio.Lock()

  async def add_services_if_needed(self, services):
    async with self.lock:
      for service in services:
        if service not in self.sock:
          self.sock[service] = messaging.pub_sock(service)
