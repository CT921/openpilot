#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void live_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_9(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_12(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_35(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_32(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_33(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_H(double *in_vec, double *out_1873239957973742128);
void live_err_fun(double *nom_x, double *delta_x, double *out_1143048526857099487);
void live_inv_err_fun(double *nom_x, double *true_x, double *out_365922059778945904);
void live_H_mod_fun(double *state, double *out_22575471666559472);
void live_f_fun(double *state, double dt, double *out_6438726771511433741);
void live_F_fun(double *state, double dt, double *out_166837087592721869);
void live_h_4(double *state, double *unused, double *out_6307370634509422338);
void live_H_4(double *state, double *unused, double *out_8420521589910973786);
void live_h_9(double *state, double *unused, double *out_1043316619457482245);
void live_H_9(double *state, double *unused, double *out_1133302654646526316);
void live_h_10(double *state, double *unused, double *out_509014914961366170);
void live_H_10(double *state, double *unused, double *out_1438137172664483528);
void live_h_12(double *state, double *unused, double *out_5430920339180744549);
void live_H_12(double *state, double *unused, double *out_3401065181879011991);
void live_h_35(double *state, double *unused, double *out_7627669492572698179);
void live_H_35(double *state, double *unused, double *out_5053859532538366410);
void live_h_32(double *state, double *unused, double *out_8873566733444309187);
void live_H_32(double *state, double *unused, double *out_3113021195205357609);
void live_h_13(double *state, double *unused, double *out_7043497663261628148);
void live_H_13(double *state, double *unused, double *out_5183488544998316890);
void live_h_14(double *state, double *unused, double *out_1043316619457482245);
void live_H_14(double *state, double *unused, double *out_1133302654646526316);
void live_h_33(double *state, double *unused, double *out_8689872532184197143);
void live_H_33(double *state, double *unused, double *out_1903302527899508806);
void live_predict(double *in_x, double *in_P, double *in_Q, double dt);
}