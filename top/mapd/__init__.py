import json
import os
import re
import shlex

from openpilot.common.basedir import BASEDIR

MAPD_BIN_DIR = os.path.join(BASEDIR, 'third_party/mapd_pfeiferj')
MAPD_PATH = os.path.join(MAPD_BIN_DIR, 'mapd')

# TOP: the lateral acceleration mapd (v2) takes a curve's speed at (M-TSC's curve speeds), the same for every personality:
# v1.12.0's 2.0 m/s^2 (mapd_manager writes it into mapd's settings). v2's defaults are relaxed 1.9, standard 2.2,
# aggressive 2.4 (aggressive ~10% faster in a curve). M-TSC scales mapd's speeds from it to the learned ones
MAPD_CURVE_LAT_A = 2.0
MAPD_PERSONALITIES = ("relaxed", "standard", "aggressive")


def mapd_curve_lat_a_applied(settings_text: str) -> bool | None:
  """whether mapd runs with MAPD_CURVE_LAT_A, from its mapdExtendedOut.settings (its settings as JSON); None if that
  can't tell (none yet, not its JSON)"""
  try:
    personalities = json.loads(settings_text)["personalities"]
    return all(abs(float(personalities[name]["map_curve_target_lat_a"]) - MAPD_CURVE_LAT_A) < 1e-3 for name in MAPD_PERSONALITIES)
  except (ValueError, TypeError, KeyError, OverflowError):
    return None

# TOP: msgq's reader slots, which size each queue's header. mapd (v2) reads them from /data/openpilot/msgq_repo's
# msgq.h, 15 if it isn't there: another header than openpilot's for the same queue, both reading each other's slots
MSGQ_HEADER = os.path.join(BASEDIR, 'msgq_repo', 'msgq', 'msgq.h')
_NUM_READERS = re.compile(r'^\s*#\s*define\s+NUM_READERS\s+([0-9]+)\b', re.MULTILINE)


def msgq_num_readers(header: str = MSGQ_HEADER) -> int | None:
  """NUM_READERS of this branch's msgq, as mapd parses it; None if it can't be read"""
  try:
    with open(header) as f:
      match = _NUM_READERS.search(f.read())
  except (OSError, UnicodeDecodeError):
    return None
  readers = int(match.group(1)) if match else 0
  return readers if readers > 0 else None


def mapd_command(path: str = MAPD_PATH, header: str = MSGQ_HEADER) -> list[str]:
  """TOP: how manager runs mapd (v2). USE_MSGQ_PREFIX=true: mapd otherwise takes msgq's file names from what's in
  /dev/shm when it starts, the old ones (no msgq_ prefix, 10 MB queues) if no other process had opened a queue yet, and
  then talks to nobody. And msgq's reader slots, from this branch's msgq.h wherever it's installed (mapd only looks in
  /data/openpilot); left to mapd if that can't be read"""
  env = ["USE_MSGQ_PREFIX=true"]
  if (readers := msgq_num_readers(header)) is not None:
    env.append(f"MAPD_MSGQ_QUEUE_SIZE={readers}")
  return ["bash", "-c", f"{' '.join(env)} exec {shlex.quote(path)} > /dev/null 2>&1"]
