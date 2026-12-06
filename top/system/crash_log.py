"""
TOP: keep the last crash traceback for the error log in TOP settings.
Upstream dropped system/sentry.py (which wrote these) in 0.11.2.
"""
import os
import traceback
from datetime import datetime

CRASHES_DIR = "/data/community/crashes/"
ERROR_LOG = os.path.join(CRASHES_DIR, "error.txt")


def save_exception(exc_text: str | None = None) -> None:
  """Writes the traceback being handled (or exc_text) to error.txt and a timestamped log, never raises"""
  try:
    exc_text = exc_text if exc_text is not None else traceback.format_exc()
    os.makedirs(CRASHES_DIR, exist_ok=True)
    for path in (os.path.join(CRASHES_DIR, datetime.now().strftime("%Y-%m-%d--%H-%M-%S.log")), ERROR_LOG):
      with open(path, "w") as f:
        f.write(exc_text)
  except Exception:
    pass


def clear() -> None:
  try:
    os.remove(ERROR_LOG)
  except OSError:
    pass
