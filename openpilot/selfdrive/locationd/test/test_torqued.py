from unittest import mock

from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.locationd import torqued
from openpilot.selfdrive.locationd.torqued import TorqueEstimator


class TestTorqued(OpenpilotTestCase):
  def test_cal_percent(self):
    est = TorqueEstimator(car.CarParams())
    msg = est.get_msg()
    assert msg.lateralTorqueParameters.calPerc == 0

    for (low, high), min_pts in zip(est.filtered_points.buckets.keys(),
                                    est.filtered_points.buckets_min_points.values(), strict=True):
      for _ in range(int(min_pts)):
        est.filtered_points.add_point((low + high) / 2.0, 0.0)

    # enough bucket points, but not enough total points
    msg = est.get_msg()
    assert msg.lateralTorqueParameters.calPerc == (len(est.filtered_points) / est.min_points_total * 100 + 100) / 2

    # add enough points to bucket with most capacity
    key = list(est.filtered_points.buckets)[0]
    for _ in range(est.min_points_total - len(est.filtered_points)):
      est.filtered_points.add_point((key[0] + key[1]) / 2.0, 0.0)

    msg = est.get_msg()
    assert msg.lateralTorqueParameters.calPerc == 100

  def test_learning_frozen_only_while_the_nn_drives(self):
    # TOP: the NNFF toggle on a car without an NN model runs the official controller, which needs the learned values
    Params().put_bool("NNFF", True, block=True)
    new = {"latAccelFactor": 9.0, "latAccelOffset": 0.0, "frictionCoefficient": 0.1}
    for nn_runs in (False, True):
      with mock.patch.object(torqued, "nnff_active", return_value=nn_runs):
        est = TorqueEstimator(car.CarParams())
      before = est.filtered_params["latAccelFactor"].x
      est.update_params(new)
      assert est.nnff == nn_runs
      assert (est.filtered_params["latAccelFactor"].x == before) == nn_runs, nn_runs
