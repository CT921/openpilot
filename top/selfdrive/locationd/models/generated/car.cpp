#include "car.h"

namespace {
#define DIM 9
#define EDIM 9
#define MEDIM 9
typedef void (*Hfun)(double *, double *, double *);

double mass;

void set_mass(double x){ mass = x;}

double rotational_inertia;

void set_rotational_inertia(double x){ rotational_inertia = x;}

double center_to_front;

void set_center_to_front(double x){ center_to_front = x;}

double center_to_rear;

void set_center_to_rear(double x){ center_to_rear = x;}

double stiffness_front;

void set_stiffness_front(double x){ stiffness_front = x;}

double stiffness_rear;

void set_stiffness_rear(double x){ stiffness_rear = x;}
const static double MAHA_THRESH_25 = 3.8414588206941227;
const static double MAHA_THRESH_24 = 5.991464547107981;
const static double MAHA_THRESH_30 = 3.8414588206941227;
const static double MAHA_THRESH_26 = 3.8414588206941227;
const static double MAHA_THRESH_27 = 3.8414588206941227;
const static double MAHA_THRESH_29 = 3.8414588206941227;
const static double MAHA_THRESH_28 = 3.8414588206941227;
const static double MAHA_THRESH_31 = 3.8414588206941227;

/******************************************************************************
 *                      Code generated with SymPy 1.14.0                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_646292968222973503) {
   out_646292968222973503[0] = delta_x[0] + nom_x[0];
   out_646292968222973503[1] = delta_x[1] + nom_x[1];
   out_646292968222973503[2] = delta_x[2] + nom_x[2];
   out_646292968222973503[3] = delta_x[3] + nom_x[3];
   out_646292968222973503[4] = delta_x[4] + nom_x[4];
   out_646292968222973503[5] = delta_x[5] + nom_x[5];
   out_646292968222973503[6] = delta_x[6] + nom_x[6];
   out_646292968222973503[7] = delta_x[7] + nom_x[7];
   out_646292968222973503[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_7750927415479618731) {
   out_7750927415479618731[0] = -nom_x[0] + true_x[0];
   out_7750927415479618731[1] = -nom_x[1] + true_x[1];
   out_7750927415479618731[2] = -nom_x[2] + true_x[2];
   out_7750927415479618731[3] = -nom_x[3] + true_x[3];
   out_7750927415479618731[4] = -nom_x[4] + true_x[4];
   out_7750927415479618731[5] = -nom_x[5] + true_x[5];
   out_7750927415479618731[6] = -nom_x[6] + true_x[6];
   out_7750927415479618731[7] = -nom_x[7] + true_x[7];
   out_7750927415479618731[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_2948988962442711327) {
   out_2948988962442711327[0] = 1.0;
   out_2948988962442711327[1] = 0.0;
   out_2948988962442711327[2] = 0.0;
   out_2948988962442711327[3] = 0.0;
   out_2948988962442711327[4] = 0.0;
   out_2948988962442711327[5] = 0.0;
   out_2948988962442711327[6] = 0.0;
   out_2948988962442711327[7] = 0.0;
   out_2948988962442711327[8] = 0.0;
   out_2948988962442711327[9] = 0.0;
   out_2948988962442711327[10] = 1.0;
   out_2948988962442711327[11] = 0.0;
   out_2948988962442711327[12] = 0.0;
   out_2948988962442711327[13] = 0.0;
   out_2948988962442711327[14] = 0.0;
   out_2948988962442711327[15] = 0.0;
   out_2948988962442711327[16] = 0.0;
   out_2948988962442711327[17] = 0.0;
   out_2948988962442711327[18] = 0.0;
   out_2948988962442711327[19] = 0.0;
   out_2948988962442711327[20] = 1.0;
   out_2948988962442711327[21] = 0.0;
   out_2948988962442711327[22] = 0.0;
   out_2948988962442711327[23] = 0.0;
   out_2948988962442711327[24] = 0.0;
   out_2948988962442711327[25] = 0.0;
   out_2948988962442711327[26] = 0.0;
   out_2948988962442711327[27] = 0.0;
   out_2948988962442711327[28] = 0.0;
   out_2948988962442711327[29] = 0.0;
   out_2948988962442711327[30] = 1.0;
   out_2948988962442711327[31] = 0.0;
   out_2948988962442711327[32] = 0.0;
   out_2948988962442711327[33] = 0.0;
   out_2948988962442711327[34] = 0.0;
   out_2948988962442711327[35] = 0.0;
   out_2948988962442711327[36] = 0.0;
   out_2948988962442711327[37] = 0.0;
   out_2948988962442711327[38] = 0.0;
   out_2948988962442711327[39] = 0.0;
   out_2948988962442711327[40] = 1.0;
   out_2948988962442711327[41] = 0.0;
   out_2948988962442711327[42] = 0.0;
   out_2948988962442711327[43] = 0.0;
   out_2948988962442711327[44] = 0.0;
   out_2948988962442711327[45] = 0.0;
   out_2948988962442711327[46] = 0.0;
   out_2948988962442711327[47] = 0.0;
   out_2948988962442711327[48] = 0.0;
   out_2948988962442711327[49] = 0.0;
   out_2948988962442711327[50] = 1.0;
   out_2948988962442711327[51] = 0.0;
   out_2948988962442711327[52] = 0.0;
   out_2948988962442711327[53] = 0.0;
   out_2948988962442711327[54] = 0.0;
   out_2948988962442711327[55] = 0.0;
   out_2948988962442711327[56] = 0.0;
   out_2948988962442711327[57] = 0.0;
   out_2948988962442711327[58] = 0.0;
   out_2948988962442711327[59] = 0.0;
   out_2948988962442711327[60] = 1.0;
   out_2948988962442711327[61] = 0.0;
   out_2948988962442711327[62] = 0.0;
   out_2948988962442711327[63] = 0.0;
   out_2948988962442711327[64] = 0.0;
   out_2948988962442711327[65] = 0.0;
   out_2948988962442711327[66] = 0.0;
   out_2948988962442711327[67] = 0.0;
   out_2948988962442711327[68] = 0.0;
   out_2948988962442711327[69] = 0.0;
   out_2948988962442711327[70] = 1.0;
   out_2948988962442711327[71] = 0.0;
   out_2948988962442711327[72] = 0.0;
   out_2948988962442711327[73] = 0.0;
   out_2948988962442711327[74] = 0.0;
   out_2948988962442711327[75] = 0.0;
   out_2948988962442711327[76] = 0.0;
   out_2948988962442711327[77] = 0.0;
   out_2948988962442711327[78] = 0.0;
   out_2948988962442711327[79] = 0.0;
   out_2948988962442711327[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_3249071863535065436) {
   out_3249071863535065436[0] = state[0];
   out_3249071863535065436[1] = state[1];
   out_3249071863535065436[2] = state[2];
   out_3249071863535065436[3] = state[3];
   out_3249071863535065436[4] = state[4];
   out_3249071863535065436[5] = dt*((-state[4] + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(mass*state[4]))*state[6] - 9.8100000000000005*state[8] + stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(mass*state[1]) + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/(mass*state[4])) + state[5];
   out_3249071863535065436[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_3249071863535065436[7] = state[7];
   out_3249071863535065436[8] = state[8];
}
void F_fun(double *state, double dt, double *out_2337302242640436259) {
   out_2337302242640436259[0] = 1;
   out_2337302242640436259[1] = 0;
   out_2337302242640436259[2] = 0;
   out_2337302242640436259[3] = 0;
   out_2337302242640436259[4] = 0;
   out_2337302242640436259[5] = 0;
   out_2337302242640436259[6] = 0;
   out_2337302242640436259[7] = 0;
   out_2337302242640436259[8] = 0;
   out_2337302242640436259[9] = 0;
   out_2337302242640436259[10] = 1;
   out_2337302242640436259[11] = 0;
   out_2337302242640436259[12] = 0;
   out_2337302242640436259[13] = 0;
   out_2337302242640436259[14] = 0;
   out_2337302242640436259[15] = 0;
   out_2337302242640436259[16] = 0;
   out_2337302242640436259[17] = 0;
   out_2337302242640436259[18] = 0;
   out_2337302242640436259[19] = 0;
   out_2337302242640436259[20] = 1;
   out_2337302242640436259[21] = 0;
   out_2337302242640436259[22] = 0;
   out_2337302242640436259[23] = 0;
   out_2337302242640436259[24] = 0;
   out_2337302242640436259[25] = 0;
   out_2337302242640436259[26] = 0;
   out_2337302242640436259[27] = 0;
   out_2337302242640436259[28] = 0;
   out_2337302242640436259[29] = 0;
   out_2337302242640436259[30] = 1;
   out_2337302242640436259[31] = 0;
   out_2337302242640436259[32] = 0;
   out_2337302242640436259[33] = 0;
   out_2337302242640436259[34] = 0;
   out_2337302242640436259[35] = 0;
   out_2337302242640436259[36] = 0;
   out_2337302242640436259[37] = 0;
   out_2337302242640436259[38] = 0;
   out_2337302242640436259[39] = 0;
   out_2337302242640436259[40] = 1;
   out_2337302242640436259[41] = 0;
   out_2337302242640436259[42] = 0;
   out_2337302242640436259[43] = 0;
   out_2337302242640436259[44] = 0;
   out_2337302242640436259[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/(mass*state[1]) + (-stiffness_front - stiffness_rear)*state[5]/(mass*state[4]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/(mass*state[4]));
   out_2337302242640436259[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(mass*pow(state[1], 2));
   out_2337302242640436259[47] = -dt*stiffness_front*state[0]/(mass*state[1]);
   out_2337302242640436259[48] = -dt*stiffness_front*state[0]/(mass*state[1]);
   out_2337302242640436259[49] = dt*((-1 - (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(mass*pow(state[4], 2)))*state[6] - (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/(mass*pow(state[4], 2)));
   out_2337302242640436259[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/(mass*state[4]) + 1;
   out_2337302242640436259[51] = dt*(-state[4] + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(mass*state[4]));
   out_2337302242640436259[52] = dt*stiffness_front*state[0]/(mass*state[1]);
   out_2337302242640436259[53] = -9.8100000000000005*dt;
   out_2337302242640436259[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_2337302242640436259[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_2337302242640436259[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_2337302242640436259[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_2337302242640436259[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_2337302242640436259[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_2337302242640436259[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_2337302242640436259[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_2337302242640436259[62] = 0;
   out_2337302242640436259[63] = 0;
   out_2337302242640436259[64] = 0;
   out_2337302242640436259[65] = 0;
   out_2337302242640436259[66] = 0;
   out_2337302242640436259[67] = 0;
   out_2337302242640436259[68] = 0;
   out_2337302242640436259[69] = 0;
   out_2337302242640436259[70] = 1;
   out_2337302242640436259[71] = 0;
   out_2337302242640436259[72] = 0;
   out_2337302242640436259[73] = 0;
   out_2337302242640436259[74] = 0;
   out_2337302242640436259[75] = 0;
   out_2337302242640436259[76] = 0;
   out_2337302242640436259[77] = 0;
   out_2337302242640436259[78] = 0;
   out_2337302242640436259[79] = 0;
   out_2337302242640436259[80] = 1;
}
void h_25(double *state, double *unused, double *out_1075280472096607109) {
   out_1075280472096607109[0] = state[6];
}
void H_25(double *state, double *unused, double *out_6304566885354603052) {
   out_6304566885354603052[0] = 0;
   out_6304566885354603052[1] = 0;
   out_6304566885354603052[2] = 0;
   out_6304566885354603052[3] = 0;
   out_6304566885354603052[4] = 0;
   out_6304566885354603052[5] = 0;
   out_6304566885354603052[6] = 1;
   out_6304566885354603052[7] = 0;
   out_6304566885354603052[8] = 0;
}
void h_24(double *state, double *unused, double *out_187473380620341166) {
   out_187473380620341166[0] = state[4];
   out_187473380620341166[1] = state[5];
}
void H_24(double *state, double *unused, double *out_4131917286349103486) {
   out_4131917286349103486[0] = 0;
   out_4131917286349103486[1] = 0;
   out_4131917286349103486[2] = 0;
   out_4131917286349103486[3] = 0;
   out_4131917286349103486[4] = 1;
   out_4131917286349103486[5] = 0;
   out_4131917286349103486[6] = 0;
   out_4131917286349103486[7] = 0;
   out_4131917286349103486[8] = 0;
   out_4131917286349103486[9] = 0;
   out_4131917286349103486[10] = 0;
   out_4131917286349103486[11] = 0;
   out_4131917286349103486[12] = 0;
   out_4131917286349103486[13] = 0;
   out_4131917286349103486[14] = 1;
   out_4131917286349103486[15] = 0;
   out_4131917286349103486[16] = 0;
   out_4131917286349103486[17] = 0;
}
void h_30(double *state, double *unused, double *out_7936714258363732268) {
   out_7936714258363732268[0] = state[4];
}
void H_30(double *state, double *unused, double *out_8822899843861851679) {
   out_8822899843861851679[0] = 0;
   out_8822899843861851679[1] = 0;
   out_8822899843861851679[2] = 0;
   out_8822899843861851679[3] = 0;
   out_8822899843861851679[4] = 1;
   out_8822899843861851679[5] = 0;
   out_8822899843861851679[6] = 0;
   out_8822899843861851679[7] = 0;
   out_8822899843861851679[8] = 0;
}
void h_26(double *state, double *unused, double *out_2935040990702886623) {
   out_2935040990702886623[0] = state[7];
}
void H_26(double *state, double *unused, double *out_8837651218594147963) {
   out_8837651218594147963[0] = 0;
   out_8837651218594147963[1] = 0;
   out_8837651218594147963[2] = 0;
   out_8837651218594147963[3] = 0;
   out_8837651218594147963[4] = 0;
   out_8837651218594147963[5] = 0;
   out_8837651218594147963[6] = 0;
   out_8837651218594147963[7] = 1;
   out_8837651218594147963[8] = 0;
}
void h_27(double *state, double *unused, double *out_6718010343177563944) {
   out_6718010343177563944[0] = state[3];
}
void H_27(double *state, double *unused, double *out_7400250158663756720) {
   out_7400250158663756720[0] = 0;
   out_7400250158663756720[1] = 0;
   out_7400250158663756720[2] = 0;
   out_7400250158663756720[3] = 1;
   out_7400250158663756720[4] = 0;
   out_7400250158663756720[5] = 0;
   out_7400250158663756720[6] = 0;
   out_7400250158663756720[7] = 0;
   out_7400250158663756720[8] = 0;
}
void h_29(double *state, double *unused, double *out_4626322347128569587) {
   out_4626322347128569587[0] = state[1];
}
void H_29(double *state, double *unused, double *out_9113612885533307753) {
   out_9113612885533307753[0] = 0;
   out_9113612885533307753[1] = 1;
   out_9113612885533307753[2] = 0;
   out_9113612885533307753[3] = 0;
   out_9113612885533307753[4] = 0;
   out_9113612885533307753[5] = 0;
   out_9113612885533307753[6] = 0;
   out_9113612885533307753[7] = 0;
   out_9113612885533307753[8] = 0;
}
void h_28(double *state, double *unused, double *out_6727060462871142027) {
   out_6727060462871142027[0] = state[0];
}
void H_28(double *state, double *unused, double *out_4250732171106713289) {
   out_4250732171106713289[0] = 1;
   out_4250732171106713289[1] = 0;
   out_4250732171106713289[2] = 0;
   out_4250732171106713289[3] = 0;
   out_4250732171106713289[4] = 0;
   out_4250732171106713289[5] = 0;
   out_4250732171106713289[6] = 0;
   out_4250732171106713289[7] = 0;
   out_4250732171106713289[8] = 0;
}
void h_31(double *state, double *unused, double *out_2145346400911783353) {
   out_2145346400911783353[0] = state[8];
}
void H_31(double *state, double *unused, double *out_1936855464247195352) {
   out_1936855464247195352[0] = 0;
   out_1936855464247195352[1] = 0;
   out_1936855464247195352[2] = 0;
   out_1936855464247195352[3] = 0;
   out_1936855464247195352[4] = 0;
   out_1936855464247195352[5] = 0;
   out_1936855464247195352[6] = 0;
   out_1936855464247195352[7] = 0;
   out_1936855464247195352[8] = 1;
}
#include <eigen3/Eigen/Dense>
#include <iostream>

typedef Eigen::Matrix<double, DIM, DIM, Eigen::RowMajor> DDM;
typedef Eigen::Matrix<double, EDIM, EDIM, Eigen::RowMajor> EEM;
typedef Eigen::Matrix<double, DIM, EDIM, Eigen::RowMajor> DEM;

void predict(double *in_x, double *in_P, double *in_Q, double dt) {
  typedef Eigen::Matrix<double, MEDIM, MEDIM, Eigen::RowMajor> RRM;

  double nx[DIM] = {0};
  double in_F[EDIM*EDIM] = {0};

  // functions from sympy
  f_fun(in_x, dt, nx);
  F_fun(in_x, dt, in_F);


  EEM F(in_F);
  EEM P(in_P);
  EEM Q(in_Q);

  RRM F_main = F.topLeftCorner(MEDIM, MEDIM);
  P.topLeftCorner(MEDIM, MEDIM) = (F_main * P.topLeftCorner(MEDIM, MEDIM)) * F_main.transpose();
  P.topRightCorner(MEDIM, EDIM - MEDIM) = F_main * P.topRightCorner(MEDIM, EDIM - MEDIM);
  P.bottomLeftCorner(EDIM - MEDIM, MEDIM) = P.bottomLeftCorner(EDIM - MEDIM, MEDIM) * F_main.transpose();

  P = P + dt*Q;

  // copy out state
  memcpy(in_x, nx, DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
}

// note: extra_args dim only correct when null space projecting
// otherwise 1
template <int ZDIM, int EADIM, bool MAHA_TEST>
void update(double *in_x, double *in_P, Hfun h_fun, Hfun H_fun, Hfun Hea_fun, double *in_z, double *in_R, double *in_ea, double MAHA_THRESHOLD) {
  typedef Eigen::Matrix<double, ZDIM, ZDIM, Eigen::RowMajor> ZZM;
  typedef Eigen::Matrix<double, ZDIM, DIM, Eigen::RowMajor> ZDM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, EDIM, Eigen::RowMajor> XEM;
  //typedef Eigen::Matrix<double, EDIM, ZDIM, Eigen::RowMajor> EZM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, 1> X1M;
  typedef Eigen::Matrix<double, Eigen::Dynamic, Eigen::Dynamic, Eigen::RowMajor> XXM;

  double in_hx[ZDIM] = {0};
  double in_H[ZDIM * DIM] = {0};
  double in_H_mod[EDIM * DIM] = {0};
  double delta_x[EDIM] = {0};
  double x_new[DIM] = {0};


  // state x, P
  Eigen::Matrix<double, ZDIM, 1> z(in_z);
  EEM P(in_P);
  ZZM pre_R(in_R);

  // functions from sympy
  h_fun(in_x, in_ea, in_hx);
  H_fun(in_x, in_ea, in_H);
  ZDM pre_H(in_H);

  // get y (y = z - hx)
  Eigen::Matrix<double, ZDIM, 1> pre_y(in_hx); pre_y = z - pre_y;
  X1M y; XXM H; XXM R;
  if (Hea_fun){
    typedef Eigen::Matrix<double, ZDIM, EADIM, Eigen::RowMajor> ZAM;
    double in_Hea[ZDIM * EADIM] = {0};
    Hea_fun(in_x, in_ea, in_Hea);
    ZAM Hea(in_Hea);
    XXM A = Hea.transpose().fullPivLu().kernel();


    y = A.transpose() * pre_y;
    H = A.transpose() * pre_H;
    R = A.transpose() * pre_R * A;
  } else {
    y = pre_y;
    H = pre_H;
    R = pre_R;
  }
  // get modified H
  H_mod_fun(in_x, in_H_mod);
  DEM H_mod(in_H_mod);
  XEM H_err = H * H_mod;

  // Do mahalobis distance test
  if (MAHA_TEST){
    XXM a = (H_err * P * H_err.transpose() + R).inverse();
    double maha_dist = y.transpose() * a * y;
    if (maha_dist > MAHA_THRESHOLD){
      R = 1.0e16 * R;
    }
  }

  // Outlier resilient weighting
  double weight = 1;//(1.5)/(1 + y.squaredNorm()/R.sum());

  // kalman gains and I_KH
  XXM S = ((H_err * P) * H_err.transpose()) + R/weight;
  XEM KT = S.fullPivLu().solve(H_err * P.transpose());
  //EZM K = KT.transpose(); TODO: WHY DOES THIS NOT COMPILE?
  //EZM K = S.fullPivLu().solve(H_err * P.transpose()).transpose();
  //std::cout << "Here is the matrix rot:\n" << K << std::endl;
  EEM I_KH = Eigen::Matrix<double, EDIM, EDIM>::Identity() - (KT.transpose() * H_err);

  // update state by injecting dx
  Eigen::Matrix<double, EDIM, 1> dx(delta_x);
  dx  = (KT.transpose() * y);
  memcpy(delta_x, dx.data(), EDIM * sizeof(double));
  err_fun(in_x, delta_x, x_new);
  Eigen::Matrix<double, DIM, 1> x(x_new);

  // update cov
  P = ((I_KH * P) * I_KH.transpose()) + ((KT.transpose() * R) * KT);

  // copy out state
  memcpy(in_x, x.data(), DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
  memcpy(in_z, y.data(), y.rows() * sizeof(double));
}




}
extern "C" {

void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_25, H_25, NULL, in_z, in_R, in_ea, MAHA_THRESH_25);
}
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<2, 3, 0>(in_x, in_P, h_24, H_24, NULL, in_z, in_R, in_ea, MAHA_THRESH_24);
}
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_30, H_30, NULL, in_z, in_R, in_ea, MAHA_THRESH_30);
}
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_26, H_26, NULL, in_z, in_R, in_ea, MAHA_THRESH_26);
}
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_27, H_27, NULL, in_z, in_R, in_ea, MAHA_THRESH_27);
}
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_29, H_29, NULL, in_z, in_R, in_ea, MAHA_THRESH_29);
}
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_28, H_28, NULL, in_z, in_R, in_ea, MAHA_THRESH_28);
}
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_31, H_31, NULL, in_z, in_R, in_ea, MAHA_THRESH_31);
}
void car_err_fun(double *nom_x, double *delta_x, double *out_646292968222973503) {
  err_fun(nom_x, delta_x, out_646292968222973503);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_7750927415479618731) {
  inv_err_fun(nom_x, true_x, out_7750927415479618731);
}
void car_H_mod_fun(double *state, double *out_2948988962442711327) {
  H_mod_fun(state, out_2948988962442711327);
}
void car_f_fun(double *state, double dt, double *out_3249071863535065436) {
  f_fun(state,  dt, out_3249071863535065436);
}
void car_F_fun(double *state, double dt, double *out_2337302242640436259) {
  F_fun(state,  dt, out_2337302242640436259);
}
void car_h_25(double *state, double *unused, double *out_1075280472096607109) {
  h_25(state, unused, out_1075280472096607109);
}
void car_H_25(double *state, double *unused, double *out_6304566885354603052) {
  H_25(state, unused, out_6304566885354603052);
}
void car_h_24(double *state, double *unused, double *out_187473380620341166) {
  h_24(state, unused, out_187473380620341166);
}
void car_H_24(double *state, double *unused, double *out_4131917286349103486) {
  H_24(state, unused, out_4131917286349103486);
}
void car_h_30(double *state, double *unused, double *out_7936714258363732268) {
  h_30(state, unused, out_7936714258363732268);
}
void car_H_30(double *state, double *unused, double *out_8822899843861851679) {
  H_30(state, unused, out_8822899843861851679);
}
void car_h_26(double *state, double *unused, double *out_2935040990702886623) {
  h_26(state, unused, out_2935040990702886623);
}
void car_H_26(double *state, double *unused, double *out_8837651218594147963) {
  H_26(state, unused, out_8837651218594147963);
}
void car_h_27(double *state, double *unused, double *out_6718010343177563944) {
  h_27(state, unused, out_6718010343177563944);
}
void car_H_27(double *state, double *unused, double *out_7400250158663756720) {
  H_27(state, unused, out_7400250158663756720);
}
void car_h_29(double *state, double *unused, double *out_4626322347128569587) {
  h_29(state, unused, out_4626322347128569587);
}
void car_H_29(double *state, double *unused, double *out_9113612885533307753) {
  H_29(state, unused, out_9113612885533307753);
}
void car_h_28(double *state, double *unused, double *out_6727060462871142027) {
  h_28(state, unused, out_6727060462871142027);
}
void car_H_28(double *state, double *unused, double *out_4250732171106713289) {
  H_28(state, unused, out_4250732171106713289);
}
void car_h_31(double *state, double *unused, double *out_2145346400911783353) {
  h_31(state, unused, out_2145346400911783353);
}
void car_H_31(double *state, double *unused, double *out_1936855464247195352) {
  H_31(state, unused, out_1936855464247195352);
}
void car_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
void car_set_mass(double x) {
  set_mass(x);
}
void car_set_rotational_inertia(double x) {
  set_rotational_inertia(x);
}
void car_set_center_to_front(double x) {
  set_center_to_front(x);
}
void car_set_center_to_rear(double x) {
  set_center_to_rear(x);
}
void car_set_stiffness_front(double x) {
  set_stiffness_front(x);
}
void car_set_stiffness_rear(double x) {
  set_stiffness_rear(x);
}
}

const EKF car = {
  .name = "car",
  .kinds = { 25, 24, 30, 26, 27, 29, 28, 31 },
  .feature_kinds = {  },
  .f_fun = car_f_fun,
  .F_fun = car_F_fun,
  .err_fun = car_err_fun,
  .inv_err_fun = car_inv_err_fun,
  .H_mod_fun = car_H_mod_fun,
  .predict = car_predict,
  .hs = {
    { 25, car_h_25 },
    { 24, car_h_24 },
    { 30, car_h_30 },
    { 26, car_h_26 },
    { 27, car_h_27 },
    { 29, car_h_29 },
    { 28, car_h_28 },
    { 31, car_h_31 },
  },
  .Hs = {
    { 25, car_H_25 },
    { 24, car_H_24 },
    { 30, car_H_30 },
    { 26, car_H_26 },
    { 27, car_H_27 },
    { 29, car_H_29 },
    { 28, car_H_28 },
    { 31, car_H_31 },
  },
  .updates = {
    { 25, car_update_25 },
    { 24, car_update_24 },
    { 30, car_update_30 },
    { 26, car_update_26 },
    { 27, car_update_27 },
    { 29, car_update_29 },
    { 28, car_update_28 },
    { 31, car_update_31 },
  },
  .Hes = {
  },
  .sets = {
    { "mass", car_set_mass },
    { "rotational_inertia", car_set_rotational_inertia },
    { "center_to_front", car_set_center_to_front },
    { "center_to_rear", car_set_center_to_rear },
    { "stiffness_front", car_set_stiffness_front },
    { "stiffness_rear", car_set_stiffness_rear },
  },
  .extra_routines = {
  },
};

ekf_lib_init(car)
