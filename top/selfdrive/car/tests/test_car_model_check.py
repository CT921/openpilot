"""TOP (F-14): a car model forced in the settings that the car's firmware says is another car"""
from unittest import mock

from opendbc.car.structs import CarParams
from opendbc.car.toyota.fingerprints import FW_VERSIONS
from opendbc.car.toyota.values import CAR as TOYOTA
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.selfdrive.car.car_model_check import ALERT, check_car_model, firmware_cars


def car_fw(platform) -> list:
  """the firmware a car of this platform answers with: one version per ECU, from opendbc's own table"""
  return [CarParams.CarFw.new_message(ecu=ecu, address=addr, subAddress=sub or 0, fwVersion=versions[0], brand="toyota")
          for (ecu, addr, sub), versions in FW_VERSIONS[platform].items()]


def car_params(forced: str, fw: list, source=CarParams.FingerprintSource.fixed):
  CP = CarParams.new_message(carFingerprint=forced, fingerprintSource=source, carVin="0" * 17)
  CP.carFw = fw
  return CP


class TestCarModelCheck(OpenpilotTestCase):
  def test_forced_another_car(self):
    fw = car_fw(TOYOTA.TOYOTA_PRIUS_V)
    assert firmware_cars(car_params(TOYOTA.TOYOTA_RAV4, fw)) == TOYOTA.TOYOTA_PRIUS_V

  def test_forced_this_car(self):
    assert firmware_cars(car_params(TOYOTA.TOYOTA_PRIUS_V, car_fw(TOYOTA.TOYOTA_PRIUS_V))) == ""

  def test_nothing_to_tell(self):
    # recognized, not forced; no firmware read; firmware no car has
    fw = car_fw(TOYOTA.TOYOTA_PRIUS_V)
    assert firmware_cars(car_params(TOYOTA.TOYOTA_RAV4, fw, CarParams.FingerprintSource.fw)) == ""
    assert firmware_cars(car_params(TOYOTA.TOYOTA_RAV4, [])) == ""
    unknown = [CarParams.CarFw.new_message(ecu=f.ecu, address=f.address, subAddress=f.subAddress, fwVersion=b"no such\x00", brand="toyota")
               for f in fw]
    assert firmware_cars(car_params(TOYOTA.TOYOTA_RAV4, unknown)) == ""

  def test_alert(self):
    alert = mock.MagicMock()
    check_car_model(car_params(TOYOTA.TOYOTA_RAV4, car_fw(TOYOTA.TOYOTA_PRIUS_V)), alert)
    alert.assert_called_once_with(ALERT, True, f"picked {TOYOTA.TOYOTA_RAV4}, the firmware matches {TOYOTA.TOYOTA_PRIUS_V}")
    alert.reset_mock()
    check_car_model(car_params(TOYOTA.TOYOTA_PRIUS_V, car_fw(TOYOTA.TOYOTA_PRIUS_V)), alert)
    alert.assert_called_once_with(ALERT, False, None)  # cleared

  def test_card_checks_each_drive(self):
    import importlib.util
    spec = importlib.util.find_spec("openpilot.selfdrive.car.card")
    assert spec is not None and spec.origin is not None
    assert "check_car_model(self.CP, set_offroad_alert)" in open(spec.origin).read()
