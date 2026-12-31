"""TOP: a provincial group as a whole one is (tw_limits/check.py), for tests"""
import copy
from typing import Any

M_PER_DEG = 111_320.
_ROADS = {
  f"台{n}": {"line": [[[m, round((22.5 + m / M_PER_DEG) * 1e6), 120_300_000 + n * 10_000] for m in range(0, 80_001, 8000)]],
            "up": [[m, 50 + m // 1000 % 3 * 10, 0] for m in range(500, 80_000, 1000)],
            "down": [[m, 60, 70 if m % 5000 == 500 else 0] for m in range(79_500, 0, -1000)]}
  for n in range(1, 71)
}


def whole(date: Any = "2026-12-05", count: int = 9000, **roads) -> dict:
  """70 roads, 160 limits on each"""
  return {"count": count, "date": date, "routes": copy.deepcopy(_ROADS) | roads}
