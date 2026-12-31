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
void err_fun(double *nom_x, double *delta_x, double *out_6071321987732320996) {
   out_6071321987732320996[0] = delta_x[0] + nom_x[0];
   out_6071321987732320996[1] = delta_x[1] + nom_x[1];
   out_6071321987732320996[2] = delta_x[2] + nom_x[2];
   out_6071321987732320996[3] = delta_x[3] + nom_x[3];
   out_6071321987732320996[4] = delta_x[4] + nom_x[4];
   out_6071321987732320996[5] = delta_x[5] + nom_x[5];
   out_6071321987732320996[6] = delta_x[6] + nom_x[6];
   out_6071321987732320996[7] = delta_x[7] + nom_x[7];
   out_6071321987732320996[8] = delta_x[8] + nom_x[8];
   out_6071321987732320996[9] = delta_x[9] + nom_x[9];
   out_6071321987732320996[10] = delta_x[10] + nom_x[10];
   out_6071321987732320996[11] = delta_x[11] + nom_x[11];
   out_6071321987732320996[12] = delta_x[12] + nom_x[12];
   out_6071321987732320996[13] = delta_x[13] + nom_x[13];
   out_6071321987732320996[14] = delta_x[14] + nom_x[14];
   out_6071321987732320996[15] = delta_x[15] + nom_x[15];
   out_6071321987732320996[16] = delta_x[16] + nom_x[16];
   out_6071321987732320996[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_3574039435637465444) {
   out_3574039435637465444[0] = -nom_x[0] + true_x[0];
   out_3574039435637465444[1] = -nom_x[1] + true_x[1];
   out_3574039435637465444[2] = -nom_x[2] + true_x[2];
   out_3574039435637465444[3] = -nom_x[3] + true_x[3];
   out_3574039435637465444[4] = -nom_x[4] + true_x[4];
   out_3574039435637465444[5] = -nom_x[5] + true_x[5];
   out_3574039435637465444[6] = -nom_x[6] + true_x[6];
   out_3574039435637465444[7] = -nom_x[7] + true_x[7];
   out_3574039435637465444[8] = -nom_x[8] + true_x[8];
   out_3574039435637465444[9] = -nom_x[9] + true_x[9];
   out_3574039435637465444[10] = -nom_x[10] + true_x[10];
   out_3574039435637465444[11] = -nom_x[11] + true_x[11];
   out_3574039435637465444[12] = -nom_x[12] + true_x[12];
   out_3574039435637465444[13] = -nom_x[13] + true_x[13];
   out_3574039435637465444[14] = -nom_x[14] + true_x[14];
   out_3574039435637465444[15] = -nom_x[15] + true_x[15];
   out_3574039435637465444[16] = -nom_x[16] + true_x[16];
   out_3574039435637465444[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_2395713174626246819) {
   out_2395713174626246819[0] = 1.0;
   out_2395713174626246819[1] = 0.0;
   out_2395713174626246819[2] = 0.0;
   out_2395713174626246819[3] = 0.0;
   out_2395713174626246819[4] = 0.0;
   out_2395713174626246819[5] = 0.0;
   out_2395713174626246819[6] = 0.0;
   out_2395713174626246819[7] = 0.0;
   out_2395713174626246819[8] = 0.0;
   out_2395713174626246819[9] = 0.0;
   out_2395713174626246819[10] = 0.0;
   out_2395713174626246819[11] = 0.0;
   out_2395713174626246819[12] = 0.0;
   out_2395713174626246819[13] = 0.0;
   out_2395713174626246819[14] = 0.0;
   out_2395713174626246819[15] = 0.0;
   out_2395713174626246819[16] = 0.0;
   out_2395713174626246819[17] = 0.0;
   out_2395713174626246819[18] = 0.0;
   out_2395713174626246819[19] = 1.0;
   out_2395713174626246819[20] = 0.0;
   out_2395713174626246819[21] = 0.0;
   out_2395713174626246819[22] = 0.0;
   out_2395713174626246819[23] = 0.0;
   out_2395713174626246819[24] = 0.0;
   out_2395713174626246819[25] = 0.0;
   out_2395713174626246819[26] = 0.0;
   out_2395713174626246819[27] = 0.0;
   out_2395713174626246819[28] = 0.0;
   out_2395713174626246819[29] = 0.0;
   out_2395713174626246819[30] = 0.0;
   out_2395713174626246819[31] = 0.0;
   out_2395713174626246819[32] = 0.0;
   out_2395713174626246819[33] = 0.0;
   out_2395713174626246819[34] = 0.0;
   out_2395713174626246819[35] = 0.0;
   out_2395713174626246819[36] = 0.0;
   out_2395713174626246819[37] = 0.0;
   out_2395713174626246819[38] = 1.0;
   out_2395713174626246819[39] = 0.0;
   out_2395713174626246819[40] = 0.0;
   out_2395713174626246819[41] = 0.0;
   out_2395713174626246819[42] = 0.0;
   out_2395713174626246819[43] = 0.0;
   out_2395713174626246819[44] = 0.0;
   out_2395713174626246819[45] = 0.0;
   out_2395713174626246819[46] = 0.0;
   out_2395713174626246819[47] = 0.0;
   out_2395713174626246819[48] = 0.0;
   out_2395713174626246819[49] = 0.0;
   out_2395713174626246819[50] = 0.0;
   out_2395713174626246819[51] = 0.0;
   out_2395713174626246819[52] = 0.0;
   out_2395713174626246819[53] = 0.0;
   out_2395713174626246819[54] = 0.0;
   out_2395713174626246819[55] = 0.0;
   out_2395713174626246819[56] = 0.0;
   out_2395713174626246819[57] = 1.0;
   out_2395713174626246819[58] = 0.0;
   out_2395713174626246819[59] = 0.0;
   out_2395713174626246819[60] = 0.0;
   out_2395713174626246819[61] = 0.0;
   out_2395713174626246819[62] = 0.0;
   out_2395713174626246819[63] = 0.0;
   out_2395713174626246819[64] = 0.0;
   out_2395713174626246819[65] = 0.0;
   out_2395713174626246819[66] = 0.0;
   out_2395713174626246819[67] = 0.0;
   out_2395713174626246819[68] = 0.0;
   out_2395713174626246819[69] = 0.0;
   out_2395713174626246819[70] = 0.0;
   out_2395713174626246819[71] = 0.0;
   out_2395713174626246819[72] = 0.0;
   out_2395713174626246819[73] = 0.0;
   out_2395713174626246819[74] = 0.0;
   out_2395713174626246819[75] = 0.0;
   out_2395713174626246819[76] = 1.0;
   out_2395713174626246819[77] = 0.0;
   out_2395713174626246819[78] = 0.0;
   out_2395713174626246819[79] = 0.0;
   out_2395713174626246819[80] = 0.0;
   out_2395713174626246819[81] = 0.0;
   out_2395713174626246819[82] = 0.0;
   out_2395713174626246819[83] = 0.0;
   out_2395713174626246819[84] = 0.0;
   out_2395713174626246819[85] = 0.0;
   out_2395713174626246819[86] = 0.0;
   out_2395713174626246819[87] = 0.0;
   out_2395713174626246819[88] = 0.0;
   out_2395713174626246819[89] = 0.0;
   out_2395713174626246819[90] = 0.0;
   out_2395713174626246819[91] = 0.0;
   out_2395713174626246819[92] = 0.0;
   out_2395713174626246819[93] = 0.0;
   out_2395713174626246819[94] = 0.0;
   out_2395713174626246819[95] = 1.0;
   out_2395713174626246819[96] = 0.0;
   out_2395713174626246819[97] = 0.0;
   out_2395713174626246819[98] = 0.0;
   out_2395713174626246819[99] = 0.0;
   out_2395713174626246819[100] = 0.0;
   out_2395713174626246819[101] = 0.0;
   out_2395713174626246819[102] = 0.0;
   out_2395713174626246819[103] = 0.0;
   out_2395713174626246819[104] = 0.0;
   out_2395713174626246819[105] = 0.0;
   out_2395713174626246819[106] = 0.0;
   out_2395713174626246819[107] = 0.0;
   out_2395713174626246819[108] = 0.0;
   out_2395713174626246819[109] = 0.0;
   out_2395713174626246819[110] = 0.0;
   out_2395713174626246819[111] = 0.0;
   out_2395713174626246819[112] = 0.0;
   out_2395713174626246819[113] = 0.0;
   out_2395713174626246819[114] = 1.0;
   out_2395713174626246819[115] = 0.0;
   out_2395713174626246819[116] = 0.0;
   out_2395713174626246819[117] = 0.0;
   out_2395713174626246819[118] = 0.0;
   out_2395713174626246819[119] = 0.0;
   out_2395713174626246819[120] = 0.0;
   out_2395713174626246819[121] = 0.0;
   out_2395713174626246819[122] = 0.0;
   out_2395713174626246819[123] = 0.0;
   out_2395713174626246819[124] = 0.0;
   out_2395713174626246819[125] = 0.0;
   out_2395713174626246819[126] = 0.0;
   out_2395713174626246819[127] = 0.0;
   out_2395713174626246819[128] = 0.0;
   out_2395713174626246819[129] = 0.0;
   out_2395713174626246819[130] = 0.0;
   out_2395713174626246819[131] = 0.0;
   out_2395713174626246819[132] = 0.0;
   out_2395713174626246819[133] = 1.0;
   out_2395713174626246819[134] = 0.0;
   out_2395713174626246819[135] = 0.0;
   out_2395713174626246819[136] = 0.0;
   out_2395713174626246819[137] = 0.0;
   out_2395713174626246819[138] = 0.0;
   out_2395713174626246819[139] = 0.0;
   out_2395713174626246819[140] = 0.0;
   out_2395713174626246819[141] = 0.0;
   out_2395713174626246819[142] = 0.0;
   out_2395713174626246819[143] = 0.0;
   out_2395713174626246819[144] = 0.0;
   out_2395713174626246819[145] = 0.0;
   out_2395713174626246819[146] = 0.0;
   out_2395713174626246819[147] = 0.0;
   out_2395713174626246819[148] = 0.0;
   out_2395713174626246819[149] = 0.0;
   out_2395713174626246819[150] = 0.0;
   out_2395713174626246819[151] = 0.0;
   out_2395713174626246819[152] = 1.0;
   out_2395713174626246819[153] = 0.0;
   out_2395713174626246819[154] = 0.0;
   out_2395713174626246819[155] = 0.0;
   out_2395713174626246819[156] = 0.0;
   out_2395713174626246819[157] = 0.0;
   out_2395713174626246819[158] = 0.0;
   out_2395713174626246819[159] = 0.0;
   out_2395713174626246819[160] = 0.0;
   out_2395713174626246819[161] = 0.0;
   out_2395713174626246819[162] = 0.0;
   out_2395713174626246819[163] = 0.0;
   out_2395713174626246819[164] = 0.0;
   out_2395713174626246819[165] = 0.0;
   out_2395713174626246819[166] = 0.0;
   out_2395713174626246819[167] = 0.0;
   out_2395713174626246819[168] = 0.0;
   out_2395713174626246819[169] = 0.0;
   out_2395713174626246819[170] = 0.0;
   out_2395713174626246819[171] = 1.0;
   out_2395713174626246819[172] = 0.0;
   out_2395713174626246819[173] = 0.0;
   out_2395713174626246819[174] = 0.0;
   out_2395713174626246819[175] = 0.0;
   out_2395713174626246819[176] = 0.0;
   out_2395713174626246819[177] = 0.0;
   out_2395713174626246819[178] = 0.0;
   out_2395713174626246819[179] = 0.0;
   out_2395713174626246819[180] = 0.0;
   out_2395713174626246819[181] = 0.0;
   out_2395713174626246819[182] = 0.0;
   out_2395713174626246819[183] = 0.0;
   out_2395713174626246819[184] = 0.0;
   out_2395713174626246819[185] = 0.0;
   out_2395713174626246819[186] = 0.0;
   out_2395713174626246819[187] = 0.0;
   out_2395713174626246819[188] = 0.0;
   out_2395713174626246819[189] = 0.0;
   out_2395713174626246819[190] = 1.0;
   out_2395713174626246819[191] = 0.0;
   out_2395713174626246819[192] = 0.0;
   out_2395713174626246819[193] = 0.0;
   out_2395713174626246819[194] = 0.0;
   out_2395713174626246819[195] = 0.0;
   out_2395713174626246819[196] = 0.0;
   out_2395713174626246819[197] = 0.0;
   out_2395713174626246819[198] = 0.0;
   out_2395713174626246819[199] = 0.0;
   out_2395713174626246819[200] = 0.0;
   out_2395713174626246819[201] = 0.0;
   out_2395713174626246819[202] = 0.0;
   out_2395713174626246819[203] = 0.0;
   out_2395713174626246819[204] = 0.0;
   out_2395713174626246819[205] = 0.0;
   out_2395713174626246819[206] = 0.0;
   out_2395713174626246819[207] = 0.0;
   out_2395713174626246819[208] = 0.0;
   out_2395713174626246819[209] = 1.0;
   out_2395713174626246819[210] = 0.0;
   out_2395713174626246819[211] = 0.0;
   out_2395713174626246819[212] = 0.0;
   out_2395713174626246819[213] = 0.0;
   out_2395713174626246819[214] = 0.0;
   out_2395713174626246819[215] = 0.0;
   out_2395713174626246819[216] = 0.0;
   out_2395713174626246819[217] = 0.0;
   out_2395713174626246819[218] = 0.0;
   out_2395713174626246819[219] = 0.0;
   out_2395713174626246819[220] = 0.0;
   out_2395713174626246819[221] = 0.0;
   out_2395713174626246819[222] = 0.0;
   out_2395713174626246819[223] = 0.0;
   out_2395713174626246819[224] = 0.0;
   out_2395713174626246819[225] = 0.0;
   out_2395713174626246819[226] = 0.0;
   out_2395713174626246819[227] = 0.0;
   out_2395713174626246819[228] = 1.0;
   out_2395713174626246819[229] = 0.0;
   out_2395713174626246819[230] = 0.0;
   out_2395713174626246819[231] = 0.0;
   out_2395713174626246819[232] = 0.0;
   out_2395713174626246819[233] = 0.0;
   out_2395713174626246819[234] = 0.0;
   out_2395713174626246819[235] = 0.0;
   out_2395713174626246819[236] = 0.0;
   out_2395713174626246819[237] = 0.0;
   out_2395713174626246819[238] = 0.0;
   out_2395713174626246819[239] = 0.0;
   out_2395713174626246819[240] = 0.0;
   out_2395713174626246819[241] = 0.0;
   out_2395713174626246819[242] = 0.0;
   out_2395713174626246819[243] = 0.0;
   out_2395713174626246819[244] = 0.0;
   out_2395713174626246819[245] = 0.0;
   out_2395713174626246819[246] = 0.0;
   out_2395713174626246819[247] = 1.0;
   out_2395713174626246819[248] = 0.0;
   out_2395713174626246819[249] = 0.0;
   out_2395713174626246819[250] = 0.0;
   out_2395713174626246819[251] = 0.0;
   out_2395713174626246819[252] = 0.0;
   out_2395713174626246819[253] = 0.0;
   out_2395713174626246819[254] = 0.0;
   out_2395713174626246819[255] = 0.0;
   out_2395713174626246819[256] = 0.0;
   out_2395713174626246819[257] = 0.0;
   out_2395713174626246819[258] = 0.0;
   out_2395713174626246819[259] = 0.0;
   out_2395713174626246819[260] = 0.0;
   out_2395713174626246819[261] = 0.0;
   out_2395713174626246819[262] = 0.0;
   out_2395713174626246819[263] = 0.0;
   out_2395713174626246819[264] = 0.0;
   out_2395713174626246819[265] = 0.0;
   out_2395713174626246819[266] = 1.0;
   out_2395713174626246819[267] = 0.0;
   out_2395713174626246819[268] = 0.0;
   out_2395713174626246819[269] = 0.0;
   out_2395713174626246819[270] = 0.0;
   out_2395713174626246819[271] = 0.0;
   out_2395713174626246819[272] = 0.0;
   out_2395713174626246819[273] = 0.0;
   out_2395713174626246819[274] = 0.0;
   out_2395713174626246819[275] = 0.0;
   out_2395713174626246819[276] = 0.0;
   out_2395713174626246819[277] = 0.0;
   out_2395713174626246819[278] = 0.0;
   out_2395713174626246819[279] = 0.0;
   out_2395713174626246819[280] = 0.0;
   out_2395713174626246819[281] = 0.0;
   out_2395713174626246819[282] = 0.0;
   out_2395713174626246819[283] = 0.0;
   out_2395713174626246819[284] = 0.0;
   out_2395713174626246819[285] = 1.0;
   out_2395713174626246819[286] = 0.0;
   out_2395713174626246819[287] = 0.0;
   out_2395713174626246819[288] = 0.0;
   out_2395713174626246819[289] = 0.0;
   out_2395713174626246819[290] = 0.0;
   out_2395713174626246819[291] = 0.0;
   out_2395713174626246819[292] = 0.0;
   out_2395713174626246819[293] = 0.0;
   out_2395713174626246819[294] = 0.0;
   out_2395713174626246819[295] = 0.0;
   out_2395713174626246819[296] = 0.0;
   out_2395713174626246819[297] = 0.0;
   out_2395713174626246819[298] = 0.0;
   out_2395713174626246819[299] = 0.0;
   out_2395713174626246819[300] = 0.0;
   out_2395713174626246819[301] = 0.0;
   out_2395713174626246819[302] = 0.0;
   out_2395713174626246819[303] = 0.0;
   out_2395713174626246819[304] = 1.0;
   out_2395713174626246819[305] = 0.0;
   out_2395713174626246819[306] = 0.0;
   out_2395713174626246819[307] = 0.0;
   out_2395713174626246819[308] = 0.0;
   out_2395713174626246819[309] = 0.0;
   out_2395713174626246819[310] = 0.0;
   out_2395713174626246819[311] = 0.0;
   out_2395713174626246819[312] = 0.0;
   out_2395713174626246819[313] = 0.0;
   out_2395713174626246819[314] = 0.0;
   out_2395713174626246819[315] = 0.0;
   out_2395713174626246819[316] = 0.0;
   out_2395713174626246819[317] = 0.0;
   out_2395713174626246819[318] = 0.0;
   out_2395713174626246819[319] = 0.0;
   out_2395713174626246819[320] = 0.0;
   out_2395713174626246819[321] = 0.0;
   out_2395713174626246819[322] = 0.0;
   out_2395713174626246819[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_60450475331934071) {
   out_60450475331934071[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_60450475331934071[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_60450475331934071[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_60450475331934071[3] = dt*state[12] + state[3];
   out_60450475331934071[4] = dt*state[13] + state[4];
   out_60450475331934071[5] = dt*state[14] + state[5];
   out_60450475331934071[6] = state[6];
   out_60450475331934071[7] = state[7];
   out_60450475331934071[8] = state[8];
   out_60450475331934071[9] = state[9];
   out_60450475331934071[10] = state[10];
   out_60450475331934071[11] = state[11];
   out_60450475331934071[12] = state[12];
   out_60450475331934071[13] = state[13];
   out_60450475331934071[14] = state[14];
   out_60450475331934071[15] = state[15];
   out_60450475331934071[16] = state[16];
   out_60450475331934071[17] = state[17];
}
void F_fun(double *state, double dt, double *out_8817908405860859803) {
   out_8817908405860859803[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_8817908405860859803[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_8817908405860859803[2] = 0;
   out_8817908405860859803[3] = 0;
   out_8817908405860859803[4] = 0;
   out_8817908405860859803[5] = 0;
   out_8817908405860859803[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_8817908405860859803[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_8817908405860859803[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_8817908405860859803[9] = 0;
   out_8817908405860859803[10] = 0;
   out_8817908405860859803[11] = 0;
   out_8817908405860859803[12] = 0;
   out_8817908405860859803[13] = 0;
   out_8817908405860859803[14] = 0;
   out_8817908405860859803[15] = 0;
   out_8817908405860859803[16] = 0;
   out_8817908405860859803[17] = 0;
   out_8817908405860859803[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_8817908405860859803[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_8817908405860859803[20] = 0;
   out_8817908405860859803[21] = 0;
   out_8817908405860859803[22] = 0;
   out_8817908405860859803[23] = 0;
   out_8817908405860859803[24] = 0;
   out_8817908405860859803[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_8817908405860859803[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_8817908405860859803[27] = 0;
   out_8817908405860859803[28] = 0;
   out_8817908405860859803[29] = 0;
   out_8817908405860859803[30] = 0;
   out_8817908405860859803[31] = 0;
   out_8817908405860859803[32] = 0;
   out_8817908405860859803[33] = 0;
   out_8817908405860859803[34] = 0;
   out_8817908405860859803[35] = 0;
   out_8817908405860859803[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_8817908405860859803[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_8817908405860859803[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_8817908405860859803[39] = 0;
   out_8817908405860859803[40] = 0;
   out_8817908405860859803[41] = 0;
   out_8817908405860859803[42] = 0;
   out_8817908405860859803[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_8817908405860859803[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_8817908405860859803[45] = 0;
   out_8817908405860859803[46] = 0;
   out_8817908405860859803[47] = 0;
   out_8817908405860859803[48] = 0;
   out_8817908405860859803[49] = 0;
   out_8817908405860859803[50] = 0;
   out_8817908405860859803[51] = 0;
   out_8817908405860859803[52] = 0;
   out_8817908405860859803[53] = 0;
   out_8817908405860859803[54] = 0;
   out_8817908405860859803[55] = 0;
   out_8817908405860859803[56] = 0;
   out_8817908405860859803[57] = 1;
   out_8817908405860859803[58] = 0;
   out_8817908405860859803[59] = 0;
   out_8817908405860859803[60] = 0;
   out_8817908405860859803[61] = 0;
   out_8817908405860859803[62] = 0;
   out_8817908405860859803[63] = 0;
   out_8817908405860859803[64] = 0;
   out_8817908405860859803[65] = 0;
   out_8817908405860859803[66] = dt;
   out_8817908405860859803[67] = 0;
   out_8817908405860859803[68] = 0;
   out_8817908405860859803[69] = 0;
   out_8817908405860859803[70] = 0;
   out_8817908405860859803[71] = 0;
   out_8817908405860859803[72] = 0;
   out_8817908405860859803[73] = 0;
   out_8817908405860859803[74] = 0;
   out_8817908405860859803[75] = 0;
   out_8817908405860859803[76] = 1;
   out_8817908405860859803[77] = 0;
   out_8817908405860859803[78] = 0;
   out_8817908405860859803[79] = 0;
   out_8817908405860859803[80] = 0;
   out_8817908405860859803[81] = 0;
   out_8817908405860859803[82] = 0;
   out_8817908405860859803[83] = 0;
   out_8817908405860859803[84] = 0;
   out_8817908405860859803[85] = dt;
   out_8817908405860859803[86] = 0;
   out_8817908405860859803[87] = 0;
   out_8817908405860859803[88] = 0;
   out_8817908405860859803[89] = 0;
   out_8817908405860859803[90] = 0;
   out_8817908405860859803[91] = 0;
   out_8817908405860859803[92] = 0;
   out_8817908405860859803[93] = 0;
   out_8817908405860859803[94] = 0;
   out_8817908405860859803[95] = 1;
   out_8817908405860859803[96] = 0;
   out_8817908405860859803[97] = 0;
   out_8817908405860859803[98] = 0;
   out_8817908405860859803[99] = 0;
   out_8817908405860859803[100] = 0;
   out_8817908405860859803[101] = 0;
   out_8817908405860859803[102] = 0;
   out_8817908405860859803[103] = 0;
   out_8817908405860859803[104] = dt;
   out_8817908405860859803[105] = 0;
   out_8817908405860859803[106] = 0;
   out_8817908405860859803[107] = 0;
   out_8817908405860859803[108] = 0;
   out_8817908405860859803[109] = 0;
   out_8817908405860859803[110] = 0;
   out_8817908405860859803[111] = 0;
   out_8817908405860859803[112] = 0;
   out_8817908405860859803[113] = 0;
   out_8817908405860859803[114] = 1;
   out_8817908405860859803[115] = 0;
   out_8817908405860859803[116] = 0;
   out_8817908405860859803[117] = 0;
   out_8817908405860859803[118] = 0;
   out_8817908405860859803[119] = 0;
   out_8817908405860859803[120] = 0;
   out_8817908405860859803[121] = 0;
   out_8817908405860859803[122] = 0;
   out_8817908405860859803[123] = 0;
   out_8817908405860859803[124] = 0;
   out_8817908405860859803[125] = 0;
   out_8817908405860859803[126] = 0;
   out_8817908405860859803[127] = 0;
   out_8817908405860859803[128] = 0;
   out_8817908405860859803[129] = 0;
   out_8817908405860859803[130] = 0;
   out_8817908405860859803[131] = 0;
   out_8817908405860859803[132] = 0;
   out_8817908405860859803[133] = 1;
   out_8817908405860859803[134] = 0;
   out_8817908405860859803[135] = 0;
   out_8817908405860859803[136] = 0;
   out_8817908405860859803[137] = 0;
   out_8817908405860859803[138] = 0;
   out_8817908405860859803[139] = 0;
   out_8817908405860859803[140] = 0;
   out_8817908405860859803[141] = 0;
   out_8817908405860859803[142] = 0;
   out_8817908405860859803[143] = 0;
   out_8817908405860859803[144] = 0;
   out_8817908405860859803[145] = 0;
   out_8817908405860859803[146] = 0;
   out_8817908405860859803[147] = 0;
   out_8817908405860859803[148] = 0;
   out_8817908405860859803[149] = 0;
   out_8817908405860859803[150] = 0;
   out_8817908405860859803[151] = 0;
   out_8817908405860859803[152] = 1;
   out_8817908405860859803[153] = 0;
   out_8817908405860859803[154] = 0;
   out_8817908405860859803[155] = 0;
   out_8817908405860859803[156] = 0;
   out_8817908405860859803[157] = 0;
   out_8817908405860859803[158] = 0;
   out_8817908405860859803[159] = 0;
   out_8817908405860859803[160] = 0;
   out_8817908405860859803[161] = 0;
   out_8817908405860859803[162] = 0;
   out_8817908405860859803[163] = 0;
   out_8817908405860859803[164] = 0;
   out_8817908405860859803[165] = 0;
   out_8817908405860859803[166] = 0;
   out_8817908405860859803[167] = 0;
   out_8817908405860859803[168] = 0;
   out_8817908405860859803[169] = 0;
   out_8817908405860859803[170] = 0;
   out_8817908405860859803[171] = 1;
   out_8817908405860859803[172] = 0;
   out_8817908405860859803[173] = 0;
   out_8817908405860859803[174] = 0;
   out_8817908405860859803[175] = 0;
   out_8817908405860859803[176] = 0;
   out_8817908405860859803[177] = 0;
   out_8817908405860859803[178] = 0;
   out_8817908405860859803[179] = 0;
   out_8817908405860859803[180] = 0;
   out_8817908405860859803[181] = 0;
   out_8817908405860859803[182] = 0;
   out_8817908405860859803[183] = 0;
   out_8817908405860859803[184] = 0;
   out_8817908405860859803[185] = 0;
   out_8817908405860859803[186] = 0;
   out_8817908405860859803[187] = 0;
   out_8817908405860859803[188] = 0;
   out_8817908405860859803[189] = 0;
   out_8817908405860859803[190] = 1;
   out_8817908405860859803[191] = 0;
   out_8817908405860859803[192] = 0;
   out_8817908405860859803[193] = 0;
   out_8817908405860859803[194] = 0;
   out_8817908405860859803[195] = 0;
   out_8817908405860859803[196] = 0;
   out_8817908405860859803[197] = 0;
   out_8817908405860859803[198] = 0;
   out_8817908405860859803[199] = 0;
   out_8817908405860859803[200] = 0;
   out_8817908405860859803[201] = 0;
   out_8817908405860859803[202] = 0;
   out_8817908405860859803[203] = 0;
   out_8817908405860859803[204] = 0;
   out_8817908405860859803[205] = 0;
   out_8817908405860859803[206] = 0;
   out_8817908405860859803[207] = 0;
   out_8817908405860859803[208] = 0;
   out_8817908405860859803[209] = 1;
   out_8817908405860859803[210] = 0;
   out_8817908405860859803[211] = 0;
   out_8817908405860859803[212] = 0;
   out_8817908405860859803[213] = 0;
   out_8817908405860859803[214] = 0;
   out_8817908405860859803[215] = 0;
   out_8817908405860859803[216] = 0;
   out_8817908405860859803[217] = 0;
   out_8817908405860859803[218] = 0;
   out_8817908405860859803[219] = 0;
   out_8817908405860859803[220] = 0;
   out_8817908405860859803[221] = 0;
   out_8817908405860859803[222] = 0;
   out_8817908405860859803[223] = 0;
   out_8817908405860859803[224] = 0;
   out_8817908405860859803[225] = 0;
   out_8817908405860859803[226] = 0;
   out_8817908405860859803[227] = 0;
   out_8817908405860859803[228] = 1;
   out_8817908405860859803[229] = 0;
   out_8817908405860859803[230] = 0;
   out_8817908405860859803[231] = 0;
   out_8817908405860859803[232] = 0;
   out_8817908405860859803[233] = 0;
   out_8817908405860859803[234] = 0;
   out_8817908405860859803[235] = 0;
   out_8817908405860859803[236] = 0;
   out_8817908405860859803[237] = 0;
   out_8817908405860859803[238] = 0;
   out_8817908405860859803[239] = 0;
   out_8817908405860859803[240] = 0;
   out_8817908405860859803[241] = 0;
   out_8817908405860859803[242] = 0;
   out_8817908405860859803[243] = 0;
   out_8817908405860859803[244] = 0;
   out_8817908405860859803[245] = 0;
   out_8817908405860859803[246] = 0;
   out_8817908405860859803[247] = 1;
   out_8817908405860859803[248] = 0;
   out_8817908405860859803[249] = 0;
   out_8817908405860859803[250] = 0;
   out_8817908405860859803[251] = 0;
   out_8817908405860859803[252] = 0;
   out_8817908405860859803[253] = 0;
   out_8817908405860859803[254] = 0;
   out_8817908405860859803[255] = 0;
   out_8817908405860859803[256] = 0;
   out_8817908405860859803[257] = 0;
   out_8817908405860859803[258] = 0;
   out_8817908405860859803[259] = 0;
   out_8817908405860859803[260] = 0;
   out_8817908405860859803[261] = 0;
   out_8817908405860859803[262] = 0;
   out_8817908405860859803[263] = 0;
   out_8817908405860859803[264] = 0;
   out_8817908405860859803[265] = 0;
   out_8817908405860859803[266] = 1;
   out_8817908405860859803[267] = 0;
   out_8817908405860859803[268] = 0;
   out_8817908405860859803[269] = 0;
   out_8817908405860859803[270] = 0;
   out_8817908405860859803[271] = 0;
   out_8817908405860859803[272] = 0;
   out_8817908405860859803[273] = 0;
   out_8817908405860859803[274] = 0;
   out_8817908405860859803[275] = 0;
   out_8817908405860859803[276] = 0;
   out_8817908405860859803[277] = 0;
   out_8817908405860859803[278] = 0;
   out_8817908405860859803[279] = 0;
   out_8817908405860859803[280] = 0;
   out_8817908405860859803[281] = 0;
   out_8817908405860859803[282] = 0;
   out_8817908405860859803[283] = 0;
   out_8817908405860859803[284] = 0;
   out_8817908405860859803[285] = 1;
   out_8817908405860859803[286] = 0;
   out_8817908405860859803[287] = 0;
   out_8817908405860859803[288] = 0;
   out_8817908405860859803[289] = 0;
   out_8817908405860859803[290] = 0;
   out_8817908405860859803[291] = 0;
   out_8817908405860859803[292] = 0;
   out_8817908405860859803[293] = 0;
   out_8817908405860859803[294] = 0;
   out_8817908405860859803[295] = 0;
   out_8817908405860859803[296] = 0;
   out_8817908405860859803[297] = 0;
   out_8817908405860859803[298] = 0;
   out_8817908405860859803[299] = 0;
   out_8817908405860859803[300] = 0;
   out_8817908405860859803[301] = 0;
   out_8817908405860859803[302] = 0;
   out_8817908405860859803[303] = 0;
   out_8817908405860859803[304] = 1;
   out_8817908405860859803[305] = 0;
   out_8817908405860859803[306] = 0;
   out_8817908405860859803[307] = 0;
   out_8817908405860859803[308] = 0;
   out_8817908405860859803[309] = 0;
   out_8817908405860859803[310] = 0;
   out_8817908405860859803[311] = 0;
   out_8817908405860859803[312] = 0;
   out_8817908405860859803[313] = 0;
   out_8817908405860859803[314] = 0;
   out_8817908405860859803[315] = 0;
   out_8817908405860859803[316] = 0;
   out_8817908405860859803[317] = 0;
   out_8817908405860859803[318] = 0;
   out_8817908405860859803[319] = 0;
   out_8817908405860859803[320] = 0;
   out_8817908405860859803[321] = 0;
   out_8817908405860859803[322] = 0;
   out_8817908405860859803[323] = 1;
}
void h_4(double *state, double *unused, double *out_7741262374049119577) {
   out_7741262374049119577[0] = state[6] + state[9];
   out_7741262374049119577[1] = state[7] + state[10];
   out_7741262374049119577[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_6167520384470154391) {
   out_6167520384470154391[0] = 0;
   out_6167520384470154391[1] = 0;
   out_6167520384470154391[2] = 0;
   out_6167520384470154391[3] = 0;
   out_6167520384470154391[4] = 0;
   out_6167520384470154391[5] = 0;
   out_6167520384470154391[6] = 1;
   out_6167520384470154391[7] = 0;
   out_6167520384470154391[8] = 0;
   out_6167520384470154391[9] = 1;
   out_6167520384470154391[10] = 0;
   out_6167520384470154391[11] = 0;
   out_6167520384470154391[12] = 0;
   out_6167520384470154391[13] = 0;
   out_6167520384470154391[14] = 0;
   out_6167520384470154391[15] = 0;
   out_6167520384470154391[16] = 0;
   out_6167520384470154391[17] = 0;
   out_6167520384470154391[18] = 0;
   out_6167520384470154391[19] = 0;
   out_6167520384470154391[20] = 0;
   out_6167520384470154391[21] = 0;
   out_6167520384470154391[22] = 0;
   out_6167520384470154391[23] = 0;
   out_6167520384470154391[24] = 0;
   out_6167520384470154391[25] = 1;
   out_6167520384470154391[26] = 0;
   out_6167520384470154391[27] = 0;
   out_6167520384470154391[28] = 1;
   out_6167520384470154391[29] = 0;
   out_6167520384470154391[30] = 0;
   out_6167520384470154391[31] = 0;
   out_6167520384470154391[32] = 0;
   out_6167520384470154391[33] = 0;
   out_6167520384470154391[34] = 0;
   out_6167520384470154391[35] = 0;
   out_6167520384470154391[36] = 0;
   out_6167520384470154391[37] = 0;
   out_6167520384470154391[38] = 0;
   out_6167520384470154391[39] = 0;
   out_6167520384470154391[40] = 0;
   out_6167520384470154391[41] = 0;
   out_6167520384470154391[42] = 0;
   out_6167520384470154391[43] = 0;
   out_6167520384470154391[44] = 1;
   out_6167520384470154391[45] = 0;
   out_6167520384470154391[46] = 0;
   out_6167520384470154391[47] = 1;
   out_6167520384470154391[48] = 0;
   out_6167520384470154391[49] = 0;
   out_6167520384470154391[50] = 0;
   out_6167520384470154391[51] = 0;
   out_6167520384470154391[52] = 0;
   out_6167520384470154391[53] = 0;
}
void h_10(double *state, double *unused, double *out_197821836116623374) {
   out_197821836116623374[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_197821836116623374[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_197821836116623374[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_8395993049038885456) {
   out_8395993049038885456[0] = 0;
   out_8395993049038885456[1] = 9.8100000000000005*cos(state[1]);
   out_8395993049038885456[2] = 0;
   out_8395993049038885456[3] = 0;
   out_8395993049038885456[4] = -state[8];
   out_8395993049038885456[5] = state[7];
   out_8395993049038885456[6] = 0;
   out_8395993049038885456[7] = state[5];
   out_8395993049038885456[8] = -state[4];
   out_8395993049038885456[9] = 0;
   out_8395993049038885456[10] = 0;
   out_8395993049038885456[11] = 0;
   out_8395993049038885456[12] = 1;
   out_8395993049038885456[13] = 0;
   out_8395993049038885456[14] = 0;
   out_8395993049038885456[15] = 1;
   out_8395993049038885456[16] = 0;
   out_8395993049038885456[17] = 0;
   out_8395993049038885456[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_8395993049038885456[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_8395993049038885456[20] = 0;
   out_8395993049038885456[21] = state[8];
   out_8395993049038885456[22] = 0;
   out_8395993049038885456[23] = -state[6];
   out_8395993049038885456[24] = -state[5];
   out_8395993049038885456[25] = 0;
   out_8395993049038885456[26] = state[3];
   out_8395993049038885456[27] = 0;
   out_8395993049038885456[28] = 0;
   out_8395993049038885456[29] = 0;
   out_8395993049038885456[30] = 0;
   out_8395993049038885456[31] = 1;
   out_8395993049038885456[32] = 0;
   out_8395993049038885456[33] = 0;
   out_8395993049038885456[34] = 1;
   out_8395993049038885456[35] = 0;
   out_8395993049038885456[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_8395993049038885456[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_8395993049038885456[38] = 0;
   out_8395993049038885456[39] = -state[7];
   out_8395993049038885456[40] = state[6];
   out_8395993049038885456[41] = 0;
   out_8395993049038885456[42] = state[4];
   out_8395993049038885456[43] = -state[3];
   out_8395993049038885456[44] = 0;
   out_8395993049038885456[45] = 0;
   out_8395993049038885456[46] = 0;
   out_8395993049038885456[47] = 0;
   out_8395993049038885456[48] = 0;
   out_8395993049038885456[49] = 0;
   out_8395993049038885456[50] = 1;
   out_8395993049038885456[51] = 0;
   out_8395993049038885456[52] = 0;
   out_8395993049038885456[53] = 1;
}
void h_13(double *state, double *unused, double *out_7458627514220729461) {
   out_7458627514220729461[0] = state[3];
   out_7458627514220729461[1] = state[4];
   out_7458627514220729461[2] = state[5];
}
void H_13(double *state, double *unused, double *out_9066949863907064424) {
   out_9066949863907064424[0] = 0;
   out_9066949863907064424[1] = 0;
   out_9066949863907064424[2] = 0;
   out_9066949863907064424[3] = 1;
   out_9066949863907064424[4] = 0;
   out_9066949863907064424[5] = 0;
   out_9066949863907064424[6] = 0;
   out_9066949863907064424[7] = 0;
   out_9066949863907064424[8] = 0;
   out_9066949863907064424[9] = 0;
   out_9066949863907064424[10] = 0;
   out_9066949863907064424[11] = 0;
   out_9066949863907064424[12] = 0;
   out_9066949863907064424[13] = 0;
   out_9066949863907064424[14] = 0;
   out_9066949863907064424[15] = 0;
   out_9066949863907064424[16] = 0;
   out_9066949863907064424[17] = 0;
   out_9066949863907064424[18] = 0;
   out_9066949863907064424[19] = 0;
   out_9066949863907064424[20] = 0;
   out_9066949863907064424[21] = 0;
   out_9066949863907064424[22] = 1;
   out_9066949863907064424[23] = 0;
   out_9066949863907064424[24] = 0;
   out_9066949863907064424[25] = 0;
   out_9066949863907064424[26] = 0;
   out_9066949863907064424[27] = 0;
   out_9066949863907064424[28] = 0;
   out_9066949863907064424[29] = 0;
   out_9066949863907064424[30] = 0;
   out_9066949863907064424[31] = 0;
   out_9066949863907064424[32] = 0;
   out_9066949863907064424[33] = 0;
   out_9066949863907064424[34] = 0;
   out_9066949863907064424[35] = 0;
   out_9066949863907064424[36] = 0;
   out_9066949863907064424[37] = 0;
   out_9066949863907064424[38] = 0;
   out_9066949863907064424[39] = 0;
   out_9066949863907064424[40] = 0;
   out_9066949863907064424[41] = 1;
   out_9066949863907064424[42] = 0;
   out_9066949863907064424[43] = 0;
   out_9066949863907064424[44] = 0;
   out_9066949863907064424[45] = 0;
   out_9066949863907064424[46] = 0;
   out_9066949863907064424[47] = 0;
   out_9066949863907064424[48] = 0;
   out_9066949863907064424[49] = 0;
   out_9066949863907064424[50] = 0;
   out_9066949863907064424[51] = 0;
   out_9066949863907064424[52] = 0;
   out_9066949863907064424[53] = 0;
}
void h_14(double *state, double *unused, double *out_7724644764071291812) {
   out_7724644764071291812[0] = state[6];
   out_7724644764071291812[1] = state[7];
   out_7724644764071291812[2] = state[8];
}
void H_14(double *state, double *unused, double *out_8315982832899912696) {
   out_8315982832899912696[0] = 0;
   out_8315982832899912696[1] = 0;
   out_8315982832899912696[2] = 0;
   out_8315982832899912696[3] = 0;
   out_8315982832899912696[4] = 0;
   out_8315982832899912696[5] = 0;
   out_8315982832899912696[6] = 1;
   out_8315982832899912696[7] = 0;
   out_8315982832899912696[8] = 0;
   out_8315982832899912696[9] = 0;
   out_8315982832899912696[10] = 0;
   out_8315982832899912696[11] = 0;
   out_8315982832899912696[12] = 0;
   out_8315982832899912696[13] = 0;
   out_8315982832899912696[14] = 0;
   out_8315982832899912696[15] = 0;
   out_8315982832899912696[16] = 0;
   out_8315982832899912696[17] = 0;
   out_8315982832899912696[18] = 0;
   out_8315982832899912696[19] = 0;
   out_8315982832899912696[20] = 0;
   out_8315982832899912696[21] = 0;
   out_8315982832899912696[22] = 0;
   out_8315982832899912696[23] = 0;
   out_8315982832899912696[24] = 0;
   out_8315982832899912696[25] = 1;
   out_8315982832899912696[26] = 0;
   out_8315982832899912696[27] = 0;
   out_8315982832899912696[28] = 0;
   out_8315982832899912696[29] = 0;
   out_8315982832899912696[30] = 0;
   out_8315982832899912696[31] = 0;
   out_8315982832899912696[32] = 0;
   out_8315982832899912696[33] = 0;
   out_8315982832899912696[34] = 0;
   out_8315982832899912696[35] = 0;
   out_8315982832899912696[36] = 0;
   out_8315982832899912696[37] = 0;
   out_8315982832899912696[38] = 0;
   out_8315982832899912696[39] = 0;
   out_8315982832899912696[40] = 0;
   out_8315982832899912696[41] = 0;
   out_8315982832899912696[42] = 0;
   out_8315982832899912696[43] = 0;
   out_8315982832899912696[44] = 1;
   out_8315982832899912696[45] = 0;
   out_8315982832899912696[46] = 0;
   out_8315982832899912696[47] = 0;
   out_8315982832899912696[48] = 0;
   out_8315982832899912696[49] = 0;
   out_8315982832899912696[50] = 0;
   out_8315982832899912696[51] = 0;
   out_8315982832899912696[52] = 0;
   out_8315982832899912696[53] = 0;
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
void pose_err_fun(double *nom_x, double *delta_x, double *out_6071321987732320996) {
  err_fun(nom_x, delta_x, out_6071321987732320996);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_3574039435637465444) {
  inv_err_fun(nom_x, true_x, out_3574039435637465444);
}
void pose_H_mod_fun(double *state, double *out_2395713174626246819) {
  H_mod_fun(state, out_2395713174626246819);
}
void pose_f_fun(double *state, double dt, double *out_60450475331934071) {
  f_fun(state,  dt, out_60450475331934071);
}
void pose_F_fun(double *state, double dt, double *out_8817908405860859803) {
  F_fun(state,  dt, out_8817908405860859803);
}
void pose_h_4(double *state, double *unused, double *out_7741262374049119577) {
  h_4(state, unused, out_7741262374049119577);
}
void pose_H_4(double *state, double *unused, double *out_6167520384470154391) {
  H_4(state, unused, out_6167520384470154391);
}
void pose_h_10(double *state, double *unused, double *out_197821836116623374) {
  h_10(state, unused, out_197821836116623374);
}
void pose_H_10(double *state, double *unused, double *out_8395993049038885456) {
  H_10(state, unused, out_8395993049038885456);
}
void pose_h_13(double *state, double *unused, double *out_7458627514220729461) {
  h_13(state, unused, out_7458627514220729461);
}
void pose_H_13(double *state, double *unused, double *out_9066949863907064424) {
  H_13(state, unused, out_9066949863907064424);
}
void pose_h_14(double *state, double *unused, double *out_7724644764071291812) {
  h_14(state, unused, out_7724644764071291812);
}
void pose_H_14(double *state, double *unused, double *out_8315982832899912696) {
  H_14(state, unused, out_8315982832899912696);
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
