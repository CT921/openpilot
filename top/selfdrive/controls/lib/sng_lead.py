"""TOP: sng_e2e's way back to ACC at a standstill: the lead we stopped behind driving off.

At a standstill the model's shouldStop holds the car (longitudinal_planner takes any candidate's stop). Behind a lead
crawling off in a jam (3-5 km/h) it kept holding with the lead 7-10 m ahead, its own accel +0.02..+0.08, until the driver
pressed the gas (00000023--26 52.9 s, --27 12.1 s, --30 2.1 s, 2.7-2.8 s after this lets go). Until 12/17 any lead over
5 m and 3 km/h turned experimental mode off, and a scooter riding up to the waiting box ahead was one: so only the
lead that was there when the standstill began, followed by radar without a jump since (a jump is another object: a
scooter squeezing in front, or the lead lost), and only once it's GAIN farther than then, at least D_MIN, faster than
V_MIN, for FRAMES. A standstill at a red light with no lead never lets go by a lead: the model decides.
"""
from openpilot.common.constants import CV

JUMP = 1.0                  # m between planner frames (20 Hz): more is another object
GAIN = 1.5                  # m farther than when the standstill began
D_MIN = 5.0                 # m
V_MIN = 3.0 * CV.KPH_TO_MS  # the lead's own speed
FRAMES = 6                  # 0.3 s


class SngLead:
  def __init__(self):
    self.d0: float | None = None  # where the lead was when the standstill began; None: not following one
    self.prev = 0.0
    self.count = 0

  def start(self, d_rel: float) -> None:
    self.d0, self.prev, self.count = d_rel, d_rel, 0

  def stop(self) -> None:
    self.d0 = None

  def driving_off(self, present: bool, d_rel: float, v_lead: float) -> bool:
    """this frame's leadOne: True once the lead we stopped behind has driven off"""
    if self.d0 is None:
      return False
    if not present or abs(d_rel - self.prev) > JUMP:
      self.d0 = None  # another object, or lost: the model decides for the rest of this standstill
      return False
    self.prev = d_rel
    self.count = self.count + 1 if d_rel > max(self.d0 + GAIN, D_MIN) and v_lead > V_MIN else 0
    return self.count >= FRAMES
