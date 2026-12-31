import functools
import os
import operator
import platform

from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.common.hardware import HARDWARE, PC, COMMA_HARDWARE
from openpilot.system.manager.process import PythonProcess, NativeProcess, DaemonProcess
from openpilot.common.hardware.hw import Paths
from openpilot.top.mapd import MAPD_PATH, mapd_command

WEBCAM = os.getenv("USE_WEBCAM") is not None
LITE = os.getenv("LITE") is not None  # comma three without the driver camera and modem

def driverview(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started or params.get_bool("IsDriverViewEnabled")

def notcar(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and CP.notCar

def iscar(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and not CP.notCar

def logging(started: bool, params: Params, CP: car.CarParams) -> bool:
  run = (not CP.notCar) or not params.get_bool("DisableLogging")
  return started and run

def ublox_available() -> bool:
  return os.path.exists('/dev/ttyHS0') and not os.path.exists('/persist/comma/use-quectel-gps')

def ublox(started: bool, params: Params, CP: car.CarParams) -> bool:
  use_ublox = ublox_available()
  if use_ublox != params.get_bool("UbloxAvailable"):
    params.put_bool("UbloxAvailable", use_ublox, block=True)
  return started and use_ublox

def joystick(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and params.get_bool("JoystickDebugMode")

def not_joystick(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and not params.get_bool("JoystickDebugMode")

def long_maneuver(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and params.get_bool("LongitudinalManeuverMode")

def lat_maneuver(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and params.get_bool("LateralManeuverMode")

def not_long_maneuver(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and not params.get_bool("LongitudinalManeuverMode")

def qcomgps(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and not ublox_available()

def always_run(started: bool, params: Params, CP: car.CarParams) -> bool:
  return True

def only_onroad(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started

def navigation(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and params.get_bool("NavigationEnabled")

@functools.cache
def big_ui_device() -> bool:
  return PC or HARDWARE.get_device_type() in ('tici', 'tizi')

def mici_navigation(started: bool, params: Params, CP: car.CarParams) -> bool:
  # TOP: mapsd's map is the comma four's panel. The comma 3/3X's is navmapd's, and no driving model reads mapsd's: it drew for
  # nobody there, half a core of it with a route
  return navigation(started, params, CP) and HARDWARE.get_device_type() not in ('tici', 'tizi')

def navigation_panel(started: bool, params: Params, CP: car.CarParams) -> bool:
  # TOP: navmapd draws the map of the comma 3/3X's navigation panel (top_navigation.py); the comma four's UI has its own.
  # With navigation, or the map always on (MapAlwaysOn: the panel without a destination, navigation off too)
  return started and (params.get_bool("NavigationEnabled") or params.get_bool("MapAlwaysOn")) and big_ui_device()

def freeway_traffic(started: bool, params: Params, CP: car.CarParams) -> bool:
  # TOP: the traffic ahead on Taiwan's freeways (top/mapd/freeway_traffic), asked for only while driving on one
  return started and params.get_bool("FreewayTraffic")

def only_offroad(started: bool, params: Params, CP: car.CarParams) -> bool:
  return not started

def mapd_ready(started: bool, params: Params, CP: car.CarParams) -> bool:
  # TOP: and the binary is there and runs, else bash fails and manager starts it again and again.
  # TOP (F-40): and only once a map region is picked (OsmLocal, set before mapd downloads it): without maps the
  # closed-source binary has nothing to do and ran anyway
  return params.get_bool("OsmLocal") and bool(os.path.exists(Paths.mapd_root())) and os.access(MAPD_PATH, os.X_OK)

def fleetmanager(started: bool, params: Params, CP: car.CarParams) -> bool:
  # TOP (M3): read on every manager loop, the toggle starts and stops it at once (it was read once when manager started)
  return params.get_bool("fleetmanager")

def opview(started: bool, params: Params, CP: car.CarParams) -> bool:
  # stream the road cameras to the opview phone app while driving, with one watching (webrtcd's Watching)
  return started and params.get_bool("dp_dev_opview") and params.get_bool("OpviewWatching")

def opview_api(started: bool, params: Params, CP: car.CarParams) -> bool:
  # webrtcd also serves the opview app's settings, drives and downloads (top/system/opview_api), offroad too
  return params.get_bool("dp_dev_opview")

def livestream(started: bool, params: Params, CP: car.CarParams) -> bool:
  return params.get_bool("IsLiveStreaming")

def or_(*fns):
  return lambda *args: operator.or_(*(fn(*args) for fn in fns))

def and_(*fns):
  return lambda *args: operator.and_(*(fn(*args) for fn in fns))

procs = [
  DaemonProcess("manage_athenad", "openpilot.system.athena.manage_athenad", "AthenadPid", always_run),

  NativeProcess("loggerd", "openpilot/system/loggerd", ["./loggerd"], logging),
  NativeProcess("encoderd", "openpilot/system/loggerd", ["./encoderd"], only_onroad),
  NativeProcess("stream_encoderd", "openpilot/system/loggerd", ["./encoderd", "--stream"], or_(or_(livestream, notcar), opview)),
  PythonProcess("logmessaged", "openpilot.system.logmessaged", always_run),

  NativeProcess("camerad", "openpilot/system/camerad", ["./camerad"], or_(driverview, livestream), enabled=not WEBCAM),
  PythonProcess("webcamerad", "openpilot.system.camerad.webcam.camerad", driverview, enabled=WEBCAM),
  PythonProcess("proclogd", "openpilot.system.proclogd", only_onroad, enabled=platform.system() != "Darwin"),
  PythonProcess("journald", "openpilot.system.journald", only_onroad, platform.system() != "Darwin"),
  PythonProcess("micd", "openpilot.system.micd", iscar),
  PythonProcess("timed", "openpilot.system.timed", always_run, enabled=not PC),

  PythonProcess("modeld", "openpilot.selfdrive.modeld.modeld", only_onroad),
  PythonProcess("navd", "openpilot.selfdrive.navigation.navd", navigation),
  PythonProcess("mapsd", "openpilot.selfdrive.navigation.mapsd", mici_navigation),
  PythonProcess("navmapd", "openpilot.top.selfdrive.navigation.navmapd", navigation_panel, restart_if_crash=True),  # TOP
  PythonProcess("dmonitoringmodeld", "openpilot.selfdrive.modeld.dmonitoringmodeld", driverview, enabled=(WEBCAM or not PC)),

  PythonProcess("sensord", "openpilot.system.sensord.sensord", only_onroad, enabled=not PC),
  PythonProcess("ui", "openpilot.selfdrive.ui.ui", always_run, restart_if_crash=True),
  PythonProcess("soundd", "openpilot.selfdrive.ui.soundd", driverview),
  PythonProcess("locationd", "openpilot.selfdrive.locationd.locationd", only_onroad),
  NativeProcess("_pandad", "openpilot/selfdrive/pandad", ["./pandad"], always_run, enabled=False),
  PythonProcess("calibrationd", "openpilot.selfdrive.locationd.calibrationd", only_onroad),
  PythonProcess("torqued", "openpilot.selfdrive.locationd.torqued", only_onroad),
  PythonProcess("controlsd", "openpilot.selfdrive.controls.controlsd", and_(not_joystick, iscar)),
  PythonProcess("joystickd", "openpilot.tools.joystick.joystickd", or_(joystick, notcar)),
  PythonProcess("selfdrived", "openpilot.selfdrive.selfdrived.selfdrived", only_onroad),
  PythonProcess("card", "openpilot.selfdrive.car.card", only_onroad),
  PythonProcess("deleter", "openpilot.system.loggerd.deleter", always_run),
  PythonProcess("dmonitoringd", "openpilot.selfdrive.monitoring.dmonitoringd", driverview, enabled=(WEBCAM or not PC)),
  PythonProcess("qcomgpsd", "openpilot.system.qcomgpsd.qcomgpsd", qcomgps, enabled=COMMA_HARDWARE),
  PythonProcess("pandad", "openpilot.selfdrive.pandad.pandad", always_run),
  PythonProcess("paramsd", "openpilot.selfdrive.locationd.paramsd", only_onroad),
  PythonProcess("lagd", "openpilot.selfdrive.locationd.lagd", only_onroad),
  PythonProcess("ubloxd", "openpilot.system.ubloxd.ubloxd", ublox, enabled=COMMA_HARDWARE),
  PythonProcess("pigeond", "openpilot.system.ubloxd.pigeond", ublox, enabled=COMMA_HARDWARE),
  PythonProcess("plannerd", "openpilot.selfdrive.controls.plannerd", not_long_maneuver),
  PythonProcess("maneuversd", "openpilot.tools.longitudinal_maneuvers.maneuversd", long_maneuver),
  PythonProcess("lateral_maneuversd", "openpilot.tools.lateral_maneuvers.lateral_maneuversd", lat_maneuver),
  PythonProcess("radard", "openpilot.selfdrive.controls.radard", only_onroad),
  PythonProcess("hardwared", "openpilot.system.hardware.hardwared", always_run),
  PythonProcess("tombstoned", "openpilot.system.tombstoned", always_run, enabled=not PC),
  PythonProcess("updated", "openpilot.system.updated.updated", only_offroad, enabled=not PC),
  PythonProcess("uploader", "openpilot.system.loggerd.uploader", always_run),

  # TOP
  # TOP: Flask ships in third_party/flask, nothing to install first
  NativeProcess("fleetmanager", "openpilot/system/fleetmanager", ["./fleet_manager.py"], fleetmanager, restart_if_crash=True),
  NativeProcess("mapd", Paths.mapd_root(), mapd_command(), mapd_ready, restart_if_crash=True),  # TOP: mapd v2's env
  # TOP (B-76): restarted too: a dead mapd_manager stopped liveMapDataTOP (the speed limits) for the rest of the drive, a
  # dead locationd_llk the map position, and model_manager left its DrivingModelStatus (busy: on for an hour offroad)
  PythonProcess("mapd_manager", "openpilot.top.mapd.mapd_manager", always_run, restart_if_crash=True),
  PythonProcess("freeway_traffic", "openpilot.top.mapd.freeway_traffic.trafficd", freeway_traffic, restart_if_crash=True),
  # downloads and compiles the driving model picked in settings (top/selfdrive/modeld)
  PythonProcess("model_manager", "openpilot.top.selfdrive.modeld.model_manager", always_run, restart_if_crash=True),
  NativeProcess("locationd_llk", "top/selfdrive/locationd", ["./locationd"], only_onroad, restart_if_crash=True),

  # debug procs
  # TOP: also runs the whole time opview is on, it serves the opview app's API (top/system/opview_api)
  PythonProcess("webrtcd", "openpilot.system.webrtc.webrtcd", or_(or_(livestream, notcar), opview_api), restart_if_crash=True),
  PythonProcess("joystick", "openpilot.tools.joystick.joystick_control", and_(joystick, iscar)),
]

managed_processes = {p.name: p for p in procs}
