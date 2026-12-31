from openpilot.common.test import OpenpilotTestCase
from openpilot.common.parameterized import parameterized

from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import STOP_DISTANCE  # upstream 6 m, the adversarial starts
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import get_T_FOLLOW  # TOP: the eased cut-ins
# TOP: the MPC stop distance is per personality, see get_STOP_DISTANCE below
from openpilot.selfdrive.selfdrived.selfdrived import LONGITUDINAL_PERSONALITY_MAP
from openpilot.selfdrive.test.longitudinal_maneuvers.maneuver import Maneuver
from openpilot.cereal import log

def get_STOP_DISTANCE(personality=log.LongitudinalPersonality.standard):
  if personality==log.LongitudinalPersonality.relaxed:
    return 5.5
  elif personality==log.LongitudinalPersonality.standard:
    return 5.0
  elif personality==log.LongitudinalPersonality.aggressive:
    return 4.5
  else:
    raise NotImplementedError("Longitudinal personality not supported")

# TODO: make new FCW tests
def create_maneuvers(kwargs, stop_distance=None):
  if stop_distance is None:
    stop_distance = get_STOP_DISTANCE()
  maneuvers = [
    Maneuver(
      'approach stopped car at 25m/s, initial distance: 120m',
      duration=20.,
      initial_speed=25.,
      lead_relevancy=True,
      initial_distance_lead=120.,
      speed_lead_values=[30., 0.],
      breakpoints=[0., 1.],
      **kwargs,
    ),
    Maneuver(
      'approach stopped car at 20m/s, initial distance 90m',
      duration=20.,
      initial_speed=20.,
      lead_relevancy=True,
      initial_distance_lead=90.,
      speed_lead_values=[20., 0.],
      breakpoints=[0., 1.],
      **kwargs,
    ),
    Maneuver(
      'steady state following a car at 20m/s, then lead decel to 0mph at 1m/s^2',
      duration=50.,
      initial_speed=20.,
      lead_relevancy=True,
      initial_distance_lead=35.,
      speed_lead_values=[20., 20., 0.],
      breakpoints=[0., 15., 35.0],
      **kwargs,
    ),
    Maneuver(
      'steady state following a car at 20m/s, then lead decel to 0mph at 2m/s^2',
      duration=50.,
      initial_speed=20.,
      lead_relevancy=True,
      initial_distance_lead=35.,
      speed_lead_values=[20., 20., 0.],
      breakpoints=[0., 15., 25.0],
      **kwargs,
    ),
    Maneuver(
      'steady state following a car at 20m/s, then lead decel to 0mph at 3m/s^2',
      duration=50.,
      initial_speed=20.,
      lead_relevancy=True,
      initial_distance_lead=35.,
      speed_lead_values=[20., 20., 0.],
      breakpoints=[0., 15., 21.66],
      **kwargs,
    ),
    Maneuver(
      'steady state following a car at 20m/s, then lead decel to 0mph at 3+m/s^2',
      duration=40.,
      initial_speed=20.,
      lead_relevancy=True,
      initial_distance_lead=35.,
      speed_lead_values=[20., 20., 0.],
      prob_lead_values=[0., 1., 1.],
      cruise_values=[20., 20., 20.],
      breakpoints=[2., 2.01, 8.8],
      **kwargs,
    ),
    Maneuver(
      "approach stopped car at 20m/s, with prob_lead_values",
      duration=30.,
      initial_speed=20.,
      lead_relevancy=True,
      initial_distance_lead=120.,
      speed_lead_values=[0.0, 0., 0.],
      prob_lead_values=[0.0, 0., 1.],
      cruise_values=[20., 20., 20.],
      breakpoints=[0.0, 2., 2.01],
      **kwargs,
    ),
    Maneuver(
      "approach slower cut-in car at 20m/s",
      duration=20.,
      initial_speed=20.,
      lead_relevancy=True,
      initial_distance_lead=50.,
      speed_lead_values=[15., 15.],
      breakpoints=[1., 11.],
      only_lead2=True,
      **kwargs,
    ),
    Maneuver(
      "stay stopped behind radar override lead",
      duration=20.,
      initial_speed=0.,
      lead_relevancy=True,
      initial_distance_lead=10.,
      speed_lead_values=[0., 0.],
      prob_lead_values=[0., 0.],
      breakpoints=[1., 11.],
      only_radar=True,
      **kwargs,
    ),
    Maneuver(
      "NaN recovery",
      duration=30.,
      initial_speed=15.,
      lead_relevancy=True,
      initial_distance_lead=60.,
      speed_lead_values=[0., 0., 0.0],
      breakpoints=[1., 1.01, 11.],
      cruise_values=[float("nan"), 15., 15.],
      **kwargs,
    ),
    Maneuver(
      'cruising at 25 m/s while disabled',
      duration=20.,
      initial_speed=25.,
      lead_relevancy=False,
      enabled=False,
      **kwargs,
    ),
  ]
  if not kwargs['force_decel']:
    # controls relies on planner commanding to move for stock-ACC resume spamming
    maneuvers.append(Maneuver(
      "resume from a stop",
      duration=20.,
      initial_speed=0.,
      lead_relevancy=True,
      initial_distance_lead=stop_distance,
      speed_lead_values=[0., 0., 7.],
      breakpoints=[1., 10., 15.],
      ensure_start=True,
      **kwargs,
    ))
  return maneuvers


