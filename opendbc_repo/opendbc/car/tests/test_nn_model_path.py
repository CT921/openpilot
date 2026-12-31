"""TOP: get_nn_model_path() only picks the car's own NNFF models (lat_models)"""
import os
import re
import tomllib
import unittest

from opendbc.car.interfaces import TORQUE_NN_MODEL_PATH, TORQUE_SUBSTITUTE_PATH, get_nn_model_path


# the car, alone or with its EPS firmware; a few files lost part of the firmware from their name and are never picked
MODEL_NAME = re.compile(r"^[A-Z0-9_]+( b'.*)?$")


def models() -> list[str]:
  return sorted(f.removesuffix(".json") for f in os.listdir(TORQUE_NN_MODEL_PATH) if f.endswith(".json") and
                MODEL_NAME.match(f.removesuffix(".json")))


class TestNNModelPath(unittest.TestCase):
  def test_every_model_finds_itself(self):
    for model in models():
      car, _, fw = model.partition(" ")
      path, name, exact, _ = get_nn_model_path(car, fw)
      self.assertEqual(model, name, model)
      self.assertTrue(exact, model)
      self.assertEqual(os.path.join(TORQUE_NN_MODEL_PATH, f"{model}.json"), path)

  def test_no_other_cars_model(self):
    # HYUNDAI_IONIQ has no model of its own, HYUNDAI_IONIQ_5's is the closest name (0.93)
    self.assertNotIn("HYUNDAI_IONIQ", {m.partition(" ")[0] for m in models()})
    self.assertEqual((None, None, False, 0.0), get_nn_model_path("HYUNDAI_IONIQ", ""))
    self.assertEqual((None, None, False, 0.0), get_nn_model_path("HYUNDAI_IONIQ", "b'xf1x00NE  MDPS R 1.00 1.06 57700GI000  4NEDR106'"))

  def test_every_car_only_its_own(self):
    # whatever firmware a car has, the model is the car's own (or its substitute's, substitute.toml), alone or with a firmware
    with open(TORQUE_SUBSTITUTE_PATH, "rb") as f:
      substitutes = {car: sub for car, sub in tomllib.load(f).items() if isinstance(sub, str)}
    cars = {m.partition(" ")[0] for m in models()} | set(substitutes)
    for car in cars:
      owners = {car, substitutes.get(car, car)}
      for fw in ("", "b'unknown firmware'", "b'8965B47023x00x00x00x00x00x00'"):
        _, name, _, _ = get_nn_model_path(car, fw)
        self.assertTrue(name is None or any(name == o or name.startswith(f"{o} b'") for o in owners), (car, fw, name))

  def test_unknown_firmware_uses_the_cars_model(self):
    _, name, exact, _ = get_nn_model_path("HYUNDAI_IONIQ_5", "b'xf1x00NE  MDPS R 9.99 9.99 00000XX000  0XXXX000'")
    self.assertEqual("HYUNDAI_IONIQ_5", name)
    self.assertTrue(exact)

  def test_close_firmware(self):
    # one character off from a known firmware: that firmware's model, not exact
    _, name, exact, similarity = get_nn_model_path("HYUNDAI_IONIQ_5", "b'xf1x00NE  MDPS R 1.00 1.06 57700GI000  4NEDR107'")
    assert name is not None
    self.assertTrue(name.startswith("HYUNDAI_IONIQ_5 b'"), name)
    self.assertGreaterEqual(similarity, 0.9)


if __name__ == "__main__":
  unittest.main()
