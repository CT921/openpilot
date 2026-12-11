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
void car_err_fun(double *nom_x, double *delta_x, double *out_1855421206183174502);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_1462108912378761696);
void car_H_mod_fun(double *state, double *out_6431111168558642448);
void car_f_fun(double *state, double dt, double *out_2387109641169302184);
void car_F_fun(double *state, double dt, double *out_8489507390206310116);
void car_h_25(double *state, double *unused, double *out_4785436498384625837);
void car_H_25(double *state, double *unused, double *out_2762077057353594789);
void car_h_24(double *state, double *unused, double *out_5220917058443058898);
void car_H_24(double *state, double *unused, double *out_4934726656359094355);
void car_h_30(double *state, double *unused, double *out_6890472348974574843);
void car_H_30(double *state, double *unused, double *out_4154613284138021966);
void car_h_26(double *state, double *unused, double *out_1888799081313729198);
void car_H_26(double *state, double *unused, double *out_542448912407205812);
void car_h_27(double *state, double *unused, double *out_8095206391264415914);
void car_H_27(double *state, double *unused, double *out_1979849972337597055);
void car_h_29(double *state, double *unused, double *out_544671085454125970);
void car_H_29(double *state, double *unused, double *out_266487245468046022);
void car_h_28(double *state, double *unused, double *out_5125630466609810755);
void car_H_28(double *state, double *unused, double *out_4815911771601484552);
void car_h_31(double *state, double *unused, double *out_3854440978333916047);
void car_H_31(double *state, double *unused, double *out_4314598193158222464);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_mass(double x);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}