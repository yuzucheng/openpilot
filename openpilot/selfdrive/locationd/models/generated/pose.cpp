#include "pose.h"

namespace {
#define DIM 18
#define EDIM 18
#define MEDIM 18
typedef void (*Hfun)(double *, double *, double *);
const static double MAHA_THRESH_4 = 7.814727903251177;
const static double MAHA_THRESH_10 = 7.814727903251177;
const static double MAHA_THRESH_13 = 7.814727903251177;
const static double MAHA_THRESH_14 = 7.814727903251177;

/******************************************************************************
 *                      Code generated with SymPy 1.14.0                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_4502976328667077919) {
   out_4502976328667077919[0] = delta_x[0] + nom_x[0];
   out_4502976328667077919[1] = delta_x[1] + nom_x[1];
   out_4502976328667077919[2] = delta_x[2] + nom_x[2];
   out_4502976328667077919[3] = delta_x[3] + nom_x[3];
   out_4502976328667077919[4] = delta_x[4] + nom_x[4];
   out_4502976328667077919[5] = delta_x[5] + nom_x[5];
   out_4502976328667077919[6] = delta_x[6] + nom_x[6];
   out_4502976328667077919[7] = delta_x[7] + nom_x[7];
   out_4502976328667077919[8] = delta_x[8] + nom_x[8];
   out_4502976328667077919[9] = delta_x[9] + nom_x[9];
   out_4502976328667077919[10] = delta_x[10] + nom_x[10];
   out_4502976328667077919[11] = delta_x[11] + nom_x[11];
   out_4502976328667077919[12] = delta_x[12] + nom_x[12];
   out_4502976328667077919[13] = delta_x[13] + nom_x[13];
   out_4502976328667077919[14] = delta_x[14] + nom_x[14];
   out_4502976328667077919[15] = delta_x[15] + nom_x[15];
   out_4502976328667077919[16] = delta_x[16] + nom_x[16];
   out_4502976328667077919[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_3064066646943426955) {
   out_3064066646943426955[0] = -nom_x[0] + true_x[0];
   out_3064066646943426955[1] = -nom_x[1] + true_x[1];
   out_3064066646943426955[2] = -nom_x[2] + true_x[2];
   out_3064066646943426955[3] = -nom_x[3] + true_x[3];
   out_3064066646943426955[4] = -nom_x[4] + true_x[4];
   out_3064066646943426955[5] = -nom_x[5] + true_x[5];
   out_3064066646943426955[6] = -nom_x[6] + true_x[6];
   out_3064066646943426955[7] = -nom_x[7] + true_x[7];
   out_3064066646943426955[8] = -nom_x[8] + true_x[8];
   out_3064066646943426955[9] = -nom_x[9] + true_x[9];
   out_3064066646943426955[10] = -nom_x[10] + true_x[10];
   out_3064066646943426955[11] = -nom_x[11] + true_x[11];
   out_3064066646943426955[12] = -nom_x[12] + true_x[12];
   out_3064066646943426955[13] = -nom_x[13] + true_x[13];
   out_3064066646943426955[14] = -nom_x[14] + true_x[14];
   out_3064066646943426955[15] = -nom_x[15] + true_x[15];
   out_3064066646943426955[16] = -nom_x[16] + true_x[16];
   out_3064066646943426955[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_3545626466311974856) {
   out_3545626466311974856[0] = 1.0;
   out_3545626466311974856[1] = 0.0;
   out_3545626466311974856[2] = 0.0;
   out_3545626466311974856[3] = 0.0;
   out_3545626466311974856[4] = 0.0;
   out_3545626466311974856[5] = 0.0;
   out_3545626466311974856[6] = 0.0;
   out_3545626466311974856[7] = 0.0;
   out_3545626466311974856[8] = 0.0;
   out_3545626466311974856[9] = 0.0;
   out_3545626466311974856[10] = 0.0;
   out_3545626466311974856[11] = 0.0;
   out_3545626466311974856[12] = 0.0;
   out_3545626466311974856[13] = 0.0;
   out_3545626466311974856[14] = 0.0;
   out_3545626466311974856[15] = 0.0;
   out_3545626466311974856[16] = 0.0;
   out_3545626466311974856[17] = 0.0;
   out_3545626466311974856[18] = 0.0;
   out_3545626466311974856[19] = 1.0;
   out_3545626466311974856[20] = 0.0;
   out_3545626466311974856[21] = 0.0;
   out_3545626466311974856[22] = 0.0;
   out_3545626466311974856[23] = 0.0;
   out_3545626466311974856[24] = 0.0;
   out_3545626466311974856[25] = 0.0;
   out_3545626466311974856[26] = 0.0;
   out_3545626466311974856[27] = 0.0;
   out_3545626466311974856[28] = 0.0;
   out_3545626466311974856[29] = 0.0;
   out_3545626466311974856[30] = 0.0;
   out_3545626466311974856[31] = 0.0;
   out_3545626466311974856[32] = 0.0;
   out_3545626466311974856[33] = 0.0;
   out_3545626466311974856[34] = 0.0;
   out_3545626466311974856[35] = 0.0;
   out_3545626466311974856[36] = 0.0;
   out_3545626466311974856[37] = 0.0;
   out_3545626466311974856[38] = 1.0;
   out_3545626466311974856[39] = 0.0;
   out_3545626466311974856[40] = 0.0;
   out_3545626466311974856[41] = 0.0;
   out_3545626466311974856[42] = 0.0;
   out_3545626466311974856[43] = 0.0;
   out_3545626466311974856[44] = 0.0;
   out_3545626466311974856[45] = 0.0;
   out_3545626466311974856[46] = 0.0;
   out_3545626466311974856[47] = 0.0;
   out_3545626466311974856[48] = 0.0;
   out_3545626466311974856[49] = 0.0;
   out_3545626466311974856[50] = 0.0;
   out_3545626466311974856[51] = 0.0;
   out_3545626466311974856[52] = 0.0;
   out_3545626466311974856[53] = 0.0;
   out_3545626466311974856[54] = 0.0;
   out_3545626466311974856[55] = 0.0;
   out_3545626466311974856[56] = 0.0;
   out_3545626466311974856[57] = 1.0;
   out_3545626466311974856[58] = 0.0;
   out_3545626466311974856[59] = 0.0;
   out_3545626466311974856[60] = 0.0;
   out_3545626466311974856[61] = 0.0;
   out_3545626466311974856[62] = 0.0;
   out_3545626466311974856[63] = 0.0;
   out_3545626466311974856[64] = 0.0;
   out_3545626466311974856[65] = 0.0;
   out_3545626466311974856[66] = 0.0;
   out_3545626466311974856[67] = 0.0;
   out_3545626466311974856[68] = 0.0;
   out_3545626466311974856[69] = 0.0;
   out_3545626466311974856[70] = 0.0;
   out_3545626466311974856[71] = 0.0;
   out_3545626466311974856[72] = 0.0;
   out_3545626466311974856[73] = 0.0;
   out_3545626466311974856[74] = 0.0;
   out_3545626466311974856[75] = 0.0;
   out_3545626466311974856[76] = 1.0;
   out_3545626466311974856[77] = 0.0;
   out_3545626466311974856[78] = 0.0;
   out_3545626466311974856[79] = 0.0;
   out_3545626466311974856[80] = 0.0;
   out_3545626466311974856[81] = 0.0;
   out_3545626466311974856[82] = 0.0;
   out_3545626466311974856[83] = 0.0;
   out_3545626466311974856[84] = 0.0;
   out_3545626466311974856[85] = 0.0;
   out_3545626466311974856[86] = 0.0;
   out_3545626466311974856[87] = 0.0;
   out_3545626466311974856[88] = 0.0;
   out_3545626466311974856[89] = 0.0;
   out_3545626466311974856[90] = 0.0;
   out_3545626466311974856[91] = 0.0;
   out_3545626466311974856[92] = 0.0;
   out_3545626466311974856[93] = 0.0;
   out_3545626466311974856[94] = 0.0;
   out_3545626466311974856[95] = 1.0;
   out_3545626466311974856[96] = 0.0;
   out_3545626466311974856[97] = 0.0;
   out_3545626466311974856[98] = 0.0;
   out_3545626466311974856[99] = 0.0;
   out_3545626466311974856[100] = 0.0;
   out_3545626466311974856[101] = 0.0;
   out_3545626466311974856[102] = 0.0;
   out_3545626466311974856[103] = 0.0;
   out_3545626466311974856[104] = 0.0;
   out_3545626466311974856[105] = 0.0;
   out_3545626466311974856[106] = 0.0;
   out_3545626466311974856[107] = 0.0;
   out_3545626466311974856[108] = 0.0;
   out_3545626466311974856[109] = 0.0;
   out_3545626466311974856[110] = 0.0;
   out_3545626466311974856[111] = 0.0;
   out_3545626466311974856[112] = 0.0;
   out_3545626466311974856[113] = 0.0;
   out_3545626466311974856[114] = 1.0;
   out_3545626466311974856[115] = 0.0;
   out_3545626466311974856[116] = 0.0;
   out_3545626466311974856[117] = 0.0;
   out_3545626466311974856[118] = 0.0;
   out_3545626466311974856[119] = 0.0;
   out_3545626466311974856[120] = 0.0;
   out_3545626466311974856[121] = 0.0;
   out_3545626466311974856[122] = 0.0;
   out_3545626466311974856[123] = 0.0;
   out_3545626466311974856[124] = 0.0;
   out_3545626466311974856[125] = 0.0;
   out_3545626466311974856[126] = 0.0;
   out_3545626466311974856[127] = 0.0;
   out_3545626466311974856[128] = 0.0;
   out_3545626466311974856[129] = 0.0;
   out_3545626466311974856[130] = 0.0;
   out_3545626466311974856[131] = 0.0;
   out_3545626466311974856[132] = 0.0;
   out_3545626466311974856[133] = 1.0;
   out_3545626466311974856[134] = 0.0;
   out_3545626466311974856[135] = 0.0;
   out_3545626466311974856[136] = 0.0;
   out_3545626466311974856[137] = 0.0;
   out_3545626466311974856[138] = 0.0;
   out_3545626466311974856[139] = 0.0;
   out_3545626466311974856[140] = 0.0;
   out_3545626466311974856[141] = 0.0;
   out_3545626466311974856[142] = 0.0;
   out_3545626466311974856[143] = 0.0;
   out_3545626466311974856[144] = 0.0;
   out_3545626466311974856[145] = 0.0;
   out_3545626466311974856[146] = 0.0;
   out_3545626466311974856[147] = 0.0;
   out_3545626466311974856[148] = 0.0;
   out_3545626466311974856[149] = 0.0;
   out_3545626466311974856[150] = 0.0;
   out_3545626466311974856[151] = 0.0;
   out_3545626466311974856[152] = 1.0;
   out_3545626466311974856[153] = 0.0;
   out_3545626466311974856[154] = 0.0;
   out_3545626466311974856[155] = 0.0;
   out_3545626466311974856[156] = 0.0;
   out_3545626466311974856[157] = 0.0;
   out_3545626466311974856[158] = 0.0;
   out_3545626466311974856[159] = 0.0;
   out_3545626466311974856[160] = 0.0;
   out_3545626466311974856[161] = 0.0;
   out_3545626466311974856[162] = 0.0;
   out_3545626466311974856[163] = 0.0;
   out_3545626466311974856[164] = 0.0;
   out_3545626466311974856[165] = 0.0;
   out_3545626466311974856[166] = 0.0;
   out_3545626466311974856[167] = 0.0;
   out_3545626466311974856[168] = 0.0;
   out_3545626466311974856[169] = 0.0;
   out_3545626466311974856[170] = 0.0;
   out_3545626466311974856[171] = 1.0;
   out_3545626466311974856[172] = 0.0;
   out_3545626466311974856[173] = 0.0;
   out_3545626466311974856[174] = 0.0;
   out_3545626466311974856[175] = 0.0;
   out_3545626466311974856[176] = 0.0;
   out_3545626466311974856[177] = 0.0;
   out_3545626466311974856[178] = 0.0;
   out_3545626466311974856[179] = 0.0;
   out_3545626466311974856[180] = 0.0;
   out_3545626466311974856[181] = 0.0;
   out_3545626466311974856[182] = 0.0;
   out_3545626466311974856[183] = 0.0;
   out_3545626466311974856[184] = 0.0;
   out_3545626466311974856[185] = 0.0;
   out_3545626466311974856[186] = 0.0;
   out_3545626466311974856[187] = 0.0;
   out_3545626466311974856[188] = 0.0;
   out_3545626466311974856[189] = 0.0;
   out_3545626466311974856[190] = 1.0;
   out_3545626466311974856[191] = 0.0;
   out_3545626466311974856[192] = 0.0;
   out_3545626466311974856[193] = 0.0;
   out_3545626466311974856[194] = 0.0;
   out_3545626466311974856[195] = 0.0;
   out_3545626466311974856[196] = 0.0;
   out_3545626466311974856[197] = 0.0;
   out_3545626466311974856[198] = 0.0;
   out_3545626466311974856[199] = 0.0;
   out_3545626466311974856[200] = 0.0;
   out_3545626466311974856[201] = 0.0;
   out_3545626466311974856[202] = 0.0;
   out_3545626466311974856[203] = 0.0;
   out_3545626466311974856[204] = 0.0;
   out_3545626466311974856[205] = 0.0;
   out_3545626466311974856[206] = 0.0;
   out_3545626466311974856[207] = 0.0;
   out_3545626466311974856[208] = 0.0;
   out_3545626466311974856[209] = 1.0;
   out_3545626466311974856[210] = 0.0;
   out_3545626466311974856[211] = 0.0;
   out_3545626466311974856[212] = 0.0;
   out_3545626466311974856[213] = 0.0;
   out_3545626466311974856[214] = 0.0;
   out_3545626466311974856[215] = 0.0;
   out_3545626466311974856[216] = 0.0;
   out_3545626466311974856[217] = 0.0;
   out_3545626466311974856[218] = 0.0;
   out_3545626466311974856[219] = 0.0;
   out_3545626466311974856[220] = 0.0;
   out_3545626466311974856[221] = 0.0;
   out_3545626466311974856[222] = 0.0;
   out_3545626466311974856[223] = 0.0;
   out_3545626466311974856[224] = 0.0;
   out_3545626466311974856[225] = 0.0;
   out_3545626466311974856[226] = 0.0;
   out_3545626466311974856[227] = 0.0;
   out_3545626466311974856[228] = 1.0;
   out_3545626466311974856[229] = 0.0;
   out_3545626466311974856[230] = 0.0;
   out_3545626466311974856[231] = 0.0;
   out_3545626466311974856[232] = 0.0;
   out_3545626466311974856[233] = 0.0;
   out_3545626466311974856[234] = 0.0;
   out_3545626466311974856[235] = 0.0;
   out_3545626466311974856[236] = 0.0;
   out_3545626466311974856[237] = 0.0;
   out_3545626466311974856[238] = 0.0;
   out_3545626466311974856[239] = 0.0;
   out_3545626466311974856[240] = 0.0;
   out_3545626466311974856[241] = 0.0;
   out_3545626466311974856[242] = 0.0;
   out_3545626466311974856[243] = 0.0;
   out_3545626466311974856[244] = 0.0;
   out_3545626466311974856[245] = 0.0;
   out_3545626466311974856[246] = 0.0;
   out_3545626466311974856[247] = 1.0;
   out_3545626466311974856[248] = 0.0;
   out_3545626466311974856[249] = 0.0;
   out_3545626466311974856[250] = 0.0;
   out_3545626466311974856[251] = 0.0;
   out_3545626466311974856[252] = 0.0;
   out_3545626466311974856[253] = 0.0;
   out_3545626466311974856[254] = 0.0;
   out_3545626466311974856[255] = 0.0;
   out_3545626466311974856[256] = 0.0;
   out_3545626466311974856[257] = 0.0;
   out_3545626466311974856[258] = 0.0;
   out_3545626466311974856[259] = 0.0;
   out_3545626466311974856[260] = 0.0;
   out_3545626466311974856[261] = 0.0;
   out_3545626466311974856[262] = 0.0;
   out_3545626466311974856[263] = 0.0;
   out_3545626466311974856[264] = 0.0;
   out_3545626466311974856[265] = 0.0;
   out_3545626466311974856[266] = 1.0;
   out_3545626466311974856[267] = 0.0;
   out_3545626466311974856[268] = 0.0;
   out_3545626466311974856[269] = 0.0;
   out_3545626466311974856[270] = 0.0;
   out_3545626466311974856[271] = 0.0;
   out_3545626466311974856[272] = 0.0;
   out_3545626466311974856[273] = 0.0;
   out_3545626466311974856[274] = 0.0;
   out_3545626466311974856[275] = 0.0;
   out_3545626466311974856[276] = 0.0;
   out_3545626466311974856[277] = 0.0;
   out_3545626466311974856[278] = 0.0;
   out_3545626466311974856[279] = 0.0;
   out_3545626466311974856[280] = 0.0;
   out_3545626466311974856[281] = 0.0;
   out_3545626466311974856[282] = 0.0;
   out_3545626466311974856[283] = 0.0;
   out_3545626466311974856[284] = 0.0;
   out_3545626466311974856[285] = 1.0;
   out_3545626466311974856[286] = 0.0;
   out_3545626466311974856[287] = 0.0;
   out_3545626466311974856[288] = 0.0;
   out_3545626466311974856[289] = 0.0;
   out_3545626466311974856[290] = 0.0;
   out_3545626466311974856[291] = 0.0;
   out_3545626466311974856[292] = 0.0;
   out_3545626466311974856[293] = 0.0;
   out_3545626466311974856[294] = 0.0;
   out_3545626466311974856[295] = 0.0;
   out_3545626466311974856[296] = 0.0;
   out_3545626466311974856[297] = 0.0;
   out_3545626466311974856[298] = 0.0;
   out_3545626466311974856[299] = 0.0;
   out_3545626466311974856[300] = 0.0;
   out_3545626466311974856[301] = 0.0;
   out_3545626466311974856[302] = 0.0;
   out_3545626466311974856[303] = 0.0;
   out_3545626466311974856[304] = 1.0;
   out_3545626466311974856[305] = 0.0;
   out_3545626466311974856[306] = 0.0;
   out_3545626466311974856[307] = 0.0;
   out_3545626466311974856[308] = 0.0;
   out_3545626466311974856[309] = 0.0;
   out_3545626466311974856[310] = 0.0;
   out_3545626466311974856[311] = 0.0;
   out_3545626466311974856[312] = 0.0;
   out_3545626466311974856[313] = 0.0;
   out_3545626466311974856[314] = 0.0;
   out_3545626466311974856[315] = 0.0;
   out_3545626466311974856[316] = 0.0;
   out_3545626466311974856[317] = 0.0;
   out_3545626466311974856[318] = 0.0;
   out_3545626466311974856[319] = 0.0;
   out_3545626466311974856[320] = 0.0;
   out_3545626466311974856[321] = 0.0;
   out_3545626466311974856[322] = 0.0;
   out_3545626466311974856[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_6393123213903283585) {
   out_6393123213903283585[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_6393123213903283585[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_6393123213903283585[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_6393123213903283585[3] = dt*state[12] + state[3];
   out_6393123213903283585[4] = dt*state[13] + state[4];
   out_6393123213903283585[5] = dt*state[14] + state[5];
   out_6393123213903283585[6] = state[6];
   out_6393123213903283585[7] = state[7];
   out_6393123213903283585[8] = state[8];
   out_6393123213903283585[9] = state[9];
   out_6393123213903283585[10] = state[10];
   out_6393123213903283585[11] = state[11];
   out_6393123213903283585[12] = state[12];
   out_6393123213903283585[13] = state[13];
   out_6393123213903283585[14] = state[14];
   out_6393123213903283585[15] = state[15];
   out_6393123213903283585[16] = state[16];
   out_6393123213903283585[17] = state[17];
}
void F_fun(double *state, double dt, double *out_2836863042989631370) {
   out_2836863042989631370[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2836863042989631370[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2836863042989631370[2] = 0;
   out_2836863042989631370[3] = 0;
   out_2836863042989631370[4] = 0;
   out_2836863042989631370[5] = 0;
   out_2836863042989631370[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2836863042989631370[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2836863042989631370[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2836863042989631370[9] = 0;
   out_2836863042989631370[10] = 0;
   out_2836863042989631370[11] = 0;
   out_2836863042989631370[12] = 0;
   out_2836863042989631370[13] = 0;
   out_2836863042989631370[14] = 0;
   out_2836863042989631370[15] = 0;
   out_2836863042989631370[16] = 0;
   out_2836863042989631370[17] = 0;
   out_2836863042989631370[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_2836863042989631370[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_2836863042989631370[20] = 0;
   out_2836863042989631370[21] = 0;
   out_2836863042989631370[22] = 0;
   out_2836863042989631370[23] = 0;
   out_2836863042989631370[24] = 0;
   out_2836863042989631370[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_2836863042989631370[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_2836863042989631370[27] = 0;
   out_2836863042989631370[28] = 0;
   out_2836863042989631370[29] = 0;
   out_2836863042989631370[30] = 0;
   out_2836863042989631370[31] = 0;
   out_2836863042989631370[32] = 0;
   out_2836863042989631370[33] = 0;
   out_2836863042989631370[34] = 0;
   out_2836863042989631370[35] = 0;
   out_2836863042989631370[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2836863042989631370[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2836863042989631370[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2836863042989631370[39] = 0;
   out_2836863042989631370[40] = 0;
   out_2836863042989631370[41] = 0;
   out_2836863042989631370[42] = 0;
   out_2836863042989631370[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2836863042989631370[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2836863042989631370[45] = 0;
   out_2836863042989631370[46] = 0;
   out_2836863042989631370[47] = 0;
   out_2836863042989631370[48] = 0;
   out_2836863042989631370[49] = 0;
   out_2836863042989631370[50] = 0;
   out_2836863042989631370[51] = 0;
   out_2836863042989631370[52] = 0;
   out_2836863042989631370[53] = 0;
   out_2836863042989631370[54] = 0;
   out_2836863042989631370[55] = 0;
   out_2836863042989631370[56] = 0;
   out_2836863042989631370[57] = 1;
   out_2836863042989631370[58] = 0;
   out_2836863042989631370[59] = 0;
   out_2836863042989631370[60] = 0;
   out_2836863042989631370[61] = 0;
   out_2836863042989631370[62] = 0;
   out_2836863042989631370[63] = 0;
   out_2836863042989631370[64] = 0;
   out_2836863042989631370[65] = 0;
   out_2836863042989631370[66] = dt;
   out_2836863042989631370[67] = 0;
   out_2836863042989631370[68] = 0;
   out_2836863042989631370[69] = 0;
   out_2836863042989631370[70] = 0;
   out_2836863042989631370[71] = 0;
   out_2836863042989631370[72] = 0;
   out_2836863042989631370[73] = 0;
   out_2836863042989631370[74] = 0;
   out_2836863042989631370[75] = 0;
   out_2836863042989631370[76] = 1;
   out_2836863042989631370[77] = 0;
   out_2836863042989631370[78] = 0;
   out_2836863042989631370[79] = 0;
   out_2836863042989631370[80] = 0;
   out_2836863042989631370[81] = 0;
   out_2836863042989631370[82] = 0;
   out_2836863042989631370[83] = 0;
   out_2836863042989631370[84] = 0;
   out_2836863042989631370[85] = dt;
   out_2836863042989631370[86] = 0;
   out_2836863042989631370[87] = 0;
   out_2836863042989631370[88] = 0;
   out_2836863042989631370[89] = 0;
   out_2836863042989631370[90] = 0;
   out_2836863042989631370[91] = 0;
   out_2836863042989631370[92] = 0;
   out_2836863042989631370[93] = 0;
   out_2836863042989631370[94] = 0;
   out_2836863042989631370[95] = 1;
   out_2836863042989631370[96] = 0;
   out_2836863042989631370[97] = 0;
   out_2836863042989631370[98] = 0;
   out_2836863042989631370[99] = 0;
   out_2836863042989631370[100] = 0;
   out_2836863042989631370[101] = 0;
   out_2836863042989631370[102] = 0;
   out_2836863042989631370[103] = 0;
   out_2836863042989631370[104] = dt;
   out_2836863042989631370[105] = 0;
   out_2836863042989631370[106] = 0;
   out_2836863042989631370[107] = 0;
   out_2836863042989631370[108] = 0;
   out_2836863042989631370[109] = 0;
   out_2836863042989631370[110] = 0;
   out_2836863042989631370[111] = 0;
   out_2836863042989631370[112] = 0;
   out_2836863042989631370[113] = 0;
   out_2836863042989631370[114] = 1;
   out_2836863042989631370[115] = 0;
   out_2836863042989631370[116] = 0;
   out_2836863042989631370[117] = 0;
   out_2836863042989631370[118] = 0;
   out_2836863042989631370[119] = 0;
   out_2836863042989631370[120] = 0;
   out_2836863042989631370[121] = 0;
   out_2836863042989631370[122] = 0;
   out_2836863042989631370[123] = 0;
   out_2836863042989631370[124] = 0;
   out_2836863042989631370[125] = 0;
   out_2836863042989631370[126] = 0;
   out_2836863042989631370[127] = 0;
   out_2836863042989631370[128] = 0;
   out_2836863042989631370[129] = 0;
   out_2836863042989631370[130] = 0;
   out_2836863042989631370[131] = 0;
   out_2836863042989631370[132] = 0;
   out_2836863042989631370[133] = 1;
   out_2836863042989631370[134] = 0;
   out_2836863042989631370[135] = 0;
   out_2836863042989631370[136] = 0;
   out_2836863042989631370[137] = 0;
   out_2836863042989631370[138] = 0;
   out_2836863042989631370[139] = 0;
   out_2836863042989631370[140] = 0;
   out_2836863042989631370[141] = 0;
   out_2836863042989631370[142] = 0;
   out_2836863042989631370[143] = 0;
   out_2836863042989631370[144] = 0;
   out_2836863042989631370[145] = 0;
   out_2836863042989631370[146] = 0;
   out_2836863042989631370[147] = 0;
   out_2836863042989631370[148] = 0;
   out_2836863042989631370[149] = 0;
   out_2836863042989631370[150] = 0;
   out_2836863042989631370[151] = 0;
   out_2836863042989631370[152] = 1;
   out_2836863042989631370[153] = 0;
   out_2836863042989631370[154] = 0;
   out_2836863042989631370[155] = 0;
   out_2836863042989631370[156] = 0;
   out_2836863042989631370[157] = 0;
   out_2836863042989631370[158] = 0;
   out_2836863042989631370[159] = 0;
   out_2836863042989631370[160] = 0;
   out_2836863042989631370[161] = 0;
   out_2836863042989631370[162] = 0;
   out_2836863042989631370[163] = 0;
   out_2836863042989631370[164] = 0;
   out_2836863042989631370[165] = 0;
   out_2836863042989631370[166] = 0;
   out_2836863042989631370[167] = 0;
   out_2836863042989631370[168] = 0;
   out_2836863042989631370[169] = 0;
   out_2836863042989631370[170] = 0;
   out_2836863042989631370[171] = 1;
   out_2836863042989631370[172] = 0;
   out_2836863042989631370[173] = 0;
   out_2836863042989631370[174] = 0;
   out_2836863042989631370[175] = 0;
   out_2836863042989631370[176] = 0;
   out_2836863042989631370[177] = 0;
   out_2836863042989631370[178] = 0;
   out_2836863042989631370[179] = 0;
   out_2836863042989631370[180] = 0;
   out_2836863042989631370[181] = 0;
   out_2836863042989631370[182] = 0;
   out_2836863042989631370[183] = 0;
   out_2836863042989631370[184] = 0;
   out_2836863042989631370[185] = 0;
   out_2836863042989631370[186] = 0;
   out_2836863042989631370[187] = 0;
   out_2836863042989631370[188] = 0;
   out_2836863042989631370[189] = 0;
   out_2836863042989631370[190] = 1;
   out_2836863042989631370[191] = 0;
   out_2836863042989631370[192] = 0;
   out_2836863042989631370[193] = 0;
   out_2836863042989631370[194] = 0;
   out_2836863042989631370[195] = 0;
   out_2836863042989631370[196] = 0;
   out_2836863042989631370[197] = 0;
   out_2836863042989631370[198] = 0;
   out_2836863042989631370[199] = 0;
   out_2836863042989631370[200] = 0;
   out_2836863042989631370[201] = 0;
   out_2836863042989631370[202] = 0;
   out_2836863042989631370[203] = 0;
   out_2836863042989631370[204] = 0;
   out_2836863042989631370[205] = 0;
   out_2836863042989631370[206] = 0;
   out_2836863042989631370[207] = 0;
   out_2836863042989631370[208] = 0;
   out_2836863042989631370[209] = 1;
   out_2836863042989631370[210] = 0;
   out_2836863042989631370[211] = 0;
   out_2836863042989631370[212] = 0;
   out_2836863042989631370[213] = 0;
   out_2836863042989631370[214] = 0;
   out_2836863042989631370[215] = 0;
   out_2836863042989631370[216] = 0;
   out_2836863042989631370[217] = 0;
   out_2836863042989631370[218] = 0;
   out_2836863042989631370[219] = 0;
   out_2836863042989631370[220] = 0;
   out_2836863042989631370[221] = 0;
   out_2836863042989631370[222] = 0;
   out_2836863042989631370[223] = 0;
   out_2836863042989631370[224] = 0;
   out_2836863042989631370[225] = 0;
   out_2836863042989631370[226] = 0;
   out_2836863042989631370[227] = 0;
   out_2836863042989631370[228] = 1;
   out_2836863042989631370[229] = 0;
   out_2836863042989631370[230] = 0;
   out_2836863042989631370[231] = 0;
   out_2836863042989631370[232] = 0;
   out_2836863042989631370[233] = 0;
   out_2836863042989631370[234] = 0;
   out_2836863042989631370[235] = 0;
   out_2836863042989631370[236] = 0;
   out_2836863042989631370[237] = 0;
   out_2836863042989631370[238] = 0;
   out_2836863042989631370[239] = 0;
   out_2836863042989631370[240] = 0;
   out_2836863042989631370[241] = 0;
   out_2836863042989631370[242] = 0;
   out_2836863042989631370[243] = 0;
   out_2836863042989631370[244] = 0;
   out_2836863042989631370[245] = 0;
   out_2836863042989631370[246] = 0;
   out_2836863042989631370[247] = 1;
   out_2836863042989631370[248] = 0;
   out_2836863042989631370[249] = 0;
   out_2836863042989631370[250] = 0;
   out_2836863042989631370[251] = 0;
   out_2836863042989631370[252] = 0;
   out_2836863042989631370[253] = 0;
   out_2836863042989631370[254] = 0;
   out_2836863042989631370[255] = 0;
   out_2836863042989631370[256] = 0;
   out_2836863042989631370[257] = 0;
   out_2836863042989631370[258] = 0;
   out_2836863042989631370[259] = 0;
   out_2836863042989631370[260] = 0;
   out_2836863042989631370[261] = 0;
   out_2836863042989631370[262] = 0;
   out_2836863042989631370[263] = 0;
   out_2836863042989631370[264] = 0;
   out_2836863042989631370[265] = 0;
   out_2836863042989631370[266] = 1;
   out_2836863042989631370[267] = 0;
   out_2836863042989631370[268] = 0;
   out_2836863042989631370[269] = 0;
   out_2836863042989631370[270] = 0;
   out_2836863042989631370[271] = 0;
   out_2836863042989631370[272] = 0;
   out_2836863042989631370[273] = 0;
   out_2836863042989631370[274] = 0;
   out_2836863042989631370[275] = 0;
   out_2836863042989631370[276] = 0;
   out_2836863042989631370[277] = 0;
   out_2836863042989631370[278] = 0;
   out_2836863042989631370[279] = 0;
   out_2836863042989631370[280] = 0;
   out_2836863042989631370[281] = 0;
   out_2836863042989631370[282] = 0;
   out_2836863042989631370[283] = 0;
   out_2836863042989631370[284] = 0;
   out_2836863042989631370[285] = 1;
   out_2836863042989631370[286] = 0;
   out_2836863042989631370[287] = 0;
   out_2836863042989631370[288] = 0;
   out_2836863042989631370[289] = 0;
   out_2836863042989631370[290] = 0;
   out_2836863042989631370[291] = 0;
   out_2836863042989631370[292] = 0;
   out_2836863042989631370[293] = 0;
   out_2836863042989631370[294] = 0;
   out_2836863042989631370[295] = 0;
   out_2836863042989631370[296] = 0;
   out_2836863042989631370[297] = 0;
   out_2836863042989631370[298] = 0;
   out_2836863042989631370[299] = 0;
   out_2836863042989631370[300] = 0;
   out_2836863042989631370[301] = 0;
   out_2836863042989631370[302] = 0;
   out_2836863042989631370[303] = 0;
   out_2836863042989631370[304] = 1;
   out_2836863042989631370[305] = 0;
   out_2836863042989631370[306] = 0;
   out_2836863042989631370[307] = 0;
   out_2836863042989631370[308] = 0;
   out_2836863042989631370[309] = 0;
   out_2836863042989631370[310] = 0;
   out_2836863042989631370[311] = 0;
   out_2836863042989631370[312] = 0;
   out_2836863042989631370[313] = 0;
   out_2836863042989631370[314] = 0;
   out_2836863042989631370[315] = 0;
   out_2836863042989631370[316] = 0;
   out_2836863042989631370[317] = 0;
   out_2836863042989631370[318] = 0;
   out_2836863042989631370[319] = 0;
   out_2836863042989631370[320] = 0;
   out_2836863042989631370[321] = 0;
   out_2836863042989631370[322] = 0;
   out_2836863042989631370[323] = 1;
}
void h_4(double *state, double *unused, double *out_3889766896798480062) {
   out_3889766896798480062[0] = state[6] + state[9];
   out_3889766896798480062[1] = state[7] + state[10];
   out_3889766896798480062[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_4624538126516300844) {
   out_4624538126516300844[0] = 0;
   out_4624538126516300844[1] = 0;
   out_4624538126516300844[2] = 0;
   out_4624538126516300844[3] = 0;
   out_4624538126516300844[4] = 0;
   out_4624538126516300844[5] = 0;
   out_4624538126516300844[6] = 1;
   out_4624538126516300844[7] = 0;
   out_4624538126516300844[8] = 0;
   out_4624538126516300844[9] = 1;
   out_4624538126516300844[10] = 0;
   out_4624538126516300844[11] = 0;
   out_4624538126516300844[12] = 0;
   out_4624538126516300844[13] = 0;
   out_4624538126516300844[14] = 0;
   out_4624538126516300844[15] = 0;
   out_4624538126516300844[16] = 0;
   out_4624538126516300844[17] = 0;
   out_4624538126516300844[18] = 0;
   out_4624538126516300844[19] = 0;
   out_4624538126516300844[20] = 0;
   out_4624538126516300844[21] = 0;
   out_4624538126516300844[22] = 0;
   out_4624538126516300844[23] = 0;
   out_4624538126516300844[24] = 0;
   out_4624538126516300844[25] = 1;
   out_4624538126516300844[26] = 0;
   out_4624538126516300844[27] = 0;
   out_4624538126516300844[28] = 1;
   out_4624538126516300844[29] = 0;
   out_4624538126516300844[30] = 0;
   out_4624538126516300844[31] = 0;
   out_4624538126516300844[32] = 0;
   out_4624538126516300844[33] = 0;
   out_4624538126516300844[34] = 0;
   out_4624538126516300844[35] = 0;
   out_4624538126516300844[36] = 0;
   out_4624538126516300844[37] = 0;
   out_4624538126516300844[38] = 0;
   out_4624538126516300844[39] = 0;
   out_4624538126516300844[40] = 0;
   out_4624538126516300844[41] = 0;
   out_4624538126516300844[42] = 0;
   out_4624538126516300844[43] = 0;
   out_4624538126516300844[44] = 1;
   out_4624538126516300844[45] = 0;
   out_4624538126516300844[46] = 0;
   out_4624538126516300844[47] = 1;
   out_4624538126516300844[48] = 0;
   out_4624538126516300844[49] = 0;
   out_4624538126516300844[50] = 0;
   out_4624538126516300844[51] = 0;
   out_4624538126516300844[52] = 0;
   out_4624538126516300844[53] = 0;
}
void h_10(double *state, double *unused, double *out_3283655504582718056) {
   out_3283655504582718056[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_3283655504582718056[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_3283655504582718056[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_2146849238971108965) {
   out_2146849238971108965[0] = 0;
   out_2146849238971108965[1] = 9.8100000000000005*cos(state[1]);
   out_2146849238971108965[2] = 0;
   out_2146849238971108965[3] = 0;
   out_2146849238971108965[4] = -state[8];
   out_2146849238971108965[5] = state[7];
   out_2146849238971108965[6] = 0;
   out_2146849238971108965[7] = state[5];
   out_2146849238971108965[8] = -state[4];
   out_2146849238971108965[9] = 0;
   out_2146849238971108965[10] = 0;
   out_2146849238971108965[11] = 0;
   out_2146849238971108965[12] = 1;
   out_2146849238971108965[13] = 0;
   out_2146849238971108965[14] = 0;
   out_2146849238971108965[15] = 1;
   out_2146849238971108965[16] = 0;
   out_2146849238971108965[17] = 0;
   out_2146849238971108965[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_2146849238971108965[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_2146849238971108965[20] = 0;
   out_2146849238971108965[21] = state[8];
   out_2146849238971108965[22] = 0;
   out_2146849238971108965[23] = -state[6];
   out_2146849238971108965[24] = -state[5];
   out_2146849238971108965[25] = 0;
   out_2146849238971108965[26] = state[3];
   out_2146849238971108965[27] = 0;
   out_2146849238971108965[28] = 0;
   out_2146849238971108965[29] = 0;
   out_2146849238971108965[30] = 0;
   out_2146849238971108965[31] = 1;
   out_2146849238971108965[32] = 0;
   out_2146849238971108965[33] = 0;
   out_2146849238971108965[34] = 1;
   out_2146849238971108965[35] = 0;
   out_2146849238971108965[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_2146849238971108965[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_2146849238971108965[38] = 0;
   out_2146849238971108965[39] = -state[7];
   out_2146849238971108965[40] = state[6];
   out_2146849238971108965[41] = 0;
   out_2146849238971108965[42] = state[4];
   out_2146849238971108965[43] = -state[3];
   out_2146849238971108965[44] = 0;
   out_2146849238971108965[45] = 0;
   out_2146849238971108965[46] = 0;
   out_2146849238971108965[47] = 0;
   out_2146849238971108965[48] = 0;
   out_2146849238971108965[49] = 0;
   out_2146849238971108965[50] = 1;
   out_2146849238971108965[51] = 0;
   out_2146849238971108965[52] = 0;
   out_2146849238971108965[53] = 1;
}
void h_13(double *state, double *unused, double *out_6844871285017542999) {
   out_6844871285017542999[0] = state[3];
   out_6844871285017542999[1] = state[4];
   out_6844871285017542999[2] = state[5];
}
void H_13(double *state, double *unused, double *out_7836811951848633645) {
   out_7836811951848633645[0] = 0;
   out_7836811951848633645[1] = 0;
   out_7836811951848633645[2] = 0;
   out_7836811951848633645[3] = 1;
   out_7836811951848633645[4] = 0;
   out_7836811951848633645[5] = 0;
   out_7836811951848633645[6] = 0;
   out_7836811951848633645[7] = 0;
   out_7836811951848633645[8] = 0;
   out_7836811951848633645[9] = 0;
   out_7836811951848633645[10] = 0;
   out_7836811951848633645[11] = 0;
   out_7836811951848633645[12] = 0;
   out_7836811951848633645[13] = 0;
   out_7836811951848633645[14] = 0;
   out_7836811951848633645[15] = 0;
   out_7836811951848633645[16] = 0;
   out_7836811951848633645[17] = 0;
   out_7836811951848633645[18] = 0;
   out_7836811951848633645[19] = 0;
   out_7836811951848633645[20] = 0;
   out_7836811951848633645[21] = 0;
   out_7836811951848633645[22] = 1;
   out_7836811951848633645[23] = 0;
   out_7836811951848633645[24] = 0;
   out_7836811951848633645[25] = 0;
   out_7836811951848633645[26] = 0;
   out_7836811951848633645[27] = 0;
   out_7836811951848633645[28] = 0;
   out_7836811951848633645[29] = 0;
   out_7836811951848633645[30] = 0;
   out_7836811951848633645[31] = 0;
   out_7836811951848633645[32] = 0;
   out_7836811951848633645[33] = 0;
   out_7836811951848633645[34] = 0;
   out_7836811951848633645[35] = 0;
   out_7836811951848633645[36] = 0;
   out_7836811951848633645[37] = 0;
   out_7836811951848633645[38] = 0;
   out_7836811951848633645[39] = 0;
   out_7836811951848633645[40] = 0;
   out_7836811951848633645[41] = 1;
   out_7836811951848633645[42] = 0;
   out_7836811951848633645[43] = 0;
   out_7836811951848633645[44] = 0;
   out_7836811951848633645[45] = 0;
   out_7836811951848633645[46] = 0;
   out_7836811951848633645[47] = 0;
   out_7836811951848633645[48] = 0;
   out_7836811951848633645[49] = 0;
   out_7836811951848633645[50] = 0;
   out_7836811951848633645[51] = 0;
   out_7836811951848633645[52] = 0;
   out_7836811951848633645[53] = 0;
}
void h_14(double *state, double *unused, double *out_2888753462531431817) {
   out_2888753462531431817[0] = state[6];
   out_2888753462531431817[1] = state[7];
   out_2888753462531431817[2] = state[8];
}
void H_14(double *state, double *unused, double *out_2856607688763439580) {
   out_2856607688763439580[0] = 0;
   out_2856607688763439580[1] = 0;
   out_2856607688763439580[2] = 0;
   out_2856607688763439580[3] = 0;
   out_2856607688763439580[4] = 0;
   out_2856607688763439580[5] = 0;
   out_2856607688763439580[6] = 1;
   out_2856607688763439580[7] = 0;
   out_2856607688763439580[8] = 0;
   out_2856607688763439580[9] = 0;
   out_2856607688763439580[10] = 0;
   out_2856607688763439580[11] = 0;
   out_2856607688763439580[12] = 0;
   out_2856607688763439580[13] = 0;
   out_2856607688763439580[14] = 0;
   out_2856607688763439580[15] = 0;
   out_2856607688763439580[16] = 0;
   out_2856607688763439580[17] = 0;
   out_2856607688763439580[18] = 0;
   out_2856607688763439580[19] = 0;
   out_2856607688763439580[20] = 0;
   out_2856607688763439580[21] = 0;
   out_2856607688763439580[22] = 0;
   out_2856607688763439580[23] = 0;
   out_2856607688763439580[24] = 0;
   out_2856607688763439580[25] = 1;
   out_2856607688763439580[26] = 0;
   out_2856607688763439580[27] = 0;
   out_2856607688763439580[28] = 0;
   out_2856607688763439580[29] = 0;
   out_2856607688763439580[30] = 0;
   out_2856607688763439580[31] = 0;
   out_2856607688763439580[32] = 0;
   out_2856607688763439580[33] = 0;
   out_2856607688763439580[34] = 0;
   out_2856607688763439580[35] = 0;
   out_2856607688763439580[36] = 0;
   out_2856607688763439580[37] = 0;
   out_2856607688763439580[38] = 0;
   out_2856607688763439580[39] = 0;
   out_2856607688763439580[40] = 0;
   out_2856607688763439580[41] = 0;
   out_2856607688763439580[42] = 0;
   out_2856607688763439580[43] = 0;
   out_2856607688763439580[44] = 1;
   out_2856607688763439580[45] = 0;
   out_2856607688763439580[46] = 0;
   out_2856607688763439580[47] = 0;
   out_2856607688763439580[48] = 0;
   out_2856607688763439580[49] = 0;
   out_2856607688763439580[50] = 0;
   out_2856607688763439580[51] = 0;
   out_2856607688763439580[52] = 0;
   out_2856607688763439580[53] = 0;
}
#include <eigen3/Eigen/Dense>
#include <iostream>

typedef Eigen::Matrix<double, DIM, DIM, Eigen::RowMajor> DDM;
typedef Eigen::Matrix<double, EDIM, EDIM, Eigen::RowMajor> EEM;
typedef Eigen::Matrix<double, DIM, EDIM, Eigen::RowMajor> DEM;

void predict(double *in_x, double *in_P, double *in_Q, double dt) {
  typedef Eigen::Matrix<double, MEDIM, MEDIM, Eigen::RowMajor> RRM;

  double nx[DIM] = {0};
  double in_F[EDIM*EDIM] = {0};

  // functions from sympy
  f_fun(in_x, dt, nx);
  F_fun(in_x, dt, in_F);


  EEM F(in_F);
  EEM P(in_P);
  EEM Q(in_Q);

  RRM F_main = F.topLeftCorner(MEDIM, MEDIM);
  P.topLeftCorner(MEDIM, MEDIM) = (F_main * P.topLeftCorner(MEDIM, MEDIM)) * F_main.transpose();
  P.topRightCorner(MEDIM, EDIM - MEDIM) = F_main * P.topRightCorner(MEDIM, EDIM - MEDIM);
  P.bottomLeftCorner(EDIM - MEDIM, MEDIM) = P.bottomLeftCorner(EDIM - MEDIM, MEDIM) * F_main.transpose();

  P = P + dt*Q;

  // copy out state
  memcpy(in_x, nx, DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
}

// note: extra_args dim only correct when null space projecting
// otherwise 1
template <int ZDIM, int EADIM, bool MAHA_TEST>
void update(double *in_x, double *in_P, Hfun h_fun, Hfun H_fun, Hfun Hea_fun, double *in_z, double *in_R, double *in_ea, double MAHA_THRESHOLD) {
  typedef Eigen::Matrix<double, ZDIM, ZDIM, Eigen::RowMajor> ZZM;
  typedef Eigen::Matrix<double, ZDIM, DIM, Eigen::RowMajor> ZDM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, EDIM, Eigen::RowMajor> XEM;
  //typedef Eigen::Matrix<double, EDIM, ZDIM, Eigen::RowMajor> EZM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, 1> X1M;
  typedef Eigen::Matrix<double, Eigen::Dynamic, Eigen::Dynamic, Eigen::RowMajor> XXM;

  double in_hx[ZDIM] = {0};
  double in_H[ZDIM * DIM] = {0};
  double in_H_mod[EDIM * DIM] = {0};
  double delta_x[EDIM] = {0};
  double x_new[DIM] = {0};


  // state x, P
  Eigen::Matrix<double, ZDIM, 1> z(in_z);
  EEM P(in_P);
  ZZM pre_R(in_R);

  // functions from sympy
  h_fun(in_x, in_ea, in_hx);
  H_fun(in_x, in_ea, in_H);
  ZDM pre_H(in_H);

  // get y (y = z - hx)
  Eigen::Matrix<double, ZDIM, 1> pre_y(in_hx); pre_y = z - pre_y;
  X1M y; XXM H; XXM R;
  if (Hea_fun){
    typedef Eigen::Matrix<double, ZDIM, EADIM, Eigen::RowMajor> ZAM;
    double in_Hea[ZDIM * EADIM] = {0};
    Hea_fun(in_x, in_ea, in_Hea);
    ZAM Hea(in_Hea);
    XXM A = Hea.transpose().fullPivLu().kernel();


    y = A.transpose() * pre_y;
    H = A.transpose() * pre_H;
    R = A.transpose() * pre_R * A;
  } else {
    y = pre_y;
    H = pre_H;
    R = pre_R;
  }
  // get modified H
  H_mod_fun(in_x, in_H_mod);
  DEM H_mod(in_H_mod);
  XEM H_err = H * H_mod;

  // Do mahalobis distance test
  if (MAHA_TEST){
    XXM a = (H_err * P * H_err.transpose() + R).inverse();
    double maha_dist = y.transpose() * a * y;
    if (maha_dist > MAHA_THRESHOLD){
      R = 1.0e16 * R;
    }
  }

  // Outlier resilient weighting
  double weight = 1;//(1.5)/(1 + y.squaredNorm()/R.sum());

  // kalman gains and I_KH
  XXM S = ((H_err * P) * H_err.transpose()) + R/weight;
  XEM KT = S.fullPivLu().solve(H_err * P.transpose());
  //EZM K = KT.transpose(); TODO: WHY DOES THIS NOT COMPILE?
  //EZM K = S.fullPivLu().solve(H_err * P.transpose()).transpose();
  //std::cout << "Here is the matrix rot:\n" << K << std::endl;
  EEM I_KH = Eigen::Matrix<double, EDIM, EDIM>::Identity() - (KT.transpose() * H_err);

  // update state by injecting dx
  Eigen::Matrix<double, EDIM, 1> dx(delta_x);
  dx  = (KT.transpose() * y);
  memcpy(delta_x, dx.data(), EDIM * sizeof(double));
  err_fun(in_x, delta_x, x_new);
  Eigen::Matrix<double, DIM, 1> x(x_new);

  // update cov
  P = ((I_KH * P) * I_KH.transpose()) + ((KT.transpose() * R) * KT);

  // copy out state
  memcpy(in_x, x.data(), DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
  memcpy(in_z, y.data(), y.rows() * sizeof(double));
}




}
extern "C" {

void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_4, H_4, NULL, in_z, in_R, in_ea, MAHA_THRESH_4);
}
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_10, H_10, NULL, in_z, in_R, in_ea, MAHA_THRESH_10);
}
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_13, H_13, NULL, in_z, in_R, in_ea, MAHA_THRESH_13);
}
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_14, H_14, NULL, in_z, in_R, in_ea, MAHA_THRESH_14);
}
void pose_err_fun(double *nom_x, double *delta_x, double *out_4502976328667077919) {
  err_fun(nom_x, delta_x, out_4502976328667077919);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_3064066646943426955) {
  inv_err_fun(nom_x, true_x, out_3064066646943426955);
}
void pose_H_mod_fun(double *state, double *out_3545626466311974856) {
  H_mod_fun(state, out_3545626466311974856);
}
void pose_f_fun(double *state, double dt, double *out_6393123213903283585) {
  f_fun(state,  dt, out_6393123213903283585);
}
void pose_F_fun(double *state, double dt, double *out_2836863042989631370) {
  F_fun(state,  dt, out_2836863042989631370);
}
void pose_h_4(double *state, double *unused, double *out_3889766896798480062) {
  h_4(state, unused, out_3889766896798480062);
}
void pose_H_4(double *state, double *unused, double *out_4624538126516300844) {
  H_4(state, unused, out_4624538126516300844);
}
void pose_h_10(double *state, double *unused, double *out_3283655504582718056) {
  h_10(state, unused, out_3283655504582718056);
}
void pose_H_10(double *state, double *unused, double *out_2146849238971108965) {
  H_10(state, unused, out_2146849238971108965);
}
void pose_h_13(double *state, double *unused, double *out_6844871285017542999) {
  h_13(state, unused, out_6844871285017542999);
}
void pose_H_13(double *state, double *unused, double *out_7836811951848633645) {
  H_13(state, unused, out_7836811951848633645);
}
void pose_h_14(double *state, double *unused, double *out_2888753462531431817) {
  h_14(state, unused, out_2888753462531431817);
}
void pose_H_14(double *state, double *unused, double *out_2856607688763439580) {
  H_14(state, unused, out_2856607688763439580);
}
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
}

const EKF pose = {
  .name = "pose",
  .kinds = { 4, 10, 13, 14 },
  .feature_kinds = {  },
  .f_fun = pose_f_fun,
  .F_fun = pose_F_fun,
  .err_fun = pose_err_fun,
  .inv_err_fun = pose_inv_err_fun,
  .H_mod_fun = pose_H_mod_fun,
  .predict = pose_predict,
  .hs = {
    { 4, pose_h_4 },
    { 10, pose_h_10 },
    { 13, pose_h_13 },
    { 14, pose_h_14 },
  },
  .Hs = {
    { 4, pose_H_4 },
    { 10, pose_H_10 },
    { 13, pose_H_13 },
    { 14, pose_H_14 },
  },
  .updates = {
    { 4, pose_update_4 },
    { 10, pose_update_10 },
    { 13, pose_update_13 },
    { 14, pose_update_14 },
  },
  .Hes = {
  },
  .sets = {
  },
  .extra_routines = {
  },
};

ekf_lib_init(pose)
