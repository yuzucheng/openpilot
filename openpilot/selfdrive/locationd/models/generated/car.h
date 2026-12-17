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
void car_err_fun(double *nom_x, double *delta_x, double *out_7054862412918580206);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_8057285161189535720);
void car_H_mod_fun(double *state, double *out_7865161269150569565);
void car_f_fun(double *state, double dt, double *out_1833629097053171736);
void car_F_fun(double *state, double dt, double *out_2048560556669618534);
void car_h_25(double *state, double *unused, double *out_5948659793890672825);
void car_H_25(double *state, double *unused, double *out_5228604344135143371);
void car_h_24(double *state, double *unused, double *out_332024353159528343);
void car_H_24(double *state, double *unused, double *out_897680827217200890);
void car_h_30(double *state, double *unused, double *out_8860634751564856441);
void car_H_30(double *state, double *unused, double *out_6301449388082791490);
void car_h_26(double *state, double *unused, double *out_868272402276002849);
void car_H_26(double *state, double *unused, double *out_1487101025261087147);
void car_h_27(double *state, double *unused, double *out_7496411012158033146);
void car_H_27(double *state, double *unused, double *out_2924502085191478390);
void car_h_29(double *state, double *unused, double *out_3858961483904010796);
void car_H_29(double *state, double *unused, double *out_1211139358321927357);
void car_h_28(double *state, double *unused, double *out_1968363889544677705);
void car_H_28(double *state, double *unused, double *out_3174769629887253608);
void car_h_31(double *state, double *unused, double *out_5673465731606166936);
void car_H_31(double *state, double *unused, double *out_5259250306012103799);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_mass(double x);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}