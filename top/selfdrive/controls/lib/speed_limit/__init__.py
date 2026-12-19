"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
LIMIT_ADAPT_ACC = -1.  # m/s^2 Ideal acceleration for the adapting (braking) phase when approaching speed limits.
LIMIT_MAX_MAP_DATA_AGE = 10.  # s Maximum time to hold to map data, then consider it invalid inside limits controllers.
LIMIT_MIN_SPEED = 8.33  # m/s, Minimum speed limit to provide as solution on limit controllers.
# TOP (F-06): m driven without a limit from any source, after which the last one is dropped. It bridges short gaps
# (an overpass, a sign the car stopped showing at a junction), not a road with no data at all
LIMIT_LAST_MAX_DISTANCE = 500.
# TOP (F-51, F-15): m/s, past this a limit from the map or the car isn't one (255 km/h let a unit mistake through, km/h
# read as mph). Posted limits go up to 150 km/h (some Italian motorways); the 1 km/h over it keeps a posted 150 a limit
# whatever the rounding in m/s
MAX_SPEED_LIMIT = (150 + 1) / 3.6

# Speed Limit Assist constants
PCM_LONG_REQUIRED_MAX_SET_SPEED = {
  True: (33.3333, 36.1111),  # km/h, (120, 130)
  False: (31.2928, 35.7632),  # mph, (70, 80)
}

CONFIRM_SPEED_THRESHOLD = {
  True: 80,   # km/h
  False: 50,  # mph
}
