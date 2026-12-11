#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_1239566335270839442);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_8113006931846219778);
void pose_H_mod_fun(double *state, double *out_5547168805643675288);
void pose_f_fun(double *state, double dt, double *out_4973403565179898135);
void pose_F_fun(double *state, double dt, double *out_3868893266351672318);
void pose_h_4(double *state, double *unused, double *out_3429300554144489401);
void pose_H_4(double *state, double *unused, double *out_4793007803588962681);
void pose_h_10(double *state, double *unused, double *out_7327774434241835764);
void pose_H_10(double *state, double *unused, double *out_7796909567096389202);
void pose_h_13(double *state, double *unused, double *out_6627638304735424459);
void pose_H_13(double *state, double *unused, double *out_2817623404727738248);
void pose_h_14(double *state, double *unused, double *out_6949151146086683758);
void pose_H_14(double *state, double *unused, double *out_7875796235884334977);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}