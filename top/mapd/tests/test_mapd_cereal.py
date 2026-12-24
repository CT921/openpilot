"""TOP: pfeiferj's mapd (v2) talks to openpilot over msgq, by its own copy of the messages' layout. Its messages here
are its as is, the queues it opens the size it opens them with, and manager runs it so it finds them"""
import os
import re
import shlex
import tempfile
from pathlib import Path

from openpilot.cereal import custom, log
from openpilot.cereal.services import SERVICE_LIST, QueueSize
from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import MAPD_BIN_DIR, MAPD_PATH, MSGQ_HEADER, mapd_command, msgq_num_readers

MAPD_CUSTOM = Path(MAPD_BIN_DIR) / "cereal" / "custom.capnp"  # mapd's cereal/custom/custom.capnp, the bundled version's
TOP_CUSTOM = Path(BASEDIR) / "openpilot" / "cereal" / "custom.capnp"
FIRST = "struct MapdDownloadLocationDetails"

# the sizes mapd opens its queues with (its settings/const.go, ServiceQueueSize), as it finds no services.py in
# /data/openpilot/cereal (TOP's is in openpilot/cereal): msgq sizes a queue's file to whoever opens it
MAPD_QUEUE_SIZES = {
  "mapdOut": QueueSize.MEDIUM, "mapdExtendedOut": QueueSize.MEDIUM, "mapdIn": QueueSize.MEDIUM,
  "carState": QueueSize.SMALL, "selfdriveState": QueueSize.SMALL, "gpsLocation": QueueSize.SMALL,
  "gpsLocationExternal": QueueSize.SMALL, "modelV2": QueueSize.BIG,
}


class TestMapdCereal(OpenpilotTestCase):
  def test_messages_are_mapds(self):
    # from MapdDownloadLocationDetails on, TOP's custom.capnp is mapd's, word for word
    theirs, ours = MAPD_CUSTOM.read_text(), TOP_CUSTOM.read_text()
    assert theirs.count(FIRST) == 1 and ours.count(FIRST) == 1
    assert ours[ours.index(FIRST):].rstrip() == theirs[theirs.index(FIRST):].rstrip()

  def test_where_mapds_log_has_them(self):
    # mapd's log.capnp: mapdExtendedOut @143, mapdIn @144, mapdOut @145, with the ids of TOP's CustomReserved17/18/19
    fields = log.Event.schema.fields
    for name, ordinal, struct in (("mapdExtendedOut", 143, custom.MapdExtendedOut), ("mapdIn", 144, custom.MapdIn),
                                  ("mapdOut", 145, custom.MapdOut)):
      assert fields[name].proto.ordinal.explicit == ordinal, name
      assert fields[name].proto.slot.type.struct.typeId == struct.schema.node.id, name
      mapd_id = re.search(rf"^struct {struct.schema.node.displayName.split(':')[-1]} @(0x[0-9a-f]+)", MAPD_CUSTOM.read_text(), re.M)
      assert mapd_id is not None and int(mapd_id.group(1), 16) == struct.schema.node.id, name
    reserved = [n for n in fields if n.startswith("customReserved")]
    assert not {"customReserved17", "customReserved18", "customReserved19"} & set(reserved)

  def test_round_trip(self):
    msg = log.Event.new_message()
    out = msg.init("mapdOut")
    out.speedLimit, out.roadName, out.nextSpeedLimit, out.nextSpeedLimitDistance = 27.78, "國道1號", 22.22, 350.
    with log.Event.from_bytes(msg.to_bytes()) as back:
      assert back.which() == "mapdOut" and back.mapdOut.roadName == "國道1號" and back.mapdOut.nextSpeedLimitDistance == 350.
    ext = log.Event.new_message().init("mapdExtendedOut")
    point = ext.init("path", 1)[0]
    point.latitude, point.longitude, point.targetVelocity = 25.03, 121.56, 12.5
    assert ext.path[0].targetVelocity == 12.5
    assert str(log.Event.new_message().init("mapdIn").type) == "download"  # 0: what mapd_manager sends

  def test_queue_sizes(self):
    for service, size in MAPD_QUEUE_SIZES.items():
      assert SERVICE_LIST[service].queue_size == size, service
    assert SERVICE_LIST["mapdIn"].frequency == 0.  # sent when asked: always alive for SubMaster

  def test_command(self):
    with tempfile.TemporaryDirectory() as tmp:
      header = os.path.join(tmp, "msgq.h")
      path = os.path.join(tmp, "a dir", "mapd")
      for text, readers in (("#define DEFAULT_SEGMENT_SIZE (1 * 1024 * 1024)\n#define NUM_READERS 25\n", 25),
                            ("  #  define NUM_READERS 7 // x\n", 7), ("#define NUM_READERS 0\n", None),
                            ("#define NUM_READERS_X 9\n", None), ("", None)):
        with open(header, "w") as f:
          f.write(text)
        assert msgq_num_readers(header) == readers, text
        cmd = mapd_command(path, header)
        assert cmd[:2] == ["bash", "-c"] and len(cmd) == 3
        env = "USE_MSGQ_PREFIX=true" + (f" MAPD_MSGQ_QUEUE_SIZE={readers}" if readers else "")
        assert cmd[2] == f"{env} exec {shlex.quote(path)} > /dev/null 2>&1", cmd
      assert msgq_num_readers(os.path.join(tmp, "missing.h")) is None
      assert "MAPD_MSGQ_QUEUE_SIZE" not in mapd_command(path, os.path.join(tmp, "missing.h"))[2]

  def test_branch_msgq_header(self):
    # this branch's msgq (a submodule): mapd gets its reader slots from it
    if not os.path.isfile(MSGQ_HEADER):
      self.skipTest("msgq_repo not checked out")
    assert msgq_num_readers() is not None and f"MAPD_MSGQ_QUEUE_SIZE={msgq_num_readers()}" in mapd_command()[2]

  def test_manager_runs_it_so(self):
    source = (Path(BASEDIR) / "openpilot" / "system" / "manager" / "process_config.py").read_text()
    assert 'NativeProcess("mapd", Paths.mapd_root(), mapd_command(), mapd_ready' in source
    assert MAPD_PATH == os.path.join(MAPD_BIN_DIR, "mapd")
