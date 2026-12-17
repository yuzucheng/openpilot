#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_4502976328667077919);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_3064066646943426955);
void pose_H_mod_fun(double *state, double *out_3545626466311974856);
void pose_f_fun(double *state, double dt, double *out_6393123213903283585);
void pose_F_fun(double *state, double dt, double *out_2836863042989631370);
void pose_h_4(double *state, double *unused, double *out_3889766896798480062);
void pose_H_4(double *state, double *unused, double *out_4624538126516300844);
void pose_h_10(double *state, double *unused, double *out_3283655504582718056);
void pose_H_10(double *state, double *unused, double *out_2146849238971108965);
void pose_h_13(double *state, double *unused, double *out_6844871285017542999);
void pose_H_13(double *state, double *unused, double *out_7836811951848633645);
void pose_h_14(double *state, double *unused, double *out_2888753462531431817);
void pose_H_14(double *state, double *unused, double *out_2856607688763439580);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}