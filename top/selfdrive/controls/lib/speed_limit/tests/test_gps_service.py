"""TOP (B-27): the GPS service plannerd's controllers read, with a SubMaster as plannerd's: both GPS services subscribed,
only one coming (manager runs ubloxd or qcomgpsd). Messages go in through update_msgs(), as SubMaster.update() hands
them over, at the times given."""
import ast
import importlib.util
import time
from pathlib import Path

import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.controls.lib.speed_limit.helpers import GPS_SERVICES, gps_service
from openpilot.top.selfdrive.controls.lib.speed_limit.speed_limit_resolver import SpeedLimitResolver

SpeedLimitSource = custom.LongitudinalPlanTOP.SpeedLimit.Source
UBLOX, QCOM = GPS_SERVICES  # gpsLocationExternal (ubloxd, 10 Hz), gpsLocation (qcomgpsd, 1 Hz)
OPTIONAL = ['liveMapDataTOP', 'carStateTOP', *GPS_SERVICES]


def submaster(services=OPTIONAL) -> messaging.SubMaster:
  """as plannerd's: the optional inputs out of the checks, run on modelV2"""
  return messaging.SubMaster(['modelV2', *services], ignore_alive=list(services), ignore_avg_freq=list(services),
                             ignore_valid=list(services), poll='modelV2')


def fix(service: str):
  msg = messaging.new_message(service)
  gps = getattr(msg, service)
  gps.hasFix = True
  gps.unixTimestampMillis = int(time.time() * 1e3)  # noqa: TID251 - GPS time is Unix time
  msg.valid = True
  return msg.as_reader()


class TestGpsService(OpenpilotTestCase):
  def test_nothing_yet(self):
    sm = submaster()
    sm.update_msgs(100., [])
    assert gps_service(sm, UBLOX) == UBLOX and gps_service(sm, QCOM) == QCOM

  def test_the_one_coming(self):
    # UbloxAvailable read once at start: the other one is the one coming
    for coming, other in ((QCOM, UBLOX), (UBLOX, QCOM)):
      sm = submaster()
      sm.update_msgs(100., [fix(coming)])
      assert gps_service(sm, other) == coming, coming
      assert gps_service(sm, coming) == coming, coming

  def test_both_coming(self):
    sm = submaster()
    sm.update_msgs(100., [fix(UBLOX), fix(QCOM)])
    assert gps_service(sm, UBLOX) == UBLOX and gps_service(sm, QCOM) == QCOM

  def test_switched_while_driving(self):
    # ubloxd stops, qcomgpsd starts (UbloxAvailable flipped): the controllers follow, once ubloxd's fixes stopped coming
    # (1 s at 10 Hz)
    sm = submaster()
    t = 100.
    for _ in range(10):
      sm.update_msgs(t, [fix(UBLOX)])
      t += 0.1
    sm.update_msgs(t, [fix(QCOM)])
    assert gps_service(sm, UBLOX) == UBLOX  # both coming
    t += 1.
    sm.update_msgs(t, [fix(QCOM)])
    assert gps_service(sm, UBLOX) == QCOM

  def test_neither_coming(self):
    # the one that came last: its fix's own time says how old it is
    sm = submaster()
    sm.update_msgs(100., [fix(QCOM)])
    sm.update_msgs(120., [])
    assert not sm.alive[QCOM] and gps_service(sm, UBLOX) == QCOM
    sm.update_msgs(121., [fix(UBLOX)])
    sm.update_msgs(130., [])
    assert gps_service(sm, QCOM) == UBLOX

  def test_one_subscribed(self):
    for only in GPS_SERVICES:
      sm = submaster(['liveMapDataTOP', only])
      sm.update_msgs(100., [])
      assert gps_service(sm, UBLOX) == only and gps_service(sm, QCOM) == only
    sm = submaster(['liveMapDataTOP'])  # none: as asked
    assert gps_service(sm, QCOM) == QCOM

  def test_map_limit_from_the_one_coming(self):
    # the resolver read UbloxAvailable as true, only qcomgpsd's fixes come: the map's limit is used
    resolver = SpeedLimitResolver()
    resolver._gps_location_service = UBLOX
    resolver.v_ego = 20.
    sm = submaster()
    map_msg = messaging.new_message('liveMapDataTOP')
    map_msg.liveMapDataTOP.speedLimit = 25.
    map_msg.liveMapDataTOP.speedLimitValid = True
    map_msg.valid = True
    sm.update_msgs(100., [map_msg.as_reader(), fix(QCOM)])
    resolver._get_from_map_data(sm)
    assert resolver.limit_solutions[SpeedLimitSource.map] == 25.

  def test_plannerd_subscribes_both(self):
    # top_services in plannerd.main has both, out of the checks
    spec = importlib.util.find_spec("openpilot.selfdrive.controls.plannerd")
    assert spec is not None and spec.origin is not None
    tree = ast.parse(Path(spec.origin).read_text())
    assigned = [n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "top_services"
                                                                                        for t in n.targets)]
    assert len(assigned) == 1 and isinstance(assigned[0], ast.List)
    starred = [e.value.id for e in assigned[0].elts if isinstance(e, ast.Starred) and isinstance(e.value, ast.Name)]
    names = [e.value for e in assigned[0].elts if isinstance(e, ast.Constant)]
    assert starred == ["GPS_SERVICES"] and not set(names) & set(GPS_SERVICES)
