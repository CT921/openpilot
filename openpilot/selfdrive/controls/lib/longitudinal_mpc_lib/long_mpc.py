#!/usr/bin/env python3
import os
import time
import numpy as np
from openpilot.cereal import log
from opendbc.car.interfaces import ACCEL_MIN, ACCEL_MAX
from opendbc.car.toyota.values import ToyotaFlags
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.common.swaglog import cloudlog
# WARNING: imports outside of constants will not trigger a rebuild
from openpilot.selfdrive.modeld.constants import index_function, ModelConstants
from openpilot.selfdrive.controls.radard import _LEAD_ACCEL_TAU

if __name__ == '__main__':  # generating code
  from acados.acados_template import AcadosModel, AcadosOcp, AcadosOcpSolver
else:
  from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.acados_ocp_solver_pyx import AcadosOcpSolverCython

from casadi import SX, vertcat

MODEL_NAME = 'long'
# TOP: downhill adds stop distance, ramped in with the grade. Prius v rlog 00000543--30 stopped 2.3 m back on a
# -4 deg slope: the PCM delivered the full braking, the plan just aimed close. Closed-loop replays of 12 stops put on
# a -4 deg slope: median stop gap 3.7 -> 4.0 m, softer typical landings (the plan brakes earlier, the guard less).
DOWNHILL_STOP_BP = [0.02, 0.06]  # sin(grade): ~1.1 deg .. ~3.4 deg downhill
DOWNHILL_STOP_DISTANCE = 1.0     # m, added at and beyond the steep end
# TOP (B-16): downhill follows further back, ramped in with the grade and rate limited. It was +0.5 s past sin(grade)
# 0.04 at once: at 30 m/s the desired distance moved 15 m in a frame, back and forth while the pitch (the body's under
# braking included) hovered around it. The ramp is centered on where the step was: half the add at 0.04, up to 0.25 s
# more than before below it (from 0.03), up to 0.25 s less above it (to 0.05), as before outside.
# Those grades were read with upstream locationd's offset, ~0.02-0.035 more uphill than the road (pitch_offset.py).
# On the pitch without it (TOP1000) the ramp is 0.025 further downhill, so it adds where TOP01130 did: a 5% downhill
# followed half again as far back on TOP1000 (28 m for 19 m at 60 km/h, aggressive), too far
DOWNHILL_FOLLOW_OFFSET = 0.025     # sin(grade) the ramp moved by
DOWNHILL_FOLLOW_BP = [0.03 + DOWNHILL_FOLLOW_OFFSET, 0.05 + DOWNHILL_FOLLOW_OFFSET]  # ~3.2 deg .. ~4.3 deg downhill
DOWNHILL_FOLLOW_TIME = 0.5         # s added to t_follow at and beyond the steep end
DOWNHILL_FOLLOW_RATE = 0.2         # s per s the add moves, either way: in full within 2.5 s
LONG_MPC_DIR = os.path.dirname(os.path.abspath(__file__))
EXPORT_DIR = os.path.join(LONG_MPC_DIR, "c_generated_code")
JSON_FILE = os.path.join(LONG_MPC_DIR, "acados_ocp_long.json")

LongitudinalPlanSource = log.LongitudinalPlan.LongitudinalPlanSource
MPC_SOURCES = (LongitudinalPlanSource.lead0, LongitudinalPlanSource.lead1)

X_DIM = 3
PARAM_DIM = 7  # TOP: + stop_distance
COST_E_DIM = 5
COST_DIM = COST_E_DIM + 1
CONSTR_DIM = 4

