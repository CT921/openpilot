"""
TOP: keep the last crash traceback for the error log in TOP settings.
Upstream dropped system/sentry.py (which wrote these) in 0.11.2.
"""
import os
import traceback
from datetime import datetime

CRASHES_DIR = "/data/community/crashes/"
ERROR_LOG = os.path.join(CRASHES_DIR, "error.txt")
MAX_LOGS = 50  # timestamped logs kept, the newest: a crash loop wrote one every few seconds, without end


def save_exception(exc_text: str | None = None) -> None:
  """Writes the traceback being handled (or exc_text) to error.txt and a timestamped log, never raises"""
  try:
    exc_text = exc_text if exc_text is not None else traceback.format_exc()
    os.makedirs(CRASHES_DIR, exist_ok=True)
    for path in (os.path.join(CRASHES_DIR, datetime.now().strftime("%Y-%m-%d--%H-%M-%S.log")), ERROR_LOG):
      with open(path, "w") as f:
        f.write(exc_text)
    prune()
  except Exception:
    pass


def prune(keep: int = MAX_LOGS) -> None:
  """Removes all but the newest `keep` timestamped logs (their names sort by time)"""
  logs = sorted(f for f in os.listdir(CRASHES_DIR) if f.endswith(".log"))
  for f in logs[:max(len(logs) - keep, 0)]:
    try:
      os.remove(os.path.join(CRASHES_DIR, f))
    except OSError:
      pass


def clear() -> None:
  try:
    os.remove(ERROR_LOG)
  except OSError:
    pass
