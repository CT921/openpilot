#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_7434278868910034378);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_981124230347084186);
void pose_H_mod_fun(double *state, double *out_4083258750297286936);
void pose_f_fun(double *state, double dt, double *out_137700203688707446);
void pose_F_fun(double *state, double dt, double *out_487623008401615929);
void pose_h_4(double *state, double *unused, double *out_8408944055836084439);
void pose_H_4(double *state, double *unused, double *out_7434962643721543874);
void pose_h_10(double *state, double *unused, double *out_3883496528120585261);
void pose_H_10(double *state, double *unused, double *out_7801899207737847330);
void pose_h_13(double *state, double *unused, double *out_3968422523914092763);
void pose_H_13(double *state, double *unused, double *out_4222688818389211073);
void pose_h_14(double *state, double *unused, double *out_2996296156272387435);
void pose_H_14(double *state, double *unused, double *out_3471721787382059345);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}