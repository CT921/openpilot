#!/usr/bin/env python3
"""
Screenshots of TOP's comma four (mici) onroad HUD with fake messages, saved next to the mici UI report
(selfdrive/ui/tests/diff/report/top). No camera or model: only the HUD on the camera placeholder.
"""
import os
import sys

import raylib_nb as rl
from openpilot.cereal import messaging
from openpilot.common.params import Params
from openpilot.selfdrive.ui.tests.diff.diff import DIFF_OUT_DIR
from openpilot.selfdrive.ui.tests.test_ui.top_screenshot import save_screen
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import multilang
from openpilot.selfdrive.ui.ui_state import ui_state

LANGUAGE = os.environ.get("TOP_UI_LANGUAGE", "")  # e.g. zh-CHT
OUT_DIR = os.path.join(DIFF_OUT_DIR, "top" + (f"_{LANGUAGE}" if LANGUAGE else ""))
FRAMES = 50
FRAMES_LATER = 185
NAVIGATING = ("nav_route", "nav_freeway", "nav_camera")

# name, metric, scenario
SCENES = [
  ("onroad_metric", True, "normal"),
  ("onroad_imperial_assist", False, "assist"),
  ("onroad_alka", True, "alka"),
  ("onroad_alert_small", True, "alert_small"),
  ("onroad_alert_mid", True, "alert_mid"),
  ("onroad_alert_full", True, "alert_full"),
  ("onroad_alert_values", True, "alert_values"),
  ("onroad_nav_waiting", True, "nav_waiting"),
  ("onroad_nav_route", True, "nav_route"),
  ("onroad_freeway", True, "freeway"),
  ("onroad_freeway_nav", True, "nav_freeway"),
  ("onroad_camera", True, "camera"),
  ("onroad_camera_nav", True, "nav_camera"),
  ("onroad_average", True, "average"),
]

# selfdriveState alertText1, alertText2, alertSize, alertStatus
ALERTS = {
  "alert_small": ("Press Set to Engage", "", "small", "normal"),
  "alert_mid": ("TAKE CONTROL IMMEDIATELY", "Stock AEB: Risk of Collision", "mid", "critical"),
  "alert_full": ("DISENGAGE IMMEDIATELY", "Driver Unresponsive", "full", "critical"),
  "alert_values": ("Openpilot 暫時失效", "Drive above 40 km/h to engage", "mid", "normal"),  # one with a value in it, as events.py makes it
}


def build_messages(scenario: str) -> dict:
  msgs: dict = {}

  def m(name):
    msg = messaging.new_message(name)
    msgs[name] = msg
    return getattr(msg, name)

  ds = m("deviceState")
  ds.started = True
  ds.deviceType = "mici"
  ps = messaging.new_message("pandaStates", 1)
  ps.pandaStates[0].ignitionLine = True
  ps.pandaStates[0].pandaType = "tres"
  msgs["pandaStates"] = ps
  msgs["onroadEvents"] = messaging.new_message("onroadEvents", 0)

  engaged = scenario != "alka"
  ss = m("selfdriveState")
  ss.enabled = engaged
  ss.state = "enabled" if engaged else "disabled"
  ss.engageable = True
  if scenario in ALERTS:
    ss.alertText1, ss.alertText2, ss.alertSize, ss.alertStatus = ALERTS[scenario]
  cs = m("carState")
  cs.vEgo = cs.vEgoCluster = 25
  cs.vCruiseCluster = 100
  cs.leftBlinker = True
  cs.leftBlindspot = scenario == "normal"
  cs.rightBlindspot = scenario == "assist"
  m("carParams").openpilotLongitudinalControl = True
  for name in ("controlsState", "carControl", "driverMonitoringState", "longitudinalPlan", "radarState", "modelV2", "extrinsicsCalibration"):
    m(name)
  m("narrowRoadCameraState").sensor = "os04c10"

  lp = m("longitudinalPlanTOP")
  r = lp.speedLimit.resolver
  r.speedLimit = r.speedLimitLast = 80 / 3.6
  r.speedLimitValid = r.speedLimitLastValid = True
  r.speedLimitOffset = 5 / 3.6
  r.speedLimitFinalLast = 85 / 3.6
  r.source = "map"
  if scenario == "assist":
    lp.speedLimit.assist.state = "preActive"
  lp.accelPersonality = "normal"
  scc = lp.smartCruiseControl
  scc.vision.enabled = scc.map.enabled = True
  scc.map.active = True
  lmd = m("liveMapDataTOP")
  lmd.speedLimitAheadValid = True
  lmd.speedLimitAhead = 60 / 3.6
  if scenario.endswith("camera"):  # a speed camera ahead
    lmd.speedCamera = {"known": True, "ahead": True, "id": 3, "average": True, "limit": 70 / 3.6, "distance": 560.}
  if scenario == "average":  # 區間測速
    lmd.speedCamera = {"known": True, "inStretch": True, "stretchLimit": 70 / 3.6, "stretchLeft": 1840., "stretchAverage": 73 / 3.6}
  m("topControlsState").alkaActive = scenario == "alka"
  if scenario.endswith("freeway"):  # the traffic ahead
    items = m("freewayTrafficTOP").init("items", 2)
    items[0].kind, items[0].distance, items[0].length, items[0].speed = "jam", 3200, 6100, 25
    items[1].kind, items[1].distance, items[1].lanes = "accident", 7500, "1,2"
  nav = m("navInstruction")
  if scenario in NAVIGATING:
    lmd.roadLevel = "either"  # 高架 / 平面 to choose from
    nav.maneuverModifier, nav.maneuverDistance, nav.timeRemaining, nav.distanceRemaining = "right", 350, 1260, 15400
  return msgs


