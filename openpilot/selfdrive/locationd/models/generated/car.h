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
void car_err_fun(double *nom_x, double *delta_x, double *out_9202174879479527458);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_9115845645562949448);
void car_H_mod_fun(double *state, double *out_7325407086064868385);
void car_f_fun(double *state, double dt, double *out_335707214128627991);
void car_F_fun(double *state, double dt, double *out_168814883037314238);
void car_h_25(double *state, double *unused, double *out_3330396439182958483);
void car_H_25(double *state, double *unused, double *out_6326506144716814122);
void car_h_24(double *state, double *unused, double *out_7994722795336955070);
void car_H_24(double *state, double *unused, double *out_2892172742923542269);
void car_h_30(double *state, double *unused, double *out_3279436325072931896);
void car_H_30(double *state, double *unused, double *out_1798809814589205924);
void car_h_26(double *state, double *unused, double *out_675031004264234245);
void car_H_26(double *state, double *unused, double *out_2585002825842757898);
void car_h_27(double *state, double *unused, double *out_2727080554506480966);
void car_H_27(double *state, double *unused, double *out_375953497211218987);
void car_h_29(double *state, double *unused, double *out_2451886492221975077);
void car_H_29(double *state, double *unused, double *out_2309041158903598108);
void car_h_28(double *state, double *unused, double *out_3151204933052234122);
void car_H_28(double *state, double *unused, double *out_2773357858165932466);
void car_h_31(double *state, double *unused, double *out_7192079915611460135);
void car_H_31(double *state, double *unused, double *out_1958794723609406422);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}