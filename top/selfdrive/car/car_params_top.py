from dataclasses import asdict

import openpilot.cereal.messaging as messaging
from opendbc.car import structs
from opendbc.car.structs import car
from openpilot.cereal import custom
from openpilot.common.params import Params


def get_car_params_top(params: Params | None = None) -> custom.CarParamsTOP:
  """CarParamsTOP as written by card next to CarParams. Falls back to opendbc's defaults if it's missing: the schema's are
  0, and a stoppingDecelRate of 0 held the stopping accel where it was instead of ramping to stopAccel (card writes it
  before CarParams, which the others wait for, so a missing one is a bug elsewhere, not a drive)"""
  dat = (params or Params()).get("CarParamsTOP")
  if dat is None:
    return custom.CarParamsTOP.new_message(**asdict(structs.CarParamsTOP())).as_reader()
  return messaging.log_from_bytes(dat, custom.CarParamsTOP)


def nnff_active(CP: car.CarParams, CP_TOP: custom.CarParamsTOP) -> bool:
  """NNFF is on and this car has an NN model, so LatControlTorque runs the NN path, not the official torque controller."""
  return bool(CP_TOP.twilsoncoNNFF and CP_TOP.nnModelName and CP.lateralTuning.which() == 'torque')
