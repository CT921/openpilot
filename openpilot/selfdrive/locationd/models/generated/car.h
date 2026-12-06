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
void car_err_fun(double *nom_x, double *delta_x, double *out_4392443333955160461);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_8017066410205389743);
void car_H_mod_fun(double *state, double *out_5848691271344734660);
void car_f_fun(double *state, double dt, double *out_4735148183825441915);
void car_F_fun(double *state, double dt, double *out_2327125772829653454);
void car_h_25(double *state, double *unused, double *out_146582583794604786);
void car_H_25(double *state, double *unused, double *out_3404864576452579719);
void car_h_24(double *state, double *unused, double *out_2831356308140681591);
void car_H_24(double *state, double *unused, double *out_1232214977447080153);
void car_h_30(double *state, double *unused, double *out_4641134311728229699);
void car_H_30(double *state, double *unused, double *out_1122831753675028479);
void car_h_26(double *state, double *unused, double *out_7406568244567472771);
void car_H_26(double *state, double *unused, double *out_336638742421476505);
void car_h_27(double *state, double *unused, double *out_3422430396542061375);
void car_H_27(double *state, double *unused, double *out_1100762317508914738);
void car_h_29(double *state, double *unused, double *out_3697624458826567264);
void car_H_29(double *state, double *unused, double *out_612600409360636295);
void car_h_28(double *state, double *unused, double *out_8424103664202907020);
void car_H_28(double *state, double *unused, double *out_1351029862204689956);
void car_h_31(double *state, double *unused, double *out_128611478489901103);
void car_H_31(double *state, double *unused, double *out_962846844654827981);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}