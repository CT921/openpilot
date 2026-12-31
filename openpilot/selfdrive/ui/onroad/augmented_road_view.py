import os
import time
from collections.abc import Callable
from typing import Any
import numpy as np
import raylib_nb as rl
from openpilot.cereal import log
from openpilot.cereal.visionipc import VisionStreamType
from openpilot.selfdrive.ui import UI_BORDER_SIZE
from openpilot.selfdrive.ui.ui_state import ui_state, UIStatus
from openpilot.selfdrive.ui.onroad.alert_renderer import AlertRenderer
from openpilot.selfdrive.ui.onroad.driver_state import DriverStateRenderer
from openpilot.selfdrive.ui.onroad.top_hud import TopHudRenderer
from openpilot.selfdrive.ui.onroad.top_model import TopModelRenderer
from openpilot.selfdrive.ui.onroad.top_navigation import TopNavigationPanel, in_map_tap_area, panel_shown, split_rect
from openpilot.selfdrive.ui.onroad.cameraview import CameraView
from openpilot.system.ui.lib.application import gui_app
from openpilot.common.transformations.camera import DEVICE_CAMERAS, DeviceCameraConfig, view_frame_from_device_frame
from openpilot.common.transformations.orientation import rot_from_euler

OpState = log.SelfdriveState.OpenpilotState
CALIBRATED = log.ExtrinsicsCalibration.Status.calibrated
NARROW_ROAD_CAM = VisionStreamType.VISION_STREAM_NARROW_ROAD
WIDE_CAM = VisionStreamType.VISION_STREAM_WIDE_ROAD
DEFAULT_DEVICE_CAMERA = DEVICE_CAMERAS["tici", "ar0231"]

BORDER_COLORS = {
  UIStatus.DISENGAGED: rl.Color(0x12, 0x28, 0x39, 0xFF),  # Blue for disengaged state
  UIStatus.OVERRIDE: rl.Color(0x89, 0x92, 0x8D, 0xFF),  # Gray for override state
  UIStatus.ENGAGED: rl.Color(0x16, 0x7F, 0x40, 0xFF),  # Green for engaged state
}
ALKA_BORDER_COLOR = rl.Color(0x6f, 0xc0, 0xc9, 0xf1)  # TOP: lateral only (ALKA) active while disengaged

# TOP: blinker / blind spot indicator on the left and right part of the border (from dragonpilot)
INDICATOR_COLOR_BLINKER = rl.Color(0, 0xff, 0, 0xff)
INDICATOR_COLOR_BSM = rl.Color(0xff, 0xff, 0, 0xff)
INDICATOR_BLINK_STD = 0.4  # s
INDICATOR_BLINK_FAST = 0.2  # s, blinker towards a car in the blind spot
INDICATOR_WIDTH = 0.2  # share of the screen width

# TOP: screen taps
PERSONALITY_TAP_MARGIN = 24  # around the driving personality's icon and the acceleration personality's gauge: half of what's between them
DOUBLE_TAP_TIME = 0.5  # s
DOUBLE_TAP_DISTANCE = 250  # between the two, on the 2160 wide screen: further apart they're two taps

WIDE_CAM_MAX_SPEED = 5.0  # m/s (11 mph)
ROAD_CAM_MIN_SPEED = 10.0  # m/s (22 mph)
INF_POINT = np.array([1000.0, 0.0, 0.0])


class SideIndicator:
  def __init__(self):
    self.show = False
    self.color = INDICATOR_COLOR_BLINKER
    self._start = 0.0

  def update(self, blinker: bool, bsm: bool) -> None:
    now = time.monotonic()
    if not blinker and not bsm:
      self.show = False
      self._start = now
      return
    if blinker:
      self.color = INDICATOR_COLOR_BSM if bsm else INDICATOR_COLOR_BLINKER
      period = INDICATOR_BLINK_FAST if bsm else INDICATOR_BLINK_STD
      self.show = int((now - self._start) / period) % 2 == 1
    else:
      self.color = INDICATOR_COLOR_BSM
      self.show = True


