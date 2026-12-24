#!/usr/bin/env python3
from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.common.realtime import Priority, config_realtime_process
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.controls.lib.ldw import LaneDepartureWarning
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner
from openpilot.top.selfdrive.controls.lib.speed_limit.helpers import GPS_SERVICES
import openpilot.cereal.messaging as messaging


def main():
  config_realtime_process(6, Priority.CTRL_LOW)

  cloudlog.info("plannerd is waiting for CarParams")
  params = Params()
  CP = messaging.log_from_bytes(params.get("CarParams", block=True), car.CarParams)
  cloudlog.info("plannerd got CarParams: %s", CP.brand)

  ldw = LaneDepartureWarning()
  longitudinal_planner = LongitudinalPlanner(CP)
  pm = messaging.PubMaster(['longitudinalPlan', 'driverAssistance', 'longitudinalPlanTOP'])
  # TOP: map data, carStateTOP and GPS are optional inputs, keep them out of the validity checks
  # as sunnypilot: run on modelV2, cruise button releases come from selfdriveStateTOP as a bitmask
  # TOP (B-27): both GPS services, the controllers read the one coming (helpers.gps_service): UbloxAvailable read here at
  # start could differ from the controllers' reads, or flip after (manager writes it)
  # TOP: navInstruction for N-TSC (nav_controller.py)
  # TOP: mapdOut, the map's curve speed (pfeiferj's mapd, SmartCruiseControlMap), and mapdExtendedOut, the settings mapd
  # runs with (M-TSC takes its curve speeds once they're TOP's)
  top_services = ['liveMapDataTOP', 'carStateTOP', 'selfdriveStateTOP', *GPS_SERVICES, 'topControlsState', 'navInstruction',
                  'mapdOut', 'mapdExtendedOut']
  sm = messaging.SubMaster(['carControl', 'carState', 'controlsState', 'vehicleParameters', 'radarState', 'modelV2', 'selfdriveState'] +
                           top_services, ignore_alive=top_services, ignore_avg_freq=top_services, ignore_valid=top_services,
                           poll='modelV2')

  while True:
    sm.update()
    if sm.updated['selfdriveStateTOP']:  # TOP (F-07): the default message before the first one isn't selfdrived's bits
      longitudinal_planner.sla.update_buttons(sm['selfdriveStateTOP'].buttonsReleaseToggle, sm.logMonoTime['selfdriveStateTOP'] * 1e-9)
    if sm.updated['modelV2']:
      longitudinal_planner.update(sm)
      longitudinal_planner.publish(sm, pm)

      ldw.update(sm.frame, sm['modelV2'], sm['carState'], sm['carControl'])
      msg = messaging.new_message('driverAssistance')
      msg.valid = sm.all_checks()
      msg.driverAssistance.leftLaneDeparture = ldw.left
      msg.driverAssistance.rightLaneDeparture = ldw.right
      pm.send('driverAssistance', msg)


if __name__ == "__main__":
  main()
