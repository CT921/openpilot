"""TOP (B-07): what modeld checks of a driving model picked in settings (top/selfdrive/modeld/model_checks.py)"""
import ast
import os
import tempfile
from pathlib import Path

import numpy as np

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.selfdrive.modeld.parse_model_outputs import Parser
from openpilot.top.selfdrive.modeld import driving_models as dm
from openpilot.top.selfdrive.modeld import model_checks as mc
from openpilot.top.selfdrive.modeld.tests.test_driving_models import FakeParams, entry, make_model, use_models_dir

MC = ModelConstants
# the raw outputs' widths the parser and modeld read in the stock model
WIDTHS = {
  'plan': 2 * MC.IDX_N * MC.PLAN_WIDTH, 'desire_state': MC.DESIRE_PRED_WIDTH, 'pose': 2 * MC.POSE_WIDTH,
  'wide_from_device_euler': 2 * MC.WIDE_FROM_DEVICE_WIDTH, 'road_transform': 2 * MC.POSE_WIDTH,
  'lane_lines': 2 * MC.NUM_LANE_LINES * MC.IDX_N * MC.LANE_LINES_WIDTH,
  'road_edges': 2 * MC.NUM_ROAD_EDGES * MC.IDX_N * MC.LANE_LINES_WIDTH, 'lane_lines_prob': 2 * MC.NUM_LANE_LINES,
  'desire_pred': MC.DESIRE_PRED_LEN * MC.DESIRE_PRED_WIDTH, 'meta': 55, 'lead_prob': MC.LEAD_MHP_SELECTION,
  'lead': 2 * MC.LEAD_MHP_SELECTION * MC.LEAD_TRAJ_LEN * MC.LEAD_WIDTH,
}
INPUTS = {'desire': ((1, MC.DESIRE_LEN), np.dtype(np.float32)), 'traffic_convention': ((1, 2), np.dtype(np.float32)),
          'action_t': ((1, 2), np.dtype(np.float32)), 'new_img': ((1, 12, 128, 256), np.dtype(np.uint8))}


def models_dir():
  with tempfile.TemporaryDirectory() as d:
    yield Path(d)


def layout(**widths: int) -> dict[str, slice]:
  slices, at = {}, 0
  for name, width in (WIDTHS | widths).items():
    slices[name] = slice(at, at + width)
    at += width
  return slices


def outputs(slices: dict[str, slice], fill: float = 0.1) -> dict[str, np.ndarray]:
  raw = np.full(max(s.stop for s in slices.values()), fill, dtype=np.float32)
  return Parser().parse_outputs({name: raw[np.newaxis, s] for name, s in slices.items()})


def get_action(model_output, prev_action, lat_action_t, long_action_t, v_ego):
  # modeld's get_action_from_model reads these (modeld.py imports tinygrad)
  if 'action' in model_output:
    _ = model_output['action'][0, 0], model_output['action'][0, 1]
  else:
    _ = model_output['plan'][0][:, 3:6], model_output['plan'][0][:, 12:15]
  return prev_action


class TestModelChecks(OpenpilotTestCase):
  def test_the_stock_layout(self):
    self.assertEqual(mc.interface_problems(INPUTS, layout()), [])
    mc.exercise_outputs(outputs(layout()), get_action)
    mc.exercise_outputs(outputs(layout(action=2)), get_action)

  def test_inputs_modeld_cant_feed(self):
    # TOP (B-07): pack_inputs made float32 views of whatever the model had: another dtype or size went in reinterpreted
    # or broadcast
    for name, spec in (("desire", ((1, 25, MC.DESIRE_LEN), np.dtype(np.float32))), ("traffic_convention", ((1, 2), np.dtype(np.float16))),
                       ("action_t", ((1, 3), np.dtype(np.float32)))):
      with self.subTest(name):
        self.assertTrue(mc.interface_problems(INPUTS | {name: spec}, layout()))
    missing = dict(INPUTS)
    del missing['action_t']
    self.assertTrue(mc.interface_problems(missing, layout()))

  def test_outputs_narrower_than_read(self):
    # meta, lead_prob, action: read by index on the first frame of a drive (an IndexError on every frame)
    for widths in ({"meta": 30}, {"lead_prob": 2}, {"lane_lines_prob": 4}, {"action": 1}):
      with self.subTest(**widths):
        self.assertTrue(mc.interface_problems(INPUTS, layout(**widths)))
    for widths in ({"meta": 6}, {"lead_prob": 2}):
      with self.subTest(exercised=widths), self.assertRaises((IndexError, ValueError)):
        mc.exercise_outputs(outputs(layout(**widths)), get_action)
    # meta 30 wide: the slices past it come out short, no error: only the width check sees it
    mc.exercise_outputs(outputs(layout(meta=30)), get_action)

  def test_output_that_isnt_finite(self):
    with self.assertRaises(ValueError):
      mc.exercise_outputs(outputs(layout(), fill=np.nan), get_action)

  def test_cleared_only_after_driving_a_while(self, models_dir):
    # TOP (B-07): the marker was cleared as soon as the warmup passed: F-09's compile again and stock fallback never came
    use_models_dir(self, models_dir)
    model = make_model()
    dm.pkl_path(model).write_bytes(b"compiled again")
    dm.failed_marker(model).touch()
    picked = mc.PickedModel(model)
    for _ in range(mc.LOADED_AFTER_FRAMES - 1):
      picked.frame_published()
    assert dm.failed_marker(model).exists()
    picked.frame_published()
    assert not dm.failed_marker(model).exists()

  def test_failing_while_driving(self, models_dir):
    # compiled again once, then given up: not loaded again (it was, at every restart of modeld)
    use_models_dir(self, models_dir)
    model = make_model()
    params = FakeParams(DrivingModel=entry())
    dm.pkl_path(model).write_bytes(b"pkl")
    assert mc.PickedModel(model).failed()
    assert dm.compiled_model(params) is None  # compiling again
    dm.pkl_path(model).write_bytes(b"compiled again")
    assert dm.compiled_model(params) is not None
    assert not mc.PickedModel(model).failed()
    assert dm.gave_up(model) and dm.compiled_model(params) is None

  def test_modeld_uses_them(self):
    # modeld.py imports tinygrad: its use of the checks, read from its source
    tree = ast.parse(open(os.path.join(BASEDIR, "openpilot", "selfdrive", "modeld", "modeld.py")).read())
    load = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "load_small_model")
    calls = {n.func.id for n in ast.walk(load) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert {"interface_problems", "exercise_outputs", "PickedModel"} <= calls and "compile_loaded" not in calls
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    attrs = {n.func.attr for n in ast.walk(main) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert {"frame_published", "failed"} <= attrs
