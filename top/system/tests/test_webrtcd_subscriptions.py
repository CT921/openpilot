"""TOP (B-57): webrtcd subscribes to each service once (per kind) for its whole run, whatever service sets sessions ask
for, counting its own reader slots, and tries a service left out for want of a slot again the next time"""
from unittest import mock

from openpilot.cereal import messaging
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system.opview_api import stream
from openpilot.top.system.opview_api.stream import MSGQ_NUM_READERS, msgq_reader_slot_free, raw_sockets, shared_submaster


class TestWebrtcdSubscriptions(OpenpilotTestCase):
  def setup_method(self):
    stream._service_socks.clear()
    self.addCleanup(stream._service_socks.clear)
    self.subscribed: list[tuple[str, bool]] = []

    def sub_sock(service, poller=None, conflate=False, timeout=None):
      self.subscribed.append((service, conflate))
      return mock.Mock(name=f"sock {service} {conflate}")

    self.others = 0
    for patcher in (mock.patch.object(stream.messaging, "sub_sock", side_effect=sub_sock),
                    mock.patch.object(stream, "_other_readers", side_effect=lambda s: self.others)):
      patcher.start()
      self.addCleanup(patcher.stop)

  def test_each_service_once_whatever_the_sets(self):
    # each new set took a reader slot on each of its services' queues, for good: a client cycling sets pushed carState
    # past msgq's 15 slots and evicted openpilot's own subscribers
    sets = [["carState"], ["carState", "radarState"], ["radarState", "modelV2", "carState"], ["liveCalibration", "carState"],
            ["modelV2"], ["carState", "notAService"]]
    for i in range(20):
      names, sm = shared_submaster(sets[i % len(sets)])
      assert set(names) == set(sm.sock)
    assert sorted(self.subscribed) == [("carState", True), ("extrinsicsCalibration", True), ("modelV2", True), ("radarState", True)]

  def test_raw_bridge_once_too(self):
    for _ in range(5):
      services, socks = raw_sockets(["carState", "radarState", "notAService"])
      assert services == ["carState", "radarState"] and len(socks) == 2
    assert sorted(self.subscribed) == [("carState", False), ("radarState", False)]

  def test_no_free_slot_tried_again(self):
    # a service left out for want of a slot stayed out until webrtcd restarted
    self.others = MSGQ_NUM_READERS
    names, sm = shared_submaster(["carState"])
    assert names == {} and sm.services == [] and self.subscribed == []
    self.others = 3
    names, sm = shared_submaster(["carState"])
    assert names == {"carState": ["carState"]} and self.subscribed == [("carState", True)]

  def test_own_readers_counted(self):
    # 14 other readers: webrtcd's first fits (15), a second of its own would be the 16th
    self.others = MSGQ_NUM_READERS - 1
    assert msgq_reader_slot_free("carState")
    shared_submaster(["carState"])
    assert not msgq_reader_slot_free("carState")
    assert raw_sockets(["carState"]) == ([], [])
    assert self.subscribed == [("carState", True)]

  def test_session_view(self):
    # each session gets its own view of the shared sockets, as a SubMaster
    _, sm1 = shared_submaster(["carState", "radarState"])
    _, sm2 = shared_submaster(["carState"])
    assert sm1 is not sm2 and sm1.sock["carState"] is sm2.sock["carState"]
    msg = messaging.new_message("carState")
    msg.carState.vEgo = 12.5
    sm1.update_msgs(0., [msg.as_reader()])
    assert sm1.updated == {"carState": True, "radarState": False} and sm1["carState"].vEgo == 12.5
    assert not sm2.updated["carState"]
