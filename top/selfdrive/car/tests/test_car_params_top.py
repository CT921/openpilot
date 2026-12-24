from dataclasses import asdict
from typing import Any

from opendbc.car import structs
from openpilot.cereal import custom
from openpilot.top.selfdrive.car.car_params_top import get_car_params_top


class FakeParams:
  def __init__(self, value: bytes | None):
    self.value = value

  def get(self, key: str):
    assert key == "CarParamsTOP"
    return self.value


class TestCarParamsTop:
  def test_missing_takes_opendbcs_defaults(self):
    # the schema's are 0: a stoppingDecelRate of 0 never ramped the stopping accel to stopAccel
    params: Any = FakeParams(None)
    CP_TOP = get_car_params_top(params)
    defaults = structs.CarParamsTOP()
    assert abs(CP_TOP.stoppingDecelRate - defaults.stoppingDecelRate) < 1e-6 and defaults.stoppingDecelRate == 0.8
    assert abs(CP_TOP.vEgoStopping - defaults.vEgoStopping) < 1e-6 and abs(CP_TOP.vEgoStarting - defaults.vEgoStarting) < 1e-6
    assert CP_TOP.experimentalModeViaWheel and not CP_TOP.twilsoncoNNFF and CP_TOP.nnModelName == ""

  def test_written_one_as_it_is(self):
    written = structs.CarParamsTOP(stoppingDecelRate=0.25, twilsoncoNNFF=True, nnModelName="TOYOTA_PRIUS_V")
    params: Any = FakeParams(custom.CarParamsTOP.new_message(**asdict(written)).to_bytes())
    CP_TOP = get_car_params_top(params)
    assert abs(CP_TOP.stoppingDecelRate - 0.25) < 1e-6 and CP_TOP.twilsoncoNNFF and CP_TOP.nnModelName == "TOYOTA_PRIUS_V"