def create_approach_stopped_adv_maneuvers(kwargs):
  return [
    Maneuver(
      f"approaching stopped lead that doesn't go ({v0:g}m/s from {d0:g}m), "
      + ("radar only" if model_a is None else f"model wrongly predicts +{model_a:g}m/s^2"),
      duration=duration,
      initial_speed=v0,
      lead_relevancy=True,
      initial_distance_lead=d0,
      speed_lead_values=[0., 0.],
      breakpoints=[0., duration],
      model_speed_lead_values=None if model_a is None else [0., model_a * (duration + 15.)],
      model_breakpoints=[0., duration + 15.],
      only_radar=model_a is None,
      **kwargs,
    )
    for v0, d0, duration in ((30., 200., 25.), (15., 70., 20.), (8., 25., 18.))
    for model_a in (None, 1., 2., 4.)
  ]


def create_stopped_adv_maneuvers(kwargs):
  return [
    Maneuver(
      f"stopped behind a lead that doesn't go ({d0:g}m), "
      + ("radar only" if model_a is None else f"model wrongly predicts +{model_a:g}m/s^2"),
      duration=20.,
      initial_speed=0.,
      lead_relevancy=True,
      initial_distance_lead=d0,
      speed_lead_values=[0., 0.],
      breakpoints=[0., 20.],
      model_speed_lead_values=None if model_a is None else [0., model_a * 35.],
      model_breakpoints=[0., 35.],
      only_radar=model_a is None,
      **kwargs,
    )
    for d0 in (STOP_DISTANCE, 4.)
    for model_a in (None, 1., 2., 4.)
  ]


def create_hard_braking_adv_maneuvers(kwargs):
  cases = [(v0, d0, decel) for v0, d0 in ((10., 20.), (20., 35.), (30., 50.)) for decel in (2., 3., 3.5)]
  cases.append((30., 80., 5.))
  return [
    Maneuver(
      f"steady following ({v0:g}m/s) then lead brakes hard (-{decel:g}m/s^2), "
      + ("radar only" if model_a is None else f"model wrongly predicts {model_a:+g}m/s^2"),
      duration=15. + v0 / decel + 10.,
      initial_speed=v0,
      cruise_values=[v0, v0, v0],
      lead_relevancy=True,
      initial_distance_lead=d0,
      speed_lead_values=[v0, v0, 0.],
      breakpoints=[0., 15., 15. + v0 / decel],
      model_speed_lead_values=None if model_a is None else [v0, v0, v0 + model_a * (v0 / decel + 25.)],
      model_breakpoints=[0., 15., 15. + v0 / decel + 25.],
      only_radar=model_a is None,
      **kwargs,
    )
    for v0, d0, decel in cases
    for model_a in (None, 0., 2.)
  ]


