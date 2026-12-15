// hdmi_packets.v against hdmi_packets_ref.v, the core as the spec's
// revision 1 was locked and heard on two boards: the same inputs to both,
// and every output bit compared on every pixel clock. The core may be made
// smaller; what it sends may not change, and this is the proof of that.
//
// The inputs are meant to reach every corner, in the spec and out of it:
//   - pictures of several shapes, frame by frame: blanks of 100, 144 and
//     the least allowed, 92; then too short for an island (60, 30, 10);
//     vsync's edges at the line's start, where 576p has them, in the middle
//     of each packet, and at a random place each frame; either polarity;
//     for a while de and vsync with random glitches; and for a while vsync
//     glitching often with "on" changing often, so that islands are joined
//     and left again and again with no packet begun between;
//   - "on" changing at random times, so frames go out as HDMI and as DVI,
//     and islands are cut short and joined part-way where vsync allows it;
//   - samples at a steady rate (a few a line; the machines' real one, less
//     than one a line), at random gaps, in bursts that fill the FIFO with
//     pauses long enough to restart the CTS count, faster than the crossing
//     can take, and none; on a system clock unrelated to the pixel clock;
//   - resets at random times, some of them in the middle of a packet.
// The run ends with a count of what came up, and fails if a case did not.
`timescale 1ns/1ps
module tb_equiv;
    parameter FRAMES = 660;                // 3 rounds of 11 pictures, 20 frames each
    integer seed = 4;

    reg clk_pix = 1'b0, clk = 1'b0;
    always #18.5 clk_pix = ~clk_pix;       // 37 ns
    initial #3.3 forever #5.003 clk = ~clk;    // 10.006 ns: the two drift past each other
    reg rst = 1'b1, on = 1'b1;

    function integer rnd(input integer n);     // 0 to n - 1
        rnd = {$random(seed)} % n;
    endfunction

    // ---------------------------------------------------------------- the picture
    integer hact = 40, hblank = 100, vact = 6, vtot = 10, vs_x = 70;
    integer shape = 3;                     // (the first: the very first island is joined part-way)
    reg     vpol = 1'b0, vs_rand = 1'b0, chaos = 1'b0, storm = 1'b0;
    task picture(input integer s);
        begin
            hact = 40;  hblank = 100;  vact = 6;  vtot = 10;  vs_x = 0;
            vpol = 1'b0;  vs_rand = 1'b0;  chaos = 1'b0;  storm = 1'b0;
            case (s)
                0: ;                                                   // vsync's edges at the line's start
                1: begin hact = 30;  hblank = 92;  vs_x = hact + 12; end      // the least blank; edges as 576p's
                2: begin hact = 300;  hblank = 144;  vact = 4;  vtot = 7;  vs_x = hact + 12; end
                3: begin vs_x = hact + 30; end                         // in the first packet
                4: begin vs_x = hact + 60;  vpol = 1'b1; end           // in the second
                5: begin vs_rand = 1'b1; end                           // anywhere, a new place each frame
                6: begin hblank = 60;  vs_x = hact + 12; end           // the picture comes back in an island
                7: begin hblank = 30;  vs_rand = 1'b1; end
                8: begin hblank = 10; end
                9: begin chaos = 1'b1;  vs_rand = 1'b1; end
                default: storm = 1'b1;                                 // a good picture; vsync and "on" restless
            endcase
        end
    endtask

    integer hc = 0, vc = 0, frames = 0;
    reg [23:0] rgb = 24'd0;
    reg        hsync = 1'b1, vsync = 1'b1, de = 1'b0;
    reg        vs_n;
    always @(posedge clk_pix) begin
        if (hc == hact + hblank - 1) begin
            hc <= 0;
            if (vc == vtot - 1) begin
                vc <= 0;  frames <= frames + 1;
                if (frames % 20 == 19) begin shape = (shape + 1) % 11;  picture(shape); end
                if (vs_rand) vs_x = rnd(hact + hblank);
            end else vc <= vc + 1;
        end else hc <= hc + 1;
        vs_n  = (vc == vact + 1 && hc >= vs_x) || (vc == vact + 2 && hc < vs_x);
        de    <= ((hc < hact) && (vc < vact)) ^ (chaos && rnd(400) == 0);
        hsync <= !(hc >= hact + 10 && hc < hact + 40);
        vsync <= vs_n ^ vpol ^ ((chaos && rnd(3000) == 0) || (storm && rnd(40) == 0));
        rgb   <= $random(seed);
        // "on": a level that changes when it likes, more often 1 than 0
        if (rnd(storm ? 40 : 4000) == 0) on <= (rnd(storm ? 2 : 4) != 0);
    end

    // ---------------------------------------------------------------- the sound
    reg [15:0] aud_l = 16'd0, aud_r = 16'd0;
    reg        aud_v = 1'b0;
    integer    amode = 1, await = 100, aleft = 0, burst = 0;
    always @(posedge clk) begin
        aud_v <= 1'b0;
        if (aleft == 0) begin
            amode = rnd(7);  aleft = 20000 + rnd(150000);  burst = 0;
        end else aleft = aleft - 1;
        if (await != 0) await = await - 1;
        else begin
            if (amode != 0) begin
                aud_l <= $random(seed);  aud_r <= $random(seed);  aud_v <= 1'b1;
            end
            case (amode)
                1: await = 150;                                // three or so a line
                2: await = 2082;                               // the machines' 48 kHz
                3: await = 60 + rnd(250);
                4: begin                                       // bursts, and pauses of up to 12,000 pixel clocks
                    if (burst == 0) begin burst = 1 + rnd(40);  await = 2000 + rnd(42000); end
                    else begin burst = burst - 1;  await = 60 + rnd(8); end
                end
                5: await = 3 + rnd(40);                        // (faster than the spec allows)
                6: await = 300 + rnd(400);                     // one a line or so
                default: await = 100;
            endcase
        end
    end

    // ---------------------------------------------------------------- resets
    integer rleft = 0, n_rst = 0, n_rst_pkt = 0;
    always @(posedge clk_pix) begin
        if (rleft != 0) begin
            rleft = rleft - 1;
            if (rleft == 0) rst <= 1'b0;
        end else if (rnd(30000) == 0) begin
            rst <= 1'b1;  rleft = 1 + rnd(4);  n_rst = n_rst + 1;
            if (r.x_pkt) n_rst_pkt = n_rst_pkt + 1;
        end
    end
    initial begin repeat (6) @(posedge clk_pix);  rst <= 1'b0; end

    // ---------------------------------------------------------------- the two cores
    localparam W = 24 + 1 + 6 + 6 + 1 + 12;
    wire [W-1:0] o_d, o_r;
    hdmi_packets #(.VIC(17)) d (
        .clk_pix(clk_pix), .rst(rst), .rgb(rgb), .hsync(hsync), .vsync(vsync), .de(de), .on(on),
        .clk(clk), .aud_l(aud_l), .aud_r(aud_r), .aud_v(aud_v),
        .o_rgb(o_d[49:26]), .o_de(o_d[25]), .o_c0(o_d[24:23]), .o_c1(o_d[22:21]), .o_c2(o_d[20:19]),
        .o_m0(o_d[18:17]), .o_m1(o_d[16:15]), .o_m2(o_d[14:13]), .o_g2(o_d[12]),
        .o_a0(o_d[11:8]), .o_a1(o_d[7:4]), .o_a2(o_d[3:0]));
    hdmi_packets_ref #(.VIC(17)) r (
        .clk_pix(clk_pix), .rst(rst), .rgb(rgb), .hsync(hsync), .vsync(vsync), .de(de), .on(on),
        .clk(clk), .aud_l(aud_l), .aud_r(aud_r), .aud_v(aud_v),
        .o_rgb(o_r[49:26]), .o_de(o_r[25]), .o_c0(o_r[24:23]), .o_c1(o_r[22:21]), .o_c2(o_r[20:19]),
        .o_m0(o_r[18:17]), .o_m1(o_r[16:15]), .o_m2(o_r[14:13]), .o_g2(o_r[12]),
        .o_a0(o_r[11:8]), .o_a1(o_r[7:4]), .o_a2(o_r[3:0]));

    // An FPGA's registers wake at 0 where the source gives no value. The
    // reference's packet registers have no reset, so give them that here: an
    // island can be joined part-way before any packet has been loaded
    integer i;
    initial begin
        r.hdr = 24'd0;  r.he = 8'd0;  d.he = 8'd0;
        for (i = 0; i < 4; i = i + 1) begin r.sp[i] = 56'd0;  r.se[i] = 8'd0;  d.se[i] = 8'd0; end
    end

    // ---------------------------------------------------------------- compare, and count what came up
    integer cyc = 0, n_cmp = 0, errors = 0;
    integer n_isl = 0, n_aud = 0, n_null1 = 0, n_four = 0, n_blk = 0, n_cut = 0, n_join = 0, n_drop = 0,
            n_w0 = 0, n_w14 = 0, n_w5 = 0, n_dvi = 0, n_b92 = 0, n_tercs = 0;
    integer n_kind [0:3];
    initial begin n_kind[0] = 0;  n_kind[1] = 0;  n_kind[2] = 0;  n_kind[3] = 0; end
    reg        pkt_d = 1'b0;
    reg [11:0] x_d = 12'd0;
    always @(posedge clk_pix) begin
        cyc = cyc + 1;
        if (cyc > 16) begin                                // (the picture's delay line has filled)
            n_cmp = n_cmp + 1;
            if (o_d !== o_r || (^o_d) === 1'bx) begin
                errors = errors + 1;
                if (errors <= 10)
                    $display("DIFFERENT @%0d (frame %0d, line %0d, pixel %0d; x %0d): got %h, the reference %h, differing in %h",
                             cyc, frames, vc, hc, x_d, o_d, o_r, o_d ^ o_r);
            end
        end
        // what the reference is doing
        if (o_r[16:15] == 2'd2) n_tercs = n_tercs + 1;
        if (r.isl && r.x == 12'd13) begin
            n_isl = n_isl + 1;
            if (r.s_p != 4'd0) n_aud = n_aud + 1; else n_null1 = n_null1 + 1;
            if (r.s_p == 4'hF) n_four = n_four + 1;
            if (hblank == 92) n_b92 = n_b92 + 1;
        end
        if (r.x_pkt && r.pk_x == 12'd31) n_kind[r.b_kind] = n_kind[r.b_kind] + 1;
        if (r.isl && r.x == 12'd0) begin
            if (r.fcnt == 4'd0) n_w0 = n_w0 + 1; else if (r.fcnt <= 4'd4) n_w14 = n_w14 + 1; else n_w5 = n_w5 + 1;
        end
        if (!rst && r.fall && r.learnt && !r.on_f) n_dvi = n_dvi + 1;
        if (!rst && r.stb && r.fcnt[3]) n_drop = n_drop + 1;
        if (!rst && r.isl && r.x >= 12'd1 && r.x <= 12'd4 && r.a_aud && r.fcnt != 4'd0 && r.blk == 8'd191) n_blk = n_blk + 1;
        if (pkt_d && !r.x_pkt && x_d != 12'd77) n_cut = n_cut + 1;        // a packet cut short
        if (!pkt_d && r.x_pkt && r.x != 12'd14) n_join = n_join + 1;      // an island joined part-way
        pkt_d = r.x_pkt;  x_d = r.x;
    end

    initial begin
        if ($value$plusargs("seed=%d", seed)) $display("seed %0d", seed);
        wait (frames == FRAMES);
        @(posedge clk_pix);
        $display("%0d frames, %0d clocks compared (%0d with TERC4 words): %0d differences", frames, n_cmp, n_tercs, errors);
        $display("%0d islands (%0d on a blank of 92), %0d lines as DVI; first packets: %0d with samples (%0d with four), %0d null; second: %0d null, %0d ACR, %0d AVI, %0d audio InfoFrames",
                 n_isl, n_b92, n_dvi, n_aud, n_four, n_null1, n_kind[0], n_kind[1], n_kind[2], n_kind[3]);
        $display("blanks begun with 0 samples waiting %0d, 1 to 4 %0d, more %0d; %0d samples dropped; %0d blocks of 192; %0d resets (%0d in a packet); %0d packets cut short, %0d islands joined part-way",
                 n_w0, n_w14, n_w5, n_drop, n_blk, n_rst, n_rst_pkt, n_cut, n_join);
        if (n_isl < 3000 || n_b92 < 300 || n_dvi < 300 || n_aud < 2000 || n_four < 200 || n_null1 < 500 ||
            n_kind[0] < 500 || n_kind[1] < 100 || n_kind[2] < 100 || n_kind[3] < 100 ||
            n_w0 < 500 || n_w14 < 1000 || n_w5 < 100 || n_drop < 100 || n_blk < 10 ||
            n_rst < 10 || n_rst_pkt < 3 || n_cut < 20 || n_join < 5) begin
            errors = errors + 1;
            $display("ERROR: a case never came up");
        end
        if (errors == 0) $display("TEST PASSED");
        else             $display("TEST FAILED: %0d errors", errors);
        $finish;
    end
endmodule
