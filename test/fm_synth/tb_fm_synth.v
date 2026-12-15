// fm_synth.v against its model (model/fm3_model.py, the spec in Python).
//
// model/gen_vectors.py makes random settings, wavetables and gates, runs
// the model on them and writes both to a file: the writes to make before
// each output sample, and the sample the core must then give. The bench
// plays the file. Writes go in while the engine is idle, between one
// sample's end and the next one's start, as the model takes them; the
// first lot goes in during the reset. Compared: every output sample.
`timescale 1ns/1ps
module tb_fm_synth;
    parameter RATE = 6000;
    parameter DLMEM = 0;                  // 1: the delay in the bench's memory

    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst = 1'b1;

    reg  [15:0] gate = 16'd0;
    reg         set_we = 1'b0, wt_we = 1'b0;
    reg  [9:0]  set_a = 10'd0;
    reg  [15:0] set_d = 16'd0, wt_d = 16'd0;
    reg  [11:0] wt_a = 12'd0;
    wire [15:0] rb_q;
    wire signed [15:0] out_l, out_r;
    wire        out_v;

    wire        mem_req, mem_we;
    wire [11:0] mem_addr;
    wire [15:0] mem_wdata;
    reg         mem_ack = 1'b0, mem_rvalid = 1'b0;
    reg  [15:0] mem_rdata = 16'd0;

    fm_synth #(.DLEN(10), .DLMEM(DLMEM), .AW(12), .SINE_FILE("../../rtl/fm_synth_sine.hex"), .UCODE_FILE("../../rtl/fm_synth_ucode.hex"),
               .CONST_FILE("../../rtl/fm_synth_const.hex"), .GTAB_FILE("../../rtl/fm_synth_gtab.hex"),
               .TANH_FILE("../../rtl/fm_synth_tanh.hex")) dut (
        .clk(clk), .rst(rst), .rate(RATE[15:0]), .gate(gate),
        .set_we(set_we), .set_a(set_a), .set_d(set_d), .set_be(2'b11),
        .rb_re(1'b0), .rb_a(10'd0), .rb_q(rb_q),
        .wt_we(wt_we), .wt_a(wt_a), .wt_d(wt_d),
        .out_l(out_l), .out_r(out_r), .out_v(out_v),
        .mem_req(mem_req), .mem_we(mem_we), .mem_addr(mem_addr), .mem_wdata(mem_wdata),
        .mem_ack(mem_ack), .mem_rvalid(mem_rvalid), .mem_rdata(mem_rdata));

    // The machine's memory: an access is taken after a wait of 0 to 20 clocks,
    // and a read's word comes 1 to 4 clocks after that
    reg  [15:0] smem [0:4095];
    reg  [15:0] rd_word;
    integer     mwait = 0, rwait = -1, mi;
    initial for (mi = 0; mi < 4096; mi = mi + 1) smem[mi] = 16'd0;
    always @(posedge clk) begin
        mem_ack    <= 1'b0;
        mem_rvalid <= 1'b0;
        if (mem_req && !mem_ack) begin
            if (mwait == 0) begin
                mem_ack <= 1'b1;
                if (mem_we) smem[mem_addr] <= mem_wdata;
                else begin rd_word <= smem[mem_addr];  rwait <= {$random} % 4; end
                mwait <= {$random} % 21;
            end else mwait <= mwait - 1;
        end
        if (rwait == 0) begin mem_rvalid <= 1'b1;  mem_rdata <= rd_word; end
        if (rwait >= 0) rwait <= rwait - 1;
    end

    reg [1023:0] file;
    integer fd, got, op, a, d, n = 0, bad = 0, work = 0, longest = 0;
    always @(posedge clk) if (dut.es > 5'd1) work = work + 1;   // (not the reset's sweep)
    always @(posedge clk) if (work > 200000) begin
        $display("FAILED: sample %0d: the engine never finished (at step %0d)", n, dut.upc);
        $finish;
    end

    initial begin
        if (!$value$plusargs("vec=%s", file)) begin $display("no +vec="); $finish; end
        fd = $fopen(file, "r");
        if (fd == 0) begin $display("cannot open the vectors"); $finish; end
        repeat (4) @(posedge clk);
        op = 0;
        while (op != 4) begin
            got = $fscanf(fd, "%d %h %h\n", op, a, d);
            if (got != 3) begin $display("FAILED: a bad line in the vectors"); $finish; end
            case (op)
                0, 1: begin
                    if (!rst && dut.es != 5'd0) begin
                        $display("FAILED: sample %0d: a write while the engine is at work (too many for the gap)", n);
                        $finish;
                    end
                    @(negedge clk);
                    set_we = (op == 0);  set_a = a[9:0];   set_d = d[15:0];
                    wt_we  = (op == 1);  wt_a  = a[11:0];  wt_d  = d[15:0];
                    @(negedge clk);
                    set_we = 1'b0;  wt_we = 1'b0;
                end
                2: begin @(negedge clk); gate = a[15:0]; end
                3: begin
                    if (rst) begin @(negedge clk); rst = 1'b0; end
                    work = 0;
                    @(posedge clk);
                    while (!out_v) @(posedge clk);
                    if (work > longest) longest = work;
                    while (dut.es != 5'd0) @(posedge clk);        // (its last steps finish)
                    if ({out_l, out_r} !== {a[15:0], d[15:0]}) begin
                        bad = bad + 1;
                        if (bad <= 10) $display("sample %0d: got %h %h, the model %h %h", n, out_l, out_r, a[15:0], d[15:0]);
                    end
                    n = n + 1;
                end
                default: ;
            endcase
        end
        $display("%0d samples, %0d wrong; the engine's longest sample %0d clocks", n, bad, longest);
        if (bad == 0 && n > 0) $display("TEST PASSED");
        else $display("TEST FAILED");
        $finish;
    end
endmodule
