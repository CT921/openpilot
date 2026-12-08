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
void live_H(double *in_vec, double *out_3893235592350945933);
void live_err_fun(double *nom_x, double *delta_x, double *out_573641787080895842);
void live_inv_err_fun(double *nom_x, double *true_x, double *out_9178343479328445806);
void live_H_mod_fun(double *state, double *out_8933406026333868907);
void live_f_fun(double *state, double dt, double *out_7111990367330937591);
void live_F_fun(double *state, double dt, double *out_5086277276692187991);
void live_h_4(double *state, double *unused, double *out_7607077239686630199);
void live_H_4(double *state, double *unused, double *out_8688344332871862540);
void live_h_9(double *state, double *unused, double *out_8472814625730589960);
void live_H_9(double *state, double *unused, double *out_8447154686242271895);
void live_h_10(double *state, double *unused, double *out_1672569209538979061);
void live_H_10(double *state, double *unused, double *out_6014370236415619837);
void live_h_12(double *state, double *unused, double *out_7969319352114408188);
void live_H_12(double *state, double *unused, double *out_3668887924839900745);
void live_h_35(double *state, double *unused, double *out_4563215011272818614);
void live_H_35(double *state, double *unused, double *out_5321682275499255164);
void live_h_32(double *state, double *unused, double *out_3635607494272826028);
void live_H_32(double *state, double *unused, double *out_5190517490558514695);
void live_h_13(double *state, double *unused, double *out_3830912284818422192);
void live_H_13(double *state, double *unused, double *out_8013306802191193216);
void live_h_14(double *state, double *unused, double *out_8472814625730589960);
void live_H_14(double *state, double *unused, double *out_8447154686242271895);
void live_h_33(double *state, double *unused, double *out_4120918302340233675);
void live_H_33(double *state, double *unused, double *out_2171125270860397560);
void live_predict(double *in_x, double *in_P, double *in_Q, double dt);
}