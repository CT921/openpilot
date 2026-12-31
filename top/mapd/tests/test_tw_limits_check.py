"""TOP: what 省道's limits have to be, the same for those made here, published and taken from the tw-limits branch"""
import datetime
import gzip
import io
import json
import subprocess
import sys

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import tw_limits
from openpilot.top.mapd.tests.tw_limits_data import whole
from openpilot.top.mapd.tw_limits import check
from openpilot.top.mapd.tw_limits.check import copy_problem

TODAY = datetime.date(2026, 12, 23)


class TestCheck(OpenpilotTestCase):
  def _road(self, change, name="台9"):
    group = whole()
    change(group["routes"][name])
    return copy_problem(group, TODAY)

  def test_whole(self):
    assert copy_problem(whole(), TODAY) is None
    shipped = tw_limits.read_data(tw_limits.SHIPPED_PATH)
    assert shipped is not None and copy_problem(shipped["provincial"], datetime.date.today()) is None

  def test_not_whole(self):
    # what it says of itself isn't believed: an empty table took all of 省道's limits away
    for bad in (None, [], {}, whole() | {"routes": {}}, whole() | {"routes": []}, whole() | {"count": 0}, whole() | {"count": "9000"},
                whole() | {"count": True}, whole(count=5000), whole(count=23_000), whole(count=10 ** 9)):
      assert copy_problem(bad, TODAY) is not None, str(bad)[:60]
    few = whole()
    few["routes"] = dict(list(few["routes"].items())[:59])
    assert "not whole" in str(copy_problem(few, TODAY))
    for road in (sparse := whole())["routes"].values():
      road["up"], road["down"] = road["up"][:20], road["down"][:20]
    assert "not whole: 70 roads, 2800 limits" == copy_problem(sparse, TODAY) and sparse["count"] == 9000

  def test_date(self):
    # it's compared as text, the newest is taken: one from the future, or written another way, kept every newer one out
    for date in ("2026-12-23", "2026-12-24", "2025-01-31"):  # tomorrow: another time zone's
      assert copy_problem(whole(date), TODAY) is None, date
    for date in ("2026-12-25", "2099-01-01", "20261205", "2026-W49-6", "2026-12-32", "", None, 20261205):
      assert copy_problem(whole(date), TODAY) is not None, date
    assert "20261205" > "2026-12-23"  # what it would do

  def test_limits(self):
    def limit(entry):
      return lambda road: road["up"].__setitem__(3, entry)
    assert self._road(limit([3500, 90, 0])) is None
    for entry in ([3500, 95, 0], [3500, 120, 0], [3500, 55 + 3, 0], [3500, 10, 0], [3500, 0, 0], [3500, -50, 0], [3500, 50, 150], [3500, 50, 7],
                  [3500, 50.0, 0], [3500, True, 0], [3500, "50", 0], [3500, 50], None):
      assert self._road(limit(entry)) is not None, entry
    fast = whole(台61=whole()["routes"]["台9"])  # 快速公路
    fast["routes"]["台61"]["up"][3][1] = 110
    assert copy_problem(fast, TODAY) is None
    fast["routes"]["台61"]["up"][3][1] = 115
    assert copy_problem(fast, TODAY) == "台61: 115 (0) km/h at 3500 m"

  def test_order_and_place(self):
    assert self._road(lambda road: road["up"].reverse()) == "台9: its limits aren't in order"
    assert self._road(lambda road: road["down"].reverse()) == "台9: its limits aren't in order"
    assert self._road(lambda road: road["up"].insert(3, road["up"][3])) == "台9: its limits aren't in order"
    assert self._road(lambda road: road["up"].append([80_051, 50, 0])) == "台9: a limit at 80051 m, not on it"
    assert self._road(lambda road: road["up"].append([80_049, 50, 0])) is None
    assert self._road(lambda road: road.pop("down")) is not None

  def test_line(self):
    def point(value):
      return lambda road: road["line"][0].__setitem__(3, value)
    good = whole()["routes"]["台9"]["line"][0][3]
    assert self._road(point(good)) is None
    for bad in ([good[0] - 8000, *good[1:]], [good[0], good[2], good[1]], [good[0], good[1], good[2] + 300_000], [good[0], good[1]],
                [good[0], good[1], float(good[2])], [good[0], 35_000_000, 139_000_000], None):
      assert self._road(point(bad)) is not None, bad
    for line in ([], [[]], [[good]], None, "x", [None]):
      assert self._road(lambda road, line=line: road.__setitem__("line", line)) is not None, line

  def test_names(self):
    road = whole()["routes"]["台9"]
    assert copy_problem(whole(台9甲=road), TODAY) is None
    for name in ("國1", "9", "台", "台9甲線", "台123", "x" * 99):
      assert "not a road" in str(copy_problem(whole(**{name: road}), TODAY)), name

  def test_as_a_program(self):
    # as tools/release/mirror_release.sh runs it, without openpilot on the path
    def run(raw: bytes):
      proc = subprocess.run([sys.executable, "-I", f"{BASEDIR}/top/mapd/tw_limits/check.py"], input=raw, capture_output=True, cwd="/", timeout=30)
      return proc.returncode, proc.stdout.decode(), proc.stderr.decode()

    def packed(group, version=check.VERSION) -> bytes:
      return gzip.compress(json.dumps({"version": version, "provincial": group}).encode())
    today = datetime.date.today()
    assert run(packed(whole(today.isoformat())))[:2] == (0, f"speed limits of provincial highways, {today}, 9000 signs\n")
    old = (today - datetime.timedelta(days=61)).isoformat()
    assert "61 days old" in run(packed(whole(old)))[1]
    good = packed(whole(today.isoformat()))
    broken = bytearray(good)
    broken[len(good) // 2] ^= 0xFF
    for raw in (b"", b"<html>", good[:1000], bytes(broken), gzip.compress(b"[]"), gzip.compress(b"{}"), packed(whole(), check.VERSION + 1),
                packed({"count": 1}), packed(whole("2099-01-01"))):
      code, out, why = run(raw)
      assert code == 1 and not out and why and "Traceback" not in why, (raw[:20], why)

  def test_same_as_the_devices(self):
    # what the program takes, read_data does
    raw = gzip.compress(json.dumps({g: {"count": 0} for g in tw_limits.GROUPS} | {"version": check.VERSION, "provincial": whole()}).encode())
    data = tw_limits.read_data(io.BytesIO(raw))
    assert data is not None and copy_problem(data[check.COPY_GROUP], TODAY) is None and check.COPY_GROUP in tw_limits.GROUPS
