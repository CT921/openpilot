"""
TOP settings shared by the comma 3/3X (selfdrive/ui/layouts) and comma four (selfdrive/ui/mici) UIs:
toggle list, forced car model list and the side effects of some toggles. No UI code here.
"""
import html
import math
import os
from collections.abc import Callable
import subprocess
import time

from openpilot.common.basedir import BASEDIR
from openpilot.top.system import crash_log
from openpilot.common.params import Params
from openpilot.top.selfdrive.controls.lib.curve_speed.learner import PARAM_LEARNED as CURVE_SPEED_LEARNED, learned_progress
from openpilot.common.swaglog import cloudlog
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.top.system.opview_api import ssh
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
           "steer it back toward the lane centre. Lets go while the model moves over to go around something. " +
           "Only from 45 km/h (full from 60 km/h) in normal-width lanes: " +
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
  ("CurveSpeedLearning", tr_noop("Learn Turn Speeds"),
   tr_noop("Vision and Map Based Turn Control take curves at the lateral acceleration you do, learned for how sharp the curve " +
           "is, instead of the same 2.0 m/s² for all. Learned while you control the speed in a curve (openpilot not, Lateral " +
           "Controls Always On steering alone, or the gas or brake pressed), with no car ahead and no blinker; and from the gas " +
           "(faster) or the brake (slower) pressed while turn control slows down for a curve. Nothing changes until it has " +
           "learned, and a curve is taken at most 14% faster than before (2.6 m/s²), only where you took such curves faster. " +
           "What it learned fades back over about 1000 km driven (half every 200 km) unless you take such curves again. " +
           "Curves you take slower than that are learned up to about 7% faster than you take them, still slower than before. " +
           "It doesn't know rain or night: reset it or turn it off if it learned on dry roads. Turning it off keeps what it learned."),
   "road.png"),
  ("fleetmanager", tr_noop("Enable Local File Server"),
   tr_noop("This will allow you to play or download openpilot driving record files through your browser.\n" +
           "Use web interface to control it: http://[device_ip]:8082\n" +
           "Internet access from mobile phone (tethering) is required.\n" +
           "Whole drives, full resolution videos and rlogs only with the car off."),
   "road.png"),
  ("FleetManagerPairing", tr_noop("Pairing Code for the Local File Server"),
   tr_noop("Ask for the pairing code before showing drives, rlogs and error logs in a browser, once for each phone or computer. " +
           "Scanning the QR code under Device, Navigation & DashCam needs no code. " +
           "Turned off, anyone on the same Wi-Fi network can watch and download every drive."),
   "road.png"),
  ("dp_dev_opview", tr_noop("Enable opview"),
   tr_noop("Stream the road camera and driving display to the opview app (Android, github.com/ct921/opview) " +
           "on a phone on the same Wi-Fi network as the device, such as the phone's hotspot. Uses extra CPU while driving."),
   "road.png"),
  ("OpviewStreamPairing", tr_noop("Pairing Code for the opview Live View"),
   tr_noop("The opview live view needs the pairing code too. " +
           "An older app doesn't send it and shows no live view. Update the app, or turn this off. " +
           "Turned off, anyone on the same Wi-Fi network can see the road, what the car is doing and the route's next turn."),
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
   tr_noop("Read blind spot status directly from the blind spot sensors, for Toyota and Lexus vehicles that have them " +
           "but don't report it to openpilot. Not needed if blind spot warnings already work. " +
           "Works above 11 km/h (7 mph)."),
   "road.png"),
  ("ReverseAccChange", tr_noop("ACC +/-: Long Press Reverse"),
   tr_noop("Change the ACC +/- buttons behavior with cruise speed change in openpilot.\n" +
           "Disabled (Stock): Short = 1, Long = 5.\nEnabled: Short and Long = 5."),
   "acc_change.png"),
]

