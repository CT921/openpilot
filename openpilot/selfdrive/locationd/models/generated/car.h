#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_err_fun(double *nom_x, double *delta_x, double *out_1005391402449698918);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_1586529221461223873);
void car_H_mod_fun(double *state, double *out_7890789590312147862);
void car_f_fun(double *state, double dt, double *out_4599738531933598476);
void car_F_fun(double *state, double dt, double *out_6927323957509317052);
void car_h_25(double *state, double *unused, double *out_6297337989016042403);
void car_H_25(double *state, double *unused, double *out_8228274975197259942);
void car_h_24(double *state, double *unused, double *out_4639771515276097159);
void car_H_24(double *state, double *unused, double *out_7174151888507943482);
void car_h_30(double *state, double *unused, double *out_6022143926731536514);
void car_H_30(double *state, double *unused, double *out_8357613922340500012);
void car_h_26(double *state, double *unused, double *out_6781870275897058267);
void car_H_26(double *state, double *unused, double *out_6476965779638235450);
void car_h_27(double *state, double *unused, double *out_1439596343082175836);
void car_H_27(double *state, double *unused, double *out_7914366839568626693);
void car_h_29(double *state, double *unused, double *out_1020470659070690869);
void car_H_29(double *state, double *unused, double *out_7847382578026107828);
void car_h_28(double *state, double *unused, double *out_4806854714377997632);
void car_H_28(double *state, double *unused, double *out_5883752306460781577);
void car_h_31(double *state, double *unused, double *out_2199322692247697589);
void car_H_31(double *state, double *unused, double *out_8197629013320299514);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}