// FM synthesiser: banks of notes, envelopes, tone generators and channels,
// wired by settings, mixed to one signed stereo sample every "rate" clocks
// (docs/spec/fm_synth.md). test/fm_synth/model/fm3_model.py is the same
// thing in Python, and the test compares the two sample for sample.
//
// NOT ALL BUILT YET. Built: the envelopes, the generators (every wave, three
// inputs each, sync, ring, noise, wavetables), the nodes, the channels
// (distortion at twice the rate, filter, NEXT, SEND, the volumes), the DC
// blocker and the master volume, and the amp (distortion, two biquads, the
// feedback delay).
//
// Each sample it works the parts that are on: a bit a part at 0x300 of the
// settings (the envelopes' 32, the generators' 32, the channels' 8 and the
// amp's), in that order and by their numbers. A part that is off takes no
// time and keeps what it has, and what is sent to a channel or to the amp
// that is off is lost. Configured, they are all on.
//
// The envelopes have a small unit of their own. The rest is small and takes its time: one multiplier and one adder, worked a
// step a clock from a list of steps in a ROM (test/fm_synth/model/ucode.py
// writes the list, and says what a step is). A step takes four clocks:
//   0  its operands are chosen: bus A (to X, or whole as the wide X), bus B
//      (to Y) and bus C
//   1  ACC <= {0, ACC, C, ACC >> 17} +/- (wide X or X * Y)
//   2  ACC is shifted
//   3  R = that, limited, written to a register (rf), the state RAM (st),
//      a flag
// The settings are a RAM read a word at a time into sw; everything kept
// from one sample to the next is in the state RAM.
//
//   RDBACK  0: no read-back (rb_q is 0)
//   NT      wavetables: 16, 8, 4, or 0 for none
//   DLEN    the amp's feedback delay is 2^DLEN samples of 18 bits, left and right
//   DLMEM   1: the delay is in the machine's memory, 16 bits a sample, through
//           the memory port: no delay RAM here, and DLEN to 16
//   AW      (DLMEM) the memory's word address width
//   SINE_FILE   the quarter sine, 1,024 words of hex (rtl/fm_synth_sine.hex)
//   UCODE_FILE  the steps, 512 words (rtl/fm_synth_ucode.hex)
//   CONST_FILE  the constants, 128 words (rtl/fm_synth_const.hex)
//   GTAB_FILE   the filter's cutoffs, 2,048 words (rtl/fm_synth_gtab.hex)
//   TANH_FILE   the soft distortion's curve, 256 words (rtl/fm_synth_tanh.hex)
module fm_synth #(
    parameter NN     = 16,
    parameter NC     = 8,
    parameter RDBACK = 1,
    parameter NT     = 16,
    parameter DLEN   = 14,
    parameter DLMEM  = 0,
    parameter AW     = 21,
    parameter SINE_FILE  = "fm_synth_sine.hex",
    parameter UCODE_FILE = "fm_synth_ucode.hex",
    parameter CONST_FILE = "fm_synth_const.hex",
    parameter GTAB_FILE  = "fm_synth_gtab.hex",
    parameter TANH_FILE  = "fm_synth_tanh.hex"
) (
    input  wire            clk,
    input  wire            rst,            // envelopes, phases and outputs cleared; the settings stay

    input  wire [15:0]     rate,           // clocks per output sample (0: 65536)
    input  wire [NN-1:0]   gate,           // bit n: note n's key is down

    // Settings: 16-bit words (the spec's 2.5)
    input  wire            set_we,
    input  wire [9:0]      set_a,
    input  wire [15:0]     set_d,
    input  wire [1:0]      set_be,         // bytes written: bits 7-0, 15-8
    input  wire            rb_re,          // (RDBACK) read the word at rb_a
    input  wire [9:0]      rb_a,
    output reg  [15:0]     rb_q,           // ... here in the next clock, and held

    // Wavetables: sample wt_a[7:0] of table wt_a[11:8]
    input  wire            wt_we,
    input  wire [11:0]     wt_a,
    input  wire [15:0]     wt_d,

    output reg  signed [15:0] out_l,       // the last output sample
    output reg  signed [15:0] out_r,
    output reg             out_v,          // strobe: they are new

    // (DLMEM) The machine's memory: one requester on its scheduler. A read's
    // word is on mem_rdata with mem_rvalid, a clock or more after its mem_ack
    output reg             mem_req,        // held until mem_ack
    output reg             mem_we,
    output reg  [AW-1:0]   mem_addr,
    output reg  [15:0]     mem_wdata,
    input  wire            mem_ack,
    input  wire            mem_rvalid,
    input  wire [15:0]     mem_rdata
);
    integer k;

    // ================================================================ the list of steps
    wire [159:0] u;                        // the step that starts in this clock
    reg  [9:0]   upc;                      // ... and its place
    wire [9:0]   upn;
    fm_synth_rom #(.W(160), .AW(9), .FILE(UCODE_FILE)) urom (.clk(clk), .a(upn[8:0]), .q(u));
    wire [3:0]   u_as    = u[3:0];
    wire [4:0]   u_ra    = u[8:4];
    wire [2:0]   u_bs    = u[11:9];
    wire [4:0]   u_rb    = u[16:12];
    wire [1:0]   u_cs    = u[18:17];
    wire [7:0]   u_imm   = u[26:19];
    wire         u_ae    = u[27];
    wire [1:0]   u_z     = u[29:28];
    wire         u_sub   = u[30];
    wire         u_pas   = u[31];
    wire         u_kz    = u[32];
    wire         u_pka   = u[33];
    wire         u_pkw   = u[34];
    wire [4:0]   u_sh    = u[39:35];
    wire         u_shv   = u[40];
    wire [3:0]   u_sat   = u[44:41];
    wire         u_sz    = u[45];
    wire [4:0]   u_rw    = u[50:46];
    wire [2:0]   u_sr    = u[53:51];
    wire [1:0]   u_si    = u[55:54];
    wire [6:0]   u_sj    = u[62:56];
    wire [2:0]   u_wr    = u[65:63];
    wire [1:0]   u_wi    = u[67:66];
    wire [6:0]   u_wj    = u[74:68];
    wire         u_we    = u[75];
    wire [1:0]   u_wd    = u[77:76];
    wire [2:0]   u_sb    = u[80:78];
    wire [5:0]   u_swd   = u[86:81];
    wire [3:0]   u_fid   = u[90:87];
    wire [1:0]   u_nb    = u[92:91];
    wire [2:0]   u_ct    = u[95:93];
    wire         u_ci    = u[96];
    wire [3:0]   u_cj    = u[100:97];
    wire [4:0]   u_m     = u[105:101];
    wire [3:0]   u_m2    = u[109:106];
    wire [2:0]   u_fsrc  = u[112:110];
    wire [2:0]   u_fd    = u[115:113];
    wire         u_fwe   = u[116];
    wire [1:0]   u_xf    = u[118:117];
    wire [2:0]   u_xd    = u[121:119];
    wire [4:0]   u_pc    = u[126:122];
    wire         u_pi    = u[127];
    wire [4:0]   u_bc    = u[132:128];
    wire         u_bi    = u[133];
    wire [9:0]   u_bt    = u[143:134];
    wire         u_nx    = u[144];
    wire [1:0]   u_hk    = u[146:145];
    wire [3:0]   u_hj    = u[150:147];
    wire         u_hm    = u[151];
    wire         u_call  = u[152];
    wire         u_ret   = u[153];
    wire         u_cg    = u[154];
    reg  [15:0]  sw;                       // the settings word last read
    reg          clr;                      // after a reset: the state RAM is swept clean
    reg  [10:0]  cx;
    reg  [9:0]   lr;                       // where a routine goes back to
    reg  [31:0]  mk;                       // the parts of a kind that are on and not yet worked
    reg  [7:0]   ch_on;                    // the channels that are on, and the amp, as the sample started
    reg          amp_on;
    reg          c_on;                     // the channel this one goes into is on
    wire [31:0]  mk_low = mk & (~mk + 32'd1);              // the lowest of them
    wire [4:0]   mk_ix  = {|(mk_low & 32'hFFFF0000), |(mk_low & 32'hFF00FF00), |(mk_low & 32'hF0F0F0F0),
                           |(mk_low & 32'hCCCCCCCC), |(mk_low & 32'hAAAAAAAA)};
    wire [7:0]   ch_there = 8'hFF >> (8 - NC);
    reg  [31:0]  cv;                       // the conditions a step can ask about
    wire         pred  = cv[u_pc] ^ u_pi;
    wire         btake = cv[u_bc] ^ u_bi;
    assign       upn   = clr ? 10'd0 : u_ret ? lr : btake ? u_bt : upc + 10'd1;
    always @(posedge clk) begin
        upc <= upn;
        if (u_call) lr <= upc + 10'd1;
    end

    // ================================================================ settings, tables
    reg  [7:0]   s_lo [0:1023], s_hi [0:1023];
    reg  [9:0]   s_ra;
    // Configured, the settings are 0, but for the parts that are on: every envelope and generator
    // (0x300 to 0x303), and every channel and the amp (0x304, bits 8 to 0)
    function [7:0] on0(input integer a, input integer hi);
        on0 = (a >= 768 && a < 772) ? 8'hFF : (a == 772) ? ((hi != 0) ? 8'h01 : 8'hFF) : 8'h00;
    endfunction
    initial for (k = 0; k < 1024; k = k + 1) begin s_lo[k] = on0(k, 0); s_hi[k] = on0(k, 1); end
    always @(posedge clk) begin
        if (set_we && set_be[0]) s_lo[set_a] <= set_d[7:0];
        if (set_we && set_be[1]) s_hi[set_a] <= set_d[15:8];
        if (u_sb != 3'd0) sw <= {s_hi[s_ra], s_lo[s_ra]};
    end

    generate if (RDBACK != 0) begin : rdback
        reg [7:0] c_lo [0:1023], c_hi [0:1023];
        integer j;
        initial for (j = 0; j < 1024; j = j + 1) begin c_lo[j] = on0(j, 0); c_hi[j] = on0(j, 1); end
        always @(posedge clk) begin
            if (set_we && set_be[0]) c_lo[set_a] <= set_d[7:0];
            if (set_we && set_be[1]) c_hi[set_a] <= set_d[15:8];
            if (rst) rb_q <= 16'd0;
            else if (rb_re) rb_q <= {c_hi[rb_a], c_lo[rb_a]};
        end
    end else begin : no_rdback
        always @(posedge clk) rb_q <= 16'd0;
    end endgenerate

    (* rom_style = "block" *) reg  [14:0]  sine_rom [0:1023];
    reg  [14:0]  sine_q;
    (* rom_style = "block" *) reg  [24:0]  crom [0:127];             // the constants: eight tables of 16
    reg  [24:0]  cq;
    reg  [15:0]  ph;                       // the generator's phase, bent
    reg  [3:0]   gidx;                     // a distortion's drive
    wire [17:0]  fx;                       // the field of sw the step picks
    wire [15:0]  sw_n   = sw >> {u_nb, 2'b00};
    wire [3:0]   sw_nib = sw_n[3:0];       // ... when it is one of sw's four nibbles: a table's index
    initial $readmemh(SINE_FILE, sine_rom);
    initial $readmemh(CONST_FILE, crom);
    always @(posedge clk) begin
        sine_q <= sine_rom[ph[14] ? ~ph[13:4] : ph[13:4]];
        cq     <= crom[{u_ct, u_ci ? u_cj : u_cg ? gidx : sw_nib}];
    end

    // The filter's g for each cutoff, of 2^24; and the soft curve: 15 bits a
    // point, and above them the step to the next
    reg  [10:0]  cut;
    reg  signed [30:0] xd;                 // a sample, driven
    wire [30:0]  ax = xd[30] ? -xd : xd;
    wire [24:0]  gt_q, th_q;
    fm_synth_rom #(.W(25), .AW(11), .FILE(GTAB_FILE)) gt_rom (.clk(clk), .a(cut), .q(gt_q));
    fm_synth_rom #(.W(25), .AW(8), .FILE(TANH_FILE)) th_rom (.clk(clk), .a(ax[16:9]), .q(th_q));

    reg  [3:0]   tsel;                     // the generator's table
    wire [11:0]  wt_ra = {tsel, ph[15:8] + {7'd0, u_nx}};
    wire [15:0]  wt_q;
    generate if (NT != 0) begin : tables
        reg [15:0] wt [0:256*NT-1];
        reg [15:0] q;
        integer j;
        initial for (j = 0; j < 256 * NT; j = j + 1) wt[j] = 16'd0;
        always @(posedge clk) begin
            if (wt_we) wt[wt_a % (256 * NT)] <= wt_d;
            q <= wt[wt_ra % (256 * NT)];
        end
        assign wt_q = q;
    end else begin : no_tables
        assign wt_q = 16'd0;
    end endgenerate

    // Where each generator's noise starts
    reg  [22:0] seed [0:31];
    reg  [63:0] sd;
    initial for (k = 0; k < 32; k = k + 1) begin
        sd = ({32'd0, k} + 64'd1) * 64'h9E3779B1 >> 9;
        seed[k] = (sd[22:0] == 23'd0) ? 23'd1 : sd[22:0];
    end

    // ================================================================ what is kept
    // The state RAM: {region, place}. Regions: 0 the nodes, 1 the envelopes'
    // levels, 2 their states {rose, key, state}, 3 the generators' phases,
    // 4 their outputs of two samples before, 5 their noise, 6 the channels'
    // sums, 7 the output's.
    reg  [39:0]  st [0:1023];
    reg  [39:0]  st_q;
    reg  [9:0]   st_ra, st_wa;
    reg          st_we;
    reg  [39:0]  st_wd;
    initial for (k = 0; k < 1024; k = k + 1) st[k] = 40'd0;
    always @(posedge clk) begin
        if (st_we) st[st_wa] <= st_wd;
        st_q <= st[st_ra];
    end
    reg  [39:0]  rf [0:31];                // the registers
    initial for (k = 0; k < 32; k = k + 1) rf[k] = 40'd0;

    reg  [4:0]   ix;                       // the part
    reg  [15:0]  cnt;
    reg          due;                      // an output sample is to be made
    reg  [NN-1:0] gate_s;
    reg  [7:0]   fl;                       // the flags
    reg  [3:0]   nt;                       // a note
    reg  [6:0]   nptr;                     // a node, or an envelope
    reg  [2:0]   cptr;                     // a channel
    reg          pv, c_amp;                // ... and there is one; the channel goes to the amp
    reg  [1:0]   c_shape;
    reg          c_filt, c_drv;
    reg  [3:0]   hch;                      // whose distortion: a channel's, or the amp's left (8) or right
    reg  [4:0]   rp [0:15];                // where each one's distortion is in its rings
    initial for (k = 0; k < 16; k = k + 1) rp[k] = 5'd0;
    // the amp
    reg          side, bqk;                // right; the second biquad
    reg  [DLEN-1:0] fbdly, dpos;
    wire [17:0]  dl_q;                     // what the delay gives back, for this side
    reg  [31:0]  dlb;                      // (DLMEM) where it is in the machine's memory
    wire [AW-1:0] dlbase = dlb[AW-1:0];
    reg  [1:0]   dv;                       // ... and its two words for this sample are here
    // a generator
    reg  [2:0]   wave, fbv;
    reg  [3:0]   mult;
    reg          sync, ring, restart, g_rose, det0;
    reg  [11:0]  pw;
    reg  [15:0]  flo;
    reg  [2:0]   wh0, wh1, wh2;            // what each input does (4: nothing)
    reg  [22:0]  lfsr;
    reg          b19o, p19, pwrap, pmsb_p;         // (the last two: of the generator before, by number)

    // ================================================================ the envelopes
    // Worked here, apart from the steps and with a multiplier of their own: as a sample starts and
    // before any generator, those that are on, the lowest number first, five clocks each (and one
    // for each that is off on the way). An envelope's two settings words are kept again here, to be
    // read together, and its level, state and key in a RAM of its own. Where a step asks the state
    // RAM for an envelope's node or for its top 16 bits, it is given them from that RAM.
    localparam [1:0] ST_A = 2'd0, ST_D = 2'd1, ST_S = 2'd2, ST_R = 2'd3;
    reg  [7:0]   ea_lo [0:31], ea_hi [0:31], eb_lo [0:31], eb_hi [0:31];
    reg  [31:0]  env_on = 32'hFFFFFFFF;    // the envelopes that are on (0x300, 0x301)
    reg  [26:0]  ev [0:31];                // {key, state, level}
    initial for (k = 0; k < 32; k = k + 1) begin
        ea_lo[k] = 8'd0;  ea_hi[k] = 8'd0;  eb_lo[k] = 8'd0;  eb_hi[k] = 8'd0;  ev[k] = {1'b0, ST_R, 24'd0};
    end
    always @(posedge clk) if (set_we) begin
        if (set_a[9:6] == 4'b0001 && !set_a[0] && set_be[0]) ea_lo[set_a[5:1]] <= set_d[7:0];
        if (set_a[9:6] == 4'b0001 && !set_a[0] && set_be[1]) ea_hi[set_a[5:1]] <= set_d[15:8];
        if (set_a[9:6] == 4'b0001 &&  set_a[0] && set_be[0]) eb_lo[set_a[5:1]] <= set_d[7:0];
        if (set_a[9:6] == 4'b0001 &&  set_a[0] && set_be[1]) eb_hi[set_a[5:1]] <= set_d[15:8];
        if (set_a == 10'h300 && set_be[0]) env_on[7:0]   <= set_d[7:0];
        if (set_a == 10'h300 && set_be[1]) env_on[15:8]  <= set_d[15:8];
        if (set_a == 10'h301 && set_be[0]) env_on[23:16] <= set_d[7:0];
        if (set_a == 10'h301 && set_be[1]) env_on[31:24] <= set_d[15:8];
    end
    function [23:0] att(input [3:0] rate);
        case (rate)
            4'd1: att = 24'd44;
            4'd2: att = 24'd79;
            4'd3: att = 24'd142;
            4'd4: att = 24'd255;
            4'd5: att = 24'd459;
            4'd6: att = 24'd826;
            4'd7: att = 24'd1486;
            4'd8: att = 24'd2675;
            4'd9: att = 24'd4815;
            4'd10: att = 24'd8666;
            4'd11: att = 24'd15600;
            4'd12: att = 24'd28079;
            4'd13: att = 24'd50543;
            4'd14: att = 24'd90977;
            4'd15: att = 24'd163758;
            default: att = 24'd0;
        endcase
    endfunction
    function [16:0] fall(input [3:0] rate);
        case (rate)
            4'd1: fall = 17'd117;
            4'd2: fall = 17'd191;
            4'd3: fall = 17'd313;
            4'd4: fall = 17'd514;
            4'd5: fall = 17'd843;
            4'd6: fall = 17'd1382;
            4'd7: fall = 17'd2267;
            4'd8: fall = 17'd3717;
            4'd9: fall = 17'd6096;
            4'd10: fall = 17'd9996;
            4'd11: fall = 17'd16390;
            4'd12: fall = 17'd26871;
            4'd13: fall = 17'd44047;
            4'd14: fall = 17'd72176;
            4'd15: fall = 17'd118205;
            default: fall = 17'd0;
        endcase
    endfunction
    reg          erun;                     // they are being worked: the steps wait
    reg  [2:0]   ep;
    reg  [31:0]  em;                       // those on and not yet worked: bit 0 is envelope ei's
    reg  [4:0]   ei;
    reg  [31:0]  erose;                    // the envelopes whose keys went down in this sample
    wire [15:0]  e_a   = {ea_hi[ei], ea_lo[ei]};           // AR, DR, SL, RR
    wire [15:0]  e_b   = {eb_hi[ei], eb_lo[ei]};           // NOTE, GSRC
    wire [6:0]   e_gs  = e_b[10:4];
    wire         e_gse = (e_gs >= 7'd33) && (e_gs <= 7'd64);   // its key is another envelope's node
    wire [26:0]  e_v   = ev[ei];
    wire [23:0]  e_lv  = e_v[23:0];
    wire [23:0]  e_tgt = {e_a[11:8], e_a[11:8], e_a[11:8], e_a[11:8], 8'd0};       // SL x 4369, 8 places up
    // the RAM's second reading: for a key that is an envelope's node, and for the steps
    wire [6:0]   m_pl   = place(u_si, u_sj);
    wire [6:0]   m_pl33 = m_pl - 7'd33;
    wire [6:0]   e_gs33 = e_gs - 7'd33;
    wire [4:0]   er_a   = erun ? e_gs33[4:0] : (u_sr == 3'd1) ? m_pl[4:0] : m_pl33[4:0];
    reg  [23:0]  er_q;
    reg          er_lv, er_nd;
    always @(posedge clk) begin
        er_q  <= ev[er_a][23:0];
        er_lv <= (u_sr == 3'd1) && (m_pl[6:5] == 2'b01);                    // its top 16 bits
        er_nd <= (u_sr == 3'd0) && (m_pl >= 7'd33) && (m_pl <= 7'd64);      // its node
    end
    wire [39:0]  st_qm = er_lv ? {24'd0, er_q[23:8]} : er_nd ? {25'd0, er_q[23:9]} : st_q;

    reg          e_key, e_rise;
    reg  [1:0]   e_s;
    reg  signed [24:0] e_x;
    wire         e_gt = (e_x > 25'sd0);            // (in its decay: it is above its sustain level)
    reg  signed [17:0] e_y;
    reg  signed [42:0] e_p;
    wire         e_k   = (e_gs == 7'd0) ? gate_s[e_b[3:0]] : e_gse ? (er_q[23:9] != 15'd0)
                       : (!st_q[15] && st_q[14:0] != 15'd0);
    wire [1:0]   e_s1  = (e_k && !e_v[26]) ? ST_A : (!e_k && e_v[26]) ? ST_R : e_v[25:24];
    wire [23:0]  e_d   = (e_p[41:24] == 18'd0) ? 24'd1 : {6'd0, e_p[41:24]};       // the share, and never less than 1
    wire [24:0]  e_up  = {1'b0, e_lv} + {1'b0, att(e_a[3:0])};
    wire [23:0]  e_dn  = e_lv - e_d;
    reg  [23:0]  e_new;
    reg  [1:0]   e_sn;
    always @* begin
        e_new = e_lv;
        e_sn  = e_s;
        case (e_s)
            ST_A: if (e_a[3:0] != 4'd0) begin
                if (e_up >= 25'h0FFFFFF) begin e_new = 24'hFFFFFF;  e_sn = ST_D; end
                else e_new = e_up[23:0];
            end
            ST_D: if (!e_gt) e_sn = ST_S;
                else if (e_a[7:4] != 4'd0) begin
                    if (e_dn <= e_tgt) begin e_new = e_tgt;  e_sn = ST_S; end
                    else e_new = e_dn;
                end
            ST_R: if (e_a[15:12] != 4'd0 && e_lv != 24'd0) e_new = e_dn;
            default: ;
        endcase
    end
    always @(posedge clk) begin
        case (ep)
            3'd0: if (erun) begin                          // the next that is on
                if (em == 32'd0) erun <= 1'b0;
                else if (em[0]) ep <= 3'd1;
                else begin ei <= ei + 5'd1;  em <= {1'b0, em[31:1]}; end
            end
            3'd1: ep <= 3'd2;                              // (its key's node is read)
            3'd2: begin                                    // its key, and what there is to multiply
                e_key  <= e_k;
                e_rise <= e_k && !e_v[26];
                e_s    <= e_s1;
                e_x    <= (e_s1 == ST_D) ? {1'b0, e_lv} - {1'b0, e_tgt} : {1'b0, e_lv};
                e_y    <= {1'b0, fall((e_s1 == ST_D) ? e_a[7:4] : e_a[15:12])};
                ep     <= 3'd3;
            end
            3'd3: begin e_p <= e_x * e_y;  ep <= 3'd4; end
            default: begin
                erose[ei] <= e_rise;
                ei        <= ei + 5'd1;
                em        <= {1'b0, em[31:1]};
                ep        <= 3'd0;
            end
        endcase
        if (u_m == 5'd14) begin em <= env_on;  ei <= 5'd0;  erun <= 1'b1;  ep <= 3'd0;  erose <= 32'd0; end
        // (one way into the RAM: an envelope's new level, or the reset's sweep)
        if (clr || ep == 3'd4) ev[clr ? cx[4:0] : ei] <= clr ? {1'b0, ST_R, 24'd0} : {e_key, e_sn, e_new};
        if (rst) begin erun <= 1'b0;  ep <= 3'd0;  erose <= 32'd0; end
    end

    // ================================================================ a step's first clock
    wire [39:0]  rfa = rf[u_ra];
    wire [39:0]  rfb = rf[u_rb];
    function [17:0] vol(input [6:0] v);    // a volume: held to 64
        vol = (v[6] && v[5:0] != 6'd0) ? 18'd64 : {11'd0, v};
    endfunction
    reg  [17:0]  fx_v;                     // the fields of sw there are (ucode.py's FIELD)
    always @* case (u_fid)
        4'd0:    fx_v = {14'd0, sw[3:0]};
        4'd1:    fx_v = {14'd0, sw[7:4]};
        4'd2:    fx_v = {14'd0, sw[11:8]};
        4'd3:    fx_v = {14'd0, sw[15:12]};
        4'd4:    fx_v = {10'd0, sw[7:0]};
        4'd5:    fx_v = {{10{sw[15]}}, sw[15:8]};
        4'd6:    fx_v = {{11{sw[15]}}, sw[15:9]};
        4'd7:    fx_v = {7'd0, sw[10:0]};
        4'd8:    fx_v = vol(sw[6:0]);
        4'd9:    fx_v = vol(sw[14:8]);
        4'd10:   fx_v = {{2{sw[15]}}, sw};
        4'd11:   fx_v = {17'd0, sw[0]};
        4'd12:   fx_v = {16'd0, sw[2:1]};
        4'd13:   fx_v = {11'd0, sw[6:0]};
        default: fx_v = 18'd0;
    endcase
    assign       fx   = fx_v;

    // The wave, from the phase
    wire [14:0]  tri_t  = ph[14:0];
    wire [15:0]  tri_u  = ph[15] ? ~{tri_t, 1'b0} : {tri_t, 1'b0};
    wire signed [15:0] w_tri0 = {~tri_u[15], tri_u[14:0]};
    wire signed [15:0] w_tri  = (ring && pmsb_p) ? ~w_tri0 : w_tri0;
    wire signed [15:0] w_saw  = {~ph[15], ph[14:0]};
    wire signed [15:0] w_pul  = (ph[15:4] < pw) ? 16'sd32767 : -16'sd32768;
    wire signed [15:0] w_sin  = ph[15] ? -$signed({1'b0, sine_q}) : $signed({1'b0, sine_q});
    reg  signed [15:0] w_sel;
    always @* case (wave)
        3'd1:    w_sel = w_saw;
        3'd2:    w_sel = w_tri;
        3'd3:    w_sel = w_pul;
        3'd4:    w_sel = lfsr[22:7];
        3'd6:    w_sel = 16'sd32767;
        default: w_sel = w_sin;
    endcase

    // A channel's distortion keeps three rings in one RAM, {channel, ring,
    // place}: its last 30 inputs, its last 30 shaped second samples, and 15
    // shaped first samples. Two places are read at once, to be added
    reg  [21:0]  hs [0:2047];
    reg  [21:0]  hs_qa, hs_qb;
    reg  [10:0]  hs_wa;
    reg          hs_we;
    wire [4:0]   rp_q  = rp[hch];
    wire [4:0]   rp_fw = rp_q - {1'b0, u_hj};
    wire [4:0]   rp_bk = rp_q - 5'd29 + {1'b0, u_hj};
    wire [3:0]   rp_md = rp_q[3:0] - 4'd14;
    wire [10:0]  hs_aa = u_hm ? {hch, 2'd2, 1'b0, rp_md} : {hch, u_hk, rp_fw};
    wire [10:0]  hs_ab = {hch, u_hk, rp_bk};
    wire [10:0]  hs_pa = hs_we ? hs_wa : hs_aa;
    wire [10:0]  hwa0  = {hch, u_hk, u_hm ? {1'b0, rp_q[3:0]} : rp_q};
    initial for (k = 0; k < 2048; k = k + 1) hs[k] = 22'd0;
    wire signed [22:0] h_pre = {hs_qa[21], hs_qa} + {hs_qb[21], hs_qb};

    // The shapes, of xd
    wire [18:0]  p_th   = {9'd0, th_q[24:15]} * {10'd0, ax[8:0]};
    reg  [9:0]   p_th_r;                   // (a clock for the multiply)
    always @(posedge clk) p_th_r <= p_th[18:9];
    wire [14:0]  s_cv   = (|ax[30:17]) ? 15'd32745 : th_q[14:0] + {5'd0, p_th_r};
    wire signed [15:0] s_soft = xd[30] ? -$signed({1'b0, s_cv}) : $signed({1'b0, s_cv});
    wire signed [15:0] s_hard = (xd > 31'sd32767) ? 16'sd32767 : (xd < -31'sd32768) ? -16'sd32768 : xd[15:0];
    wire [16:0]  s_fu   = xd[16:0] + 17'd32768;
    wire [15:0]  s_fv   = s_fu[16] ? ~s_fu[15:0] : s_fu[15:0];
    wire signed [15:0] s_fold = {~s_fv[15], s_fv[14:0]};
    wire signed [15:0] s_asym = !xd[30] ? s_soft : (xd < -31'sd16384) ? -16'sd16384 : xd[15:0];
    wire signed [15:0] shp    = (c_shape == 2'd1) ? s_hard : (c_shape == 2'd2) ? s_fold : (c_shape == 2'd3) ? s_asym : s_soft;
    reg  signed [15:0] shp_r;
    always @(posedge clk) shp_r <= shp;

    // The filter's division: 2^48 and half of d, over d, two bits a clock
    reg  [1:0]   fp;
    reg  [26:0]  fd;
    reg  [27:0]  f_rem;
    reg  [25:0]  f_q, f_n;
    reg  [3:0]   f_cnt;
    wire [27:0]  f_t1  = {f_rem[26:0], f_n[25]};
    wire         f_g1  = (f_t1 >= {1'b0, fd});
    wire [27:0]  f_r1  = f_g1 ? f_t1 - {1'b0, fd} : f_t1;
    wire [27:0]  f_t2  = {f_r1[26:0], f_n[24]};
    wire         f_g2  = (f_t2 >= {1'b0, fd});
    wire [27:0]  f_r2  = f_g2 ? f_t2 - {1'b0, fd} : f_t2;

    reg  [39:0]  bus_a, bus_c;
    reg  [17:0]  bus_b;
    wire [8:0]   frac_n = 9'd256 - {1'b0, ph[7:0]};
    always @* begin
        case (u_as)
            4'd1:    bus_a = st_qm;
            4'd2:    bus_a = {{24{w_sel[15]}}, w_sel};
            4'd3:    bus_a = {15'd0, cq};
            4'd4:    bus_a = {16'd0, sw[7:0], flo};
            4'd5:    bus_a = {32'd0, u_imm};
            4'd6:    bus_a = {{17{h_pre[22]}}, h_pre};
            4'd7:    bus_a = {{18{hs_qa[21]}}, hs_qa};
            4'd8:    bus_a = {{24{wt_q[15]}}, wt_q};
            4'd9:    bus_a = {{24{shp_r[15]}}, shp_r};
            4'd10:   bus_a = {15'd0, gt_q};
            4'd11:   bus_a = {15'd0, f_q[24:0]};
            4'd12:   bus_a = {36'd0, sw_nib};                       // one of sw's nibbles
            4'd13:   bus_a = {{22{dl_q[17]}}, dl_q};
            4'd14:   bus_a = {{16{sw[7]}}, sw[7:0], flo};
            default: bus_a = rfa;
        endcase
        case (u_bs)
            3'd1:    bus_b = fx;
            3'd2:    bus_b = cq[17:0];
            3'd3:    bus_b = {10'd0, u_imm};
            3'd4:    bus_b = {1'b0, rfb[16:0]};
            3'd5:    bus_b = rfb[34:17];
            3'd6:    bus_b = (u_imm[1:0] == 2'd0) ? {10'd0, ph[7:0]} : (u_imm[1:0] == 2'd1) ? {9'd0, frac_n}
                           : (mult == 4'd0) ? 18'd1 : {13'd0, mult, 1'b0};
            3'd7:    bus_b = {5'd0, ~fx[7], {4{fx[7]}}, fx[7:0]};  // 4096 and the detune
            default: bus_b = rfb[17:0];
        endcase
        case (u_cs)
            2'd1:    bus_c = st_qm;
            2'd2:    bus_c = 40'd1 << u_imm[4:0];
            2'd3:    bus_c = {st_q[23:0], 16'd0};
            default: bus_c = rfb;
        endcase
        if (u_kz) bus_c = (restart && g_rose) ? 40'd0 : {16'd0, st_q[23:0]};       // the phase: bit 24 is its wrap
    end

    // A place in the state RAM
    function [6:0] place(input [1:0] how, input [6:0] j);
        case (how)
            2'd1:    place = j + {2'b00, ix};
            2'd2:    place = j + nptr;
            2'd3:    place = {j[6:3], cptr};
            default: place = j;
        endcase
    endfunction
    wire [9:0]   wa0 = {u_wr, place(u_wi, u_wj)};
    always @* begin
        case (u_sb)
            3'd1:    s_ra = {5'b00000, nt, u_swd[0]};
            3'd2:    s_ra = {4'b0001, ix, u_swd[0]};
            3'd3:    s_ra = {2'b01, ix, u_swd[2:0]};
            3'd4:    s_ra = {4'b1000, ix[2:0], u_swd[2:0]};
            3'd6:    s_ra = {4'b1010, (bqk ? 6'h1A : 6'h10) + u_swd};      // a biquad's
            3'd7:    s_ra = {4'b1100, u_swd};                               // the parts that are on
            default: s_ra = {4'b1010, u_swd};
        endcase
        st_ra = erun ? {3'd0, e_gs} : {u_sr, place(u_si, u_sj)};     // (an envelope's key: a node)
    end

    wire [2:0]   whk = (u_imm[3:2] == 2'd0) ? wh0 : (u_imm[3:2] == 2'd1) ? wh1 : wh2;
    wire [2:0]   whc = {u_imm[4], u_imm[1:0]};          // (4: the input is not used)
    always @* begin
        cv = 32'd0;
        cv[8:1] = fl;
        cv[9]   = (ix == u_imm[4:0]);
        cv[10]  = due;
        cv[11]  = !erun;                                   // the envelopes are done
        cv[14]  = (whk == whc);
        cv[15]  = (wh0 == whc) || (wh1 == whc) || (wh2 == whc);
        cv[16]  = (NT != 0) && (wave == 3'd5);
        cv[17]  = (fbv != 3'd0);
        cv[18]  = pv;
        cv[19]  = c_amp;
        cv[20]  = c_drv;
        cv[21]  = c_filt;
        cv[22]  = side;
        cv[25]  = (wh0 == 3'd4) && (wh1 == 3'd4) && (wh2 == 3'd4);
        cv[27]  = det0;
        cv[28]  = (DLMEM == 0) || (dv == 2'b11);
        cv[29]  = (mk == 32'd0);
        cv[30]  = amp_on;
        cv[31]  = c_on;
    end

    // ================================================================ the three clocks
    reg  signed [24:0] xr;
    reg  signed [39:0] xw, cr;
    reg  signed [17:0] yr;
    reg  signed [47:0] acc;
    // a step's fields for its later clocks
    reg          a1_ae, a1_sub, a1_pas, a1_kill;
    reg  [1:0]   a1_z;
    reg  [4:0]   a1_sh, a2_sh, a1_rw, a2_rw, a3_rw;
    reg          a1_shv, a2_shv, a1_sz, a2_sz, a3_sz, a1_rwe, a2_rwe, a3_rwe, a1_we, a2_we, a3_we;
    reg          a1_fwe, a2_fwe, a3_fwe, a1_ok, a2_ok, a3_ok;
    reg  [3:0]   a1_sat, a2_sat, a3_sat;
    reg  [2:0]   a1_fsrc, a2_fsrc, a3_fsrc, a1_fd, a2_fd, a3_fd;
    reg  [3:0]   a1_m2, a2_m2, a3_m2;
    reg  [10:0]  a1_hw, a2_hw, a3_hw;
    reg  [9:0]   a1_wa, a2_wa, a3_wa;
    reg  [1:0]   a1_wd, a2_wd, a3_wd, a1_k, a2_k, a3_k;

    wire signed [42:0] mxy = xr * yr;
    wire signed [47:0] add = a1_kill ? 48'sd0 : a1_pas ? {{8{xw[39]}}, xw} : {{5{mxy[42]}}, mxy};
    reg  signed [47:0] zv;
    always @* case (a1_z)
        2'd1:    zv = acc;
        2'd2:    zv = {{8{cr[39]}}, cr};
        2'd3:    zv = acc >>> 17;
        default: zv = 48'sd0;
    endcase

    wire [4:0]   sh_e = a2_shv ? (5'd8 - {2'b00, fbv}) : a2_sh;
    reg  signed [47:0] sv;                 // ACC, shifted
    reg  signed [39:0] r;
    always @* case (a3_sat)
        4'd1:    r = (sv > 48'sd32767) ? 40'sd32767 : (sv < -48'sd32768) ? -40'sd32768 : sv[39:0];
        4'd2:    r = (sv > 48'sd2097151) ? 40'sd2097151 : (sv < -48'sd2097152) ? -40'sd2097152 : sv[39:0];
        4'd3:    r = (sv > 48'sd2147483647) ? 40'sd2147483647 : (sv < -48'sd2147483648) ? -40'sd2147483648 : sv[39:0];
        4'd4:    r = sv[47] ? 40'sd0 : (sv > 48'sd65535) ? 40'sd65535 : sv[39:0];
        4'd5:    r = sv[47] ? 40'sd0 : (sv > 48'sd16777215) ? 40'sd16777215 : sv[39:0];
        4'd6:    r = {15'd0, a3_sz & sv[24], (a3_sz && sync && pwrap) ? 24'd0 : sv[23:0]};
        4'd7:    r = sv[47] ? 40'sd0 : (sv > 48'sd2047) ? 40'sd2047 : sv[39:0];
        4'd8:    r = (DLMEM != 0) ? ((sv > 48'sd32767) ? 40'sd32767 : (sv < -48'sd32768) ? -40'sd32768 : sv[39:0])
                 : (sv > 48'sd131071) ? 40'sd131071 : (sv < -48'sd131072) ? -40'sd131072 : sv[39:0];   // the delay's limit
        4'd9:    r = {25'd0, sv[14:0]};
        default: r = sv[39:0];
    endcase
    wire         r_z = (r == 40'sd0);
    reg          fnew;
    always @* case (a3_fsrc)
        3'd1:    fnew = r_z;
        3'd2:    fnew = sv[47] | r_z;
        default: fnew = sv[47];
    endcase

    // The envelope's key: its note's, or a node above 0
    wire [3:0]   d_gd = sw[12:9], d_sn = sw[3:0], d_nx = sw[11:8];

    always @* begin
        st_we = a3_we && a3_ok;
        st_wa = a3_wa;
        case (a3_wd)
            2'd1:    st_wd = {17'd0, lfsr};
            2'd3:    st_wd = 40'd0;
            default: st_wd = r;
        endcase
        if (clr) begin
            st_we = 1'b1;
            st_wa = cx[9:0];
            st_wd = (cx[9:7] == 3'd5) ? {17'd0, seed[cx[4:0]]} : (cx[9:7] == 3'd2) ? 40'd3 : 40'd0;
        end
    end

    always @* begin
        hs_we = (a3_m2 == 4'd7) && a3_ok;
        hs_wa = a3_hw;
        if (clr) begin hs_we = 1'b1; hs_wa = cx; end
    end
    always @(posedge clk) begin
        // (one RAM of two ports: a write takes the first, and no step reads a ring in the clock one is written)
        if (hs_we) hs[hs_pa] <= clr ? 22'd0 : r[21:0];
        hs_qa <= hs[hs_pa];
    end
    always @(posedge clk) begin
        hs_qb <= hs[hs_ab];
    end

    always @(posedge clk) begin
        out_v <= 1'b0;
        // clock 0: the operands, and the fields that go on
        xr <= bus_a[24:0];  xw <= bus_a;  yr <= bus_b;  cr <= bus_c;
        a1_ae <= u_ae;  a1_sub <= u_sub;  a1_pas <= u_pas;  a1_z <= u_z;  a1_kill <= u_pka && !pred;
        a1_sh <= u_sh;  a1_shv <= u_shv;  a1_sat <= u_sat;  a1_sz <= u_sz;  a1_rw <= u_rw;  a1_rwe <= (u_rw != 5'd0);
        a1_we <= u_we;  a1_wa <= wa0;  a1_wd <= u_wd;  a1_m2 <= u_m2;  a1_fsrc <= u_fsrc;  a1_fd <= u_fd;
        a1_fwe <= u_fwe;  a1_ok <= !(u_pkw && !pred);  a1_k <= u_imm[1:0];  a1_hw <= hwa0;
        // clock 1
        if (a1_ae) acc <= a1_sub ? zv - add : zv + add;
        a2_sh <= a1_sh;  a2_shv <= a1_shv;  a2_sat <= a1_sat;  a2_sz <= a1_sz;  a2_rw <= a1_rw;  a2_rwe <= a1_rwe;
        a2_we <= a1_we;  a2_wa <= a1_wa;  a2_wd <= a1_wd;  a2_m2 <= a1_m2;  a2_fsrc <= a1_fsrc;  a2_fd <= a1_fd;
        a2_fwe <= a1_fwe;  a2_ok <= a1_ok;  a2_k <= a1_k;  a2_hw <= a1_hw;
        // clock 2
        sv <= acc >>> sh_e;
        a3_sat <= a2_sat;  a3_sz <= a2_sz;  a3_rw <= a2_rw;  a3_rwe <= a2_rwe;  a3_we <= a2_we;  a3_wa <= a2_wa;
        a3_wd <= a2_wd;  a3_m2 <= a2_m2;  a3_fsrc <= a2_fsrc;  a3_fd <= a2_fd;  a3_fwe <= a2_fwe;  a3_ok <= a2_ok;
        a3_k <= a2_k;  a3_hw <= a2_hw;
        // clock 3
        if (a3_rwe && a3_ok) rf[a3_rw] <= r;
        if (a3_fwe && a3_ok) fl[a3_fd] <= fnew;
        if (a3_ok) case (a3_m2)
            4'd1: ph <= r[15:0];
            4'd2: p19 <= r[19];
            4'd5: out_l <= r[15:0];
            4'd6: begin out_r <= r[15:0];  out_v <= 1'b1; end
            4'd8: xd <= r[30:0];
            4'd9: cut <= r[10:0];
            4'd10: begin fd <= r[26:0] + 27'd16777216;  fp <= 2'd1; end     // d = 1 + g(g + k)
            default: ;
        endcase

        // the division
        if (fp == 2'd1) begin
            f_rem <= 28'd4194304;                          // the top 22 bits of 2^48 and half of d
            f_n   <= fd[26:1];
            f_cnt <= 4'd12;
            fp    <= 2'd2;
        end else if (fp == 2'd2) begin
            f_rem <= f_r2;
            f_q   <= {f_q[23:0], f_g1, f_g2};
            f_n   <= {f_n[23:0], 2'b00};
            f_cnt <= f_cnt - 4'd1;
            if (f_cnt == 4'd0) fp <= 2'd0;
        end

        // a step's strobes, as it starts
        if (u_xf == 2'd1) fl[u_xd] <= (fx == 18'd0);
        if (u_xf == 2'd2) fl[u_xd] <= (fx[7:0] == u_imm);
        if (u_xf == 2'd3) fl[u_xd] <= (st_q[23:0] == 24'd0);
        case (u_m)
            5'd3: begin pwrap <= st_q[24];  pmsb_p <= st_q[23];  wave <= sw[2:0];  mult <= sw[6:3];  sync <= sw[7];  ring <= sw[8];  restart <= sw[9];  fbv <= sw[12:10]; end
            5'd4: begin pw <= sw[11:0];  tsel <= sw[15:12]; end
            5'd5: begin
                nt <= sw[3:0];  nptr <= {2'b00, sw[8:4]};  cptr <= d_gd[2:0] - 3'd1;  g_rose <= erose[sw[8:4]];
                pv <= (d_gd != 4'd0) && ({28'd0, d_gd} <= NC) && ch_on[d_gd[2:0] - 3'd1];
            end
            5'd6: begin
                nptr <= sw[6:0];
                if (u_imm[1:0] == 2'd0) wh0 <= (sw[6:0] == 7'd0) ? 3'd4 : {1'b0, sw[8:7]};
                if (u_imm[1:0] == 2'd1) wh1 <= (sw[6:0] == 7'd0) ? 3'd4 : {1'b0, sw[8:7]};
                if (u_imm[1:0] == 2'd2) wh2 <= (sw[6:0] == 7'd0) ? 3'd4 : {1'b0, sw[8:7]};
            end
            5'd7: flo <= sw;
            5'd8: lfsr <= st_q[22:0];
            5'd9: b19o <= st_q[19];
            5'd10: if (wave == 3'd4 && p19 && !b19o) lfsr <= {lfsr[21:0], lfsr[22] ^ lfsr[17]};
            5'd11: det0 <= (sw[15:8] == 8'd0);
            5'd12: if (u_imm[0]) dlb[31:16] <= sw; else dlb[15:0] <= sw;
            5'd14: begin due <= 1'b0;  gate_s <= gate; end
            5'd15: begin cptr <= d_sn[2:0] - 3'd1;  pv <= (d_sn != 4'd0) && ({28'd0, d_sn} <= NC) && ch_on[d_sn[2:0] - 3'd1]; end
            5'd17: begin c_shape <= sw[3:2];  c_filt <= sw[0];  c_drv <= (sw[7:4] != 4'd0);  gidx <= sw[7:4];  hch <= {1'b0, ix[2:0]}; end
            5'd18: nptr <= sw[6:0];
            5'd19: rp[hch] <= rp_q + 5'd1;
            5'd20: side <= u_imm[0];
            5'd21: begin c_shape <= sw[1:0];  c_drv <= (sw[7:4] != 4'd0);  gidx <= sw[7:4];  hch <= {3'b100, side}; end
            5'd22: begin bqk <= u_imm[0];  cptr <= {1'b0, u_imm[0], side}; end
            5'd23: cptr <= {2'b00, side};
            5'd24: fbdly <= (sw[DLEN-1:0] == {DLEN{1'b0}}) ? {{(DLEN-1){1'b0}}, 1'b1} : sw[DLEN-1:0];
            5'd25: dpos <= dpos + 1'b1;
            5'd26: begin ix <= mk_ix;  nptr <= {2'b00, mk_ix - 5'd1};  mk <= mk & ~mk_low; end     // the next part that is on
            5'd27: begin                                   // what an input does, and no more
                if (u_imm[1:0] == 2'd0) wh0 <= (sw[6:0] == 7'd0) ? 3'd4 : {1'b0, sw[8:7]};
                if (u_imm[1:0] == 2'd1) wh1 <= (sw[6:0] == 7'd0) ? 3'd4 : {1'b0, sw[8:7]};
                if (u_imm[1:0] == 2'd2) wh2 <= (sw[6:0] == 7'd0) ? 3'd4 : {1'b0, sw[8:7]};
            end
            5'd28: begin                                   // a kind's parts that are on
                if (u_imm[1:0] == 2'd0) mk <= {16'd0, sw};
                if (u_imm[1:0] == 2'd1) mk[31:16] <= sw;
                if (u_imm[1:0] == 2'd2) mk <= {24'd0, ch_on};
                if (u_imm[1:0] == 2'd3) begin ch_on <= sw[7:0] & ch_there;  amp_on <= sw[8]; end
            end
            5'd16: begin cptr <= d_nx[2:0] - 3'd1;  pv <= (d_nx != 4'd0) && ({28'd0, d_nx} <= NC);  c_amp <= sw[1];  c_on <= ch_on[d_nx[2:0] - 3'd1]; end
            default: ;
        endcase

        // the sample clock
        if (cnt == 16'd0) begin
            cnt <= rate - 16'd1;
            due <= 1'b1;
        end else cnt <= cnt - 16'd1;

        if (rst) begin
            clr <= 1'b1;  cx <= 11'd0;  cnt <= 16'd0;  due <= 1'b0;  ix <= 5'd0;  fl <= 8'd0;  mk <= 32'd0;  ch_on <= 8'd0;  amp_on <= 1'b0;
            a1_ae <= 1'b0;  a1_rwe <= 1'b0;  a1_we <= 1'b0;  a1_fwe <= 1'b0;  a1_m2 <= 4'd0;
            a2_rwe <= 1'b0;  a2_we <= 1'b0;  a2_fwe <= 1'b0;  a2_m2 <= 4'd0;
            a3_rwe <= 1'b0;  a3_we <= 1'b0;  a3_fwe <= 1'b0;  a3_m2 <= 4'd0;
            fp <= 2'd0;  dpos <= {DLEN{1'b0}};
            for (k = 0; k < 16; k = k + 1) rp[k] <= 5'd0;
            out_l <= 16'sd0;  out_r <= 16'sd0;
        end else if (clr) begin
            cx  <= cx + 11'd1;
            cnt <= 16'd0;
            due <= 1'b0;
            if (cx == 11'd2047) clr <= 1'b0;
        end
    end

    // ================================================================ the feedback delay
    generate if (DLMEM == 0) begin : dl_ram
        reg [17:0] dl [0:(2 << DLEN) - 1];     // {side, place}
        reg [17:0] q;
        integer j;
        initial for (j = 0; j < (2 << DLEN); j = j + 1) dl[j] = 18'd0;
        always @(posedge clk) begin
            if (a3_m2 == 4'd11 && a3_ok) dl[{side, dpos}] <= r[17:0];
            q <= dl[{side, dpos - fbdly}];
            mem_req <= 1'b0;  mem_we <= 1'b0;  mem_addr <= {AW{1'b0}};  mem_wdata <= 16'd0;  dv <= 2'b11;
        end
        assign dl_q = q;
    end else begin : dl_mem
        // In the machine's memory, the word of side s at place p is at dlbase + 2p + s.
        // The two of FBDLY samples back are asked for when the sample starts
        // (strobe 13); the two of this sample are written as the amp makes them.
        reg [3:0]      mq;                     // asked and not done: read left, right; write left, right
        reg [1:0]      mst, mcur;
        reg [15:0]     rd_l, rd_r, wr_l, wr_r;
        reg [DLEN-1:0] rpos, wpos;
        wire [1:0]     mnext = mq[0] ? 2'd0 : mq[1] ? 2'd1 : mq[2] ? 2'd2 : 2'd3;
        wire [DLEN:0]  mplace = {mnext[1] ? wpos : rpos, mnext[0]};
        always @(posedge clk) begin
            case (mst)
                2'd0: if (mq != 4'd0) begin
                    mcur      <= mnext;
                    mem_req   <= 1'b1;
                    mem_we    <= mnext[1];
                    mem_addr  <= dlbase + {{(AW-DLEN-1){1'b0}}, mplace};
                    mem_wdata <= mnext[0] ? wr_r : wr_l;
                    mst       <= 2'd1;
                end
                2'd1: if (mem_ack) begin
                    mem_req <= 1'b0;
                    if (mem_we) begin mq[mcur] <= 1'b0;  mst <= 2'd0; end
                    else mst <= 2'd2;
                end
                default: if (mem_rvalid) begin
                    if (mcur[0]) rd_r <= mem_rdata; else rd_l <= mem_rdata;
                    dv[mcur[0]] <= 1'b1;
                    mq[mcur]    <= 1'b0;
                    mst         <= 2'd0;
                end
            endcase
            if (u_m == 5'd13) begin
                mq[1:0] <= 2'b11;
                dv      <= 2'b00;
                rpos    <= dpos - fbdly;
            end
            if (a3_m2 == 4'd11 && a3_ok) begin
                if (side) begin mq[3] <= 1'b1;  wr_r <= r[15:0]; end
                else      begin mq[2] <= 1'b1;  wr_l <= r[15:0]; end
                wpos <= dpos;
            end
            if (rst) begin mq <= 4'd0;  mst <= 2'd0;  mem_req <= 1'b0;  mem_we <= 1'b0;  dv <= 2'b00; end
        end
        wire [15:0] back = side ? rd_r : rd_l;
        assign dl_q = {{2{back[15]}}, back};
    end endgenerate

    // What the bench looks at: 0 idle, 1 the reset's sweep, 2 at work
    reg  [2:0]   tail;
    always @(posedge clk) tail <= {tail[1:0], upc != 10'd0};
    wire [4:0]   es = clr ? 5'd1 : (upc != 10'd0 || tail != 3'd0) ? 5'd2 : 5'd0;

    wire unused = &{1'b0, es, u, sw_n[15:4], p_th[8:0], s_fu, f_q[25], f_r2[27], ax, rfb[39:35], cq[24:18], sv, mxy, tri_u[15], a3_k, 1'b0};
endmodule

// A ROM in block RAM: the word at a, a clock later
module fm_synth_rom #(
    parameter W    = 16,
    parameter AW   = 9,
    parameter FILE = ""
) (
    input  wire          clk,
    input  wire [AW-1:0] a,
    output reg  [W-1:0]  q
);
    (* rom_style = "block" *) reg [W-1:0] m [0:(1 << AW) - 1];
    initial $readmemh(FILE, m);
    always @(posedge clk) q <= m[a];
endmodule
