module VX_fifo_scoreboard_cost_top import VX_gpu_pkg::*; (
    input wire clk,
    input wire reset,
    input wire [NUM_EX_UNITS-1:0] fu_release,
    input wire wb_valid,
    input wire [$bits(writeback_t)-1:0] wb_data,
    input wire in_valid,
    input wire [$bits(decode_t)-1:0] in_data,
    output wire in_ready,
    output wire [PER_ISSUE_WARPS-1:0] ibuf_pop,
    output wire out_valid,
    output wire [$bits(scoreboard_t)-1:0] out_data,
    input wire out_ready
);
    VX_decode_if decode_if();
    VX_writeback_if writeback_if();
    VX_ibuffer_if ibuffer_if[PER_ISSUE_WARPS]();
    VX_scoreboard_if scoreboard_if();

    assign decode_if.valid = in_valid;
    assign decode_if.data = in_data;
    assign in_ready = decode_if.ready;
    assign ibuf_pop = decode_if.ibuf_pop;
    assign writeback_if.valid = wb_valid;
    assign writeback_if.data = wb_data;
    assign out_valid = scoreboard_if.valid;
    assign out_data = scoreboard_if.data;
    assign scoreboard_if.ready = out_ready;

    VX_ibuffer #(.INSTANCE_ID("ibuffer"), .ISSUE_ID(0)) ibuffer (
        .clk(clk),
        .reset(reset),
        .decode_if(decode_if),
        .ibuffer_if(ibuffer_if)
    );
    VX_scoreboard #(.INSTANCE_ID("scoreboard"), .ISSUE_ID(0)) scoreboard (
        .clk(clk),
        .reset(reset),
        .fu_release(fu_release),
        .writeback_if(writeback_if),
        .ibuffer_if(ibuffer_if),
        .scoreboard_if(scoreboard_if)
    );
endmodule
