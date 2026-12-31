"""TOP (F-14): a car model forced in the settings (CarModel, FINGERPRINT from launch_env.sh) checked against the car.

opendbc still reads the car's ECU firmware with a forced model (CarParams.carFw), then takes the forced one whatever the
firmware says: a wrong pick drove with another car's tuning and limits, and nothing said so. card checks it at the start
of each drive; the offroad alert shows once the drive ends, and goes at the next drive's start (as Offroad_CarUnrecognized)."""
from collections.abc import Callable

from opendbc.car.fw_versions import match_fw_to_car
from opendbc.car.structs import CarParams

ALERT = "Offroad_CarModelMismatch"


def firmware_cars(CP: CarParams) -> str:
  """The cars the firmware matches, where the model was forced and isn't one of them. "" otherwise: not forced, no
  firmware read, no car it matches (unknown firmware can't tell), or the forced model among them"""
  if CP.fingerprintSource != CarParams.FingerprintSource.fixed or len(CP.carFw) == 0:
    return ""
  _, cars = match_fw_to_car(list(CP.carFw), CP.carVin, log=False)
  return "" if CP.carFingerprint in cars else ", ".join(sorted(cars))


def check_car_model(CP: CarParams, set_offroad_alert: Callable[..., None]) -> None:
  cars = firmware_cars(CP)
  set_offroad_alert(ALERT, bool(cars), f"picked {CP.carFingerprint}, the firmware matches {cars}" if cars else None)
