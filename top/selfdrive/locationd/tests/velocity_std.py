#!/usr/bin/env python3
"""How far liveLocationKalman's velocityDevice is off the car's speed, by its std: what VALID_VEL_STD (locationd.cc) is from.

  python3 top/selfdrive/locationd/tests/velocity_std.py RLOG_OR_ROUTE...

Each liveLocationKalman against the carState before it: |norm(velocityDevice.value) - vEgo|, in bins of norm(velocityDevice.std).
7 trips of a Prius v (a comma three and a 3X, around Taipei, 52 segments, 60856 messages):

  std (m/s)   messages   median   95 %    max
  0 - 0.5        55253     0.12   0.77   6.78
  0.5 - 1         2869     0.28   0.94   2.63
  1 - 2            240     0.26   0.98   1.00
  2 - 5             21     0.24   0.72   0.74
  5 -             2473    14.66  18.69  19.00

So any limit from 1 to 5 tells a filter that hasn't started from one that has, and none tells the few seconds after a first fix, when
it's wrong with a small std (the 6.78): those are told by the car's own speed (VALID_VEL_CAR_DIFF).
3 more (102 segments, 118518 messages, up to 93 km/h) had none over 2 with a std under it, nor in three tunnels of 67, 67 and 16 s
(1650, 1640 and 390 m): its std up to 1.01 there, 1.1 off at most.
"""
import sys
from itertools import pairwise

import numpy as np

from openpilot.tools.lib.logreader import LogReader

BINS = (0., 0.5, 1., 2., 5., np.inf)  # m/s


def offs(msgs) -> tuple[np.ndarray, np.ndarray]:
  """(norm of the std, how far off) of every message"""
  v_ego, rows = None, []
  for msg in msgs:
    which = msg.which()
    if which == 'carState':
      v_ego = abs(msg.carState.vEgo)  # as locationd takes it: some cars' is below 0 reversing
    elif which == 'liveLocationKalman' and v_ego is not None:
      velocity = msg.liveLocationKalman.velocityDevice
      rows.append((np.linalg.norm(velocity.std), abs(np.linalg.norm(velocity.value) - v_ego)))
  std, off = np.array(rows, dtype=float).reshape(-1, 2).T
  return std, off


def main(paths: list[str]) -> None:
  std, off = (np.concatenate(x) for x in zip(*(offs(LogReader(path)) for path in paths), strict=True))
  print(f"{len(std)} messages\nstd (m/s)   messages  off carState's speed (m/s): median    95 %     max")
  for low, high in pairwise(BINS):
    here = off[(std >= low) & (std < high)]
    numbers = " ".join(f"{x:7.2f}" for x in (*np.percentile(here, (50, 95)), here.max())) if len(here) else ""
    print(f"{low:3g} - {high:<4g} {len(here):9d}                                    {numbers}")


if __name__ == "__main__":
  main(sys.argv[1:])
