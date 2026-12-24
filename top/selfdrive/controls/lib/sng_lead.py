"""TOP: sng_e2e's way back to ACC at a standstill: the lead in front of us driving off.

At a standstill the model's shouldStop holds the car (longitudinal_planner takes any candidate's stop). Behind a lead
crawling off in a jam (3-5 km/h) it kept holding with the lead 7-10 m ahead, its own accel +0.02..+0.08, until the driver
pressed the gas (00000023--26 52.9 s, --27 12.1 s, --30 2.1 s, 2.7-2.8 s after this lets go). Until 12/17 any lead over
5 m and 3 km/h turned experimental mode off, and a scooter riding up to the waiting box ahead was one: so only a lead
followed by radar without a jump (a jump is another object: a scooter squeezing in front, or the lead lost), and only
once it's GAIN farther than when we started following it, at least D_MIN, faster than V_MIN, for FRAMES.

The lead followed is the one there when the standstill began (start), or, from 12/21, one that stopped in front of us
afterwards (watch): at a red light with nothing ahead, or after the followed one was lost or jumped. 00000042--27/--28:
at a red light with no lead, something stopped 3.5-9 m ahead during the red (a scooter, by radar and the model's lead)
and crawled off at the green; the model held the car until the driver pressed the gas with it 8-11 m ahead. It has to
have stood still (under SETTLE_V) within SETTLE_D_MAX for SETTLE_FRAMES first: one riding past isn't, and one standing
farther may be a queue past the intersection, moving on our red. Such a lead (adopted) driving off is also a scooter
riding on to the waiting box on our red: the planner takes it only after a red light, once the light has gone green.
"""
from openpilot.common.constants import CV

JUMP = 1.0                  # m between planner frames (20 Hz): more is another object
GAIN = 1.5                  # m farther than when we started following it
D_MIN = 5.0                 # m
V_MIN = 3.0 * CV.KPH_TO_MS  # the lead's own speed
FRAMES = 6                  # 0.3 s

SETTLE_D_MAX = 10.0         # m, a lead that stops after us is followed only this close
SETTLE_V = 0.3              # m/s, the lead's own speed under this is standing still
SETTLE_FRAMES = 40          # 2 s standing still, without a jump, before it's followed


class SngLead:
  def __init__(self):
    self.d0: float | None = None  # where the followed lead was when we started following it; None: not following one
    self.prev = 0.0
    self.count = 0
    self.adopted = False  # the followed lead stopped in front of us after the standstill began
    self.watching = False  # in a standstill: a lead that stops in front of us gets followed
    self.settle = 0
    self.settle_prev = 0.0

  def start(self, d_rel: float, adopted: bool = False) -> None:
    """follow this lead (the one in front when the standstill began, or one that stopped there since: adopted)"""
    self.d0, self.prev, self.count = d_rel, d_rel, 0
    self.adopted = adopted
    self.watching = True
    self.settle = 0

  def watch(self) -> None:
    """a standstill with no lead to follow yet: follow one that stops in front of us"""
    self.d0 = None
    self.adopted = False
    self.watching = True
    self.settle = 0

  def stop(self) -> None:
    self.d0 = None
    self.adopted = False
    self.watching = False
    self.settle = 0

  def _settling(self, present: bool, d_rel: float, v_lead: float) -> None:
    standing = present and 0.0 < d_rel < SETTLE_D_MAX and abs(v_lead) < SETTLE_V
    if standing and self.settle > 0 and abs(d_rel - self.settle_prev) <= JUMP:
      self.settle += 1
    else:
      self.settle = 1 if standing else 0  # a jump starts over with the new object
    self.settle_prev = d_rel
    if self.settle >= SETTLE_FRAMES:
      self.start(d_rel, adopted=True)

  def driving_off(self, present: bool, d_rel: float, v_lead: float) -> bool:
    """this frame's leadOne: True once the lead we follow has driven off"""
    if self.d0 is None:
      if self.watching:
        self._settling(present, d_rel, v_lead)
      return False
    if not present or abs(d_rel - self.prev) > JUMP:
      self.d0 = None  # another object, or lost: watch for one that stops in front of us
      self.adopted = False
      self.settle = 0
      return False
    self.prev = d_rel
    self.count = self.count + 1 if d_rel > max(self.d0 + GAIN, D_MIN) and v_lead > V_MIN else 0
    return self.count >= FRAMES
