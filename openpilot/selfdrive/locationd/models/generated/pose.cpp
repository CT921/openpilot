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
void err_fun(double *nom_x, double *delta_x, double *out_7434278868910034378) {
   out_7434278868910034378[0] = delta_x[0] + nom_x[0];
   out_7434278868910034378[1] = delta_x[1] + nom_x[1];
   out_7434278868910034378[2] = delta_x[2] + nom_x[2];
   out_7434278868910034378[3] = delta_x[3] + nom_x[3];
   out_7434278868910034378[4] = delta_x[4] + nom_x[4];
   out_7434278868910034378[5] = delta_x[5] + nom_x[5];
   out_7434278868910034378[6] = delta_x[6] + nom_x[6];
   out_7434278868910034378[7] = delta_x[7] + nom_x[7];
   out_7434278868910034378[8] = delta_x[8] + nom_x[8];
   out_7434278868910034378[9] = delta_x[9] + nom_x[9];
   out_7434278868910034378[10] = delta_x[10] + nom_x[10];
   out_7434278868910034378[11] = delta_x[11] + nom_x[11];
   out_7434278868910034378[12] = delta_x[12] + nom_x[12];
   out_7434278868910034378[13] = delta_x[13] + nom_x[13];
   out_7434278868910034378[14] = delta_x[14] + nom_x[14];
   out_7434278868910034378[15] = delta_x[15] + nom_x[15];
   out_7434278868910034378[16] = delta_x[16] + nom_x[16];
   out_7434278868910034378[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_981124230347084186) {
   out_981124230347084186[0] = -nom_x[0] + true_x[0];
   out_981124230347084186[1] = -nom_x[1] + true_x[1];
   out_981124230347084186[2] = -nom_x[2] + true_x[2];
   out_981124230347084186[3] = -nom_x[3] + true_x[3];
   out_981124230347084186[4] = -nom_x[4] + true_x[4];
   out_981124230347084186[5] = -nom_x[5] + true_x[5];
   out_981124230347084186[6] = -nom_x[6] + true_x[6];
   out_981124230347084186[7] = -nom_x[7] + true_x[7];
   out_981124230347084186[8] = -nom_x[8] + true_x[8];
   out_981124230347084186[9] = -nom_x[9] + true_x[9];
   out_981124230347084186[10] = -nom_x[10] + true_x[10];
   out_981124230347084186[11] = -nom_x[11] + true_x[11];
   out_981124230347084186[12] = -nom_x[12] + true_x[12];
   out_981124230347084186[13] = -nom_x[13] + true_x[13];
   out_981124230347084186[14] = -nom_x[14] + true_x[14];
   out_981124230347084186[15] = -nom_x[15] + true_x[15];
   out_981124230347084186[16] = -nom_x[16] + true_x[16];
   out_981124230347084186[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_4083258750297286936) {
   out_4083258750297286936[0] = 1.0;
   out_4083258750297286936[1] = 0.0;
   out_4083258750297286936[2] = 0.0;
   out_4083258750297286936[3] = 0.0;
   out_4083258750297286936[4] = 0.0;
   out_4083258750297286936[5] = 0.0;
   out_4083258750297286936[6] = 0.0;
   out_4083258750297286936[7] = 0.0;
   out_4083258750297286936[8] = 0.0;
   out_4083258750297286936[9] = 0.0;
   out_4083258750297286936[10] = 0.0;
   out_4083258750297286936[11] = 0.0;
   out_4083258750297286936[12] = 0.0;
   out_4083258750297286936[13] = 0.0;
   out_4083258750297286936[14] = 0.0;
   out_4083258750297286936[15] = 0.0;
   out_4083258750297286936[16] = 0.0;
   out_4083258750297286936[17] = 0.0;
   out_4083258750297286936[18] = 0.0;
   out_4083258750297286936[19] = 1.0;
   out_4083258750297286936[20] = 0.0;
   out_4083258750297286936[21] = 0.0;
   out_4083258750297286936[22] = 0.0;
   out_4083258750297286936[23] = 0.0;
   out_4083258750297286936[24] = 0.0;
   out_4083258750297286936[25] = 0.0;
   out_4083258750297286936[26] = 0.0;
   out_4083258750297286936[27] = 0.0;
   out_4083258750297286936[28] = 0.0;
   out_4083258750297286936[29] = 0.0;
   out_4083258750297286936[30] = 0.0;
   out_4083258750297286936[31] = 0.0;
   out_4083258750297286936[32] = 0.0;
   out_4083258750297286936[33] = 0.0;
   out_4083258750297286936[34] = 0.0;
   out_4083258750297286936[35] = 0.0;
   out_4083258750297286936[36] = 0.0;
   out_4083258750297286936[37] = 0.0;
   out_4083258750297286936[38] = 1.0;
   out_4083258750297286936[39] = 0.0;
   out_4083258750297286936[40] = 0.0;
   out_4083258750297286936[41] = 0.0;
   out_4083258750297286936[42] = 0.0;
   out_4083258750297286936[43] = 0.0;
   out_4083258750297286936[44] = 0.0;
   out_4083258750297286936[45] = 0.0;
   out_4083258750297286936[46] = 0.0;
   out_4083258750297286936[47] = 0.0;
   out_4083258750297286936[48] = 0.0;
   out_4083258750297286936[49] = 0.0;
   out_4083258750297286936[50] = 0.0;
   out_4083258750297286936[51] = 0.0;
   out_4083258750297286936[52] = 0.0;
   out_4083258750297286936[53] = 0.0;
   out_4083258750297286936[54] = 0.0;
   out_4083258750297286936[55] = 0.0;
   out_4083258750297286936[56] = 0.0;
   out_4083258750297286936[57] = 1.0;
   out_4083258750297286936[58] = 0.0;
   out_4083258750297286936[59] = 0.0;
   out_4083258750297286936[60] = 0.0;
   out_4083258750297286936[61] = 0.0;
   out_4083258750297286936[62] = 0.0;
   out_4083258750297286936[63] = 0.0;
   out_4083258750297286936[64] = 0.0;
   out_4083258750297286936[65] = 0.0;
   out_4083258750297286936[66] = 0.0;
   out_4083258750297286936[67] = 0.0;
   out_4083258750297286936[68] = 0.0;
   out_4083258750297286936[69] = 0.0;
   out_4083258750297286936[70] = 0.0;
   out_4083258750297286936[71] = 0.0;
   out_4083258750297286936[72] = 0.0;
   out_4083258750297286936[73] = 0.0;
   out_4083258750297286936[74] = 0.0;
   out_4083258750297286936[75] = 0.0;
   out_4083258750297286936[76] = 1.0;
   out_4083258750297286936[77] = 0.0;
   out_4083258750297286936[78] = 0.0;
   out_4083258750297286936[79] = 0.0;
   out_4083258750297286936[80] = 0.0;
   out_4083258750297286936[81] = 0.0;
   out_4083258750297286936[82] = 0.0;
   out_4083258750297286936[83] = 0.0;
   out_4083258750297286936[84] = 0.0;
   out_4083258750297286936[85] = 0.0;
   out_4083258750297286936[86] = 0.0;
   out_4083258750297286936[87] = 0.0;
   out_4083258750297286936[88] = 0.0;
   out_4083258750297286936[89] = 0.0;
   out_4083258750297286936[90] = 0.0;
   out_4083258750297286936[91] = 0.0;
   out_4083258750297286936[92] = 0.0;
   out_4083258750297286936[93] = 0.0;
   out_4083258750297286936[94] = 0.0;
   out_4083258750297286936[95] = 1.0;
   out_4083258750297286936[96] = 0.0;
   out_4083258750297286936[97] = 0.0;
   out_4083258750297286936[98] = 0.0;
   out_4083258750297286936[99] = 0.0;
   out_4083258750297286936[100] = 0.0;
   out_4083258750297286936[101] = 0.0;
   out_4083258750297286936[102] = 0.0;
   out_4083258750297286936[103] = 0.0;
   out_4083258750297286936[104] = 0.0;
   out_4083258750297286936[105] = 0.0;
   out_4083258750297286936[106] = 0.0;
   out_4083258750297286936[107] = 0.0;
   out_4083258750297286936[108] = 0.0;
   out_4083258750297286936[109] = 0.0;
   out_4083258750297286936[110] = 0.0;
   out_4083258750297286936[111] = 0.0;
   out_4083258750297286936[112] = 0.0;
   out_4083258750297286936[113] = 0.0;
   out_4083258750297286936[114] = 1.0;
   out_4083258750297286936[115] = 0.0;
   out_4083258750297286936[116] = 0.0;
   out_4083258750297286936[117] = 0.0;
   out_4083258750297286936[118] = 0.0;
   out_4083258750297286936[119] = 0.0;
   out_4083258750297286936[120] = 0.0;
   out_4083258750297286936[121] = 0.0;
   out_4083258750297286936[122] = 0.0;
   out_4083258750297286936[123] = 0.0;
   out_4083258750297286936[124] = 0.0;
   out_4083258750297286936[125] = 0.0;
   out_4083258750297286936[126] = 0.0;
   out_4083258750297286936[127] = 0.0;
   out_4083258750297286936[128] = 0.0;
   out_4083258750297286936[129] = 0.0;
   out_4083258750297286936[130] = 0.0;
   out_4083258750297286936[131] = 0.0;
   out_4083258750297286936[132] = 0.0;
   out_4083258750297286936[133] = 1.0;
   out_4083258750297286936[134] = 0.0;
   out_4083258750297286936[135] = 0.0;
   out_4083258750297286936[136] = 0.0;
   out_4083258750297286936[137] = 0.0;
   out_4083258750297286936[138] = 0.0;
   out_4083258750297286936[139] = 0.0;
   out_4083258750297286936[140] = 0.0;
   out_4083258750297286936[141] = 0.0;
   out_4083258750297286936[142] = 0.0;
   out_4083258750297286936[143] = 0.0;
   out_4083258750297286936[144] = 0.0;
   out_4083258750297286936[145] = 0.0;
   out_4083258750297286936[146] = 0.0;
   out_4083258750297286936[147] = 0.0;
   out_4083258750297286936[148] = 0.0;
   out_4083258750297286936[149] = 0.0;
   out_4083258750297286936[150] = 0.0;
   out_4083258750297286936[151] = 0.0;
   out_4083258750297286936[152] = 1.0;
   out_4083258750297286936[153] = 0.0;
   out_4083258750297286936[154] = 0.0;
   out_4083258750297286936[155] = 0.0;
   out_4083258750297286936[156] = 0.0;
   out_4083258750297286936[157] = 0.0;
   out_4083258750297286936[158] = 0.0;
   out_4083258750297286936[159] = 0.0;
   out_4083258750297286936[160] = 0.0;
   out_4083258750297286936[161] = 0.0;
   out_4083258750297286936[162] = 0.0;
   out_4083258750297286936[163] = 0.0;
   out_4083258750297286936[164] = 0.0;
   out_4083258750297286936[165] = 0.0;
   out_4083258750297286936[166] = 0.0;
   out_4083258750297286936[167] = 0.0;
   out_4083258750297286936[168] = 0.0;
   out_4083258750297286936[169] = 0.0;
   out_4083258750297286936[170] = 0.0;
   out_4083258750297286936[171] = 1.0;
   out_4083258750297286936[172] = 0.0;
   out_4083258750297286936[173] = 0.0;
   out_4083258750297286936[174] = 0.0;
   out_4083258750297286936[175] = 0.0;
   out_4083258750297286936[176] = 0.0;
   out_4083258750297286936[177] = 0.0;
   out_4083258750297286936[178] = 0.0;
   out_4083258750297286936[179] = 0.0;
   out_4083258750297286936[180] = 0.0;
   out_4083258750297286936[181] = 0.0;
   out_4083258750297286936[182] = 0.0;
   out_4083258750297286936[183] = 0.0;
   out_4083258750297286936[184] = 0.0;
   out_4083258750297286936[185] = 0.0;
   out_4083258750297286936[186] = 0.0;
   out_4083258750297286936[187] = 0.0;
   out_4083258750297286936[188] = 0.0;
   out_4083258750297286936[189] = 0.0;
   out_4083258750297286936[190] = 1.0;
   out_4083258750297286936[191] = 0.0;
   out_4083258750297286936[192] = 0.0;
   out_4083258750297286936[193] = 0.0;
   out_4083258750297286936[194] = 0.0;
   out_4083258750297286936[195] = 0.0;
   out_4083258750297286936[196] = 0.0;
   out_4083258750297286936[197] = 0.0;
   out_4083258750297286936[198] = 0.0;
   out_4083258750297286936[199] = 0.0;
   out_4083258750297286936[200] = 0.0;
   out_4083258750297286936[201] = 0.0;
   out_4083258750297286936[202] = 0.0;
   out_4083258750297286936[203] = 0.0;
   out_4083258750297286936[204] = 0.0;
   out_4083258750297286936[205] = 0.0;
   out_4083258750297286936[206] = 0.0;
   out_4083258750297286936[207] = 0.0;
   out_4083258750297286936[208] = 0.0;
   out_4083258750297286936[209] = 1.0;
   out_4083258750297286936[210] = 0.0;
   out_4083258750297286936[211] = 0.0;
   out_4083258750297286936[212] = 0.0;
   out_4083258750297286936[213] = 0.0;
   out_4083258750297286936[214] = 0.0;
   out_4083258750297286936[215] = 0.0;
   out_4083258750297286936[216] = 0.0;
   out_4083258750297286936[217] = 0.0;
   out_4083258750297286936[218] = 0.0;
   out_4083258750297286936[219] = 0.0;
   out_4083258750297286936[220] = 0.0;
   out_4083258750297286936[221] = 0.0;
   out_4083258750297286936[222] = 0.0;
   out_4083258750297286936[223] = 0.0;
   out_4083258750297286936[224] = 0.0;
   out_4083258750297286936[225] = 0.0;
   out_4083258750297286936[226] = 0.0;
   out_4083258750297286936[227] = 0.0;
   out_4083258750297286936[228] = 1.0;
   out_4083258750297286936[229] = 0.0;
   out_4083258750297286936[230] = 0.0;
   out_4083258750297286936[231] = 0.0;
   out_4083258750297286936[232] = 0.0;
   out_4083258750297286936[233] = 0.0;
   out_4083258750297286936[234] = 0.0;
   out_4083258750297286936[235] = 0.0;
   out_4083258750297286936[236] = 0.0;
   out_4083258750297286936[237] = 0.0;
   out_4083258750297286936[238] = 0.0;
   out_4083258750297286936[239] = 0.0;
   out_4083258750297286936[240] = 0.0;
   out_4083258750297286936[241] = 0.0;
   out_4083258750297286936[242] = 0.0;
   out_4083258750297286936[243] = 0.0;
   out_4083258750297286936[244] = 0.0;
   out_4083258750297286936[245] = 0.0;
   out_4083258750297286936[246] = 0.0;
   out_4083258750297286936[247] = 1.0;
   out_4083258750297286936[248] = 0.0;
   out_4083258750297286936[249] = 0.0;
   out_4083258750297286936[250] = 0.0;
   out_4083258750297286936[251] = 0.0;
   out_4083258750297286936[252] = 0.0;
   out_4083258750297286936[253] = 0.0;
   out_4083258750297286936[254] = 0.0;
   out_4083258750297286936[255] = 0.0;
   out_4083258750297286936[256] = 0.0;
   out_4083258750297286936[257] = 0.0;
   out_4083258750297286936[258] = 0.0;
   out_4083258750297286936[259] = 0.0;
   out_4083258750297286936[260] = 0.0;
   out_4083258750297286936[261] = 0.0;
   out_4083258750297286936[262] = 0.0;
   out_4083258750297286936[263] = 0.0;
   out_4083258750297286936[264] = 0.0;
   out_4083258750297286936[265] = 0.0;
   out_4083258750297286936[266] = 1.0;
   out_4083258750297286936[267] = 0.0;
   out_4083258750297286936[268] = 0.0;
   out_4083258750297286936[269] = 0.0;
   out_4083258750297286936[270] = 0.0;
   out_4083258750297286936[271] = 0.0;
   out_4083258750297286936[272] = 0.0;
   out_4083258750297286936[273] = 0.0;
   out_4083258750297286936[274] = 0.0;
   out_4083258750297286936[275] = 0.0;
   out_4083258750297286936[276] = 0.0;
   out_4083258750297286936[277] = 0.0;
   out_4083258750297286936[278] = 0.0;
   out_4083258750297286936[279] = 0.0;
   out_4083258750297286936[280] = 0.0;
   out_4083258750297286936[281] = 0.0;
   out_4083258750297286936[282] = 0.0;
   out_4083258750297286936[283] = 0.0;
   out_4083258750297286936[284] = 0.0;
   out_4083258750297286936[285] = 1.0;
   out_4083258750297286936[286] = 0.0;
   out_4083258750297286936[287] = 0.0;
   out_4083258750297286936[288] = 0.0;
   out_4083258750297286936[289] = 0.0;
   out_4083258750297286936[290] = 0.0;
   out_4083258750297286936[291] = 0.0;
   out_4083258750297286936[292] = 0.0;
   out_4083258750297286936[293] = 0.0;
   out_4083258750297286936[294] = 0.0;
   out_4083258750297286936[295] = 0.0;
   out_4083258750297286936[296] = 0.0;
   out_4083258750297286936[297] = 0.0;
   out_4083258750297286936[298] = 0.0;
   out_4083258750297286936[299] = 0.0;
   out_4083258750297286936[300] = 0.0;
   out_4083258750297286936[301] = 0.0;
   out_4083258750297286936[302] = 0.0;
   out_4083258750297286936[303] = 0.0;
   out_4083258750297286936[304] = 1.0;
   out_4083258750297286936[305] = 0.0;
   out_4083258750297286936[306] = 0.0;
   out_4083258750297286936[307] = 0.0;
   out_4083258750297286936[308] = 0.0;
   out_4083258750297286936[309] = 0.0;
   out_4083258750297286936[310] = 0.0;
   out_4083258750297286936[311] = 0.0;
   out_4083258750297286936[312] = 0.0;
   out_4083258750297286936[313] = 0.0;
   out_4083258750297286936[314] = 0.0;
   out_4083258750297286936[315] = 0.0;
   out_4083258750297286936[316] = 0.0;
   out_4083258750297286936[317] = 0.0;
   out_4083258750297286936[318] = 0.0;
   out_4083258750297286936[319] = 0.0;
   out_4083258750297286936[320] = 0.0;
   out_4083258750297286936[321] = 0.0;
   out_4083258750297286936[322] = 0.0;
   out_4083258750297286936[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_137700203688707446) {
   out_137700203688707446[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_137700203688707446[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_137700203688707446[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_137700203688707446[3] = dt*state[12] + state[3];
   out_137700203688707446[4] = dt*state[13] + state[4];
   out_137700203688707446[5] = dt*state[14] + state[5];
   out_137700203688707446[6] = state[6];
   out_137700203688707446[7] = state[7];
   out_137700203688707446[8] = state[8];
   out_137700203688707446[9] = state[9];
   out_137700203688707446[10] = state[10];
   out_137700203688707446[11] = state[11];
   out_137700203688707446[12] = state[12];
   out_137700203688707446[13] = state[13];
   out_137700203688707446[14] = state[14];
   out_137700203688707446[15] = state[15];
   out_137700203688707446[16] = state[16];
   out_137700203688707446[17] = state[17];
}
void F_fun(double *state, double dt, double *out_487623008401615929) {
   out_487623008401615929[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_487623008401615929[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_487623008401615929[2] = 0;
   out_487623008401615929[3] = 0;
   out_487623008401615929[4] = 0;
   out_487623008401615929[5] = 0;
   out_487623008401615929[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_487623008401615929[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_487623008401615929[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_487623008401615929[9] = 0;
   out_487623008401615929[10] = 0;
   out_487623008401615929[11] = 0;
   out_487623008401615929[12] = 0;
   out_487623008401615929[13] = 0;
   out_487623008401615929[14] = 0;
   out_487623008401615929[15] = 0;
   out_487623008401615929[16] = 0;
   out_487623008401615929[17] = 0;
   out_487623008401615929[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_487623008401615929[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_487623008401615929[20] = 0;
   out_487623008401615929[21] = 0;
   out_487623008401615929[22] = 0;
   out_487623008401615929[23] = 0;
   out_487623008401615929[24] = 0;
   out_487623008401615929[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_487623008401615929[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_487623008401615929[27] = 0;
   out_487623008401615929[28] = 0;
   out_487623008401615929[29] = 0;
   out_487623008401615929[30] = 0;
   out_487623008401615929[31] = 0;
   out_487623008401615929[32] = 0;
   out_487623008401615929[33] = 0;
   out_487623008401615929[34] = 0;
   out_487623008401615929[35] = 0;
   out_487623008401615929[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_487623008401615929[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_487623008401615929[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_487623008401615929[39] = 0;
   out_487623008401615929[40] = 0;
   out_487623008401615929[41] = 0;
   out_487623008401615929[42] = 0;
   out_487623008401615929[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_487623008401615929[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_487623008401615929[45] = 0;
   out_487623008401615929[46] = 0;
   out_487623008401615929[47] = 0;
   out_487623008401615929[48] = 0;
   out_487623008401615929[49] = 0;
   out_487623008401615929[50] = 0;
   out_487623008401615929[51] = 0;
   out_487623008401615929[52] = 0;
   out_487623008401615929[53] = 0;
   out_487623008401615929[54] = 0;
   out_487623008401615929[55] = 0;
   out_487623008401615929[56] = 0;
   out_487623008401615929[57] = 1;
   out_487623008401615929[58] = 0;
   out_487623008401615929[59] = 0;
   out_487623008401615929[60] = 0;
   out_487623008401615929[61] = 0;
   out_487623008401615929[62] = 0;
   out_487623008401615929[63] = 0;
   out_487623008401615929[64] = 0;
   out_487623008401615929[65] = 0;
   out_487623008401615929[66] = dt;
   out_487623008401615929[67] = 0;
   out_487623008401615929[68] = 0;
   out_487623008401615929[69] = 0;
   out_487623008401615929[70] = 0;
   out_487623008401615929[71] = 0;
   out_487623008401615929[72] = 0;
   out_487623008401615929[73] = 0;
   out_487623008401615929[74] = 0;
   out_487623008401615929[75] = 0;
   out_487623008401615929[76] = 1;
   out_487623008401615929[77] = 0;
   out_487623008401615929[78] = 0;
   out_487623008401615929[79] = 0;
   out_487623008401615929[80] = 0;
   out_487623008401615929[81] = 0;
   out_487623008401615929[82] = 0;
   out_487623008401615929[83] = 0;
   out_487623008401615929[84] = 0;
   out_487623008401615929[85] = dt;
   out_487623008401615929[86] = 0;
   out_487623008401615929[87] = 0;
   out_487623008401615929[88] = 0;
   out_487623008401615929[89] = 0;
   out_487623008401615929[90] = 0;
   out_487623008401615929[91] = 0;
   out_487623008401615929[92] = 0;
   out_487623008401615929[93] = 0;
   out_487623008401615929[94] = 0;
   out_487623008401615929[95] = 1;
   out_487623008401615929[96] = 0;
   out_487623008401615929[97] = 0;
   out_487623008401615929[98] = 0;
   out_487623008401615929[99] = 0;
   out_487623008401615929[100] = 0;
   out_487623008401615929[101] = 0;
   out_487623008401615929[102] = 0;
   out_487623008401615929[103] = 0;
   out_487623008401615929[104] = dt;
   out_487623008401615929[105] = 0;
   out_487623008401615929[106] = 0;
   out_487623008401615929[107] = 0;
   out_487623008401615929[108] = 0;
   out_487623008401615929[109] = 0;
   out_487623008401615929[110] = 0;
   out_487623008401615929[111] = 0;
   out_487623008401615929[112] = 0;
   out_487623008401615929[113] = 0;
   out_487623008401615929[114] = 1;
   out_487623008401615929[115] = 0;
   out_487623008401615929[116] = 0;
   out_487623008401615929[117] = 0;
   out_487623008401615929[118] = 0;
   out_487623008401615929[119] = 0;
   out_487623008401615929[120] = 0;
   out_487623008401615929[121] = 0;
   out_487623008401615929[122] = 0;
   out_487623008401615929[123] = 0;
   out_487623008401615929[124] = 0;
   out_487623008401615929[125] = 0;
   out_487623008401615929[126] = 0;
   out_487623008401615929[127] = 0;
   out_487623008401615929[128] = 0;
   out_487623008401615929[129] = 0;
   out_487623008401615929[130] = 0;
   out_487623008401615929[131] = 0;
   out_487623008401615929[132] = 0;
   out_487623008401615929[133] = 1;
   out_487623008401615929[134] = 0;
   out_487623008401615929[135] = 0;
   out_487623008401615929[136] = 0;
   out_487623008401615929[137] = 0;
   out_487623008401615929[138] = 0;
   out_487623008401615929[139] = 0;
   out_487623008401615929[140] = 0;
   out_487623008401615929[141] = 0;
   out_487623008401615929[142] = 0;
   out_487623008401615929[143] = 0;
   out_487623008401615929[144] = 0;
   out_487623008401615929[145] = 0;
   out_487623008401615929[146] = 0;
   out_487623008401615929[147] = 0;
   out_487623008401615929[148] = 0;
   out_487623008401615929[149] = 0;
   out_487623008401615929[150] = 0;
   out_487623008401615929[151] = 0;
   out_487623008401615929[152] = 1;
   out_487623008401615929[153] = 0;
   out_487623008401615929[154] = 0;
   out_487623008401615929[155] = 0;
   out_487623008401615929[156] = 0;
   out_487623008401615929[157] = 0;
   out_487623008401615929[158] = 0;
   out_487623008401615929[159] = 0;
   out_487623008401615929[160] = 0;
   out_487623008401615929[161] = 0;
   out_487623008401615929[162] = 0;
   out_487623008401615929[163] = 0;
   out_487623008401615929[164] = 0;
   out_487623008401615929[165] = 0;
   out_487623008401615929[166] = 0;
   out_487623008401615929[167] = 0;
   out_487623008401615929[168] = 0;
   out_487623008401615929[169] = 0;
   out_487623008401615929[170] = 0;
   out_487623008401615929[171] = 1;
   out_487623008401615929[172] = 0;
   out_487623008401615929[173] = 0;
   out_487623008401615929[174] = 0;
   out_487623008401615929[175] = 0;
   out_487623008401615929[176] = 0;
   out_487623008401615929[177] = 0;
   out_487623008401615929[178] = 0;
   out_487623008401615929[179] = 0;
   out_487623008401615929[180] = 0;
   out_487623008401615929[181] = 0;
   out_487623008401615929[182] = 0;
   out_487623008401615929[183] = 0;
   out_487623008401615929[184] = 0;
   out_487623008401615929[185] = 0;
   out_487623008401615929[186] = 0;
   out_487623008401615929[187] = 0;
   out_487623008401615929[188] = 0;
   out_487623008401615929[189] = 0;
   out_487623008401615929[190] = 1;
   out_487623008401615929[191] = 0;
   out_487623008401615929[192] = 0;
   out_487623008401615929[193] = 0;
   out_487623008401615929[194] = 0;
   out_487623008401615929[195] = 0;
   out_487623008401615929[196] = 0;
   out_487623008401615929[197] = 0;
   out_487623008401615929[198] = 0;
   out_487623008401615929[199] = 0;
   out_487623008401615929[200] = 0;
   out_487623008401615929[201] = 0;
   out_487623008401615929[202] = 0;
   out_487623008401615929[203] = 0;
   out_487623008401615929[204] = 0;
   out_487623008401615929[205] = 0;
   out_487623008401615929[206] = 0;
   out_487623008401615929[207] = 0;
   out_487623008401615929[208] = 0;
   out_487623008401615929[209] = 1;
   out_487623008401615929[210] = 0;
   out_487623008401615929[211] = 0;
   out_487623008401615929[212] = 0;
   out_487623008401615929[213] = 0;
   out_487623008401615929[214] = 0;
   out_487623008401615929[215] = 0;
   out_487623008401615929[216] = 0;
   out_487623008401615929[217] = 0;
   out_487623008401615929[218] = 0;
   out_487623008401615929[219] = 0;
   out_487623008401615929[220] = 0;
   out_487623008401615929[221] = 0;
   out_487623008401615929[222] = 0;
   out_487623008401615929[223] = 0;
   out_487623008401615929[224] = 0;
   out_487623008401615929[225] = 0;
   out_487623008401615929[226] = 0;
   out_487623008401615929[227] = 0;
   out_487623008401615929[228] = 1;
   out_487623008401615929[229] = 0;
   out_487623008401615929[230] = 0;
   out_487623008401615929[231] = 0;
   out_487623008401615929[232] = 0;
   out_487623008401615929[233] = 0;
   out_487623008401615929[234] = 0;
   out_487623008401615929[235] = 0;
   out_487623008401615929[236] = 0;
   out_487623008401615929[237] = 0;
   out_487623008401615929[238] = 0;
   out_487623008401615929[239] = 0;
   out_487623008401615929[240] = 0;
   out_487623008401615929[241] = 0;
   out_487623008401615929[242] = 0;
   out_487623008401615929[243] = 0;
   out_487623008401615929[244] = 0;
   out_487623008401615929[245] = 0;
   out_487623008401615929[246] = 0;
   out_487623008401615929[247] = 1;
   out_487623008401615929[248] = 0;
   out_487623008401615929[249] = 0;
   out_487623008401615929[250] = 0;
   out_487623008401615929[251] = 0;
   out_487623008401615929[252] = 0;
   out_487623008401615929[253] = 0;
   out_487623008401615929[254] = 0;
   out_487623008401615929[255] = 0;
   out_487623008401615929[256] = 0;
   out_487623008401615929[257] = 0;
   out_487623008401615929[258] = 0;
   out_487623008401615929[259] = 0;
   out_487623008401615929[260] = 0;
   out_487623008401615929[261] = 0;
   out_487623008401615929[262] = 0;
   out_487623008401615929[263] = 0;
   out_487623008401615929[264] = 0;
   out_487623008401615929[265] = 0;
   out_487623008401615929[266] = 1;
   out_487623008401615929[267] = 0;
   out_487623008401615929[268] = 0;
   out_487623008401615929[269] = 0;
   out_487623008401615929[270] = 0;
   out_487623008401615929[271] = 0;
   out_487623008401615929[272] = 0;
   out_487623008401615929[273] = 0;
   out_487623008401615929[274] = 0;
   out_487623008401615929[275] = 0;
   out_487623008401615929[276] = 0;
   out_487623008401615929[277] = 0;
   out_487623008401615929[278] = 0;
   out_487623008401615929[279] = 0;
   out_487623008401615929[280] = 0;
   out_487623008401615929[281] = 0;
   out_487623008401615929[282] = 0;
   out_487623008401615929[283] = 0;
   out_487623008401615929[284] = 0;
   out_487623008401615929[285] = 1;
   out_487623008401615929[286] = 0;
   out_487623008401615929[287] = 0;
   out_487623008401615929[288] = 0;
   out_487623008401615929[289] = 0;
   out_487623008401615929[290] = 0;
   out_487623008401615929[291] = 0;
   out_487623008401615929[292] = 0;
   out_487623008401615929[293] = 0;
   out_487623008401615929[294] = 0;
   out_487623008401615929[295] = 0;
   out_487623008401615929[296] = 0;
   out_487623008401615929[297] = 0;
   out_487623008401615929[298] = 0;
   out_487623008401615929[299] = 0;
   out_487623008401615929[300] = 0;
   out_487623008401615929[301] = 0;
   out_487623008401615929[302] = 0;
   out_487623008401615929[303] = 0;
   out_487623008401615929[304] = 1;
   out_487623008401615929[305] = 0;
   out_487623008401615929[306] = 0;
   out_487623008401615929[307] = 0;
   out_487623008401615929[308] = 0;
   out_487623008401615929[309] = 0;
   out_487623008401615929[310] = 0;
   out_487623008401615929[311] = 0;
   out_487623008401615929[312] = 0;
   out_487623008401615929[313] = 0;
   out_487623008401615929[314] = 0;
   out_487623008401615929[315] = 0;
   out_487623008401615929[316] = 0;
   out_487623008401615929[317] = 0;
   out_487623008401615929[318] = 0;
   out_487623008401615929[319] = 0;
   out_487623008401615929[320] = 0;
   out_487623008401615929[321] = 0;
   out_487623008401615929[322] = 0;
   out_487623008401615929[323] = 1;
}
void h_4(double *state, double *unused, double *out_8408944055836084439) {
   out_8408944055836084439[0] = state[6] + state[9];
   out_8408944055836084439[1] = state[7] + state[10];
   out_8408944055836084439[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_7434962643721543874) {
   out_7434962643721543874[0] = 0;
   out_7434962643721543874[1] = 0;
   out_7434962643721543874[2] = 0;
   out_7434962643721543874[3] = 0;
   out_7434962643721543874[4] = 0;
   out_7434962643721543874[5] = 0;
   out_7434962643721543874[6] = 1;
   out_7434962643721543874[7] = 0;
   out_7434962643721543874[8] = 0;
   out_7434962643721543874[9] = 1;
   out_7434962643721543874[10] = 0;
   out_7434962643721543874[11] = 0;
   out_7434962643721543874[12] = 0;
   out_7434962643721543874[13] = 0;
   out_7434962643721543874[14] = 0;
   out_7434962643721543874[15] = 0;
   out_7434962643721543874[16] = 0;
   out_7434962643721543874[17] = 0;
   out_7434962643721543874[18] = 0;
   out_7434962643721543874[19] = 0;
   out_7434962643721543874[20] = 0;
   out_7434962643721543874[21] = 0;
   out_7434962643721543874[22] = 0;
   out_7434962643721543874[23] = 0;
   out_7434962643721543874[24] = 0;
   out_7434962643721543874[25] = 1;
   out_7434962643721543874[26] = 0;
   out_7434962643721543874[27] = 0;
   out_7434962643721543874[28] = 1;
   out_7434962643721543874[29] = 0;
   out_7434962643721543874[30] = 0;
   out_7434962643721543874[31] = 0;
   out_7434962643721543874[32] = 0;
   out_7434962643721543874[33] = 0;
   out_7434962643721543874[34] = 0;
   out_7434962643721543874[35] = 0;
   out_7434962643721543874[36] = 0;
   out_7434962643721543874[37] = 0;
   out_7434962643721543874[38] = 0;
   out_7434962643721543874[39] = 0;
   out_7434962643721543874[40] = 0;
   out_7434962643721543874[41] = 0;
   out_7434962643721543874[42] = 0;
   out_7434962643721543874[43] = 0;
   out_7434962643721543874[44] = 1;
   out_7434962643721543874[45] = 0;
   out_7434962643721543874[46] = 0;
   out_7434962643721543874[47] = 1;
   out_7434962643721543874[48] = 0;
   out_7434962643721543874[49] = 0;
   out_7434962643721543874[50] = 0;
   out_7434962643721543874[51] = 0;
   out_7434962643721543874[52] = 0;
   out_7434962643721543874[53] = 0;
}
void h_10(double *state, double *unused, double *out_3883496528120585261) {
   out_3883496528120585261[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_3883496528120585261[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_3883496528120585261[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_7801899207737847330) {
   out_7801899207737847330[0] = 0;
   out_7801899207737847330[1] = 9.8100000000000005*cos(state[1]);
   out_7801899207737847330[2] = 0;
   out_7801899207737847330[3] = 0;
   out_7801899207737847330[4] = -state[8];
   out_7801899207737847330[5] = state[7];
   out_7801899207737847330[6] = 0;
   out_7801899207737847330[7] = state[5];
   out_7801899207737847330[8] = -state[4];
   out_7801899207737847330[9] = 0;
   out_7801899207737847330[10] = 0;
   out_7801899207737847330[11] = 0;
   out_7801899207737847330[12] = 1;
   out_7801899207737847330[13] = 0;
   out_7801899207737847330[14] = 0;
   out_7801899207737847330[15] = 1;
   out_7801899207737847330[16] = 0;
   out_7801899207737847330[17] = 0;
   out_7801899207737847330[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_7801899207737847330[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_7801899207737847330[20] = 0;
   out_7801899207737847330[21] = state[8];
   out_7801899207737847330[22] = 0;
   out_7801899207737847330[23] = -state[6];
   out_7801899207737847330[24] = -state[5];
   out_7801899207737847330[25] = 0;
   out_7801899207737847330[26] = state[3];
   out_7801899207737847330[27] = 0;
   out_7801899207737847330[28] = 0;
   out_7801899207737847330[29] = 0;
   out_7801899207737847330[30] = 0;
   out_7801899207737847330[31] = 1;
   out_7801899207737847330[32] = 0;
   out_7801899207737847330[33] = 0;
   out_7801899207737847330[34] = 1;
   out_7801899207737847330[35] = 0;
   out_7801899207737847330[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_7801899207737847330[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_7801899207737847330[38] = 0;
   out_7801899207737847330[39] = -state[7];
   out_7801899207737847330[40] = state[6];
   out_7801899207737847330[41] = 0;
   out_7801899207737847330[42] = state[4];
   out_7801899207737847330[43] = -state[3];
   out_7801899207737847330[44] = 0;
   out_7801899207737847330[45] = 0;
   out_7801899207737847330[46] = 0;
   out_7801899207737847330[47] = 0;
   out_7801899207737847330[48] = 0;
   out_7801899207737847330[49] = 0;
   out_7801899207737847330[50] = 1;
   out_7801899207737847330[51] = 0;
   out_7801899207737847330[52] = 0;
   out_7801899207737847330[53] = 1;
}
void h_13(double *state, double *unused, double *out_3968422523914092763) {
   out_3968422523914092763[0] = state[3];
   out_3968422523914092763[1] = state[4];
   out_3968422523914092763[2] = state[5];
}
void H_13(double *state, double *unused, double *out_4222688818389211073) {
   out_4222688818389211073[0] = 0;
   out_4222688818389211073[1] = 0;
   out_4222688818389211073[2] = 0;
   out_4222688818389211073[3] = 1;
   out_4222688818389211073[4] = 0;
   out_4222688818389211073[5] = 0;
   out_4222688818389211073[6] = 0;
   out_4222688818389211073[7] = 0;
   out_4222688818389211073[8] = 0;
   out_4222688818389211073[9] = 0;
   out_4222688818389211073[10] = 0;
   out_4222688818389211073[11] = 0;
   out_4222688818389211073[12] = 0;
   out_4222688818389211073[13] = 0;
   out_4222688818389211073[14] = 0;
   out_4222688818389211073[15] = 0;
   out_4222688818389211073[16] = 0;
   out_4222688818389211073[17] = 0;
   out_4222688818389211073[18] = 0;
   out_4222688818389211073[19] = 0;
   out_4222688818389211073[20] = 0;
   out_4222688818389211073[21] = 0;
   out_4222688818389211073[22] = 1;
   out_4222688818389211073[23] = 0;
   out_4222688818389211073[24] = 0;
   out_4222688818389211073[25] = 0;
   out_4222688818389211073[26] = 0;
   out_4222688818389211073[27] = 0;
   out_4222688818389211073[28] = 0;
   out_4222688818389211073[29] = 0;
   out_4222688818389211073[30] = 0;
   out_4222688818389211073[31] = 0;
   out_4222688818389211073[32] = 0;
   out_4222688818389211073[33] = 0;
   out_4222688818389211073[34] = 0;
   out_4222688818389211073[35] = 0;
   out_4222688818389211073[36] = 0;
   out_4222688818389211073[37] = 0;
   out_4222688818389211073[38] = 0;
   out_4222688818389211073[39] = 0;
   out_4222688818389211073[40] = 0;
   out_4222688818389211073[41] = 1;
   out_4222688818389211073[42] = 0;
   out_4222688818389211073[43] = 0;
   out_4222688818389211073[44] = 0;
   out_4222688818389211073[45] = 0;
   out_4222688818389211073[46] = 0;
   out_4222688818389211073[47] = 0;
   out_4222688818389211073[48] = 0;
   out_4222688818389211073[49] = 0;
   out_4222688818389211073[50] = 0;
   out_4222688818389211073[51] = 0;
   out_4222688818389211073[52] = 0;
   out_4222688818389211073[53] = 0;
}
void h_14(double *state, double *unused, double *out_2996296156272387435) {
   out_2996296156272387435[0] = state[6];
   out_2996296156272387435[1] = state[7];
   out_2996296156272387435[2] = state[8];
}
void H_14(double *state, double *unused, double *out_3471721787382059345) {
   out_3471721787382059345[0] = 0;
   out_3471721787382059345[1] = 0;
   out_3471721787382059345[2] = 0;
   out_3471721787382059345[3] = 0;
   out_3471721787382059345[4] = 0;
   out_3471721787382059345[5] = 0;
   out_3471721787382059345[6] = 1;
   out_3471721787382059345[7] = 0;
   out_3471721787382059345[8] = 0;
   out_3471721787382059345[9] = 0;
   out_3471721787382059345[10] = 0;
   out_3471721787382059345[11] = 0;
   out_3471721787382059345[12] = 0;
   out_3471721787382059345[13] = 0;
   out_3471721787382059345[14] = 0;
   out_3471721787382059345[15] = 0;
   out_3471721787382059345[16] = 0;
   out_3471721787382059345[17] = 0;
   out_3471721787382059345[18] = 0;
   out_3471721787382059345[19] = 0;
   out_3471721787382059345[20] = 0;
   out_3471721787382059345[21] = 0;
   out_3471721787382059345[22] = 0;
   out_3471721787382059345[23] = 0;
   out_3471721787382059345[24] = 0;
   out_3471721787382059345[25] = 1;
   out_3471721787382059345[26] = 0;
   out_3471721787382059345[27] = 0;
   out_3471721787382059345[28] = 0;
   out_3471721787382059345[29] = 0;
   out_3471721787382059345[30] = 0;
   out_3471721787382059345[31] = 0;
   out_3471721787382059345[32] = 0;
   out_3471721787382059345[33] = 0;
   out_3471721787382059345[34] = 0;
   out_3471721787382059345[35] = 0;
   out_3471721787382059345[36] = 0;
   out_3471721787382059345[37] = 0;
   out_3471721787382059345[38] = 0;
   out_3471721787382059345[39] = 0;
   out_3471721787382059345[40] = 0;
   out_3471721787382059345[41] = 0;
   out_3471721787382059345[42] = 0;
   out_3471721787382059345[43] = 0;
   out_3471721787382059345[44] = 1;
   out_3471721787382059345[45] = 0;
   out_3471721787382059345[46] = 0;
   out_3471721787382059345[47] = 0;
   out_3471721787382059345[48] = 0;
   out_3471721787382059345[49] = 0;
   out_3471721787382059345[50] = 0;
   out_3471721787382059345[51] = 0;
   out_3471721787382059345[52] = 0;
   out_3471721787382059345[53] = 0;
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
void pose_err_fun(double *nom_x, double *delta_x, double *out_7434278868910034378) {
  err_fun(nom_x, delta_x, out_7434278868910034378);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_981124230347084186) {
  inv_err_fun(nom_x, true_x, out_981124230347084186);
}
void pose_H_mod_fun(double *state, double *out_4083258750297286936) {
  H_mod_fun(state, out_4083258750297286936);
}
void pose_f_fun(double *state, double dt, double *out_137700203688707446) {
  f_fun(state,  dt, out_137700203688707446);
}
void pose_F_fun(double *state, double dt, double *out_487623008401615929) {
  F_fun(state,  dt, out_487623008401615929);
}
void pose_h_4(double *state, double *unused, double *out_8408944055836084439) {
  h_4(state, unused, out_8408944055836084439);
}
void pose_H_4(double *state, double *unused, double *out_7434962643721543874) {
  H_4(state, unused, out_7434962643721543874);
}
void pose_h_10(double *state, double *unused, double *out_3883496528120585261) {
  h_10(state, unused, out_3883496528120585261);
}
void pose_H_10(double *state, double *unused, double *out_7801899207737847330) {
  H_10(state, unused, out_7801899207737847330);
}
void pose_h_13(double *state, double *unused, double *out_3968422523914092763) {
  h_13(state, unused, out_3968422523914092763);
}
void pose_H_13(double *state, double *unused, double *out_4222688818389211073) {
  H_13(state, unused, out_4222688818389211073);
}
void pose_h_14(double *state, double *unused, double *out_2996296156272387435) {
  h_14(state, unused, out_2996296156272387435);
}
void pose_H_14(double *state, double *unused, double *out_3471721787382059345) {
  H_14(state, unused, out_3471721787382059345);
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