X_EGO_OBSTACLE_COST = 3.
X_EGO_COST = 0.
V_EGO_COST = 0.
A_EGO_COST = 0.
J_EGO_COST = 5.0
A_CHANGE_COST = 200.
DANGER_ZONE_COST = 100.
CRASH_DISTANCE = .25
# TOP: upstream 0.75. With TOP's closer follow distances the danger zone (DANGER_ZONE_COST) only started once the gap
# was already short: two TOP01130 rlogs (Prius v, aggressive, 00000012--38/--55) closed to 6-7 m at 23-30 km/h while
# the plan asked for -0.4 to -1 m/s^2, and the lead's -2 m/s^2 brake left 2.6 m and 3.7 m after the driver's brake
# (closed-loop replays without the driver: 1.5 m and 2.8 m). From 0.9 of the comfort distance, with CLOSE_RELIEF below:
# 3.2 m and 5.2 m in the replays; stop-and-go sims (216) fewer brakes under -2.5 m/s^2 (5 -> 1), the closest gap 1.6 ->
# 2.2 m, launches unchanged; upstream's adversarial maneuvers all pass (closest 1.3 -> 3.6 m)
LEAD_DANGER_FACTOR = 0.9
# TOP: closer than the comfort distance (x_obstacle / desired distance now), less weight on changing the accel from
# the last plan (A_CHANGE_COST): the plan held on to its accel and moved to braking slowly, the gap kept closing (in
# --55 still +0.45 m/s^2 when 5 km/h faster than the lead and 3 m inside the distance). Jerk keeps its weight
CLOSE_RELIEF_BP = [0.7, 1.0]
CLOSE_RELIEF_V = [0.1, 1.0]
# TOP: both of the above go back toward upstream's (no relief, 0.75) while the lead isn't closing in and isn't braking:
# a car cutting in close at about our speed, or pulling away, had the plan brake ~-1 m/s^2 for a gap that wasn't
# shrinking (00000015--33: re-engaged 5.7 m behind a cut-in at 26 km/h, 2-3 km/h slower and speeding up, -0.96, the
# driver pressed the gas; closed-loop replays -0.68, --31's cut-in at 53 km/h -0.74 -> -0.57). The lead's speed
# LEAD_EASE_T on (with its accel) against ours: from 1 m/s slower to as fast; and its accel: braking -0.3 to -1 m/s^2
# takes it back. Replays of --38/--55 without the driver 3.88/4.75 -> 3.74/4.73 m, stop-and-go sims and launches the
# same, upstream's adversarial maneuvers all pass (closest 3.52 -> 3.50 m)
LEAD_EASE_T = 1.0
LEAD_EASE_VREL_BP = [-1.0, 0.0]
LEAD_EASE_ALEAD_BP = [-1.0, -0.3]
UPSTREAM_LEAD_DANGER_FACTOR = 0.75
LIMIT_COST = 1e6
ACADOS_SOLVER_TYPE = 'SQP_RTI'

# Fewer timestamps don't hurt performance and lead to
# much better convergence of the MPC with low iterations
N = 12
MAX_T = 10.0
T_IDXS_LST = [index_function(idx, max_val=MAX_T, max_idx=N) for idx in range(N+1)]

T_IDXS = np.array(T_IDXS_LST)
FCW_IDXS = T_IDXS < 5.0
T_DIFFS = np.diff(T_IDXS, prepend=[0.])
COMFORT_BRAKE = 2.5
# TOP: the MPC stop distance is per personality, see get_STOP_DISTANCE. upstream's 6 m is only kept for the
# model/radar lead fallback weight in process_lead
STOP_DISTANCE = 6.0
MIN_X_LEAD_FACTOR = 0.5

# model/radar fusion
RADAR_RESIDUAL_DECAY_T = 2.0
RADAR_RESIDUAL_W = np.exp(-T_IDXS / RADAR_RESIDUAL_DECAY_T)
CLIP_MODEL_LEAD_ACCEL = 2.0
# TOP: upstream falls back to the radar trajectory from 2.5 m/s^2 of required braking ([2.5, 3.5]). TOP follows closer
# (standard 1.35 s / 5 m vs 1.45 s / 6 m), and upstream's adversarial case "30 m/s, lead brakes at -5 m/s^2, model
# wrongly predicts +2 m/s^2" closed to 0.16 m on standard in a replica of the maneuver test (upstream's own margin
# there: 0.8 m). Falling back from 2.0 m/s^2 leaves 1.3 m and doesn't change the stop-and-go sims.
LEAD_FALLBACK_RANGE = [2.0, 3.0]

