"""TOP: the driving model dialog's options. (B-69) one option a name: the tici dialog gives back the name, and a pick
that left the list named as one in it was two of the same name, picking it took the other. (B-68) the description
shown as text on tici, which renders HTML"""
from typing import Any, cast
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import top as tici_top
from openpilot.selfdrive.ui.layouts.settings import top_common
from openpilot.system.ui.widgets import DialogResult
from openpilot.top.selfdrive.modeld import driving_models as dm

SHA = "ab" * 32


def entry(model_id: str, name: str) -> dict:
  return {"id": model_id, "name": name, "generation": dm.GENERATION, "sha256": SHA, "size": 1000,
          "urls": [f"https://example.com/{model_id}.onnx"], "description": ""}


class FakeParams:
  def __init__(self, **values):
    self.values = dict(values)

  def get(self, key, block=False, return_default=False):
    return self.values.get(key)


def options(listed, picked=None):
  params = FakeParams(**{dm.LIST_PARAM: {"models": listed}} | ({dm.SELECTED_PARAM: picked} if picked else {}))
  with mock.patch.object(top_common, "tr", lambda t: t):
    return top_common.driving_model_options(cast(Any, params))


class TestDrivingModelNames(OpenpilotTestCase):
  def test_unique(self):
    opts = options([entry("m1", "Model 1"), entry("m2", "Stock Model")], picked=entry("old", "Model 1"))
    assert [(i, n) for i, n, _ in opts] == [("stock", "Stock Model"), ("m1", "Model 1"), ("m2", "Stock Model (m2)"),
                                            ("old", "Model 1 (old)")]

  def test_as_before_without_repeats(self):
    opts = options([entry("m1", "Model 1"), entry("m2", "Model 2")], picked=entry("m2", "Model 2"))
    assert [n for _, n, _ in opts] == ["Stock Model", "Model 1", "Model 2"]

  def test_tici_picks_the_one_picked(self):
    # the pick that left the list, picked again in the tici dialog: it took the list's model of the same name
    opts = options([entry("m1", "Model 1")], picked=entry("old", "Model 1"))
    page = object.__new__(tici_top.TopLayout)
    vars(page).update(_params=mock.MagicMock(), _model_texts=("old", "", ""), _model_dialog=None, _model_texts_t=0.)
    with mock.patch.multiple(tici_top, gui_app=mock.DEFAULT, MultiOptionDialog=mock.DEFAULT, pick_driving_model=mock.DEFAULT,
                             steering=mock.Mock(return_value=False), driving_model_options=mock.Mock(return_value=opts)) as m:
      page._open_model_dialog()
      names, current = m["MultiOptionDialog"].call_args.args[1:3]
      assert current == "Model 1 (old)" and names.count("Model 1") == 1
      m["MultiOptionDialog"].return_value.selection = current
      m["MultiOptionDialog"].call_args.kwargs["callback"](DialogResult.CONFIRM)
      assert m["pick_driving_model"].call_args.args[1].id == "old"

  def test_description_is_text(self):
    # B-68: the list's description (and model_manager's error) as text on tici, not markup
    assert top_common.driving_model_html("<h1>big</h1> & co\nnext") == "&lt;h1&gt;big&lt;/h1&gt; &amp; co<br>next"
