"""TOP (F-17): hardwared restarts openpilot onroad (OnroadCycleRequested) only while openpilot isn't steering.

A settings change that needs openpilot restarted asks for an onroad cycle. Done while openpilot steers, engaged or with
ALKA alone (not engaged), it drops the steering mid drive. The settings pages lock those settings then (TOP's and, since
F-17's follow-up, upstream's too); this is the last check, for requests made without a lock: modeld and the model
manager swapping models, and any upstream setting added later. They wait here until openpilot stops steering.
"""

REQUEST = "OnroadCycleRequested"


def openpilot_steering(sm) -> bool:
  """engaged, or ALKA steering alone, by messages still coming (a stopped selfdrived's last one doesn't count)"""
  engaged = sm.alive["selfdriveState"] and sm["selfdriveState"].enabled
  alka = sm.alive["topControlsState"] and sm["topControlsState"].alkaActive
  return bool(engaged or alka)


def take_onroad_cycle_request(params, sm) -> bool:
  """True when there's a request and it's taken (removed) now; one made while openpilot steers is left for later"""
  if not params.get_bool(REQUEST) or openpilot_steering(sm):
    return False
  params.put_bool(REQUEST, False, block=True)
  return True
