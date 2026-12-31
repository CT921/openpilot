"""
TOP onroad state shared by the comma 3/3X (selfdrive/ui/onroad/top_hud.py) and comma four
(selfdrive/ui/mici/onroad/top_hud.py) HUDs: speed limit, smart cruise control, blinkers / blind spot
and a few car states, read from the TOP messages. Mixed into the HUD renderers, no drawing here.
"""
import time

import raylib_nb as rl

from openpilot.cereal import custom
from openpilot.common.constants import CV
from openpilot.selfdrive.ui.camera_voice import STRETCH_END_M
from openpilot.selfdrive.ui.onroad.freeway_traffic import Line, distance_text, freeway_lines
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr, tr_noop

AccelPersonality = custom.LongitudinalPlanTOP.AccelerationPersonality
AssistState = custom.LongitudinalPlanTOP.SpeedLimit.AssistState
SpeedLimitSource = custom.LongitudinalPlanTOP.SpeedLimit.Source

# the acceleration personality's gauge, a picture each: accel_<name>.png in icons (C3) and icons_mici/onroad (C4). Stock isn't one:
# it's the personalities off (AccelController.is_personality_enabled), without a gauge
ACCEL_PERSONALITY_NAMES = {AccelPersonality.sport: "sport", AccelPersonality.normal: "normal", AccelPersonality.eco: "eco"}
TAKE_S = 2.0  # what was tapped is shown for this long, until it's driven with (plannerd reads the setting once a second)

SPEED_LIMIT_MODE_OFF = 0
SPEED_LIMIT_MODE_WARNING = 2
SPEED_LIMIT_AHEAD_VALID_FRAME_THRESHOLD = 5
ASSIST_LIMIT_S = 5.0  # C4: the limit the assist drives at, after it changed, while its sign isn't there


# liveMapDataTOP.enforcement's kinds, short: in a box beside the road
TICKET_NAMES = {"redLight": tr_noop("RED LIGHT"), "distance": tr_noop("TAILGATING"), "laneChange": tr_noop("LANE CHANGE"),
                "pedestrian": tr_noop("CROSSWALK"), "turn": tr_noop("TURNS"), "signs": tr_noop("ROAD SIGNS"), "junction": tr_noop("KEEP CLEAR"),
                "parking": tr_noop("NO PARKING"), "banned": tr_noop("NO ENTRY"), "seatbelt": tr_noop("SEAT BELT"),
                "tooSlow": tr_noop("TOO SLOW"), "other": tr_noop("ENFORCEMENT")}
TICKET_TURN_S = 1.5  # each of several is there
TICKET_AMBER = rl.Color(255, 200, 60, 255)


def nearbyint(v: float) -> int:
  # std::nearbyint: round half to even like Qt, avoids flicker at .5 with python's round()
  return int(round(v))


def near(box: rl.Rectangle | None, pos, margin: float) -> bool:
  """whether pos is on the box, or that close to it. None: it isn't drawn"""
  return box is not None and box.x - margin <= pos.x < box.x + box.width + margin and box.y - margin <= pos.y < box.y + box.height + margin


