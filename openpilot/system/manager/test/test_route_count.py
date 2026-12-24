"""TOP: RouteCount kept above the routes on disk at manager start (ensure_route_count_ahead)"""
import errno
import os
import tempfile
from typing import Any, cast

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.manager.helpers import ensure_route_count_ahead as _ensure


def ensure_route_count_ahead(params, log_root: str) -> int | None:
  return _ensure(cast(Any, params), log_root)  # FakeParams for Params


class FakeParams:
  def __init__(self, fail_get: bool = False, fail_put: bool = False, **values):
    self.values, self.fail_get, self.fail_put = values, fail_get, fail_put

  def get(self, key, return_default=False, **kw):
    if self.fail_get:
      raise OSError(errno.EIO, "read failed")
    return self.values.get(key, 0 if return_default else None)

  def put(self, key, value, **kw):
    if self.fail_put:
      raise OSError(errno.ENOSPC, "No space left on device")
    self.values[key] = value


class TestRouteCount(OpenpilotTestCase):
  def setup_method(self):
    self.tmp = tempfile.TemporaryDirectory()
    for name in ("0000002a--0123456789--0", "0000002a--0123456789--1", "00000010--abcdef0123--3", "not-a-route"):
      os.mkdir(os.path.join(self.tmp.name, name))

  def teardown_method(self):
    self.tmp.cleanup()

  def test_raised_above_the_routes_on_disk(self):
    params = FakeParams(RouteCount=5, LastUpdateRouteCount=3)
    assert ensure_route_count_ahead(params, self.tmp.name) == 0x2b
    assert params.values == {"RouteCount": 0x2b, "LastUpdateRouteCount": 3 + 0x2b - 5}  # the difference kept

  def test_already_ahead(self):
    params = FakeParams(RouteCount=0x2b)
    assert ensure_route_count_ahead(params, self.tmp.name) is None
    assert params.values == {"RouteCount": 0x2b}

  def test_no_log_root(self):
    assert ensure_route_count_ahead(FakeParams(), os.path.join(self.tmp.name, "nowhere")) is None

  def test_params_that_fail(self):
    # TOP (B-78): a full or read-only /data went out of manager_init, before any process had started
    for params in (FakeParams(fail_put=True, RouteCount=5), FakeParams(fail_get=True)):
      assert ensure_route_count_ahead(params, self.tmp.name) is None
