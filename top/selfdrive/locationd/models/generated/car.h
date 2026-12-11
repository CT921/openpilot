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
void car_err_fun(double *nom_x, double *delta_x, double *out_646292968222973503);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_7750927415479618731);
void car_H_mod_fun(double *state, double *out_2948988962442711327);
void car_f_fun(double *state, double dt, double *out_3249071863535065436);
void car_F_fun(double *state, double dt, double *out_2337302242640436259);
void car_h_25(double *state, double *unused, double *out_1075280472096607109);
void car_H_25(double *state, double *unused, double *out_6304566885354603052);
void car_h_24(double *state, double *unused, double *out_187473380620341166);
void car_H_24(double *state, double *unused, double *out_4131917286349103486);
void car_h_30(double *state, double *unused, double *out_7936714258363732268);
void car_H_30(double *state, double *unused, double *out_8822899843861851679);
void car_h_26(double *state, double *unused, double *out_2935040990702886623);
void car_H_26(double *state, double *unused, double *out_8837651218594147963);
void car_h_27(double *state, double *unused, double *out_6718010343177563944);
void car_H_27(double *state, double *unused, double *out_7400250158663756720);
void car_h_29(double *state, double *unused, double *out_4626322347128569587);
void car_H_29(double *state, double *unused, double *out_9113612885533307753);
void car_h_28(double *state, double *unused, double *out_6727060462871142027);
void car_H_28(double *state, double *unused, double *out_4250732171106713289);
void car_h_31(double *state, double *unused, double *out_2145346400911783353);
void car_H_31(double *state, double *unused, double *out_1936855464247195352);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_mass(double x);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}