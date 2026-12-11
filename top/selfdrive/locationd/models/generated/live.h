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
void live_H(double *in_vec, double *out_6658514299109872895);
void live_err_fun(double *nom_x, double *delta_x, double *out_1376295644347077552);
void live_inv_err_fun(double *nom_x, double *true_x, double *out_142046047632421134);
void live_H_mod_fun(double *state, double *out_103278390726058963);
void live_f_fun(double *state, double dt, double *out_2915697778816122226);
void live_F_fun(double *state, double dt, double *out_2154115578828338433);
void live_h_4(double *state, double *unused, double *out_3617820507765521372);
void live_H_4(double *state, double *unused, double *out_204137985935465445);
void live_h_9(double *state, double *unused, double *out_1928253560435937182);
void live_H_9(double *state, double *unused, double *out_445327632565056090);
void live_h_10(double *state, double *unused, double *out_1657867660496978713);
void live_H_10(double *state, double *unused, double *out_3930876991319188451);
void live_h_12(double *state, double *unused, double *out_6899638589026910000);
void live_H_12(double *state, double *unused, double *out_825237010983059112);
void live_h_35(double *state, double *unused, double *out_7269145649323292474);
void live_H_35(double *state, double *unused, double *out_3570800043308072821);
void live_h_32(double *state, double *unused, double *out_1572348341184224764);
void live_H_32(double *state, double *unused, double *out_7656535731404995921);
void live_h_13(double *state, double *unused, double *out_5826342642655563300);
void live_H_13(double *state, double *unused, double *out_7697633466788145391);
void live_h_14(double *state, double *unused, double *out_1928253560435937182);
void live_H_14(double *state, double *unused, double *out_445327632565056090);
void live_h_33(double *state, double *unused, double *out_8337449669611763788);
void live_H_33(double *state, double *unused, double *out_6721357047946930425);
void live_predict(double *in_x, double *in_P, double *in_Q, double dt);
}