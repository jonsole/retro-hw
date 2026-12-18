// One sprite, pixel side. Pixel clock domain.
//
// The sprite's line runs from pixel 720 of the line before (x = -144, in
// the horizontal blank) to pixel 719 of its own line, so that a sprite can
// start left of the screen: those pixels go by in the blank and are not
// shown. Its settings are taken at t = 12, so HSTART must be 16 or more. Inside its span the unit takes words from the
// front of its FIFO (sprite_fetch.v writes them at the back, at 100 MHz) and
// shows their pixels, scaled by XSTEP: screen pixel i shows source pixel
// floor(i x XSTEP / 2048). Its place in the image is a pixel in the front
// word and a fraction; each screen pixel adds XSTEP, and the words passed
// go (several at once when the sprite is shrunk).
//
// Each line takes exactly the words the fetcher computes for it: a word is
// taken when it is passed, and the word in use after the span's last pixel
// is taken then, used up or not. If the FIFO is empty when a word is
// needed, a DMA sprite underruns: it shows nothing more until the FIFO is
// flushed (started again). A sprite with its DMA off (fed by hand, or
// showing the words left in its FIFO) just shows nothing until a word
// comes. After a flush the sprite is off for
// the rest of the line (the fetcher has dropped that line's words).
module sprite_pix (
    input  wire               clk_pix,
    input  wire               en,              // video on
    input  wire [9:0]         t,               // the place on the sprite's line: 0 at pixel 720 of the line before, 144 at pixel 0

    // This sprite line's settings (from the video unit, taken at t = 12)
    input  wire               act,             // the sprite shows on this line
    input  wire [9:0]         hs,              // first pixel, as t (0-864)
    input  wire [9:0]         xe,              // pixel after the last shown, as t (0-864)
    input  wire [1:0]         lb,              // log2 of bits per pixel: 1, 2, 3
    input  wire [15:0]        xstep,           // source pixels per screen pixel, 5.11 (0x0080-0x8000)
    input  wire [3:0]         pal,
    input  wire               dma,             // fed by the DMA (an underrun hides it)

    // The FIFO: its front word, and the pointers (6 bits: 5 address, 1 lap)
    input  wire [15:0]        head,            // the word at rp (asynchronous read)
    output reg  [5:0]         rp,              // (a register: it crosses to the 100 MHz side as it is)
    input  wire [5:0]         wp_g,            // the write pointer, Gray-coded, from the 100 MHz side
    input  wire               flush_t,         // toggles: the FIFO was emptied (pointers to 0)
    output reg                flush_ack_t,

    // This pixel (stage 1)
    output reg                opaque,
    output reg  [7:0]         idx,
    output reg                underrun_t
);
    function [5:0] g2b(input [5:0] g);
        integer i;
        begin
            g2b[5] = g[5];
            for (i = 4; i >= 0; i = i - 1) g2b[i] = g2b[i + 1] ^ g[i];
        end
    endfunction

    // (synchronisers from the 100 MHz side: kept together by the tools)
    (* ASYNC_REG = "TRUE" *) reg [5:0] wg1, wg2;
    (* ASYNC_REG = "TRUE" *) reg [1:0] fl_s;
    always @(posedge clk_pix) begin
        wg1  <= wp_g;
        wg2  <= wg1;
        fl_s <= {fl_s[0], flush_t};
    end
    wire [5:0] wp    = g2b(wg2);
    // On the same lap the writer must be ahead. On opposite laps
    // it must be at or behind the reader (equal addresses mean full).
    wire       avail = wp[5] ^ rp[5] ^ (wp[4:0] > rp[4:0]);

    reg  skip;                         // flushed during this line: off until the next
    // The span is a flag: set as t comes to hs, cleared as it comes to xe
    // (hs must not be after xe, and both after the settings are taken at 12)
    reg  span;
    wire [9:0] tn = t + 1'b1;
    wire last_px  = (tn == xe);
    wire in_span  = act && !skip && span;
    always @(posedge clk_pix) begin
        if (last_px || t == 10'd12) span <= 1'b0;
        else if (tn == hs)          span <= 1'b1;
    end

    reg  [2:0]  p;                     // pixel in the word
    reg  [10:0] f;                     // ... and the fraction
    reg         dead;                  // underran: nothing more this frame

    wire [2:0] pi    = p;                                  // the pixel's place in the word
    wire [1:0] v2    = head[{~pi, 1'b0} +: 2];
    wire [3:0] v4    = head[{~pi[1:0], 2'b00} +: 4];
    wire [7:0] v8    = pi[0] ? head[7:0] : head[15:8];
    wire [7:0] value = (lb == 2'd1) ? {6'd0, v2} : (lb == 2'd2) ? {4'd0, v4} : v8;
    // The next place: pixels on from the word's start, the words passed
    wire [16:0] pos  = {3'd0, p, f} + {1'b0, xstep};
    wire [5:0]  npix = pos[16:11];
    wire [10:0] nf   = pos[10:0];
    // Split the integer position at the word boundary for this depth.
    reg [5:0] wc;
    reg [2:0] np;
    always @(*) case (lb)
        2'd1: begin wc = {3'd0, npix[5:3]}; np = npix[2:0];          end
        2'd2: begin wc = {2'd0, npix[5:2]}; np = {1'b0, npix[1:0]}; end
        2'd3: begin wc = {1'd0, npix[5:1]}; np = {2'd0, npix[0]};   end
        default: begin wc = {4'd0, npix[5:4]}; np = 3'd0; end
    endcase

    // A partial final word adds one to the normal pointer advance.
    wire round_up = last_px && (|np || |nf);

    always @(posedge clk_pix) begin
        if (t == 10'd12) skip <= 1'b0;     // the next line's settings are taken
        if (!en) begin
            rp          <= 6'd0;
            p           <= 3'd0;
            f           <= 11'd0;
            dead        <= 1'b0;
            opaque      <= 1'b0;
            flush_ack_t <= fl_s[1];
            underrun_t  <= 1'b0;
            skip        <= 1'b0;
        end else if (fl_s[1] != flush_ack_t) begin
            // The FIFO was emptied: start again, from the next line
            rp          <= 6'd0;
            p           <= 3'd0;
            f           <= 11'd0;
            dead        <= 1'b0;
            opaque      <= 1'b0;
            skip        <= 1'b1;
            flush_ack_t <= fl_s[1];
        end else if (in_span && !dead && avail) begin
            opaque <= (value != 8'd0) && (t >= 10'd144);
            idx    <= (lb == 2'd3) ? value : {pal, value[3:0]};
            rp <= rp + wc + {5'd0, round_up};
            if (last_px) begin
                p  <= 3'd0;
                f  <= 11'd0;
            end else begin
                p  <= np;
                f  <= nf;
            end
        end else begin
            opaque <= 1'b0;
            if (in_span && !dead && !avail && dma) begin
                dead       <= 1'b1;        // underrun
                underrun_t <= ~underrun_t;
            end
        end
    end
endmodule
