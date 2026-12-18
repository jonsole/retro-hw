// The link's pins: an FT232H or a Raspberry Pi in the Next's accelerator
// socket, whichever is there (docs/spec/link_port.md). It takes
// ft232h_if.v's place in a machine: the same byte stream each way behind
// it (serial_link.v's fe_ ports), the same pins in front, and one more
// pin, PI#, which a Pi holds low and an FT232H never drives.
//
// PI# steady for 2^DET clocks picks the front end: low the Pi's
// (pi_port.v), high the FT232H's (ft232h_if.v). After a reset neither is
// picked, and the pins rest as an idle FT232H's, until PI# has been steady
// that long. When the pick changes, chg is high for a clock: the machine
// empties its FIFOs with it, as a power-on would.
//
// The pins keep the FT232H's directions in both modes: RXF# and TXE# are
// inputs (the Pi's DIR and REQ), RD#, WR# and SIWU# outputs (its ACK, HAVE
// and ROOM), D7-D0 both ways.
//
//   PI    0: no Pi's front end is built, and nothing is picked: an FT232H
//         from reset, as ft232h_if.v alone, clock for clock (pi_n is not
//         used, ready is always high, chg never)
//   DET   log2 of the clocks PI# must be steady. 18 is 2.6 ms at 100 MHz
//   LEAD  pi_port.v's lead time, in clocks
module link_port #(
    parameter PI   = 1,
    parameter DET  = 18,
    parameter LEAD = 4
) (
    input  wire        clk,            // 100 MHz (ft232h_if.v counts its clocks)
    input  wire        rst,
    input  wire        en,             // 0: nothing read from or written to an FT232H

    output wire        rx_valid,       // 1 clock: a byte from the PC ...
    output wire [7:0]  rx_byte,        // ... this one
    input  wire        rx_room,        // room behind for a byte
    input  wire        tx_valid,       // a byte waits to go to the PC ...
    input  wire [7:0]  tx_byte,        // ... this one
    output wire        tx_pop,         // 1 clock: tx_byte has gone
    input  wire        tx_empty,       // no bytes wait behind (for the FT232H's SIWU#)

    output wire        pi,             // the Pi's front end is picked
    output wire        ready,          // a front end is picked
    output wire        chg,            // 1 clock: the pick changed: empty the FIFOs

    // The socket's pins, by their FT232H names (the Pi's in brackets)
    input  wire        ft_rxf_n,       // (DIR)
    input  wire        ft_txe_n,       // (REQ)
    input  wire [7:0]  ft_d_i,
    output wire [7:0]  ft_d_o,
    output wire        ft_d_oe,
    output wire        ft_rd_n,        // (ACK)
    output wire        ft_wr_n,        // (HAVE)
    output wire        ft_siwu_n,      // (ROOM)
    input  wire        pi_n            // PI#: low with a Pi in the socket (asynchronous; pull it up)
);
    // ---------------------------------------------------------------- which is there
    wire          pi_q, rdy;
    generate if (PI != 0) begin : det
        (* ASYNC_REG = "TRUE" *) reg [1:0] pin_s;
        reg           pi_r, rdy_r, chg_r;
        reg [DET-1:0] pt;
        wire          seen = pin_s[1];                      // a Pi's level, now
        wire [DET:0] step = {1'b0, pt} + 1'b1;
        always @(posedge clk) begin
            pin_s <= {pin_s[0], !pi_n};
            chg_r <= 1'b0;
            if (rst) begin
                pi_r <= 1'b0;  rdy_r <= 1'b0;  pt <= {DET{1'b0}};
            end else if (rdy_r && seen == pi_r) pt <= {DET{1'b0}};
            else if (!rdy_r && seen != pi_r) begin
                pi_r <= seen;  pt <= {DET{1'b0}};           // (before the first pick: the level being timed)
            end else if (step[DET]) begin
                chg_r <= rdy_r;                             // (the first pick empties nothing: reset did)
                pi_r  <= seen;  rdy_r <= 1'b1;  pt <= {DET{1'b0}};
            end else pt <= step[DET-1:0];
        end
        assign pi_q = pi_r;  assign rdy = rdy_r;  assign chg = chg_r;
    end else begin : nodet
        assign pi_q = 1'b0;  assign rdy = 1'b1;  assign chg = 1'b0;
    end endgenerate
    assign pi    = rdy && pi_q;
    assign ready = rdy;

    // ---------------------------------------------------------------- the FT232H's front end
    wire        f_rx_valid, f_tx_pop, f_d_oe, f_rd_n, f_wr_n, f_siwu_n;
    wire [7:0]  f_rx_byte, f_d_o;
    wire        f_on = rdy && !pi_q;
    ft232h_if ft (
        .clk(clk), .rst(rst || !f_on || chg), .en(en),
        .rx_valid(f_rx_valid), .rx_byte(f_rx_byte), .rx_room(rx_room),
        .tx_valid(tx_valid), .tx_byte(tx_byte), .tx_pop(f_tx_pop), .tx_empty(tx_empty),
        .ft_rxf_n(ft_rxf_n), .ft_txe_n(ft_txe_n), .ft_d_i(ft_d_i), .ft_d_o(f_d_o), .ft_d_oe(f_d_oe),
        .ft_rd_n(f_rd_n), .ft_wr_n(f_wr_n), .ft_siwu_n(f_siwu_n));

    // ---------------------------------------------------------------- the Pi's
    wire        p_rx_valid, p_tx_pop, p_d_oe, p_ack, p_have, p_room;
    wire [7:0]  p_rx_byte, p_d_o;
    generate if (PI != 0) begin : pif
        pi_port #(.LEAD(LEAD)) pp (
            .clk(clk), .rst(rst || !pi || chg),
            .dir_a(ft_rxf_n), .req_a(ft_txe_n), .d_i(ft_d_i), .d_o(p_d_o), .d_oe(p_d_oe),
            .ack(p_ack), .have(p_have), .room(p_room),
            .rx_valid(p_rx_valid), .rx_byte(p_rx_byte), .rx_room(rx_room),
            .tx_valid(tx_valid), .tx_byte(tx_byte), .tx_pop(p_tx_pop));
    end else begin : nopi
        assign p_rx_valid = 1'b0;  assign p_tx_pop = 1'b0;  assign p_d_oe = 1'b0;
        assign p_ack = 1'b0;  assign p_have = 1'b0;  assign p_room = 1'b0;
        assign p_rx_byte = 8'd0;  assign p_d_o = 8'd0;
    end endgenerate

    // (a front end held in reset rests: the FT232H's with RD#, WR# and SIWU#
    // high and the bus let go, which is also how the pins rest before a pick)
    assign rx_valid  = pi ? p_rx_valid : f_rx_valid;
    assign rx_byte   = pi ? p_rx_byte  : f_rx_byte;
    assign tx_pop    = pi ? p_tx_pop   : f_tx_pop;
    assign ft_d_o    = pi ? p_d_o      : f_d_o;
    assign ft_d_oe   = pi ? p_d_oe     : f_d_oe;
    assign ft_rd_n   = pi ? p_ack      : f_rd_n;
    assign ft_wr_n   = pi ? p_have     : f_wr_n;
    assign ft_siwu_n = pi ? p_room     : f_siwu_n;
endmodule
