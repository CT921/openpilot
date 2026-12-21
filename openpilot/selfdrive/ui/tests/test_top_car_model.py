"""TOP: the forced car model on the small (mici) settings panel"""
import inspect
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings.top_common import CAR_MODEL_DESC, NOT_SELECTED
from openpilot.selfdrive.ui.mici.layouts.settings.top import AUTO_DETECT, TopLayoutMici


class FakeParams:
  def __init__(self, car):
    self.car = car

  def get(self, key, block=False, return_default=False):
    assert key == "CarModel"
    return self.car


def panel(car) -> TopLayoutMici:
  p = object.__new__(TopLayoutMici)  # just what _car_value reads, no UI
  vars(p).update(_params=FakeParams(car), _car_list_loading=False)
  return p


class TestMiciCarModel(OpenpilotTestCase):
  def test_automatic(self):
    # the opview app writes NOT_SELECTED for automatic detection, launch_env.sh reads it that way too
    for car in (None, "", NOT_SELECTED):
      assert panel(car)._selected_car() == "" and panel(car)._car_value() == AUTO_DETECT, car

  def test_forced(self):
    assert panel("TOYOTA_PRIUS_V")._selected_car() == "TOYOTA_PRIUS_V"
    # elide_value measures with the loaded font: no UI here
    with mock.patch("openpilot.selfdrive.ui.mici.layouts.settings.top.elide_value", side_effect=lambda s: s):
      assert panel("TOYOTA_PRIUS_V")._car_value() == "TOYOTA PRIUS V"

  def test_says_it_applies_after_a_restart(self):
    # TOP (F-14): launch_env.sh reads it when the device starts; the tici's settings said so, the mici's said nothing
    assert "description=tr(CAR_MODEL_DESC)" in inspect.getsource(TopLayoutMici.__init__)
    assert "Reboot the device to apply." in CAR_MODEL_DESC


class WritableParams:
  def __init__(self):
    self.values: dict[str, str] = {}

  def get(self, key, block=False, return_default=False):
    return self.values.get(key)

  def put(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


class TestCarModelOnlyOffroad(OpenpilotTestCase):
  # TOP (F-14): it applies once the device restarts: a change on the road looked applied and wasn't. Only offroad (force
  # offroad too), as in opview, checked again when the dialog is confirmed
  def test_tici(self):
    from openpilot.selfdrive.ui.layouts.settings import top as tici_top
    from openpilot.system.ui.widgets import DialogResult
    for offroad in (True, False):
      page = object.__new__(tici_top.TopLayout)
      params = WritableParams()
      vars(page).update(_params=params, _car_list=["TOYOTA_PRIUS_V"], _car_dialog=None)
      state = mock.MagicMock()
      state.is_offroad.return_value = True
      with mock.patch.multiple(tici_top, ui_state=state, gui_app=mock.DEFAULT, MultiOptionDialog=mock.DEFAULT, tr=lambda t: t) as m:
        m["MultiOptionDialog"].return_value.selection = "TOYOTA_PRIUS_V"
        page._show_car_dialog()
        state.is_offroad.return_value = offroad  # onroad while the dialog was open
        m["MultiOptionDialog"].call_args.kwargs["callback"](DialogResult.CONFIRM)
      assert (params.values.get("CarModel") == "TOYOTA_PRIUS_V") == offroad, offroad

  def test_mici(self):
    from openpilot.selfdrive.ui.mici.layouts.settings import top as mici_top
    for offroad in (True, False):
      page = object.__new__(TopLayoutMici)
      params = WritableParams()
      params.values["CarModel"] = "TOYOTA_PRIUS_V"
      vars(page).update(_params=params, _car_list=["TOYOTA_PRIUS_V", "TOYOTA_RAV4"], _car_btn=mock.MagicMock(),
                        _car_list_loading=False)
      state = mock.MagicMock()
      state.is_offroad.return_value = offroad
      with mock.patch.multiple(mici_top, ui_state=state, gui_app=mock.DEFAULT, CompactOptionDialog=mock.DEFAULT,
                               elide_value=lambda s: s) as m:
        m["CompactOptionDialog"].return_value.get_selected_option.return_value = "TOYOTA_RAV4"
        page._show_model_dialog("TOYOTA")
        m["CompactOptionDialog"].call_args.kwargs["right_btn_callback"]()
        assert params.values["CarModel"] == ("TOYOTA_RAV4" if offroad else "TOYOTA_PRIUS_V"), offroad
        m["CompactOptionDialog"].return_value.get_selected_option.return_value = AUTO_DETECT
        page._show_car_dialog()
        m["CompactOptionDialog"].call_args.kwargs["right_btn_callback"]()  # automatic detection
        assert ("CarModel" in params.values) != offroad, offroad

  def test_buttons(self):
    # the buttons themselves, set where the pages are built: only offroad
    from openpilot.selfdrive.ui.layouts.settings import top as tici_top
    assert "enabled=lambda: not self._car_list_loading and ui_state.is_offroad())" in inspect.getsource(tici_top.TopLayout.__init__)
    assert "set_enabled(lambda: not self._car_list_loading and ui_state.is_offroad())" in inspect.getsource(TopLayoutMici.__init__)
