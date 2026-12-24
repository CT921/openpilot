#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_208337839105345599);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_3127409169134821902);
void pose_H_mod_fun(double *state, double *out_6874923358277321106);
void pose_f_fun(double *state, double dt, double *out_8068955196321585335);
void pose_F_fun(double *state, double dt, double *out_3658489970732933497);
void pose_h_4(double *state, double *unused, double *out_2392770635704239492);
void pose_H_4(double *state, double *unused, double *out_9041655418725877832);
void pose_h_10(double *state, double *unused, double *out_4014692542722534827);
void pose_H_10(double *state, double *unused, double *out_5600969674971338090);
void pose_h_13(double *state, double *unused, double *out_8891684423809293951);
void pose_H_13(double *state, double *unused, double *out_1431024210409176903);
void pose_h_14(double *state, double *unused, double *out_7765404725941455232);
void pose_H_14(double *state, double *unused, double *out_5078414562386393303);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}