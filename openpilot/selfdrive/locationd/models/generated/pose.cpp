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
void err_fun(double *nom_x, double *delta_x, double *out_208337839105345599) {
   out_208337839105345599[0] = delta_x[0] + nom_x[0];
   out_208337839105345599[1] = delta_x[1] + nom_x[1];
   out_208337839105345599[2] = delta_x[2] + nom_x[2];
   out_208337839105345599[3] = delta_x[3] + nom_x[3];
   out_208337839105345599[4] = delta_x[4] + nom_x[4];
   out_208337839105345599[5] = delta_x[5] + nom_x[5];
   out_208337839105345599[6] = delta_x[6] + nom_x[6];
   out_208337839105345599[7] = delta_x[7] + nom_x[7];
   out_208337839105345599[8] = delta_x[8] + nom_x[8];
   out_208337839105345599[9] = delta_x[9] + nom_x[9];
   out_208337839105345599[10] = delta_x[10] + nom_x[10];
   out_208337839105345599[11] = delta_x[11] + nom_x[11];
   out_208337839105345599[12] = delta_x[12] + nom_x[12];
   out_208337839105345599[13] = delta_x[13] + nom_x[13];
   out_208337839105345599[14] = delta_x[14] + nom_x[14];
   out_208337839105345599[15] = delta_x[15] + nom_x[15];
   out_208337839105345599[16] = delta_x[16] + nom_x[16];
   out_208337839105345599[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_3127409169134821902) {
   out_3127409169134821902[0] = -nom_x[0] + true_x[0];
   out_3127409169134821902[1] = -nom_x[1] + true_x[1];
   out_3127409169134821902[2] = -nom_x[2] + true_x[2];
   out_3127409169134821902[3] = -nom_x[3] + true_x[3];
   out_3127409169134821902[4] = -nom_x[4] + true_x[4];
   out_3127409169134821902[5] = -nom_x[5] + true_x[5];
   out_3127409169134821902[6] = -nom_x[6] + true_x[6];
   out_3127409169134821902[7] = -nom_x[7] + true_x[7];
   out_3127409169134821902[8] = -nom_x[8] + true_x[8];
   out_3127409169134821902[9] = -nom_x[9] + true_x[9];
   out_3127409169134821902[10] = -nom_x[10] + true_x[10];
   out_3127409169134821902[11] = -nom_x[11] + true_x[11];
   out_3127409169134821902[12] = -nom_x[12] + true_x[12];
   out_3127409169134821902[13] = -nom_x[13] + true_x[13];
   out_3127409169134821902[14] = -nom_x[14] + true_x[14];
   out_3127409169134821902[15] = -nom_x[15] + true_x[15];
   out_3127409169134821902[16] = -nom_x[16] + true_x[16];
   out_3127409169134821902[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_6874923358277321106) {
   out_6874923358277321106[0] = 1.0;
   out_6874923358277321106[1] = 0.0;
   out_6874923358277321106[2] = 0.0;
   out_6874923358277321106[3] = 0.0;
   out_6874923358277321106[4] = 0.0;
   out_6874923358277321106[5] = 0.0;
   out_6874923358277321106[6] = 0.0;
   out_6874923358277321106[7] = 0.0;
   out_6874923358277321106[8] = 0.0;
   out_6874923358277321106[9] = 0.0;
   out_6874923358277321106[10] = 0.0;
   out_6874923358277321106[11] = 0.0;
   out_6874923358277321106[12] = 0.0;
   out_6874923358277321106[13] = 0.0;
   out_6874923358277321106[14] = 0.0;
   out_6874923358277321106[15] = 0.0;
   out_6874923358277321106[16] = 0.0;
   out_6874923358277321106[17] = 0.0;
   out_6874923358277321106[18] = 0.0;
   out_6874923358277321106[19] = 1.0;
   out_6874923358277321106[20] = 0.0;
   out_6874923358277321106[21] = 0.0;
   out_6874923358277321106[22] = 0.0;
   out_6874923358277321106[23] = 0.0;
   out_6874923358277321106[24] = 0.0;
   out_6874923358277321106[25] = 0.0;
   out_6874923358277321106[26] = 0.0;
   out_6874923358277321106[27] = 0.0;
   out_6874923358277321106[28] = 0.0;
   out_6874923358277321106[29] = 0.0;
   out_6874923358277321106[30] = 0.0;
   out_6874923358277321106[31] = 0.0;
   out_6874923358277321106[32] = 0.0;
   out_6874923358277321106[33] = 0.0;
   out_6874923358277321106[34] = 0.0;
   out_6874923358277321106[35] = 0.0;
   out_6874923358277321106[36] = 0.0;
   out_6874923358277321106[37] = 0.0;
   out_6874923358277321106[38] = 1.0;
   out_6874923358277321106[39] = 0.0;
   out_6874923358277321106[40] = 0.0;
   out_6874923358277321106[41] = 0.0;
   out_6874923358277321106[42] = 0.0;
   out_6874923358277321106[43] = 0.0;
   out_6874923358277321106[44] = 0.0;
   out_6874923358277321106[45] = 0.0;
   out_6874923358277321106[46] = 0.0;
   out_6874923358277321106[47] = 0.0;
   out_6874923358277321106[48] = 0.0;
   out_6874923358277321106[49] = 0.0;
   out_6874923358277321106[50] = 0.0;
   out_6874923358277321106[51] = 0.0;
   out_6874923358277321106[52] = 0.0;
   out_6874923358277321106[53] = 0.0;
   out_6874923358277321106[54] = 0.0;
   out_6874923358277321106[55] = 0.0;
   out_6874923358277321106[56] = 0.0;
   out_6874923358277321106[57] = 1.0;
   out_6874923358277321106[58] = 0.0;
   out_6874923358277321106[59] = 0.0;
   out_6874923358277321106[60] = 0.0;
   out_6874923358277321106[61] = 0.0;
   out_6874923358277321106[62] = 0.0;
   out_6874923358277321106[63] = 0.0;
   out_6874923358277321106[64] = 0.0;
   out_6874923358277321106[65] = 0.0;
   out_6874923358277321106[66] = 0.0;
   out_6874923358277321106[67] = 0.0;
   out_6874923358277321106[68] = 0.0;
   out_6874923358277321106[69] = 0.0;
   out_6874923358277321106[70] = 0.0;
   out_6874923358277321106[71] = 0.0;
   out_6874923358277321106[72] = 0.0;
   out_6874923358277321106[73] = 0.0;
   out_6874923358277321106[74] = 0.0;
   out_6874923358277321106[75] = 0.0;
   out_6874923358277321106[76] = 1.0;
   out_6874923358277321106[77] = 0.0;
   out_6874923358277321106[78] = 0.0;
   out_6874923358277321106[79] = 0.0;
   out_6874923358277321106[80] = 0.0;
   out_6874923358277321106[81] = 0.0;
   out_6874923358277321106[82] = 0.0;
   out_6874923358277321106[83] = 0.0;
   out_6874923358277321106[84] = 0.0;
   out_6874923358277321106[85] = 0.0;
   out_6874923358277321106[86] = 0.0;
   out_6874923358277321106[87] = 0.0;
   out_6874923358277321106[88] = 0.0;
   out_6874923358277321106[89] = 0.0;
   out_6874923358277321106[90] = 0.0;
   out_6874923358277321106[91] = 0.0;
   out_6874923358277321106[92] = 0.0;
   out_6874923358277321106[93] = 0.0;
   out_6874923358277321106[94] = 0.0;
   out_6874923358277321106[95] = 1.0;
   out_6874923358277321106[96] = 0.0;
   out_6874923358277321106[97] = 0.0;
   out_6874923358277321106[98] = 0.0;
   out_6874923358277321106[99] = 0.0;
   out_6874923358277321106[100] = 0.0;
   out_6874923358277321106[101] = 0.0;
   out_6874923358277321106[102] = 0.0;
   out_6874923358277321106[103] = 0.0;
   out_6874923358277321106[104] = 0.0;
   out_6874923358277321106[105] = 0.0;
   out_6874923358277321106[106] = 0.0;
   out_6874923358277321106[107] = 0.0;
   out_6874923358277321106[108] = 0.0;
   out_6874923358277321106[109] = 0.0;
   out_6874923358277321106[110] = 0.0;
   out_6874923358277321106[111] = 0.0;
   out_6874923358277321106[112] = 0.0;
   out_6874923358277321106[113] = 0.0;
   out_6874923358277321106[114] = 1.0;
   out_6874923358277321106[115] = 0.0;
   out_6874923358277321106[116] = 0.0;
   out_6874923358277321106[117] = 0.0;
   out_6874923358277321106[118] = 0.0;
   out_6874923358277321106[119] = 0.0;
   out_6874923358277321106[120] = 0.0;
   out_6874923358277321106[121] = 0.0;
   out_6874923358277321106[122] = 0.0;
   out_6874923358277321106[123] = 0.0;
   out_6874923358277321106[124] = 0.0;
   out_6874923358277321106[125] = 0.0;
   out_6874923358277321106[126] = 0.0;
   out_6874923358277321106[127] = 0.0;
   out_6874923358277321106[128] = 0.0;
   out_6874923358277321106[129] = 0.0;
   out_6874923358277321106[130] = 0.0;
   out_6874923358277321106[131] = 0.0;
   out_6874923358277321106[132] = 0.0;
   out_6874923358277321106[133] = 1.0;
   out_6874923358277321106[134] = 0.0;
   out_6874923358277321106[135] = 0.0;
   out_6874923358277321106[136] = 0.0;
   out_6874923358277321106[137] = 0.0;
   out_6874923358277321106[138] = 0.0;
   out_6874923358277321106[139] = 0.0;
   out_6874923358277321106[140] = 0.0;
   out_6874923358277321106[141] = 0.0;
   out_6874923358277321106[142] = 0.0;
   out_6874923358277321106[143] = 0.0;
   out_6874923358277321106[144] = 0.0;
   out_6874923358277321106[145] = 0.0;
   out_6874923358277321106[146] = 0.0;
   out_6874923358277321106[147] = 0.0;
   out_6874923358277321106[148] = 0.0;
   out_6874923358277321106[149] = 0.0;
   out_6874923358277321106[150] = 0.0;
   out_6874923358277321106[151] = 0.0;
   out_6874923358277321106[152] = 1.0;
   out_6874923358277321106[153] = 0.0;
   out_6874923358277321106[154] = 0.0;
   out_6874923358277321106[155] = 0.0;
   out_6874923358277321106[156] = 0.0;
   out_6874923358277321106[157] = 0.0;
   out_6874923358277321106[158] = 0.0;
   out_6874923358277321106[159] = 0.0;
   out_6874923358277321106[160] = 0.0;
   out_6874923358277321106[161] = 0.0;
   out_6874923358277321106[162] = 0.0;
   out_6874923358277321106[163] = 0.0;
   out_6874923358277321106[164] = 0.0;
   out_6874923358277321106[165] = 0.0;
   out_6874923358277321106[166] = 0.0;
   out_6874923358277321106[167] = 0.0;
   out_6874923358277321106[168] = 0.0;
   out_6874923358277321106[169] = 0.0;
   out_6874923358277321106[170] = 0.0;
   out_6874923358277321106[171] = 1.0;
   out_6874923358277321106[172] = 0.0;
   out_6874923358277321106[173] = 0.0;
   out_6874923358277321106[174] = 0.0;
   out_6874923358277321106[175] = 0.0;
   out_6874923358277321106[176] = 0.0;
   out_6874923358277321106[177] = 0.0;
   out_6874923358277321106[178] = 0.0;
   out_6874923358277321106[179] = 0.0;
   out_6874923358277321106[180] = 0.0;
   out_6874923358277321106[181] = 0.0;
   out_6874923358277321106[182] = 0.0;
   out_6874923358277321106[183] = 0.0;
   out_6874923358277321106[184] = 0.0;
   out_6874923358277321106[185] = 0.0;
   out_6874923358277321106[186] = 0.0;
   out_6874923358277321106[187] = 0.0;
   out_6874923358277321106[188] = 0.0;
   out_6874923358277321106[189] = 0.0;
   out_6874923358277321106[190] = 1.0;
   out_6874923358277321106[191] = 0.0;
   out_6874923358277321106[192] = 0.0;
   out_6874923358277321106[193] = 0.0;
   out_6874923358277321106[194] = 0.0;
   out_6874923358277321106[195] = 0.0;
   out_6874923358277321106[196] = 0.0;
   out_6874923358277321106[197] = 0.0;
   out_6874923358277321106[198] = 0.0;
   out_6874923358277321106[199] = 0.0;
   out_6874923358277321106[200] = 0.0;
   out_6874923358277321106[201] = 0.0;
   out_6874923358277321106[202] = 0.0;
   out_6874923358277321106[203] = 0.0;
   out_6874923358277321106[204] = 0.0;
   out_6874923358277321106[205] = 0.0;
   out_6874923358277321106[206] = 0.0;
   out_6874923358277321106[207] = 0.0;
   out_6874923358277321106[208] = 0.0;
   out_6874923358277321106[209] = 1.0;
   out_6874923358277321106[210] = 0.0;
   out_6874923358277321106[211] = 0.0;
   out_6874923358277321106[212] = 0.0;
   out_6874923358277321106[213] = 0.0;
   out_6874923358277321106[214] = 0.0;
   out_6874923358277321106[215] = 0.0;
   out_6874923358277321106[216] = 0.0;
   out_6874923358277321106[217] = 0.0;
   out_6874923358277321106[218] = 0.0;
   out_6874923358277321106[219] = 0.0;
   out_6874923358277321106[220] = 0.0;
   out_6874923358277321106[221] = 0.0;
   out_6874923358277321106[222] = 0.0;
   out_6874923358277321106[223] = 0.0;
   out_6874923358277321106[224] = 0.0;
   out_6874923358277321106[225] = 0.0;
   out_6874923358277321106[226] = 0.0;
   out_6874923358277321106[227] = 0.0;
   out_6874923358277321106[228] = 1.0;
   out_6874923358277321106[229] = 0.0;
   out_6874923358277321106[230] = 0.0;
   out_6874923358277321106[231] = 0.0;
   out_6874923358277321106[232] = 0.0;
   out_6874923358277321106[233] = 0.0;
   out_6874923358277321106[234] = 0.0;
   out_6874923358277321106[235] = 0.0;
   out_6874923358277321106[236] = 0.0;
   out_6874923358277321106[237] = 0.0;
   out_6874923358277321106[238] = 0.0;
   out_6874923358277321106[239] = 0.0;
   out_6874923358277321106[240] = 0.0;
   out_6874923358277321106[241] = 0.0;
   out_6874923358277321106[242] = 0.0;
   out_6874923358277321106[243] = 0.0;
   out_6874923358277321106[244] = 0.0;
   out_6874923358277321106[245] = 0.0;
   out_6874923358277321106[246] = 0.0;
   out_6874923358277321106[247] = 1.0;
   out_6874923358277321106[248] = 0.0;
   out_6874923358277321106[249] = 0.0;
   out_6874923358277321106[250] = 0.0;
   out_6874923358277321106[251] = 0.0;
   out_6874923358277321106[252] = 0.0;
   out_6874923358277321106[253] = 0.0;
   out_6874923358277321106[254] = 0.0;
   out_6874923358277321106[255] = 0.0;
   out_6874923358277321106[256] = 0.0;
   out_6874923358277321106[257] = 0.0;
   out_6874923358277321106[258] = 0.0;
   out_6874923358277321106[259] = 0.0;
   out_6874923358277321106[260] = 0.0;
   out_6874923358277321106[261] = 0.0;
   out_6874923358277321106[262] = 0.0;
   out_6874923358277321106[263] = 0.0;
   out_6874923358277321106[264] = 0.0;
   out_6874923358277321106[265] = 0.0;
   out_6874923358277321106[266] = 1.0;
   out_6874923358277321106[267] = 0.0;
   out_6874923358277321106[268] = 0.0;
   out_6874923358277321106[269] = 0.0;
   out_6874923358277321106[270] = 0.0;
   out_6874923358277321106[271] = 0.0;
   out_6874923358277321106[272] = 0.0;
   out_6874923358277321106[273] = 0.0;
   out_6874923358277321106[274] = 0.0;
   out_6874923358277321106[275] = 0.0;
   out_6874923358277321106[276] = 0.0;
   out_6874923358277321106[277] = 0.0;
   out_6874923358277321106[278] = 0.0;
   out_6874923358277321106[279] = 0.0;
   out_6874923358277321106[280] = 0.0;
   out_6874923358277321106[281] = 0.0;
   out_6874923358277321106[282] = 0.0;
   out_6874923358277321106[283] = 0.0;
   out_6874923358277321106[284] = 0.0;
   out_6874923358277321106[285] = 1.0;
   out_6874923358277321106[286] = 0.0;
   out_6874923358277321106[287] = 0.0;
   out_6874923358277321106[288] = 0.0;
   out_6874923358277321106[289] = 0.0;
   out_6874923358277321106[290] = 0.0;
   out_6874923358277321106[291] = 0.0;
   out_6874923358277321106[292] = 0.0;
   out_6874923358277321106[293] = 0.0;
   out_6874923358277321106[294] = 0.0;
   out_6874923358277321106[295] = 0.0;
   out_6874923358277321106[296] = 0.0;
   out_6874923358277321106[297] = 0.0;
   out_6874923358277321106[298] = 0.0;
   out_6874923358277321106[299] = 0.0;
   out_6874923358277321106[300] = 0.0;
   out_6874923358277321106[301] = 0.0;
   out_6874923358277321106[302] = 0.0;
   out_6874923358277321106[303] = 0.0;
   out_6874923358277321106[304] = 1.0;
   out_6874923358277321106[305] = 0.0;
   out_6874923358277321106[306] = 0.0;
   out_6874923358277321106[307] = 0.0;
   out_6874923358277321106[308] = 0.0;
   out_6874923358277321106[309] = 0.0;
   out_6874923358277321106[310] = 0.0;
   out_6874923358277321106[311] = 0.0;
   out_6874923358277321106[312] = 0.0;
   out_6874923358277321106[313] = 0.0;
   out_6874923358277321106[314] = 0.0;
   out_6874923358277321106[315] = 0.0;
   out_6874923358277321106[316] = 0.0;
   out_6874923358277321106[317] = 0.0;
   out_6874923358277321106[318] = 0.0;
   out_6874923358277321106[319] = 0.0;
   out_6874923358277321106[320] = 0.0;
   out_6874923358277321106[321] = 0.0;
   out_6874923358277321106[322] = 0.0;
   out_6874923358277321106[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_8068955196321585335) {
   out_8068955196321585335[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_8068955196321585335[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_8068955196321585335[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_8068955196321585335[3] = dt*state[12] + state[3];
   out_8068955196321585335[4] = dt*state[13] + state[4];
   out_8068955196321585335[5] = dt*state[14] + state[5];
   out_8068955196321585335[6] = state[6];
   out_8068955196321585335[7] = state[7];
   out_8068955196321585335[8] = state[8];
   out_8068955196321585335[9] = state[9];
   out_8068955196321585335[10] = state[10];
   out_8068955196321585335[11] = state[11];
   out_8068955196321585335[12] = state[12];
   out_8068955196321585335[13] = state[13];
   out_8068955196321585335[14] = state[14];
   out_8068955196321585335[15] = state[15];
   out_8068955196321585335[16] = state[16];
   out_8068955196321585335[17] = state[17];
}
void F_fun(double *state, double dt, double *out_3658489970732933497) {
   out_3658489970732933497[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3658489970732933497[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3658489970732933497[2] = 0;
   out_3658489970732933497[3] = 0;
   out_3658489970732933497[4] = 0;
   out_3658489970732933497[5] = 0;
   out_3658489970732933497[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3658489970732933497[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3658489970732933497[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3658489970732933497[9] = 0;
   out_3658489970732933497[10] = 0;
   out_3658489970732933497[11] = 0;
   out_3658489970732933497[12] = 0;
   out_3658489970732933497[13] = 0;
   out_3658489970732933497[14] = 0;
   out_3658489970732933497[15] = 0;
   out_3658489970732933497[16] = 0;
   out_3658489970732933497[17] = 0;
   out_3658489970732933497[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_3658489970732933497[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_3658489970732933497[20] = 0;
   out_3658489970732933497[21] = 0;
   out_3658489970732933497[22] = 0;
   out_3658489970732933497[23] = 0;
   out_3658489970732933497[24] = 0;
   out_3658489970732933497[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_3658489970732933497[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_3658489970732933497[27] = 0;
   out_3658489970732933497[28] = 0;
   out_3658489970732933497[29] = 0;
   out_3658489970732933497[30] = 0;
   out_3658489970732933497[31] = 0;
   out_3658489970732933497[32] = 0;
   out_3658489970732933497[33] = 0;
   out_3658489970732933497[34] = 0;
   out_3658489970732933497[35] = 0;
   out_3658489970732933497[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3658489970732933497[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3658489970732933497[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3658489970732933497[39] = 0;
   out_3658489970732933497[40] = 0;
   out_3658489970732933497[41] = 0;
   out_3658489970732933497[42] = 0;
   out_3658489970732933497[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3658489970732933497[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3658489970732933497[45] = 0;
   out_3658489970732933497[46] = 0;
   out_3658489970732933497[47] = 0;
   out_3658489970732933497[48] = 0;
   out_3658489970732933497[49] = 0;
   out_3658489970732933497[50] = 0;
   out_3658489970732933497[51] = 0;
   out_3658489970732933497[52] = 0;
   out_3658489970732933497[53] = 0;
   out_3658489970732933497[54] = 0;
   out_3658489970732933497[55] = 0;
   out_3658489970732933497[56] = 0;
   out_3658489970732933497[57] = 1;
   out_3658489970732933497[58] = 0;
   out_3658489970732933497[59] = 0;
   out_3658489970732933497[60] = 0;
   out_3658489970732933497[61] = 0;
   out_3658489970732933497[62] = 0;
   out_3658489970732933497[63] = 0;
   out_3658489970732933497[64] = 0;
   out_3658489970732933497[65] = 0;
   out_3658489970732933497[66] = dt;
   out_3658489970732933497[67] = 0;
   out_3658489970732933497[68] = 0;
   out_3658489970732933497[69] = 0;
   out_3658489970732933497[70] = 0;
   out_3658489970732933497[71] = 0;
   out_3658489970732933497[72] = 0;
   out_3658489970732933497[73] = 0;
   out_3658489970732933497[74] = 0;
   out_3658489970732933497[75] = 0;
   out_3658489970732933497[76] = 1;
   out_3658489970732933497[77] = 0;
   out_3658489970732933497[78] = 0;
   out_3658489970732933497[79] = 0;
   out_3658489970732933497[80] = 0;
   out_3658489970732933497[81] = 0;
   out_3658489970732933497[82] = 0;
   out_3658489970732933497[83] = 0;
   out_3658489970732933497[84] = 0;
   out_3658489970732933497[85] = dt;
   out_3658489970732933497[86] = 0;
   out_3658489970732933497[87] = 0;
   out_3658489970732933497[88] = 0;
   out_3658489970732933497[89] = 0;
   out_3658489970732933497[90] = 0;
   out_3658489970732933497[91] = 0;
   out_3658489970732933497[92] = 0;
   out_3658489970732933497[93] = 0;
   out_3658489970732933497[94] = 0;
   out_3658489970732933497[95] = 1;
   out_3658489970732933497[96] = 0;
   out_3658489970732933497[97] = 0;
   out_3658489970732933497[98] = 0;
   out_3658489970732933497[99] = 0;
   out_3658489970732933497[100] = 0;
   out_3658489970732933497[101] = 0;
   out_3658489970732933497[102] = 0;
   out_3658489970732933497[103] = 0;
   out_3658489970732933497[104] = dt;
   out_3658489970732933497[105] = 0;
   out_3658489970732933497[106] = 0;
   out_3658489970732933497[107] = 0;
   out_3658489970732933497[108] = 0;
   out_3658489970732933497[109] = 0;
   out_3658489970732933497[110] = 0;
   out_3658489970732933497[111] = 0;
   out_3658489970732933497[112] = 0;
   out_3658489970732933497[113] = 0;
   out_3658489970732933497[114] = 1;
   out_3658489970732933497[115] = 0;
   out_3658489970732933497[116] = 0;
   out_3658489970732933497[117] = 0;
   out_3658489970732933497[118] = 0;
   out_3658489970732933497[119] = 0;
   out_3658489970732933497[120] = 0;
   out_3658489970732933497[121] = 0;
   out_3658489970732933497[122] = 0;
   out_3658489970732933497[123] = 0;
   out_3658489970732933497[124] = 0;
   out_3658489970732933497[125] = 0;
   out_3658489970732933497[126] = 0;
   out_3658489970732933497[127] = 0;
   out_3658489970732933497[128] = 0;
   out_3658489970732933497[129] = 0;
   out_3658489970732933497[130] = 0;
   out_3658489970732933497[131] = 0;
   out_3658489970732933497[132] = 0;
   out_3658489970732933497[133] = 1;
   out_3658489970732933497[134] = 0;
   out_3658489970732933497[135] = 0;
   out_3658489970732933497[136] = 0;
   out_3658489970732933497[137] = 0;
   out_3658489970732933497[138] = 0;
   out_3658489970732933497[139] = 0;
   out_3658489970732933497[140] = 0;
   out_3658489970732933497[141] = 0;
   out_3658489970732933497[142] = 0;
   out_3658489970732933497[143] = 0;
   out_3658489970732933497[144] = 0;
   out_3658489970732933497[145] = 0;
   out_3658489970732933497[146] = 0;
   out_3658489970732933497[147] = 0;
   out_3658489970732933497[148] = 0;
   out_3658489970732933497[149] = 0;
   out_3658489970732933497[150] = 0;
   out_3658489970732933497[151] = 0;
   out_3658489970732933497[152] = 1;
   out_3658489970732933497[153] = 0;
   out_3658489970732933497[154] = 0;
   out_3658489970732933497[155] = 0;
   out_3658489970732933497[156] = 0;
   out_3658489970732933497[157] = 0;
   out_3658489970732933497[158] = 0;
   out_3658489970732933497[159] = 0;
   out_3658489970732933497[160] = 0;
   out_3658489970732933497[161] = 0;
   out_3658489970732933497[162] = 0;
   out_3658489970732933497[163] = 0;
   out_3658489970732933497[164] = 0;
   out_3658489970732933497[165] = 0;
   out_3658489970732933497[166] = 0;
   out_3658489970732933497[167] = 0;
   out_3658489970732933497[168] = 0;
   out_3658489970732933497[169] = 0;
   out_3658489970732933497[170] = 0;
   out_3658489970732933497[171] = 1;
   out_3658489970732933497[172] = 0;
   out_3658489970732933497[173] = 0;
   out_3658489970732933497[174] = 0;
   out_3658489970732933497[175] = 0;
   out_3658489970732933497[176] = 0;
   out_3658489970732933497[177] = 0;
   out_3658489970732933497[178] = 0;
   out_3658489970732933497[179] = 0;
   out_3658489970732933497[180] = 0;
   out_3658489970732933497[181] = 0;
   out_3658489970732933497[182] = 0;
   out_3658489970732933497[183] = 0;
   out_3658489970732933497[184] = 0;
   out_3658489970732933497[185] = 0;
   out_3658489970732933497[186] = 0;
   out_3658489970732933497[187] = 0;
   out_3658489970732933497[188] = 0;
   out_3658489970732933497[189] = 0;
   out_3658489970732933497[190] = 1;
   out_3658489970732933497[191] = 0;
   out_3658489970732933497[192] = 0;
   out_3658489970732933497[193] = 0;
   out_3658489970732933497[194] = 0;
   out_3658489970732933497[195] = 0;
   out_3658489970732933497[196] = 0;
   out_3658489970732933497[197] = 0;
   out_3658489970732933497[198] = 0;
   out_3658489970732933497[199] = 0;
   out_3658489970732933497[200] = 0;
   out_3658489970732933497[201] = 0;
   out_3658489970732933497[202] = 0;
   out_3658489970732933497[203] = 0;
   out_3658489970732933497[204] = 0;
   out_3658489970732933497[205] = 0;
   out_3658489970732933497[206] = 0;
   out_3658489970732933497[207] = 0;
   out_3658489970732933497[208] = 0;
   out_3658489970732933497[209] = 1;
   out_3658489970732933497[210] = 0;
   out_3658489970732933497[211] = 0;
   out_3658489970732933497[212] = 0;
   out_3658489970732933497[213] = 0;
   out_3658489970732933497[214] = 0;
   out_3658489970732933497[215] = 0;
   out_3658489970732933497[216] = 0;
   out_3658489970732933497[217] = 0;
   out_3658489970732933497[218] = 0;
   out_3658489970732933497[219] = 0;
   out_3658489970732933497[220] = 0;
   out_3658489970732933497[221] = 0;
   out_3658489970732933497[222] = 0;
   out_3658489970732933497[223] = 0;
   out_3658489970732933497[224] = 0;
   out_3658489970732933497[225] = 0;
   out_3658489970732933497[226] = 0;
   out_3658489970732933497[227] = 0;
   out_3658489970732933497[228] = 1;
   out_3658489970732933497[229] = 0;
   out_3658489970732933497[230] = 0;
   out_3658489970732933497[231] = 0;
   out_3658489970732933497[232] = 0;
   out_3658489970732933497[233] = 0;
   out_3658489970732933497[234] = 0;
   out_3658489970732933497[235] = 0;
   out_3658489970732933497[236] = 0;
   out_3658489970732933497[237] = 0;
   out_3658489970732933497[238] = 0;
   out_3658489970732933497[239] = 0;
   out_3658489970732933497[240] = 0;
   out_3658489970732933497[241] = 0;
   out_3658489970732933497[242] = 0;
   out_3658489970732933497[243] = 0;
   out_3658489970732933497[244] = 0;
   out_3658489970732933497[245] = 0;
   out_3658489970732933497[246] = 0;
   out_3658489970732933497[247] = 1;
   out_3658489970732933497[248] = 0;
   out_3658489970732933497[249] = 0;
   out_3658489970732933497[250] = 0;
   out_3658489970732933497[251] = 0;
   out_3658489970732933497[252] = 0;
   out_3658489970732933497[253] = 0;
   out_3658489970732933497[254] = 0;
   out_3658489970732933497[255] = 0;
   out_3658489970732933497[256] = 0;
   out_3658489970732933497[257] = 0;
   out_3658489970732933497[258] = 0;
   out_3658489970732933497[259] = 0;
   out_3658489970732933497[260] = 0;
   out_3658489970732933497[261] = 0;
   out_3658489970732933497[262] = 0;
   out_3658489970732933497[263] = 0;
   out_3658489970732933497[264] = 0;
   out_3658489970732933497[265] = 0;
   out_3658489970732933497[266] = 1;
   out_3658489970732933497[267] = 0;
   out_3658489970732933497[268] = 0;
   out_3658489970732933497[269] = 0;
   out_3658489970732933497[270] = 0;
   out_3658489970732933497[271] = 0;
   out_3658489970732933497[272] = 0;
   out_3658489970732933497[273] = 0;
   out_3658489970732933497[274] = 0;
   out_3658489970732933497[275] = 0;
   out_3658489970732933497[276] = 0;
   out_3658489970732933497[277] = 0;
   out_3658489970732933497[278] = 0;
   out_3658489970732933497[279] = 0;
   out_3658489970732933497[280] = 0;
   out_3658489970732933497[281] = 0;
   out_3658489970732933497[282] = 0;
   out_3658489970732933497[283] = 0;
   out_3658489970732933497[284] = 0;
   out_3658489970732933497[285] = 1;
   out_3658489970732933497[286] = 0;
   out_3658489970732933497[287] = 0;
   out_3658489970732933497[288] = 0;
   out_3658489970732933497[289] = 0;
   out_3658489970732933497[290] = 0;
   out_3658489970732933497[291] = 0;
   out_3658489970732933497[292] = 0;
   out_3658489970732933497[293] = 0;
   out_3658489970732933497[294] = 0;
   out_3658489970732933497[295] = 0;
   out_3658489970732933497[296] = 0;
   out_3658489970732933497[297] = 0;
   out_3658489970732933497[298] = 0;
   out_3658489970732933497[299] = 0;
   out_3658489970732933497[300] = 0;
   out_3658489970732933497[301] = 0;
   out_3658489970732933497[302] = 0;
   out_3658489970732933497[303] = 0;
   out_3658489970732933497[304] = 1;
   out_3658489970732933497[305] = 0;
   out_3658489970732933497[306] = 0;
   out_3658489970732933497[307] = 0;
   out_3658489970732933497[308] = 0;
   out_3658489970732933497[309] = 0;
   out_3658489970732933497[310] = 0;
   out_3658489970732933497[311] = 0;
   out_3658489970732933497[312] = 0;
   out_3658489970732933497[313] = 0;
   out_3658489970732933497[314] = 0;
   out_3658489970732933497[315] = 0;
   out_3658489970732933497[316] = 0;
   out_3658489970732933497[317] = 0;
   out_3658489970732933497[318] = 0;
   out_3658489970732933497[319] = 0;
   out_3658489970732933497[320] = 0;
   out_3658489970732933497[321] = 0;
   out_3658489970732933497[322] = 0;
   out_3658489970732933497[323] = 1;
}
void h_4(double *state, double *unused, double *out_2392770635704239492) {
   out_2392770635704239492[0] = state[6] + state[9];
   out_2392770635704239492[1] = state[7] + state[10];
   out_2392770635704239492[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_9041655418725877832) {
   out_9041655418725877832[0] = 0;
   out_9041655418725877832[1] = 0;
   out_9041655418725877832[2] = 0;
   out_9041655418725877832[3] = 0;
   out_9041655418725877832[4] = 0;
   out_9041655418725877832[5] = 0;
   out_9041655418725877832[6] = 1;
   out_9041655418725877832[7] = 0;
   out_9041655418725877832[8] = 0;
   out_9041655418725877832[9] = 1;
   out_9041655418725877832[10] = 0;
   out_9041655418725877832[11] = 0;
   out_9041655418725877832[12] = 0;
   out_9041655418725877832[13] = 0;
   out_9041655418725877832[14] = 0;
   out_9041655418725877832[15] = 0;
   out_9041655418725877832[16] = 0;
   out_9041655418725877832[17] = 0;
   out_9041655418725877832[18] = 0;
   out_9041655418725877832[19] = 0;
   out_9041655418725877832[20] = 0;
   out_9041655418725877832[21] = 0;
   out_9041655418725877832[22] = 0;
   out_9041655418725877832[23] = 0;
   out_9041655418725877832[24] = 0;
   out_9041655418725877832[25] = 1;
   out_9041655418725877832[26] = 0;
   out_9041655418725877832[27] = 0;
   out_9041655418725877832[28] = 1;
   out_9041655418725877832[29] = 0;
   out_9041655418725877832[30] = 0;
   out_9041655418725877832[31] = 0;
   out_9041655418725877832[32] = 0;
   out_9041655418725877832[33] = 0;
   out_9041655418725877832[34] = 0;
   out_9041655418725877832[35] = 0;
   out_9041655418725877832[36] = 0;
   out_9041655418725877832[37] = 0;
   out_9041655418725877832[38] = 0;
   out_9041655418725877832[39] = 0;
   out_9041655418725877832[40] = 0;
   out_9041655418725877832[41] = 0;
   out_9041655418725877832[42] = 0;
   out_9041655418725877832[43] = 0;
   out_9041655418725877832[44] = 1;
   out_9041655418725877832[45] = 0;
   out_9041655418725877832[46] = 0;
   out_9041655418725877832[47] = 1;
   out_9041655418725877832[48] = 0;
   out_9041655418725877832[49] = 0;
   out_9041655418725877832[50] = 0;
   out_9041655418725877832[51] = 0;
   out_9041655418725877832[52] = 0;
   out_9041655418725877832[53] = 0;
}
void h_10(double *state, double *unused, double *out_4014692542722534827) {
   out_4014692542722534827[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_4014692542722534827[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_4014692542722534827[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_5600969674971338090) {
   out_5600969674971338090[0] = 0;
   out_5600969674971338090[1] = 9.8100000000000005*cos(state[1]);
   out_5600969674971338090[2] = 0;
   out_5600969674971338090[3] = 0;
   out_5600969674971338090[4] = -state[8];
   out_5600969674971338090[5] = state[7];
   out_5600969674971338090[6] = 0;
   out_5600969674971338090[7] = state[5];
   out_5600969674971338090[8] = -state[4];
   out_5600969674971338090[9] = 0;
   out_5600969674971338090[10] = 0;
   out_5600969674971338090[11] = 0;
   out_5600969674971338090[12] = 1;
   out_5600969674971338090[13] = 0;
   out_5600969674971338090[14] = 0;
   out_5600969674971338090[15] = 1;
   out_5600969674971338090[16] = 0;
   out_5600969674971338090[17] = 0;
   out_5600969674971338090[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_5600969674971338090[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_5600969674971338090[20] = 0;
   out_5600969674971338090[21] = state[8];
   out_5600969674971338090[22] = 0;
   out_5600969674971338090[23] = -state[6];
   out_5600969674971338090[24] = -state[5];
   out_5600969674971338090[25] = 0;
   out_5600969674971338090[26] = state[3];
   out_5600969674971338090[27] = 0;
   out_5600969674971338090[28] = 0;
   out_5600969674971338090[29] = 0;
   out_5600969674971338090[30] = 0;
   out_5600969674971338090[31] = 1;
   out_5600969674971338090[32] = 0;
   out_5600969674971338090[33] = 0;
   out_5600969674971338090[34] = 1;
   out_5600969674971338090[35] = 0;
   out_5600969674971338090[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_5600969674971338090[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_5600969674971338090[38] = 0;
   out_5600969674971338090[39] = -state[7];
   out_5600969674971338090[40] = state[6];
   out_5600969674971338090[41] = 0;
   out_5600969674971338090[42] = state[4];
   out_5600969674971338090[43] = -state[3];
   out_5600969674971338090[44] = 0;
   out_5600969674971338090[45] = 0;
   out_5600969674971338090[46] = 0;
   out_5600969674971338090[47] = 0;
   out_5600969674971338090[48] = 0;
   out_5600969674971338090[49] = 0;
   out_5600969674971338090[50] = 1;
   out_5600969674971338090[51] = 0;
   out_5600969674971338090[52] = 0;
   out_5600969674971338090[53] = 1;
}
void h_13(double *state, double *unused, double *out_8891684423809293951) {
   out_8891684423809293951[0] = state[3];
   out_8891684423809293951[1] = state[4];
   out_8891684423809293951[2] = state[5];
}
void H_13(double *state, double *unused, double *out_1431024210409176903) {
   out_1431024210409176903[0] = 0;
   out_1431024210409176903[1] = 0;
   out_1431024210409176903[2] = 0;
   out_1431024210409176903[3] = 1;
   out_1431024210409176903[4] = 0;
   out_1431024210409176903[5] = 0;
   out_1431024210409176903[6] = 0;
   out_1431024210409176903[7] = 0;
   out_1431024210409176903[8] = 0;
   out_1431024210409176903[9] = 0;
   out_1431024210409176903[10] = 0;
   out_1431024210409176903[11] = 0;
   out_1431024210409176903[12] = 0;
   out_1431024210409176903[13] = 0;
   out_1431024210409176903[14] = 0;
   out_1431024210409176903[15] = 0;
   out_1431024210409176903[16] = 0;
   out_1431024210409176903[17] = 0;
   out_1431024210409176903[18] = 0;
   out_1431024210409176903[19] = 0;
   out_1431024210409176903[20] = 0;
   out_1431024210409176903[21] = 0;
   out_1431024210409176903[22] = 1;
   out_1431024210409176903[23] = 0;
   out_1431024210409176903[24] = 0;
   out_1431024210409176903[25] = 0;
   out_1431024210409176903[26] = 0;
   out_1431024210409176903[27] = 0;
   out_1431024210409176903[28] = 0;
   out_1431024210409176903[29] = 0;
   out_1431024210409176903[30] = 0;
   out_1431024210409176903[31] = 0;
   out_1431024210409176903[32] = 0;
   out_1431024210409176903[33] = 0;
   out_1431024210409176903[34] = 0;
   out_1431024210409176903[35] = 0;
   out_1431024210409176903[36] = 0;
   out_1431024210409176903[37] = 0;
   out_1431024210409176903[38] = 0;
   out_1431024210409176903[39] = 0;
   out_1431024210409176903[40] = 0;
   out_1431024210409176903[41] = 1;
   out_1431024210409176903[42] = 0;
   out_1431024210409176903[43] = 0;
   out_1431024210409176903[44] = 0;
   out_1431024210409176903[45] = 0;
   out_1431024210409176903[46] = 0;
   out_1431024210409176903[47] = 0;
   out_1431024210409176903[48] = 0;
   out_1431024210409176903[49] = 0;
   out_1431024210409176903[50] = 0;
   out_1431024210409176903[51] = 0;
   out_1431024210409176903[52] = 0;
   out_1431024210409176903[53] = 0;
}
void h_14(double *state, double *unused, double *out_7765404725941455232) {
   out_7765404725941455232[0] = state[6];
   out_7765404725941455232[1] = state[7];
   out_7765404725941455232[2] = state[8];
}
void H_14(double *state, double *unused, double *out_5078414562386393303) {
   out_5078414562386393303[0] = 0;
   out_5078414562386393303[1] = 0;
   out_5078414562386393303[2] = 0;
   out_5078414562386393303[3] = 0;
   out_5078414562386393303[4] = 0;
   out_5078414562386393303[5] = 0;
   out_5078414562386393303[6] = 1;
   out_5078414562386393303[7] = 0;
   out_5078414562386393303[8] = 0;
   out_5078414562386393303[9] = 0;
   out_5078414562386393303[10] = 0;
   out_5078414562386393303[11] = 0;
   out_5078414562386393303[12] = 0;
   out_5078414562386393303[13] = 0;
   out_5078414562386393303[14] = 0;
   out_5078414562386393303[15] = 0;
   out_5078414562386393303[16] = 0;
   out_5078414562386393303[17] = 0;
   out_5078414562386393303[18] = 0;
   out_5078414562386393303[19] = 0;
   out_5078414562386393303[20] = 0;
   out_5078414562386393303[21] = 0;
   out_5078414562386393303[22] = 0;
   out_5078414562386393303[23] = 0;
   out_5078414562386393303[24] = 0;
   out_5078414562386393303[25] = 1;
   out_5078414562386393303[26] = 0;
   out_5078414562386393303[27] = 0;
   out_5078414562386393303[28] = 0;
   out_5078414562386393303[29] = 0;
   out_5078414562386393303[30] = 0;
   out_5078414562386393303[31] = 0;
   out_5078414562386393303[32] = 0;
   out_5078414562386393303[33] = 0;
   out_5078414562386393303[34] = 0;
   out_5078414562386393303[35] = 0;
   out_5078414562386393303[36] = 0;
   out_5078414562386393303[37] = 0;
   out_5078414562386393303[38] = 0;
   out_5078414562386393303[39] = 0;
   out_5078414562386393303[40] = 0;
   out_5078414562386393303[41] = 0;
   out_5078414562386393303[42] = 0;
   out_5078414562386393303[43] = 0;
   out_5078414562386393303[44] = 1;
   out_5078414562386393303[45] = 0;
   out_5078414562386393303[46] = 0;
   out_5078414562386393303[47] = 0;
   out_5078414562386393303[48] = 0;
   out_5078414562386393303[49] = 0;
   out_5078414562386393303[50] = 0;
   out_5078414562386393303[51] = 0;
   out_5078414562386393303[52] = 0;
   out_5078414562386393303[53] = 0;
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
void pose_err_fun(double *nom_x, double *delta_x, double *out_208337839105345599) {
  err_fun(nom_x, delta_x, out_208337839105345599);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_3127409169134821902) {
  inv_err_fun(nom_x, true_x, out_3127409169134821902);
}
void pose_H_mod_fun(double *state, double *out_6874923358277321106) {
  H_mod_fun(state, out_6874923358277321106);
}
void pose_f_fun(double *state, double dt, double *out_8068955196321585335) {
  f_fun(state,  dt, out_8068955196321585335);
}
void pose_F_fun(double *state, double dt, double *out_3658489970732933497) {
  F_fun(state,  dt, out_3658489970732933497);
}
void pose_h_4(double *state, double *unused, double *out_2392770635704239492) {
  h_4(state, unused, out_2392770635704239492);
}
void pose_H_4(double *state, double *unused, double *out_9041655418725877832) {
  H_4(state, unused, out_9041655418725877832);
}
void pose_h_10(double *state, double *unused, double *out_4014692542722534827) {
  h_10(state, unused, out_4014692542722534827);
}
void pose_H_10(double *state, double *unused, double *out_5600969674971338090) {
  H_10(state, unused, out_5600969674971338090);
}
void pose_h_13(double *state, double *unused, double *out_8891684423809293951) {
  h_13(state, unused, out_8891684423809293951);
}
void pose_H_13(double *state, double *unused, double *out_1431024210409176903) {
  H_13(state, unused, out_1431024210409176903);
}
void pose_h_14(double *state, double *unused, double *out_7765404725941455232) {
  h_14(state, unused, out_7765404725941455232);
}
void pose_H_14(double *state, double *unused, double *out_5078414562386393303) {
  H_14(state, unused, out_5078414562386393303);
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