# TOP: right after Learn Turn Speeds: how much it learned, and forgetting it (offroad: plannerd keeps it while it runs)
CURVE_SPEED_RESET = "CurveSpeedReset"  # not a param: the settings' button
# TOP: options of another setting, right after it: only there while that one is on (comma 3/3X, comma four, the opview app)
SUB_SETTINGS = {CURVE_SPEED_RESET: "CurveSpeedLearning", "FleetManagerPairing": "fleetmanager", "OpviewStreamPairing": "dp_dev_opview"}
CURVE_SPEED_RESET_TITLE = tr_noop("Learned Turn Speeds")
CURVE_SPEED_RESET_DESC = tr_noop("How much Learn Turn Speeds has learned. Reset forgets it: curves at 2.0 m/s² again until it " +
                                 "learns. Only with the car off.")
CURVE_SPEED_RESET_BUTTON = tr_noop("RESET")
CURVE_SPEED_RESET_CONFIRM = tr_noop("Forget the learned turn speeds?")
CURVE_SPEED_RESET_CONFIRM_BUTTON = tr_noop("Reset")


def curve_speed_progress_text(params: Params) -> str:
  """what Learn Turn Speeds learned, in %; "-" when what was saved can't be read (reset clears it)"""
  try:
    progress = learned_progress(params.get(CURVE_SPEED_LEARNED))
  except Exception:
    progress = None
  return "-" if progress is None else f"{progress:.0f}%"


def reset_curve_speed(params: Params) -> None:
  params.remove(CURVE_SPEED_LEARNED)


# TOP: on the navigation maps panel (OSM, osm.py), first: param, title, description, icon. Turning it on turns opview on too
# (the topview app sets destinations through it; its pairing code follows the description), kept on while it's on
NAVIGATION_TOGGLE = (
  "NavigationEnabled", tr_noop("Navigation (alpha)"),
  tr_noop("Turn-by-turn directions and a route map on the driving screen. Set the destination on the phone at " +
          "http://[device IP]:8082/nav (same Wi-Fi; it asks for the pairing code below), from the topview app (share a place " +
          "from Google Maps to it), or from comma connect. Without comma prime, enter your own Mapbox token on that page. " +
          "Turns opview on and keeps it on while navigation is on; turning navigation off leaves opview on (turn it off in TOP " +
          "settings). Display only, unless the navigation turn options below are on."),
  "road.png")

# TOP: navigation for driving (top/selfdrive/navigation/nav_control.py, as StarPilot's), right after navigation on the maps
# panels: N-TSC lowers the cruise speed for the route's turns (plannerd), navigation turns ask the model to turn (modeld)
NAV_DRIVING_TOGGLES = (
  ("SmartCruiseControlNav", tr_noop("Navigation Based Turn Control"),
   tr_noop("Slow down for the navigation route's turns ahead: 23 km/h for a left or right turn, 16 km/h for a sharp one, 8 km/h " +
           "for a U-turn and 19 km/h for a roundabout, braking gently from far enough before. Needs navigation with a destination, " +
           "a GPS fix (not in a tunnel) and openpilot controlling the speed; the gas pedal overrides it. Shows N-TSC on the " +
           "driving screen."),
   "road.png"),
  ("NavTurnDesire", tr_noop("Navigation Turns"),
   tr_noop("Shortly before a left or right turn of the navigation route, below 50 km/h, turning on the matching blinker asks the " +
           "driving model to make the turn. Not with a car in the blind spot on that side, nor while the car stops first (a red " +
           "light): once it moves off again. Needs a GPS fix. How well it turns depends on the driving model: keep your hands on " +
           "the wheel and try it slowly first."),
   "road.png"),
)

# TOP: the comma 3/3X's map panel without a destination too (navmapd runs for it, navigation off too), in the maps
# settings after navigation's options
MAP_ALWAYS_ON_TOGGLE = (
  "MapAlwaysOn", tr_noop("Map Always On"),
  tr_noop("Shows the map on the right of the driving screen without a destination too; navigation doesn't need to be on. " +
          "Double tap the right third of the driving screen to hide or show it: it stays that way for the next drive, and " +
          "setting a destination shows it again. Needs a GPS fix and a map: Mapbox (comma prime or your own token, with " +
          "internet) or the offline maps downloaded here. comma 3/3X only."),
  "road.png")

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
  if param == "NavigationEnabled" and state:
    # destinations come from the phone through opview (topview), so navigation turns it on (opview_locked keeps it on)
    params.put_bool("dp_dev_opview", True, block=block)
  if param in DISENGAGED_ONLY:
    # restart onroad, so the change applies now (offroad it only holds off going onroad for a moment)
    params.put_bool("OnroadCycleRequested", True, block=block)


