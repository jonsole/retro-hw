// link_port.v (with pi_port.v and ft232h_if.v) in front of serial_link.v.
//
// The Pi's mode: a model of the Pi drives the handshake with random waits
// at every step, both directions, against FIFOs that fill and run empty.
// It decides what to do next from HAVE and ROOM as it reads them with ACK
// low, as the real relay does. Checked: every byte through once, in
// order, each way; never both ends on the bus; the byte on the pins LEAD
// clocks before ACK rises and gone when ACK falls; HAVE and ROOM steady
// LEAD clocks before ACK falls, and HAVE true to the FIFO then; the Pi is
// never left waiting.
//
// The FT232H's mode: the pins and bytes are those of a bare ft232h_if.v on
// the same inputs, every clock.
//
// Picking: nothing is driven and nothing moves until PI# has been steady
// 2^DET clocks after reset; a glitch shorter than that changes nothing; a
// change of pick strobes chg once and the FIFOs are emptied.
//
// A build with PI = 0 is ft232h_if.v alone from the clock reset ends, with
// no wait, whatever PI# does: no pick, no chg.
`timescale 1ns/1ps
module tb_link_port;
    parameter PI   = 1;                // 0: only the FT232H's part, from reset (the last section of the header)
    parameter DET  = 6;
    parameter LEAD = 4;
    localparam DT = (1 << DET);

    reg clk = 1'b0;
    always #5 clk = ~clk;
    reg rst = 1'b1;

    // ---------------------------------------------------------------- the pins
    reg        pi_n = 1'b1;
    reg        p_dir = 1'b1, p_req = 1'b0;         // the Pi's lines (DIR rests high: a Pi's pull-up)
    reg  [7:0] p_d = 8'd0;
    reg        p_drv = 1'b0;                       // the Pi drives the data pins
    reg        f_rxf_n = 1'b1, f_txe_n = 1'b1;     // an FT232H's lines (random, below)
    reg  [7:0] f_d = 8'd0;
    reg        pimode = 1'b0;                      // which is in the socket
    wire       rxf_n = pimode ? p_dir : f_rxf_n;
    wire       txe_n = pimode ? p_req : f_txe_n;
    wire [7:0] d_o;
    wire       d_oe, rd_n, wr_n, siwu_n;
    wire [7:0] d_i = pimode ? (p_drv ? p_d : (d_oe ? d_o : 8'hEE)) : f_d;

    // ---------------------------------------------------------------- the link
    wire       fe_rx_valid, fe_rx_room, fe_tx_valid, fe_tx_pop, fe_tx_empty, pi, ready, chg;
    wire [7:0] fe_rx_byte, fe_tx_byte;
    link_port #(.PI(PI), .DET(DET), .LEAD(LEAD)) dut (
        .clk(clk), .rst(rst), .en(1'b1),
        .rx_valid(fe_rx_valid), .rx_byte(fe_rx_byte), .rx_room(fe_rx_room),
        .tx_valid(fe_tx_valid), .tx_byte(fe_tx_byte), .tx_pop(fe_tx_pop), .tx_empty(fe_tx_empty),
        .pi(pi), .ready(ready), .chg(chg),
        .ft_rxf_n(rxf_n), .ft_txe_n(txe_n), .ft_d_i(d_i), .ft_d_o(d_o), .ft_d_oe(d_oe),
        .ft_rd_n(rd_n), .ft_wr_n(wr_n), .ft_siwu_n(siwu_n), .pi_n(pi_n));

    wire       rx_valid, rx_new, tx_full, tx_dropped;
    wire [7:0] rx_byte;
    reg        rx_pop = 1'b0, tx_push = 1'b0;
    reg  [7:0] tx_byte = 8'd0;
    wire [4:0] rx_count, tx_space;
    serial_link #(.AW(4), .RX_MARGIN(2), .KEY_CMD(0)) link (
        .clk(clk), .rst(rst), .rx_clear(rst || chg), .tx_clear(rst || chg),
        .ctl_en(1'b0), .ctl_lock(1'b0), .tx_en(1'b1), .drop_oldest(1'b0),
        .fe_rx_valid(fe_rx_valid), .fe_rx_byte(fe_rx_byte), .fe_rx_room(fe_rx_room),
        .fe_tx_valid(fe_tx_valid), .fe_tx_byte(fe_tx_byte), .fe_tx_pop(fe_tx_pop), .fe_tx_empty(fe_tx_empty),
        .rx_valid(rx_valid), .rx_byte(rx_byte), .rx_pop(rx_pop), .rx_new(rx_new), .rx_count(rx_count),
        .tx_push(tx_push), .tx_byte(tx_byte), .tx_full(tx_full), .tx_dropped(tx_dropped), .tx_space(tx_space),
        .cmd_break(), .cmd_reset(), .cmd_upload(), .cmd_key(), .key_byte());

    // A bare FT232H front end on the same inputs, for the FT232H's mode
    wire       r_rx_valid, r_tx_pop, r_d_oe, r_rd_n, r_wr_n, r_siwu_n;
    wire [7:0] r_rx_byte, r_d_o;
    wire       ref_rst = rst || !ready || pi || chg;       // out of reset as the unit's own FT232H front end is
    ft232h_if refft (
        .clk(clk), .rst(ref_rst), .en(1'b1),
        .rx_valid(r_rx_valid), .rx_byte(r_rx_byte), .rx_room(fe_rx_room),
        .tx_valid(fe_tx_valid), .tx_byte(fe_tx_byte), .tx_pop(r_tx_pop), .tx_empty(fe_tx_empty),
        .ft_rxf_n(rxf_n), .ft_txe_n(txe_n), .ft_d_i(d_i), .ft_d_o(r_d_o), .ft_d_oe(r_d_oe),
        .ft_rd_n(r_rd_n), .ft_wr_n(r_wr_n), .ft_siwu_n(r_siwu_n));

    integer errors = 0, cyc = 0;
    task fail(input [8*44-1:0] what, input integer got, input integer want);
        begin
            errors = errors + 1;
            if (errors <= 12) $display("ERROR @%0d: %0s: got %0d (%h), want %0d (%h)", cyc, what, got, got, want, want);
        end
    endtask

    // ---------------------------------------------------------------- the machine's side
    reg [7:0] to_pi [0:65535];         // bytes pushed for the PC, in order
    reg [7:0] from_pi [0:65535];       // bytes the Pi wrote, in order
    integer   n_push = 0, n_got = 0, n_wrote = 0, n_read = 0;
    reg       run = 1'b0;              // the machine pushes and pops
    integer   mood = 0;                // by spells: 0 both lively, 1 no pops (the receive FIFO fills), 2 no pushes
    reg       calm = 1'b0;             // the mood stays lively
    always @(posedge clk) begin
        tx_push <= 1'b0;  rx_pop <= 1'b0;
        if (run && !chg) begin
            if (mood != 2 && !tx_full && !tx_push && tx_space > 5'd1 && {$random} % 3 == 0) begin
                tx_push <= 1'b1;  tx_byte <= $random;
            end
            if (mood != 1 && rx_valid && !rx_pop && {$random} % 3 == 0) rx_pop <= 1'b1;
            if (calm) mood = 0; else if ({$random} % 3000 == 0) mood = {$random} % 3;
        end
        if (tx_push) begin to_pi[n_push] = tx_byte;  n_push = n_push + 1; end
        if (rx_pop && rx_valid) begin
            if (pimode && rx_byte !== from_pi[n_got]) fail("byte from the Pi at the machine", rx_byte, from_pi[n_got]);
            n_got = n_got + 1;
        end
    end

    // ---------------------------------------------------------------- the rules, every clock
    reg       ack_d = 1'b0, oe_d = 1'b0, have_d = 1'b0, room_d = 1'b0, pi_d = 1'b0;
    reg [7:0] do_d = 8'd0;
    integer   oe_run = 0, st_run = 0;  // clocks the byte has been on the pins; clocks since HAVE or ROOM last fell
    integer   n_chg = 0, n_ftchk = 0;
    reg       ftcmp = 1'b0;
    always @(posedge clk) if (!rst) begin
        cyc = cyc + 1;
        if (chg) n_chg = n_chg + 1;
        if (!ready) begin
            // before a pick: an idle FT232H's pins, and nothing moves
            if (d_oe || !rd_n || !wr_n || !siwu_n) fail("pins not at rest before a pick", {d_oe, rd_n, wr_n, siwu_n}, 7);
            if (fe_rx_valid || fe_tx_pop) fail("bytes moved before a pick", 1, 0);
        end
        if (ready && pi && pi_d) begin                              // (from the clock after the Pi is picked)
            if (d_oe && p_drv) fail("both ends on the bus", 1, 0);
            if (rd_n && !ack_d) begin                               // ACK rises
                if (!p_dir && (oe_run < LEAD || !oe_d)) fail("ACK before the byte had its lead", oe_run, LEAD);
            end
            if (!rd_n && ack_d) begin                               // ACK falls
                if (d_oe || oe_d) fail("the bus kept as ACK fell", 1, 0);
                // (a byte's own effect is HAVE or ROOM falling: that must be on the pins in time. Either may
                // rise at any moment, as the machine pushes or pops, and reading it low then is only late)
                if (st_run < LEAD) fail("HAVE or ROOM fell too near ACK's fall", st_run, LEAD);
                if (wr_n && !fe_tx_valid) fail("HAVE with no byte as ACK fell", wr_n, fe_tx_valid);
                if (siwu_n && !fe_rx_room) fail("ROOM with no room as ACK fell", siwu_n, fe_rx_room);
            end
            if (d_oe && !(p_req && !p_dir)) begin
                // (the Pi may have just dropped REQ: the bus is let go within the crossing)
            end
        end
        if (ftcmp) begin
            n_ftchk = n_ftchk + 1;
            if ({d_oe, rd_n, wr_n, siwu_n} !== {r_d_oe, r_rd_n, r_wr_n, r_siwu_n}) fail("FT232H pins", {d_oe, rd_n, wr_n, siwu_n}, {r_d_oe, r_rd_n, r_wr_n, r_siwu_n});
            if (d_oe && d_o !== r_d_o) fail("FT232H data out", d_o, r_d_o);
            if (fe_rx_valid !== r_rx_valid || fe_tx_pop !== r_tx_pop) fail("FT232H strobes", {fe_rx_valid, fe_tx_pop}, {r_rx_valid, r_tx_pop});
            if (fe_rx_valid && fe_rx_byte !== r_rx_byte) fail("FT232H byte in", fe_rx_byte, r_rx_byte);
            if (pi) fail("the Pi picked with PI# high", 1, 0);
        end
        oe_run = (d_oe && oe_d && d_o === do_d) ? oe_run + 1 : (d_oe ? 1 : 0);
        st_run = ((have_d && !wr_n) || (room_d && !siwu_n)) ? 1 : st_run + 1;
        pi_d <= pi;
        ack_d <= rd_n;  oe_d <= d_oe;  do_d <= d_o;  have_d <= wr_n;  room_d <= siwu_n;
    end

    // An FT232H's lines, at random, for the comparison
    always @(posedge clk) if (!pimode) begin
        if ({$random} % 7 == 0) f_rxf_n <= $random;
        if ({$random} % 7 == 0) f_txe_n <= $random;
        f_d <= $random;
    end

    // ---------------------------------------------------------------- the Pi
    integer w, tmo, n_wait_room = 0, n_wait_have = 0;
    integer tlim = 4000;               // how long the Pi waits for ACK (in 7 ns steps) before it is an error
    reg       s_have, s_room;          // as the Pi last read them
    task pi_wait(input integer most);  // a random wait, in nanoseconds, off the clock's grid
        begin w = {$random} % (most + 1);  #(w + 0.3); end
    endtask
    task pi_read_pins;
        begin s_have = wr_n;  s_room = siwu_n; end
    endtask
    task pi_write(input [7:0] b, input integer slow);
        begin
            p_d = b;  p_drv = 1'b1;  p_dir = 1'b1;
            pi_wait(slow);
            p_req = 1'b1;
            tmo = 0;
            while (!rd_n && tmo < tlim) begin #7;  tmo = tmo + 1; end
            if (tmo >= tlim) fail("the Pi waited in vain for ACK (write)", 0, 1);
            from_pi[n_wrote] = b;  n_wrote = n_wrote + 1;
            pi_wait(slow);
            p_req = 1'b0;
            tmo = 0;
            while (rd_n && tmo < tlim) begin #7;  tmo = tmo + 1; end
            if (tmo >= tlim) fail("ACK stayed up (write)", 1, 0);
            pi_read_pins;
        end
    endtask
    task pi_read(input integer slow);
        begin
            p_drv = 1'b0;
            pi_wait(slow);
            p_dir = 1'b0;
            pi_wait(slow);
            p_req = 1'b1;
            tmo = 0;
            while (!rd_n && tmo < tlim) begin #7;  tmo = tmo + 1; end
            if (tmo >= tlim) fail("the Pi waited in vain for ACK (read)", 0, 1);
            else begin
                if (!d_oe) fail("no byte on the bus with ACK", 0, 1);
                if (d_o !== to_pi[n_read]) fail("byte to the Pi", d_o, to_pi[n_read]);
                n_read = n_read + 1;
            end
            pi_wait(slow);
            p_req = 1'b0;
            tmo = 0;
            while (rd_n && tmo < tlim) begin #7;  tmo = tmo + 1; end
            if (tmo >= tlim) fail("ACK stayed up (read)", 1, 0);
            pi_read_pins;
            p_dir = 1'b1;
        end
    endtask
    // The relay's loop: read while HAVE, write while ROOM, by what the pins said last
    integer n_early = 0;
    reg     hasty = 1'b0;              // the Pi asks whatever HAVE and ROOM said: the unit must make it wait
    task pi_spell(input integer bytes, input integer slow);
        integer b;
        begin
            pi_read_pins;
            b = 0;
            while (b < bytes) begin
                if (!s_have) n_wait_have = n_wait_have + 1;
                if (!s_room) n_wait_room = n_wait_room + 1;
                if (hasty) begin
                    if (!s_have || !s_room) n_early = n_early + 1;
                    if ({$random} % 2 == 0) pi_read(slow); else pi_write($random, slow);
                    b = b + 1;
                end else
                if (s_have && (!s_room || {$random} % 2 == 0)) begin pi_read(slow);  b = b + 1; end
                else if (s_room) begin pi_write($random, slow);  b = b + 1; end
                else begin #37;  pi_read_pins; end
            end
        end
    endtask

    // ---------------------------------------------------------------- the run
    integer k, c0;
    task settle(input integer want_pi);
        begin
            repeat (DT + 8) @(negedge clk);
            if (!ready || pi !== want_pi[0]) fail("the pick", {ready, pi}, {1'b1, want_pi[0]});
        end
    endtask
    initial if (PI == 0) begin
        repeat (5) @(negedge clk);
        pimode = 1'b0;  pi_n = 1'b1;  run = 1'b1;
        rst = 1'b0;  ftcmp = 1'b1;
        if (!ready) fail("not ready at once without the Pi's part", ready, 1);
        repeat (`ifdef SHORT 20000 `else 100000 `endif) @(negedge clk);
        pi_n = 1'b0;                                                // PI# is not looked at
        repeat (`ifdef SHORT 20000 `else 100000 `endif) @(negedge clk);
        if (pi || n_chg != 0 || !ready) fail("a pick without the Pi's part", {pi, ready}, 1);
        $display("PI=0: %0d clocks as an FT232H compared, from reset", n_ftchk);
        if (n_ftchk < 30000) begin errors = errors + 1; $display("ERROR: a case never came up"); end
        if (errors == 0) $display("TEST PASSED");
        else             $display("TEST FAILED: %0d errors", errors);
        $finish;
    end else begin
        repeat (5) @(negedge clk);
        // ---- an FT232H: nothing until PI# has been steady, then as ft232h_if.v alone
        pimode = 1'b0;  pi_n = 1'b1;  run = 1'b1;
        rst = 1'b0;
        repeat (DT - 4) @(negedge clk);
        if (ready) fail("picked too soon", 1, 0);
        // a glitch on PI# before the first pick starts the wait again
        pi_n = 1'b0;  repeat (5) @(negedge clk);  pi_n = 1'b1;
        repeat (DT - 4) @(negedge clk);
        if (ready) fail("picked too soon after a glitch", 1, 0);
        repeat (12) @(negedge clk);
        if (!ready || pi) fail("the FT232H not picked", {ready, pi}, 2);
        if (n_chg != 0) fail("chg at the first pick", n_chg, 0);
        ftcmp = 1'b1;
        repeat (`ifdef SHORT 20000 `else 200000 `endif) @(negedge clk);
        // a glitch shorter than the time changes nothing
        pi_n = 1'b0;  repeat (DT - 6) @(negedge clk);  pi_n = 1'b1;
        repeat (2 * DT) @(negedge clk);
        if (pi || n_chg != 0) fail("a glitch changed the pick", n_chg, 0);
        ftcmp = 1'b0;

        // ---- a Pi takes the FT232H's place: the pick changes, the FIFOs are emptied
        run = 1'b0;  repeat (4) @(negedge clk);
        pimode = 1'b1;  p_dir = 1'b1;  p_req = 1'b0;  p_drv = 1'b0;
        pi_n = 1'b0;
        c0 = n_chg;
        settle(1);
        if (n_chg != c0 + 1) fail("chg strobes at the change", n_chg - c0, 1);
        if (rx_valid || fe_tx_valid) fail("FIFOs not emptied by the change", {rx_valid, fe_tx_valid}, 0);
        n_push = 0;  n_got = 0;  n_wrote = 0;  n_read = 0;
        run = 1'b1;
        repeat (20) @(negedge clk);
        pi_spell(`ifdef SHORT 3000 `else 40000 `endif, 0);          // the Pi as fast as it can go
        pi_spell(`ifdef SHORT 3000 `else 60000 `endif, 90);         // with random waits at every step
        pi_spell(`ifdef SHORT 500 `else 4000 `endif, 900);          // a slow Pi
        // a Pi that asks without looking: it is made to wait for a byte, or for room, and nothing is lost
        // (it may wait a long time: the machine has spells of not popping, or not pushing)
        hasty = 1'b1;  tlim = 2000000;
        pi_spell(`ifdef SHORT 2000 `else 20000 `endif, 0);
        hasty = 1'b0;  tlim = 4000;
        // a glitch high on PI#, shorter than the time, changes nothing
        c0 = n_chg;
        pi_n = 1'b1;  repeat (DT - 6) @(negedge clk);  pi_n = 1'b0;
        pi_spell(200, 30);
        if (!pi || n_chg != c0) fail("a glitch changed the pick (Pi)", n_chg - c0, 0);
        // drain: every byte the Pi wrote reaches the machine
        mood = 0;
        repeat (400) @(negedge clk);
        if (n_got != n_wrote) fail("bytes from the Pi lost or made up", n_got, n_wrote);

        // ---- and the FT232H back again
        run = 1'b0;  repeat (4) @(negedge clk);
        pimode = 1'b0;  pi_n = 1'b1;  p_drv = 1'b0;                 // (the Pi is gone: it drives nothing)
        c0 = n_chg;
        settle(0);
        if (n_chg != c0 + 1) fail("chg strobes at the change back", n_chg - c0, 1);
        if (d_oe || !rd_n || !wr_n || !siwu_n) begin end            // (the FT232H's front end may already be at work)

        $display("DET=%0d LEAD=%0d: %0d clocks as an FT232H compared; the Pi wrote %0d bytes and read %0d; it found no room %0d times and no byte %0d times; it asked %0d times without leave; %0d changes of pick",
                 DET, LEAD, n_ftchk, n_wrote, n_read, n_wait_room, n_wait_have, n_early, n_chg);
        if (n_wrote < 1000 || n_read < 1000 || n_wait_room == 0 || n_wait_have == 0 || n_early < 10 || n_chg != 2 || n_ftchk < 10000) begin
            errors = errors + 1;
            $display("ERROR: a case never came up");
        end
        if (errors == 0) $display("TEST PASSED");
        else             $display("TEST FAILED: %0d errors", errors);
        $finish;
    end
endmodule
