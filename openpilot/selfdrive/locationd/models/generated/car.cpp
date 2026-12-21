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
void err_fun(double *nom_x, double *delta_x, double *out_7786296763773806035) {
   out_7786296763773806035[0] = delta_x[0] + nom_x[0];
   out_7786296763773806035[1] = delta_x[1] + nom_x[1];
   out_7786296763773806035[2] = delta_x[2] + nom_x[2];
   out_7786296763773806035[3] = delta_x[3] + nom_x[3];
   out_7786296763773806035[4] = delta_x[4] + nom_x[4];
   out_7786296763773806035[5] = delta_x[5] + nom_x[5];
   out_7786296763773806035[6] = delta_x[6] + nom_x[6];
   out_7786296763773806035[7] = delta_x[7] + nom_x[7];
   out_7786296763773806035[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_3614500531438685392) {
   out_3614500531438685392[0] = -nom_x[0] + true_x[0];
   out_3614500531438685392[1] = -nom_x[1] + true_x[1];
   out_3614500531438685392[2] = -nom_x[2] + true_x[2];
   out_3614500531438685392[3] = -nom_x[3] + true_x[3];
   out_3614500531438685392[4] = -nom_x[4] + true_x[4];
   out_3614500531438685392[5] = -nom_x[5] + true_x[5];
   out_3614500531438685392[6] = -nom_x[6] + true_x[6];
   out_3614500531438685392[7] = -nom_x[7] + true_x[7];
   out_3614500531438685392[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_6656784432587582870) {
   out_6656784432587582870[0] = 1.0;
   out_6656784432587582870[1] = 0.0;
   out_6656784432587582870[2] = 0.0;
   out_6656784432587582870[3] = 0.0;
   out_6656784432587582870[4] = 0.0;
   out_6656784432587582870[5] = 0.0;
   out_6656784432587582870[6] = 0.0;
   out_6656784432587582870[7] = 0.0;
   out_6656784432587582870[8] = 0.0;
   out_6656784432587582870[9] = 0.0;
   out_6656784432587582870[10] = 1.0;
   out_6656784432587582870[11] = 0.0;
   out_6656784432587582870[12] = 0.0;
   out_6656784432587582870[13] = 0.0;
   out_6656784432587582870[14] = 0.0;
   out_6656784432587582870[15] = 0.0;
   out_6656784432587582870[16] = 0.0;
   out_6656784432587582870[17] = 0.0;
   out_6656784432587582870[18] = 0.0;
   out_6656784432587582870[19] = 0.0;
   out_6656784432587582870[20] = 1.0;
   out_6656784432587582870[21] = 0.0;
   out_6656784432587582870[22] = 0.0;
   out_6656784432587582870[23] = 0.0;
   out_6656784432587582870[24] = 0.0;
   out_6656784432587582870[25] = 0.0;
   out_6656784432587582870[26] = 0.0;
   out_6656784432587582870[27] = 0.0;
   out_6656784432587582870[28] = 0.0;
   out_6656784432587582870[29] = 0.0;
   out_6656784432587582870[30] = 1.0;
   out_6656784432587582870[31] = 0.0;
   out_6656784432587582870[32] = 0.0;
   out_6656784432587582870[33] = 0.0;
   out_6656784432587582870[34] = 0.0;
   out_6656784432587582870[35] = 0.0;
   out_6656784432587582870[36] = 0.0;
   out_6656784432587582870[37] = 0.0;
   out_6656784432587582870[38] = 0.0;
   out_6656784432587582870[39] = 0.0;
   out_6656784432587582870[40] = 1.0;
   out_6656784432587582870[41] = 0.0;
   out_6656784432587582870[42] = 0.0;
   out_6656784432587582870[43] = 0.0;
   out_6656784432587582870[44] = 0.0;
   out_6656784432587582870[45] = 0.0;
   out_6656784432587582870[46] = 0.0;
   out_6656784432587582870[47] = 0.0;
   out_6656784432587582870[48] = 0.0;
   out_6656784432587582870[49] = 0.0;
   out_6656784432587582870[50] = 1.0;
   out_6656784432587582870[51] = 0.0;
   out_6656784432587582870[52] = 0.0;
   out_6656784432587582870[53] = 0.0;
   out_6656784432587582870[54] = 0.0;
   out_6656784432587582870[55] = 0.0;
   out_6656784432587582870[56] = 0.0;
   out_6656784432587582870[57] = 0.0;
   out_6656784432587582870[58] = 0.0;
   out_6656784432587582870[59] = 0.0;
   out_6656784432587582870[60] = 1.0;
   out_6656784432587582870[61] = 0.0;
   out_6656784432587582870[62] = 0.0;
   out_6656784432587582870[63] = 0.0;
   out_6656784432587582870[64] = 0.0;
   out_6656784432587582870[65] = 0.0;
   out_6656784432587582870[66] = 0.0;
   out_6656784432587582870[67] = 0.0;
   out_6656784432587582870[68] = 0.0;
   out_6656784432587582870[69] = 0.0;
   out_6656784432587582870[70] = 1.0;
   out_6656784432587582870[71] = 0.0;
   out_6656784432587582870[72] = 0.0;
   out_6656784432587582870[73] = 0.0;
   out_6656784432587582870[74] = 0.0;
   out_6656784432587582870[75] = 0.0;
   out_6656784432587582870[76] = 0.0;
   out_6656784432587582870[77] = 0.0;
   out_6656784432587582870[78] = 0.0;
   out_6656784432587582870[79] = 0.0;
   out_6656784432587582870[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_4948532535905257549) {
   out_4948532535905257549[0] = state[0];
   out_4948532535905257549[1] = state[1];
   out_4948532535905257549[2] = state[2];
   out_4948532535905257549[3] = state[3];
   out_4948532535905257549[4] = state[4];
   out_4948532535905257549[5] = dt*(stiffness_front*(-state[2] - state[3] + state[7])*state[0]/state[1] + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/state[4] + ((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4])*state[6] - 9.8100000000000005*state[8]) + state[5];
   out_4948532535905257549[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_4948532535905257549[7] = state[7];
   out_4948532535905257549[8] = state[8];
}
void F_fun(double *state, double dt, double *out_1080938802322655886) {
   out_1080938802322655886[0] = 1;
   out_1080938802322655886[1] = 0;
   out_1080938802322655886[2] = 0;
   out_1080938802322655886[3] = 0;
   out_1080938802322655886[4] = 0;
   out_1080938802322655886[5] = 0;
   out_1080938802322655886[6] = 0;
   out_1080938802322655886[7] = 0;
   out_1080938802322655886[8] = 0;
   out_1080938802322655886[9] = 0;
   out_1080938802322655886[10] = 1;
   out_1080938802322655886[11] = 0;
   out_1080938802322655886[12] = 0;
   out_1080938802322655886[13] = 0;
   out_1080938802322655886[14] = 0;
   out_1080938802322655886[15] = 0;
   out_1080938802322655886[16] = 0;
   out_1080938802322655886[17] = 0;
   out_1080938802322655886[18] = 0;
   out_1080938802322655886[19] = 0;
   out_1080938802322655886[20] = 1;
   out_1080938802322655886[21] = 0;
   out_1080938802322655886[22] = 0;
   out_1080938802322655886[23] = 0;
   out_1080938802322655886[24] = 0;
   out_1080938802322655886[25] = 0;
   out_1080938802322655886[26] = 0;
   out_1080938802322655886[27] = 0;
   out_1080938802322655886[28] = 0;
   out_1080938802322655886[29] = 0;
   out_1080938802322655886[30] = 1;
   out_1080938802322655886[31] = 0;
   out_1080938802322655886[32] = 0;
   out_1080938802322655886[33] = 0;
   out_1080938802322655886[34] = 0;
   out_1080938802322655886[35] = 0;
   out_1080938802322655886[36] = 0;
   out_1080938802322655886[37] = 0;
   out_1080938802322655886[38] = 0;
   out_1080938802322655886[39] = 0;
   out_1080938802322655886[40] = 1;
   out_1080938802322655886[41] = 0;
   out_1080938802322655886[42] = 0;
   out_1080938802322655886[43] = 0;
   out_1080938802322655886[44] = 0;
   out_1080938802322655886[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/state[1] + (-stiffness_front - stiffness_rear)*state[5]/state[4] + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/state[4]);
   out_1080938802322655886[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/pow(state[1], 2);
   out_1080938802322655886[47] = -dt*stiffness_front*state[0]/state[1];
   out_1080938802322655886[48] = -dt*stiffness_front*state[0]/state[1];
   out_1080938802322655886[49] = dt*(-(-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/pow(state[4], 2) + (-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/pow(state[4], 2) - 1)*state[6]);
   out_1080938802322655886[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/state[4] + 1;
   out_1080938802322655886[51] = dt*((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4]);
   out_1080938802322655886[52] = dt*stiffness_front*state[0]/state[1];
   out_1080938802322655886[53] = -9.8100000000000005*dt;
   out_1080938802322655886[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_1080938802322655886[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_1080938802322655886[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_1080938802322655886[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_1080938802322655886[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_1080938802322655886[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_1080938802322655886[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_1080938802322655886[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_1080938802322655886[62] = 0;
   out_1080938802322655886[63] = 0;
   out_1080938802322655886[64] = 0;
   out_1080938802322655886[65] = 0;
   out_1080938802322655886[66] = 0;
   out_1080938802322655886[67] = 0;
   out_1080938802322655886[68] = 0;
   out_1080938802322655886[69] = 0;
   out_1080938802322655886[70] = 1;
   out_1080938802322655886[71] = 0;
   out_1080938802322655886[72] = 0;
   out_1080938802322655886[73] = 0;
   out_1080938802322655886[74] = 0;
   out_1080938802322655886[75] = 0;
   out_1080938802322655886[76] = 0;
   out_1080938802322655886[77] = 0;
   out_1080938802322655886[78] = 0;
   out_1080938802322655886[79] = 0;
   out_1080938802322655886[80] = 1;
}
void h_25(double *state, double *unused, double *out_92340832927999538) {
   out_92340832927999538[0] = state[6];
}
void H_25(double *state, double *unused, double *out_3868621608148108941) {
   out_3868621608148108941[0] = 0;
   out_3868621608148108941[1] = 0;
   out_3868621608148108941[2] = 0;
   out_3868621608148108941[3] = 0;
   out_3868621608148108941[4] = 0;
   out_3868621608148108941[5] = 0;
   out_3868621608148108941[6] = 1;
   out_3868621608148108941[7] = 0;
   out_3868621608148108941[8] = 0;
}
void h_24(double *state, double *unused, double *out_3984703512741974635) {
   out_3984703512741974635[0] = state[4];
   out_3984703512741974635[1] = state[5];
}
void H_24(double *state, double *unused, double *out_310696009345785805) {
   out_310696009345785805[0] = 0;
   out_310696009345785805[1] = 0;
   out_310696009345785805[2] = 0;
   out_310696009345785805[3] = 0;
   out_310696009345785805[4] = 1;
   out_310696009345785805[5] = 0;
   out_310696009345785805[6] = 0;
   out_310696009345785805[7] = 0;
   out_310696009345785805[8] = 0;
   out_310696009345785805[9] = 0;
   out_310696009345785805[10] = 0;
   out_310696009345785805[11] = 0;
   out_310696009345785805[12] = 0;
   out_310696009345785805[13] = 0;
   out_310696009345785805[14] = 1;
   out_310696009345785805[15] = 0;
   out_310696009345785805[16] = 0;
   out_310696009345785805[17] = 0;
}
void h_30(double *state, double *unused, double *out_64845835423129607) {
   out_64845835423129607[0] = state[4];
}
void H_30(double *state, double *unused, double *out_8396317938275717139) {
   out_8396317938275717139[0] = 0;
   out_8396317938275717139[1] = 0;
   out_8396317938275717139[2] = 0;
   out_8396317938275717139[3] = 0;
   out_8396317938275717139[4] = 1;
   out_8396317938275717139[5] = 0;
   out_8396317938275717139[6] = 0;
   out_8396317938275717139[7] = 0;
   out_8396317938275717139[8] = 0;
}
void h_26(double *state, double *unused, double *out_2747706267846723776) {
   out_2747706267846723776[0] = state[7];
}
void H_26(double *state, double *unused, double *out_7610124927022165165) {
   out_7610124927022165165[0] = 0;
   out_7610124927022165165[1] = 0;
   out_7610124927022165165[2] = 0;
   out_7610124927022165165[3] = 0;
   out_7610124927022165165[4] = 0;
   out_7610124927022165165[5] = 0;
   out_7610124927022165165[6] = 0;
   out_7610124927022165165[7] = 1;
   out_7610124927022165165[8] = 0;
}
void h_27(double *state, double *unused, double *out_5538245589851079592) {
   out_5538245589851079592[0] = state[3];
}
void H_27(double *state, double *unused, double *out_7875662823633409566) {
   out_7875662823633409566[0] = 0;
   out_7875662823633409566[1] = 0;
   out_7875662823633409566[2] = 0;
   out_7875662823633409566[3] = 1;
   out_7875662823633409566[4] = 0;
   out_7875662823633409566[5] = 0;
   out_7875662823633409566[6] = 0;
   out_7875662823633409566[7] = 0;
   out_7875662823633409566[8] = 0;
}
void h_29(double *state, double *unused, double *out_2669251156231827258) {
   out_2669251156231827258[0] = state[1];
}
void H_29(double *state, double *unused, double *out_7886086593961324955) {
   out_7886086593961324955[0] = 0;
   out_7886086593961324955[1] = 1;
   out_7886086593961324955[2] = 0;
   out_7886086593961324955[3] = 0;
   out_7886086593961324955[4] = 0;
   out_7886086593961324955[5] = 0;
   out_7886086593961324955[6] = 0;
   out_7886086593961324955[7] = 0;
   out_7886086593961324955[8] = 0;
}
void h_28(double *state, double *unused, double *out_3887955071417995582) {
   out_3887955071417995582[0] = state[0];
}
void H_28(double *state, double *unused, double *out_5922456322395998704) {
   out_5922456322395998704[0] = 1;
   out_5922456322395998704[1] = 0;
   out_5922456322395998704[2] = 0;
   out_5922456322395998704[3] = 0;
   out_5922456322395998704[4] = 0;
   out_5922456322395998704[5] = 0;
   out_5922456322395998704[6] = 0;
   out_5922456322395998704[7] = 0;
   out_5922456322395998704[8] = 0;
}
void h_31(double *state, double *unused, double *out_7552899597176887863) {
   out_7552899597176887863[0] = state[8];
}
void H_31(double *state, double *unused, double *out_8236333029255516641) {
   out_8236333029255516641[0] = 0;
   out_8236333029255516641[1] = 0;
   out_8236333029255516641[2] = 0;
   out_8236333029255516641[3] = 0;
   out_8236333029255516641[4] = 0;
   out_8236333029255516641[5] = 0;
   out_8236333029255516641[6] = 0;
   out_8236333029255516641[7] = 0;
   out_8236333029255516641[8] = 1;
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
void car_err_fun(double *nom_x, double *delta_x, double *out_7786296763773806035) {
  err_fun(nom_x, delta_x, out_7786296763773806035);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_3614500531438685392) {
  inv_err_fun(nom_x, true_x, out_3614500531438685392);
}
void car_H_mod_fun(double *state, double *out_6656784432587582870) {
  H_mod_fun(state, out_6656784432587582870);
}
void car_f_fun(double *state, double dt, double *out_4948532535905257549) {
  f_fun(state,  dt, out_4948532535905257549);
}
void car_F_fun(double *state, double dt, double *out_1080938802322655886) {
  F_fun(state,  dt, out_1080938802322655886);
}
void car_h_25(double *state, double *unused, double *out_92340832927999538) {
  h_25(state, unused, out_92340832927999538);
}
void car_H_25(double *state, double *unused, double *out_3868621608148108941) {
  H_25(state, unused, out_3868621608148108941);
}
void car_h_24(double *state, double *unused, double *out_3984703512741974635) {
  h_24(state, unused, out_3984703512741974635);
}
void car_H_24(double *state, double *unused, double *out_310696009345785805) {
  H_24(state, unused, out_310696009345785805);
}
void car_h_30(double *state, double *unused, double *out_64845835423129607) {
  h_30(state, unused, out_64845835423129607);
}
void car_H_30(double *state, double *unused, double *out_8396317938275717139) {
  H_30(state, unused, out_8396317938275717139);
}
void car_h_26(double *state, double *unused, double *out_2747706267846723776) {
  h_26(state, unused, out_2747706267846723776);
}
void car_H_26(double *state, double *unused, double *out_7610124927022165165) {
  H_26(state, unused, out_7610124927022165165);
}
void car_h_27(double *state, double *unused, double *out_5538245589851079592) {
  h_27(state, unused, out_5538245589851079592);
}
void car_H_27(double *state, double *unused, double *out_7875662823633409566) {
  H_27(state, unused, out_7875662823633409566);
}
void car_h_29(double *state, double *unused, double *out_2669251156231827258) {
  h_29(state, unused, out_2669251156231827258);
}
void car_H_29(double *state, double *unused, double *out_7886086593961324955) {
  H_29(state, unused, out_7886086593961324955);
}
void car_h_28(double *state, double *unused, double *out_3887955071417995582) {
  h_28(state, unused, out_3887955071417995582);
}
void car_H_28(double *state, double *unused, double *out_5922456322395998704) {
  H_28(state, unused, out_5922456322395998704);
}
void car_h_31(double *state, double *unused, double *out_7552899597176887863) {
  h_31(state, unused, out_7552899597176887863);
}
void car_H_31(double *state, double *unused, double *out_8236333029255516641) {
  H_31(state, unused, out_8236333029255516641);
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
