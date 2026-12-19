#include "car.h"

namespace {
#define DIM 9
#define EDIM 9
#define MEDIM 9
typedef void (*Hfun)(double *, double *, double *);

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
void err_fun(double *nom_x, double *delta_x, double *out_5135689961779147671) {
   out_5135689961779147671[0] = delta_x[0] + nom_x[0];
   out_5135689961779147671[1] = delta_x[1] + nom_x[1];
   out_5135689961779147671[2] = delta_x[2] + nom_x[2];
   out_5135689961779147671[3] = delta_x[3] + nom_x[3];
   out_5135689961779147671[4] = delta_x[4] + nom_x[4];
   out_5135689961779147671[5] = delta_x[5] + nom_x[5];
   out_5135689961779147671[6] = delta_x[6] + nom_x[6];
   out_5135689961779147671[7] = delta_x[7] + nom_x[7];
   out_5135689961779147671[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_2436852785288983198) {
   out_2436852785288983198[0] = -nom_x[0] + true_x[0];
   out_2436852785288983198[1] = -nom_x[1] + true_x[1];
   out_2436852785288983198[2] = -nom_x[2] + true_x[2];
   out_2436852785288983198[3] = -nom_x[3] + true_x[3];
   out_2436852785288983198[4] = -nom_x[4] + true_x[4];
   out_2436852785288983198[5] = -nom_x[5] + true_x[5];
   out_2436852785288983198[6] = -nom_x[6] + true_x[6];
   out_2436852785288983198[7] = -nom_x[7] + true_x[7];
   out_2436852785288983198[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_4649470613553253279) {
   out_4649470613553253279[0] = 1.0;
   out_4649470613553253279[1] = 0.0;
   out_4649470613553253279[2] = 0.0;
   out_4649470613553253279[3] = 0.0;
   out_4649470613553253279[4] = 0.0;
   out_4649470613553253279[5] = 0.0;
   out_4649470613553253279[6] = 0.0;
   out_4649470613553253279[7] = 0.0;
   out_4649470613553253279[8] = 0.0;
   out_4649470613553253279[9] = 0.0;
   out_4649470613553253279[10] = 1.0;
   out_4649470613553253279[11] = 0.0;
   out_4649470613553253279[12] = 0.0;
   out_4649470613553253279[13] = 0.0;
   out_4649470613553253279[14] = 0.0;
   out_4649470613553253279[15] = 0.0;
   out_4649470613553253279[16] = 0.0;
   out_4649470613553253279[17] = 0.0;
   out_4649470613553253279[18] = 0.0;
   out_4649470613553253279[19] = 0.0;
   out_4649470613553253279[20] = 1.0;
   out_4649470613553253279[21] = 0.0;
   out_4649470613553253279[22] = 0.0;
   out_4649470613553253279[23] = 0.0;
   out_4649470613553253279[24] = 0.0;
   out_4649470613553253279[25] = 0.0;
   out_4649470613553253279[26] = 0.0;
   out_4649470613553253279[27] = 0.0;
   out_4649470613553253279[28] = 0.0;
   out_4649470613553253279[29] = 0.0;
   out_4649470613553253279[30] = 1.0;
   out_4649470613553253279[31] = 0.0;
   out_4649470613553253279[32] = 0.0;
   out_4649470613553253279[33] = 0.0;
   out_4649470613553253279[34] = 0.0;
   out_4649470613553253279[35] = 0.0;
   out_4649470613553253279[36] = 0.0;
   out_4649470613553253279[37] = 0.0;
   out_4649470613553253279[38] = 0.0;
   out_4649470613553253279[39] = 0.0;
   out_4649470613553253279[40] = 1.0;
   out_4649470613553253279[41] = 0.0;
   out_4649470613553253279[42] = 0.0;
   out_4649470613553253279[43] = 0.0;
   out_4649470613553253279[44] = 0.0;
   out_4649470613553253279[45] = 0.0;
   out_4649470613553253279[46] = 0.0;
   out_4649470613553253279[47] = 0.0;
   out_4649470613553253279[48] = 0.0;
   out_4649470613553253279[49] = 0.0;
   out_4649470613553253279[50] = 1.0;
   out_4649470613553253279[51] = 0.0;
   out_4649470613553253279[52] = 0.0;
   out_4649470613553253279[53] = 0.0;
   out_4649470613553253279[54] = 0.0;
   out_4649470613553253279[55] = 0.0;
   out_4649470613553253279[56] = 0.0;
   out_4649470613553253279[57] = 0.0;
   out_4649470613553253279[58] = 0.0;
   out_4649470613553253279[59] = 0.0;
   out_4649470613553253279[60] = 1.0;
   out_4649470613553253279[61] = 0.0;
   out_4649470613553253279[62] = 0.0;
   out_4649470613553253279[63] = 0.0;
   out_4649470613553253279[64] = 0.0;
   out_4649470613553253279[65] = 0.0;
   out_4649470613553253279[66] = 0.0;
   out_4649470613553253279[67] = 0.0;
   out_4649470613553253279[68] = 0.0;
   out_4649470613553253279[69] = 0.0;
   out_4649470613553253279[70] = 1.0;
   out_4649470613553253279[71] = 0.0;
   out_4649470613553253279[72] = 0.0;
   out_4649470613553253279[73] = 0.0;
   out_4649470613553253279[74] = 0.0;
   out_4649470613553253279[75] = 0.0;
   out_4649470613553253279[76] = 0.0;
   out_4649470613553253279[77] = 0.0;
   out_4649470613553253279[78] = 0.0;
   out_4649470613553253279[79] = 0.0;
   out_4649470613553253279[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_6571861213170713378) {
   out_6571861213170713378[0] = state[0];
   out_6571861213170713378[1] = state[1];
   out_6571861213170713378[2] = state[2];
   out_6571861213170713378[3] = state[3];
   out_6571861213170713378[4] = state[4];
   out_6571861213170713378[5] = dt*(stiffness_front*(-state[2] - state[3] + state[7])*state[0]/state[1] + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/state[4] + ((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4])*state[6] - 9.8100000000000005*state[8]) + state[5];
   out_6571861213170713378[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_6571861213170713378[7] = state[7];
   out_6571861213170713378[8] = state[8];
}
void F_fun(double *state, double dt, double *out_1087839430105950168) {
   out_1087839430105950168[0] = 1;
   out_1087839430105950168[1] = 0;
   out_1087839430105950168[2] = 0;
   out_1087839430105950168[3] = 0;
   out_1087839430105950168[4] = 0;
   out_1087839430105950168[5] = 0;
   out_1087839430105950168[6] = 0;
   out_1087839430105950168[7] = 0;
   out_1087839430105950168[8] = 0;
   out_1087839430105950168[9] = 0;
   out_1087839430105950168[10] = 1;
   out_1087839430105950168[11] = 0;
   out_1087839430105950168[12] = 0;
   out_1087839430105950168[13] = 0;
   out_1087839430105950168[14] = 0;
   out_1087839430105950168[15] = 0;
   out_1087839430105950168[16] = 0;
   out_1087839430105950168[17] = 0;
   out_1087839430105950168[18] = 0;
   out_1087839430105950168[19] = 0;
   out_1087839430105950168[20] = 1;
   out_1087839430105950168[21] = 0;
   out_1087839430105950168[22] = 0;
   out_1087839430105950168[23] = 0;
   out_1087839430105950168[24] = 0;
   out_1087839430105950168[25] = 0;
   out_1087839430105950168[26] = 0;
   out_1087839430105950168[27] = 0;
   out_1087839430105950168[28] = 0;
   out_1087839430105950168[29] = 0;
   out_1087839430105950168[30] = 1;
   out_1087839430105950168[31] = 0;
   out_1087839430105950168[32] = 0;
   out_1087839430105950168[33] = 0;
   out_1087839430105950168[34] = 0;
   out_1087839430105950168[35] = 0;
   out_1087839430105950168[36] = 0;
   out_1087839430105950168[37] = 0;
   out_1087839430105950168[38] = 0;
   out_1087839430105950168[39] = 0;
   out_1087839430105950168[40] = 1;
   out_1087839430105950168[41] = 0;
   out_1087839430105950168[42] = 0;
   out_1087839430105950168[43] = 0;
   out_1087839430105950168[44] = 0;
   out_1087839430105950168[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/state[1] + (-stiffness_front - stiffness_rear)*state[5]/state[4] + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/state[4]);
   out_1087839430105950168[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/pow(state[1], 2);
   out_1087839430105950168[47] = -dt*stiffness_front*state[0]/state[1];
   out_1087839430105950168[48] = -dt*stiffness_front*state[0]/state[1];
   out_1087839430105950168[49] = dt*(-(-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/pow(state[4], 2) + (-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/pow(state[4], 2) - 1)*state[6]);
   out_1087839430105950168[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/state[4] + 1;
   out_1087839430105950168[51] = dt*((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4]);
   out_1087839430105950168[52] = dt*stiffness_front*state[0]/state[1];
   out_1087839430105950168[53] = -9.8100000000000005*dt;
   out_1087839430105950168[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_1087839430105950168[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_1087839430105950168[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_1087839430105950168[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_1087839430105950168[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_1087839430105950168[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_1087839430105950168[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_1087839430105950168[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_1087839430105950168[62] = 0;
   out_1087839430105950168[63] = 0;
   out_1087839430105950168[64] = 0;
   out_1087839430105950168[65] = 0;
   out_1087839430105950168[66] = 0;
   out_1087839430105950168[67] = 0;
   out_1087839430105950168[68] = 0;
   out_1087839430105950168[69] = 0;
   out_1087839430105950168[70] = 1;
   out_1087839430105950168[71] = 0;
   out_1087839430105950168[72] = 0;
   out_1087839430105950168[73] = 0;
   out_1087839430105950168[74] = 0;
   out_1087839430105950168[75] = 0;
   out_1087839430105950168[76] = 0;
   out_1087839430105950168[77] = 0;
   out_1087839430105950168[78] = 0;
   out_1087839430105950168[79] = 0;
   out_1087839430105950168[80] = 1;
}
void h_25(double *state, double *unused, double *out_3825332602077192759) {
   out_3825332602077192759[0] = state[6];
}
void H_25(double *state, double *unused, double *out_4604085234244061100) {
   out_4604085234244061100[0] = 0;
   out_4604085234244061100[1] = 0;
   out_4604085234244061100[2] = 0;
   out_4604085234244061100[3] = 0;
   out_4604085234244061100[4] = 0;
   out_4604085234244061100[5] = 0;
   out_4604085234244061100[6] = 1;
   out_4604085234244061100[7] = 0;
   out_4604085234244061100[8] = 0;
}
void h_24(double *state, double *unused, double *out_8785894283675072253) {
   out_8785894283675072253[0] = state[4];
   out_8785894283675072253[1] = state[5];
}
void H_24(double *state, double *unused, double *out_6829793018222929662) {
   out_6829793018222929662[0] = 0;
   out_6829793018222929662[1] = 0;
   out_6829793018222929662[2] = 0;
   out_6829793018222929662[3] = 0;
   out_6829793018222929662[4] = 1;
   out_6829793018222929662[5] = 0;
   out_6829793018222929662[6] = 0;
   out_6829793018222929662[7] = 0;
   out_6829793018222929662[8] = 0;
   out_6829793018222929662[9] = 0;
   out_6829793018222929662[10] = 0;
   out_6829793018222929662[11] = 0;
   out_6829793018222929662[12] = 0;
   out_6829793018222929662[13] = 0;
   out_6829793018222929662[14] = 1;
   out_6829793018222929662[15] = 0;
   out_6829793018222929662[16] = 0;
   out_6829793018222929662[17] = 0;
}
void h_30(double *state, double *unused, double *out_4814544874641349125) {
   out_4814544874641349125[0] = state[4];
}
void H_30(double *state, double *unused, double *out_4474746287100821030) {
   out_4474746287100821030[0] = 0;
   out_4474746287100821030[1] = 0;
   out_4474746287100821030[2] = 0;
   out_4474746287100821030[3] = 0;
   out_4474746287100821030[4] = 1;
   out_4474746287100821030[5] = 0;
   out_4474746287100821030[6] = 0;
   out_4474746287100821030[7] = 0;
   out_4474746287100821030[8] = 0;
}
void h_26(double *state, double *unused, double *out_8630525931407356846) {
   out_8630525931407356846[0] = state[7];
}
void H_26(double *state, double *unused, double *out_5260939298354373004) {
   out_5260939298354373004[0] = 0;
   out_5260939298354373004[1] = 0;
   out_5260939298354373004[2] = 0;
   out_5260939298354373004[3] = 0;
   out_5260939298354373004[4] = 0;
   out_5260939298354373004[5] = 0;
   out_5260939298354373004[6] = 0;
   out_5260939298354373004[7] = 1;
   out_5260939298354373004[8] = 0;
}
void h_27(double *state, double *unused, double *out_1702504036705876765) {
   out_1702504036705876765[0] = state[3];
}
void H_27(double *state, double *unused, double *out_2299982975300396119) {
   out_2299982975300396119[0] = 0;
   out_2299982975300396119[1] = 0;
   out_2299982975300396119[2] = 0;
   out_2299982975300396119[3] = 1;
   out_2299982975300396119[4] = 0;
   out_2299982975300396119[5] = 0;
   out_2299982975300396119[6] = 0;
   out_2299982975300396119[7] = 0;
   out_2299982975300396119[8] = 0;
}
void h_29(double *state, double *unused, double *out_5982288675717490862) {
   out_5982288675717490862[0] = state[1];
}
void H_29(double *state, double *unused, double *out_4984977631415213214) {
   out_4984977631415213214[0] = 0;
   out_4984977631415213214[1] = 1;
   out_4984977631415213214[2] = 0;
   out_4984977631415213214[3] = 0;
   out_4984977631415213214[4] = 0;
   out_4984977631415213214[5] = 0;
   out_4984977631415213214[6] = 0;
   out_4984977631415213214[7] = 0;
   out_4984977631415213214[8] = 0;
}
void h_28(double *state, double *unused, double *out_4696537480707972381) {
   out_4696537480707972381[0] = state[0];
}
void H_28(double *state, double *unused, double *out_6948607902980539465) {
   out_6948607902980539465[0] = 1;
   out_6948607902980539465[1] = 0;
   out_6948607902980539465[2] = 0;
   out_6948607902980539465[3] = 0;
   out_6948607902980539465[4] = 0;
   out_6948607902980539465[5] = 0;
   out_6948607902980539465[6] = 0;
   out_6948607902980539465[7] = 0;
   out_6948607902980539465[8] = 0;
}
void h_31(double *state, double *unused, double *out_7160852707383470532) {
   out_7160852707383470532[0] = state[8];
}
void H_31(double *state, double *unused, double *out_4634731196121021528) {
   out_4634731196121021528[0] = 0;
   out_4634731196121021528[1] = 0;
   out_4634731196121021528[2] = 0;
   out_4634731196121021528[3] = 0;
   out_4634731196121021528[4] = 0;
   out_4634731196121021528[5] = 0;
   out_4634731196121021528[6] = 0;
   out_4634731196121021528[7] = 0;
   out_4634731196121021528[8] = 1;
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
void car_err_fun(double *nom_x, double *delta_x, double *out_5135689961779147671) {
  err_fun(nom_x, delta_x, out_5135689961779147671);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_2436852785288983198) {
  inv_err_fun(nom_x, true_x, out_2436852785288983198);
}
void car_H_mod_fun(double *state, double *out_4649470613553253279) {
  H_mod_fun(state, out_4649470613553253279);
}
void car_f_fun(double *state, double dt, double *out_6571861213170713378) {
  f_fun(state,  dt, out_6571861213170713378);
}
void car_F_fun(double *state, double dt, double *out_1087839430105950168) {
  F_fun(state,  dt, out_1087839430105950168);
}
void car_h_25(double *state, double *unused, double *out_3825332602077192759) {
  h_25(state, unused, out_3825332602077192759);
}
void car_H_25(double *state, double *unused, double *out_4604085234244061100) {
  H_25(state, unused, out_4604085234244061100);
}
void car_h_24(double *state, double *unused, double *out_8785894283675072253) {
  h_24(state, unused, out_8785894283675072253);
}
void car_H_24(double *state, double *unused, double *out_6829793018222929662) {
  H_24(state, unused, out_6829793018222929662);
}
void car_h_30(double *state, double *unused, double *out_4814544874641349125) {
  h_30(state, unused, out_4814544874641349125);
}
void car_H_30(double *state, double *unused, double *out_4474746287100821030) {
  H_30(state, unused, out_4474746287100821030);
}
void car_h_26(double *state, double *unused, double *out_8630525931407356846) {
  h_26(state, unused, out_8630525931407356846);
}
void car_H_26(double *state, double *unused, double *out_5260939298354373004) {
  H_26(state, unused, out_5260939298354373004);
}
void car_h_27(double *state, double *unused, double *out_1702504036705876765) {
  h_27(state, unused, out_1702504036705876765);
}
void car_H_27(double *state, double *unused, double *out_2299982975300396119) {
  H_27(state, unused, out_2299982975300396119);
}
void car_h_29(double *state, double *unused, double *out_5982288675717490862) {
  h_29(state, unused, out_5982288675717490862);
}
void car_H_29(double *state, double *unused, double *out_4984977631415213214) {
  H_29(state, unused, out_4984977631415213214);
}
void car_h_28(double *state, double *unused, double *out_4696537480707972381) {
  h_28(state, unused, out_4696537480707972381);
}
void car_H_28(double *state, double *unused, double *out_6948607902980539465) {
  H_28(state, unused, out_6948607902980539465);
}
void car_h_31(double *state, double *unused, double *out_7160852707383470532) {
  h_31(state, unused, out_7160852707383470532);
}
void car_H_31(double *state, double *unused, double *out_4634731196121021528) {
  H_31(state, unused, out_4634731196121021528);
}
void car_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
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
