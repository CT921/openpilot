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
void car_err_fun(double *nom_x, double *delta_x, double *out_3831252843167369137);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_1015445409988996345);
void car_H_mod_fun(double *state, double *out_5950138881973986499);
void car_f_fun(double *state, double dt, double *out_8476747085127085623);
void car_F_fun(double *state, double dt, double *out_6529463077970221528);
void car_h_25(double *state, double *unused, double *out_2016267353552170984);
void car_H_25(double *state, double *unused, double *out_3303416965823327880);
void car_h_24(double *state, double *unused, double *out_6863735662018243406);
void car_H_24(double *state, double *unused, double *out_1130767366817828314);
void car_h_30(double *state, double *unused, double *out_931458636803313977);
void car_H_30(double *state, double *unused, double *out_5821749924330576507);
void car_h_26(double *state, double *unused, double *out_1874968489704976412);
void car_H_26(double *state, double *unused, double *out_438086353050728344);
void car_h_27(double *state, double *unused, double *out_5053053404996503669);
void car_H_27(double *state, double *unused, double *out_8045343995514519724);
void car_h_29(double *state, double *unused, double *out_5933131904464159622);
void car_H_29(double *state, double *unused, double *out_6331981268644968691);
void car_h_28(double *state, double *unused, double *out_7657458725805201320);
void car_H_28(double *state, double *unused, double *out_1249582251575438117);
void car_h_31(double *state, double *unused, double *out_8549204069403331447);
void car_H_31(double *state, double *unused, double *out_3334062927700288308);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_mass(double x);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}