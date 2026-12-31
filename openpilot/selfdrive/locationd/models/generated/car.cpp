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
void err_fun(double *nom_x, double *delta_x, double *out_3674310501719961031) {
   out_3674310501719961031[0] = delta_x[0] + nom_x[0];
   out_3674310501719961031[1] = delta_x[1] + nom_x[1];
   out_3674310501719961031[2] = delta_x[2] + nom_x[2];
   out_3674310501719961031[3] = delta_x[3] + nom_x[3];
   out_3674310501719961031[4] = delta_x[4] + nom_x[4];
   out_3674310501719961031[5] = delta_x[5] + nom_x[5];
   out_3674310501719961031[6] = delta_x[6] + nom_x[6];
   out_3674310501719961031[7] = delta_x[7] + nom_x[7];
   out_3674310501719961031[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_7021378355921069946) {
   out_7021378355921069946[0] = -nom_x[0] + true_x[0];
   out_7021378355921069946[1] = -nom_x[1] + true_x[1];
   out_7021378355921069946[2] = -nom_x[2] + true_x[2];
   out_7021378355921069946[3] = -nom_x[3] + true_x[3];
   out_7021378355921069946[4] = -nom_x[4] + true_x[4];
   out_7021378355921069946[5] = -nom_x[5] + true_x[5];
   out_7021378355921069946[6] = -nom_x[6] + true_x[6];
   out_7021378355921069946[7] = -nom_x[7] + true_x[7];
   out_7021378355921069946[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_613098447065791327) {
   out_613098447065791327[0] = 1.0;
   out_613098447065791327[1] = 0.0;
   out_613098447065791327[2] = 0.0;
   out_613098447065791327[3] = 0.0;
   out_613098447065791327[4] = 0.0;
   out_613098447065791327[5] = 0.0;
   out_613098447065791327[6] = 0.0;
   out_613098447065791327[7] = 0.0;
   out_613098447065791327[8] = 0.0;
   out_613098447065791327[9] = 0.0;
   out_613098447065791327[10] = 1.0;
   out_613098447065791327[11] = 0.0;
   out_613098447065791327[12] = 0.0;
   out_613098447065791327[13] = 0.0;
   out_613098447065791327[14] = 0.0;
   out_613098447065791327[15] = 0.0;
   out_613098447065791327[16] = 0.0;
   out_613098447065791327[17] = 0.0;
   out_613098447065791327[18] = 0.0;
   out_613098447065791327[19] = 0.0;
   out_613098447065791327[20] = 1.0;
   out_613098447065791327[21] = 0.0;
   out_613098447065791327[22] = 0.0;
   out_613098447065791327[23] = 0.0;
   out_613098447065791327[24] = 0.0;
   out_613098447065791327[25] = 0.0;
   out_613098447065791327[26] = 0.0;
   out_613098447065791327[27] = 0.0;
   out_613098447065791327[28] = 0.0;
   out_613098447065791327[29] = 0.0;
   out_613098447065791327[30] = 1.0;
   out_613098447065791327[31] = 0.0;
   out_613098447065791327[32] = 0.0;
   out_613098447065791327[33] = 0.0;
   out_613098447065791327[34] = 0.0;
   out_613098447065791327[35] = 0.0;
   out_613098447065791327[36] = 0.0;
   out_613098447065791327[37] = 0.0;
   out_613098447065791327[38] = 0.0;
   out_613098447065791327[39] = 0.0;
   out_613098447065791327[40] = 1.0;
   out_613098447065791327[41] = 0.0;
   out_613098447065791327[42] = 0.0;
   out_613098447065791327[43] = 0.0;
   out_613098447065791327[44] = 0.0;
   out_613098447065791327[45] = 0.0;
   out_613098447065791327[46] = 0.0;
   out_613098447065791327[47] = 0.0;
   out_613098447065791327[48] = 0.0;
   out_613098447065791327[49] = 0.0;
   out_613098447065791327[50] = 1.0;
   out_613098447065791327[51] = 0.0;
   out_613098447065791327[52] = 0.0;
   out_613098447065791327[53] = 0.0;
   out_613098447065791327[54] = 0.0;
   out_613098447065791327[55] = 0.0;
   out_613098447065791327[56] = 0.0;
   out_613098447065791327[57] = 0.0;
   out_613098447065791327[58] = 0.0;
   out_613098447065791327[59] = 0.0;
   out_613098447065791327[60] = 1.0;
   out_613098447065791327[61] = 0.0;
   out_613098447065791327[62] = 0.0;
   out_613098447065791327[63] = 0.0;
   out_613098447065791327[64] = 0.0;
   out_613098447065791327[65] = 0.0;
   out_613098447065791327[66] = 0.0;
   out_613098447065791327[67] = 0.0;
   out_613098447065791327[68] = 0.0;
   out_613098447065791327[69] = 0.0;
   out_613098447065791327[70] = 1.0;
   out_613098447065791327[71] = 0.0;
   out_613098447065791327[72] = 0.0;
   out_613098447065791327[73] = 0.0;
   out_613098447065791327[74] = 0.0;
   out_613098447065791327[75] = 0.0;
   out_613098447065791327[76] = 0.0;
   out_613098447065791327[77] = 0.0;
   out_613098447065791327[78] = 0.0;
   out_613098447065791327[79] = 0.0;
   out_613098447065791327[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_6759231984202359150) {
   out_6759231984202359150[0] = state[0];
   out_6759231984202359150[1] = state[1];
   out_6759231984202359150[2] = state[2];
   out_6759231984202359150[3] = state[3];
   out_6759231984202359150[4] = state[4];
   out_6759231984202359150[5] = dt*(stiffness_front*(-state[2] - state[3] + state[7])*state[0]/state[1] + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/state[4] + ((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4])*state[6] - 9.8100000000000005*state[8]) + state[5];
   out_6759231984202359150[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_6759231984202359150[7] = state[7];
   out_6759231984202359150[8] = state[8];
}
void F_fun(double *state, double dt, double *out_2539404703142360817) {
   out_2539404703142360817[0] = 1;
   out_2539404703142360817[1] = 0;
   out_2539404703142360817[2] = 0;
   out_2539404703142360817[3] = 0;
   out_2539404703142360817[4] = 0;
   out_2539404703142360817[5] = 0;
   out_2539404703142360817[6] = 0;
   out_2539404703142360817[7] = 0;
   out_2539404703142360817[8] = 0;
   out_2539404703142360817[9] = 0;
   out_2539404703142360817[10] = 1;
   out_2539404703142360817[11] = 0;
   out_2539404703142360817[12] = 0;
   out_2539404703142360817[13] = 0;
   out_2539404703142360817[14] = 0;
   out_2539404703142360817[15] = 0;
   out_2539404703142360817[16] = 0;
   out_2539404703142360817[17] = 0;
   out_2539404703142360817[18] = 0;
   out_2539404703142360817[19] = 0;
   out_2539404703142360817[20] = 1;
   out_2539404703142360817[21] = 0;
   out_2539404703142360817[22] = 0;
   out_2539404703142360817[23] = 0;
   out_2539404703142360817[24] = 0;
   out_2539404703142360817[25] = 0;
   out_2539404703142360817[26] = 0;
   out_2539404703142360817[27] = 0;
   out_2539404703142360817[28] = 0;
   out_2539404703142360817[29] = 0;
   out_2539404703142360817[30] = 1;
   out_2539404703142360817[31] = 0;
   out_2539404703142360817[32] = 0;
   out_2539404703142360817[33] = 0;
   out_2539404703142360817[34] = 0;
   out_2539404703142360817[35] = 0;
   out_2539404703142360817[36] = 0;
   out_2539404703142360817[37] = 0;
   out_2539404703142360817[38] = 0;
   out_2539404703142360817[39] = 0;
   out_2539404703142360817[40] = 1;
   out_2539404703142360817[41] = 0;
   out_2539404703142360817[42] = 0;
   out_2539404703142360817[43] = 0;
   out_2539404703142360817[44] = 0;
   out_2539404703142360817[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/state[1] + (-stiffness_front - stiffness_rear)*state[5]/state[4] + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/state[4]);
   out_2539404703142360817[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/pow(state[1], 2);
   out_2539404703142360817[47] = -dt*stiffness_front*state[0]/state[1];
   out_2539404703142360817[48] = -dt*stiffness_front*state[0]/state[1];
   out_2539404703142360817[49] = dt*(-(-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/pow(state[4], 2) + (-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/pow(state[4], 2) - 1)*state[6]);
   out_2539404703142360817[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/state[4] + 1;
   out_2539404703142360817[51] = dt*((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4]);
   out_2539404703142360817[52] = dt*stiffness_front*state[0]/state[1];
   out_2539404703142360817[53] = -9.8100000000000005*dt;
   out_2539404703142360817[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_2539404703142360817[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_2539404703142360817[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_2539404703142360817[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_2539404703142360817[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_2539404703142360817[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_2539404703142360817[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_2539404703142360817[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_2539404703142360817[62] = 0;
   out_2539404703142360817[63] = 0;
   out_2539404703142360817[64] = 0;
   out_2539404703142360817[65] = 0;
   out_2539404703142360817[66] = 0;
   out_2539404703142360817[67] = 0;
   out_2539404703142360817[68] = 0;
   out_2539404703142360817[69] = 0;
   out_2539404703142360817[70] = 1;
   out_2539404703142360817[71] = 0;
   out_2539404703142360817[72] = 0;
   out_2539404703142360817[73] = 0;
   out_2539404703142360817[74] = 0;
   out_2539404703142360817[75] = 0;
   out_2539404703142360817[76] = 0;
   out_2539404703142360817[77] = 0;
   out_2539404703142360817[78] = 0;
   out_2539404703142360817[79] = 0;
   out_2539404703142360817[80] = 1;
}
void h_25(double *state, double *unused, double *out_4415920445868287688) {
   out_4415920445868287688[0] = state[6];
}
void H_25(double *state, double *unused, double *out_8640457400731523052) {
   out_8640457400731523052[0] = 0;
   out_8640457400731523052[1] = 0;
   out_8640457400731523052[2] = 0;
   out_8640457400731523052[3] = 0;
   out_8640457400731523052[4] = 0;
   out_8640457400731523052[5] = 0;
   out_8640457400731523052[6] = 1;
   out_8640457400731523052[7] = 0;
   out_8640457400731523052[8] = 0;
}
void h_24(double *state, double *unused, double *out_2182002371479176917) {
   out_2182002371479176917[0] = state[4];
   out_2182002371479176917[1] = state[5];
}
void H_24(double *state, double *unused, double *out_6467807801726023486) {
   out_6467807801726023486[0] = 0;
   out_6467807801726023486[1] = 0;
   out_6467807801726023486[2] = 0;
   out_6467807801726023486[3] = 0;
   out_6467807801726023486[4] = 1;
   out_6467807801726023486[5] = 0;
   out_6467807801726023486[6] = 0;
   out_6467807801726023486[7] = 0;
   out_6467807801726023486[8] = 0;
   out_6467807801726023486[9] = 0;
   out_6467807801726023486[10] = 0;
   out_6467807801726023486[11] = 0;
   out_6467807801726023486[12] = 0;
   out_6467807801726023486[13] = 0;
   out_6467807801726023486[14] = 1;
   out_6467807801726023486[15] = 0;
   out_6467807801726023486[16] = 0;
   out_6467807801726023486[17] = 0;
}
void h_30(double *state, double *unused, double *out_1497812580802460685) {
   out_1497812580802460685[0] = state[4];
}
void H_30(double *state, double *unused, double *out_7287953714470779937) {
   out_7287953714470779937[0] = 0;
   out_7287953714470779937[1] = 0;
   out_7287953714470779937[2] = 0;
   out_7287953714470779937[3] = 0;
   out_7287953714470779937[4] = 1;
   out_7287953714470779937[5] = 0;
   out_7287953714470779937[6] = 0;
   out_7287953714470779937[7] = 0;
   out_7287953714470779937[8] = 0;
}
void h_26(double *state, double *unused, double *out_5504950122990605094) {
   out_5504950122990605094[0] = state[7];
}
void H_26(double *state, double *unused, double *out_4898954081857466828) {
   out_4898954081857466828[0] = 0;
   out_4898954081857466828[1] = 0;
   out_4898954081857466828[2] = 0;
   out_4898954081857466828[3] = 0;
   out_4898954081857466828[4] = 0;
   out_4898954081857466828[5] = 0;
   out_4898954081857466828[6] = 0;
   out_4898954081857466828[7] = 1;
   out_4898954081857466828[8] = 0;
}
void h_27(double *state, double *unused, double *out_9029150360180418283) {
   out_9029150360180418283[0] = state[3];
}
void H_27(double *state, double *unused, double *out_5064359643286836720) {
   out_5064359643286836720[0] = 0;
   out_5064359643286836720[1] = 0;
   out_5064359643286836720[2] = 0;
   out_5064359643286836720[3] = 1;
   out_5064359643286836720[4] = 0;
   out_5064359643286836720[5] = 0;
   out_5064359643286836720[6] = 0;
   out_5064359643286836720[7] = 0;
   out_5064359643286836720[8] = 0;
}
void h_29(double *state, double *unused, double *out_2873703164339758154) {
   out_2873703164339758154[0] = state[1];
}
void H_29(double *state, double *unused, double *out_6777722370156387753) {
   out_6777722370156387753[0] = 0;
   out_6777722370156387753[1] = 1;
   out_6777722370156387753[2] = 0;
   out_6777722370156387753[3] = 0;
   out_6777722370156387753[4] = 0;
   out_6777722370156387753[5] = 0;
   out_6777722370156387753[6] = 0;
   out_6777722370156387753[7] = 0;
   out_6777722370156387753[8] = 0;
}
void h_28(double *state, double *unused, double *out_4027477092519572638) {
   out_4027477092519572638[0] = state[0];
}
void H_28(double *state, double *unused, double *out_6586622686483633289) {
   out_6586622686483633289[0] = 1;
   out_6586622686483633289[1] = 0;
   out_6586622686483633289[2] = 0;
   out_6586622686483633289[3] = 0;
   out_6586622686483633289[4] = 0;
   out_6586622686483633289[5] = 0;
   out_6586622686483633289[6] = 0;
   out_6586622686483633289[7] = 0;
   out_6586622686483633289[8] = 0;
}
void h_31(double *state, double *unused, double *out_6267558371020591487) {
   out_6267558371020591487[0] = state[8];
}
void H_31(double *state, double *unused, double *out_8671103362608483480) {
   out_8671103362608483480[0] = 0;
   out_8671103362608483480[1] = 0;
   out_8671103362608483480[2] = 0;
   out_8671103362608483480[3] = 0;
   out_8671103362608483480[4] = 0;
   out_8671103362608483480[5] = 0;
   out_8671103362608483480[6] = 0;
   out_8671103362608483480[7] = 0;
   out_8671103362608483480[8] = 1;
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
void car_err_fun(double *nom_x, double *delta_x, double *out_3674310501719961031) {
  err_fun(nom_x, delta_x, out_3674310501719961031);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_7021378355921069946) {
  inv_err_fun(nom_x, true_x, out_7021378355921069946);
}
void car_H_mod_fun(double *state, double *out_613098447065791327) {
  H_mod_fun(state, out_613098447065791327);
}
void car_f_fun(double *state, double dt, double *out_6759231984202359150) {
  f_fun(state,  dt, out_6759231984202359150);
}
void car_F_fun(double *state, double dt, double *out_2539404703142360817) {
  F_fun(state,  dt, out_2539404703142360817);
}
void car_h_25(double *state, double *unused, double *out_4415920445868287688) {
  h_25(state, unused, out_4415920445868287688);
}
void car_H_25(double *state, double *unused, double *out_8640457400731523052) {
  H_25(state, unused, out_8640457400731523052);
}
void car_h_24(double *state, double *unused, double *out_2182002371479176917) {
  h_24(state, unused, out_2182002371479176917);
}
void car_H_24(double *state, double *unused, double *out_6467807801726023486) {
  H_24(state, unused, out_6467807801726023486);
}
void car_h_30(double *state, double *unused, double *out_1497812580802460685) {
  h_30(state, unused, out_1497812580802460685);
}
void car_H_30(double *state, double *unused, double *out_7287953714470779937) {
  H_30(state, unused, out_7287953714470779937);
}
void car_h_26(double *state, double *unused, double *out_5504950122990605094) {
  h_26(state, unused, out_5504950122990605094);
}
void car_H_26(double *state, double *unused, double *out_4898954081857466828) {
  H_26(state, unused, out_4898954081857466828);
}
void car_h_27(double *state, double *unused, double *out_9029150360180418283) {
  h_27(state, unused, out_9029150360180418283);
}
void car_H_27(double *state, double *unused, double *out_5064359643286836720) {
  H_27(state, unused, out_5064359643286836720);
}
void car_h_29(double *state, double *unused, double *out_2873703164339758154) {
  h_29(state, unused, out_2873703164339758154);
}
void car_H_29(double *state, double *unused, double *out_6777722370156387753) {
  H_29(state, unused, out_6777722370156387753);
}
void car_h_28(double *state, double *unused, double *out_4027477092519572638) {
  h_28(state, unused, out_4027477092519572638);
}
void car_H_28(double *state, double *unused, double *out_6586622686483633289) {
  H_28(state, unused, out_6586622686483633289);
}
void car_h_31(double *state, double *unused, double *out_6267558371020591487) {
  h_31(state, unused, out_6267558371020591487);
}
void car_H_31(double *state, double *unused, double *out_8671103362608483480) {
  H_31(state, unused, out_8671103362608483480);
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
