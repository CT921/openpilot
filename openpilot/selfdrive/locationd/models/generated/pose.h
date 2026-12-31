#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_6071321987732320996);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_3574039435637465444);
void pose_H_mod_fun(double *state, double *out_2395713174626246819);
void pose_f_fun(double *state, double dt, double *out_60450475331934071);
void pose_F_fun(double *state, double dt, double *out_8817908405860859803);
void pose_h_4(double *state, double *unused, double *out_7741262374049119577);
void pose_H_4(double *state, double *unused, double *out_6167520384470154391);
void pose_h_10(double *state, double *unused, double *out_197821836116623374);
void pose_H_10(double *state, double *unused, double *out_8395993049038885456);
void pose_h_13(double *state, double *unused, double *out_7458627514220729461);
void pose_H_13(double *state, double *unused, double *out_9066949863907064424);
void pose_h_14(double *state, double *unused, double *out_7724644764071291812);
void pose_H_14(double *state, double *unused, double *out_8315982832899912696);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}