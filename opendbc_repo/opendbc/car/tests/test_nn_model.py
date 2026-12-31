"""TOP: FluxModel's sigmoid (the NNFF models' activation) gives what it did with a mask for each side of 0, bit for bit"""
import os
import unittest

import numpy as np

from opendbc.car.interfaces import TORQUE_NN_MODEL_PATH, FluxModel


def two_masks(x):
  """as it was"""
  x = np.clip(x, -500.0, 500.0)
  positive = x >= 0
  result = np.zeros_like(x, dtype=np.float32)
  exp_neg_x = np.exp(-x[positive])
  result[positive] = 1.0 / (1.0 + exp_neg_x)
  exp_x = np.exp(x[~positive])
  result[~positive] = exp_x / (1.0 + exp_x)
  return result


class TestSigmoid(unittest.TestCase):
  def setUp(self):
    self.model = FluxModel(os.path.join(TORQUE_NN_MODEL_PATH, "TOYOTA_PRIUS_V.json"))

  def assert_same(self, x):
    with np.errstate(all="raise", under="ignore"):
      result = self.model.sigmoid(x)
    self.assertEqual(np.float32, result.dtype)
    np.testing.assert_array_equal(two_masks(x), result)

  def test_same_numbers(self):
    rng = np.random.default_rng(0)
    for scale in (0.1, 1.0, 10.0, 100.0):
      for size in (1, 3, 7, 14, 200):  # the layers are a few wide: whole and part of a vector register
        self.assert_same(rng.normal(0, scale, (1, size)).astype(np.float32))

  def test_ends(self):
    # no overflow, however far out
    self.assert_same(np.array([[0.0, -0.0, 88.0, -88.0, 103.0, -103.0, 500.0, -500.0, 1e4, -1e4, 3e38, -3e38]], dtype=np.float32))
    ends = self.model.sigmoid(np.array([[np.inf, -np.inf, np.nan]], dtype=np.float32))[0]
    self.assertEqual([1.0, 0.0], ends[:2].tolist())
    self.assertTrue(np.isnan(ends[2]))  # LatControlTorque looks for it (F-22)

  def test_same_torque(self):
    rng = np.random.default_rng(1)
    inputs = [[float(v), *rng.normal(0, 1, self.model.input_size - 1).tolist()] for v in rng.uniform(0, 40, 200)]
    new = [self.model.evaluate(x) for x in inputs]
    self.model.sigmoid = two_masks
    self.assertEqual([self.model.evaluate(x) for x in inputs], new)


if __name__ == "__main__":
  unittest.main()
