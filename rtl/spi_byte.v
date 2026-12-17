// SPI byte master (docs/spec/spi_byte.md): clocks one byte out on MOSI and
// one in on MISO at the same time. From retro68k's sdspi.v, for its SD
// card: the same shifter, without the registers and the select lines,
// which are the machine's.
//
// Mode 0, most significant bit first: SCLK rests low; MOSI changes after a
// falling edge (the first bit as the byte starts, before the first rising
// edge); MISO is taken at each rising edge. Half an SCLK period is "div"
// clocks, 2 at the least.
//
// MISO is sampled, through one input register, at the clock edge that
// drives SCLK high (and shifted in the clock after): the device changed it
// after the falling edge half a period before, so it is steady there even
// at the fastest setting.
module spi_byte (
    input  wire       clk,
    input  wire       rst,

    input  wire       en,          // 0: nothing is clocked; a byte under way is dropped, SCLK low
    input  wire [7:0] div,         // clocks in half an SCLK period (below 2: 2)
    input  wire       go,          // strobe: send tx (ignored while busy, or without en)
    input  wire [7:0] tx,
    output reg        busy,        // a byte is being clocked
    output reg  [7:0] rx,          // the last byte received (0xFF after reset)

    output reg        sclk,
    output reg        mosi,
    input  wire       miso
);
    reg  [7:0] txr, sh;
    reg  [2:0] bitn;
    reg  [7:0] hc;                 // counts the half period
    reg        samp;               // shift miso_q in this clock (SCLK rose in the last)
    reg        miso_q;
    always @(posedge clk) miso_q <= miso;
    wire [7:0] half  = (div < 8'd2) ? 8'd2 : div;
    wire       start = en && !busy && go;

    always @(posedge clk) begin
        if (rst) begin
            rx <= 8'hFF;  busy <= 1'b0;  sclk <= 1'b0;  mosi <= 1'b1;  samp <= 1'b0;
        end else begin
            samp <= 1'b0;
            if (start) begin
                busy <= 1'b1;
                txr  <= tx;
                mosi <= tx[7];
                bitn <= 3'd1;              // bits sent, wrapping to zero after the eighth
                hc   <= 8'd1;
            end else if (busy) begin
                if (hc == half) begin
                    hc <= 8'd1;
                    if (!sclk) begin
                        sclk <= 1'b1;              // rising: the device's bit, sampled at this edge, is shifted in next clock
                        samp <= 1'b1;
                    end else begin
                        sclk <= 1'b0;              // falling: the next bit out, or the end
                        if (bitn == 3'd0) begin
                            busy <= 1'b0;
                            rx   <= sh;
                        end else begin
                            bitn <= bitn + 1'b1;
                            mosi <= txr[~bitn];   // bit 7 minus the number sent
                        end
                    end
                end else
                    hc <= hc + 1'b1;
            end
            if (samp) sh <= {sh[6:0], miso_q};
            if (!en) begin
                busy <= 1'b0;  sclk <= 1'b0;
            end
        end
    end
endmodule
