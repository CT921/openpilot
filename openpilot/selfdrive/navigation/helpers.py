import time

from openpilot.top.selfdrive.navigation.gps import is_the_cars


def latest_gps_source(sm) -> str | None:
  """The service with the freshest usable GPS fix, or None."""
  now = time.monotonic()
  sources = [s for s in ('gpsLocation', 'gpsLocationExternal')
             if sm.valid[s] and sm[s].hasFix and 0 <= now - sm.recv_time[s] < 2
             and is_the_cars(sm, s)]  # TOP: not a vague one, nor one of another speed than the car's
  return max(sources, key=lambda s: sm.logMonoTime[s]) if sources else None
