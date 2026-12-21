"""
TOP: keep the last crash traceback for the error log in TOP settings.
Upstream dropped system/sentry.py (which wrote these) in 0.11.2.
"""
import os
import re
import traceback
from datetime import datetime

CRASHES_DIR = "/data/community/crashes/"
ERROR_LOG = os.path.join(CRASHES_DIR, "error.txt")
MAX_LOGS = 50  # timestamped logs kept, the newest: a crash loop wrote one every few seconds, without end
# TOP (B-77): the timestamped logs, by time, then process. The seconds alone (as before, still pruned) were one file for
# all the processes that crashed in that second (a common cause): one traceback left
LOG_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}--\d{2}-\d{2}-\d{2})(?:-(\d{6})--(\d+)(?:-(\d+))?)?\.log$")


def _write_log(exc_text: str) -> str:
  """A new timestamped log, never one that's there (another process's, in the same microsecond): its name"""
  base = f"{datetime.now():%Y-%m-%d--%H-%M-%S-%f}--{os.getpid()}"
  for n in range(100):
    name = f"{base}-{n}.log" if n else f"{base}.log"
    try:
      with open(os.path.join(CRASHES_DIR, name), "x") as f:
        f.write(exc_text)
      return name
    except FileExistsError:
      continue
  raise FileExistsError(base)


def save_exception(exc_text: str | None = None) -> None:
  """Writes the traceback being handled (or exc_text) to error.txt and a timestamped log, never raises"""
  try:
    exc_text = exc_text if exc_text is not None else traceback.format_exc()
    os.makedirs(CRASHES_DIR, exist_ok=True)
    name = _write_log(exc_text)
    # error.txt in one step: two processes writing it at once could leave parts of both
    tmp = f"{ERROR_LOG}.{os.getpid()}.tmp"
    with open(tmp, "w") as f:
      f.write(exc_text)
    os.replace(tmp, ERROR_LOG)
    prune(newest=name)
  except Exception:
    pass


def _log_key(m: re.Match) -> tuple[str, int, int, int]:
  return m.group(1), int(m.group(2) or 0), int(m.group(3) or 0), int(m.group(4) or 0)


def prune(keep: int = MAX_LOGS, newest: str | None = None) -> None:
  """Removes all but the newest `keep` timestamped logs (their names sort by time). TOP (B-77): only its own logs, nothing
  else in the folder that ends in .log, and never `newest`, the one just written: after the clock went back its name was
  the oldest, and the crash just saved was the one removed"""
  names = [m.group(0) for m in sorted((m for m in map(LOG_RE.match, os.listdir(CRASHES_DIR)) if m), key=_log_key)]
  if newest in names:
    names.remove(newest)
    keep -= 1
  for f in names[:max(len(names) - max(keep, 0), 0)]:
    try:
      os.remove(os.path.join(CRASHES_DIR, f))
    except OSError:
      pass


def clear() -> None:
  try:
    os.remove(ERROR_LOG)
  except OSError:
    pass
