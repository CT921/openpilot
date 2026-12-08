#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_2772731275631960419);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_3125246308134627117);
void pose_H_mod_fun(double *state, double *out_1911661031840151108);
void pose_f_fun(double *state, double dt, double *out_4746696893564043950);
void pose_F_fun(double *state, double dt, double *out_5611315881967162475);
void pose_h_4(double *state, double *unused, double *out_5873238609645382508);
void pose_H_4(double *state, double *unused, double *out_4441826328546503786);
void pose_h_10(double *state, double *unused, double *out_4130458976368000046);
void pose_H_10(double *state, double *unused, double *out_1584893653228282885);
void pose_h_13(double *state, double *unused, double *out_1815094305616262339);
void pose_H_13(double *state, double *unused, double *out_6394286536846346901);
void pose_h_14(double *state, double *unused, double *out_3387770397944494664);
void pose_H_14(double *state, double *unused, double *out_8405067184885988315);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}