def get_jerk_factor(personality=log.LongitudinalPersonality.standard):
  if personality==log.LongitudinalPersonality.relaxed:
    return 1.5
  elif personality==log.LongitudinalPersonality.standard:
    return 1.0
  elif personality==log.LongitudinalPersonality.aggressive:
    return 0.45
  else:
    raise NotImplementedError("Longitudinal personality not supported")


def get_T_FOLLOW(personality=log.LongitudinalPersonality.standard):
  if personality==log.LongitudinalPersonality.relaxed:
    return 1.8
  elif personality==log.LongitudinalPersonality.standard:
    return 1.35
  elif personality==log.LongitudinalPersonality.aggressive:
    return 0.9
  else:
    raise NotImplementedError("Longitudinal personality not supported")


def get_dynamic_follow(v_ego, personality=log.LongitudinalPersonality.standard):
  # The Dynamic follow function is adjusted by Marc(cgw1968-5779)
  # TOP (B-16): the step from 10 to 10.01 m/s (up to +0.1 s at once) is a ramp from 8 m/s, at or above the old values
  # everywhere (never closer); from 10 m/s on as before
  if personality==log.LongitudinalPersonality.relaxed:
    x_vel =  [0.,  6,   8.,   10.,  15., 27.7]
    y_dist = [1.7, 1.7, 1.8,  2.0,  2.1,  2.2]
  elif personality==log.LongitudinalPersonality.standard:
    x_vel =  [0.,  6,   8.,   10.,  15., 27.7]
    y_dist = [1.3, 1.4, 1.4,  1.45, 1.45, 1.5]
  elif personality==log.LongitudinalPersonality.aggressive:
    x_vel =  [0.,  6,   8.,   10.,  15., 27.7]
    y_dist = [1.0, 1.2, 1.15, 1.15, 1.15, 1.2]
  else:
    raise NotImplementedError("Dynamic Follow personality not supported")
  return np.interp(v_ego, x_vel, y_dist)


def downhill_grade(pitch_rad: float) -> float:
  """sin(grade), downhill positive. TOP (B-16): a pitch that isn't one is flat, not NaN kept in the rate limited add"""
  return float(-np.sin(pitch_rad)) if np.isfinite(pitch_rad) else 0.0


def get_STOP_DISTANCE(personality=log.LongitudinalPersonality.standard):
  if personality==log.LongitudinalPersonality.relaxed:
    return 5.5
  elif personality==log.LongitudinalPersonality.standard:
    return 5.0
  elif personality==log.LongitudinalPersonality.aggressive:
    return 4.5
  else:
    raise NotImplementedError("Longitudinal personality not supported")


# TOP: KRKeegan's pull-away offset and jerk relief are gone (as on main-0.11.2). With the model lead trajectory, the
# Prius v closed-loop stop-and-go sims (main-0.11.2, aggressive, 108 runs where the lead brakes while we catch up) went from
# 28 to 19 brakes harder than -2 m/s^2 (worst -3.29 -> -2.76 m/s^2), launch to 18 km/h +0.06 s; the sDSU launch
# feedforward already covers the slow start the offset was added for.
def get_stopped_equivalence_factor(v_lead, brake=COMFORT_BRAKE):
  return (v_lead**2) / (2 * brake)

def get_safe_obstacle_distance(v_ego, t_follow, stop_distance=None):
  if stop_distance is None:
    stop_distance = get_STOP_DISTANCE()
  return (v_ego**2) / (2 * COMFORT_BRAKE) + t_follow * v_ego + stop_distance