class AugmentedRoadView(CameraView):
  def __init__(self, stream_type: VisionStreamType = VisionStreamType.VISION_STREAM_NARROW_ROAD):
    super().__init__("camerad", stream_type)
    self._set_placeholder_color(BORDER_COLORS[UIStatus.DISENGAGED])

    self.device_camera: DeviceCameraConfig | None = None
    self.view_from_calib = view_frame_from_device_frame.copy()
    self.view_from_wide_calib = view_frame_from_device_frame.copy()

    self._matrix_cache_key = (0, 0.0, 0.0, stream_type)
    self._cached_matrix: np.ndarray | None = None
    self._content_rect = rl.Rectangle()

    self.model_renderer = TopModelRenderer()
    self._hud_renderer = TopHudRenderer()
    self.alert_renderer = AlertRenderer()
    self.driver_state_renderer = DriverStateRenderer()
    self._lite = bool(os.getenv("LITE"))  # no driver camera
    self._indicator_left = SideIndicator()
    self._indicator_right = SideIndicator()
    self._last_tap_t = 0.0
    self._navigation = TopNavigationPanel()  # TOP
    self._last_map_tap_t = 0.0
    self._last_map_tap_pos = (0., 0.)
    self._icon_pressed: Callable[[Any, float], bool] | None = None  # what the icon pressed on does
    self._destination_was_set = ui_state.nav_destination_set

  def _render(self, rect):
    # Only render when system is started to avoid invalid data access
    if not ui_state.started:
      self._navigation.road_level.hide()
      return

    # TOP: navigation's panel on the right, the camera in the rest
    self._show_map_for_new_destination()
    rect, nav_rect = split_rect(rect, panel_shown(ui_state.navigation_enabled, ui_state.nav_destination_set, ui_state.map_always_on,
                                                  ui_state.map_panel_shown))
    if nav_rect is not None:
      self._navigation.render(nav_rect)
    else:
      self._navigation.road_level.hide()

    self._switch_stream_if_needed(ui_state.sm)

    # Update calibration before rendering
    self._update_calibration()

    # Create inner content area with border padding
    self._content_rect = rl.Rectangle(
      rect.x + UI_BORDER_SIZE,
      rect.y + UI_BORDER_SIZE,
      rect.width - 2 * UI_BORDER_SIZE,
      rect.height - 2 * UI_BORDER_SIZE,
    )

    # Enable scissor mode to clip all rendering within content rectangle boundaries
    # This creates a rendering viewport that prevents graphics from drawing outside the border
    rl.begin_scissor_mode(
      int(self._content_rect.x),
      int(self._content_rect.y),
      int(self._content_rect.width),
      int(self._content_rect.height)
    )

    # Render the base camera view
    super()._render(self._content_rect)

    # Draw all UI overlays
    self.model_renderer.render(self._content_rect)
    self._hud_renderer.render(self._content_rect)
    self.alert_renderer.render(self._content_rect)
    if not self._lite:
      self.driver_state_renderer.render(self._content_rect)

    # Custom UI extension point - add custom overlays here
    # Use self._content_rect for positioning within camera bounds

    # End clipping region
    rl.end_scissor_mode()

    # Draw colored border based on driving state
    self._draw_border(rect)

  def _handle_mouse_press(self, mouse_pos):
    hud = self._hud_renderer
    self._icon_pressed = None
    if hud.user_interacting():
      return
    if self._navigation.road_level.tap(mouse_pos):  # TOP: on the map, before its double tap
      return
    # TOP: the driving personality's icon and the acceleration personality's gauge: on the right third too, before its double tap.
    # They change how it drives: once the finger's lifted on it as well, as on the comma four. A brush over it does nothing
    for on_it, tap in ((hud.on_personality, hud.tap_personality), (hud.on_accel_personality, hud.tap_accel_personality)):
      if on_it(mouse_pos, PERSONALITY_TAP_MARGIN):
        self._icon_pressed = tap
        return
    if self._handle_map_tap(mouse_pos):
      return
    self._handle_double_tap()
    if self._click_callback is not None:
      self._click_callback()

  def _handle_map_tap(self, mouse_pos) -> bool:
    """TOP: with the map always on (MapAlwaysOn), a double tap on the right third shows or hides the map panel (kept for
    the next drive). Taps there don't open the sidebar, or a double tap would flash it. Returns True if handled."""
    if not ui_state.map_always_on or not in_map_tap_area(self._rect, mouse_pos.x):
      return False
    now = time.monotonic()
    x, y = self._last_map_tap_pos
    if now - self._last_map_tap_t < DOUBLE_TAP_TIME and abs(mouse_pos.x - x) + abs(mouse_pos.y - y) <= DOUBLE_TAP_DISTANCE:
      self._set_map_shown(not ui_state.map_panel_shown)
      self._last_map_tap_t = 0.0
    else:
      self._last_map_tap_t, self._last_map_tap_pos = now, (mouse_pos.x, mouse_pos.y)
    return True

  def _show_map_for_new_destination(self):
    """TOP: with the map always on, a new destination shows the panel: its turns aren't hidden by a double tap before"""
    if ui_state.nav_destination_set and not self._destination_was_set and ui_state.navigation_enabled and ui_state.map_always_on:
      self._set_map_shown(True)
    self._destination_was_set = ui_state.nav_destination_set

  def _set_map_shown(self, shown: bool):
    ui_state.map_panel_shown = shown  # this frame, before the params are read again
    ui_state.params.put_bool("MapPanelShown", shown)

  def _handle_double_tap(self) -> None:
    """TOP: double tap to toggle experimental mode, only for cars without the steering wheel buttons. (The driving personality
    was the bottom left corner's, 384 px of it, on those cars alone: now its icon's, on all.)"""
    if ui_state.steering_wheel_car:
      return

    if ui_state.experimental_mode_via_wheel and ui_state.has_longitudinal_control:
      now = time.monotonic()
      if now - self._last_tap_t < DOUBLE_TAP_TIME:
        ui_state.params.put_bool("ExperimentalMode", not ui_state.params.get_bool("ExperimentalMode"))
        self._last_tap_t = 0.0
      else:
        self._last_tap_t = now

  def _handle_mouse_release(self, mouse_pos):
    # We only call click callback on press
    tap, self._icon_pressed = self._icon_pressed, None
    if tap is not None:
      tap(mouse_pos, PERSONALITY_TAP_MARGIN)

  def _draw_border(self, rect: rl.Rectangle):
    rl.draw_rectangle_lines_ex(rect, UI_BORDER_SIZE, rl.BLACK)
    border_roundness = 0.12
    border_color = BORDER_COLORS.get(ui_state.status, BORDER_COLORS[UIStatus.DISENGAGED])
    if ui_state.alka_active and ui_state.status == UIStatus.DISENGAGED:
      border_color = ALKA_BORDER_COLOR
    border_rect = rl.Rectangle(rect.x + UI_BORDER_SIZE, rect.y + UI_BORDER_SIZE,
                               rect.width - 2 * UI_BORDER_SIZE, rect.height - 2 * UI_BORDER_SIZE)
    rl.draw_rectangle_rounded_lines_ex(border_rect, border_roundness, 10, UI_BORDER_SIZE, border_color)

    # TOP: blinker / blind spot indicators
    cs = ui_state.sm['carState']
    self._indicator_left.update(cs.leftBlinker, cs.leftBlindspot)
    self._indicator_right.update(cs.rightBlinker, cs.rightBlindspot)
    width = int(rect.width * INDICATOR_WIDTH)
    for indicator, x in ((self._indicator_left, rect.x), (self._indicator_right, rect.x + rect.width - width)):
      if indicator.show:
        rl.begin_scissor_mode(int(x), int(rect.y), width, int(rect.height))
        rl.draw_rectangle_rounded_lines_ex(border_rect, border_roundness, 10, UI_BORDER_SIZE, indicator.color)
        rl.end_scissor_mode()

  def _switch_stream_if_needed(self, sm):
    if sm['carParams'].openpilotLongitudinalControl and WIDE_CAM in self.available_streams:
      v_ego = sm['carState'].vEgo
      if v_ego < WIDE_CAM_MAX_SPEED:
        target = WIDE_CAM
      elif v_ego > ROAD_CAM_MIN_SPEED:
        target = NARROW_ROAD_CAM
      else:
        # Hysteresis zone - keep current stream
        target = self.stream_type
    else:
      target = NARROW_ROAD_CAM

    if self.stream_type != target:
      self.switch_stream(target)

  def _update_calibration(self):
    # Update device camera if not already set
    sm = ui_state.sm
    if not self.device_camera and sm.seen['narrowRoadCameraState'] and sm.seen['deviceState']:
      self.device_camera = DEVICE_CAMERAS[(str(sm['deviceState'].deviceType), str(sm['narrowRoadCameraState'].sensor))]

    # Check if camera calibration data is available and valid
    if not (sm.updated["extrinsicsCalibration"] and sm.valid['extrinsicsCalibration']):
      return

    calib = sm['extrinsicsCalibration']
    if len(calib.rpyCalib) != 3 or calib.calStatus != CALIBRATED:
      return

    # Update view_from_calib matrix
    device_from_calib = rot_from_euler(calib.rpyCalib)
    self.view_from_calib = view_frame_from_device_frame @ device_from_calib

    # Update wide calibration if available
    if hasattr(calib, 'wideFromDeviceEuler') and len(calib.wideFromDeviceEuler) == 3:
      wide_from_device = rot_from_euler(calib.wideFromDeviceEuler)
      self.view_from_wide_calib = view_frame_from_device_frame @ wide_from_device @ device_from_calib

  def _calc_frame_matrix(self, rect: rl.Rectangle) -> np.ndarray:
    # Check if we can use cached matrix
    cache_key = (
      ui_state.sm.recv_frame['extrinsicsCalibration'],
      self._content_rect.width,
      self._content_rect.height,
      self.stream_type
    )
    if cache_key == self._matrix_cache_key and self._cached_matrix is not None:
      return self._cached_matrix

    # Get camera configuration
    device_camera = self.device_camera or DEFAULT_DEVICE_CAMERA
    is_wide_camera = self.stream_type == WIDE_CAM
    intrinsic = device_camera.wide_road.intrinsics if is_wide_camera else device_camera.narrow_road.intrinsics
    calibration = self.view_from_wide_calib if is_wide_camera else self.view_from_calib
    zoom = 2.0 if is_wide_camera else 1.1

    # Calculate transforms for vanishing point
    calib_transform = intrinsic @ calibration
    kep = calib_transform @ INF_POINT

    # Calculate center points and dimensions
    x, y = self._content_rect.x, self._content_rect.y
    w, h = self._content_rect.width, self._content_rect.height
    cx, cy = intrinsic[0, 2], intrinsic[1, 2]

    # Ensure zoom views the whole area
    zoom = max(zoom, w / (2 * cx), h / (2 * cy))

    # Calculate max allowed offsets with margins
    margin = 5
    max_x_offset = max(0.0, cx * zoom - w / 2 - margin)
    max_y_offset = max(0.0, cy * zoom - h / 2 - margin)

    # Calculate and clamp offsets to prevent out-of-bounds issues
    try:
      if abs(kep[2]) > 1e-6:
        x_offset = np.clip((kep[0] / kep[2] - cx) * zoom, -max_x_offset, max_x_offset)
        y_offset = np.clip((kep[1] / kep[2] - cy) * zoom, -max_y_offset, max_y_offset)
      else:
        x_offset, y_offset = 0, 0
    except (ZeroDivisionError, OverflowError):
      x_offset, y_offset = 0, 0

    # Cache the computed transformation matrix to avoid recalculations
    self._matrix_cache_key = cache_key
    self._cached_matrix = np.array([
      [zoom * 2 * cx / w, 0, -x_offset / w * 2],
      [0, zoom * 2 * cy / h, -y_offset / h * 2],
      [0, 0, 1.0]
    ])

    video_transform = np.array([
      [zoom, 0.0, (w / 2 + x - x_offset) - (cx * zoom)],
      [0.0, zoom, (h / 2 + y - y_offset) - (cy * zoom)],
      [0.0, 0.0, 1.0]
    ])
    self.model_renderer.set_transform(video_transform @ calib_transform)

    return self._cached_matrix


if __name__ == "__main__":
  gui_app.init_window("OnRoad Camera View")
  road_camera_view = AugmentedRoadView(NARROW_ROAD_CAM)
  gui_app.push_widget(road_camera_view)
  print("***press space to switch camera view***")
  try:
    for _ in gui_app.render():
      ui_state.update()
      if rl.is_key_released(rl.KeyboardKey.KEY_SPACE):
        if WIDE_CAM in road_camera_view.available_streams:
          stream = NARROW_ROAD_CAM if road_camera_view.stream_type == WIDE_CAM else WIDE_CAM
          road_camera_view.switch_stream(stream)
  finally:
    road_camera_view.close()
