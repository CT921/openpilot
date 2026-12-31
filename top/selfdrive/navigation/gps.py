"""TOP: whether a GPS fix is where the car is, by locationd_llk's rules (locationd.cc, handle_gps: change both). Between two tunnels of
國道5號 the GPS had 8 s of fixes 800 m off that said half the car's speed (0000003f): the map jumped there, navd planned a route from
there, and the next tunnel's map was black, the car off that route"""
import math

MAX_HORIZONTAL_ACCURACY = 50.  # m, u-blox's (gpsLocationExternal)
MAX_VDOP = 10.  # qcomgpsd's verticalAccuracy (gpsLocation), it has no horizontal one
MAX_SPEED_ACCURACY = 5.  # m/s
CAR_SPEED_DIFF, CAR_SPEED_DIFF_SHARE = 5., 0.25  # m/s, and that share of vEgo: further off it the fix isn't the car's

# service: (its message, whether it's the car's), by vEgo as the message came: qcomgpsd's come once a second, and a car that brakes for a
# turn is more than that slower by the end of it
_judged: dict[str, tuple[tuple, bool]] = {}


def is_the_cars(sm, service: str) -> bool:
  gps = sm[service]
  message = id(sm), sm.logMonoTime[service], sm.recv_time[service]
  judged = _judged.get(service)
  if judged is None or judged[0] != message:
    judged = _judged[service] = message, _is_the_cars(sm, service, gps)
  return judged[1]


def _is_the_cars(sm, service: str, gps) -> bool:
  accuracy, most = (gps.verticalAccuracy, MAX_VDOP) if service == 'gpsLocation' else (gps.horizontalAccuracy, MAX_HORIZONTAL_ACCURACY)
  if not all(map(math.isfinite, (gps.latitude, gps.longitude, gps.speed, gps.bearingDeg, accuracy, gps.speedAccuracy))):
    return False  # as locationd's gps_finite: NaN passes the comparisons below. The other receiver's then, or none
  if accuracy > most or gps.speedAccuracy > MAX_SPEED_ACCURACY:
    return False
  v_ego = car_speed(sm)
  if v_ego is None:
    return True
  speed = abs(v_ego)  # as locationd.cc: below 0 reversing on some cars, the GPS's never is
  return not abs(gps.speed - speed) > max(CAR_SPEED_DIFF, CAR_SPEED_DIFF_SHARE * speed)


def car_speed(sm) -> float | None:
  """vEgo, None without a carState that's coming"""
  return float(sm['carState'].vEgo) if sm.alive.get('carState') and sm.valid.get('carState') else None