def get_close_relief(x_obstacle, desired_distance):
  """TOP: the factor on A_CHANGE_COST, see CLOSE_RELIEF_BP"""
  ratio = x_obstacle / max(desired_distance, 1e-3)
  return float(np.interp(ratio, CLOSE_RELIEF_BP, CLOSE_RELIEF_V))

def get_lead_ease(radar_lead, v_ego):
  """TOP: 0..1, how far CLOSE_RELIEF and LEAD_DANGER_FACTOR go back to upstream's for this lead (see LEAD_EASE_T)"""
  if radar_lead is None or not radar_lead.present:
    return 0.0
  v_rel = radar_lead.vLead + LEAD_EASE_T * radar_lead.aLeadK - v_ego
  return float(np.interp(v_rel, LEAD_EASE_VREL_BP, [0.0, 1.0]) * np.interp(radar_lead.aLeadK, LEAD_EASE_ALEAD_BP, [0.0, 1.0]))


def gen_long_model():
  model = AcadosModel()
  model.name = MODEL_NAME

  # states
  x_ego, v_ego, a_ego = SX.sym('x_ego'), SX.sym('v_ego'), SX.sym('a_ego')
  model.x = vertcat(x_ego, v_ego, a_ego)

  # controls
  j_ego = SX.sym('j_ego')
  model.u = vertcat(j_ego)

  # xdot
  x_ego_dot = SX.sym('x_ego_dot')
  v_ego_dot = SX.sym('v_ego_dot')
  a_ego_dot = SX.sym('a_ego_dot')
  model.xdot = vertcat(x_ego_dot, v_ego_dot, a_ego_dot)

  # runtime parameters
  a_min = SX.sym('a_min')
  a_max = SX.sym('a_max')
  x_obstacle = SX.sym('x_obstacle')
  a_prev = SX.sym('a_prev')
  lead_t_follow = SX.sym('lead_t_follow')
  lead_danger_factor = SX.sym('lead_danger_factor')
  stop_distance = SX.sym('stop_distance')
  model.p = vertcat(a_min, a_max, x_obstacle, a_prev, lead_t_follow, lead_danger_factor, stop_distance)

  # dynamics model
  f_expl = vertcat(v_ego, a_ego, j_ego)
  model.f_impl_expr = model.xdot - f_expl
  model.f_expl_expr = f_expl
  return model

