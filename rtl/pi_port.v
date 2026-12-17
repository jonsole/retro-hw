// A Raspberry Pi as the link's front end (docs/spec/link_port.md): a Pi
// in the Next's accelerator socket in the FT232H's place, on the same pins
// and in front of the same FIFOs as ft232h_if.v. From retro-spectrum's
// pi_port.v (its spec pi-link.md): the same handshake, with the lead
// times in clocks as a parameter, since this clock is not its 28 MHz.
//
// Eight data lines and a four-phase handshake led by the Pi. The Pi drives
// DIR and REQ on the FT232H's RXF# and TXE# pins; this drives ACK, HAVE and
// ROOM on its RD#, WR# and SIWU# pins:
//   write (DIR 1): the Pi drives the byte, REQ up; the byte is taken, ACK up;
//                  REQ down; ACK down
//   read  (DIR 0): REQ up; the next byte driven, ACK up LEAD clocks later;
//                  the Pi reads it, REQ down; the bus let go, the FIFO moves
//                  on, ACK down
// ACK falls only once HAVE and ROOM have shown the state after the byte for
// LEAD clocks, so the Pi can take the next byte's go-ahead from the same
// read of its pins. Each byte waits for both sides: a slow Pi only slows
// the link.
//
//   LEAD  clocks the data is on the pins before ACK rises, and HAVE and
//         ROOM are steady before ACK falls. 4 is 40 ns at 100 MHz
module pi_port #(
    parameter LEAD = 4
) (
    input  wire       clk,
    input  wire       rst,
    input  wire       dir_a,          // DIR, from the Pi (asynchronous): 1 the Pi writes
    input  wire       req_a,          // REQ, from the Pi (asynchronous)
    input  wire [7:0] d_i,
    output reg  [7:0] d_o,
    output reg        d_oe,
    output reg        ack,
    output reg        have,           // a byte for the Pi
    output reg        room,           // room for a byte from the Pi
    // the link's FIFOs (serial_link.v's fe_ ports), as ft232h_if.v's
    output reg        rx_valid,       // 1 clock: a byte from the Pi ...
    output reg  [7:0] rx_byte,        // ... this
    input  wire       rx_room,        // room behind for a byte
    input  wire       tx_valid,       // a byte waits to go to the Pi ...
    input  wire [7:0] tx_byte,        // ... this
    output reg        tx_pop          // 1 clock: it has gone
);
    (* ASYNC_REG = "TRUE" *) reg [1:0] req_s, dir_s;
    always @(posedge clk) begin
        req_s <= {req_s[0], req_a};
        dir_s <= {dir_s[0], dir_a};
    end
    wire req = req_s[1];
    wire dir = dir_s[1];

    // The Pi holds the byte (write) or waits for it (read) until ACK, so it
    // is taken straight from the pins: they have been steady since before
    // REQ, which took two clocks to cross
    localparam P_IDLE = 3'd0, P_DRIVE = 3'd1, P_HELD = 3'd2, P_MOVE = 3'd3, P_FOLLOW = 3'd4, P_SETTLE = 3'd5;
    reg [2:0] ps;
    // Count 0 through LEAD - 1, up to the original eight-bit limit.
    localparam LTW = (LEAD > 256) ? 8 : (LEAD > 1) ? $clog2(LEAD) : 1;
    reg [LTW-1:0] lt;
    wire lead_done = ({{(32-LTW){1'b0}}, lt} == LEAD - 1);

    always @(posedge clk) begin
        rx_valid <= 1'b0;
        tx_pop   <= 1'b0;
        have     <= tx_valid;
        room     <= rx_room;
        if (rst) begin
            ps   <= P_IDLE;
            ack  <= 1'b0;
            d_oe <= 1'b0;
            have <= 1'b0;
            room <= 1'b0;
        end else case (ps)
            P_IDLE: begin
                lt <= {LTW{1'b0}};
                if (req && dir && rx_room) begin
                    rx_byte  <= d_i;
                    rx_valid <= 1'b1;
                    ack      <= 1'b1;
                    ps       <= P_HELD;
                end else if (req && !dir && tx_valid) begin
                    d_o  <= tx_byte;
                    d_oe <= 1'b1;
                    ps   <= P_DRIVE;
                end
            end
            P_DRIVE: begin            // the byte on the pins LEAD clocks before ACK
                lt <= lt + 1'b1;
                if (lead_done) begin
                    ack <= 1'b1;
                    ps  <= P_HELD;
                end
            end
            P_HELD:
                if (!req) begin
                    d_oe   <= 1'b0;
                    tx_pop <= d_oe;       // only a read was driving the bus
                    ps     <= P_MOVE;
                end
            P_MOVE:                   // the pop reaches the FIFO
                ps <= P_FOLLOW;
            P_FOLLOW: begin           // its valid and count follow; HAVE and ROOM take them
                lt <= {LTW{1'b0}};
                ps <= P_SETTLE;
            end
            default: begin            // P_SETTLE: HAVE and ROOM on the pins LEAD clocks before ACK falls
                lt <= lt + 1'b1;
                if (lead_done) begin
                    ack <= 1'b0;
                    ps  <= P_IDLE;
                end
            end
        endcase
    end
endmodule
