from unittest import mock

from openpilot.common.hardware.comma.amplifier import CONFIGS, Amplifier
from openpilot.common.test import OpenpilotTestCase


class TestAmplifierModel(OpenpilotTestCase):
  """TOP (F-72): a model without an amplifier config was a KeyError, hardwared crashed at every start"""

  def test_unknown_model(self):
    amp = Amplifier()
    with mock.patch.object(amp, "set_configs", return_value=True) as set_configs:
      assert not amp.initialize_configuration("comma something")
      set_configs.assert_not_called()  # the amplifier left as it is
      for model in CONFIGS:
        assert amp.initialize_configuration(model)
      assert set_configs.call_count == len(CONFIGS)