def gen_long_ocp():
  ocp = AcadosOcp()
  ocp.model = gen_long_model()

  Tf = T_IDXS[-1]

  # set dimensions
  ocp.dims.N = N

  # set cost module
  ocp.cost.cost_type = 'NONLINEAR_LS'
  ocp.cost.cost_type_e = 'NONLINEAR_LS'

  QR = np.zeros((COST_DIM, COST_DIM))
  Q = np.zeros((COST_E_DIM, COST_E_DIM))

  ocp.cost.W = QR
  ocp.cost.W_e = Q

  x_ego, v_ego, a_ego = ocp.model.x[0], ocp.model.x[1], ocp.model.x[2]
  j_ego = ocp.model.u[0]

  a_min, a_max = ocp.model.p[0], ocp.model.p[1]
  x_obstacle = ocp.model.p[2]
  a_prev = ocp.model.p[3]
  lead_t_follow = ocp.model.p[4]
  lead_danger_factor = ocp.model.p[5]
  stop_distance = ocp.model.p[6]

  ocp.cost.yref = np.zeros((COST_DIM, ))
  ocp.cost.yref_e = np.zeros((COST_E_DIM, ))

  desired_dist_comfort = get_safe_obstacle_distance(v_ego, lead_t_follow, stop_distance)

  # The main cost in normal operation is how close you are to the "desired" distance
  # from an obstacle at every timestep. This obstacle can be a lead car
  # or other object. In e2e mode we can use x_position targets as a cost
  # instead.
  costs = [((x_obstacle - x_ego) - (desired_dist_comfort)) / (v_ego + 10.),
           x_ego,
           v_ego,
           a_ego,
           a_ego - a_prev,
           j_ego]
  ocp.model.cost_y_expr = vertcat(*costs)
  ocp.model.cost_y_expr_e = vertcat(*costs[:-1])

  # Constraints on speed, acceleration and desired distance to
  # the obstacle, which is treated as a slack constraint so it
  # behaves like an asymmetrical cost.
  constraints = vertcat(v_ego,
                        (a_ego - a_min),
                        (a_max - a_ego),
                        ((x_obstacle - x_ego) - lead_danger_factor * (desired_dist_comfort)) / (v_ego + 10.))
  ocp.model.con_h_expr = constraints

  x0 = np.zeros(X_DIM)
  ocp.constraints.x0 = x0
  ocp.parameter_values = np.array([-1.2, 1.2, 0.0, 0.0, get_T_FOLLOW(), LEAD_DANGER_FACTOR, get_STOP_DISTANCE()])


  # We put all constraint cost weights to 0 and only set them at runtime
  cost_weights = np.zeros(CONSTR_DIM)
  ocp.cost.zl = cost_weights
  ocp.cost.Zl = cost_weights
  ocp.cost.Zu = cost_weights
  ocp.cost.zu = cost_weights

  ocp.constraints.lh = np.zeros(CONSTR_DIM)
  ocp.constraints.uh = 1e4*np.ones(CONSTR_DIM)
  ocp.constraints.idxsh = np.arange(CONSTR_DIM)

  # The HPIPM solver can give decent solutions even when it is stopped early
  # Which is critical for our purpose where compute time is strictly bounded
  # We use HPIPM in the SPEED_ABS mode, which ensures fastest runtime. This
  # does not cause issues since the problem is well bounded.
  ocp.solver_options.qp_solver = 'PARTIAL_CONDENSING_HPIPM'
  ocp.solver_options.hessian_approx = 'GAUSS_NEWTON'
  ocp.solver_options.integrator_type = 'ERK'
  ocp.solver_options.nlp_solver_type = ACADOS_SOLVER_TYPE
  ocp.solver_options.qp_solver_cond_N = 1

  # More iterations take too much time and less lead to inaccurate convergence in
  # some situations. Ideally we would run just 1 iteration to ensure fixed runtime.
  ocp.solver_options.qp_solver_iter_max = 20
  ocp.solver_options.qp_tol = 1e-3

  # set prediction horizon
  ocp.solver_options.tf = Tf
  ocp.solver_options.shooting_nodes = T_IDXS

  ocp.code_export_directory = EXPORT_DIR
  return ocp


