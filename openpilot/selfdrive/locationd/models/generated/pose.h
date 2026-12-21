#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_6216579768049864346);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_506043282232847845);
void pose_H_mod_fun(double *state, double *out_2371489893460994159);
void pose_f_fun(double *state, double dt, double *out_3494384145570923866);
void pose_F_fun(double *state, double dt, double *out_580740186251044824);
void pose_h_4(double *state, double *unused, double *out_2355787054325155235);
void pose_H_4(double *state, double *unused, double *out_6986116930390310523);
void pose_h_10(double *state, double *unused, double *out_526910174764491549);
void pose_H_10(double *state, double *unused, double *out_4286585322064617361);
void pose_h_13(double *state, double *unused, double *out_1728514749643087051);
void pose_H_13(double *state, double *unused, double *out_8248353317986908292);
void pose_h_14(double *state, double *unused, double *out_776520797797232295);
void pose_H_14(double *state, double *unused, double *out_7497386286979756564);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}