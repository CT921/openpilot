#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_err_fun(double *nom_x, double *delta_x, double *out_3674310501719961031);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_7021378355921069946);
void car_H_mod_fun(double *state, double *out_613098447065791327);
void car_f_fun(double *state, double dt, double *out_6759231984202359150);
void car_F_fun(double *state, double dt, double *out_2539404703142360817);
void car_h_25(double *state, double *unused, double *out_4415920445868287688);
void car_H_25(double *state, double *unused, double *out_8640457400731523052);
void car_h_24(double *state, double *unused, double *out_2182002371479176917);
void car_H_24(double *state, double *unused, double *out_6467807801726023486);
void car_h_30(double *state, double *unused, double *out_1497812580802460685);
void car_H_30(double *state, double *unused, double *out_7287953714470779937);
void car_h_26(double *state, double *unused, double *out_5504950122990605094);
void car_H_26(double *state, double *unused, double *out_4898954081857466828);
void car_h_27(double *state, double *unused, double *out_9029150360180418283);
void car_H_27(double *state, double *unused, double *out_5064359643286836720);
void car_h_29(double *state, double *unused, double *out_2873703164339758154);
void car_H_29(double *state, double *unused, double *out_6777722370156387753);
void car_h_28(double *state, double *unused, double *out_4027477092519572638);
void car_H_28(double *state, double *unused, double *out_6586622686483633289);
void car_h_31(double *state, double *unused, double *out_6267558371020591487);
void car_H_31(double *state, double *unused, double *out_8671103362608483480);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}