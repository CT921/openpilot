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
void err_fun(double *nom_x, double *delta_x, double *out_2772731275631960419) {
   out_2772731275631960419[0] = delta_x[0] + nom_x[0];
   out_2772731275631960419[1] = delta_x[1] + nom_x[1];
   out_2772731275631960419[2] = delta_x[2] + nom_x[2];
   out_2772731275631960419[3] = delta_x[3] + nom_x[3];
   out_2772731275631960419[4] = delta_x[4] + nom_x[4];
   out_2772731275631960419[5] = delta_x[5] + nom_x[5];
   out_2772731275631960419[6] = delta_x[6] + nom_x[6];
   out_2772731275631960419[7] = delta_x[7] + nom_x[7];
   out_2772731275631960419[8] = delta_x[8] + nom_x[8];
   out_2772731275631960419[9] = delta_x[9] + nom_x[9];
   out_2772731275631960419[10] = delta_x[10] + nom_x[10];
   out_2772731275631960419[11] = delta_x[11] + nom_x[11];
   out_2772731275631960419[12] = delta_x[12] + nom_x[12];
   out_2772731275631960419[13] = delta_x[13] + nom_x[13];
   out_2772731275631960419[14] = delta_x[14] + nom_x[14];
   out_2772731275631960419[15] = delta_x[15] + nom_x[15];
   out_2772731275631960419[16] = delta_x[16] + nom_x[16];
   out_2772731275631960419[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_3125246308134627117) {
   out_3125246308134627117[0] = -nom_x[0] + true_x[0];
   out_3125246308134627117[1] = -nom_x[1] + true_x[1];
   out_3125246308134627117[2] = -nom_x[2] + true_x[2];
   out_3125246308134627117[3] = -nom_x[3] + true_x[3];
   out_3125246308134627117[4] = -nom_x[4] + true_x[4];
   out_3125246308134627117[5] = -nom_x[5] + true_x[5];
   out_3125246308134627117[6] = -nom_x[6] + true_x[6];
   out_3125246308134627117[7] = -nom_x[7] + true_x[7];
   out_3125246308134627117[8] = -nom_x[8] + true_x[8];
   out_3125246308134627117[9] = -nom_x[9] + true_x[9];
   out_3125246308134627117[10] = -nom_x[10] + true_x[10];
   out_3125246308134627117[11] = -nom_x[11] + true_x[11];
   out_3125246308134627117[12] = -nom_x[12] + true_x[12];
   out_3125246308134627117[13] = -nom_x[13] + true_x[13];
   out_3125246308134627117[14] = -nom_x[14] + true_x[14];
   out_3125246308134627117[15] = -nom_x[15] + true_x[15];
   out_3125246308134627117[16] = -nom_x[16] + true_x[16];
   out_3125246308134627117[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_1911661031840151108) {
   out_1911661031840151108[0] = 1.0;
   out_1911661031840151108[1] = 0.0;
   out_1911661031840151108[2] = 0.0;
   out_1911661031840151108[3] = 0.0;
   out_1911661031840151108[4] = 0.0;
   out_1911661031840151108[5] = 0.0;
   out_1911661031840151108[6] = 0.0;
   out_1911661031840151108[7] = 0.0;
   out_1911661031840151108[8] = 0.0;
   out_1911661031840151108[9] = 0.0;
   out_1911661031840151108[10] = 0.0;
   out_1911661031840151108[11] = 0.0;
   out_1911661031840151108[12] = 0.0;
   out_1911661031840151108[13] = 0.0;
   out_1911661031840151108[14] = 0.0;
   out_1911661031840151108[15] = 0.0;
   out_1911661031840151108[16] = 0.0;
   out_1911661031840151108[17] = 0.0;
   out_1911661031840151108[18] = 0.0;
   out_1911661031840151108[19] = 1.0;
   out_1911661031840151108[20] = 0.0;
   out_1911661031840151108[21] = 0.0;
   out_1911661031840151108[22] = 0.0;
   out_1911661031840151108[23] = 0.0;
   out_1911661031840151108[24] = 0.0;
   out_1911661031840151108[25] = 0.0;
   out_1911661031840151108[26] = 0.0;
   out_1911661031840151108[27] = 0.0;
   out_1911661031840151108[28] = 0.0;
   out_1911661031840151108[29] = 0.0;
   out_1911661031840151108[30] = 0.0;
   out_1911661031840151108[31] = 0.0;
   out_1911661031840151108[32] = 0.0;
   out_1911661031840151108[33] = 0.0;
   out_1911661031840151108[34] = 0.0;
   out_1911661031840151108[35] = 0.0;
   out_1911661031840151108[36] = 0.0;
   out_1911661031840151108[37] = 0.0;
   out_1911661031840151108[38] = 1.0;
   out_1911661031840151108[39] = 0.0;
   out_1911661031840151108[40] = 0.0;
   out_1911661031840151108[41] = 0.0;
   out_1911661031840151108[42] = 0.0;
   out_1911661031840151108[43] = 0.0;
   out_1911661031840151108[44] = 0.0;
   out_1911661031840151108[45] = 0.0;
   out_1911661031840151108[46] = 0.0;
   out_1911661031840151108[47] = 0.0;
   out_1911661031840151108[48] = 0.0;
   out_1911661031840151108[49] = 0.0;
   out_1911661031840151108[50] = 0.0;
   out_1911661031840151108[51] = 0.0;
   out_1911661031840151108[52] = 0.0;
   out_1911661031840151108[53] = 0.0;
   out_1911661031840151108[54] = 0.0;
   out_1911661031840151108[55] = 0.0;
   out_1911661031840151108[56] = 0.0;
   out_1911661031840151108[57] = 1.0;
   out_1911661031840151108[58] = 0.0;
   out_1911661031840151108[59] = 0.0;
   out_1911661031840151108[60] = 0.0;
   out_1911661031840151108[61] = 0.0;
   out_1911661031840151108[62] = 0.0;
   out_1911661031840151108[63] = 0.0;
   out_1911661031840151108[64] = 0.0;
   out_1911661031840151108[65] = 0.0;
   out_1911661031840151108[66] = 0.0;
   out_1911661031840151108[67] = 0.0;
   out_1911661031840151108[68] = 0.0;
   out_1911661031840151108[69] = 0.0;
   out_1911661031840151108[70] = 0.0;
   out_1911661031840151108[71] = 0.0;
   out_1911661031840151108[72] = 0.0;
   out_1911661031840151108[73] = 0.0;
   out_1911661031840151108[74] = 0.0;
   out_1911661031840151108[75] = 0.0;
   out_1911661031840151108[76] = 1.0;
   out_1911661031840151108[77] = 0.0;
   out_1911661031840151108[78] = 0.0;
   out_1911661031840151108[79] = 0.0;
   out_1911661031840151108[80] = 0.0;
   out_1911661031840151108[81] = 0.0;
   out_1911661031840151108[82] = 0.0;
   out_1911661031840151108[83] = 0.0;
   out_1911661031840151108[84] = 0.0;
   out_1911661031840151108[85] = 0.0;
   out_1911661031840151108[86] = 0.0;
   out_1911661031840151108[87] = 0.0;
   out_1911661031840151108[88] = 0.0;
   out_1911661031840151108[89] = 0.0;
   out_1911661031840151108[90] = 0.0;
   out_1911661031840151108[91] = 0.0;
   out_1911661031840151108[92] = 0.0;
   out_1911661031840151108[93] = 0.0;
   out_1911661031840151108[94] = 0.0;
   out_1911661031840151108[95] = 1.0;
   out_1911661031840151108[96] = 0.0;
   out_1911661031840151108[97] = 0.0;
   out_1911661031840151108[98] = 0.0;
   out_1911661031840151108[99] = 0.0;
   out_1911661031840151108[100] = 0.0;
   out_1911661031840151108[101] = 0.0;
   out_1911661031840151108[102] = 0.0;
   out_1911661031840151108[103] = 0.0;
   out_1911661031840151108[104] = 0.0;
   out_1911661031840151108[105] = 0.0;
   out_1911661031840151108[106] = 0.0;
   out_1911661031840151108[107] = 0.0;
   out_1911661031840151108[108] = 0.0;
   out_1911661031840151108[109] = 0.0;
   out_1911661031840151108[110] = 0.0;
   out_1911661031840151108[111] = 0.0;
   out_1911661031840151108[112] = 0.0;
   out_1911661031840151108[113] = 0.0;
   out_1911661031840151108[114] = 1.0;
   out_1911661031840151108[115] = 0.0;
   out_1911661031840151108[116] = 0.0;
   out_1911661031840151108[117] = 0.0;
   out_1911661031840151108[118] = 0.0;
   out_1911661031840151108[119] = 0.0;
   out_1911661031840151108[120] = 0.0;
   out_1911661031840151108[121] = 0.0;
   out_1911661031840151108[122] = 0.0;
   out_1911661031840151108[123] = 0.0;
   out_1911661031840151108[124] = 0.0;
   out_1911661031840151108[125] = 0.0;
   out_1911661031840151108[126] = 0.0;
   out_1911661031840151108[127] = 0.0;
   out_1911661031840151108[128] = 0.0;
   out_1911661031840151108[129] = 0.0;
   out_1911661031840151108[130] = 0.0;
   out_1911661031840151108[131] = 0.0;
   out_1911661031840151108[132] = 0.0;
   out_1911661031840151108[133] = 1.0;
   out_1911661031840151108[134] = 0.0;
   out_1911661031840151108[135] = 0.0;
   out_1911661031840151108[136] = 0.0;
   out_1911661031840151108[137] = 0.0;
   out_1911661031840151108[138] = 0.0;
   out_1911661031840151108[139] = 0.0;
   out_1911661031840151108[140] = 0.0;
   out_1911661031840151108[141] = 0.0;
   out_1911661031840151108[142] = 0.0;
   out_1911661031840151108[143] = 0.0;
   out_1911661031840151108[144] = 0.0;
   out_1911661031840151108[145] = 0.0;
   out_1911661031840151108[146] = 0.0;
   out_1911661031840151108[147] = 0.0;
   out_1911661031840151108[148] = 0.0;
   out_1911661031840151108[149] = 0.0;
   out_1911661031840151108[150] = 0.0;
   out_1911661031840151108[151] = 0.0;
   out_1911661031840151108[152] = 1.0;
   out_1911661031840151108[153] = 0.0;
   out_1911661031840151108[154] = 0.0;
   out_1911661031840151108[155] = 0.0;
   out_1911661031840151108[156] = 0.0;
   out_1911661031840151108[157] = 0.0;
   out_1911661031840151108[158] = 0.0;
   out_1911661031840151108[159] = 0.0;
   out_1911661031840151108[160] = 0.0;
   out_1911661031840151108[161] = 0.0;
   out_1911661031840151108[162] = 0.0;
   out_1911661031840151108[163] = 0.0;
   out_1911661031840151108[164] = 0.0;
   out_1911661031840151108[165] = 0.0;
   out_1911661031840151108[166] = 0.0;
   out_1911661031840151108[167] = 0.0;
   out_1911661031840151108[168] = 0.0;
   out_1911661031840151108[169] = 0.0;
   out_1911661031840151108[170] = 0.0;
   out_1911661031840151108[171] = 1.0;
   out_1911661031840151108[172] = 0.0;
   out_1911661031840151108[173] = 0.0;
   out_1911661031840151108[174] = 0.0;
   out_1911661031840151108[175] = 0.0;
   out_1911661031840151108[176] = 0.0;
   out_1911661031840151108[177] = 0.0;
   out_1911661031840151108[178] = 0.0;
   out_1911661031840151108[179] = 0.0;
   out_1911661031840151108[180] = 0.0;
   out_1911661031840151108[181] = 0.0;
   out_1911661031840151108[182] = 0.0;
   out_1911661031840151108[183] = 0.0;
   out_1911661031840151108[184] = 0.0;
   out_1911661031840151108[185] = 0.0;
   out_1911661031840151108[186] = 0.0;
   out_1911661031840151108[187] = 0.0;
   out_1911661031840151108[188] = 0.0;
   out_1911661031840151108[189] = 0.0;
   out_1911661031840151108[190] = 1.0;
   out_1911661031840151108[191] = 0.0;
   out_1911661031840151108[192] = 0.0;
   out_1911661031840151108[193] = 0.0;
   out_1911661031840151108[194] = 0.0;
   out_1911661031840151108[195] = 0.0;
   out_1911661031840151108[196] = 0.0;
   out_1911661031840151108[197] = 0.0;
   out_1911661031840151108[198] = 0.0;
   out_1911661031840151108[199] = 0.0;
   out_1911661031840151108[200] = 0.0;
   out_1911661031840151108[201] = 0.0;
   out_1911661031840151108[202] = 0.0;
   out_1911661031840151108[203] = 0.0;
   out_1911661031840151108[204] = 0.0;
   out_1911661031840151108[205] = 0.0;
   out_1911661031840151108[206] = 0.0;
   out_1911661031840151108[207] = 0.0;
   out_1911661031840151108[208] = 0.0;
   out_1911661031840151108[209] = 1.0;
   out_1911661031840151108[210] = 0.0;
   out_1911661031840151108[211] = 0.0;
   out_1911661031840151108[212] = 0.0;
   out_1911661031840151108[213] = 0.0;
   out_1911661031840151108[214] = 0.0;
   out_1911661031840151108[215] = 0.0;
   out_1911661031840151108[216] = 0.0;
   out_1911661031840151108[217] = 0.0;
   out_1911661031840151108[218] = 0.0;
   out_1911661031840151108[219] = 0.0;
   out_1911661031840151108[220] = 0.0;
   out_1911661031840151108[221] = 0.0;
   out_1911661031840151108[222] = 0.0;
   out_1911661031840151108[223] = 0.0;
   out_1911661031840151108[224] = 0.0;
   out_1911661031840151108[225] = 0.0;
   out_1911661031840151108[226] = 0.0;
   out_1911661031840151108[227] = 0.0;
   out_1911661031840151108[228] = 1.0;
   out_1911661031840151108[229] = 0.0;
   out_1911661031840151108[230] = 0.0;
   out_1911661031840151108[231] = 0.0;
   out_1911661031840151108[232] = 0.0;
   out_1911661031840151108[233] = 0.0;
   out_1911661031840151108[234] = 0.0;
   out_1911661031840151108[235] = 0.0;
   out_1911661031840151108[236] = 0.0;
   out_1911661031840151108[237] = 0.0;
   out_1911661031840151108[238] = 0.0;
   out_1911661031840151108[239] = 0.0;
   out_1911661031840151108[240] = 0.0;
   out_1911661031840151108[241] = 0.0;
   out_1911661031840151108[242] = 0.0;
   out_1911661031840151108[243] = 0.0;
   out_1911661031840151108[244] = 0.0;
   out_1911661031840151108[245] = 0.0;
   out_1911661031840151108[246] = 0.0;
   out_1911661031840151108[247] = 1.0;
   out_1911661031840151108[248] = 0.0;
   out_1911661031840151108[249] = 0.0;
   out_1911661031840151108[250] = 0.0;
   out_1911661031840151108[251] = 0.0;
   out_1911661031840151108[252] = 0.0;
   out_1911661031840151108[253] = 0.0;
   out_1911661031840151108[254] = 0.0;
   out_1911661031840151108[255] = 0.0;
   out_1911661031840151108[256] = 0.0;
   out_1911661031840151108[257] = 0.0;
   out_1911661031840151108[258] = 0.0;
   out_1911661031840151108[259] = 0.0;
   out_1911661031840151108[260] = 0.0;
   out_1911661031840151108[261] = 0.0;
   out_1911661031840151108[262] = 0.0;
   out_1911661031840151108[263] = 0.0;
   out_1911661031840151108[264] = 0.0;
   out_1911661031840151108[265] = 0.0;
   out_1911661031840151108[266] = 1.0;
   out_1911661031840151108[267] = 0.0;
   out_1911661031840151108[268] = 0.0;
   out_1911661031840151108[269] = 0.0;
   out_1911661031840151108[270] = 0.0;
   out_1911661031840151108[271] = 0.0;
   out_1911661031840151108[272] = 0.0;
   out_1911661031840151108[273] = 0.0;
   out_1911661031840151108[274] = 0.0;
   out_1911661031840151108[275] = 0.0;
   out_1911661031840151108[276] = 0.0;
   out_1911661031840151108[277] = 0.0;
   out_1911661031840151108[278] = 0.0;
   out_1911661031840151108[279] = 0.0;
   out_1911661031840151108[280] = 0.0;
   out_1911661031840151108[281] = 0.0;
   out_1911661031840151108[282] = 0.0;
   out_1911661031840151108[283] = 0.0;
   out_1911661031840151108[284] = 0.0;
   out_1911661031840151108[285] = 1.0;
   out_1911661031840151108[286] = 0.0;
   out_1911661031840151108[287] = 0.0;
   out_1911661031840151108[288] = 0.0;
   out_1911661031840151108[289] = 0.0;
   out_1911661031840151108[290] = 0.0;
   out_1911661031840151108[291] = 0.0;
   out_1911661031840151108[292] = 0.0;
   out_1911661031840151108[293] = 0.0;
   out_1911661031840151108[294] = 0.0;
   out_1911661031840151108[295] = 0.0;
   out_1911661031840151108[296] = 0.0;
   out_1911661031840151108[297] = 0.0;
   out_1911661031840151108[298] = 0.0;
   out_1911661031840151108[299] = 0.0;
   out_1911661031840151108[300] = 0.0;
   out_1911661031840151108[301] = 0.0;
   out_1911661031840151108[302] = 0.0;
   out_1911661031840151108[303] = 0.0;
   out_1911661031840151108[304] = 1.0;
   out_1911661031840151108[305] = 0.0;
   out_1911661031840151108[306] = 0.0;
   out_1911661031840151108[307] = 0.0;
   out_1911661031840151108[308] = 0.0;
   out_1911661031840151108[309] = 0.0;
   out_1911661031840151108[310] = 0.0;
   out_1911661031840151108[311] = 0.0;
   out_1911661031840151108[312] = 0.0;
   out_1911661031840151108[313] = 0.0;
   out_1911661031840151108[314] = 0.0;
   out_1911661031840151108[315] = 0.0;
   out_1911661031840151108[316] = 0.0;
   out_1911661031840151108[317] = 0.0;
   out_1911661031840151108[318] = 0.0;
   out_1911661031840151108[319] = 0.0;
   out_1911661031840151108[320] = 0.0;
   out_1911661031840151108[321] = 0.0;
   out_1911661031840151108[322] = 0.0;
   out_1911661031840151108[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_4746696893564043950) {
   out_4746696893564043950[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_4746696893564043950[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_4746696893564043950[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_4746696893564043950[3] = dt*state[12] + state[3];
   out_4746696893564043950[4] = dt*state[13] + state[4];
   out_4746696893564043950[5] = dt*state[14] + state[5];
   out_4746696893564043950[6] = state[6];
   out_4746696893564043950[7] = state[7];
   out_4746696893564043950[8] = state[8];
   out_4746696893564043950[9] = state[9];
   out_4746696893564043950[10] = state[10];
   out_4746696893564043950[11] = state[11];
   out_4746696893564043950[12] = state[12];
   out_4746696893564043950[13] = state[13];
   out_4746696893564043950[14] = state[14];
   out_4746696893564043950[15] = state[15];
   out_4746696893564043950[16] = state[16];
   out_4746696893564043950[17] = state[17];
}
void F_fun(double *state, double dt, double *out_5611315881967162475) {
   out_5611315881967162475[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5611315881967162475[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5611315881967162475[2] = 0;
   out_5611315881967162475[3] = 0;
   out_5611315881967162475[4] = 0;
   out_5611315881967162475[5] = 0;
   out_5611315881967162475[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5611315881967162475[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5611315881967162475[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5611315881967162475[9] = 0;
   out_5611315881967162475[10] = 0;
   out_5611315881967162475[11] = 0;
   out_5611315881967162475[12] = 0;
   out_5611315881967162475[13] = 0;
   out_5611315881967162475[14] = 0;
   out_5611315881967162475[15] = 0;
   out_5611315881967162475[16] = 0;
   out_5611315881967162475[17] = 0;
   out_5611315881967162475[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_5611315881967162475[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_5611315881967162475[20] = 0;
   out_5611315881967162475[21] = 0;
   out_5611315881967162475[22] = 0;
   out_5611315881967162475[23] = 0;
   out_5611315881967162475[24] = 0;
   out_5611315881967162475[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_5611315881967162475[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_5611315881967162475[27] = 0;
   out_5611315881967162475[28] = 0;
   out_5611315881967162475[29] = 0;
   out_5611315881967162475[30] = 0;
   out_5611315881967162475[31] = 0;
   out_5611315881967162475[32] = 0;
   out_5611315881967162475[33] = 0;
   out_5611315881967162475[34] = 0;
   out_5611315881967162475[35] = 0;
   out_5611315881967162475[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5611315881967162475[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5611315881967162475[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5611315881967162475[39] = 0;
   out_5611315881967162475[40] = 0;
   out_5611315881967162475[41] = 0;
   out_5611315881967162475[42] = 0;
   out_5611315881967162475[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5611315881967162475[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5611315881967162475[45] = 0;
   out_5611315881967162475[46] = 0;
   out_5611315881967162475[47] = 0;
   out_5611315881967162475[48] = 0;
   out_5611315881967162475[49] = 0;
   out_5611315881967162475[50] = 0;
   out_5611315881967162475[51] = 0;
   out_5611315881967162475[52] = 0;
   out_5611315881967162475[53] = 0;
   out_5611315881967162475[54] = 0;
   out_5611315881967162475[55] = 0;
   out_5611315881967162475[56] = 0;
   out_5611315881967162475[57] = 1;
   out_5611315881967162475[58] = 0;
   out_5611315881967162475[59] = 0;
   out_5611315881967162475[60] = 0;
   out_5611315881967162475[61] = 0;
   out_5611315881967162475[62] = 0;
   out_5611315881967162475[63] = 0;
   out_5611315881967162475[64] = 0;
   out_5611315881967162475[65] = 0;
   out_5611315881967162475[66] = dt;
   out_5611315881967162475[67] = 0;
   out_5611315881967162475[68] = 0;
   out_5611315881967162475[69] = 0;
   out_5611315881967162475[70] = 0;
   out_5611315881967162475[71] = 0;
   out_5611315881967162475[72] = 0;
   out_5611315881967162475[73] = 0;
   out_5611315881967162475[74] = 0;
   out_5611315881967162475[75] = 0;
   out_5611315881967162475[76] = 1;
   out_5611315881967162475[77] = 0;
   out_5611315881967162475[78] = 0;
   out_5611315881967162475[79] = 0;
   out_5611315881967162475[80] = 0;
   out_5611315881967162475[81] = 0;
   out_5611315881967162475[82] = 0;
   out_5611315881967162475[83] = 0;
   out_5611315881967162475[84] = 0;
   out_5611315881967162475[85] = dt;
   out_5611315881967162475[86] = 0;
   out_5611315881967162475[87] = 0;
   out_5611315881967162475[88] = 0;
   out_5611315881967162475[89] = 0;
   out_5611315881967162475[90] = 0;
   out_5611315881967162475[91] = 0;
   out_5611315881967162475[92] = 0;
   out_5611315881967162475[93] = 0;
   out_5611315881967162475[94] = 0;
   out_5611315881967162475[95] = 1;
   out_5611315881967162475[96] = 0;
   out_5611315881967162475[97] = 0;
   out_5611315881967162475[98] = 0;
   out_5611315881967162475[99] = 0;
   out_5611315881967162475[100] = 0;
   out_5611315881967162475[101] = 0;
   out_5611315881967162475[102] = 0;
   out_5611315881967162475[103] = 0;
   out_5611315881967162475[104] = dt;
   out_5611315881967162475[105] = 0;
   out_5611315881967162475[106] = 0;
   out_5611315881967162475[107] = 0;
   out_5611315881967162475[108] = 0;
   out_5611315881967162475[109] = 0;
   out_5611315881967162475[110] = 0;
   out_5611315881967162475[111] = 0;
   out_5611315881967162475[112] = 0;
   out_5611315881967162475[113] = 0;
   out_5611315881967162475[114] = 1;
   out_5611315881967162475[115] = 0;
   out_5611315881967162475[116] = 0;
   out_5611315881967162475[117] = 0;
   out_5611315881967162475[118] = 0;
   out_5611315881967162475[119] = 0;
   out_5611315881967162475[120] = 0;
   out_5611315881967162475[121] = 0;
   out_5611315881967162475[122] = 0;
   out_5611315881967162475[123] = 0;
   out_5611315881967162475[124] = 0;
   out_5611315881967162475[125] = 0;
   out_5611315881967162475[126] = 0;
   out_5611315881967162475[127] = 0;
   out_5611315881967162475[128] = 0;
   out_5611315881967162475[129] = 0;
   out_5611315881967162475[130] = 0;
   out_5611315881967162475[131] = 0;
   out_5611315881967162475[132] = 0;
   out_5611315881967162475[133] = 1;
   out_5611315881967162475[134] = 0;
   out_5611315881967162475[135] = 0;
   out_5611315881967162475[136] = 0;
   out_5611315881967162475[137] = 0;
   out_5611315881967162475[138] = 0;
   out_5611315881967162475[139] = 0;
   out_5611315881967162475[140] = 0;
   out_5611315881967162475[141] = 0;
   out_5611315881967162475[142] = 0;
   out_5611315881967162475[143] = 0;
   out_5611315881967162475[144] = 0;
   out_5611315881967162475[145] = 0;
   out_5611315881967162475[146] = 0;
   out_5611315881967162475[147] = 0;
   out_5611315881967162475[148] = 0;
   out_5611315881967162475[149] = 0;
   out_5611315881967162475[150] = 0;
   out_5611315881967162475[151] = 0;
   out_5611315881967162475[152] = 1;
   out_5611315881967162475[153] = 0;
   out_5611315881967162475[154] = 0;
   out_5611315881967162475[155] = 0;
   out_5611315881967162475[156] = 0;
   out_5611315881967162475[157] = 0;
   out_5611315881967162475[158] = 0;
   out_5611315881967162475[159] = 0;
   out_5611315881967162475[160] = 0;
   out_5611315881967162475[161] = 0;
   out_5611315881967162475[162] = 0;
   out_5611315881967162475[163] = 0;
   out_5611315881967162475[164] = 0;
   out_5611315881967162475[165] = 0;
   out_5611315881967162475[166] = 0;
   out_5611315881967162475[167] = 0;
   out_5611315881967162475[168] = 0;
   out_5611315881967162475[169] = 0;
   out_5611315881967162475[170] = 0;
   out_5611315881967162475[171] = 1;
   out_5611315881967162475[172] = 0;
   out_5611315881967162475[173] = 0;
   out_5611315881967162475[174] = 0;
   out_5611315881967162475[175] = 0;
   out_5611315881967162475[176] = 0;
   out_5611315881967162475[177] = 0;
   out_5611315881967162475[178] = 0;
   out_5611315881967162475[179] = 0;
   out_5611315881967162475[180] = 0;
   out_5611315881967162475[181] = 0;
   out_5611315881967162475[182] = 0;
   out_5611315881967162475[183] = 0;
   out_5611315881967162475[184] = 0;
   out_5611315881967162475[185] = 0;
   out_5611315881967162475[186] = 0;
   out_5611315881967162475[187] = 0;
   out_5611315881967162475[188] = 0;
   out_5611315881967162475[189] = 0;
   out_5611315881967162475[190] = 1;
   out_5611315881967162475[191] = 0;
   out_5611315881967162475[192] = 0;
   out_5611315881967162475[193] = 0;
   out_5611315881967162475[194] = 0;
   out_5611315881967162475[195] = 0;
   out_5611315881967162475[196] = 0;
   out_5611315881967162475[197] = 0;
   out_5611315881967162475[198] = 0;
   out_5611315881967162475[199] = 0;
   out_5611315881967162475[200] = 0;
   out_5611315881967162475[201] = 0;
   out_5611315881967162475[202] = 0;
   out_5611315881967162475[203] = 0;
   out_5611315881967162475[204] = 0;
   out_5611315881967162475[205] = 0;
   out_5611315881967162475[206] = 0;
   out_5611315881967162475[207] = 0;
   out_5611315881967162475[208] = 0;
   out_5611315881967162475[209] = 1;
   out_5611315881967162475[210] = 0;
   out_5611315881967162475[211] = 0;
   out_5611315881967162475[212] = 0;
   out_5611315881967162475[213] = 0;
   out_5611315881967162475[214] = 0;
   out_5611315881967162475[215] = 0;
   out_5611315881967162475[216] = 0;
   out_5611315881967162475[217] = 0;
   out_5611315881967162475[218] = 0;
   out_5611315881967162475[219] = 0;
   out_5611315881967162475[220] = 0;
   out_5611315881967162475[221] = 0;
   out_5611315881967162475[222] = 0;
   out_5611315881967162475[223] = 0;
   out_5611315881967162475[224] = 0;
   out_5611315881967162475[225] = 0;
   out_5611315881967162475[226] = 0;
   out_5611315881967162475[227] = 0;
   out_5611315881967162475[228] = 1;
   out_5611315881967162475[229] = 0;
   out_5611315881967162475[230] = 0;
   out_5611315881967162475[231] = 0;
   out_5611315881967162475[232] = 0;
   out_5611315881967162475[233] = 0;
   out_5611315881967162475[234] = 0;
   out_5611315881967162475[235] = 0;
   out_5611315881967162475[236] = 0;
   out_5611315881967162475[237] = 0;
   out_5611315881967162475[238] = 0;
   out_5611315881967162475[239] = 0;
   out_5611315881967162475[240] = 0;
   out_5611315881967162475[241] = 0;
   out_5611315881967162475[242] = 0;
   out_5611315881967162475[243] = 0;
   out_5611315881967162475[244] = 0;
   out_5611315881967162475[245] = 0;
   out_5611315881967162475[246] = 0;
   out_5611315881967162475[247] = 1;
   out_5611315881967162475[248] = 0;
   out_5611315881967162475[249] = 0;
   out_5611315881967162475[250] = 0;
   out_5611315881967162475[251] = 0;
   out_5611315881967162475[252] = 0;
   out_5611315881967162475[253] = 0;
   out_5611315881967162475[254] = 0;
   out_5611315881967162475[255] = 0;
   out_5611315881967162475[256] = 0;
   out_5611315881967162475[257] = 0;
   out_5611315881967162475[258] = 0;
   out_5611315881967162475[259] = 0;
   out_5611315881967162475[260] = 0;
   out_5611315881967162475[261] = 0;
   out_5611315881967162475[262] = 0;
   out_5611315881967162475[263] = 0;
   out_5611315881967162475[264] = 0;
   out_5611315881967162475[265] = 0;
   out_5611315881967162475[266] = 1;
   out_5611315881967162475[267] = 0;
   out_5611315881967162475[268] = 0;
   out_5611315881967162475[269] = 0;
   out_5611315881967162475[270] = 0;
   out_5611315881967162475[271] = 0;
   out_5611315881967162475[272] = 0;
   out_5611315881967162475[273] = 0;
   out_5611315881967162475[274] = 0;
   out_5611315881967162475[275] = 0;
   out_5611315881967162475[276] = 0;
   out_5611315881967162475[277] = 0;
   out_5611315881967162475[278] = 0;
   out_5611315881967162475[279] = 0;
   out_5611315881967162475[280] = 0;
   out_5611315881967162475[281] = 0;
   out_5611315881967162475[282] = 0;
   out_5611315881967162475[283] = 0;
   out_5611315881967162475[284] = 0;
   out_5611315881967162475[285] = 1;
   out_5611315881967162475[286] = 0;
   out_5611315881967162475[287] = 0;
   out_5611315881967162475[288] = 0;
   out_5611315881967162475[289] = 0;
   out_5611315881967162475[290] = 0;
   out_5611315881967162475[291] = 0;
   out_5611315881967162475[292] = 0;
   out_5611315881967162475[293] = 0;
   out_5611315881967162475[294] = 0;
   out_5611315881967162475[295] = 0;
   out_5611315881967162475[296] = 0;
   out_5611315881967162475[297] = 0;
   out_5611315881967162475[298] = 0;
   out_5611315881967162475[299] = 0;
   out_5611315881967162475[300] = 0;
   out_5611315881967162475[301] = 0;
   out_5611315881967162475[302] = 0;
   out_5611315881967162475[303] = 0;
   out_5611315881967162475[304] = 1;
   out_5611315881967162475[305] = 0;
   out_5611315881967162475[306] = 0;
   out_5611315881967162475[307] = 0;
   out_5611315881967162475[308] = 0;
   out_5611315881967162475[309] = 0;
   out_5611315881967162475[310] = 0;
   out_5611315881967162475[311] = 0;
   out_5611315881967162475[312] = 0;
   out_5611315881967162475[313] = 0;
   out_5611315881967162475[314] = 0;
   out_5611315881967162475[315] = 0;
   out_5611315881967162475[316] = 0;
   out_5611315881967162475[317] = 0;
   out_5611315881967162475[318] = 0;
   out_5611315881967162475[319] = 0;
   out_5611315881967162475[320] = 0;
   out_5611315881967162475[321] = 0;
   out_5611315881967162475[322] = 0;
   out_5611315881967162475[323] = 1;
}
void h_4(double *state, double *unused, double *out_5873238609645382508) {
   out_5873238609645382508[0] = state[6] + state[9];
   out_5873238609645382508[1] = state[7] + state[10];
   out_5873238609645382508[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_4441826328546503786) {
   out_4441826328546503786[0] = 0;
   out_4441826328546503786[1] = 0;
   out_4441826328546503786[2] = 0;
   out_4441826328546503786[3] = 0;
   out_4441826328546503786[4] = 0;
   out_4441826328546503786[5] = 0;
   out_4441826328546503786[6] = 1;
   out_4441826328546503786[7] = 0;
   out_4441826328546503786[8] = 0;
   out_4441826328546503786[9] = 1;
   out_4441826328546503786[10] = 0;
   out_4441826328546503786[11] = 0;
   out_4441826328546503786[12] = 0;
   out_4441826328546503786[13] = 0;
   out_4441826328546503786[14] = 0;
   out_4441826328546503786[15] = 0;
   out_4441826328546503786[16] = 0;
   out_4441826328546503786[17] = 0;
   out_4441826328546503786[18] = 0;
   out_4441826328546503786[19] = 0;
   out_4441826328546503786[20] = 0;
   out_4441826328546503786[21] = 0;
   out_4441826328546503786[22] = 0;
   out_4441826328546503786[23] = 0;
   out_4441826328546503786[24] = 0;
   out_4441826328546503786[25] = 1;
   out_4441826328546503786[26] = 0;
   out_4441826328546503786[27] = 0;
   out_4441826328546503786[28] = 1;
   out_4441826328546503786[29] = 0;
   out_4441826328546503786[30] = 0;
   out_4441826328546503786[31] = 0;
   out_4441826328546503786[32] = 0;
   out_4441826328546503786[33] = 0;
   out_4441826328546503786[34] = 0;
   out_4441826328546503786[35] = 0;
   out_4441826328546503786[36] = 0;
   out_4441826328546503786[37] = 0;
   out_4441826328546503786[38] = 0;
   out_4441826328546503786[39] = 0;
   out_4441826328546503786[40] = 0;
   out_4441826328546503786[41] = 0;
   out_4441826328546503786[42] = 0;
   out_4441826328546503786[43] = 0;
   out_4441826328546503786[44] = 1;
   out_4441826328546503786[45] = 0;
   out_4441826328546503786[46] = 0;
   out_4441826328546503786[47] = 1;
   out_4441826328546503786[48] = 0;
   out_4441826328546503786[49] = 0;
   out_4441826328546503786[50] = 0;
   out_4441826328546503786[51] = 0;
   out_4441826328546503786[52] = 0;
   out_4441826328546503786[53] = 0;
}
void h_10(double *state, double *unused, double *out_4130458976368000046) {
   out_4130458976368000046[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_4130458976368000046[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_4130458976368000046[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_1584893653228282885) {
   out_1584893653228282885[0] = 0;
   out_1584893653228282885[1] = 9.8100000000000005*cos(state[1]);
   out_1584893653228282885[2] = 0;
   out_1584893653228282885[3] = 0;
   out_1584893653228282885[4] = -state[8];
   out_1584893653228282885[5] = state[7];
   out_1584893653228282885[6] = 0;
   out_1584893653228282885[7] = state[5];
   out_1584893653228282885[8] = -state[4];
   out_1584893653228282885[9] = 0;
   out_1584893653228282885[10] = 0;
   out_1584893653228282885[11] = 0;
   out_1584893653228282885[12] = 1;
   out_1584893653228282885[13] = 0;
   out_1584893653228282885[14] = 0;
   out_1584893653228282885[15] = 1;
   out_1584893653228282885[16] = 0;
   out_1584893653228282885[17] = 0;
   out_1584893653228282885[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_1584893653228282885[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_1584893653228282885[20] = 0;
   out_1584893653228282885[21] = state[8];
   out_1584893653228282885[22] = 0;
   out_1584893653228282885[23] = -state[6];
   out_1584893653228282885[24] = -state[5];
   out_1584893653228282885[25] = 0;
   out_1584893653228282885[26] = state[3];
   out_1584893653228282885[27] = 0;
   out_1584893653228282885[28] = 0;
   out_1584893653228282885[29] = 0;
   out_1584893653228282885[30] = 0;
   out_1584893653228282885[31] = 1;
   out_1584893653228282885[32] = 0;
   out_1584893653228282885[33] = 0;
   out_1584893653228282885[34] = 1;
   out_1584893653228282885[35] = 0;
   out_1584893653228282885[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_1584893653228282885[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_1584893653228282885[38] = 0;
   out_1584893653228282885[39] = -state[7];
   out_1584893653228282885[40] = state[6];
   out_1584893653228282885[41] = 0;
   out_1584893653228282885[42] = state[4];
   out_1584893653228282885[43] = -state[3];
   out_1584893653228282885[44] = 0;
   out_1584893653228282885[45] = 0;
   out_1584893653228282885[46] = 0;
   out_1584893653228282885[47] = 0;
   out_1584893653228282885[48] = 0;
   out_1584893653228282885[49] = 0;
   out_1584893653228282885[50] = 1;
   out_1584893653228282885[51] = 0;
   out_1584893653228282885[52] = 0;
   out_1584893653228282885[53] = 1;
}
void h_13(double *state, double *unused, double *out_1815094305616262339) {
   out_1815094305616262339[0] = state[3];
   out_1815094305616262339[1] = state[4];
   out_1815094305616262339[2] = state[5];
}
void H_13(double *state, double *unused, double *out_6394286536846346901) {
   out_6394286536846346901[0] = 0;
   out_6394286536846346901[1] = 0;
   out_6394286536846346901[2] = 0;
   out_6394286536846346901[3] = 1;
   out_6394286536846346901[4] = 0;
   out_6394286536846346901[5] = 0;
   out_6394286536846346901[6] = 0;
   out_6394286536846346901[7] = 0;
   out_6394286536846346901[8] = 0;
   out_6394286536846346901[9] = 0;
   out_6394286536846346901[10] = 0;
   out_6394286536846346901[11] = 0;
   out_6394286536846346901[12] = 0;
   out_6394286536846346901[13] = 0;
   out_6394286536846346901[14] = 0;
   out_6394286536846346901[15] = 0;
   out_6394286536846346901[16] = 0;
   out_6394286536846346901[17] = 0;
   out_6394286536846346901[18] = 0;
   out_6394286536846346901[19] = 0;
   out_6394286536846346901[20] = 0;
   out_6394286536846346901[21] = 0;
   out_6394286536846346901[22] = 1;
   out_6394286536846346901[23] = 0;
   out_6394286536846346901[24] = 0;
   out_6394286536846346901[25] = 0;
   out_6394286536846346901[26] = 0;
   out_6394286536846346901[27] = 0;
   out_6394286536846346901[28] = 0;
   out_6394286536846346901[29] = 0;
   out_6394286536846346901[30] = 0;
   out_6394286536846346901[31] = 0;
   out_6394286536846346901[32] = 0;
   out_6394286536846346901[33] = 0;
   out_6394286536846346901[34] = 0;
   out_6394286536846346901[35] = 0;
   out_6394286536846346901[36] = 0;
   out_6394286536846346901[37] = 0;
   out_6394286536846346901[38] = 0;
   out_6394286536846346901[39] = 0;
   out_6394286536846346901[40] = 0;
   out_6394286536846346901[41] = 1;
   out_6394286536846346901[42] = 0;
   out_6394286536846346901[43] = 0;
   out_6394286536846346901[44] = 0;
   out_6394286536846346901[45] = 0;
   out_6394286536846346901[46] = 0;
   out_6394286536846346901[47] = 0;
   out_6394286536846346901[48] = 0;
   out_6394286536846346901[49] = 0;
   out_6394286536846346901[50] = 0;
   out_6394286536846346901[51] = 0;
   out_6394286536846346901[52] = 0;
   out_6394286536846346901[53] = 0;
}
void h_14(double *state, double *unused, double *out_3387770397944494664) {
   out_3387770397944494664[0] = state[6];
   out_3387770397944494664[1] = state[7];
   out_3387770397944494664[2] = state[8];
}
void H_14(double *state, double *unused, double *out_8405067184885988315) {
   out_8405067184885988315[0] = 0;
   out_8405067184885988315[1] = 0;
   out_8405067184885988315[2] = 0;
   out_8405067184885988315[3] = 0;
   out_8405067184885988315[4] = 0;
   out_8405067184885988315[5] = 0;
   out_8405067184885988315[6] = 1;
   out_8405067184885988315[7] = 0;
   out_8405067184885988315[8] = 0;
   out_8405067184885988315[9] = 0;
   out_8405067184885988315[10] = 0;
   out_8405067184885988315[11] = 0;
   out_8405067184885988315[12] = 0;
   out_8405067184885988315[13] = 0;
   out_8405067184885988315[14] = 0;
   out_8405067184885988315[15] = 0;
   out_8405067184885988315[16] = 0;
   out_8405067184885988315[17] = 0;
   out_8405067184885988315[18] = 0;
   out_8405067184885988315[19] = 0;
   out_8405067184885988315[20] = 0;
   out_8405067184885988315[21] = 0;
   out_8405067184885988315[22] = 0;
   out_8405067184885988315[23] = 0;
   out_8405067184885988315[24] = 0;
   out_8405067184885988315[25] = 1;
   out_8405067184885988315[26] = 0;
   out_8405067184885988315[27] = 0;
   out_8405067184885988315[28] = 0;
   out_8405067184885988315[29] = 0;
   out_8405067184885988315[30] = 0;
   out_8405067184885988315[31] = 0;
   out_8405067184885988315[32] = 0;
   out_8405067184885988315[33] = 0;
   out_8405067184885988315[34] = 0;
   out_8405067184885988315[35] = 0;
   out_8405067184885988315[36] = 0;
   out_8405067184885988315[37] = 0;
   out_8405067184885988315[38] = 0;
   out_8405067184885988315[39] = 0;
   out_8405067184885988315[40] = 0;
   out_8405067184885988315[41] = 0;
   out_8405067184885988315[42] = 0;
   out_8405067184885988315[43] = 0;
   out_8405067184885988315[44] = 1;
   out_8405067184885988315[45] = 0;
   out_8405067184885988315[46] = 0;
   out_8405067184885988315[47] = 0;
   out_8405067184885988315[48] = 0;
   out_8405067184885988315[49] = 0;
   out_8405067184885988315[50] = 0;
   out_8405067184885988315[51] = 0;
   out_8405067184885988315[52] = 0;
   out_8405067184885988315[53] = 0;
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
void pose_err_fun(double *nom_x, double *delta_x, double *out_2772731275631960419) {
  err_fun(nom_x, delta_x, out_2772731275631960419);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_3125246308134627117) {
  inv_err_fun(nom_x, true_x, out_3125246308134627117);
}
void pose_H_mod_fun(double *state, double *out_1911661031840151108) {
  H_mod_fun(state, out_1911661031840151108);
}
void pose_f_fun(double *state, double dt, double *out_4746696893564043950) {
  f_fun(state,  dt, out_4746696893564043950);
}
void pose_F_fun(double *state, double dt, double *out_5611315881967162475) {
  F_fun(state,  dt, out_5611315881967162475);
}
void pose_h_4(double *state, double *unused, double *out_5873238609645382508) {
  h_4(state, unused, out_5873238609645382508);
}
void pose_H_4(double *state, double *unused, double *out_4441826328546503786) {
  H_4(state, unused, out_4441826328546503786);
}
void pose_h_10(double *state, double *unused, double *out_4130458976368000046) {
  h_10(state, unused, out_4130458976368000046);
}
void pose_H_10(double *state, double *unused, double *out_1584893653228282885) {
  H_10(state, unused, out_1584893653228282885);
}
void pose_h_13(double *state, double *unused, double *out_1815094305616262339) {
  h_13(state, unused, out_1815094305616262339);
}
void pose_H_13(double *state, double *unused, double *out_6394286536846346901) {
  H_13(state, unused, out_6394286536846346901);
}
void pose_h_14(double *state, double *unused, double *out_3387770397944494664) {
  h_14(state, unused, out_3387770397944494664);
}
void pose_H_14(double *state, double *unused, double *out_8405067184885988315) {
  H_14(state, unused, out_8405067184885988315);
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