class LongitudinalMpc:
  def __init__(self, CP, dt=DT_MDL):
    self.CP = CP
    self.dt = dt
    self.solver = AcadosOcpSolverCython(MODEL_NAME, ACADOS_SOLVER_TYPE, N)
    self.reset()
    self.source = LongitudinalPlanSource.cruise
    self.lead_ease = 0.0  # TOP: see LEAD_EASE_T
    self.lead_danger_factor = LEAD_DANGER_FACTOR  # TOP: as set, after the ease
    self.downhill_follow: float | None = None  # TOP (B-16): s added to t_follow downhill, rate limited (not reset: grade)
    self.smooth_stops = Params().get_bool("SmoothStops")
    self.toyota_tune = Params().get_bool("ToyotaTune")

  def reset(self):
    self.solver.reset()

    self.x_sol = np.zeros((N+1, X_DIM))
    self.u_sol = np.zeros((N, 1))
    self.v_solution = np.zeros(N+1)
    self.a_solution = np.zeros(N+1)
    self.j_solution = np.zeros(N)
    self.a_prev = np.array(self.a_solution)
    self.yref = np.zeros((N+1, COST_DIM))

    for i in range(N):
      self.solver.cost_set(i, "yref", self.yref[i])
    self.solver.cost_set(N, "yref", self.yref[N][:COST_E_DIM])

    self.params = np.zeros((N+1, PARAM_DIM))
    for i in range(N+1):
      self.solver.set(i, 'x', np.zeros(X_DIM))

    self.last_cloudlog_t = 0
    self.crash_cnt = 0.0
    self.solution_status = 0
    # timers
    self.solve_time = 0.0
    self.x0 = np.zeros(X_DIM)
    self.set_weights()

  def set_cost_weights(self, cost_weights, constraint_cost_weights):
    W = np.asfortranarray(np.diag(cost_weights))
    for i in range(N):
      # TODO don't hardcode A_CHANGE_COST idx
      # reduce the cost on (a-a_prev) later in the horizon.
      W[4,4] = cost_weights[4] * np.interp(T_IDXS[i], [0.0, 1.0, 2.0], [1.0, 1.0, 0.0])
      self.solver.cost_set(i, 'W', W)
    # Setting the slice without the copy make the array not contiguous,
    # causing issues with the C interface.
    self.solver.cost_set(N, 'W', np.copy(W[:COST_E_DIM, :COST_E_DIM]))

    # Set L2 slack cost on lower bound constraints
    Zl = np.array(constraint_cost_weights)
    for i in range(N):
      self.solver.cost_set(i, 'Zl', Zl)

  def set_weights(self, prev_accel_constraint=True, personality=log.LongitudinalPersonality.standard):
    jerk_factor = get_jerk_factor(personality)
    a_change_cost = A_CHANGE_COST if prev_accel_constraint else 0
    cost_weights = [X_EGO_OBSTACLE_COST, X_EGO_COST, V_EGO_COST, A_EGO_COST, jerk_factor * a_change_cost, jerk_factor * J_EGO_COST]
    constraint_cost_weights = [LIMIT_COST, LIMIT_COST, LIMIT_COST, DANGER_ZONE_COST]
    self.set_cost_weights(cost_weights, constraint_cost_weights)
    self.cost_weights, self.constraint_cost_weights = cost_weights, constraint_cost_weights
    self.close_relief = 1.0  # TOP: the weights as set, see update()

  def set_cur_state(self, v, a):
    v_prev = self.x0[1]
    self.x0[1] = v
    self.x0[2] = a
    if abs(v_prev - v) > 2.:  # probably only helps if v < v_prev
      for i in range(N+1):
        self.solver.set(i, 'x', self.x0)

  @staticmethod
  def integrate_lead(x_lead, v_lead, a_lead_traj):
    v_lead_traj = np.clip(v_lead + np.cumsum(T_DIFFS * a_lead_traj), 0.0, 1e8)
    x_lead_traj = x_lead + np.cumsum(T_DIFFS * v_lead_traj)
    return np.column_stack((x_lead_traj, v_lead_traj))

  def process_lead(self, model_lead, radar_lead):
    v_ego = self.x0[1]
    if radar_lead is not None and radar_lead.present:
      x_lead = radar_lead.dRel
      v_lead = radar_lead.vLead
      a_lead = radar_lead.aLeadK
      a_lead_tau = radar_lead.aLeadTau
      model_prob = radar_lead.modelProb
    else:
      # Fake a fast lead car, so mpc can keep running in the same mode
      x_lead = 50.0
      v_lead = v_ego + 10.0
      a_lead = 0.0
      a_lead_tau = _LEAD_ACCEL_TAU
      model_prob = 0.0

    # MPC will not converge if immediate crash is expected
    # Clip lead distance to what is still possible to brake for
    min_x_lead = MIN_X_LEAD_FACTOR * (v_ego + v_lead) * (v_ego - v_lead) / (-ACCEL_MIN * 2)
    x_lead = np.clip(x_lead, min_x_lead, 1e8)
    v_lead = np.clip(v_lead, 0.0, 1e8)
    a_lead = np.clip(a_lead, -10., 5.)

    # radar only lead traj estimate
    a_radar = a_lead * np.exp(-a_lead_tau * (T_IDXS**2) / 2.)
    radar_xv = self.integrate_lead(x_lead, v_lead, a_radar)

    if model_lead is not None and model_prob > 0.5:
      a_model = np.interp(T_IDXS, ModelConstants.LEAD_T_IDXS, np.clip(model_lead.a, -10., CLIP_MODEL_LEAD_ACCEL))
      a_lead_traj = np.clip(a_model + (a_lead - a_model[0]) * RADAR_RESIDUAL_W, -10., np.maximum(a_radar, CLIP_MODEL_LEAD_ACCEL))
      lead_xv = self.integrate_lead(x_lead, v_lead, a_lead_traj)

      # smoothly fall back to the more pessimistic radar trajectory when radar requires hard braking
      x_obs_radar = radar_xv[0, 0] + get_stopped_equivalence_factor(radar_xv[0, 1], brake=max(-ACCEL_MIN, -a_lead))
      d_hi, d_lo = (STOP_DISTANCE + get_stopped_equivalence_factor(v_ego, brake=a) for a in LEAD_FALLBACK_RANGE)
      w = np.interp(x_obs_radar, [d_lo, d_hi + 0.5], [1.0, 0.0])

      x_obs_fused_comfort = lead_xv[:, 0] + get_stopped_equivalence_factor(lead_xv[:, 1])
      x_obs_radar_comfort = radar_xv[:, 0] + get_stopped_equivalence_factor(radar_xv[:, 1])
      pessimistic = np.where((x_obs_radar_comfort < x_obs_fused_comfort)[:, None], radar_xv, lead_xv)
      lead_xv = (1.0 - w) * lead_xv + w * pessimistic
      return lead_xv

    return radar_xv

  def follow_time(self, v_ego, personality, dynamic_follow, downhill_grade) -> float:
    """t_follow, with TOP's downhill add (B-16: ramped with the grade, rate limited)"""
    t_follow = get_T_FOLLOW(personality) if not dynamic_follow else get_dynamic_follow(v_ego, personality)
    target = DOWNHILL_FOLLOW_TIME * float(np.interp(downhill_grade, DOWNHILL_FOLLOW_BP, [0.0, 1.0]))
    if self.downhill_follow is None:
      self.downhill_follow = target
    else:
      step = DOWNHILL_FOLLOW_RATE * self.dt
      self.downhill_follow = float(np.clip(target, self.downhill_follow - step, self.downhill_follow + step))
    return t_follow + self.downhill_follow

  def update(self, modelV2, radarstate, personality=log.LongitudinalPersonality.standard, dynamic_follow=False, pitch_rad=0.0):
    v_ego = self.x0[1]
    grade = downhill_grade(pitch_rad)
    t_follow = self.follow_time(v_ego, personality, dynamic_follow, grade)
    stop_distance = get_STOP_DISTANCE(personality)

    stop_distance += float(np.interp(grade, DOWNHILL_STOP_BP, [0.0, DOWNHILL_STOP_DISTANCE]))

    # TOP: ToyotaTune's 0.5 m further back is for Toyotas only, like Smooth Stops below (flags are per brand)
    if self.toyota_tune and self.CP.brand == "toyota" and not (self.CP.flags & ToyotaFlags.SMART_DSU):
      stop_distance += 0.5

    # Smooth Stops stops 0.5 m closer only on sDSU Toyotas, where the approach guard was validated on rlogs.
    # CP.flags bits are brand-specific, so check the brand before reading a Toyota flag.
    if self.smooth_stops and self.CP.brand == "toyota" and (self.CP.flags & ToyotaFlags.SMART_DSU):
      stop_distance -= 0.5

    lead_xv_0 = self.process_lead(modelV2.leadsV3[0] if modelV2 is not None else None, radarstate.leadOne)
    lead_xv_1 = self.process_lead(modelV2.leadsV3[1] if modelV2 is not None else None, radarstate.leadTwo)

    # To estimate a safe distance from a moving lead, we calculate how much stopping
    # distance that lead needs as a minimum. We can add that to the current distance
    # and then treat that as a stopped car/obstacle at this new distance.
    lead_0_obstacle = lead_xv_0[:,0] + get_stopped_equivalence_factor(lead_xv_0[:,1])
    lead_1_obstacle = lead_xv_1[:,0] + get_stopped_equivalence_factor(lead_xv_1[:,1])

    x_obstacles = np.column_stack([lead_0_obstacle, lead_1_obstacle])
    self.source = MPC_SOURCES[np.argmin(x_obstacles[0])]

    # TOP: closer than the comfort distance, the plan moves its accel faster (CLOSE_RELIEF_BP), unless the lead that sets
    # the obstacle isn't closing in or braking (LEAD_EASE_T)
    self.lead_ease = get_lead_ease(radarstate.leadOne if np.argmin(x_obstacles[0]) == 0 else radarstate.leadTwo, v_ego)
    relief = get_close_relief(np.min(x_obstacles[0]), get_safe_obstacle_distance(v_ego, t_follow, stop_distance))
    relief += self.lead_ease * (1.0 - relief)
    if relief != self.close_relief:
      weights = list(self.cost_weights)
      weights[4] *= relief
      self.set_cost_weights(weights, self.constraint_cost_weights)
      self.close_relief = relief

    self.yref[:,:] = 0.0
    for i in range(N):
      self.solver.set(i, "yref", self.yref[i])
    self.solver.set(N, "yref", self.yref[N][:COST_E_DIM])

    self.params[:,0] = ACCEL_MIN
    self.params[:,1] = ACCEL_MAX
    self.params[:,2] = np.min(x_obstacles, axis=1)
    self.params[:,3] = np.copy(self.a_prev)
    self.params[:,4] = t_follow
    self.lead_danger_factor = LEAD_DANGER_FACTOR + self.lead_ease * (UPSTREAM_LEAD_DANGER_FACTOR - LEAD_DANGER_FACTOR)
    self.params[:,5] = self.lead_danger_factor
    self.params[:,6] = stop_distance

    self.run()
    if (np.any(lead_xv_0[FCW_IDXS,0] - self.x_sol[FCW_IDXS,0] < CRASH_DISTANCE) and
            radarstate.leadOne.modelProb > 0.9):
      self.crash_cnt += 1
    else:
      self.crash_cnt = 0

  def run(self):
    for i in range(N+1):
      self.solver.set(i, 'p', self.params[i])
    self.solver.constraints_set(0, "lbx", self.x0)
    self.solver.constraints_set(0, "ubx", self.x0)

    self.solution_status = self.solver.solve()
    self.solve_time = float(self.solver.get_stats('time_tot')[0])

    for i in range(N+1):
      self.x_sol[i] = self.solver.get(i, 'x')
    for i in range(N):
      self.u_sol[i] = self.solver.get(i, 'u')

    self.v_solution = self.x_sol[:,1]
    self.a_solution = self.x_sol[:,2]
    self.j_solution = self.u_sol[:,0]

    self.a_prev = np.interp(T_IDXS + self.dt, T_IDXS, self.a_solution)

    t = time.monotonic()
    if self.solution_status != 0:
      if t > self.last_cloudlog_t + 5.0:
        self.last_cloudlog_t = t
        cloudlog.warning(f"Long mpc reset, solution_status: {self.solution_status}")
      self.reset()


if __name__ == "__main__":
  ocp = gen_long_ocp()
  AcadosOcpSolver.generate(ocp, json_file=JSON_FILE)
