`include "VX_define.vh"

// Flat-port wrapper so VX_issue_window can be synthesized standalone with the
// same flow settings as the FIFO+scoreboard boundary (area attribution only).
module VX_issue_window_cost_top import VX_gpu_pkg::*; (
    input  wire                     clk,
    input  wire                     reset,
    input  wire [NUM_REGS-1:0]      wb_inuse_regs,
`ifndef WIN_BASELINE
    input  wire                     wb_rel_valid,
    input  wire [NUM_REGS_BITS-1:0] wb_rel_rd,
`endif
    input  wire [NUM_XREGS-1:0]     wb_inuse_xregs,
    input  wire [NUM_EX_UNITS-1:0]  fu_goingfull,
    input  wire                     in_valid,
    input  wire [$bits(ibuffer_t)-1:0] in_data,
    output wire                     in_ready,
    output wire                     out_valid,
    output wire [$bits(scoreboard_t)-ISSUE_WIS_W+2-1:0] out_data,
    input  wire                     out_ready,
    output wire                     operands_ready,
    output wire [`LOG2UP(`VX_CFG_ISSUE_WINDOW_SIZE)-1:0] issue_idx
);
    VX_ibuffer_if ibuf_if();
    VX_ibuffer_if stg_if();

    assign ibuf_if.valid = in_valid;
    assign ibuf_if.data  = in_data;
    assign in_ready      = ibuf_if.ready;
    assign out_valid     = stg_if.valid;
    // Only the fields VX_scoreboard consumes (arb_data_in + fu_lock/unlock);
    // wid and rd_xregs leave the window unused there, as here.
    assign out_data      = {stg_if.data.uuid, stg_if.data.cta_id, stg_if.data.tmask, stg_if.data.PC,
                            stg_if.data.ex_type, stg_if.data.op_type, stg_if.data.op_args, stg_if.data.wb,
                            stg_if.data.wr_xregs, stg_if.data.used_rs, stg_if.data.rd, stg_if.data.bytesel,
                            stg_if.data.rs1, stg_if.data.rs2, stg_if.data.rs3,
                            stg_if.data.fu_lock, stg_if.data.fu_unlock};
    // As in VX_scoreboard: ready only when the window reports a ready entry.
    assign stg_if.ready  = out_ready && operands_ready;

    VX_issue_window #(
        .WIS  (0),
        .SIZE (`VX_CFG_ISSUE_WINDOW_SIZE)
    ) issue_window (
        .clk            (clk),
        .reset          (reset),
        .wb_inuse_regs  (wb_inuse_regs),
`ifndef WIN_BASELINE
        .wb_rel_valid   (wb_rel_valid),
        .wb_rel_rd      (wb_rel_rd),
`endif
        .wb_inuse_xregs (wb_inuse_xregs),
        .fu_goingfull   (fu_goingfull),
        .operands_ready (operands_ready),
        .issue_idx      (issue_idx),
        .ibuffer_if     (ibuf_if),
        .staging_if     (stg_if)
    );
endmodule
