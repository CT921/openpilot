"""TOP: opview, the phone app topview's side, is on by default (since 2026-12-31, it was off): it looks for updates and shows how they go"""
import os

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog


def on_once_path(params: Params) -> str:
  """beside the params, not one of them: a new param is only there after a build, and this went into a release that was built already"""
  return params.get_param_path().rstrip("/") + "_opview_on_once"


def opview_on_once(params: Params) -> None:
  """Before manager stores the defaults. It does at its first start, so a device that had TOP before has the old one, off, which looks as
  if the driver had turned it off: turned on for once. Off after that is the driver's, and stays"""
  done = os.path.exists(on_once_path(params))
  if params.get("dp_dev_opview") is None or (not done and not params.get_bool("dp_dev_opview")):
    # that one was off by default too in early versions: nobody else on the Wi-Fi gets to see the live view by this
    params.put_bool("OpviewStreamPairing", True, block=True)
    params.put_bool("dp_dev_opview", True, block=True)
  if not done:
    try:
      with open(on_once_path(params), "w"):
        pass
    except OSError:  # on again at the next start then, better than no openpilot
      cloudlog.exception("couldn't note that opview was turned on")