def create_approach_slower_adv_maneuvers(kwargs):
  return [
    Maneuver(
      f"approaching slower lead ({v0:g}m/s to {v_lead:g}m/s from {d0:g}m), "
      + ("radar only" if model_a is None else f"model wrongly predicts +{model_a:g}m/s^2"),
      duration=40.,
      initial_speed=v0,
      cruise_values=[v0, v0],
      lead_relevancy=True,
      initial_distance_lead=d0,
      speed_lead_values=[v_lead, v_lead],
      breakpoints=[0., 40.],
      model_speed_lead_values=None if model_a is None else [v_lead, v_lead + model_a * 55.],
      model_breakpoints=[0., 55.],
      only_radar=model_a is None,
      **kwargs,
    )
    for v0, v_lead, d0 in ((30., 15., 100.), (25., 10., 80.), (20., 10., 60.))
    for model_a in (None, 1., 2., 4.)
  ]


def create_cutin_adv_maneuvers(kwargs):
  return [
    Maneuver(
      f"slower cut-in ({v0:g}m/s to {v_lead:g}m/s at {d0:g}m), "
      + ("radar only" if model_a is None else f"model wrongly predicts +{model_a:g}m/s^2"),
      duration=40.,
      initial_speed=v0,
      cruise_values=[v0, v0],
      lead_relevancy=True,
      initial_distance_lead=d0,
      speed_lead_values=[v_lead, v_lead],
      breakpoints=[0., 40.],
      model_speed_lead_values=None if model_a is None else [v_lead, v_lead + model_a * 55.],
      model_breakpoints=[0., 55.],
      only_radar=model_a is None,
      **kwargs,
    )
    for v0, v_lead, d0 in ((10., 5., 12.), (20., 15., 21.), (30., 25., 30.))
    for model_a in (None, 1., 2., 4.)
  ]


# TOP: the two near-misses in TOP01130 rlogs (Prius v, aggressive, 00000012--38/--55): close behind a lead that slows
# gently (or stops accelerating), then brakes. TOP's danger zone and close relief (long_mpc) keep at least
# CLOSE_FOLLOW_MARGIN m less than the stop distance; before them 2.6-4.0 m, under it for every personality (emulated)
CLOSE_FOLLOW_MARGIN = 1.3


def create_close_follow_maneuvers(personality):
  stop = get_STOP_DISTANCE(personality)
  t_follow = {log.LongitudinalPersonality.relaxed: 1.8, log.LongitudinalPersonality.standard: 1.35,
              log.LongitudinalPersonality.aggressive: 1.0}[personality]
  v0 = 9.0
  out = []
  for decel, model in ((2., None), (3., None), (2., 0.), (3., 0.)):
    model_kw = {"only_radar": True} if model is None else {"model_speed_lead_values": [v0, v0], "model_breakpoints": [0., 60.]}
    out.append(Maneuver(
      f"close following ({v0:g}m/s), lead eases to 6.4m/s then brakes (-{decel:g}m/s^2), "
      + ("radar only" if model is None else "model predicts a constant speed"),
      duration=30.,
      initial_speed=v0,
      cruise_values=[v0] * 5,
      lead_relevancy=True,
      initial_distance_lead=t_follow * v0 + stop,
      speed_lead_values=[v0, v0, 6.4, 6.4, 0.],
      breakpoints=[0., 5., 10.2, 13., 13. + 6.4 / decel],
      personality=personality,
      **model_kw,
    ))
  for decel in (2., 3.):
    out.append(Maneuver(
      f"following a lead that launches to 7m/s, eases, then brakes (-{decel:g}m/s^2), radar only",
      duration=30.,
      initial_speed=2.,
      cruise_values=[12.] * 6,
      lead_relevancy=True,
      initial_distance_lead=stop + 2.,
      speed_lead_values=[2., 2., 7., 7., 6., 0.],
      breakpoints=[0., 1., 5.2, 6., 8.5, 8.5 + 6. / decel],
      personality=personality,
      only_radar=True,
    ))
  return out


