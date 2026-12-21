"""
TOP settings shared by the comma 3/3X (selfdrive/ui/layouts) and comma four (selfdrive/ui/mici) UIs:
toggle list, forced car model list and the side effects of some toggles. No UI code here.
"""
import html
import os
from collections.abc import Callable
import subprocess

from openpilot.common.basedir import BASEDIR
from openpilot.top.system import crash_log
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.top.system.opview_api.pairing import pairing_code
from openpilot.top.selfdrive.modeld.driving_models import ACTIVE_PARAM, ACTIVE_STOCK, SELECTED_PARAM, STATUS_PARAM, DrivingModel, \
  load_manifest, retry_given_up, selected_model

CARS_DIR = os.path.join(BASEDIR, "openpilot", "selfdrive", "car", "top_tmp")
ALL_CARS_FILE = os.path.join(CARS_DIR, "AllCars")
CARS_FILE = os.path.join(CARS_DIR, "Cars")
NOT_SELECTED = "[-Not selected-]"
# TOP (F-14): launch_env.sh reads CarModel into FINGERPRINT when the device starts, so a change applies after a reboot
CAR_MODEL_DESC = tr_noop("Force a car model instead of fingerprinting. Select [-Not selected-] to go back to automatic detection. " +
                         "Reboot the device to apply.")

