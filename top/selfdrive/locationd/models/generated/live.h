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
void live_H(double *in_vec, double *out_4439069237773594545);
void live_err_fun(double *nom_x, double *delta_x, double *out_363588587744085044);
void live_inv_err_fun(double *nom_x, double *true_x, double *out_4241015841330389175);
void live_H_mod_fun(double *state, double *out_7897305989720365780);
void live_f_fun(double *state, double dt, double *out_4331023997524085739);
void live_F_fun(double *state, double dt, double *out_3610872032987885987);
void live_h_4(double *state, double *unused, double *out_1894815594748053500);
void live_H_4(double *state, double *unused, double *out_1476533775828079670);
void live_h_9(double *state, double *unused, double *out_3931736322456531834);
void live_H_9(double *state, double *unused, double *out_8763752711092527140);
void live_h_10(double *state, double *unused, double *out_2363128959370421471);
void live_H_10(double *state, double *unused, double *out_9106806961951871817);
void live_h_12(double *state, double *unused, double *out_1044031354167892153);
void live_H_12(double *state, double *unused, double *out_6495990183860041465);
void live_h_35(double *state, double *unused, double *out_7665768292676462860);
void live_H_35(double *state, double *unused, double *out_9205190857524496442);
void live_h_32(double *state, double *unused, double *out_2552878964207186543);
void live_H_32(double *state, double *unused, double *out_3198356323489787444);
void live_h_13(double *state, double *unused, double *out_5085383311001684826);
void live_H_13(double *state, double *unused, double *out_2430469788024740743);
void live_h_14(double *state, double *unused, double *out_3931736322456531834);
void live_H_14(double *state, double *unused, double *out_8763752711092527140);
void live_h_33(double *state, double *unused, double *out_8290980337852778353);
void live_H_33(double *state, double *unused, double *out_6054633852885638838);
void live_predict(double *in_x, double *in_P, double *in_Q, double dt);
}