def render_scene(name: str, metric: bool, scenario: str):
  from openpilot.selfdrive.ui.mici.onroad.augmented_road_view import AugmentedRoadView

  params = Params()
  params.put_bool("IsMetric", metric, block=True)
  params.put("SpeedLimitMode", 2, block=True)
  params.put_bool("DrivingPersonalitiesUIWheel", True, block=True)

  view = AugmentedRoadView()
  view._model_renderer.set_visible(False)  # no camera or model data, HUD only

  msgs = build_messages(scenario)
  sm = ui_state.sm
  lmd = msgs["liveMapDataTOP"].liveMapDataTOP
  distance = 400.0

  def fake_update():
    nonlocal distance
    sm.frame += 1
    distance -= 2  # approaching the next limit
    lmd.speedLimitAheadDistance = distance
    for service, msg in msgs.items():
      sm.data[service] = getattr(msg, service)
      sm.recv_frame[service] = sm.frame
      sm.updated[service] = sm.alive[service] = sm.valid[service] = sm.seen[service] = True
    sm.alive["navInstruction"] = scenario in NAVIGATING
    ui_state._update_state()
    ui_state._update_status()
    ui_state.navigation_enabled = ui_state.nav_destination_set = scenario.startswith("nav_")

  ui_state.update_params()
  ui_state.has_longitudinal_control = True
  for frame, _ in enumerate(gui_app.render()):
    fake_update()
    view.render(rl.Rectangle(0, 0, gui_app.width, gui_app.height))
    if frame == (FRAMES if not scenario.endswith("freeway") else FRAMES_LATER):  # the set speed gone from its place
      save_screen(os.path.join(OUT_DIR, f"{name}.png"))
      break


def main():
  if LANGUAGE:
    multilang.change_language(LANGUAGE)  # before the window: its fonts follow the language
  os.makedirs(OUT_DIR, exist_ok=True)
  rl.set_config_flags(rl.ConfigFlags.FLAG_WINDOW_HIDDEN)
  gui_app.init_window("top mici onroad screenshots")

  scenes = [s for s in SCENES if len(sys.argv) < 2 or s[0] in sys.argv[1:]]
  for name, metric, scenario in scenes:
    render_scene(name, metric, scenario)
  print(f"saved {len(scenes)} onroad screenshots to {OUT_DIR}", flush=True)
  # skip gui_app.close() and the destructors: widgets unloading textures after the window is gone segfault on exit
  os._exit(0)


if __name__ == "__main__":
  main()