# param, title, description, icon
TOP_TOGGLES: list[tuple[str, str, str, str]] = [
  ("QuietDrive", tr_noop("Quiet Drive"),
   tr_noop("Mute the engage and disengage sounds, also when the car's cruise control turns openpilot off. " +
           "Alerts are still shown, and warnings, prompts and the brake hold sound still play. Can be changed while driving."),
   "mute.png"),
  ("OnroadScreenOff", tr_noop("Driving Screen Off"),
   tr_noop("Turn the device screen off while driving to protect the OLED panel. " +
           "A touch lights it for a few seconds, and it lights up while an alert that needs your attention is shown."),
   "metric.png"),
  ("dp_atl", tr_noop("Lateral Controls Always On"),
   tr_noop("Lateral control will always be on and will not be interrupted by braking."),
   "road.png"),
  ("NNFF", tr_noop("NNFF Torque Control"),
   tr_noop("Use Twilsonco's Neural Network Feedforward torque system for more precise lateral control.\n" +
           "Changing this setting will restart openpilot."),
   "road.png"),
  ("DisableLateralLagLearning", tr_noop("Disable Steering Delay Learning"),
   tr_noop("Keep the fixed default steering delay instead of learning the delay of the car while driving. " +
           "Turn on for cars whose steering wheel sticks: the learned delay comes out too long and the steering can wobble.\n" +
           "Always on with NNFF Torque Control, which uses the fixed delay. Changing this setting will restart openpilot."),
   "road.png"),
  ("LaneCentering", tr_noop("Lane Centering Correction"),
   tr_noop("When the driving model keeps the car off the middle of a marked lane, cutting curves or hugging a line, " +
           "steer it back toward the lane centre. Only from 45 km/h (full from 60 km/h) in normal-width lanes: " +
           "off in alleys and slow streets, during lane changes, while you steer and where the lane lines are faint. " +
           "Changing this setting will restart openpilot."),
   "road.png"),
  ("topsng", tr_noop("Stop And Go"),
   tr_noop("Enabled the Stop And Go feature and get auto hold."),
   "road.png"),
  ("sng_e2e", tr_noop("Enable Experiment Mode In SNG"),
   tr_noop("When vehicle is stopped, enable experiment mode to prevent radar misjudgment of other moving vehicles " +
           "that could cause continuous forward sliding."),
   "road.png"),
  ("ToyotaTune", tr_noop("TSS-P Longitudinal Tuning"),
   tr_noop("Using the longitudinal tuning can improve the smoothness on Toyota TSS-P models when equipped with SDSU for longitudinal control."),
   "road.png"),
  ("Dynamic_Follow", tr_noop("Dynamic Distance Adjustment"),
   tr_noop("The distance to the lead car will no longer be a fixed reaction time, " +
           "but will be dynamically adjusted based on the speed of the vehicle."),
   "road.png"),
  ("SmoothStops", tr_noop("Smooth Stops"),
   tr_noop("Eases off the brake in the final moments of a stop for a gentle landing. " +
           "Planned braking is never softened. Requires openpilot longitudinal control. " +
           "Below about 14 km/h (9 mph), a car seen by the radar alone, not yet by the camera, is braked for once the radar " +
           "has tracked it for 1 second."),
   "road.png"),
  ("NudgelessLaneChange", tr_noop("Blinker Lane Change"),
   tr_noop("Change lanes without the need to nudge the steering wheel first.\n" +
           "Disabled: Need to nudge the steering wheel to change lanes.\n" +
           "Enabled: The lane change starts on its own 0.5 s after the blinker, once per blinker, and waits while the " +
           "blind spot monitor (on cars with one) sees a car there, or Edge Detection During Lane Changes a road edge. " +
           "Neither is checked again once the lane change has started.\n" +
           "Speed limit: above 20 mph (32 km/h), with Lateral Controls Always On above 40 mph (64 km/h)."),
   "lane.png"),
  ("road_edge_detection", tr_noop("Edge Detection During Lane Changes"),
   tr_noop("When the system detects obstacles at the vehicle's edge, lane change assist functionality will be temporarily suspended.\n" +
           "NOTE: This will show 'Car Detected in Blindspot' warning."),
   "lane.png"),
  ("SmartCruiseControlVision", tr_noop("Vision Based Turn Control"),
   tr_noop("Use vision path predictions to estimate the appropriate speed to drive through turns ahead."),
   "road.png"),
  ("SmartCruiseControlMap", tr_noop("Map Based Turn Control"),
   tr_noop("Use map data to estimate the appropriate speed to drive through turns ahead."),
   "road.png"),
  ("fleetmanager", tr_noop("Enable Local File Server"),
   tr_noop("This will allow you to play or download openpilot driving record files through your browser.\n" +
           "Use web interface to control it: http://[device_ip]:8082\n" +
           "Internet access from mobile phone (tethering) is required."),
   "road.png"),
  ("dp_dev_opview", tr_noop("Enable opview"),
   tr_noop("Stream the road camera and driving display to the opview app (Android, github.com/ct921/opview) " +
           "on a phone on the same Wi-Fi network as the device, such as the phone's hotspot. Uses extra CPU while driving."),
   "road.png"),
  ("toyota_stock_long", tr_noop("Use Toyota Stock Longitudinal Control"),
   tr_noop("Enable to use Toyota's stock longitudinal control."),
   "road.png"),
  ("ToyotaDriveMode", tr_noop("Enable Toyota Drive Mode Button"),
   tr_noop("TOP will link the Acceleration Personality to the car's physical drive mode selector.\n" +
           "Changing this setting will restart openpilot."),
   "road.png"),
  ("toyotaautolock", tr_noop("Enable Door Auto Lock"),
   tr_noop("Enabled this to lock doors when drive above 25 km/h. Only work on some Toyota vehicles."),
   "road.png"),
  ("toyotaautounlock", tr_noop("Enable Door Auto Unlock"),
   tr_noop("Enabled this to unlock doors when shift to gear P. Only work on some Toyota vehicles."),
   "road.png"),
  ("AleSato_AutomaticBrakeHold", tr_noop("Automatic Brake Hold"),
   tr_noop("Activates the car's brakes after 1 seconds stopped. (Only support on Toyota TSS2 Hybrid vehicles)"),
   "road.png"),
  ("toyota_bsm", tr_noop("Fix Toyota BSM Signal"),
   tr_noop("Enhance BSM function for some Toyota vehicles that openpilot currently does not support."),
   "road.png"),
  ("ReverseAccChange", tr_noop("ACC +/-: Long Press Reverse"),
   tr_noop("Change the ACC +/- buttons behavior with cruise speed change in openpilot.\n" +
           "Disabled (Stock): Short = 1, Long = 5.\nEnabled: Short and Long = 5."),
   "acc_change.png"),
]

