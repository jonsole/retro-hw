// DVI TMDS encoder (DVI 1.0, section 3.2.2): 8 data bits to 10 bits with
// transition minimising and DC balance; the control codes during blanking.
//
//   HDMI  1: also HDMI's guard bands and TERC4 words, chosen by m (for data
//            islands: rtl/hdmi_packets.v drives it). 0: m, g and a are not used
module tmds_encoder #(
    parameter HDMI = 0
) (
    input  wire       clk,         // pixel clock
    input  wire [7:0] d,
    input  wire [1:0] c,           // control bits (blue: {vsync, hsync})
    input  wire       de,          // 1 = data, 0 = control period
    input  wire [1:0] m,           // (HDMI) 0: as de says. 1: a guard band word. 2: TERC4 of a
    input  wire       g,           // (HDMI) the guard band word: 0 1011001100, 1 0100110011
    input  wire [3:0] a,           // (HDMI) four bits for TERC4
    output reg  [9:0] q
);
    function [9:0] terc4(input [3:0] v);
        case (v)
            4'h0: terc4 = 10'b1010011100;  4'h1: terc4 = 10'b1001100011;
            4'h2: terc4 = 10'b1011100100;  4'h3: terc4 = 10'b1011100010;
            4'h4: terc4 = 10'b0101110001;  4'h5: terc4 = 10'b0100011110;
            4'h6: terc4 = 10'b0110001110;  4'h7: terc4 = 10'b0100111100;
            4'h8: terc4 = 10'b1011001100;  4'h9: terc4 = 10'b0100111001;
            4'hA: terc4 = 10'b0110011100;  4'hB: terc4 = 10'b1011000110;
            4'hC: terc4 = 10'b1010001110;  4'hD: terc4 = 10'b1001110001;
            4'hE: terc4 = 10'b0101100011;  default: terc4 = 10'b1011000011;
        endcase
    endfunction
    wire [1:0] mm = (HDMI != 0) ? m : 2'd0;

    function [3:0] ones8(input [7:0] v);
        ones8 = v[0] + v[1] + v[2] + v[3] + v[4] + v[5] + v[6] + v[7];
    endfunction

    // Stage 1: transition minimising
    // The tie rule makes this a majority of the upper seven bits.
    wire       use_x = (ones8({1'b0, d[7:1]}) >= 4'd4);
    wire [8:0] qm;
    assign qm[0] = d[0];
    genvar i;
    generate for (i = 1; i < 8; i = i + 1) begin : xm
        // Each XNOR adds an inversion. Even-length chains cancel it.
        assign qm[i] = (^d[i:0]) ^ (use_x && (i % 2 != 0));
    end endgenerate
    assign qm[8] = ~use_x;

    // Stage 2: DC balance
    wire [3:0] n1 = ones8(qm[7:0]);
    reg  signed [4:0] cnt = 5'sd0;          // running disparity
    wire invert = (cnt == 0 || n1 == 4) ? use_x : (cnt[4] == (n1 < 4));
    // The disparity change is twice (ones in the transmitted word - 5).
    // Inverting the low byte also sets bit 9, giving 9 - n1 ones
    // before adding bit 8. The same count covers the balanced case.
    wire [3:0] ones = invert ? 4'd9 - n1 : n1;
    wire [3:0] delta = ones + {3'd0, qm[8]} - 4'd5;

    always @(posedge clk) begin
        if (mm == 2'd1) begin
            cnt <= 5'sd0;
            q   <= g ? 10'b0100110011 : 10'b1011001100;
        end else if (mm == 2'd2) begin
            cnt <= 5'sd0;
            q   <= terc4(a);
        end else if (!de) begin
            cnt <= 5'sd0;
            case (c)
                2'b00: q <= 10'b1101010100;
                2'b01: q <= 10'b0010101011;
                2'b10: q <= 10'b0101010100;
                2'b11: q <= 10'b1010101011;
            endcase
        end else begin
            q   <= {invert, qm[8], qm[7:0] ^ {8{invert}}};
            cnt <= cnt + $signed({delta, 1'b0});
        end
    end
endmodule
