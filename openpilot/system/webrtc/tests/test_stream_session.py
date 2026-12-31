import asyncio
import json
import time

import capnp
from openpilot.common.test import OpenpilotTestCase
from openpilot.cereal import messaging, log
from teleoprtc.tracks import VIDEO_CLOCK_RATE

from openpilot.system.webrtc.device.messaging import CerealOutgoingMessageProxy, CerealIncomingMessageProxy
from openpilot.system.webrtc.webrtcd import ServerState, handle_get_stream
from openpilot.system.webrtc.device.video import LiveStreamVideoStreamTrack
from openpilot.top.system.opview_api.stream import lan_answer_builder, lan_client, resolve_services


class TestStreamSession(OpenpilotTestCase):
  def setup_method(self):
    self.loop = asyncio.new_event_loop()

  def teardown_method(self):
    self.loop.stop()
    self.loop.close()

  def test_outgoing_proxy(self, mocker):
    test_msg = log.Event.new_message()
    test_msg.logMonoTime = 123
    test_msg.valid = True
    test_msg.customReservedRawData0 = b"test"
    expected_dict = {"type": "customReservedRawData0", "logMonoTime": 123, "valid": True, "data": "test"}
    expected_json = json.dumps(expected_dict).encode()

    channel = mocker.Mock()
    channel.is_open.return_value = True
    channel.buffered_amount.return_value = 0
    proxy = CerealOutgoingMessageProxy(["customReservedRawData0"])
    def mocked_update(t):
      proxy.sm.update_msgs(0, [test_msg])

    mocker.patch.object(messaging.SubMaster, "update", side_effect=mocked_update)
    proxy.add_channel(channel)

    proxy.update()

    channel.send.assert_called_once_with(expected_json)

  def test_outgoing_proxy_renamed_service(self, mocker):
    # TOP: the opview app asks for liveCalibration, extrinsicsCalibration since 0.11.2
    test_msg = messaging.new_message("extrinsicsCalibration")
    test_msg.extrinsicsCalibration.calStatus = log.ExtrinsicsCalibration.Status.calibrated

    channel = mocker.Mock()
    channel.is_open.return_value = True
    channel.buffered_amount.return_value = 0
    proxy = CerealOutgoingMessageProxy(["liveCalibration", "notAService"])
    mocker.patch.object(messaging.SubMaster, "update", side_effect=lambda t: proxy.sm.update_msgs(0, [test_msg.as_reader()]))
    proxy.add_channel(channel)

    proxy.update()

    sent = json.loads(channel.send.call_args.args[0])
    assert sent["type"] == "liveCalibration"
    assert sent["data"]["calStatus"] == "calibrated"

  def _proxy(self, mocker, services, msgs):
    channel = mocker.Mock()
    channel.is_open.return_value = True
    channel.buffered_amount.return_value = 0
    proxy = CerealOutgoingMessageProxy(services)
    queue = list(msgs)
    mocker.patch.object(messaging.SubMaster, "update", side_effect=lambda t: proxy.sm.update_msgs(0, [queue.pop(0).as_reader()] if queue else []))
    proxy.add_channel(channel)
    return proxy, channel

  def test_outgoing_proxy_rate_limit(self, mocker):
    # TOP: carState is 100 Hz, sent at most MAX_RATE_HZ; slower services every time
    msgs = [messaging.new_message("carState") for _ in range(3)] + [messaging.new_message("radarState") for _ in range(2)]
    proxy, channel = self._proxy(mocker, ["carState", "radarState"], msgs)
    t = mocker.patch("openpilot.system.webrtc.device.messaging.time.monotonic", return_value=100.0)
    proxy.update()  # carState
    t.return_value = 100.01
    proxy.update()  # carState again 10 ms later: dropped
    t.return_value = 100.05
    proxy.update()  # carState after 1 / MAX_RATE_HZ
    proxy.update()  # radarState (20 Hz)
    proxy.update()  # radarState right away
    sent = [json.loads(c.args[0])["type"] for c in channel.send.call_args_list]
    assert sent == ["carState", "carState", "radarState", "radarState"]

  def test_outgoing_proxy_backed_up_channel(self, mocker):
    # TOP: a channel that can't keep up gets nothing new, instead of queueing up lag that holds up the video too
    proxy, channel = self._proxy(mocker, ["radarState"], [messaging.new_message("radarState") for _ in range(2)])
    channel.buffered_amount.return_value = 1024 * 1024
    proxy.update()
    channel.send.assert_not_called()
    channel.buffered_amount.return_value = 0
    proxy.update()
    channel.send.assert_called_once()

  def test_outgoing_proxy_model_for_display(self, mocker):
    # TOP: modelV2 with only what the app draws, in cm
    msg = messaging.new_message("modelV2")
    msg.modelV2.position.x = [1.23456, 2.0]
    msg.modelV2.position.xStd = [0.5, 0.5]
    msg.modelV2.init("laneLines", 4)
    msg.modelV2.init("leadsV3", 1)
    msg.modelV2.leadsV3[0].prob = 0.9
    msg.modelV2.leadsV3[0].x = [30.0]
    msg.modelV2.meta.engagedProb = 0.5
    proxy, channel = self._proxy(mocker, ["modelV2"], [msg])
    proxy.update()
    data = json.loads(channel.send.call_args.args[0])["data"]
    assert set(data) == {"position", "acceleration", "laneLines", "laneLineProbs", "roadEdges", "roadEdgeStds", "leadsV3"}
    assert data["position"]["x"] == [1.235, 2.0]
    assert "xStd" not in data["position"]
    assert len(data["laneLines"]) == 4 and set(data["laneLines"][0]) == {"x", "y", "z"}
    assert data["leadsV3"][0]["prob"] == 0.9 and data["leadsV3"][0]["x"] == [30.0]

  def test_resolve_services(self):
    assert resolve_services(["carState", "roadCameraState", "liveCalibration", "notAService"]) == {
      "carState": ["carState"],
      "narrowRoadCameraState": ["roadCameraState"],
      "extrinsicsCalibration": ["liveCalibration"],
    }

  def test_outgoing_proxy_raw(self, mocker):
    pm = messaging.PubMaster(["customReservedRawData0"])
    proxy = CerealOutgoingMessageProxy(["customReservedRawData0"], raw=True)
    channel = mocker.Mock()
    channel.is_open.return_value = True
    channel.max_message_size.return_value = 1024
    proxy.add_channel(channel)

    small = messaging.new_message(None, customReservedRawData0=b"test").to_bytes()
    big = messaging.new_message(None, customReservedRawData0=bytes(2048)).to_bytes()
    pm.send("customReservedRawData0", small)
    pm.send("customReservedRawData0", big)
    proxy.update()

    # raw capnp bytes are passed through, messages bigger than the channel's max are dropped
    channel.send.assert_called_once_with(small)

  def test_incoming_proxy(self, mocker):
    tested_msgs = [
      {"type": "customReservedRawData0", "data": "test"}, # primitive
      {"type": "can", "data": [{"address": 0, "dat": "", "src": 0}]}, # list
      {"type": "testJoystick", "data": {"axes": [0, 0], "buttons": [False]}}, # dict
    ]

    mocked_pubmaster = mocker.MagicMock(spec=messaging.PubMaster)

    proxy = CerealIncomingMessageProxy(mocked_pubmaster)

    for msg in tested_msgs:
      proxy.send(json.dumps(msg).encode())

      mocked_pubmaster.send.assert_called_once()
      mt, md = mocked_pubmaster.send.call_args.args
      msg_type = msg["type"]
      assert isinstance(msg_type, str)
      assert mt == msg_type
      assert isinstance(md, capnp._DynamicStructBuilder)
      assert hasattr(md, msg_type)

      mocked_pubmaster.reset_mock()

  def test_livestream_track(self, mocker):
    fake_msg = messaging.new_message("livestreamCabinEncodeData")

    config = {"receive.return_value": fake_msg.to_bytes()}
    mocker.patch("msgq.SubSocket", spec=True, **config)
    track = LiveStreamVideoStreamTrack("driver")

    assert track.id.startswith("driver")

    for i in range(5):
      packet = self.loop.run_until_complete(track.recv())
      if i == 0:
        start_ns = time.monotonic_ns()
        start_pts = packet.pts
      assert abs(i + packet.pts - (start_pts + (((time.monotonic_ns() - start_ns) * VIDEO_CLOCK_RATE) // 1_000_000_000))) < 450 #5ms
      assert bytes(packet) == b""

  def test_stream_rejects_non_json_content_type(self):
    response = self.loop.run_until_complete(handle_get_stream(ServerState(), b"{}", "text/plain"))

    assert response == (415, b'{"error": "unsupported media type"}', "application/json; charset=utf-8")

  def test_lan_client(self):
    assert lan_client("192.168.43.20")
    assert not lan_client("127.0.0.1")
    assert not lan_client("::1")
    assert not lan_client("")

  def test_lan_answer_builder_skips_stun(self, mocker):
    # TOP: without internet, waiting for the STUN server delays the answer past the opview app's /stream timeout
    import teleoprtc.stream
    peer_connection = mocker.patch("teleoprtc.stream.PeerConnection")
    mocker.patch("msgq.SubSocket", spec=True)
    builder = lan_answer_builder("v=0", "192.168.43.1")
    builder.add_video_stream("road", LiveStreamVideoStreamTrack("road"))
    builder.stream()

    config = peer_connection.call_args.args[0]
    assert len(config.ice_servers) == 0
    assert config.bind_address == "192.168.43.1"
    assert teleoprtc.stream.PeerConnection is peer_connection