OPVIEW_PAIRING_TEXT = tr_noop("Pairing code for settings and drives in the opview app: {}")


FLEETMANAGER_PAIRING_TEXT = tr_noop("Pairing code: {}")
PAIRING_READ_S = 1.0

# TOP: a new pairing code (pairing.reset_pairing_code), on both UIs
PAIRING_RESET_TITLE = tr_noop("Reset Pairing Code")
PAIRING_RESET_DESC = tr_noop("Make a new pairing code, when someone who shouldn't have it has seen the old one. " +
                             "Every phone has to enter the new one: in the opview app, and on the device's web pages.")
PAIRING_RESET_CONFIRM = tr_noop("Make a new pairing code? Every phone has to enter it again.")

# TOP: a phone's own SSH key (opview_api/ssh.py), on both UIs: there while one waits to be allowed, or was
PHONE_SSH_TITLE = tr_noop("SSH from the Phone")
PHONE_SSH_REQUEST_DESC = tr_noop("{} wants to use SSH: a terminal and all of the device's files. " +
                                 "Allow it only if the topview app shows this code: {}. It turns SSH on.")
PHONE_SSH_REQUEST_CONFIRM = tr_noop("Allow SSH for {}?\n\nThe topview app has to show this code:\n{}")
PHONE_SSH_ALLOWED_DESC = tr_noop("These phones can use SSH with the topview app: {}")
PHONE_SSH_REMOVE_CONFIRM = tr_noop("Remove SSH for all phones? GitHub keys stay.\n\nOpen connections may last until a restart.")
PHONE_SSH_ENDED = tr_noop("This phone isn't asking for SSH any more. Ask for it again in the topview app.")
PHONE_SSH_ALLOW = tr_noop("ALLOW")
PHONE_SSH_REMOVE = tr_noop("REMOVE")


class PhoneSsh:
  """what there's to do for it, read once a second, not every frame"""

  def __init__(self, params: Params):
    self._params = params
    self._read_at = -math.inf
    self.request: dict | None = None
    self.phones: list[str] = []

  def update(self, now: float | None = None) -> None:
    now = time.monotonic() if now is None else now
    if now - self._read_at >= PAIRING_READ_S:
      self._read_at = now
      self.request = ssh.pending(self._params)
      self.phones = [" ".join(line.split()[3:]) or ssh.PHONE for line in ssh.phone_keys(self._params)]

  @property
  def shown(self) -> bool:
    return self.request is not None or bool(self.phones)

  @property
  def code(self) -> str:
    return ssh.check_code(self.request["key"]) if self.request is not None else ""

  def button(self) -> str:
    return tr(PHONE_SSH_ALLOW if self.request is not None else PHONE_SSH_REMOVE)

  def description(self) -> str:
    if self.request is not None:
      return tr(PHONE_SSH_REQUEST_DESC).format(self.request["name"], self.code)
    return tr(PHONE_SSH_ALLOWED_DESC).format(", ".join(self.phones))

  def allow(self, request: dict) -> bool:
    """the one that was on the screen. False if it doesn't wait any more: PHONE_SSH_ENDED then"""
    self._read_at = -math.inf
    return ssh.allow(self._params, request["key"])

  def remove(self) -> None:
    ssh.remove_phone_keys(self._params)
    self._read_at = -math.inf


def opview_description(params: Params, desc: str, code_text: str = OPVIEW_PAIRING_TEXT) -> Callable[[], str]:
  """opview toggle description with the pairing code the app asks for (read once a second, not every frame: it can be reset)"""
  code, read_at = "", -math.inf

  def text() -> str:
    nonlocal code, read_at
    now = time.monotonic()
    if now - read_at >= PAIRING_READ_S:
      code, read_at = pairing_code(params), now
    return tr(desc) + "\n\n" + tr(code_text).format(code)
  return text


def opview_locked(navigation_enabled: bool) -> bool:
  """opview can't be turned off while navigation is on (NAVIGATION_TOGGLE)"""
  return navigation_enabled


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
