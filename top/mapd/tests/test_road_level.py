"""TOP: the driver's choice of the road over or under the other one, from the screen or the phone to mapd"""
from typing import Any, cast
from unittest import mock

from openpilot.cereal import custom
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import road_level
from openpilot.top.mapd.road_level import EITHER, ELEVATED, LEVELS, NONE, PARAM, SURFACE, VALID_S, RoadLevelChoice, choose, road_level_msg


class TestRoadLevel(OpenpilotTestCase):
  def test_levels_are_mapds(self):
    names = {road_level.NONE, road_level.SURFACE, road_level.ELEVATED, road_level.EITHER}
    assert names == set(custom.RoadLevel.schema.enumerants) and set(LEVELS) < names
    for level in LEVELS:
      msg = road_level_msg(level)
      assert str(msg.mapdIn.type) == "setRoadLevel" and msg.mapdIn.str == level
      msg.to_bytes()

  def test_each_choice_once(self):
    params = Params()
    choice = RoadLevelChoice(params)
    with mock.patch.object(road_level.time, "monotonic", side_effect=[100., 101., 102.]):
      assert choice.poll(100., EITHER) is None
      choose(params, ELEVATED, block=True)
      assert choice.poll(100.2, EITHER) == ELEVATED and choice.poll(100.4, EITHER) is None
      choose(params, ELEVATED, block=True)  # the same again is another
      assert choice.poll(101.1, ELEVATED) == ELEVATED and choice.poll(101.3, ELEVATED) is None
      choose(params, SURFACE, block=True)
      assert choice.poll(102., ELEVATED) == SURFACE

  def test_only_where_there_are_two(self):
    # a phone's request where the buttons aren't there: mapd would keep it at a stop, for the roads it finds after
    params = Params()
    choice = RoadLevelChoice(params)
    with mock.patch.object(road_level.time, "monotonic", return_value=100.):
      choose(params, ELEVATED, block=True)
    assert choice.poll(100.2, NONE) is None
    assert choice.poll(100.4, EITHER) is None  # nor later: it was for the place then

  def test_old_ones_dropped(self):
    # mapd_manager started again, or the clock of another boot: not where the car is
    params = Params()
    with mock.patch.object(road_level.time, "monotonic", return_value=100.):
      choose(params, SURFACE, block=True)
    for now in (100. + VALID_S + 0.1, 99.):
      choice = RoadLevelChoice(params)
      assert choice.poll(now, EITHER) is None and choice.poll(100.5, EITHER) is None
    assert RoadLevelChoice(params).poll(100. + VALID_S, EITHER) == SURFACE

  def test_not_a_choice(self):
    for level in (road_level.NONE, road_level.EITHER, "", "up"):
      with self.assertRaises(ValueError):
        choose(Params(), level)
    for value in (None, [], "elevated", {}, {"level": "elevated"}, {"level": "either", "t": 1.}, {"level": "elevated", "t": "1"}):
      params = mock.MagicMock(get=lambda key, value=value: value if key == PARAM else None)
      assert RoadLevelChoice(cast(Any, params)).poll(1., EITHER) is None, value