# can't be changed while openpilot steers (restart_locked): flipping these restarts openpilot. NNFF swaps the lateral controller; the others are
# read once when openpilot starts (card, controlsd, plannerd, modeld, radard), so without a restart a change onroad did
# nothing until the next drive (TOP)
DISENGAGED_ONLY = {"NNFF", "dp_atl", "LaneCentering", "DisableLateralLagLearning", "topsng", "sng_e2e", "ToyotaTune",
                   "Dynamic_Follow", "SmoothStops", "NudgelessLaneChange", "road_edge_detection", "toyota_stock_long",
                   "ToyotaDriveMode", "toyotaautolock", "toyotaautounlock", "AleSato_AutomaticBrakeHold", "toyota_bsm",
                   "ReverseAccChange"}


def _write_all_cars() -> None:
  """TOP (B-75): as launch_chffrplus.sh's update_car_list, written next to AllCars and moved in only with a list. Written in
  place, a run that failed left an empty AllCars, which was never written again here (it was there), and no cars"""
  tmp = ALL_CARS_FILE + ".tmp"
  try:
    with open(tmp, "w") as f:
      subprocess.run(["python3", "opendbc_repo/opendbc/car/fingerprints.py"], cwd=BASEDIR, stdout=f, timeout=30, check=True)
    if os.path.getsize(tmp) == 0:
      raise RuntimeError("fingerprints.py listed no cars")
    os.replace(tmp, ALL_CARS_FILE)
  finally:
    if os.path.exists(tmp):
      os.remove(tmp)


def load_car_list() -> list[str]:
  """Same files the Qt panel used: launch_chffrplus.sh writes AllCars, force_car_recognition.py turns it into Cars."""
  if not os.path.isfile(CARS_FILE):
    try:
      os.makedirs(CARS_DIR, exist_ok=True)
      if not os.path.isfile(ALL_CARS_FILE) or os.path.getsize(ALL_CARS_FILE) == 0:
        _write_all_cars()
      subprocess.run(["python3", "force_car_recognition.py"], cwd=BASEDIR, timeout=30, check=True)
    except Exception:
      cloudlog.exception("top: failed to generate the car list")

  try:
    with open(CARS_FILE) as f:
      return [line.strip() for line in f if line.strip()]
  except OSError:
    return []


def restart_locked(engaged: bool, alka_active: bool) -> bool:
  """TOP: no restart toggle while openpilot steers, engaged or with ALKA alone (not engaged): the restart would drop the
  steering mid drive"""
  return engaged or alka_active


def apply_toggle(params: Params, param: str, state: bool, block: bool = False) -> None:
  """Write a TOP toggle and run its side effects. block: wait for the writes (off the UI thread, e.g. the opview API)"""
  params.put_bool(param, state, block=block)
  if param == "NNFF":
    # the learned torque / delay belong to the other controller, relearn
    params.remove("LiveTorqueParameters")
    params.remove("LiveDelay")
    if state:
      params.put_bool("DisableLateralLagLearning", True, block=block)
  if param in DISENGAGED_ONLY:
    # restart onroad, so the change applies now (offroad it only holds off going onroad for a moment)
    params.put_bool("OnroadCycleRequested", True, block=block)


OPVIEW_PAIRING_TEXT = tr_noop("Pairing code for settings and drives in the opview app: {}")


def opview_description(params: Params, desc: str) -> Callable[[], str]:
  """opview toggle description with the pairing code the app asks for (read once, not every frame)"""
  code: list[str] = []

  def text() -> str:
    if not code:
      code.append(pairing_code(params))
    return tr(desc) + "\n\n" + tr(OPVIEW_PAIRING_TEXT).format(code[0])
  return text


def lag_learning_locked(params: Params) -> bool:
  """NNFF always runs on a fixed steering delay, so delay learning is forced off while NNFF is on."""
  return bool(params.get_bool("NNFF"))


# *** driving model (top/selfdrive/modeld) ***

STOCK_MODEL = tr_noop("Stock Model")
DRIVING_MODEL_DESC = tr_noop("Pick the model openpilot drives with. Another model is downloaded over Wi-Fi and compiled on the device, " +
                             "which takes a few minutes and pauses while openpilot is engaged. " +
                             "openpilot then restarts to load it once the car is stopped and openpilot isn't engaged. " +
                             "If it doesn't load, openpilot keeps the stock model.")