class TopOnroadState:
  """Mixin for the HUD renderers: call _init_top_state() in __init__ and _update_top_state() in _update_state()."""

  speed: float  # from the HUD renderer

  def _init_top_state(self):
    self.brake_lights = False
    self.long_override = False
    self.right_hand_dm = False
    self.hide_bottom_icons = False
    self.road_name = ""
    self.freeway: list[Line] = []  # the traffic ahead on the freeway (freeway_traffic.py)
    self.personality = 1
    self.accel_personality: int | None = None  # the one plannerd drives with, None without its plan
    self._accel_box: rl.Rectangle | None = None  # its gauge as drawn, None while it isn't
    self._accel_tapped: tuple[int, float] | None = None

    # speed limit
    self.speed_limit = 0.0
    self.speed_limit_last = 0.0
    self.speed_limit_offset = 0.0
    self.speed_limit_valid = False
    self.speed_limit_last_valid = False
    self.speed_limit_final_last = 0.0
    self.speed_limit_source = SpeedLimitSource.none
    self.speed_limit_assist_state = AssistState.disabled
    self.speed_limit_assist_active = False
    self.speed_limit_ahead_valid = False
    self.speed_limit_ahead = 0.0
    self.speed_limit_ahead_distance = 0.0
    self._speed_limit_ahead_distance_prev = 0.0
    self._speed_limit_ahead_valid_frame = 0
    self._speed_limit_assist_frame = 0

    # the speed camera ahead (liveMapDataTOP.speedCamera), and 區間測速
    self.cameras_known = False  # stays while driving: without a position now, they still are
    self.camera_ahead = False
    self.camera_average = False
    self.camera_mobile = False
    self.camera_limit = 0.0
    self.camera_distance = 0.0  # m
    self.stretch = False
    self.stretch_limit = 0.0
    self.stretch_average = 0.0
    self.stretch_left = 0.0  # m
    self._assist_limit: int | None = None
    self._assist_limit_t = -100.0

    # the place ahead where cameras fine for something else than the speed (liveMapDataTOP.enforcement)
    self.ticket_ahead = False
    self.ticket_kinds: list[str] = []
    self.ticket_distance = 0.0  # m

    # smart cruise control
    self.scc_vision_enabled = False
    self.scc_vision_active = False
    self.scc_map_enabled = False
    self.scc_map_active = False
    self.scc_nav_enabled = False  # TOP: N-TSC
    self.scc_nav_active = False
    self._scc_vision_frame = 0
    self._scc_map_frame = 0
    self._scc_nav_frame = 0

    # turn signals / blind spot
    self.turn_signal_left = False
    self.turn_signal_right = False
    self.blind_spot_left = False
    self.blind_spot_right = False

  def _reset_top_plan(self) -> None:
    """what the HUD shows without plannerd's TOP plan: no speed limit, SCC and the assist off, no acceleration personality"""
    self.accel_personality = None
    self.speed_limit = self.speed_limit_last = self.speed_limit_offset = self.speed_limit_final_last = 0.0
    self.speed_limit_valid = self.speed_limit_last_valid = False
    self.speed_limit_source = SpeedLimitSource.none
    self.speed_limit_assist_state = AssistState.disabled
    self.speed_limit_assist_active = False
    self.scc_vision_enabled = self.scc_vision_active = self.scc_map_enabled = self.scc_map_active = False
    self.scc_nav_enabled = self.scc_nav_active = False

  def _update_camera(self, sm, conv: float) -> None:
    alive = bool(sm.alive['liveMapDataTOP'] and sm.recv_frame['liveMapDataTOP'] > 0)
    if not alive:  # not one passed long ago, from a mapd_manager that stopped. Nobody knows of the next one: the road's sign again
      self.cameras_known = self.camera_ahead = self.stretch = self.ticket_ahead = False
      return
    camera = sm['liveMapDataTOP'].speedCamera
    self.cameras_known = camera.known
    self.camera_ahead = camera.ahead
    self.camera_average = camera.average
    self.camera_mobile = camera.mobile
    self.camera_limit = camera.limit * conv
    self.camera_distance = camera.distance
    self.stretch = camera.inStretch
    self.stretch_limit = camera.stretchLimit * conv
    self.stretch_average = camera.stretchAverage * conv
    self.stretch_left = camera.stretchLeft
    enforcement = sm['liveMapDataTOP'].enforcement
    self.ticket_ahead = enforcement.ahead
    if enforcement.ahead:
      self.ticket_kinds = [str(kind) for kind in enforcement.kinds]
      self.ticket_distance = enforcement.distance

  def _update_top_state(self) -> None:
    sm = ui_state.sm

    ss = sm['selfdriveState']
    self.hide_bottom_icons = ui_state.received_since_started('selfdriveState') and ss.alertSize != 0
    self.personality = int(ss.personality.raw)

    lmd = sm['liveMapDataTOP']
    self.road_name = lmd.roadName if sm.alive['liveMapDataTOP'] and sm.recv_frame['liveMapDataTOP'] > 0 else ""
    self.freeway = freeway_lines(sm)

    conv = CV.MS_TO_KPH if ui_state.is_metric else CV.MS_TO_MPH
    self._update_camera(sm, conv)

    if not ui_state.received_since_started('carState'):
      self.brake_lights = False
      self.turn_signal_left = self.turn_signal_right = False
      self.blind_spot_left = self.blind_spot_right = False
      # TOP (F-26): and nothing of the last drive's plan before this one's car state
      self._reset_top_plan()
      self.speed_limit_ahead_valid = False
      return

    # TOP (B-71): from a daemon still sending, as the plan below (F-26) and alka_active: a stopped card's last brake lights,
    # blinkers and blind spots, controlsd's override and dmonitoringd's side stayed on the screen
    car_state = sm['carState']
    car_alive = bool(sm.alive['carState'])
    self.brake_lights = car_alive and car_state.brakeLights
    self.turn_signal_left = car_alive and car_state.leftBlinker
    self.turn_signal_right = car_alive and car_state.rightBlinker
    self.blind_spot_left = car_alive and car_state.leftBlindspot
    self.blind_spot_right = car_alive and car_state.rightBlindspot
    self.long_override = bool(sm.alive['carControl']) and sm['carControl'].cruiseControl.override
    self.right_hand_dm = bool(sm.alive['driverMonitoringState']) and sm['driverMonitoringState'].isRHD

    # TOP (F-26): from a plannerd still sending: its last plan (a limit, SCC or the assist on) stayed on the screen after
    # it stopped, also while ALKA steered or the driver drove
    if sm.alive['longitudinalPlanTOP'] and sm.recv_frame['longitudinalPlanTOP'] > 0:
      lp_top = sm['longitudinalPlanTOP']
      resolver = lp_top.speedLimit.resolver
      assist = lp_top.speedLimit.assist
      self.accel_personality = lp_top.accelPersonality.raw
      self.speed_limit = resolver.speedLimit * conv
      self.speed_limit_last = resolver.speedLimitLast * conv
      self.speed_limit_offset = resolver.speedLimitOffset * conv
      self.speed_limit_valid = resolver.speedLimitValid
      self.speed_limit_last_valid = resolver.speedLimitLastValid
      self.speed_limit_final_last = resolver.speedLimitFinalLast * conv
      self.speed_limit_source = resolver.source.raw
      self.speed_limit_assist_state = assist.state.raw
      self.speed_limit_assist_active = assist.active

      scc = lp_top.smartCruiseControl
      self.scc_vision_enabled = scc.vision.enabled
      self.scc_vision_active = scc.vision.active
      self.scc_map_enabled = scc.map.enabled
      self.scc_map_active = scc.map.active
      self.scc_nav_enabled = scc.nav.enabled
      self.scc_nav_active = scc.nav.active
    else:
      self._reset_top_plan()

    limit = nearbyint(self.speed_limit_final_last) if self.speed_limit_assist_active and self.has_speed_limit() else None
    if limit != self._assist_limit:
      self._assist_limit, self._assist_limit_t = limit, time.monotonic()

    if not sm.alive['liveMapDataTOP']:
      self.speed_limit_ahead_valid = False  # the same for the limit ahead
    elif sm.updated['liveMapDataTOP']:
      self.speed_limit_ahead_valid = lmd.speedLimitAheadValid
      self.speed_limit_ahead = lmd.speedLimitAhead * conv
      self.speed_limit_ahead_distance = lmd.speedLimitAheadDistance
      if self.speed_limit_ahead_distance < self._speed_limit_ahead_distance_prev and \
         self._speed_limit_ahead_valid_frame < SPEED_LIMIT_AHEAD_VALID_FRAME_THRESHOLD:
        self._speed_limit_ahead_valid_frame += 1
      elif self.speed_limit_ahead_distance > self._speed_limit_ahead_distance_prev and self._speed_limit_ahead_valid_frame > 0:
        self._speed_limit_ahead_valid_frame -= 1
      self._speed_limit_ahead_distance_prev = self.speed_limit_ahead_distance

  # *** helpers for drawing ***

  @staticmethod
  def _pulse(frame: int) -> bool:
    """Blink at 1 Hz, on 60% of the time."""
    fps = max(gui_app.target_fps, 1)
    return bool(frame % fps >= fps / 2.5)

  def accel_personality_name(self) -> str | None:
    """the acceleration personality to show: openpilot has the gas and brake, and plannerd says which it drives with (the
    setting, or the car's drive mode button: ToyotaDriveMode). None with them off (stock). It isn't the param, which may not be
    in use yet. One just tapped is shown at once"""
    if not ui_state.has_longitudinal_control or self.accel_personality not in ACCEL_PERSONALITY_NAMES:
      self._accel_tapped = None
      return None
    if self._accel_tapped is not None and (self.accel_personality == self._accel_tapped[0] or time.monotonic() >= self._accel_tapped[1]):
      self._accel_tapped = None
    return ACCEL_PERSONALITY_NAMES[self.accel_personality if self._accel_tapped is None else self._accel_tapped[0]]

  def on_accel_personality(self, pos, margin: float) -> bool:
    """whether pos is on the gauge, or that close to it, while it's there"""
    return ui_state.started and near(self._accel_box, pos, margin)

  def tap_accel_personality(self, pos, margin: float) -> bool:
    """takes a tap on the gauge: sets the acceleration personality (the setting) after the one shown, in the order of its buttons
    in the settings: sport, normal, eco. Not stock: they're turned off, and on, in the settings"""
    name = self.accel_personality_name() if self.on_accel_personality(pos, margin) else None
    if name is None:
      return False
    value = (AccelPersonality.schema.enumerants[name] + 1) % len(ACCEL_PERSONALITY_NAMES)
    ui_state.params.put("AccelPersonality", value)
    self._accel_tapped = (value, time.monotonic() + TAKE_S)
    return True

  def road_sign_shown(self) -> bool:
    """the road's limit on the sign: always, or (SpeedLimitSign) not where the cameras are known, their limit is shown before
    them (camera_ahead) and the sign is gone after them"""
    return ui_state.speed_limit_mode != SPEED_LIMIT_MODE_OFF and (ui_state.speed_limit_sign_always or not self.cameras_known)

  def camera_sign_shown(self) -> bool:
    """the limit of the camera ahead, in the sign's place. In 區間測速 only of one before its end: its own stays till then"""
    return ui_state.speed_limit_mode != SPEED_LIMIT_MODE_OFF and self.camera_ahead and \
      not (self.stretch and self.camera_distance >= self.stretch_left - STRETCH_END_M)

  def stretch_shown(self) -> bool:
    """in 區間測速, to its end: its limit, the average so far, and what's left of it counted down"""
    return ui_state.speed_limit_mode != SPEED_LIMIT_MODE_OFF and self.stretch and not self.camera_sign_shown()

  def assist_limit(self) -> int | None:
    """the speed the assist drives at while the sign doesn't show it (the road's is another than the camera's, or isn't there)"""
    return None if self.road_sign_shown() and not self.camera_sign_shown() else self._assist_limit

  def assist_limit_new(self) -> bool:
    return self.assist_limit() is not None and time.monotonic() - self._assist_limit_t < ASSIST_LIMIT_S

  def _or_road_limit(self, limit: float) -> float:
    """a camera's limit. One that isn't known (a mobile one's place): the road's, for as long as it's ahead, up to a minute"""
    return limit if limit > 0 or not self.has_speed_limit() else self.speed_limit_last

  def _camera_limit_shown(self) -> float:
    """the limit of the camera ahead, or the stretch's"""
    return self._or_road_limit(self.camera_limit if self.camera_sign_shown() else self.stretch_limit)

  def camera_overspeed(self) -> bool:
    """faster than the limit of the camera ahead, or the stretch's, with the offset set for limits"""
    limit = self._camera_limit_shown()
    return limit > 0 and nearbyint(limit + max(self.speed_limit_offset, 0.0)) < nearbyint(self.speed)

  def camera_limit_text(self) -> str:
    """on the sign: the limit of the camera ahead, or the stretch's"""
    limit = nearbyint(self._camera_limit_shown())
    return str(limit) if limit > 0 else "---"

  def camera_limit_stale(self) -> bool:
    """the road's limit in its place, and only the last one known: as the road's sign, grey"""
    return self.speed_limit_stale() and (self.camera_limit if self.camera_sign_shown() else self.stretch_limit) <= 0

  def camera_text(self) -> str:
    """what's ahead. A place where the police often put a mobile one: there may be none"""
    return tr("MOBILE CAM") if self.camera_mobile else tr("AVG CAMERA") if self.camera_average else tr("CAMERA")

  def camera_text_and_limit(self) -> str:
    """the same below the road's sign, that asks to confirm the assist: with its limit when that's another"""
    limit = nearbyint(self.camera_limit)
    return f"{self.camera_text()} {limit}" if limit > 0 and str(limit) != self.speed_limit_text() else self.camera_text()

  def ticket_text(self) -> str:
    """what's fined for at the place ahead, each of it in turn"""
    names = [TICKET_NAMES[kind] for kind in self.ticket_kinds if kind in TICKET_NAMES] or [TICKET_NAMES["other"]]
    return tr(names[int(time.monotonic() / TICKET_TURN_S) % len(names)])

  def stretch_overspeed(self) -> bool:
    """on average, with the offset set for limits, as camera_overspeed and the voice (camera_voice.py)"""
    limit = self._or_road_limit(self.stretch_limit)
    return limit > 0 and nearbyint(limit + max(self.speed_limit_offset, 0.0)) < nearbyint(self.stretch_average)

  def stretch_average_text(self, own_sign: bool = True) -> str:
    """own_sign: the sign above it has the stretch's limit. The road's otherwise: with its limit when that's another, 66/70"""
    average, limit = str(nearbyint(self.stretch_average)) if self.stretch_average > 0 else "--", nearbyint(self.stretch_limit)
    return average if own_sign or limit <= 0 or str(limit) == self.speed_limit_text() else f"{average}/{limit}"

  def has_speed_limit(self) -> bool:
    return bool(self.speed_limit_valid or self.speed_limit_last_valid)

  def speed_limit_overspeed(self) -> bool:
    return self.has_speed_limit() and nearbyint(self.speed_limit_final_last) < nearbyint(self.speed)

  def assist_arrow_up(self, set_speed: float) -> bool | None:
    """preActive: the way to press the set speed (as shown) to confirm the assist, None when it's there. With PCM cruise up to
    PCM_LONG_CONFIRM_SET_SPEED, whatever the limit: it pointed to the limit, down, with the alert asking for 120 km/h"""
    CP = ui_state.CP
    if CP is not None and CP.openpilotLongitudinalControl and CP.pcmCruise:
      return True
    limit = nearbyint(self.speed_limit_final_last)
    return None if nearbyint(set_speed) == limit else nearbyint(set_speed) < limit

  def speed_limit_text(self) -> str:
    return str(nearbyint(self.speed_limit_last)) if self.has_speed_limit() else "---"

  def speed_limit_offset_text(self) -> str:
    offset = nearbyint(self.speed_limit_offset)
    if offset == 0 or not self.has_speed_limit():
      return ""
    return ("" if self.speed_limit_offset > 0 else "-") + str(abs(offset))

  def speed_limit_stale(self) -> bool:
    """Showing the last known limit, the current one isn't valid."""
    return bool(not self.speed_limit_valid and self.speed_limit_last_valid)

  def show_speed_limit_ahead(self) -> bool:
    return bool(self.speed_limit_ahead_valid and self.speed_limit_ahead > 0 and self.speed_limit_ahead != self.speed_limit and
                self._speed_limit_ahead_valid_frame > 0 and self.speed_limit_source == SpeedLimitSource.map)

  def _ahead_distance_text(self) -> str:
    return distance_text(self.speed_limit_ahead_distance)
