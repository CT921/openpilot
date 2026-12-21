"""TOP (B-07): what modeld checks of a driving model picked in settings, before and while driving with it.

The stock model is a fixed asset, a picked one any ONNX on the list: other inputs, outputs narrower than the code
reading them, NaN. Checked only by its host input names and one warmup run, one that got through failed on every frame
of the drive (an IndexError at the first meta or lead_prob read, a NaN let through), and modeld restarted into the same
model: the failed marker was already cleared, so F-09's compile again and stock fallback never came.
"""
from collections.abc import Callable, Mapping
import math

import numpy as np

import openpilot.cereal.messaging as messaging
from openpilot.cereal import log
from openpilot.selfdrive.modeld.constants import Meta, ModelConstants
from openpilot.selfdrive.modeld.fill_model_msg import PublishState, fill_driving_model_data, fill_model_msg, fill_pose_msg
from openpilot.top.selfdrive.modeld.driving_models import DrivingModel, compile_loaded, discard_failed_compile
from openpilot.top.selfdrive.modeld.light_warp import LIGHT_INPUT

# what ModelState.run puts in the inputs it fills on the host: float32 views of these many values (a model wanting
# another dtype or size got them reinterpreted, or broadcast, silently)
HOST_INPUT_SIZES = {'desire': ModelConstants.DESIRE_LEN, 'traffic_convention': 2, 'action_t': 2}
# outputs the parser takes at any width, and the width the code reading them needs (the others it reshapes, which
# fails on another size)
OUTPUT_WIDTHS = {
  'lane_lines_prob': 2 * ModelConstants.NUM_LANE_LINES,  # [0, 1::2]
  'meta': Meta.RIGHT_BLINKER.stop,                       # the Meta slices
  'lead_prob': ModelConstants.LEAD_MHP_SELECTION,        # [0, i] for each lead
}
MIN_OUTPUT_WIDTHS = {'action': 2}  # when there's one: [0, 0] and [0, 1]
LOADED_AFTER_FRAMES = 100  # published by the picked model (5 s) before its failed marker is cleared


def slice_width(s: slice) -> int:
  return len(range(*s.indices(1 << 30)))


def interface_problems(input_shapes: Mapping[str, tuple[tuple[int, ...], np.dtype]],
                       output_slices: Mapping[str, slice]) -> list[str]:
  """what modeld's code can't feed or read in a model's inputs (name: (shape, dtype)) and outputs (name: slice)"""
  problems = []
  for name, size in HOST_INPUT_SIZES.items():
    if name not in input_shapes:
      problems.append(f"no {name} input")
      continue
    shape, dtype = input_shapes[name]
    if math.prod(shape) != size or np.dtype(dtype) != np.float32:
      problems.append(f"input {name} is {np.dtype(dtype)} {tuple(shape)}, modeld gives it {size} float32")
  if LIGHT_INPUT in input_shapes and np.dtype(input_shapes[LIGHT_INPUT][1]) != np.uint8:
    problems.append(f"input {LIGHT_INPUT} is {np.dtype(input_shapes[LIGHT_INPUT][1])}, the light warp makes uint8")
  for name, width in OUTPUT_WIDTHS.items():
    if name not in output_slices:
      problems.append(f"no {name} output")
    elif slice_width(output_slices[name]) != width:
      problems.append(f"output {name} is {slice_width(output_slices[name])} wide, modeld reads {width}")
  for name, width in MIN_OUTPUT_WIDTHS.items():
    if name in output_slices and slice_width(output_slices[name]) < width:
      problems.append(f"output {name} is {slice_width(output_slices[name])} wide, modeld reads {width}")
  return problems


def exercise_outputs(outputs: dict[str, np.ndarray], get_action: Callable) -> None:
  """the warmup's parsed outputs through everything modeld does with them on a frame, with stand-in state: a missing
  or narrower output, or one that isn't finite, fails here, while the stock model can still be loaded"""
  for name, value in outputs.items():
    if not np.all(np.isfinite(value)):
      raise ValueError(f"output {name} isn't finite")
  action = get_action(outputs, log.ModelDataV2.Action(), 0.2, 0.2, 0.)
  model_msg = messaging.new_message('modelV2')
  fill_model_msg(model_msg, outputs, action, PublishState(), 0, 0, 0, 0., 0, 0., False)  # frame 0: confidence too
  desire_state = model_msg.modelV2.meta.desireState
  _ = desire_state[log.Desire.laneChangeLeft] + desire_state[log.Desire.laneChangeRight]
  fill_driving_model_data(messaging.new_message('drivingModelData'), model_msg)
  fill_pose_msg(messaging.new_message('cameraOdometry'), outputs, 0, 0, 0, False)


class PickedModel:
  """the picked model modeld drives with: cleared of its failed marker once it published LOADED_AFTER_FRAMES (not as
  soon as it loaded), or marked failed (F-09: compiled again once, then given up) when it fails while driving"""

  def __init__(self, entry: DrivingModel):
    self.entry = entry
    self.published = 0

  def frame_published(self) -> None:
    self.published += 1
    if self.published == LOADED_AFTER_FRAMES:
      compile_loaded(self.entry)

  def failed(self) -> bool:
    """True if it's compiled again, False if it's given up (it failed once already)"""
    return discard_failed_compile(self.entry)
