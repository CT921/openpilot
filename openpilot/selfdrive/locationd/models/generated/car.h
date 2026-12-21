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
void car_err_fun(double *nom_x, double *delta_x, double *out_7786296763773806035);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_3614500531438685392);
void car_H_mod_fun(double *state, double *out_6656784432587582870);
void car_f_fun(double *state, double dt, double *out_4948532535905257549);
void car_F_fun(double *state, double dt, double *out_1080938802322655886);
void car_h_25(double *state, double *unused, double *out_92340832927999538);
void car_H_25(double *state, double *unused, double *out_3868621608148108941);
void car_h_24(double *state, double *unused, double *out_3984703512741974635);
void car_H_24(double *state, double *unused, double *out_310696009345785805);
void car_h_30(double *state, double *unused, double *out_64845835423129607);
void car_H_30(double *state, double *unused, double *out_8396317938275717139);
void car_h_26(double *state, double *unused, double *out_2747706267846723776);
void car_H_26(double *state, double *unused, double *out_7610124927022165165);
void car_h_27(double *state, double *unused, double *out_5538245589851079592);
void car_H_27(double *state, double *unused, double *out_7875662823633409566);
void car_h_29(double *state, double *unused, double *out_2669251156231827258);
void car_H_29(double *state, double *unused, double *out_7886086593961324955);
void car_h_28(double *state, double *unused, double *out_3887955071417995582);
void car_H_28(double *state, double *unused, double *out_5922456322395998704);
void car_h_31(double *state, double *unused, double *out_7552899597176887863);
void car_H_31(double *state, double *unused, double *out_8236333029255516641);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}