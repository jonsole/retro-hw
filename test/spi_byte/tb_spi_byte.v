// spi_byte.v against an SPI mode 0 device model and the spec's rules.
//
// Random bytes each way at random dividers (the fastest, the slowest, below
// the least). The device shifts MOSI in at each rising SCLK edge and puts
// its next bit on MISO a random time after each falling edge, within half
// a period. Checked: both bytes arrive whole; exactly 8 SCLK pulses a
// byte; each half period is "div" clocks (2 at the least); MOSI is steady
// from before a rising edge to the falling edge after; SCLK rests low;
// busy covers the byte and rx changes only as it ends; a go while busy, or
// without en, does nothing; en low drops a byte under way.
`timescale 1ns/1ps
module tb_spi_byte;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst = 1'b1, en = 1'b0, go = 1'b0;
    reg [7:0] div = 8'd2, tx = 8'd0;
    wire busy, sclk, mosi;
    wire [7:0] rx;
    reg  miso = 1'b1;

    spi_byte dut (.clk(clk), .rst(rst), .en(en), .div(div), .go(go), .tx(tx), .busy(busy), .rx(rx),
                  .sclk(sclk), .mosi(mosi), .miso(miso));

    integer errors = 0;
    task fail(input [8*40-1:0] what, input integer got, input integer want);
        begin
            errors = errors + 1;
            if (errors <= 12) $display("ERROR @%0t: %0s: got %0d (%h), want %0d (%h)", $time, what, got, got, want, want);
        end
    endtask

    // ---------------------------------------------------------------- the device
    reg [7:0] d_in, d_out;             // shifted in from MOSI; going out on MISO
    integer   d_bits = 0, pulses = 0;
    integer   dly;
    always @(posedge sclk) begin
        d_in   = {d_in[6:0], mosi};
        d_bits = d_bits + 1;
        pulses = pulses + 1;
    end
    always @(negedge sclk) begin
        // the next bit, some time after the falling edge, within half a period
        // (after a byte's last bit the bench sets the next byte's first bit itself)
        dly = ({$random} % (half_c * 10 - 12)) + 1;
        d_out = {d_out[6:0], 1'b1};
        if (d_bits != 8) miso <= #(dly) d_out[7];
    end

    // ---------------------------------------------------------------- the rules
    integer half_c = 2;                // the half period in force, in clocks
    reg     sclk_d = 1'b0, mosi_d = 1'b1, busy_d = 1'b0;
    reg [7:0] rx_d = 8'hFF;
    integer run = 0;                   // clocks SCLK has held its level
    reg     chk = 1'b1;                // 0 while a byte is being dropped by en: its clock is cut short
    integer bt = 0;                    // clocks the byte has run
    reg     first = 1'b0;              // its first rising edge is still to come
    always @(posedge clk) begin
        if (!rst) begin
            // SCLK high for half a period; low for half a period between a byte's pulses
            if (sclk_d && !sclk) begin
                if (chk && busy_d && run != half_c) fail("SCLK high time", run, half_c);
                run = 1;
            end else if (!sclk_d && sclk) begin
                // the first rising edge comes half a period after the byte starts
                if (chk && first && bt != half_c) fail("start to the first rising edge", bt, half_c);
                first = 1'b0;
                if (chk && pulses > 1 && run != half_c) fail("SCLK low time", run, half_c);
                run = 1;
            end else run = run + 1;
            if (sclk_d && sclk && mosi !== mosi_d) fail("MOSI moved while SCLK high", mosi, mosi_d);
            if (!sclk_d && sclk && mosi !== mosi_d) fail("MOSI moved with the rising edge", mosi, mosi_d);
            if (!busy && !busy_d && sclk) fail("SCLK high at rest", 1, 0);
            if (rx !== rx_d && !(busy_d && !busy)) fail("rx changed outside a byte's end", rx, rx_d);
        end
        if (busy && !busy_d) begin bt = 1;  first = 1'b1; end else bt = bt + 1;
        sclk_d <= sclk;  mosi_d <= mosi;  busy_d <= busy;  rx_d <= rx;
    end

    // ---------------------------------------------------------------- the run
    integer n, n_bytes = 0, n_fast = 0, n_slow = 0, n_ign = 0, n_drop = 0, k, t0, t1;
    reg [7:0] want_rx, sent;
    task byte_xfer(input [7:0] dv, input [7:0] out, input [7:0] back);
        begin
            @(negedge clk);
            div = dv;  half_c = (dv < 2) ? 2 : dv;
            tx = out;  d_out = back;  miso = back[7];  d_bits = 0;  pulses = 0;  chk = 1'b1;
            go = 1'b1;
            @(negedge clk);
            go = 1'b0;
            if (!busy) fail("not busy after go", busy, 1);
            // a go while busy does nothing, nor does a new tx
            if ({$random} % 3 == 0) begin
                repeat (half_c) @(negedge clk);
                tx = ~out;  go = 1'b1;  @(negedge clk);  go = 1'b0;  tx = out;
                n_ign = n_ign + 1;
            end
            t0 = $time;
            while (busy) @(negedge clk);
            t1 = $time;
            if (pulses != 8) fail("SCLK pulses in a byte", pulses, 8);
            if (d_in !== out) fail("byte at the device", d_in, out);
            if (rx !== back) fail("byte received", rx, back);
            if (sclk !== 1'b0) fail("SCLK after the byte", sclk, 0);
            n_bytes = n_bytes + 1;
            if (half_c == 2) n_fast = n_fast + 1;
            if (half_c >= 200) n_slow = n_slow + 1;
        end
    endtask

    initial begin
        repeat (4) @(negedge clk);
        rst = 1'b0;
        @(negedge clk);
        if (rx !== 8'hFF || busy !== 1'b0 || sclk !== 1'b0 || mosi !== 1'b1) fail("after reset", {rx, busy, sclk, mosi}, 0);
        // without en a go does nothing
        tx = 8'hA5;  go = 1'b1;  @(negedge clk);  go = 1'b0;
        repeat (20) @(negedge clk);
        if (busy || sclk) fail("clocked without en", busy, 0);
        en = 1'b1;
        byte_xfer(8'd2, 8'hA5, 8'h3C);
        byte_xfer(8'd2, 8'h00, 8'hFF);
        byte_xfer(8'd2, 8'hFF, 8'h00);
        byte_xfer(8'd125, 8'h81, 8'h7E);           // 400 kHz at 100 MHz
        byte_xfer(8'd255, 8'h5A, 8'hC3);
        byte_xfer(8'd0, 8'h96, 8'h69);             // below the least: as 2
        byte_xfer(8'd1, 8'h69, 8'h96);
        for (n = 0; n < `ifdef SHORT 300 `else 4000 `endif; n = n + 1)
            byte_xfer(({$random} % 4 == 0) ? 8'd2 : ({$random} % 8 == 0) ? 8'd200 + ({$random} % 56) : 8'd2 + ({$random} % 20),
                      $random, $random);
        // en low part way through a byte drops it: SCLK low, not busy, rx as it was
        for (n = 0; n < 40; n = n + 1) begin
            @(negedge clk);
            div = 8'd5;  half_c = 5;  tx = $random;  d_out = $random;  want_rx = rx;  chk = 1'b0;
            go = 1'b1;  @(negedge clk);  go = 1'b0;
            k = 1 + ({$random} % 70);
            repeat (k) @(negedge clk);
            en = 1'b0;  @(negedge clk);
            @(negedge clk);
            if (busy !== 1'b0 || sclk !== 1'b0) fail("en low did not stop the byte", {busy, sclk}, 0);
            repeat (30) @(negedge clk);
            if (rx !== want_rx) fail("rx changed by a dropped byte", rx, want_rx);
            if (busy || sclk) fail("clocking with en low", 1, 0);
            n_drop = n_drop + 1;
            en = 1'b1;
            byte_xfer(8'd3, $random, $random);     // and the next byte is whole
        end
        $display("%0d bytes each way (%0d at the fastest, %0d at 200 or more), %0d with a go while busy, %0d dropped by en", n_bytes, n_fast, n_slow, n_ign, n_drop);
        if (n_fast < 50 || n_slow < 20 || n_ign < 50) begin errors = errors + 1; $display("ERROR: a case never came up"); end
        if (errors == 0) $display("TEST PASSED");
        else             $display("TEST FAILED: %0d errors", errors);
        $finish;
    end
endmodule