def driving_model_options(params: Params) -> list[tuple[str, str, DrivingModel | None]]:
  """(id, name, list entry) to pick from: the stock model, the list, and the current pick if it left the list."""
  models = load_manifest(params)
  picked = selected_model(params)
  if picked is not None and all(m.id != picked.id for m in models):
    models.append(picked)
  # TOP (B-69): one option a name: the tici dialog gives back the name. A pick that left the list, named as one in it (or
  # as the stock model), was two of the same name, and picking it took the other: its id after its name tells them apart
  options: list[tuple[str, str, DrivingModel | None]] = []
  names: set[str] = set()
  for model_id, name, model in [(ACTIVE_STOCK, tr(STOCK_MODEL), None)] + [(m.id, m.name, m) for m in models]:
    while name in names:
      name = f"{name} ({model_id})"
    names.add(name)
    options.append((model_id, name, model))
  return options


def driving_model_html(text: str) -> str:
  """TOP (B-68): driving_model_texts' description for the tici panel, which renders HTML: the list's description and
  model_manager's error as text, not markup, newlines as <br>"""
  return html.escape(text).replace("\n", "<br>")


def pick_driving_model(params: Params, model: DrivingModel | None) -> None:
  if model is None:
    params.remove(SELECTED_PARAM)
  else:
    retry_given_up(model)  # TOP: picked again (the same one too) after modeld gave up on it: tried once more
    params.put(SELECTED_PARAM, model.to_dict())


def driving_model_texts(params: Params) -> tuple[str, str, str]:
  """(picked id, short status for the button, description). Reads params: call it a few times a second, not every frame."""
  picked = selected_model(params)
  picked_id, name = (picked.id, picked.name) if picked is not None else (ACTIVE_STOCK, tr(STOCK_MODEL))
  try:
    status = params.get(STATUS_PARAM) or {}
  except Exception:
    status = {}
  if status.get("id") != picked_id:
    status = {}
  state = str(status.get("state", ""))
  short = {
    "waiting_network": tr("Waiting for Wi-Fi"),
    "downloading": tr("Downloading {}%").format(status.get("progress", 0)),
    "compiling": tr("Compiling"),
    "paused": tr("Paused While Engaged"),
    "failed": tr("Failed"),
    "given_up": tr("Failed"),
    "compile_failed": tr("Failed"),
  }.get(state, name)

  lines = [tr(DRIVING_MODEL_DESC)]
  active = params.get(ACTIVE_PARAM)
  if active:
    active_name = tr(STOCK_MODEL) if active == ACTIVE_STOCK else next((n for i, n, _ in driving_model_options(params) if i == active), active)
    lines.append(tr("Driving with: {}").format(active_name))
  if state == "failed":
    lines.append(tr("Failed, trying again later: {}").format(status.get("error", "")))
  elif state == "given_up":  # TOP: modeld gave up on it, not tried again until it's picked again (retry_given_up)
    lines.append(tr("It failed in openpilot twice and isn't loaded again. Pick it again to retry."))
  elif state == "compile_failed":  # TOP: its compile failed twice, not compiled again until it's picked again
    lines.append(tr("It failed to compile twice and isn't compiled again. Pick it again to retry."))
  if picked is not None and picked.description:
    lines.append(picked.description)
  return picked_id, short, "\n\n".join(lines)


# *** device / software actions ***

ERROR_LOG_PATH = crash_log.ERROR_LOG
FLASH_PANDA_LOG = "/data/flash_panda.log"


def read_error_log() -> str:
  """Last crash traceback, empty if there is none."""
  try:
    with open(ERROR_LOG_PATH, encoding="utf-8", errors="replace") as f:
      return f.read().strip()
  except OSError:
    return ""


def error_log_html(text: str) -> str:
  # the HTML renderer keeps unknown tags like <module> as text, only line breaks need converting
  return "<p>" + "<br>".join(text.splitlines()) + "</p>"


def run_flash_panda() -> bool:
  """Reflash the panda through pandad (top/system/flash_panda.py). Blocking, run it in a thread."""
  try:
    with open(FLASH_PANDA_LOG, "w") as log_file:
      ret = subprocess.call(["python3", "top/system/flash_panda.py"], cwd=BASEDIR, stdout=log_file, stderr=subprocess.STDOUT)
  except Exception:
    cloudlog.exception("flash panda failed")
    ret = -1
  return ret == 0
