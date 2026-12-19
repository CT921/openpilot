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
void car_err_fun(double *nom_x, double *delta_x, double *out_5135689961779147671);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_2436852785288983198);
void car_H_mod_fun(double *state, double *out_4649470613553253279);
void car_f_fun(double *state, double dt, double *out_6571861213170713378);
void car_F_fun(double *state, double dt, double *out_1087839430105950168);
void car_h_25(double *state, double *unused, double *out_3825332602077192759);
void car_H_25(double *state, double *unused, double *out_4604085234244061100);
void car_h_24(double *state, double *unused, double *out_8785894283675072253);
void car_H_24(double *state, double *unused, double *out_6829793018222929662);
void car_h_30(double *state, double *unused, double *out_4814544874641349125);
void car_H_30(double *state, double *unused, double *out_4474746287100821030);
void car_h_26(double *state, double *unused, double *out_8630525931407356846);
void car_H_26(double *state, double *unused, double *out_5260939298354373004);
void car_h_27(double *state, double *unused, double *out_1702504036705876765);
void car_H_27(double *state, double *unused, double *out_2299982975300396119);
void car_h_29(double *state, double *unused, double *out_5982288675717490862);
void car_H_29(double *state, double *unused, double *out_4984977631415213214);
void car_h_28(double *state, double *unused, double *out_4696537480707972381);
void car_H_28(double *state, double *unused, double *out_6948607902980539465);
void car_h_31(double *state, double *unused, double *out_7160852707383470532);
void car_H_31(double *state, double *unused, double *out_4634731196121021528);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}