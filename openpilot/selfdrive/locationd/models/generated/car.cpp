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
void err_fun(double *nom_x, double *delta_x, double *out_1005391402449698918) {
   out_1005391402449698918[0] = delta_x[0] + nom_x[0];
   out_1005391402449698918[1] = delta_x[1] + nom_x[1];
   out_1005391402449698918[2] = delta_x[2] + nom_x[2];
   out_1005391402449698918[3] = delta_x[3] + nom_x[3];
   out_1005391402449698918[4] = delta_x[4] + nom_x[4];
   out_1005391402449698918[5] = delta_x[5] + nom_x[5];
   out_1005391402449698918[6] = delta_x[6] + nom_x[6];
   out_1005391402449698918[7] = delta_x[7] + nom_x[7];
   out_1005391402449698918[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_1586529221461223873) {
   out_1586529221461223873[0] = -nom_x[0] + true_x[0];
   out_1586529221461223873[1] = -nom_x[1] + true_x[1];
   out_1586529221461223873[2] = -nom_x[2] + true_x[2];
   out_1586529221461223873[3] = -nom_x[3] + true_x[3];
   out_1586529221461223873[4] = -nom_x[4] + true_x[4];
   out_1586529221461223873[5] = -nom_x[5] + true_x[5];
   out_1586529221461223873[6] = -nom_x[6] + true_x[6];
   out_1586529221461223873[7] = -nom_x[7] + true_x[7];
   out_1586529221461223873[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_7890789590312147862) {
   out_7890789590312147862[0] = 1.0;
   out_7890789590312147862[1] = 0.0;
   out_7890789590312147862[2] = 0.0;
   out_7890789590312147862[3] = 0.0;
   out_7890789590312147862[4] = 0.0;
   out_7890789590312147862[5] = 0.0;
   out_7890789590312147862[6] = 0.0;
   out_7890789590312147862[7] = 0.0;
   out_7890789590312147862[8] = 0.0;
   out_7890789590312147862[9] = 0.0;
   out_7890789590312147862[10] = 1.0;
   out_7890789590312147862[11] = 0.0;
   out_7890789590312147862[12] = 0.0;
   out_7890789590312147862[13] = 0.0;
   out_7890789590312147862[14] = 0.0;
   out_7890789590312147862[15] = 0.0;
   out_7890789590312147862[16] = 0.0;
   out_7890789590312147862[17] = 0.0;
   out_7890789590312147862[18] = 0.0;
   out_7890789590312147862[19] = 0.0;
   out_7890789590312147862[20] = 1.0;
   out_7890789590312147862[21] = 0.0;
   out_7890789590312147862[22] = 0.0;
   out_7890789590312147862[23] = 0.0;
   out_7890789590312147862[24] = 0.0;
   out_7890789590312147862[25] = 0.0;
   out_7890789590312147862[26] = 0.0;
   out_7890789590312147862[27] = 0.0;
   out_7890789590312147862[28] = 0.0;
   out_7890789590312147862[29] = 0.0;
   out_7890789590312147862[30] = 1.0;
   out_7890789590312147862[31] = 0.0;
   out_7890789590312147862[32] = 0.0;
   out_7890789590312147862[33] = 0.0;
   out_7890789590312147862[34] = 0.0;
   out_7890789590312147862[35] = 0.0;
   out_7890789590312147862[36] = 0.0;
   out_7890789590312147862[37] = 0.0;
   out_7890789590312147862[38] = 0.0;
   out_7890789590312147862[39] = 0.0;
   out_7890789590312147862[40] = 1.0;
   out_7890789590312147862[41] = 0.0;
   out_7890789590312147862[42] = 0.0;
   out_7890789590312147862[43] = 0.0;
   out_7890789590312147862[44] = 0.0;
   out_7890789590312147862[45] = 0.0;
   out_7890789590312147862[46] = 0.0;
   out_7890789590312147862[47] = 0.0;
   out_7890789590312147862[48] = 0.0;
   out_7890789590312147862[49] = 0.0;
   out_7890789590312147862[50] = 1.0;
   out_7890789590312147862[51] = 0.0;
   out_7890789590312147862[52] = 0.0;
   out_7890789590312147862[53] = 0.0;
   out_7890789590312147862[54] = 0.0;
   out_7890789590312147862[55] = 0.0;
   out_7890789590312147862[56] = 0.0;
   out_7890789590312147862[57] = 0.0;
   out_7890789590312147862[58] = 0.0;
   out_7890789590312147862[59] = 0.0;
   out_7890789590312147862[60] = 1.0;
   out_7890789590312147862[61] = 0.0;
   out_7890789590312147862[62] = 0.0;
   out_7890789590312147862[63] = 0.0;
   out_7890789590312147862[64] = 0.0;
   out_7890789590312147862[65] = 0.0;
   out_7890789590312147862[66] = 0.0;
   out_7890789590312147862[67] = 0.0;
   out_7890789590312147862[68] = 0.0;
   out_7890789590312147862[69] = 0.0;
   out_7890789590312147862[70] = 1.0;
   out_7890789590312147862[71] = 0.0;
   out_7890789590312147862[72] = 0.0;
   out_7890789590312147862[73] = 0.0;
   out_7890789590312147862[74] = 0.0;
   out_7890789590312147862[75] = 0.0;
   out_7890789590312147862[76] = 0.0;
   out_7890789590312147862[77] = 0.0;
   out_7890789590312147862[78] = 0.0;
   out_7890789590312147862[79] = 0.0;
   out_7890789590312147862[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_4599738531933598476) {
   out_4599738531933598476[0] = state[0];
   out_4599738531933598476[1] = state[1];
   out_4599738531933598476[2] = state[2];
   out_4599738531933598476[3] = state[3];
   out_4599738531933598476[4] = state[4];
   out_4599738531933598476[5] = dt*(stiffness_front*(-state[2] - state[3] + state[7])*state[0]/state[1] + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/state[4] + ((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4])*state[6] - 9.8100000000000005*state[8]) + state[5];
   out_4599738531933598476[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_4599738531933598476[7] = state[7];
   out_4599738531933598476[8] = state[8];
}
void F_fun(double *state, double dt, double *out_6927323957509317052) {
   out_6927323957509317052[0] = 1;
   out_6927323957509317052[1] = 0;
   out_6927323957509317052[2] = 0;
   out_6927323957509317052[3] = 0;
   out_6927323957509317052[4] = 0;
   out_6927323957509317052[5] = 0;
   out_6927323957509317052[6] = 0;
   out_6927323957509317052[7] = 0;
   out_6927323957509317052[8] = 0;
   out_6927323957509317052[9] = 0;
   out_6927323957509317052[10] = 1;
   out_6927323957509317052[11] = 0;
   out_6927323957509317052[12] = 0;
   out_6927323957509317052[13] = 0;
   out_6927323957509317052[14] = 0;
   out_6927323957509317052[15] = 0;
   out_6927323957509317052[16] = 0;
   out_6927323957509317052[17] = 0;
   out_6927323957509317052[18] = 0;
   out_6927323957509317052[19] = 0;
   out_6927323957509317052[20] = 1;
   out_6927323957509317052[21] = 0;
   out_6927323957509317052[22] = 0;
   out_6927323957509317052[23] = 0;
   out_6927323957509317052[24] = 0;
   out_6927323957509317052[25] = 0;
   out_6927323957509317052[26] = 0;
   out_6927323957509317052[27] = 0;
   out_6927323957509317052[28] = 0;
   out_6927323957509317052[29] = 0;
   out_6927323957509317052[30] = 1;
   out_6927323957509317052[31] = 0;
   out_6927323957509317052[32] = 0;
   out_6927323957509317052[33] = 0;
   out_6927323957509317052[34] = 0;
   out_6927323957509317052[35] = 0;
   out_6927323957509317052[36] = 0;
   out_6927323957509317052[37] = 0;
   out_6927323957509317052[38] = 0;
   out_6927323957509317052[39] = 0;
   out_6927323957509317052[40] = 1;
   out_6927323957509317052[41] = 0;
   out_6927323957509317052[42] = 0;
   out_6927323957509317052[43] = 0;
   out_6927323957509317052[44] = 0;
   out_6927323957509317052[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/state[1] + (-stiffness_front - stiffness_rear)*state[5]/state[4] + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/state[4]);
   out_6927323957509317052[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/pow(state[1], 2);
   out_6927323957509317052[47] = -dt*stiffness_front*state[0]/state[1];
   out_6927323957509317052[48] = -dt*stiffness_front*state[0]/state[1];
   out_6927323957509317052[49] = dt*(-(-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/pow(state[4], 2) + (-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/pow(state[4], 2) - 1)*state[6]);
   out_6927323957509317052[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/state[4] + 1;
   out_6927323957509317052[51] = dt*((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4]);
   out_6927323957509317052[52] = dt*stiffness_front*state[0]/state[1];
   out_6927323957509317052[53] = -9.8100000000000005*dt;
   out_6927323957509317052[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_6927323957509317052[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_6927323957509317052[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_6927323957509317052[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_6927323957509317052[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_6927323957509317052[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_6927323957509317052[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_6927323957509317052[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_6927323957509317052[62] = 0;
   out_6927323957509317052[63] = 0;
   out_6927323957509317052[64] = 0;
   out_6927323957509317052[65] = 0;
   out_6927323957509317052[66] = 0;
   out_6927323957509317052[67] = 0;
   out_6927323957509317052[68] = 0;
   out_6927323957509317052[69] = 0;
   out_6927323957509317052[70] = 1;
   out_6927323957509317052[71] = 0;
   out_6927323957509317052[72] = 0;
   out_6927323957509317052[73] = 0;
   out_6927323957509317052[74] = 0;
   out_6927323957509317052[75] = 0;
   out_6927323957509317052[76] = 0;
   out_6927323957509317052[77] = 0;
   out_6927323957509317052[78] = 0;
   out_6927323957509317052[79] = 0;
   out_6927323957509317052[80] = 1;
}
void h_25(double *state, double *unused, double *out_6297337989016042403) {
   out_6297337989016042403[0] = state[6];
}
void H_25(double *state, double *unused, double *out_8228274975197259942) {
   out_8228274975197259942[0] = 0;
   out_8228274975197259942[1] = 0;
   out_8228274975197259942[2] = 0;
   out_8228274975197259942[3] = 0;
   out_8228274975197259942[4] = 0;
   out_8228274975197259942[5] = 0;
   out_8228274975197259942[6] = 1;
   out_8228274975197259942[7] = 0;
   out_8228274975197259942[8] = 0;
}
void h_24(double *state, double *unused, double *out_4639771515276097159) {
   out_4639771515276097159[0] = state[4];
   out_4639771515276097159[1] = state[5];
}
void H_24(double *state, double *unused, double *out_7174151888507943482) {
   out_7174151888507943482[0] = 0;
   out_7174151888507943482[1] = 0;
   out_7174151888507943482[2] = 0;
   out_7174151888507943482[3] = 0;
   out_7174151888507943482[4] = 1;
   out_7174151888507943482[5] = 0;
   out_7174151888507943482[6] = 0;
   out_7174151888507943482[7] = 0;
   out_7174151888507943482[8] = 0;
   out_7174151888507943482[9] = 0;
   out_7174151888507943482[10] = 0;
   out_7174151888507943482[11] = 0;
   out_7174151888507943482[12] = 0;
   out_7174151888507943482[13] = 0;
   out_7174151888507943482[14] = 1;
   out_7174151888507943482[15] = 0;
   out_7174151888507943482[16] = 0;
   out_7174151888507943482[17] = 0;
}
void h_30(double *state, double *unused, double *out_6022143926731536514) {
   out_6022143926731536514[0] = state[4];
}
void H_30(double *state, double *unused, double *out_8357613922340500012) {
   out_8357613922340500012[0] = 0;
   out_8357613922340500012[1] = 0;
   out_8357613922340500012[2] = 0;
   out_8357613922340500012[3] = 0;
   out_8357613922340500012[4] = 1;
   out_8357613922340500012[5] = 0;
   out_8357613922340500012[6] = 0;
   out_8357613922340500012[7] = 0;
   out_8357613922340500012[8] = 0;
}
void h_26(double *state, double *unused, double *out_6781870275897058267) {
   out_6781870275897058267[0] = state[7];
}
void H_26(double *state, double *unused, double *out_6476965779638235450) {
   out_6476965779638235450[0] = 0;
   out_6476965779638235450[1] = 0;
   out_6476965779638235450[2] = 0;
   out_6476965779638235450[3] = 0;
   out_6476965779638235450[4] = 0;
   out_6476965779638235450[5] = 0;
   out_6476965779638235450[6] = 0;
   out_6476965779638235450[7] = 1;
   out_6476965779638235450[8] = 0;
}
void h_27(double *state, double *unused, double *out_1439596343082175836) {
   out_1439596343082175836[0] = state[3];
}
void H_27(double *state, double *unused, double *out_7914366839568626693) {
   out_7914366839568626693[0] = 0;
   out_7914366839568626693[1] = 0;
   out_7914366839568626693[2] = 0;
   out_7914366839568626693[3] = 1;
   out_7914366839568626693[4] = 0;
   out_7914366839568626693[5] = 0;
   out_7914366839568626693[6] = 0;
   out_7914366839568626693[7] = 0;
   out_7914366839568626693[8] = 0;
}
void h_29(double *state, double *unused, double *out_1020470659070690869) {
   out_1020470659070690869[0] = state[1];
}
void H_29(double *state, double *unused, double *out_7847382578026107828) {
   out_7847382578026107828[0] = 0;
   out_7847382578026107828[1] = 1;
   out_7847382578026107828[2] = 0;
   out_7847382578026107828[3] = 0;
   out_7847382578026107828[4] = 0;
   out_7847382578026107828[5] = 0;
   out_7847382578026107828[6] = 0;
   out_7847382578026107828[7] = 0;
   out_7847382578026107828[8] = 0;
}
void h_28(double *state, double *unused, double *out_4806854714377997632) {
   out_4806854714377997632[0] = state[0];
}
void H_28(double *state, double *unused, double *out_5883752306460781577) {
   out_5883752306460781577[0] = 1;
   out_5883752306460781577[1] = 0;
   out_5883752306460781577[2] = 0;
   out_5883752306460781577[3] = 0;
   out_5883752306460781577[4] = 0;
   out_5883752306460781577[5] = 0;
   out_5883752306460781577[6] = 0;
   out_5883752306460781577[7] = 0;
   out_5883752306460781577[8] = 0;
}
void h_31(double *state, double *unused, double *out_2199322692247697589) {
   out_2199322692247697589[0] = state[8];
}
void H_31(double *state, double *unused, double *out_8197629013320299514) {
   out_8197629013320299514[0] = 0;
   out_8197629013320299514[1] = 0;
   out_8197629013320299514[2] = 0;
   out_8197629013320299514[3] = 0;
   out_8197629013320299514[4] = 0;
   out_8197629013320299514[5] = 0;
   out_8197629013320299514[6] = 0;
   out_8197629013320299514[7] = 0;
   out_8197629013320299514[8] = 1;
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
void car_err_fun(double *nom_x, double *delta_x, double *out_1005391402449698918) {
  err_fun(nom_x, delta_x, out_1005391402449698918);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_1586529221461223873) {
  inv_err_fun(nom_x, true_x, out_1586529221461223873);
}
void car_H_mod_fun(double *state, double *out_7890789590312147862) {
  H_mod_fun(state, out_7890789590312147862);
}
void car_f_fun(double *state, double dt, double *out_4599738531933598476) {
  f_fun(state,  dt, out_4599738531933598476);
}
void car_F_fun(double *state, double dt, double *out_6927323957509317052) {
  F_fun(state,  dt, out_6927323957509317052);
}
void car_h_25(double *state, double *unused, double *out_6297337989016042403) {
  h_25(state, unused, out_6297337989016042403);
}
void car_H_25(double *state, double *unused, double *out_8228274975197259942) {
  H_25(state, unused, out_8228274975197259942);
}
void car_h_24(double *state, double *unused, double *out_4639771515276097159) {
  h_24(state, unused, out_4639771515276097159);
}
void car_H_24(double *state, double *unused, double *out_7174151888507943482) {
  H_24(state, unused, out_7174151888507943482);
}
void car_h_30(double *state, double *unused, double *out_6022143926731536514) {
  h_30(state, unused, out_6022143926731536514);
}
void car_H_30(double *state, double *unused, double *out_8357613922340500012) {
  H_30(state, unused, out_8357613922340500012);
}
void car_h_26(double *state, double *unused, double *out_6781870275897058267) {
  h_26(state, unused, out_6781870275897058267);
}
void car_H_26(double *state, double *unused, double *out_6476965779638235450) {
  H_26(state, unused, out_6476965779638235450);
}
void car_h_27(double *state, double *unused, double *out_1439596343082175836) {
  h_27(state, unused, out_1439596343082175836);
}
void car_H_27(double *state, double *unused, double *out_7914366839568626693) {
  H_27(state, unused, out_7914366839568626693);
}
void car_h_29(double *state, double *unused, double *out_1020470659070690869) {
  h_29(state, unused, out_1020470659070690869);
}
void car_H_29(double *state, double *unused, double *out_7847382578026107828) {
  H_29(state, unused, out_7847382578026107828);
}
void car_h_28(double *state, double *unused, double *out_4806854714377997632) {
  h_28(state, unused, out_4806854714377997632);
}
void car_H_28(double *state, double *unused, double *out_5883752306460781577) {
  H_28(state, unused, out_5883752306460781577);
}
void car_h_31(double *state, double *unused, double *out_2199322692247697589) {
  h_31(state, unused, out_2199322692247697589);
}
void car_H_31(double *state, double *unused, double *out_8197629013320299514) {
  H_31(state, unused, out_8197629013320299514);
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