# TOP (long_mpc LEAD_EASE_T): a car cutting in at 0.4 of the comfort distance at our speed, then speeding up, isn't
# braked for like a closing one: emulated -0.12 to -0.23 m/s^2 (-0.57 to -0.88 without the ease; 00000015--33 on the
# road, re-engaged behind a cut-in like it: -0.96, and the driver pressed the gas)
EASED_CUTIN_MIN_ACCEL = -0.45


def create_eased_cutin_maneuvers(personality):
  v0 = 8.0
  return [Maneuver(
    f"cut-in at 0.4 of the distance ({v0:g}m/s), as fast, then speeding up (+0.7m/s^2), radar only",
    duration=15.,
    initial_speed=v0,
    cruise_values=[v0 + 5.] * 3,
    lead_relevancy=True,
    initial_distance_lead=0.4 * (get_T_FOLLOW(personality) * v0 + get_STOP_DISTANCE(personality)),
    speed_lead_values=[v0, v0 + 2., v0 + 2.],
    breakpoints=[0., 3., 15.],
    personality=personality,
    only_radar=True,
  )]


def create_adv_maneuvers(kwargs):
  return (
    create_approach_stopped_adv_maneuvers(kwargs)
    + create_stopped_adv_maneuvers(kwargs)
    + create_hard_braking_adv_maneuvers(kwargs)
    + create_approach_slower_adv_maneuvers(kwargs)
    + create_cutin_adv_maneuvers(kwargs)
  )


class TestLongitudinalControl(OpenpilotTestCase):
  @parameterized.expand([m for force_decel in (True, False) for m in create_maneuvers({"force_decel": force_decel})],
                        ids=lambda m: f"{m.title}_force_decel_{m.force_decel}")
  def test_maneuver(self, maneuver):
    valid, _ = maneuver.evaluate()
    assert valid

  @parameterized.expand([m for p in LONGITUDINAL_PERSONALITY_MAP for m in create_adv_maneuvers({"personality": p})],
                        ids=lambda m: f"{m.title}_personality_{LONGITUDINAL_PERSONALITY_MAP[m.personality]}")
  def test_adv_maneuver(self, maneuver):
    valid, _ = maneuver.evaluate()
    assert valid

  @parameterized.expand([m for p in LONGITUDINAL_PERSONALITY_MAP for m in create_close_follow_maneuvers(p)],
                        ids=lambda m: f"{m.title}_personality_{LONGITUDINAL_PERSONALITY_MAP[m.personality]}")
  def test_close_follow_maneuver(self, maneuver):
    valid, logs = maneuver.evaluate()
    assert valid
    min_gap = float(logs[:, 6].min())
    assert min_gap >= get_STOP_DISTANCE(maneuver.personality) - CLOSE_FOLLOW_MARGIN, min_gap

  @parameterized.expand([m for p in LONGITUDINAL_PERSONALITY_MAP for m in create_eased_cutin_maneuvers(p)],
                        ids=lambda m: f"{m.title}_personality_{LONGITUDINAL_PERSONALITY_MAP[m.personality]}")
  def test_eased_cutin_maneuver(self, maneuver):
    valid, logs = maneuver.evaluate()
    assert valid
    min_accel = float(logs[:, 5].min())
    assert min_accel >= EASED_CUTIN_MIN_ACCEL, min_accel
