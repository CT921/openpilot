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
void err_fun(double *nom_x, double *delta_x, double *out_6216579768049864346) {
   out_6216579768049864346[0] = delta_x[0] + nom_x[0];
   out_6216579768049864346[1] = delta_x[1] + nom_x[1];
   out_6216579768049864346[2] = delta_x[2] + nom_x[2];
   out_6216579768049864346[3] = delta_x[3] + nom_x[3];
   out_6216579768049864346[4] = delta_x[4] + nom_x[4];
   out_6216579768049864346[5] = delta_x[5] + nom_x[5];
   out_6216579768049864346[6] = delta_x[6] + nom_x[6];
   out_6216579768049864346[7] = delta_x[7] + nom_x[7];
   out_6216579768049864346[8] = delta_x[8] + nom_x[8];
   out_6216579768049864346[9] = delta_x[9] + nom_x[9];
   out_6216579768049864346[10] = delta_x[10] + nom_x[10];
   out_6216579768049864346[11] = delta_x[11] + nom_x[11];
   out_6216579768049864346[12] = delta_x[12] + nom_x[12];
   out_6216579768049864346[13] = delta_x[13] + nom_x[13];
   out_6216579768049864346[14] = delta_x[14] + nom_x[14];
   out_6216579768049864346[15] = delta_x[15] + nom_x[15];
   out_6216579768049864346[16] = delta_x[16] + nom_x[16];
   out_6216579768049864346[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_506043282232847845) {
   out_506043282232847845[0] = -nom_x[0] + true_x[0];
   out_506043282232847845[1] = -nom_x[1] + true_x[1];
   out_506043282232847845[2] = -nom_x[2] + true_x[2];
   out_506043282232847845[3] = -nom_x[3] + true_x[3];
   out_506043282232847845[4] = -nom_x[4] + true_x[4];
   out_506043282232847845[5] = -nom_x[5] + true_x[5];
   out_506043282232847845[6] = -nom_x[6] + true_x[6];
   out_506043282232847845[7] = -nom_x[7] + true_x[7];
   out_506043282232847845[8] = -nom_x[8] + true_x[8];
   out_506043282232847845[9] = -nom_x[9] + true_x[9];
   out_506043282232847845[10] = -nom_x[10] + true_x[10];
   out_506043282232847845[11] = -nom_x[11] + true_x[11];
   out_506043282232847845[12] = -nom_x[12] + true_x[12];
   out_506043282232847845[13] = -nom_x[13] + true_x[13];
   out_506043282232847845[14] = -nom_x[14] + true_x[14];
   out_506043282232847845[15] = -nom_x[15] + true_x[15];
   out_506043282232847845[16] = -nom_x[16] + true_x[16];
   out_506043282232847845[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_2371489893460994159) {
   out_2371489893460994159[0] = 1.0;
   out_2371489893460994159[1] = 0.0;
   out_2371489893460994159[2] = 0.0;
   out_2371489893460994159[3] = 0.0;
   out_2371489893460994159[4] = 0.0;
   out_2371489893460994159[5] = 0.0;
   out_2371489893460994159[6] = 0.0;
   out_2371489893460994159[7] = 0.0;
   out_2371489893460994159[8] = 0.0;
   out_2371489893460994159[9] = 0.0;
   out_2371489893460994159[10] = 0.0;
   out_2371489893460994159[11] = 0.0;
   out_2371489893460994159[12] = 0.0;
   out_2371489893460994159[13] = 0.0;
   out_2371489893460994159[14] = 0.0;
   out_2371489893460994159[15] = 0.0;
   out_2371489893460994159[16] = 0.0;
   out_2371489893460994159[17] = 0.0;
   out_2371489893460994159[18] = 0.0;
   out_2371489893460994159[19] = 1.0;
   out_2371489893460994159[20] = 0.0;
   out_2371489893460994159[21] = 0.0;
   out_2371489893460994159[22] = 0.0;
   out_2371489893460994159[23] = 0.0;
   out_2371489893460994159[24] = 0.0;
   out_2371489893460994159[25] = 0.0;
   out_2371489893460994159[26] = 0.0;
   out_2371489893460994159[27] = 0.0;
   out_2371489893460994159[28] = 0.0;
   out_2371489893460994159[29] = 0.0;
   out_2371489893460994159[30] = 0.0;
   out_2371489893460994159[31] = 0.0;
   out_2371489893460994159[32] = 0.0;
   out_2371489893460994159[33] = 0.0;
   out_2371489893460994159[34] = 0.0;
   out_2371489893460994159[35] = 0.0;
   out_2371489893460994159[36] = 0.0;
   out_2371489893460994159[37] = 0.0;
   out_2371489893460994159[38] = 1.0;
   out_2371489893460994159[39] = 0.0;
   out_2371489893460994159[40] = 0.0;
   out_2371489893460994159[41] = 0.0;
   out_2371489893460994159[42] = 0.0;
   out_2371489893460994159[43] = 0.0;
   out_2371489893460994159[44] = 0.0;
   out_2371489893460994159[45] = 0.0;
   out_2371489893460994159[46] = 0.0;
   out_2371489893460994159[47] = 0.0;
   out_2371489893460994159[48] = 0.0;
   out_2371489893460994159[49] = 0.0;
   out_2371489893460994159[50] = 0.0;
   out_2371489893460994159[51] = 0.0;
   out_2371489893460994159[52] = 0.0;
   out_2371489893460994159[53] = 0.0;
   out_2371489893460994159[54] = 0.0;
   out_2371489893460994159[55] = 0.0;
   out_2371489893460994159[56] = 0.0;
   out_2371489893460994159[57] = 1.0;
   out_2371489893460994159[58] = 0.0;
   out_2371489893460994159[59] = 0.0;
   out_2371489893460994159[60] = 0.0;
   out_2371489893460994159[61] = 0.0;
   out_2371489893460994159[62] = 0.0;
   out_2371489893460994159[63] = 0.0;
   out_2371489893460994159[64] = 0.0;
   out_2371489893460994159[65] = 0.0;
   out_2371489893460994159[66] = 0.0;
   out_2371489893460994159[67] = 0.0;
   out_2371489893460994159[68] = 0.0;
   out_2371489893460994159[69] = 0.0;
   out_2371489893460994159[70] = 0.0;
   out_2371489893460994159[71] = 0.0;
   out_2371489893460994159[72] = 0.0;
   out_2371489893460994159[73] = 0.0;
   out_2371489893460994159[74] = 0.0;
   out_2371489893460994159[75] = 0.0;
   out_2371489893460994159[76] = 1.0;
   out_2371489893460994159[77] = 0.0;
   out_2371489893460994159[78] = 0.0;
   out_2371489893460994159[79] = 0.0;
   out_2371489893460994159[80] = 0.0;
   out_2371489893460994159[81] = 0.0;
   out_2371489893460994159[82] = 0.0;
   out_2371489893460994159[83] = 0.0;
   out_2371489893460994159[84] = 0.0;
   out_2371489893460994159[85] = 0.0;
   out_2371489893460994159[86] = 0.0;
   out_2371489893460994159[87] = 0.0;
   out_2371489893460994159[88] = 0.0;
   out_2371489893460994159[89] = 0.0;
   out_2371489893460994159[90] = 0.0;
   out_2371489893460994159[91] = 0.0;
   out_2371489893460994159[92] = 0.0;
   out_2371489893460994159[93] = 0.0;
   out_2371489893460994159[94] = 0.0;
   out_2371489893460994159[95] = 1.0;
   out_2371489893460994159[96] = 0.0;
   out_2371489893460994159[97] = 0.0;
   out_2371489893460994159[98] = 0.0;
   out_2371489893460994159[99] = 0.0;
   out_2371489893460994159[100] = 0.0;
   out_2371489893460994159[101] = 0.0;
   out_2371489893460994159[102] = 0.0;
   out_2371489893460994159[103] = 0.0;
   out_2371489893460994159[104] = 0.0;
   out_2371489893460994159[105] = 0.0;
   out_2371489893460994159[106] = 0.0;
   out_2371489893460994159[107] = 0.0;
   out_2371489893460994159[108] = 0.0;
   out_2371489893460994159[109] = 0.0;
   out_2371489893460994159[110] = 0.0;
   out_2371489893460994159[111] = 0.0;
   out_2371489893460994159[112] = 0.0;
   out_2371489893460994159[113] = 0.0;
   out_2371489893460994159[114] = 1.0;
   out_2371489893460994159[115] = 0.0;
   out_2371489893460994159[116] = 0.0;
   out_2371489893460994159[117] = 0.0;
   out_2371489893460994159[118] = 0.0;
   out_2371489893460994159[119] = 0.0;
   out_2371489893460994159[120] = 0.0;
   out_2371489893460994159[121] = 0.0;
   out_2371489893460994159[122] = 0.0;
   out_2371489893460994159[123] = 0.0;
   out_2371489893460994159[124] = 0.0;
   out_2371489893460994159[125] = 0.0;
   out_2371489893460994159[126] = 0.0;
   out_2371489893460994159[127] = 0.0;
   out_2371489893460994159[128] = 0.0;
   out_2371489893460994159[129] = 0.0;
   out_2371489893460994159[130] = 0.0;
   out_2371489893460994159[131] = 0.0;
   out_2371489893460994159[132] = 0.0;
   out_2371489893460994159[133] = 1.0;
   out_2371489893460994159[134] = 0.0;
   out_2371489893460994159[135] = 0.0;
   out_2371489893460994159[136] = 0.0;
   out_2371489893460994159[137] = 0.0;
   out_2371489893460994159[138] = 0.0;
   out_2371489893460994159[139] = 0.0;
   out_2371489893460994159[140] = 0.0;
   out_2371489893460994159[141] = 0.0;
   out_2371489893460994159[142] = 0.0;
   out_2371489893460994159[143] = 0.0;
   out_2371489893460994159[144] = 0.0;
   out_2371489893460994159[145] = 0.0;
   out_2371489893460994159[146] = 0.0;
   out_2371489893460994159[147] = 0.0;
   out_2371489893460994159[148] = 0.0;
   out_2371489893460994159[149] = 0.0;
   out_2371489893460994159[150] = 0.0;
   out_2371489893460994159[151] = 0.0;
   out_2371489893460994159[152] = 1.0;
   out_2371489893460994159[153] = 0.0;
   out_2371489893460994159[154] = 0.0;
   out_2371489893460994159[155] = 0.0;
   out_2371489893460994159[156] = 0.0;
   out_2371489893460994159[157] = 0.0;
   out_2371489893460994159[158] = 0.0;
   out_2371489893460994159[159] = 0.0;
   out_2371489893460994159[160] = 0.0;
   out_2371489893460994159[161] = 0.0;
   out_2371489893460994159[162] = 0.0;
   out_2371489893460994159[163] = 0.0;
   out_2371489893460994159[164] = 0.0;
   out_2371489893460994159[165] = 0.0;
   out_2371489893460994159[166] = 0.0;
   out_2371489893460994159[167] = 0.0;
   out_2371489893460994159[168] = 0.0;
   out_2371489893460994159[169] = 0.0;
   out_2371489893460994159[170] = 0.0;
   out_2371489893460994159[171] = 1.0;
   out_2371489893460994159[172] = 0.0;
   out_2371489893460994159[173] = 0.0;
   out_2371489893460994159[174] = 0.0;
   out_2371489893460994159[175] = 0.0;
   out_2371489893460994159[176] = 0.0;
   out_2371489893460994159[177] = 0.0;
   out_2371489893460994159[178] = 0.0;
   out_2371489893460994159[179] = 0.0;
   out_2371489893460994159[180] = 0.0;
   out_2371489893460994159[181] = 0.0;
   out_2371489893460994159[182] = 0.0;
   out_2371489893460994159[183] = 0.0;
   out_2371489893460994159[184] = 0.0;
   out_2371489893460994159[185] = 0.0;
   out_2371489893460994159[186] = 0.0;
   out_2371489893460994159[187] = 0.0;
   out_2371489893460994159[188] = 0.0;
   out_2371489893460994159[189] = 0.0;
   out_2371489893460994159[190] = 1.0;
   out_2371489893460994159[191] = 0.0;
   out_2371489893460994159[192] = 0.0;
   out_2371489893460994159[193] = 0.0;
   out_2371489893460994159[194] = 0.0;
   out_2371489893460994159[195] = 0.0;
   out_2371489893460994159[196] = 0.0;
   out_2371489893460994159[197] = 0.0;
   out_2371489893460994159[198] = 0.0;
   out_2371489893460994159[199] = 0.0;
   out_2371489893460994159[200] = 0.0;
   out_2371489893460994159[201] = 0.0;
   out_2371489893460994159[202] = 0.0;
   out_2371489893460994159[203] = 0.0;
   out_2371489893460994159[204] = 0.0;
   out_2371489893460994159[205] = 0.0;
   out_2371489893460994159[206] = 0.0;
   out_2371489893460994159[207] = 0.0;
   out_2371489893460994159[208] = 0.0;
   out_2371489893460994159[209] = 1.0;
   out_2371489893460994159[210] = 0.0;
   out_2371489893460994159[211] = 0.0;
   out_2371489893460994159[212] = 0.0;
   out_2371489893460994159[213] = 0.0;
   out_2371489893460994159[214] = 0.0;
   out_2371489893460994159[215] = 0.0;
   out_2371489893460994159[216] = 0.0;
   out_2371489893460994159[217] = 0.0;
   out_2371489893460994159[218] = 0.0;
   out_2371489893460994159[219] = 0.0;
   out_2371489893460994159[220] = 0.0;
   out_2371489893460994159[221] = 0.0;
   out_2371489893460994159[222] = 0.0;
   out_2371489893460994159[223] = 0.0;
   out_2371489893460994159[224] = 0.0;
   out_2371489893460994159[225] = 0.0;
   out_2371489893460994159[226] = 0.0;
   out_2371489893460994159[227] = 0.0;
   out_2371489893460994159[228] = 1.0;
   out_2371489893460994159[229] = 0.0;
   out_2371489893460994159[230] = 0.0;
   out_2371489893460994159[231] = 0.0;
   out_2371489893460994159[232] = 0.0;
   out_2371489893460994159[233] = 0.0;
   out_2371489893460994159[234] = 0.0;
   out_2371489893460994159[235] = 0.0;
   out_2371489893460994159[236] = 0.0;
   out_2371489893460994159[237] = 0.0;
   out_2371489893460994159[238] = 0.0;
   out_2371489893460994159[239] = 0.0;
   out_2371489893460994159[240] = 0.0;
   out_2371489893460994159[241] = 0.0;
   out_2371489893460994159[242] = 0.0;
   out_2371489893460994159[243] = 0.0;
   out_2371489893460994159[244] = 0.0;
   out_2371489893460994159[245] = 0.0;
   out_2371489893460994159[246] = 0.0;
   out_2371489893460994159[247] = 1.0;
   out_2371489893460994159[248] = 0.0;
   out_2371489893460994159[249] = 0.0;
   out_2371489893460994159[250] = 0.0;
   out_2371489893460994159[251] = 0.0;
   out_2371489893460994159[252] = 0.0;
   out_2371489893460994159[253] = 0.0;
   out_2371489893460994159[254] = 0.0;
   out_2371489893460994159[255] = 0.0;
   out_2371489893460994159[256] = 0.0;
   out_2371489893460994159[257] = 0.0;
   out_2371489893460994159[258] = 0.0;
   out_2371489893460994159[259] = 0.0;
   out_2371489893460994159[260] = 0.0;
   out_2371489893460994159[261] = 0.0;
   out_2371489893460994159[262] = 0.0;
   out_2371489893460994159[263] = 0.0;
   out_2371489893460994159[264] = 0.0;
   out_2371489893460994159[265] = 0.0;
   out_2371489893460994159[266] = 1.0;
   out_2371489893460994159[267] = 0.0;
   out_2371489893460994159[268] = 0.0;
   out_2371489893460994159[269] = 0.0;
   out_2371489893460994159[270] = 0.0;
   out_2371489893460994159[271] = 0.0;
   out_2371489893460994159[272] = 0.0;
   out_2371489893460994159[273] = 0.0;
   out_2371489893460994159[274] = 0.0;
   out_2371489893460994159[275] = 0.0;
   out_2371489893460994159[276] = 0.0;
   out_2371489893460994159[277] = 0.0;
   out_2371489893460994159[278] = 0.0;
   out_2371489893460994159[279] = 0.0;
   out_2371489893460994159[280] = 0.0;
   out_2371489893460994159[281] = 0.0;
   out_2371489893460994159[282] = 0.0;
   out_2371489893460994159[283] = 0.0;
   out_2371489893460994159[284] = 0.0;
   out_2371489893460994159[285] = 1.0;
   out_2371489893460994159[286] = 0.0;
   out_2371489893460994159[287] = 0.0;
   out_2371489893460994159[288] = 0.0;
   out_2371489893460994159[289] = 0.0;
   out_2371489893460994159[290] = 0.0;
   out_2371489893460994159[291] = 0.0;
   out_2371489893460994159[292] = 0.0;
   out_2371489893460994159[293] = 0.0;
   out_2371489893460994159[294] = 0.0;
   out_2371489893460994159[295] = 0.0;
   out_2371489893460994159[296] = 0.0;
   out_2371489893460994159[297] = 0.0;
   out_2371489893460994159[298] = 0.0;
   out_2371489893460994159[299] = 0.0;
   out_2371489893460994159[300] = 0.0;
   out_2371489893460994159[301] = 0.0;
   out_2371489893460994159[302] = 0.0;
   out_2371489893460994159[303] = 0.0;
   out_2371489893460994159[304] = 1.0;
   out_2371489893460994159[305] = 0.0;
   out_2371489893460994159[306] = 0.0;
   out_2371489893460994159[307] = 0.0;
   out_2371489893460994159[308] = 0.0;
   out_2371489893460994159[309] = 0.0;
   out_2371489893460994159[310] = 0.0;
   out_2371489893460994159[311] = 0.0;
   out_2371489893460994159[312] = 0.0;
   out_2371489893460994159[313] = 0.0;
   out_2371489893460994159[314] = 0.0;
   out_2371489893460994159[315] = 0.0;
   out_2371489893460994159[316] = 0.0;
   out_2371489893460994159[317] = 0.0;
   out_2371489893460994159[318] = 0.0;
   out_2371489893460994159[319] = 0.0;
   out_2371489893460994159[320] = 0.0;
   out_2371489893460994159[321] = 0.0;
   out_2371489893460994159[322] = 0.0;
   out_2371489893460994159[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_3494384145570923866) {
   out_3494384145570923866[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_3494384145570923866[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_3494384145570923866[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_3494384145570923866[3] = dt*state[12] + state[3];
   out_3494384145570923866[4] = dt*state[13] + state[4];
   out_3494384145570923866[5] = dt*state[14] + state[5];
   out_3494384145570923866[6] = state[6];
   out_3494384145570923866[7] = state[7];
   out_3494384145570923866[8] = state[8];
   out_3494384145570923866[9] = state[9];
   out_3494384145570923866[10] = state[10];
   out_3494384145570923866[11] = state[11];
   out_3494384145570923866[12] = state[12];
   out_3494384145570923866[13] = state[13];
   out_3494384145570923866[14] = state[14];
   out_3494384145570923866[15] = state[15];
   out_3494384145570923866[16] = state[16];
   out_3494384145570923866[17] = state[17];
}
void F_fun(double *state, double dt, double *out_580740186251044824) {
   out_580740186251044824[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_580740186251044824[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_580740186251044824[2] = 0;
   out_580740186251044824[3] = 0;
   out_580740186251044824[4] = 0;
   out_580740186251044824[5] = 0;
   out_580740186251044824[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_580740186251044824[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_580740186251044824[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_580740186251044824[9] = 0;
   out_580740186251044824[10] = 0;
   out_580740186251044824[11] = 0;
   out_580740186251044824[12] = 0;
   out_580740186251044824[13] = 0;
   out_580740186251044824[14] = 0;
   out_580740186251044824[15] = 0;
   out_580740186251044824[16] = 0;
   out_580740186251044824[17] = 0;
   out_580740186251044824[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_580740186251044824[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_580740186251044824[20] = 0;
   out_580740186251044824[21] = 0;
   out_580740186251044824[22] = 0;
   out_580740186251044824[23] = 0;
   out_580740186251044824[24] = 0;
   out_580740186251044824[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_580740186251044824[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_580740186251044824[27] = 0;
   out_580740186251044824[28] = 0;
   out_580740186251044824[29] = 0;
   out_580740186251044824[30] = 0;
   out_580740186251044824[31] = 0;
   out_580740186251044824[32] = 0;
   out_580740186251044824[33] = 0;
   out_580740186251044824[34] = 0;
   out_580740186251044824[35] = 0;
   out_580740186251044824[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_580740186251044824[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_580740186251044824[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_580740186251044824[39] = 0;
   out_580740186251044824[40] = 0;
   out_580740186251044824[41] = 0;
   out_580740186251044824[42] = 0;
   out_580740186251044824[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_580740186251044824[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_580740186251044824[45] = 0;
   out_580740186251044824[46] = 0;
   out_580740186251044824[47] = 0;
   out_580740186251044824[48] = 0;
   out_580740186251044824[49] = 0;
   out_580740186251044824[50] = 0;
   out_580740186251044824[51] = 0;
   out_580740186251044824[52] = 0;
   out_580740186251044824[53] = 0;
   out_580740186251044824[54] = 0;
   out_580740186251044824[55] = 0;
   out_580740186251044824[56] = 0;
   out_580740186251044824[57] = 1;
   out_580740186251044824[58] = 0;
   out_580740186251044824[59] = 0;
   out_580740186251044824[60] = 0;
   out_580740186251044824[61] = 0;
   out_580740186251044824[62] = 0;
   out_580740186251044824[63] = 0;
   out_580740186251044824[64] = 0;
   out_580740186251044824[65] = 0;
   out_580740186251044824[66] = dt;
   out_580740186251044824[67] = 0;
   out_580740186251044824[68] = 0;
   out_580740186251044824[69] = 0;
   out_580740186251044824[70] = 0;
   out_580740186251044824[71] = 0;
   out_580740186251044824[72] = 0;
   out_580740186251044824[73] = 0;
   out_580740186251044824[74] = 0;
   out_580740186251044824[75] = 0;
   out_580740186251044824[76] = 1;
   out_580740186251044824[77] = 0;
   out_580740186251044824[78] = 0;
   out_580740186251044824[79] = 0;
   out_580740186251044824[80] = 0;
   out_580740186251044824[81] = 0;
   out_580740186251044824[82] = 0;
   out_580740186251044824[83] = 0;
   out_580740186251044824[84] = 0;
   out_580740186251044824[85] = dt;
   out_580740186251044824[86] = 0;
   out_580740186251044824[87] = 0;
   out_580740186251044824[88] = 0;
   out_580740186251044824[89] = 0;
   out_580740186251044824[90] = 0;
   out_580740186251044824[91] = 0;
   out_580740186251044824[92] = 0;
   out_580740186251044824[93] = 0;
   out_580740186251044824[94] = 0;
   out_580740186251044824[95] = 1;
   out_580740186251044824[96] = 0;
   out_580740186251044824[97] = 0;
   out_580740186251044824[98] = 0;
   out_580740186251044824[99] = 0;
   out_580740186251044824[100] = 0;
   out_580740186251044824[101] = 0;
   out_580740186251044824[102] = 0;
   out_580740186251044824[103] = 0;
   out_580740186251044824[104] = dt;
   out_580740186251044824[105] = 0;
   out_580740186251044824[106] = 0;
   out_580740186251044824[107] = 0;
   out_580740186251044824[108] = 0;
   out_580740186251044824[109] = 0;
   out_580740186251044824[110] = 0;
   out_580740186251044824[111] = 0;
   out_580740186251044824[112] = 0;
   out_580740186251044824[113] = 0;
   out_580740186251044824[114] = 1;
   out_580740186251044824[115] = 0;
   out_580740186251044824[116] = 0;
   out_580740186251044824[117] = 0;
   out_580740186251044824[118] = 0;
   out_580740186251044824[119] = 0;
   out_580740186251044824[120] = 0;
   out_580740186251044824[121] = 0;
   out_580740186251044824[122] = 0;
   out_580740186251044824[123] = 0;
   out_580740186251044824[124] = 0;
   out_580740186251044824[125] = 0;
   out_580740186251044824[126] = 0;
   out_580740186251044824[127] = 0;
   out_580740186251044824[128] = 0;
   out_580740186251044824[129] = 0;
   out_580740186251044824[130] = 0;
   out_580740186251044824[131] = 0;
   out_580740186251044824[132] = 0;
   out_580740186251044824[133] = 1;
   out_580740186251044824[134] = 0;
   out_580740186251044824[135] = 0;
   out_580740186251044824[136] = 0;
   out_580740186251044824[137] = 0;
   out_580740186251044824[138] = 0;
   out_580740186251044824[139] = 0;
   out_580740186251044824[140] = 0;
   out_580740186251044824[141] = 0;
   out_580740186251044824[142] = 0;
   out_580740186251044824[143] = 0;
   out_580740186251044824[144] = 0;
   out_580740186251044824[145] = 0;
   out_580740186251044824[146] = 0;
   out_580740186251044824[147] = 0;
   out_580740186251044824[148] = 0;
   out_580740186251044824[149] = 0;
   out_580740186251044824[150] = 0;
   out_580740186251044824[151] = 0;
   out_580740186251044824[152] = 1;
   out_580740186251044824[153] = 0;
   out_580740186251044824[154] = 0;
   out_580740186251044824[155] = 0;
   out_580740186251044824[156] = 0;
   out_580740186251044824[157] = 0;
   out_580740186251044824[158] = 0;
   out_580740186251044824[159] = 0;
   out_580740186251044824[160] = 0;
   out_580740186251044824[161] = 0;
   out_580740186251044824[162] = 0;
   out_580740186251044824[163] = 0;
   out_580740186251044824[164] = 0;
   out_580740186251044824[165] = 0;
   out_580740186251044824[166] = 0;
   out_580740186251044824[167] = 0;
   out_580740186251044824[168] = 0;
   out_580740186251044824[169] = 0;
   out_580740186251044824[170] = 0;
   out_580740186251044824[171] = 1;
   out_580740186251044824[172] = 0;
   out_580740186251044824[173] = 0;
   out_580740186251044824[174] = 0;
   out_580740186251044824[175] = 0;
   out_580740186251044824[176] = 0;
   out_580740186251044824[177] = 0;
   out_580740186251044824[178] = 0;
   out_580740186251044824[179] = 0;
   out_580740186251044824[180] = 0;
   out_580740186251044824[181] = 0;
   out_580740186251044824[182] = 0;
   out_580740186251044824[183] = 0;
   out_580740186251044824[184] = 0;
   out_580740186251044824[185] = 0;
   out_580740186251044824[186] = 0;
   out_580740186251044824[187] = 0;
   out_580740186251044824[188] = 0;
   out_580740186251044824[189] = 0;
   out_580740186251044824[190] = 1;
   out_580740186251044824[191] = 0;
   out_580740186251044824[192] = 0;
   out_580740186251044824[193] = 0;
   out_580740186251044824[194] = 0;
   out_580740186251044824[195] = 0;
   out_580740186251044824[196] = 0;
   out_580740186251044824[197] = 0;
   out_580740186251044824[198] = 0;
   out_580740186251044824[199] = 0;
   out_580740186251044824[200] = 0;
   out_580740186251044824[201] = 0;
   out_580740186251044824[202] = 0;
   out_580740186251044824[203] = 0;
   out_580740186251044824[204] = 0;
   out_580740186251044824[205] = 0;
   out_580740186251044824[206] = 0;
   out_580740186251044824[207] = 0;
   out_580740186251044824[208] = 0;
   out_580740186251044824[209] = 1;
   out_580740186251044824[210] = 0;
   out_580740186251044824[211] = 0;
   out_580740186251044824[212] = 0;
   out_580740186251044824[213] = 0;
   out_580740186251044824[214] = 0;
   out_580740186251044824[215] = 0;
   out_580740186251044824[216] = 0;
   out_580740186251044824[217] = 0;
   out_580740186251044824[218] = 0;
   out_580740186251044824[219] = 0;
   out_580740186251044824[220] = 0;
   out_580740186251044824[221] = 0;
   out_580740186251044824[222] = 0;
   out_580740186251044824[223] = 0;
   out_580740186251044824[224] = 0;
   out_580740186251044824[225] = 0;
   out_580740186251044824[226] = 0;
   out_580740186251044824[227] = 0;
   out_580740186251044824[228] = 1;
   out_580740186251044824[229] = 0;
   out_580740186251044824[230] = 0;
   out_580740186251044824[231] = 0;
   out_580740186251044824[232] = 0;
   out_580740186251044824[233] = 0;
   out_580740186251044824[234] = 0;
   out_580740186251044824[235] = 0;
   out_580740186251044824[236] = 0;
   out_580740186251044824[237] = 0;
   out_580740186251044824[238] = 0;
   out_580740186251044824[239] = 0;
   out_580740186251044824[240] = 0;
   out_580740186251044824[241] = 0;
   out_580740186251044824[242] = 0;
   out_580740186251044824[243] = 0;
   out_580740186251044824[244] = 0;
   out_580740186251044824[245] = 0;
   out_580740186251044824[246] = 0;
   out_580740186251044824[247] = 1;
   out_580740186251044824[248] = 0;
   out_580740186251044824[249] = 0;
   out_580740186251044824[250] = 0;
   out_580740186251044824[251] = 0;
   out_580740186251044824[252] = 0;
   out_580740186251044824[253] = 0;
   out_580740186251044824[254] = 0;
   out_580740186251044824[255] = 0;
   out_580740186251044824[256] = 0;
   out_580740186251044824[257] = 0;
   out_580740186251044824[258] = 0;
   out_580740186251044824[259] = 0;
   out_580740186251044824[260] = 0;
   out_580740186251044824[261] = 0;
   out_580740186251044824[262] = 0;
   out_580740186251044824[263] = 0;
   out_580740186251044824[264] = 0;
   out_580740186251044824[265] = 0;
   out_580740186251044824[266] = 1;
   out_580740186251044824[267] = 0;
   out_580740186251044824[268] = 0;
   out_580740186251044824[269] = 0;
   out_580740186251044824[270] = 0;
   out_580740186251044824[271] = 0;
   out_580740186251044824[272] = 0;
   out_580740186251044824[273] = 0;
   out_580740186251044824[274] = 0;
   out_580740186251044824[275] = 0;
   out_580740186251044824[276] = 0;
   out_580740186251044824[277] = 0;
   out_580740186251044824[278] = 0;
   out_580740186251044824[279] = 0;
   out_580740186251044824[280] = 0;
   out_580740186251044824[281] = 0;
   out_580740186251044824[282] = 0;
   out_580740186251044824[283] = 0;
   out_580740186251044824[284] = 0;
   out_580740186251044824[285] = 1;
   out_580740186251044824[286] = 0;
   out_580740186251044824[287] = 0;
   out_580740186251044824[288] = 0;
   out_580740186251044824[289] = 0;
   out_580740186251044824[290] = 0;
   out_580740186251044824[291] = 0;
   out_580740186251044824[292] = 0;
   out_580740186251044824[293] = 0;
   out_580740186251044824[294] = 0;
   out_580740186251044824[295] = 0;
   out_580740186251044824[296] = 0;
   out_580740186251044824[297] = 0;
   out_580740186251044824[298] = 0;
   out_580740186251044824[299] = 0;
   out_580740186251044824[300] = 0;
   out_580740186251044824[301] = 0;
   out_580740186251044824[302] = 0;
   out_580740186251044824[303] = 0;
   out_580740186251044824[304] = 1;
   out_580740186251044824[305] = 0;
   out_580740186251044824[306] = 0;
   out_580740186251044824[307] = 0;
   out_580740186251044824[308] = 0;
   out_580740186251044824[309] = 0;
   out_580740186251044824[310] = 0;
   out_580740186251044824[311] = 0;
   out_580740186251044824[312] = 0;
   out_580740186251044824[313] = 0;
   out_580740186251044824[314] = 0;
   out_580740186251044824[315] = 0;
   out_580740186251044824[316] = 0;
   out_580740186251044824[317] = 0;
   out_580740186251044824[318] = 0;
   out_580740186251044824[319] = 0;
   out_580740186251044824[320] = 0;
   out_580740186251044824[321] = 0;
   out_580740186251044824[322] = 0;
   out_580740186251044824[323] = 1;
}
void h_4(double *state, double *unused, double *out_2355787054325155235) {
   out_2355787054325155235[0] = state[6] + state[9];
   out_2355787054325155235[1] = state[7] + state[10];
   out_2355787054325155235[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_6986116930390310523) {
   out_6986116930390310523[0] = 0;
   out_6986116930390310523[1] = 0;
   out_6986116930390310523[2] = 0;
   out_6986116930390310523[3] = 0;
   out_6986116930390310523[4] = 0;
   out_6986116930390310523[5] = 0;
   out_6986116930390310523[6] = 1;
   out_6986116930390310523[7] = 0;
   out_6986116930390310523[8] = 0;
   out_6986116930390310523[9] = 1;
   out_6986116930390310523[10] = 0;
   out_6986116930390310523[11] = 0;
   out_6986116930390310523[12] = 0;
   out_6986116930390310523[13] = 0;
   out_6986116930390310523[14] = 0;
   out_6986116930390310523[15] = 0;
   out_6986116930390310523[16] = 0;
   out_6986116930390310523[17] = 0;
   out_6986116930390310523[18] = 0;
   out_6986116930390310523[19] = 0;
   out_6986116930390310523[20] = 0;
   out_6986116930390310523[21] = 0;
   out_6986116930390310523[22] = 0;
   out_6986116930390310523[23] = 0;
   out_6986116930390310523[24] = 0;
   out_6986116930390310523[25] = 1;
   out_6986116930390310523[26] = 0;
   out_6986116930390310523[27] = 0;
   out_6986116930390310523[28] = 1;
   out_6986116930390310523[29] = 0;
   out_6986116930390310523[30] = 0;
   out_6986116930390310523[31] = 0;
   out_6986116930390310523[32] = 0;
   out_6986116930390310523[33] = 0;
   out_6986116930390310523[34] = 0;
   out_6986116930390310523[35] = 0;
   out_6986116930390310523[36] = 0;
   out_6986116930390310523[37] = 0;
   out_6986116930390310523[38] = 0;
   out_6986116930390310523[39] = 0;
   out_6986116930390310523[40] = 0;
   out_6986116930390310523[41] = 0;
   out_6986116930390310523[42] = 0;
   out_6986116930390310523[43] = 0;
   out_6986116930390310523[44] = 1;
   out_6986116930390310523[45] = 0;
   out_6986116930390310523[46] = 0;
   out_6986116930390310523[47] = 1;
   out_6986116930390310523[48] = 0;
   out_6986116930390310523[49] = 0;
   out_6986116930390310523[50] = 0;
   out_6986116930390310523[51] = 0;
   out_6986116930390310523[52] = 0;
   out_6986116930390310523[53] = 0;
}
void h_10(double *state, double *unused, double *out_526910174764491549) {
   out_526910174764491549[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_526910174764491549[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_526910174764491549[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_4286585322064617361) {
   out_4286585322064617361[0] = 0;
   out_4286585322064617361[1] = 9.8100000000000005*cos(state[1]);
   out_4286585322064617361[2] = 0;
   out_4286585322064617361[3] = 0;
   out_4286585322064617361[4] = -state[8];
   out_4286585322064617361[5] = state[7];
   out_4286585322064617361[6] = 0;
   out_4286585322064617361[7] = state[5];
   out_4286585322064617361[8] = -state[4];
   out_4286585322064617361[9] = 0;
   out_4286585322064617361[10] = 0;
   out_4286585322064617361[11] = 0;
   out_4286585322064617361[12] = 1;
   out_4286585322064617361[13] = 0;
   out_4286585322064617361[14] = 0;
   out_4286585322064617361[15] = 1;
   out_4286585322064617361[16] = 0;
   out_4286585322064617361[17] = 0;
   out_4286585322064617361[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_4286585322064617361[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_4286585322064617361[20] = 0;
   out_4286585322064617361[21] = state[8];
   out_4286585322064617361[22] = 0;
   out_4286585322064617361[23] = -state[6];
   out_4286585322064617361[24] = -state[5];
   out_4286585322064617361[25] = 0;
   out_4286585322064617361[26] = state[3];
   out_4286585322064617361[27] = 0;
   out_4286585322064617361[28] = 0;
   out_4286585322064617361[29] = 0;
   out_4286585322064617361[30] = 0;
   out_4286585322064617361[31] = 1;
   out_4286585322064617361[32] = 0;
   out_4286585322064617361[33] = 0;
   out_4286585322064617361[34] = 1;
   out_4286585322064617361[35] = 0;
   out_4286585322064617361[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_4286585322064617361[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_4286585322064617361[38] = 0;
   out_4286585322064617361[39] = -state[7];
   out_4286585322064617361[40] = state[6];
   out_4286585322064617361[41] = 0;
   out_4286585322064617361[42] = state[4];
   out_4286585322064617361[43] = -state[3];
   out_4286585322064617361[44] = 0;
   out_4286585322064617361[45] = 0;
   out_4286585322064617361[46] = 0;
   out_4286585322064617361[47] = 0;
   out_4286585322064617361[48] = 0;
   out_4286585322064617361[49] = 0;
   out_4286585322064617361[50] = 1;
   out_4286585322064617361[51] = 0;
   out_4286585322064617361[52] = 0;
   out_4286585322064617361[53] = 1;
}
void h_13(double *state, double *unused, double *out_1728514749643087051) {
   out_1728514749643087051[0] = state[3];
   out_1728514749643087051[1] = state[4];
   out_1728514749643087051[2] = state[5];
}
void H_13(double *state, double *unused, double *out_8248353317986908292) {
   out_8248353317986908292[0] = 0;
   out_8248353317986908292[1] = 0;
   out_8248353317986908292[2] = 0;
   out_8248353317986908292[3] = 1;
   out_8248353317986908292[4] = 0;
   out_8248353317986908292[5] = 0;
   out_8248353317986908292[6] = 0;
   out_8248353317986908292[7] = 0;
   out_8248353317986908292[8] = 0;
   out_8248353317986908292[9] = 0;
   out_8248353317986908292[10] = 0;
   out_8248353317986908292[11] = 0;
   out_8248353317986908292[12] = 0;
   out_8248353317986908292[13] = 0;
   out_8248353317986908292[14] = 0;
   out_8248353317986908292[15] = 0;
   out_8248353317986908292[16] = 0;
   out_8248353317986908292[17] = 0;
   out_8248353317986908292[18] = 0;
   out_8248353317986908292[19] = 0;
   out_8248353317986908292[20] = 0;
   out_8248353317986908292[21] = 0;
   out_8248353317986908292[22] = 1;
   out_8248353317986908292[23] = 0;
   out_8248353317986908292[24] = 0;
   out_8248353317986908292[25] = 0;
   out_8248353317986908292[26] = 0;
   out_8248353317986908292[27] = 0;
   out_8248353317986908292[28] = 0;
   out_8248353317986908292[29] = 0;
   out_8248353317986908292[30] = 0;
   out_8248353317986908292[31] = 0;
   out_8248353317986908292[32] = 0;
   out_8248353317986908292[33] = 0;
   out_8248353317986908292[34] = 0;
   out_8248353317986908292[35] = 0;
   out_8248353317986908292[36] = 0;
   out_8248353317986908292[37] = 0;
   out_8248353317986908292[38] = 0;
   out_8248353317986908292[39] = 0;
   out_8248353317986908292[40] = 0;
   out_8248353317986908292[41] = 1;
   out_8248353317986908292[42] = 0;
   out_8248353317986908292[43] = 0;
   out_8248353317986908292[44] = 0;
   out_8248353317986908292[45] = 0;
   out_8248353317986908292[46] = 0;
   out_8248353317986908292[47] = 0;
   out_8248353317986908292[48] = 0;
   out_8248353317986908292[49] = 0;
   out_8248353317986908292[50] = 0;
   out_8248353317986908292[51] = 0;
   out_8248353317986908292[52] = 0;
   out_8248353317986908292[53] = 0;
}
void h_14(double *state, double *unused, double *out_776520797797232295) {
   out_776520797797232295[0] = state[6];
   out_776520797797232295[1] = state[7];
   out_776520797797232295[2] = state[8];
}
void H_14(double *state, double *unused, double *out_7497386286979756564) {
   out_7497386286979756564[0] = 0;
   out_7497386286979756564[1] = 0;
   out_7497386286979756564[2] = 0;
   out_7497386286979756564[3] = 0;
   out_7497386286979756564[4] = 0;
   out_7497386286979756564[5] = 0;
   out_7497386286979756564[6] = 1;
   out_7497386286979756564[7] = 0;
   out_7497386286979756564[8] = 0;
   out_7497386286979756564[9] = 0;
   out_7497386286979756564[10] = 0;
   out_7497386286979756564[11] = 0;
   out_7497386286979756564[12] = 0;
   out_7497386286979756564[13] = 0;
   out_7497386286979756564[14] = 0;
   out_7497386286979756564[15] = 0;
   out_7497386286979756564[16] = 0;
   out_7497386286979756564[17] = 0;
   out_7497386286979756564[18] = 0;
   out_7497386286979756564[19] = 0;
   out_7497386286979756564[20] = 0;
   out_7497386286979756564[21] = 0;
   out_7497386286979756564[22] = 0;
   out_7497386286979756564[23] = 0;
   out_7497386286979756564[24] = 0;
   out_7497386286979756564[25] = 1;
   out_7497386286979756564[26] = 0;
   out_7497386286979756564[27] = 0;
   out_7497386286979756564[28] = 0;
   out_7497386286979756564[29] = 0;
   out_7497386286979756564[30] = 0;
   out_7497386286979756564[31] = 0;
   out_7497386286979756564[32] = 0;
   out_7497386286979756564[33] = 0;
   out_7497386286979756564[34] = 0;
   out_7497386286979756564[35] = 0;
   out_7497386286979756564[36] = 0;
   out_7497386286979756564[37] = 0;
   out_7497386286979756564[38] = 0;
   out_7497386286979756564[39] = 0;
   out_7497386286979756564[40] = 0;
   out_7497386286979756564[41] = 0;
   out_7497386286979756564[42] = 0;
   out_7497386286979756564[43] = 0;
   out_7497386286979756564[44] = 1;
   out_7497386286979756564[45] = 0;
   out_7497386286979756564[46] = 0;
   out_7497386286979756564[47] = 0;
   out_7497386286979756564[48] = 0;
   out_7497386286979756564[49] = 0;
   out_7497386286979756564[50] = 0;
   out_7497386286979756564[51] = 0;
   out_7497386286979756564[52] = 0;
   out_7497386286979756564[53] = 0;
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
void pose_err_fun(double *nom_x, double *delta_x, double *out_6216579768049864346) {
  err_fun(nom_x, delta_x, out_6216579768049864346);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_506043282232847845) {
  inv_err_fun(nom_x, true_x, out_506043282232847845);
}
void pose_H_mod_fun(double *state, double *out_2371489893460994159) {
  H_mod_fun(state, out_2371489893460994159);
}
void pose_f_fun(double *state, double dt, double *out_3494384145570923866) {
  f_fun(state,  dt, out_3494384145570923866);
}
void pose_F_fun(double *state, double dt, double *out_580740186251044824) {
  F_fun(state,  dt, out_580740186251044824);
}
void pose_h_4(double *state, double *unused, double *out_2355787054325155235) {
  h_4(state, unused, out_2355787054325155235);
}
void pose_H_4(double *state, double *unused, double *out_6986116930390310523) {
  H_4(state, unused, out_6986116930390310523);
}
void pose_h_10(double *state, double *unused, double *out_526910174764491549) {
  h_10(state, unused, out_526910174764491549);
}
void pose_H_10(double *state, double *unused, double *out_4286585322064617361) {
  H_10(state, unused, out_4286585322064617361);
}
void pose_h_13(double *state, double *unused, double *out_1728514749643087051) {
  h_13(state, unused, out_1728514749643087051);
}
void pose_H_13(double *state, double *unused, double *out_8248353317986908292) {
  H_13(state, unused, out_8248353317986908292);
}
void pose_h_14(double *state, double *unused, double *out_776520797797232295) {
  h_14(state, unused, out_776520797797232295);
}
void pose_H_14(double *state, double *unused, double *out_7497386286979756564) {
  H_14(state, unused, out_7497386286979756564);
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
