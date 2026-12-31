"""
TOP: how the traffic is ahead on Taiwan's freeways: the speed of each section, accidents, roadworks and closures.

From two public sources, one standing in for the other: 高速公路局's traffic database (no key; it answers in Taiwan only)
and 交通部's TDX (the user's own free key). See README.md.

- freeway.json.gz: each freeway's line with its kilometres, and its sections (roads.py reads it, build.py made it)
- sources.py: what the two sources say now
- ahead.py: what of it is ahead of the car
- trafficd.py: the process, only while driving and with the setting on: freewayTraffic (custom.capnp)
- check.py: asks both sources once and prints what they say, to try it on the device

The car's position isn't sent to anybody: the whole country's traffic is fetched and looked through here.
"""
