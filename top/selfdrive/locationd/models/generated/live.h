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
void live_H(double *in_vec, double *out_6632594279292994696);
void live_err_fun(double *nom_x, double *delta_x, double *out_3918932396565216931);
void live_inv_err_fun(double *nom_x, double *true_x, double *out_8915414215759159072);
void live_H_mod_fun(double *state, double *out_1734539705981490893);
void live_f_fun(double *state, double dt, double *out_506767045633499845);
void live_F_fun(double *state, double dt, double *out_8186844474396977155);
void live_h_4(double *state, double *unused, double *out_5605886086099621900);
void live_H_4(double *state, double *unused, double *out_154416323038927641);
void live_h_9(double *state, double *unused, double *out_4958286539219373756);
void live_H_9(double *state, double *unused, double *out_395605969668518286);
void live_h_10(double *state, double *unused, double *out_7251749997906264351);
void live_H_10(double *state, double *unused, double *out_7803939842088835514);
void live_h_12(double *state, double *unused, double *out_3709002752081573069);
void live_H_12(double *state, double *unused, double *out_5173872731070889436);
void live_h_35(double *state, double *unused, double *out_3562279224245049311);
void live_H_35(double *state, double *unused, double *out_7919435763395903145);
void live_h_32(double *state, double *unused, double *out_6669261389945577262);
void live_H_32(double *state, double *unused, double *out_7822283797411898534);
void live_h_13(double *state, double *unused, double *out_9044455916400774401);
void live_H_13(double *state, double *unused, double *out_7084047503605419514);
void live_h_14(double *state, double *unused, double *out_4958286539219373756);
void live_H_14(double *state, double *unused, double *out_395605969668518286);
void live_h_33(double *state, double *unused, double *out_1584811619702102885);
void live_H_33(double *state, double *unused, double *out_6671635385050392621);
void live_predict(double *in_x, double *in_P, double *in_Q, double dt);
}