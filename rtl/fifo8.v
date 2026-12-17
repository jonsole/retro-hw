// Synchronous byte FIFO in block RAM, first-word-fall-through:
// rdata shows the oldest byte whenever valid is set, and pop removes it.
// count can be ahead of valid by a clock (a byte on its way to rdata).
// count is 0 .. 2^AW + 1 (the RAM plus the output register).
module fifo8 #(
    parameter AW = 11
) (
    input  wire        clk,
    input  wire        rst,
    input  wire        push,
    input  wire [7:0]  wdata,
    input  wire        pop,
    output reg  [7:0]  rdata,
    output wire [AW+1:0] count,
    output wire        full,
    output wire        valid
);
    reg [7:0]    mem [0:(1<<AW)-1];
    reg [AW-1:0] wp, rp;
    reg [AW:0]   total;
    reg          out_valid;

    // Count RAM and the output register together. At exactly 2^AW
    // bytes the RAM is full only if the output register is empty.
    assign count = {1'b0, total};
    assign full  = total[AW] && (!out_valid || total[0]);
    assign valid = out_valid;

    wire do_pop  = pop && out_valid;
    wire in_ram  = (|total[AW:1]) || (total[0] && !out_valid);
    wire refill  = in_ram && (!out_valid || do_pop);
    wire do_push = push && (!full || refill);   // when full, room appears as a byte moves out

    always @(posedge clk) begin
        if (do_push) mem[wp] <= wdata;
        if (refill)  rdata   <= mem[rp];
    end

    always @(posedge clk) begin
        if (rst) begin
            wp <= 0; rp <= 0; total <= 0; out_valid <= 1'b0;
        end else begin
            if (do_push) wp <= wp + 1'b1;
            if (refill)  rp <= rp + 1'b1;
            if (do_push != do_pop)
                total <= total + (do_pop ? {(AW+1){1'b1}} : {{AW{1'b0}}, 1'b1});
            if (refill)      out_valid <= 1'b1;
            else if (do_pop) out_valid <= 1'b0;
        end
    end
endmodule
