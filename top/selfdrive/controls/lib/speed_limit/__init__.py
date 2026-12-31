"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
LIMIT_ADAPT_ACC = -1.  # m/s^2 Ideal acceleration for the adapting (braking) phase when approaching speed limits.
# TOP: s of driving the adapting phase starts earlier than LIMIT_ADAPT_ACC alone takes: the plan, the car and the map's
# messages take their time. Without it, 70 to 60 km/h started 49 m before the sign and was done 35 m after it (C3X log)
LIMIT_ADAPT_LEAD_TIME = 2.5
# TOP: what the dash shows over the car's own speed (carState.vEgoCluster / vEgo), see DashRatio: at most this (UN R39 lets
# a dash show 10 % + 4 km/h more), measured over DASH_RATIO_MIN_SPEED (it shows whole km/h) and averaged over DASH_RATIO_RC
DASH_RATIO_MAX = 1.15
DASH_RATIO_MIN_SPEED = 8.  # m/s
DASH_RATIO_RC = 10.  # s
LIMIT_MAX_MAP_DATA_AGE = 10.  # s Maximum time to hold to map data, then consider it invalid inside limits controllers.
LIMIT_MIN_SPEED = 8.33  # m/s, Minimum speed limit to provide as solution on limit controllers.
# TOP (F-06): m driven without a limit from any source, after which the last one is dropped. It bridges short gaps
# (an overpass, a sign the car stopped showing at a junction), not a road with no data at all. When mapd_manager stops it's from when
# its messages count as gone, 2 s later (SubMaster's alive)
LIMIT_LAST_MAX_DISTANCE = 500.
# TOP: m on another road without a limit (the map has the car on it, by another name), after which the map's last limit
# is dropped: it's that road's, not this one's. Not at once: at a junction mapd can take the road crossing for a moment
LIMIT_LAST_OTHER_ROAD_DISTANCE = 30.
# and seen on it in this many map messages one after another: about a second (liveMapDataTOP comes 5 times a second), as
# the two it was at 1 Hz. Past 30 m/s, less than a second on the road crossing at a junction is the distance already
LIMIT_LAST_OTHER_ROAD_MESSAGES = 5
# TOP (F-51, F-15): m/s, past this a limit from the map or the car isn't one (255 km/h let a unit mistake through, km/h
# read as mph). Posted limits go up to 150 km/h (some Italian motorways); the 1 km/h over it keeps a posted 150 a limit
# whatever the rounding in m/s
MAX_SPEED_LIMIT = (150 + 1) / 3.6

# Speed Limit Assist constants
# TOP: with PCM cruise the set speed is the car's own, and one at this or over it confirms the limits. It had to be 120 km/h
# (70 mph) and nothing else under CONFIRM_SPEED_THRESHOLD, 130 (80) from it: a press too many, 125, ended SLA for the rest
# of the engagement
PCM_LONG_CONFIRM_SET_SPEED = {
  True: 33.3333,   # m/s, 120 km/h
  False: 31.2928,  # m/s, 70 mph
}

CONFIRM_SPEED_THRESHOLD = {
  True: 80,   # km/h
  False: 50,  # mph
}
