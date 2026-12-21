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
void live_H(double *in_vec, double *out_776376898580052076);
void live_err_fun(double *nom_x, double *delta_x, double *out_6020760048310615306);
void live_inv_err_fun(double *nom_x, double *true_x, double *out_1715263062384356547);
void live_H_mod_fun(double *state, double *out_4827366088380091062);
void live_f_fun(double *state, double dt, double *out_7723417775285555502);
void live_F_fun(double *state, double dt, double *out_2637914903011781860);
void live_h_4(double *state, double *unused, double *out_8118602836363069347);
void live_H_4(double *state, double *unused, double *out_959972705073608737);
void live_h_9(double *state, double *unused, double *out_5499546521095543464);
void live_H_9(double *state, double *unused, double *out_1201162351703199382);
void live_h_10(double *state, double *unused, double *out_892560435838318518);
void live_H_10(double *state, double *unused, double *out_5610930687070286478);
void live_h_12(double *state, double *unused, double *out_5314407163826233480);
void live_H_12(double *state, double *unused, double *out_1581071730121202404);
void live_h_35(double *state, double *unused, double *out_2238897432795604114);
void live_H_35(double *state, double *unused, double *out_4326634762446216113);
void live_h_32(double *state, double *unused, double *out_7310276896758892220);
void live_H_32(double *state, double *unused, double *out_5744945211094713477);
void live_h_13(double *state, double *unused, double *out_3716580148623498998);
void live_H_13(double *state, double *unused, double *out_2619296575539650410);
void live_h_14(double *state, double *unused, double *out_5499546521095543464);
void live_H_14(double *state, double *unused, double *out_1201162351703199382);
void live_h_33(double *state, double *unused, double *out_6334068704563449600);
void live_H_33(double *state, double *unused, double *out_7477191767085073717);
void live_predict(double *in_x, double *in_P, double *in_Q, double dt);
}