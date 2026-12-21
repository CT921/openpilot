"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

from opendbc.car.structs import car
from openpilot.cereal import custom, log
from opendbc.car import structs
from openpilot.common.params import Params

ButtonType = car.CarState.ButtonEvent.Type
EventName = log.OnroadEvent.EventName

DISTANCE_LONG_PRESS = 150  # frames (100 Hz): the distance button held 1.5 s toggles experimental mode


class CruiseHelper:
  """TOP (B-49): one way to toggle experimental mode from the wheel, the distance button held DISTANCE_LONG_PRESS frames.
  A second counted the button's presses and never cleared them on release (only past 150 or on another change of the
  mode): the 151st short press, which changes the personality, toggled experimental mode too. It's gone, with
  UserExperimentalMode, which only it wrote and nothing read. Cars whose CarParamsTOP.experimentalModeViaWheel is
  off don't toggle it (it was stored and never read): their long press changes the personality, as a short one does.
  While sng_e2e's own experimental mode is on (SngExperimental: its standstill), a long press doesn't toggle it"""
  def __init__(self, CP: structs.CarParams, CP_TOP: custom.CarParamsTOP):
    self.CP = CP
    self.params = Params()

    self.button_frame_counts = {ButtonType.gapAdjustCruise: 0}
    self._experimental_mode = False
    self.experimental_mode_switched = False

    self.experimental_mode_via_wheel = CP_TOP.experimentalModeViaWheel

  def update(self, CS, events, experimental_mode) -> None:
    if self.CP.openpilotLongitudinalControl and self.experimental_mode_via_wheel:
      if CS.cruiseState.available:
        self.update_button_frame_counts(CS)
        # toggle experimental mode once on distance button hold
        self.update_experimental_mode(events, experimental_mode)
      else:
        # TOP (B-49): a release while cruise was off went unseen, and the count went on later as if held
        for button in self.button_frame_counts:
          self.button_frame_counts[button] = 0

  def update_button_frame_counts(self, CS) -> None:
    for button in self.button_frame_counts:
      if self.button_frame_counts[button] > 0:
        self.button_frame_counts[button] += 1

    for button_event in CS.buttonEvents:
      button = button_event.type.raw
      if button in self.button_frame_counts:
        self.button_frame_counts[button] = int(button_event.pressed)

  def update_experimental_mode(self, events, experimental_mode) -> None:
    if self.button_frame_counts[ButtonType.gapAdjustCruise] >= DISTANCE_LONG_PRESS and not self.experimental_mode_switched:
      self.experimental_mode_switched = True  # a long press either way: its release doesn't change the personality
      # TOP (B-49): not while sng_e2e's own experimental mode is on: the planner keeps planning with it until the
      # standstill ends (its sng_experimental) whatever the param says, and turns it off then. Read once per long press
      if self.params.get_bool("SngExperimental"):
        return
      self._experimental_mode = not experimental_mode
      self.params.put_bool("ExperimentalMode", self._experimental_mode)
      events.add(EventName.experimentalModeSwitched)
