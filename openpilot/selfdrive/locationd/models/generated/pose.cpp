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
void err_fun(double *nom_x, double *delta_x, double *out_1239566335270839442) {
   out_1239566335270839442[0] = delta_x[0] + nom_x[0];
   out_1239566335270839442[1] = delta_x[1] + nom_x[1];
   out_1239566335270839442[2] = delta_x[2] + nom_x[2];
   out_1239566335270839442[3] = delta_x[3] + nom_x[3];
   out_1239566335270839442[4] = delta_x[4] + nom_x[4];
   out_1239566335270839442[5] = delta_x[5] + nom_x[5];
   out_1239566335270839442[6] = delta_x[6] + nom_x[6];
   out_1239566335270839442[7] = delta_x[7] + nom_x[7];
   out_1239566335270839442[8] = delta_x[8] + nom_x[8];
   out_1239566335270839442[9] = delta_x[9] + nom_x[9];
   out_1239566335270839442[10] = delta_x[10] + nom_x[10];
   out_1239566335270839442[11] = delta_x[11] + nom_x[11];
   out_1239566335270839442[12] = delta_x[12] + nom_x[12];
   out_1239566335270839442[13] = delta_x[13] + nom_x[13];
   out_1239566335270839442[14] = delta_x[14] + nom_x[14];
   out_1239566335270839442[15] = delta_x[15] + nom_x[15];
   out_1239566335270839442[16] = delta_x[16] + nom_x[16];
   out_1239566335270839442[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_8113006931846219778) {
   out_8113006931846219778[0] = -nom_x[0] + true_x[0];
   out_8113006931846219778[1] = -nom_x[1] + true_x[1];
   out_8113006931846219778[2] = -nom_x[2] + true_x[2];
   out_8113006931846219778[3] = -nom_x[3] + true_x[3];
   out_8113006931846219778[4] = -nom_x[4] + true_x[4];
   out_8113006931846219778[5] = -nom_x[5] + true_x[5];
   out_8113006931846219778[6] = -nom_x[6] + true_x[6];
   out_8113006931846219778[7] = -nom_x[7] + true_x[7];
   out_8113006931846219778[8] = -nom_x[8] + true_x[8];
   out_8113006931846219778[9] = -nom_x[9] + true_x[9];
   out_8113006931846219778[10] = -nom_x[10] + true_x[10];
   out_8113006931846219778[11] = -nom_x[11] + true_x[11];
   out_8113006931846219778[12] = -nom_x[12] + true_x[12];
   out_8113006931846219778[13] = -nom_x[13] + true_x[13];
   out_8113006931846219778[14] = -nom_x[14] + true_x[14];
   out_8113006931846219778[15] = -nom_x[15] + true_x[15];
   out_8113006931846219778[16] = -nom_x[16] + true_x[16];
   out_8113006931846219778[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_5547168805643675288) {
   out_5547168805643675288[0] = 1.0;
   out_5547168805643675288[1] = 0.0;
   out_5547168805643675288[2] = 0.0;
   out_5547168805643675288[3] = 0.0;
   out_5547168805643675288[4] = 0.0;
   out_5547168805643675288[5] = 0.0;
   out_5547168805643675288[6] = 0.0;
   out_5547168805643675288[7] = 0.0;
   out_5547168805643675288[8] = 0.0;
   out_5547168805643675288[9] = 0.0;
   out_5547168805643675288[10] = 0.0;
   out_5547168805643675288[11] = 0.0;
   out_5547168805643675288[12] = 0.0;
   out_5547168805643675288[13] = 0.0;
   out_5547168805643675288[14] = 0.0;
   out_5547168805643675288[15] = 0.0;
   out_5547168805643675288[16] = 0.0;
   out_5547168805643675288[17] = 0.0;
   out_5547168805643675288[18] = 0.0;
   out_5547168805643675288[19] = 1.0;
   out_5547168805643675288[20] = 0.0;
   out_5547168805643675288[21] = 0.0;
   out_5547168805643675288[22] = 0.0;
   out_5547168805643675288[23] = 0.0;
   out_5547168805643675288[24] = 0.0;
   out_5547168805643675288[25] = 0.0;
   out_5547168805643675288[26] = 0.0;
   out_5547168805643675288[27] = 0.0;
   out_5547168805643675288[28] = 0.0;
   out_5547168805643675288[29] = 0.0;
   out_5547168805643675288[30] = 0.0;
   out_5547168805643675288[31] = 0.0;
   out_5547168805643675288[32] = 0.0;
   out_5547168805643675288[33] = 0.0;
   out_5547168805643675288[34] = 0.0;
   out_5547168805643675288[35] = 0.0;
   out_5547168805643675288[36] = 0.0;
   out_5547168805643675288[37] = 0.0;
   out_5547168805643675288[38] = 1.0;
   out_5547168805643675288[39] = 0.0;
   out_5547168805643675288[40] = 0.0;
   out_5547168805643675288[41] = 0.0;
   out_5547168805643675288[42] = 0.0;
   out_5547168805643675288[43] = 0.0;
   out_5547168805643675288[44] = 0.0;
   out_5547168805643675288[45] = 0.0;
   out_5547168805643675288[46] = 0.0;
   out_5547168805643675288[47] = 0.0;
   out_5547168805643675288[48] = 0.0;
   out_5547168805643675288[49] = 0.0;
   out_5547168805643675288[50] = 0.0;
   out_5547168805643675288[51] = 0.0;
   out_5547168805643675288[52] = 0.0;
   out_5547168805643675288[53] = 0.0;
   out_5547168805643675288[54] = 0.0;
   out_5547168805643675288[55] = 0.0;
   out_5547168805643675288[56] = 0.0;
   out_5547168805643675288[57] = 1.0;
   out_5547168805643675288[58] = 0.0;
   out_5547168805643675288[59] = 0.0;
   out_5547168805643675288[60] = 0.0;
   out_5547168805643675288[61] = 0.0;
   out_5547168805643675288[62] = 0.0;
   out_5547168805643675288[63] = 0.0;
   out_5547168805643675288[64] = 0.0;
   out_5547168805643675288[65] = 0.0;
   out_5547168805643675288[66] = 0.0;
   out_5547168805643675288[67] = 0.0;
   out_5547168805643675288[68] = 0.0;
   out_5547168805643675288[69] = 0.0;
   out_5547168805643675288[70] = 0.0;
   out_5547168805643675288[71] = 0.0;
   out_5547168805643675288[72] = 0.0;
   out_5547168805643675288[73] = 0.0;
   out_5547168805643675288[74] = 0.0;
   out_5547168805643675288[75] = 0.0;
   out_5547168805643675288[76] = 1.0;
   out_5547168805643675288[77] = 0.0;
   out_5547168805643675288[78] = 0.0;
   out_5547168805643675288[79] = 0.0;
   out_5547168805643675288[80] = 0.0;
   out_5547168805643675288[81] = 0.0;
   out_5547168805643675288[82] = 0.0;
   out_5547168805643675288[83] = 0.0;
   out_5547168805643675288[84] = 0.0;
   out_5547168805643675288[85] = 0.0;
   out_5547168805643675288[86] = 0.0;
   out_5547168805643675288[87] = 0.0;
   out_5547168805643675288[88] = 0.0;
   out_5547168805643675288[89] = 0.0;
   out_5547168805643675288[90] = 0.0;
   out_5547168805643675288[91] = 0.0;
   out_5547168805643675288[92] = 0.0;
   out_5547168805643675288[93] = 0.0;
   out_5547168805643675288[94] = 0.0;
   out_5547168805643675288[95] = 1.0;
   out_5547168805643675288[96] = 0.0;
   out_5547168805643675288[97] = 0.0;
   out_5547168805643675288[98] = 0.0;
   out_5547168805643675288[99] = 0.0;
   out_5547168805643675288[100] = 0.0;
   out_5547168805643675288[101] = 0.0;
   out_5547168805643675288[102] = 0.0;
   out_5547168805643675288[103] = 0.0;
   out_5547168805643675288[104] = 0.0;
   out_5547168805643675288[105] = 0.0;
   out_5547168805643675288[106] = 0.0;
   out_5547168805643675288[107] = 0.0;
   out_5547168805643675288[108] = 0.0;
   out_5547168805643675288[109] = 0.0;
   out_5547168805643675288[110] = 0.0;
   out_5547168805643675288[111] = 0.0;
   out_5547168805643675288[112] = 0.0;
   out_5547168805643675288[113] = 0.0;
   out_5547168805643675288[114] = 1.0;
   out_5547168805643675288[115] = 0.0;
   out_5547168805643675288[116] = 0.0;
   out_5547168805643675288[117] = 0.0;
   out_5547168805643675288[118] = 0.0;
   out_5547168805643675288[119] = 0.0;
   out_5547168805643675288[120] = 0.0;
   out_5547168805643675288[121] = 0.0;
   out_5547168805643675288[122] = 0.0;
   out_5547168805643675288[123] = 0.0;
   out_5547168805643675288[124] = 0.0;
   out_5547168805643675288[125] = 0.0;
   out_5547168805643675288[126] = 0.0;
   out_5547168805643675288[127] = 0.0;
   out_5547168805643675288[128] = 0.0;
   out_5547168805643675288[129] = 0.0;
   out_5547168805643675288[130] = 0.0;
   out_5547168805643675288[131] = 0.0;
   out_5547168805643675288[132] = 0.0;
   out_5547168805643675288[133] = 1.0;
   out_5547168805643675288[134] = 0.0;
   out_5547168805643675288[135] = 0.0;
   out_5547168805643675288[136] = 0.0;
   out_5547168805643675288[137] = 0.0;
   out_5547168805643675288[138] = 0.0;
   out_5547168805643675288[139] = 0.0;
   out_5547168805643675288[140] = 0.0;
   out_5547168805643675288[141] = 0.0;
   out_5547168805643675288[142] = 0.0;
   out_5547168805643675288[143] = 0.0;
   out_5547168805643675288[144] = 0.0;
   out_5547168805643675288[145] = 0.0;
   out_5547168805643675288[146] = 0.0;
   out_5547168805643675288[147] = 0.0;
   out_5547168805643675288[148] = 0.0;
   out_5547168805643675288[149] = 0.0;
   out_5547168805643675288[150] = 0.0;
   out_5547168805643675288[151] = 0.0;
   out_5547168805643675288[152] = 1.0;
   out_5547168805643675288[153] = 0.0;
   out_5547168805643675288[154] = 0.0;
   out_5547168805643675288[155] = 0.0;
   out_5547168805643675288[156] = 0.0;
   out_5547168805643675288[157] = 0.0;
   out_5547168805643675288[158] = 0.0;
   out_5547168805643675288[159] = 0.0;
   out_5547168805643675288[160] = 0.0;
   out_5547168805643675288[161] = 0.0;
   out_5547168805643675288[162] = 0.0;
   out_5547168805643675288[163] = 0.0;
   out_5547168805643675288[164] = 0.0;
   out_5547168805643675288[165] = 0.0;
   out_5547168805643675288[166] = 0.0;
   out_5547168805643675288[167] = 0.0;
   out_5547168805643675288[168] = 0.0;
   out_5547168805643675288[169] = 0.0;
   out_5547168805643675288[170] = 0.0;
   out_5547168805643675288[171] = 1.0;
   out_5547168805643675288[172] = 0.0;
   out_5547168805643675288[173] = 0.0;
   out_5547168805643675288[174] = 0.0;
   out_5547168805643675288[175] = 0.0;
   out_5547168805643675288[176] = 0.0;
   out_5547168805643675288[177] = 0.0;
   out_5547168805643675288[178] = 0.0;
   out_5547168805643675288[179] = 0.0;
   out_5547168805643675288[180] = 0.0;
   out_5547168805643675288[181] = 0.0;
   out_5547168805643675288[182] = 0.0;
   out_5547168805643675288[183] = 0.0;
   out_5547168805643675288[184] = 0.0;
   out_5547168805643675288[185] = 0.0;
   out_5547168805643675288[186] = 0.0;
   out_5547168805643675288[187] = 0.0;
   out_5547168805643675288[188] = 0.0;
   out_5547168805643675288[189] = 0.0;
   out_5547168805643675288[190] = 1.0;
   out_5547168805643675288[191] = 0.0;
   out_5547168805643675288[192] = 0.0;
   out_5547168805643675288[193] = 0.0;
   out_5547168805643675288[194] = 0.0;
   out_5547168805643675288[195] = 0.0;
   out_5547168805643675288[196] = 0.0;
   out_5547168805643675288[197] = 0.0;
   out_5547168805643675288[198] = 0.0;
   out_5547168805643675288[199] = 0.0;
   out_5547168805643675288[200] = 0.0;
   out_5547168805643675288[201] = 0.0;
   out_5547168805643675288[202] = 0.0;
   out_5547168805643675288[203] = 0.0;
   out_5547168805643675288[204] = 0.0;
   out_5547168805643675288[205] = 0.0;
   out_5547168805643675288[206] = 0.0;
   out_5547168805643675288[207] = 0.0;
   out_5547168805643675288[208] = 0.0;
   out_5547168805643675288[209] = 1.0;
   out_5547168805643675288[210] = 0.0;
   out_5547168805643675288[211] = 0.0;
   out_5547168805643675288[212] = 0.0;
   out_5547168805643675288[213] = 0.0;
   out_5547168805643675288[214] = 0.0;
   out_5547168805643675288[215] = 0.0;
   out_5547168805643675288[216] = 0.0;
   out_5547168805643675288[217] = 0.0;
   out_5547168805643675288[218] = 0.0;
   out_5547168805643675288[219] = 0.0;
   out_5547168805643675288[220] = 0.0;
   out_5547168805643675288[221] = 0.0;
   out_5547168805643675288[222] = 0.0;
   out_5547168805643675288[223] = 0.0;
   out_5547168805643675288[224] = 0.0;
   out_5547168805643675288[225] = 0.0;
   out_5547168805643675288[226] = 0.0;
   out_5547168805643675288[227] = 0.0;
   out_5547168805643675288[228] = 1.0;
   out_5547168805643675288[229] = 0.0;
   out_5547168805643675288[230] = 0.0;
   out_5547168805643675288[231] = 0.0;
   out_5547168805643675288[232] = 0.0;
   out_5547168805643675288[233] = 0.0;
   out_5547168805643675288[234] = 0.0;
   out_5547168805643675288[235] = 0.0;
   out_5547168805643675288[236] = 0.0;
   out_5547168805643675288[237] = 0.0;
   out_5547168805643675288[238] = 0.0;
   out_5547168805643675288[239] = 0.0;
   out_5547168805643675288[240] = 0.0;
   out_5547168805643675288[241] = 0.0;
   out_5547168805643675288[242] = 0.0;
   out_5547168805643675288[243] = 0.0;
   out_5547168805643675288[244] = 0.0;
   out_5547168805643675288[245] = 0.0;
   out_5547168805643675288[246] = 0.0;
   out_5547168805643675288[247] = 1.0;
   out_5547168805643675288[248] = 0.0;
   out_5547168805643675288[249] = 0.0;
   out_5547168805643675288[250] = 0.0;
   out_5547168805643675288[251] = 0.0;
   out_5547168805643675288[252] = 0.0;
   out_5547168805643675288[253] = 0.0;
   out_5547168805643675288[254] = 0.0;
   out_5547168805643675288[255] = 0.0;
   out_5547168805643675288[256] = 0.0;
   out_5547168805643675288[257] = 0.0;
   out_5547168805643675288[258] = 0.0;
   out_5547168805643675288[259] = 0.0;
   out_5547168805643675288[260] = 0.0;
   out_5547168805643675288[261] = 0.0;
   out_5547168805643675288[262] = 0.0;
   out_5547168805643675288[263] = 0.0;
   out_5547168805643675288[264] = 0.0;
   out_5547168805643675288[265] = 0.0;
   out_5547168805643675288[266] = 1.0;
   out_5547168805643675288[267] = 0.0;
   out_5547168805643675288[268] = 0.0;
   out_5547168805643675288[269] = 0.0;
   out_5547168805643675288[270] = 0.0;
   out_5547168805643675288[271] = 0.0;
   out_5547168805643675288[272] = 0.0;
   out_5547168805643675288[273] = 0.0;
   out_5547168805643675288[274] = 0.0;
   out_5547168805643675288[275] = 0.0;
   out_5547168805643675288[276] = 0.0;
   out_5547168805643675288[277] = 0.0;
   out_5547168805643675288[278] = 0.0;
   out_5547168805643675288[279] = 0.0;
   out_5547168805643675288[280] = 0.0;
   out_5547168805643675288[281] = 0.0;
   out_5547168805643675288[282] = 0.0;
   out_5547168805643675288[283] = 0.0;
   out_5547168805643675288[284] = 0.0;
   out_5547168805643675288[285] = 1.0;
   out_5547168805643675288[286] = 0.0;
   out_5547168805643675288[287] = 0.0;
   out_5547168805643675288[288] = 0.0;
   out_5547168805643675288[289] = 0.0;
   out_5547168805643675288[290] = 0.0;
   out_5547168805643675288[291] = 0.0;
   out_5547168805643675288[292] = 0.0;
   out_5547168805643675288[293] = 0.0;
   out_5547168805643675288[294] = 0.0;
   out_5547168805643675288[295] = 0.0;
   out_5547168805643675288[296] = 0.0;
   out_5547168805643675288[297] = 0.0;
   out_5547168805643675288[298] = 0.0;
   out_5547168805643675288[299] = 0.0;
   out_5547168805643675288[300] = 0.0;
   out_5547168805643675288[301] = 0.0;
   out_5547168805643675288[302] = 0.0;
   out_5547168805643675288[303] = 0.0;
   out_5547168805643675288[304] = 1.0;
   out_5547168805643675288[305] = 0.0;
   out_5547168805643675288[306] = 0.0;
   out_5547168805643675288[307] = 0.0;
   out_5547168805643675288[308] = 0.0;
   out_5547168805643675288[309] = 0.0;
   out_5547168805643675288[310] = 0.0;
   out_5547168805643675288[311] = 0.0;
   out_5547168805643675288[312] = 0.0;
   out_5547168805643675288[313] = 0.0;
   out_5547168805643675288[314] = 0.0;
   out_5547168805643675288[315] = 0.0;
   out_5547168805643675288[316] = 0.0;
   out_5547168805643675288[317] = 0.0;
   out_5547168805643675288[318] = 0.0;
   out_5547168805643675288[319] = 0.0;
   out_5547168805643675288[320] = 0.0;
   out_5547168805643675288[321] = 0.0;
   out_5547168805643675288[322] = 0.0;
   out_5547168805643675288[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_4973403565179898135) {
   out_4973403565179898135[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_4973403565179898135[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_4973403565179898135[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_4973403565179898135[3] = dt*state[12] + state[3];
   out_4973403565179898135[4] = dt*state[13] + state[4];
   out_4973403565179898135[5] = dt*state[14] + state[5];
   out_4973403565179898135[6] = state[6];
   out_4973403565179898135[7] = state[7];
   out_4973403565179898135[8] = state[8];
   out_4973403565179898135[9] = state[9];
   out_4973403565179898135[10] = state[10];
   out_4973403565179898135[11] = state[11];
   out_4973403565179898135[12] = state[12];
   out_4973403565179898135[13] = state[13];
   out_4973403565179898135[14] = state[14];
   out_4973403565179898135[15] = state[15];
   out_4973403565179898135[16] = state[16];
   out_4973403565179898135[17] = state[17];
}
void F_fun(double *state, double dt, double *out_3868893266351672318) {
   out_3868893266351672318[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3868893266351672318[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3868893266351672318[2] = 0;
   out_3868893266351672318[3] = 0;
   out_3868893266351672318[4] = 0;
   out_3868893266351672318[5] = 0;
   out_3868893266351672318[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3868893266351672318[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3868893266351672318[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_3868893266351672318[9] = 0;
   out_3868893266351672318[10] = 0;
   out_3868893266351672318[11] = 0;
   out_3868893266351672318[12] = 0;
   out_3868893266351672318[13] = 0;
   out_3868893266351672318[14] = 0;
   out_3868893266351672318[15] = 0;
   out_3868893266351672318[16] = 0;
   out_3868893266351672318[17] = 0;
   out_3868893266351672318[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_3868893266351672318[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_3868893266351672318[20] = 0;
   out_3868893266351672318[21] = 0;
   out_3868893266351672318[22] = 0;
   out_3868893266351672318[23] = 0;
   out_3868893266351672318[24] = 0;
   out_3868893266351672318[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_3868893266351672318[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_3868893266351672318[27] = 0;
   out_3868893266351672318[28] = 0;
   out_3868893266351672318[29] = 0;
   out_3868893266351672318[30] = 0;
   out_3868893266351672318[31] = 0;
   out_3868893266351672318[32] = 0;
   out_3868893266351672318[33] = 0;
   out_3868893266351672318[34] = 0;
   out_3868893266351672318[35] = 0;
   out_3868893266351672318[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3868893266351672318[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3868893266351672318[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3868893266351672318[39] = 0;
   out_3868893266351672318[40] = 0;
   out_3868893266351672318[41] = 0;
   out_3868893266351672318[42] = 0;
   out_3868893266351672318[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3868893266351672318[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_3868893266351672318[45] = 0;
   out_3868893266351672318[46] = 0;
   out_3868893266351672318[47] = 0;
   out_3868893266351672318[48] = 0;
   out_3868893266351672318[49] = 0;
   out_3868893266351672318[50] = 0;
   out_3868893266351672318[51] = 0;
   out_3868893266351672318[52] = 0;
   out_3868893266351672318[53] = 0;
   out_3868893266351672318[54] = 0;
   out_3868893266351672318[55] = 0;
   out_3868893266351672318[56] = 0;
   out_3868893266351672318[57] = 1;
   out_3868893266351672318[58] = 0;
   out_3868893266351672318[59] = 0;
   out_3868893266351672318[60] = 0;
   out_3868893266351672318[61] = 0;
   out_3868893266351672318[62] = 0;
   out_3868893266351672318[63] = 0;
   out_3868893266351672318[64] = 0;
   out_3868893266351672318[65] = 0;
   out_3868893266351672318[66] = dt;
   out_3868893266351672318[67] = 0;
   out_3868893266351672318[68] = 0;
   out_3868893266351672318[69] = 0;
   out_3868893266351672318[70] = 0;
   out_3868893266351672318[71] = 0;
   out_3868893266351672318[72] = 0;
   out_3868893266351672318[73] = 0;
   out_3868893266351672318[74] = 0;
   out_3868893266351672318[75] = 0;
   out_3868893266351672318[76] = 1;
   out_3868893266351672318[77] = 0;
   out_3868893266351672318[78] = 0;
   out_3868893266351672318[79] = 0;
   out_3868893266351672318[80] = 0;
   out_3868893266351672318[81] = 0;
   out_3868893266351672318[82] = 0;
   out_3868893266351672318[83] = 0;
   out_3868893266351672318[84] = 0;
   out_3868893266351672318[85] = dt;
   out_3868893266351672318[86] = 0;
   out_3868893266351672318[87] = 0;
   out_3868893266351672318[88] = 0;
   out_3868893266351672318[89] = 0;
   out_3868893266351672318[90] = 0;
   out_3868893266351672318[91] = 0;
   out_3868893266351672318[92] = 0;
   out_3868893266351672318[93] = 0;
   out_3868893266351672318[94] = 0;
   out_3868893266351672318[95] = 1;
   out_3868893266351672318[96] = 0;
   out_3868893266351672318[97] = 0;
   out_3868893266351672318[98] = 0;
   out_3868893266351672318[99] = 0;
   out_3868893266351672318[100] = 0;
   out_3868893266351672318[101] = 0;
   out_3868893266351672318[102] = 0;
   out_3868893266351672318[103] = 0;
   out_3868893266351672318[104] = dt;
   out_3868893266351672318[105] = 0;
   out_3868893266351672318[106] = 0;
   out_3868893266351672318[107] = 0;
   out_3868893266351672318[108] = 0;
   out_3868893266351672318[109] = 0;
   out_3868893266351672318[110] = 0;
   out_3868893266351672318[111] = 0;
   out_3868893266351672318[112] = 0;
   out_3868893266351672318[113] = 0;
   out_3868893266351672318[114] = 1;
   out_3868893266351672318[115] = 0;
   out_3868893266351672318[116] = 0;
   out_3868893266351672318[117] = 0;
   out_3868893266351672318[118] = 0;
   out_3868893266351672318[119] = 0;
   out_3868893266351672318[120] = 0;
   out_3868893266351672318[121] = 0;
   out_3868893266351672318[122] = 0;
   out_3868893266351672318[123] = 0;
   out_3868893266351672318[124] = 0;
   out_3868893266351672318[125] = 0;
   out_3868893266351672318[126] = 0;
   out_3868893266351672318[127] = 0;
   out_3868893266351672318[128] = 0;
   out_3868893266351672318[129] = 0;
   out_3868893266351672318[130] = 0;
   out_3868893266351672318[131] = 0;
   out_3868893266351672318[132] = 0;
   out_3868893266351672318[133] = 1;
   out_3868893266351672318[134] = 0;
   out_3868893266351672318[135] = 0;
   out_3868893266351672318[136] = 0;
   out_3868893266351672318[137] = 0;
   out_3868893266351672318[138] = 0;
   out_3868893266351672318[139] = 0;
   out_3868893266351672318[140] = 0;
   out_3868893266351672318[141] = 0;
   out_3868893266351672318[142] = 0;
   out_3868893266351672318[143] = 0;
   out_3868893266351672318[144] = 0;
   out_3868893266351672318[145] = 0;
   out_3868893266351672318[146] = 0;
   out_3868893266351672318[147] = 0;
   out_3868893266351672318[148] = 0;
   out_3868893266351672318[149] = 0;
   out_3868893266351672318[150] = 0;
   out_3868893266351672318[151] = 0;
   out_3868893266351672318[152] = 1;
   out_3868893266351672318[153] = 0;
   out_3868893266351672318[154] = 0;
   out_3868893266351672318[155] = 0;
   out_3868893266351672318[156] = 0;
   out_3868893266351672318[157] = 0;
   out_3868893266351672318[158] = 0;
   out_3868893266351672318[159] = 0;
   out_3868893266351672318[160] = 0;
   out_3868893266351672318[161] = 0;
   out_3868893266351672318[162] = 0;
   out_3868893266351672318[163] = 0;
   out_3868893266351672318[164] = 0;
   out_3868893266351672318[165] = 0;
   out_3868893266351672318[166] = 0;
   out_3868893266351672318[167] = 0;
   out_3868893266351672318[168] = 0;
   out_3868893266351672318[169] = 0;
   out_3868893266351672318[170] = 0;
   out_3868893266351672318[171] = 1;
   out_3868893266351672318[172] = 0;
   out_3868893266351672318[173] = 0;
   out_3868893266351672318[174] = 0;
   out_3868893266351672318[175] = 0;
   out_3868893266351672318[176] = 0;
   out_3868893266351672318[177] = 0;
   out_3868893266351672318[178] = 0;
   out_3868893266351672318[179] = 0;
   out_3868893266351672318[180] = 0;
   out_3868893266351672318[181] = 0;
   out_3868893266351672318[182] = 0;
   out_3868893266351672318[183] = 0;
   out_3868893266351672318[184] = 0;
   out_3868893266351672318[185] = 0;
   out_3868893266351672318[186] = 0;
   out_3868893266351672318[187] = 0;
   out_3868893266351672318[188] = 0;
   out_3868893266351672318[189] = 0;
   out_3868893266351672318[190] = 1;
   out_3868893266351672318[191] = 0;
   out_3868893266351672318[192] = 0;
   out_3868893266351672318[193] = 0;
   out_3868893266351672318[194] = 0;
   out_3868893266351672318[195] = 0;
   out_3868893266351672318[196] = 0;
   out_3868893266351672318[197] = 0;
   out_3868893266351672318[198] = 0;
   out_3868893266351672318[199] = 0;
   out_3868893266351672318[200] = 0;
   out_3868893266351672318[201] = 0;
   out_3868893266351672318[202] = 0;
   out_3868893266351672318[203] = 0;
   out_3868893266351672318[204] = 0;
   out_3868893266351672318[205] = 0;
   out_3868893266351672318[206] = 0;
   out_3868893266351672318[207] = 0;
   out_3868893266351672318[208] = 0;
   out_3868893266351672318[209] = 1;
   out_3868893266351672318[210] = 0;
   out_3868893266351672318[211] = 0;
   out_3868893266351672318[212] = 0;
   out_3868893266351672318[213] = 0;
   out_3868893266351672318[214] = 0;
   out_3868893266351672318[215] = 0;
   out_3868893266351672318[216] = 0;
   out_3868893266351672318[217] = 0;
   out_3868893266351672318[218] = 0;
   out_3868893266351672318[219] = 0;
   out_3868893266351672318[220] = 0;
   out_3868893266351672318[221] = 0;
   out_3868893266351672318[222] = 0;
   out_3868893266351672318[223] = 0;
   out_3868893266351672318[224] = 0;
   out_3868893266351672318[225] = 0;
   out_3868893266351672318[226] = 0;
   out_3868893266351672318[227] = 0;
   out_3868893266351672318[228] = 1;
   out_3868893266351672318[229] = 0;
   out_3868893266351672318[230] = 0;
   out_3868893266351672318[231] = 0;
   out_3868893266351672318[232] = 0;
   out_3868893266351672318[233] = 0;
   out_3868893266351672318[234] = 0;
   out_3868893266351672318[235] = 0;
   out_3868893266351672318[236] = 0;
   out_3868893266351672318[237] = 0;
   out_3868893266351672318[238] = 0;
   out_3868893266351672318[239] = 0;
   out_3868893266351672318[240] = 0;
   out_3868893266351672318[241] = 0;
   out_3868893266351672318[242] = 0;
   out_3868893266351672318[243] = 0;
   out_3868893266351672318[244] = 0;
   out_3868893266351672318[245] = 0;
   out_3868893266351672318[246] = 0;
   out_3868893266351672318[247] = 1;
   out_3868893266351672318[248] = 0;
   out_3868893266351672318[249] = 0;
   out_3868893266351672318[250] = 0;
   out_3868893266351672318[251] = 0;
   out_3868893266351672318[252] = 0;
   out_3868893266351672318[253] = 0;
   out_3868893266351672318[254] = 0;
   out_3868893266351672318[255] = 0;
   out_3868893266351672318[256] = 0;
   out_3868893266351672318[257] = 0;
   out_3868893266351672318[258] = 0;
   out_3868893266351672318[259] = 0;
   out_3868893266351672318[260] = 0;
   out_3868893266351672318[261] = 0;
   out_3868893266351672318[262] = 0;
   out_3868893266351672318[263] = 0;
   out_3868893266351672318[264] = 0;
   out_3868893266351672318[265] = 0;
   out_3868893266351672318[266] = 1;
   out_3868893266351672318[267] = 0;
   out_3868893266351672318[268] = 0;
   out_3868893266351672318[269] = 0;
   out_3868893266351672318[270] = 0;
   out_3868893266351672318[271] = 0;
   out_3868893266351672318[272] = 0;
   out_3868893266351672318[273] = 0;
   out_3868893266351672318[274] = 0;
   out_3868893266351672318[275] = 0;
   out_3868893266351672318[276] = 0;
   out_3868893266351672318[277] = 0;
   out_3868893266351672318[278] = 0;
   out_3868893266351672318[279] = 0;
   out_3868893266351672318[280] = 0;
   out_3868893266351672318[281] = 0;
   out_3868893266351672318[282] = 0;
   out_3868893266351672318[283] = 0;
   out_3868893266351672318[284] = 0;
   out_3868893266351672318[285] = 1;
   out_3868893266351672318[286] = 0;
   out_3868893266351672318[287] = 0;
   out_3868893266351672318[288] = 0;
   out_3868893266351672318[289] = 0;
   out_3868893266351672318[290] = 0;
   out_3868893266351672318[291] = 0;
   out_3868893266351672318[292] = 0;
   out_3868893266351672318[293] = 0;
   out_3868893266351672318[294] = 0;
   out_3868893266351672318[295] = 0;
   out_3868893266351672318[296] = 0;
   out_3868893266351672318[297] = 0;
   out_3868893266351672318[298] = 0;
   out_3868893266351672318[299] = 0;
   out_3868893266351672318[300] = 0;
   out_3868893266351672318[301] = 0;
   out_3868893266351672318[302] = 0;
   out_3868893266351672318[303] = 0;
   out_3868893266351672318[304] = 1;
   out_3868893266351672318[305] = 0;
   out_3868893266351672318[306] = 0;
   out_3868893266351672318[307] = 0;
   out_3868893266351672318[308] = 0;
   out_3868893266351672318[309] = 0;
   out_3868893266351672318[310] = 0;
   out_3868893266351672318[311] = 0;
   out_3868893266351672318[312] = 0;
   out_3868893266351672318[313] = 0;
   out_3868893266351672318[314] = 0;
   out_3868893266351672318[315] = 0;
   out_3868893266351672318[316] = 0;
   out_3868893266351672318[317] = 0;
   out_3868893266351672318[318] = 0;
   out_3868893266351672318[319] = 0;
   out_3868893266351672318[320] = 0;
   out_3868893266351672318[321] = 0;
   out_3868893266351672318[322] = 0;
   out_3868893266351672318[323] = 1;
}
void h_4(double *state, double *unused, double *out_3429300554144489401) {
   out_3429300554144489401[0] = state[6] + state[9];
   out_3429300554144489401[1] = state[7] + state[10];
   out_3429300554144489401[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_4793007803588962681) {
   out_4793007803588962681[0] = 0;
   out_4793007803588962681[1] = 0;
   out_4793007803588962681[2] = 0;
   out_4793007803588962681[3] = 0;
   out_4793007803588962681[4] = 0;
   out_4793007803588962681[5] = 0;
   out_4793007803588962681[6] = 1;
   out_4793007803588962681[7] = 0;
   out_4793007803588962681[8] = 0;
   out_4793007803588962681[9] = 1;
   out_4793007803588962681[10] = 0;
   out_4793007803588962681[11] = 0;
   out_4793007803588962681[12] = 0;
   out_4793007803588962681[13] = 0;
   out_4793007803588962681[14] = 0;
   out_4793007803588962681[15] = 0;
   out_4793007803588962681[16] = 0;
   out_4793007803588962681[17] = 0;
   out_4793007803588962681[18] = 0;
   out_4793007803588962681[19] = 0;
   out_4793007803588962681[20] = 0;
   out_4793007803588962681[21] = 0;
   out_4793007803588962681[22] = 0;
   out_4793007803588962681[23] = 0;
   out_4793007803588962681[24] = 0;
   out_4793007803588962681[25] = 1;
   out_4793007803588962681[26] = 0;
   out_4793007803588962681[27] = 0;
   out_4793007803588962681[28] = 1;
   out_4793007803588962681[29] = 0;
   out_4793007803588962681[30] = 0;
   out_4793007803588962681[31] = 0;
   out_4793007803588962681[32] = 0;
   out_4793007803588962681[33] = 0;
   out_4793007803588962681[34] = 0;
   out_4793007803588962681[35] = 0;
   out_4793007803588962681[36] = 0;
   out_4793007803588962681[37] = 0;
   out_4793007803588962681[38] = 0;
   out_4793007803588962681[39] = 0;
   out_4793007803588962681[40] = 0;
   out_4793007803588962681[41] = 0;
   out_4793007803588962681[42] = 0;
   out_4793007803588962681[43] = 0;
   out_4793007803588962681[44] = 1;
   out_4793007803588962681[45] = 0;
   out_4793007803588962681[46] = 0;
   out_4793007803588962681[47] = 1;
   out_4793007803588962681[48] = 0;
   out_4793007803588962681[49] = 0;
   out_4793007803588962681[50] = 0;
   out_4793007803588962681[51] = 0;
   out_4793007803588962681[52] = 0;
   out_4793007803588962681[53] = 0;
}
void h_10(double *state, double *unused, double *out_7327774434241835764) {
   out_7327774434241835764[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_7327774434241835764[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_7327774434241835764[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_7796909567096389202) {
   out_7796909567096389202[0] = 0;
   out_7796909567096389202[1] = 9.8100000000000005*cos(state[1]);
   out_7796909567096389202[2] = 0;
   out_7796909567096389202[3] = 0;
   out_7796909567096389202[4] = -state[8];
   out_7796909567096389202[5] = state[7];
   out_7796909567096389202[6] = 0;
   out_7796909567096389202[7] = state[5];
   out_7796909567096389202[8] = -state[4];
   out_7796909567096389202[9] = 0;
   out_7796909567096389202[10] = 0;
   out_7796909567096389202[11] = 0;
   out_7796909567096389202[12] = 1;
   out_7796909567096389202[13] = 0;
   out_7796909567096389202[14] = 0;
   out_7796909567096389202[15] = 1;
   out_7796909567096389202[16] = 0;
   out_7796909567096389202[17] = 0;
   out_7796909567096389202[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_7796909567096389202[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_7796909567096389202[20] = 0;
   out_7796909567096389202[21] = state[8];
   out_7796909567096389202[22] = 0;
   out_7796909567096389202[23] = -state[6];
   out_7796909567096389202[24] = -state[5];
   out_7796909567096389202[25] = 0;
   out_7796909567096389202[26] = state[3];
   out_7796909567096389202[27] = 0;
   out_7796909567096389202[28] = 0;
   out_7796909567096389202[29] = 0;
   out_7796909567096389202[30] = 0;
   out_7796909567096389202[31] = 1;
   out_7796909567096389202[32] = 0;
   out_7796909567096389202[33] = 0;
   out_7796909567096389202[34] = 1;
   out_7796909567096389202[35] = 0;
   out_7796909567096389202[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_7796909567096389202[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_7796909567096389202[38] = 0;
   out_7796909567096389202[39] = -state[7];
   out_7796909567096389202[40] = state[6];
   out_7796909567096389202[41] = 0;
   out_7796909567096389202[42] = state[4];
   out_7796909567096389202[43] = -state[3];
   out_7796909567096389202[44] = 0;
   out_7796909567096389202[45] = 0;
   out_7796909567096389202[46] = 0;
   out_7796909567096389202[47] = 0;
   out_7796909567096389202[48] = 0;
   out_7796909567096389202[49] = 0;
   out_7796909567096389202[50] = 1;
   out_7796909567096389202[51] = 0;
   out_7796909567096389202[52] = 0;
   out_7796909567096389202[53] = 1;
}
void h_13(double *state, double *unused, double *out_6627638304735424459) {
   out_6627638304735424459[0] = state[3];
   out_6627638304735424459[1] = state[4];
   out_6627638304735424459[2] = state[5];
}
void H_13(double *state, double *unused, double *out_2817623404727738248) {
   out_2817623404727738248[0] = 0;
   out_2817623404727738248[1] = 0;
   out_2817623404727738248[2] = 0;
   out_2817623404727738248[3] = 1;
   out_2817623404727738248[4] = 0;
   out_2817623404727738248[5] = 0;
   out_2817623404727738248[6] = 0;
   out_2817623404727738248[7] = 0;
   out_2817623404727738248[8] = 0;
   out_2817623404727738248[9] = 0;
   out_2817623404727738248[10] = 0;
   out_2817623404727738248[11] = 0;
   out_2817623404727738248[12] = 0;
   out_2817623404727738248[13] = 0;
   out_2817623404727738248[14] = 0;
   out_2817623404727738248[15] = 0;
   out_2817623404727738248[16] = 0;
   out_2817623404727738248[17] = 0;
   out_2817623404727738248[18] = 0;
   out_2817623404727738248[19] = 0;
   out_2817623404727738248[20] = 0;
   out_2817623404727738248[21] = 0;
   out_2817623404727738248[22] = 1;
   out_2817623404727738248[23] = 0;
   out_2817623404727738248[24] = 0;
   out_2817623404727738248[25] = 0;
   out_2817623404727738248[26] = 0;
   out_2817623404727738248[27] = 0;
   out_2817623404727738248[28] = 0;
   out_2817623404727738248[29] = 0;
   out_2817623404727738248[30] = 0;
   out_2817623404727738248[31] = 0;
   out_2817623404727738248[32] = 0;
   out_2817623404727738248[33] = 0;
   out_2817623404727738248[34] = 0;
   out_2817623404727738248[35] = 0;
   out_2817623404727738248[36] = 0;
   out_2817623404727738248[37] = 0;
   out_2817623404727738248[38] = 0;
   out_2817623404727738248[39] = 0;
   out_2817623404727738248[40] = 0;
   out_2817623404727738248[41] = 1;
   out_2817623404727738248[42] = 0;
   out_2817623404727738248[43] = 0;
   out_2817623404727738248[44] = 0;
   out_2817623404727738248[45] = 0;
   out_2817623404727738248[46] = 0;
   out_2817623404727738248[47] = 0;
   out_2817623404727738248[48] = 0;
   out_2817623404727738248[49] = 0;
   out_2817623404727738248[50] = 0;
   out_2817623404727738248[51] = 0;
   out_2817623404727738248[52] = 0;
   out_2817623404727738248[53] = 0;
}
void h_14(double *state, double *unused, double *out_6949151146086683758) {
   out_6949151146086683758[0] = state[6];
   out_6949151146086683758[1] = state[7];
   out_6949151146086683758[2] = state[8];
}
void H_14(double *state, double *unused, double *out_7875796235884334977) {
   out_7875796235884334977[0] = 0;
   out_7875796235884334977[1] = 0;
   out_7875796235884334977[2] = 0;
   out_7875796235884334977[3] = 0;
   out_7875796235884334977[4] = 0;
   out_7875796235884334977[5] = 0;
   out_7875796235884334977[6] = 1;
   out_7875796235884334977[7] = 0;
   out_7875796235884334977[8] = 0;
   out_7875796235884334977[9] = 0;
   out_7875796235884334977[10] = 0;
   out_7875796235884334977[11] = 0;
   out_7875796235884334977[12] = 0;
   out_7875796235884334977[13] = 0;
   out_7875796235884334977[14] = 0;
   out_7875796235884334977[15] = 0;
   out_7875796235884334977[16] = 0;
   out_7875796235884334977[17] = 0;
   out_7875796235884334977[18] = 0;
   out_7875796235884334977[19] = 0;
   out_7875796235884334977[20] = 0;
   out_7875796235884334977[21] = 0;
   out_7875796235884334977[22] = 0;
   out_7875796235884334977[23] = 0;
   out_7875796235884334977[24] = 0;
   out_7875796235884334977[25] = 1;
   out_7875796235884334977[26] = 0;
   out_7875796235884334977[27] = 0;
   out_7875796235884334977[28] = 0;
   out_7875796235884334977[29] = 0;
   out_7875796235884334977[30] = 0;
   out_7875796235884334977[31] = 0;
   out_7875796235884334977[32] = 0;
   out_7875796235884334977[33] = 0;
   out_7875796235884334977[34] = 0;
   out_7875796235884334977[35] = 0;
   out_7875796235884334977[36] = 0;
   out_7875796235884334977[37] = 0;
   out_7875796235884334977[38] = 0;
   out_7875796235884334977[39] = 0;
   out_7875796235884334977[40] = 0;
   out_7875796235884334977[41] = 0;
   out_7875796235884334977[42] = 0;
   out_7875796235884334977[43] = 0;
   out_7875796235884334977[44] = 1;
   out_7875796235884334977[45] = 0;
   out_7875796235884334977[46] = 0;
   out_7875796235884334977[47] = 0;
   out_7875796235884334977[48] = 0;
   out_7875796235884334977[49] = 0;
   out_7875796235884334977[50] = 0;
   out_7875796235884334977[51] = 0;
   out_7875796235884334977[52] = 0;
   out_7875796235884334977[53] = 0;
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
void pose_err_fun(double *nom_x, double *delta_x, double *out_1239566335270839442) {
  err_fun(nom_x, delta_x, out_1239566335270839442);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_8113006931846219778) {
  inv_err_fun(nom_x, true_x, out_8113006931846219778);
}
void pose_H_mod_fun(double *state, double *out_5547168805643675288) {
  H_mod_fun(state, out_5547168805643675288);
}
void pose_f_fun(double *state, double dt, double *out_4973403565179898135) {
  f_fun(state,  dt, out_4973403565179898135);
}
void pose_F_fun(double *state, double dt, double *out_3868893266351672318) {
  F_fun(state,  dt, out_3868893266351672318);
}
void pose_h_4(double *state, double *unused, double *out_3429300554144489401) {
  h_4(state, unused, out_3429300554144489401);
}
void pose_H_4(double *state, double *unused, double *out_4793007803588962681) {
  H_4(state, unused, out_4793007803588962681);
}
void pose_h_10(double *state, double *unused, double *out_7327774434241835764) {
  h_10(state, unused, out_7327774434241835764);
}
void pose_H_10(double *state, double *unused, double *out_7796909567096389202) {
  H_10(state, unused, out_7796909567096389202);
}
void pose_h_13(double *state, double *unused, double *out_6627638304735424459) {
  h_13(state, unused, out_6627638304735424459);
}
void pose_H_13(double *state, double *unused, double *out_2817623404727738248) {
  H_13(state, unused, out_2817623404727738248);
}
void pose_h_14(double *state, double *unused, double *out_6949151146086683758) {
  h_14(state, unused, out_6949151146086683758);
}
void pose_H_14(double *state, double *unused, double *out_7875796235884334977) {
  H_14(state, unused, out_7875796235884334977);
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
