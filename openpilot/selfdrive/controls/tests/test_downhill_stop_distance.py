from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.test.longitudinal_maneuvers.maneuver import Maneuver


def stop_gap(pitch):
  man = Maneuver(
    '',
    duration=30.,
    initial_speed=10.,
    lead_relevancy=True,
    initial_distance_lead=40.,
    speed_lead_values=[0.],
    pitch_values=[pitch],
    breakpoints=[0.],
    personality=log.LongitudinalPersonality.standard,
  )
  valid, output = man.evaluate()
  assert valid
  return output[-1, 2] - output[-1, 1]


class TestDownhillStopDistance(OpenpilotTestCase):
  """TOP: the long MPC stops further back on a downhill, ramped in from ~1.1 to ~3.4 deg"""

  def test_downhill_stops_further_back(self):
    flat = stop_gap(0.0)
    assert abs(stop_gap(-0.01) - flat) < 0.05  # ~0.6 deg: below the ramp, unchanged
    assert 0.6 < stop_gap(-0.07) - flat < 1.4  # ~4 deg downhill: about 1 m further back
    assert abs(stop_gap(0.07) - flat) < 0.05  # uphill: unchanged


class TestToyotaTuneStopDistance(OpenpilotTestCase):
  """TOP: ToyotaTune's stop 0.5 m further back is for Toyotas: the maneuver's car is a Honda Civic"""

  def test_other_brands_unchanged(self):
    off = stop_gap(0.0)
    params = Params()
    params.put_bool("ToyotaTune", True, block=True)  # on disk before the MPC reads it
    assert params.get_bool("ToyotaTune")
    assert abs(stop_gap(0.0) - off) < 0.05
