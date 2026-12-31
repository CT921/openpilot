import time

from openpilot.cereal import log
from openpilot.common.constants import CV
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.top.selfdrive.controls.lib.alka import alka_enabled

LaneChangeState = log.LaneChangeState
LaneChangeDirection = log.LaneChangeDirection

LANE_CHANGE_SPEED_MIN = 20 * CV.MPH_TO_MS
LANE_CHANGE_TIME_MAX = 10.
LANE_CHANGE_START_TIME = 0.5
# TOP: with ALKA (dp_atl) on the car, lane changes only above this speed
LANE_CHANGE_ATL_SPEED_MIN = 40 * CV.MPH_TO_MS

class DesireHelper:
  def __init__(self, CP=None):
    self.lane_change_state = LaneChangeState.off
    self.lane_change_direction = LaneChangeDirection.none
    self.lane_change_timer = 0.0
    self.prev_one_blinker = False
    self.prev_steering_pressed = False
    self.steering_pressed = False
    self.desire = log.Desire.none

    # TOP: nudgeless lane change (one per blinker activation) and the road-edge blindspot
    self.lat_lca_auto_sec = 0.5
    self.lat_lca_auto_sec_start = 0.
    self.params = Params()
    self.nudgeless = self.params.get_bool("NudgelessLaneChange")
    self.one_lane_change = self.nudgeless
    self.lane_change_completed = False
    # TOP (B-12): ALKA's speed where the car has it (alka_enabled, as controlsd): the dp_atl param was it on every car, those
    # without ALKA too, engaged
    self.atl_enabled = CP is not None and alka_enabled(CP)
    self.blinker_below_speed = False  # this blinker has been on below the lane change speed, or came on while braking

  @staticmethod
  def get_lane_change_direction(CS):
    return LaneChangeDirection.left if CS.leftBlinker else LaneChangeDirection.right

  def update(self, carstate, lateral_active, lane_change_prob, left_edge_detected=False, right_edge_detected=False):
    v_ego = carstate.vEgo
    one_blinker = carstate.leftBlinker != carstate.rightBlinker
    below_lane_change_speed = v_ego < (LANE_CHANGE_ATL_SPEED_MIN if self.atl_enabled else LANE_CHANGE_SPEED_MIN)

    if not one_blinker:
      self.lane_change_completed = False
    # TOP (B-12): a blinker held from below the lane change speed past it starts a lane change too, for a nudge only. It
    # took the blinker coming on above it: one put on before, held, never did (the speed checked at the blinker's start)
    from_below = one_blinker and self.blinker_below_speed
    # TOP: and one that came on with the brake pressed (ALKA steers on), once it's let go: it never started one either
    braked = lateral_active and self.lane_change_state == LaneChangeState.off and carstate.brakePressed
    self.blinker_below_speed = one_blinker and (self.blinker_below_speed or below_lane_change_speed or braked)

    # only count steering presses that start after engaging
    self.steering_pressed = lateral_active and carstate.steeringPressed and (self.steering_pressed or not self.prev_steering_pressed)
    self.prev_steering_pressed = carstate.steeringPressed

    if not lateral_active or self.lane_change_timer > LANE_CHANGE_TIME_MAX:
      self.lane_change_state = LaneChangeState.off
      self.lane_change_direction = LaneChangeDirection.none
      self.lane_change_timer = 0.0
    else:
      if self.lane_change_state == LaneChangeState.off and one_blinker and (not self.prev_one_blinker or from_below) and \
         not below_lane_change_speed and not carstate.brakePressed:
        self.lane_change_state = LaneChangeState.preLaneChange
        self.lane_change_timer = 0.0
        self.lat_lca_auto_sec_start = time.monotonic()
        # Initialize lane change direction to prevent UI alert flicker
        self.lane_change_direction = self.get_lane_change_direction(carstate)
        # TOP (B-12): one from a blinker held from below the speed waits for the nudge: nudgeless doesn't go on its own 0.5 s
        # after the speed is reached (merging, turning off, then speeding up with the blinker still on)
        if from_below:
          self.lane_change_completed = True
          self.blinker_below_speed = False

      elif self.lane_change_state == LaneChangeState.preLaneChange:
        # Update lane change direction
        direction = self.get_lane_change_direction(carstate)
        # TOP (B-10): the other blinker with no frame without one in between (at 20 Hz a quick flick can skip it) is a lane
        # change to the other side: nudgeless waits its own lat_lca_auto_sec for it, watching that side's blind spot as
        # long. It went on the first side's timer: 0.49 s left, then right, and it went right 0.01 s later
        if direction != self.lane_change_direction:
          self.lat_lca_auto_sec_start = time.monotonic()
        self.lane_change_direction = direction

        torque_applied = self.steering_pressed and \
                         ((carstate.steeringTorque > 0 and self.lane_change_direction == LaneChangeDirection.left) or
                          (carstate.steeringTorque < 0 and self.lane_change_direction == LaneChangeDirection.right))

        blindspot_detected = (((carstate.leftBlindspot or left_edge_detected) and self.lane_change_direction == LaneChangeDirection.left) or
                              ((carstate.rightBlindspot or right_edge_detected) and self.lane_change_direction == LaneChangeDirection.right))

        # TOP (B-10): the driver braking or steering against it holds nudgeless back too, as the nudge it does without would
        # have: it went at lat_lca_auto_sec whatever they did, the brake checked only before preLaneChange
        driver_holds_back = carstate.brakePressed or \
                            (carstate.steeringPressed and
                             ((carstate.steeringTorque < 0 and self.lane_change_direction == LaneChangeDirection.left) or
                              (carstate.steeringTorque > 0 and self.lane_change_direction == LaneChangeDirection.right)))

        # TOP: nudgeless, start on its own after lat_lca_auto_sec without a blindspot (timer restarts while one is there, and
        # while the driver holds it back)
        if blindspot_detected or driver_holds_back:
          self.lat_lca_auto_sec_start = time.monotonic()
        elif self.nudgeless and not self.lane_change_completed and \
             (time.monotonic() - self.lat_lca_auto_sec_start) >= self.lat_lca_auto_sec:
          torque_applied = True

        if not one_blinker or below_lane_change_speed:
          self.lane_change_state = LaneChangeState.off
          self.lane_change_direction = LaneChangeDirection.none
          self.lane_change_timer = 0.0
        elif torque_applied and not blindspot_detected:
          self.lane_change_state = LaneChangeState.laneChangeStarting
          self.lane_change_timer = 0.0
          # one lane change per blinker activation when nudgeless is on
          self.lane_change_completed = self.one_lane_change

      elif self.lane_change_state == LaneChangeState.laneChangeStarting:
        self.lane_change_timer += DT_MDL

        if lane_change_prob < 0.02 and self.lane_change_timer >= LANE_CHANGE_START_TIME:
          self.lane_change_timer = 0.0
          if one_blinker:
            self.lane_change_state = LaneChangeState.preLaneChange
            self.lane_change_direction = self.get_lane_change_direction(carstate)
            self.lat_lca_auto_sec_start = time.monotonic()
          else:
            self.lane_change_state = LaneChangeState.off
            self.lane_change_direction = LaneChangeDirection.none

    self.prev_one_blinker = one_blinker and lateral_active

    self.desire = log.Desire.none
    if self.lane_change_state == LaneChangeState.laneChangeStarting:
      if self.lane_change_direction == LaneChangeDirection.left:
        self.desire = log.Desire.laneChangeLeft
      elif self.lane_change_direction == LaneChangeDirection.right:
        self.desire = log.Desire.laneChangeRight
