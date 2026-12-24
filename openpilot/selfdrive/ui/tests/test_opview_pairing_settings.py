"""TOP: a new opview pairing code from the settings: comma 3/3X's TOP page, the comma four's pairing code card"""
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import top, top_common
from openpilot.selfdrive.ui.mici.layouts.settings import top as mici_top
from openpilot.system.ui.widgets import DialogResult


class TestPairingReset(OpenpilotTestCase):
  def test_shown_code_follows(self):
    # under Enable opview and Navigation: the code was read once, the old one stayed there after a reset
    codes = ["123456", "654321"]
    clock = [100.]
    with mock.patch.object(top_common, "pairing_code", side_effect=lambda params: codes[0]) as read, \
         mock.patch.object(top_common.time, "monotonic", lambda: clock[0]):
      text = top_common.opview_description(mock.Mock(), "desc")
      for _ in range(50):
        assert "123456" in text()
      assert read.call_count == 1  # not every frame
      codes.pop(0)
      clock[0] += top_common.PAIRING_READ_S
      assert "654321" in text() and "123456" not in text()

  def test_comma_three(self):
    params = mock.Mock()
    with mock.patch.multiple(top, gui_app=mock.DEFAULT, ConfirmDialog=mock.DEFAULT, reset_pairing_code=mock.DEFAULT) as mocks:
      top.TopLayout._pairing_reset_prompt(cast(Any, SimpleNamespace(_params=params)))
      done = mocks["ConfirmDialog"].call_args.kwargs["callback"]
      done(DialogResult.CANCEL)
      assert not mocks["reset_pairing_code"].called
      done(DialogResult.CONFIRM)
      mocks["reset_pairing_code"].assert_called_once_with(params)

  def test_comma_four(self):
    params, card = mock.Mock(), mock.Mock()
    with mock.patch.multiple(mici_top, gui_app=mock.DEFAULT, BigConfirmationDialog=mock.DEFAULT, reset_pairing_code=mock.DEFAULT) as mocks:
      mocks["reset_pairing_code"].return_value = "654321"
      mici_top.TopLayoutMici._pairing_reset_prompt(cast(Any, SimpleNamespace(_params=params, _show_code=card, _curve_reset_icon=None)))
      assert not mocks["reset_pairing_code"].called  # once it's slid
      mocks["BigConfirmationDialog"].call_args.args[2]()
      mocks["reset_pairing_code"].assert_called_once_with(params)
      card.assert_called_once_with("654321")
