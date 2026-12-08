// Copyright © 2019-2023
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
// http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

`include "VX_define.vh"

// Per-warp out-of-order issue window: a collapsing queue (age = index) that
// presents its oldest ready entry for issue.
module VX_issue_window import VX_gpu_pkg::*; #(
    parameter `STRING INSTANCE_ID = "",
    parameter WIS  = 0,
    parameter SIZE = 2
) (
    input wire                      clk,
    input wire                      reset,

    input wire [NUM_REGS-1:0]       wb_inuse_regs,
    input wire [NUM_XREGS-1:0]      wb_inuse_xregs,
    input wire [NUM_EX_UNITS-1:0]   fu_goingfull,

    output wire                     operands_ready,
    output wire                     head_ready,
    output wire [`LOG2UP(SIZE)-1:0] issue_idx,

    VX_ibuffer_if.slave             ibuffer_if,
    VX_ibuffer_if.master            staging_if
);
    `UNUSED_SPARAM (INSTANCE_ID)
    `UNUSED_PARAM (WIS)
    `STATIC_ASSERT ((SIZE > 1), ("invalid parameter: SIZE=%0d", SIZE))

    localparam IDX_W = `LOG2UP(SIZE);

    function automatic logic [NUM_REGS-1:0] regs_mask(
        input logic                     wb,
        input logic [NUM_REGS_BITS-1:0] rd,
        input logic [NUM_SRC_OPDS-1:0]  used_rs,
        input logic [NUM_REGS_BITS-1:0] rs1,
        input logic [NUM_REGS_BITS-1:0] rs2,
        input logic [NUM_REGS_BITS-1:0] rs3
    );
        regs_mask = '0;
        if (wb) begin
            regs_mask[rd] = 1'b1;
        end
        if (used_rs[0]) begin
            regs_mask[rs1] = 1'b1;
        end
        if (used_rs[1]) begin
            regs_mask[rs2] = 1'b1;
        end
        if (used_rs[2]) begin
            regs_mask[rs3] = 1'b1;
        end
    endfunction

    function automatic logic reads_reg(
        input logic [NUM_SRC_OPDS-1:0]  used_rs,
        input logic [NUM_REGS_BITS-1:0] rs1,
        input logic [NUM_REGS_BITS-1:0] rs2,
        input logic [NUM_REGS_BITS-1:0] rs3,
        input logic [NUM_REGS_BITS-1:0] r
    );
        reads_reg = (used_rs[0] && rs1 == r)
                 || (used_rs[1] && rs2 == r)
                 || (used_rs[2] && rs3 == r);
    endfunction

    // Serializing entries issue only from slot 0 and block every younger one:
    // SFU ops (CSR, warp control, barriers), fences, and uops of a sequence.
    function automatic logic is_serial(
        input logic [EX_BITS-1:0]      ex_type,
        input logic [INST_OP_BITS-1:0] op_type,
        input logic                    fu_lock,
        input logic                    fu_unlock
    );
        is_serial = (ex_type == EX_BITS'(EX_SFU))
                 || (ex_type == EX_BITS'(EX_LSU) && inst_lsu_is_fence(op_type))
                 || ~(fu_lock && fu_unlock);
    endfunction

    reg [SIZE-1:0]           valid_r;
    reg [SIZE-1:0]           ready_r;
    ibuffer_t                data_r [SIZE];
    reg [SIZE-1:0][SIZE-1:0] rw_r;  // [j][i]: j depends on older i
    reg [SIZE-1:0][SIZE-1:0] war_r;

    reg [IDX_W-1:0] sel;
    always @(*) begin
        sel = '0;
        for (integer i = SIZE-1; i >= 0; --i) begin
            if (ready_r[i]) begin
                sel = IDX_W'(i);
            end
        end
    end

    wire fire = staging_if.valid && staging_if.ready;

    // Hazard terms that do not depend on this cycle's grant: one scoreboard
    // reduction per resident entry and for the incoming instr, plus the
    // incoming instr's dependencies on each resident entry.
    wire [SIZE-1:0] busy_c, gf_c, ser_c, lsu_c;
    wire [SIZE-1:0] rw_in, war_in;
    ibuffer_t n;
    assign n = ibuffer_if.data;
    `UNUSED_VAR (n)

    for (genvar i = 0; i < SIZE; ++i) begin : g_entries
        ibuffer_t e;
        assign e = data_r[i];
        `UNUSED_VAR (e)
        assign busy_c[i] = (| (wb_inuse_regs & regs_mask(e.wb, e.rd, e.used_rs, e.rs1, e.rs2, e.rs3)))
                        || (| (wb_inuse_xregs & (e.rd_xregs | e.wr_xregs)));
        assign gf_c[i]   = fu_goingfull[e.ex_type];
        assign ser_c[i]  = is_serial(e.ex_type, e.op_type, e.fu_lock, e.fu_unlock);
        assign lsu_c[i]  = (e.ex_type == EX_BITS'(EX_LSU));
        // RAW/WAW: hands over to the scoreboard once entry i issues and reserves.
        assign rw_in[i]  = (e.wb && (reads_reg(n.used_rs, n.rs1, n.rs2, n.rs3, e.rd) || (n.wb && n.rd == e.rd)))
                        || (| ((n.rd_xregs | n.wr_xregs) & e.wr_xregs));
        // WAR: clears once entry i issues, since per-warp operand collection
        // preserves issue order.
        assign war_in[i] = (n.wb && reads_reg(e.used_rs, e.rs1, e.rs2, e.rs3, n.rd))
                        || (| (n.wr_xregs & e.rd_xregs));
    end

    wire busy_in = (| (wb_inuse_regs & regs_mask(n.wb, n.rd, n.used_rs, n.rs1, n.rs2, n.rs3)))
                || (| (wb_inuse_xregs & (n.rd_xregs | n.wr_xregs)));
    wire gf_in   = fu_goingfull[n.ex_type];
    wire ser_in  = is_serial(n.ex_type, n.op_type, n.fu_lock, n.fu_unlock);
    wire lsu_in  = (n.ex_type == EX_BITS'(EX_LSU));

    // Next state for both outcomes (o=0: nothing issues, o=1: entry sel issues
    // and younger entries shift down), so the grant only drives the final select.
    reg [1:0][SIZE-1:0]           cmp_valid, ins, nxt_valid, nxt_ready;
    reg [1:0][SIZE-1:0]           nxt_busy, nxt_gf, nxt_ser, nxt_lsu, nxt_rsv;
    reg [1:0][SIZE-1:0][IDX_W-1:0] src;
    reg [1:0][SIZE-1:0][SIZE-1:0] nxt_rw, nxt_war;
    ibuffer_t                     nxt_data [2][SIZE];

    always @(*) begin
        for (integer o = 0; o < 2; ++o) begin
            for (integer j = 0; j < SIZE; ++j) begin
                automatic logic shift = (o != 0) && (j >= integer'(sel));
                automatic logic last  = (j == SIZE-1);
                src[o][j] = (shift && ~last) ? IDX_W'(j + 1) : IDX_W'(j);
                cmp_valid[o][j] = ~(shift && last) && valid_r[src[o][j]];
            end
            for (integer j = 0; j < SIZE; ++j) begin
                ins[o][j] = ibuffer_if.valid && ~cmp_valid[o][j] && ((j == 0) || cmp_valid[o][(j == 0) ? 0 : (j - 1)]);
            end
            for (integer j = 0; j < SIZE; ++j) begin
                automatic logic [IDX_W-1:0] s = src[o][j];
                nxt_valid[o][j] = cmp_valid[o][j] || ins[o][j];
                nxt_rw[o][j]  = '0;
                nxt_war[o][j] = '0;
                if (ins[o][j]) begin
                    nxt_data[o][j] = ibuffer_if.data;
                    nxt_busy[o][j] = busy_in;
                    nxt_gf[o][j]   = gf_in;
                    nxt_ser[o][j]  = ser_in;
                    nxt_lsu[o][j]  = lsu_in;
                    nxt_rsv[o][j]  = (o != 0) && rw_in[sel];
                    for (integer i = 0; i < j; ++i) begin
                        nxt_rw[o][j][i]  = rw_in[src[o][i]];
                        nxt_war[o][j][i] = war_in[src[o][i]];
                    end
                end else begin
                    nxt_data[o][j] = data_r[s];
                    nxt_busy[o][j] = busy_c[s];
                    nxt_gf[o][j]   = gf_c[s];
                    nxt_ser[o][j]  = ser_c[s];
                    nxt_lsu[o][j]  = lsu_c[s];
                    nxt_rsv[o][j]  = (o != 0) && rw_r[s][sel];
                    for (integer i = 0; i < j; ++i) begin
                        nxt_rw[o][j][i]  = rw_r[s][src[o][i]];
                        nxt_war[o][j][i] = war_r[s][src[o][i]];
                    end
                end
            end
            for (integer j = 0; j < SIZE; ++j) begin
                automatic logic [SIZE-1:0] older = nxt_valid[o] & ((SIZE'(1) << j) - SIZE'(1));
                automatic logic cls_block = (nxt_ser[o][j] && (j != 0))
                                         || (| (nxt_ser[o] & older))
                                         || (nxt_lsu[o][j] && (| (nxt_lsu[o] & older)));
                nxt_ready[o][j] = nxt_valid[o][j]
                               && ~nxt_busy[o][j]
                               && ~nxt_gf[o][j]
                               && ~nxt_rsv[o][j]
                               && ~(| (nxt_rw[o][j] | nxt_war[o][j]))
                               && ~cls_block;
            end
        end
    end

    always @(posedge clk) begin
        if (reset) begin
            valid_r <= '0;
            ready_r <= '0;
        end else begin
            valid_r <= nxt_valid[fire];
            ready_r <= nxt_ready[fire];
        end
        for (integer j = 0; j < SIZE; ++j) begin
            data_r[j] <= nxt_data[fire][j];
        end
        rw_r  <= nxt_rw[fire];
        war_r <= nxt_war[fire];
    end

    assign ibuffer_if.ready = ~valid_r[SIZE-1] || fire;

    // Entries are contiguous from slot 0, so slot 0 tells whether any is held.
    assign staging_if.valid = valid_r[0];
    assign staging_if.data  = data_r[sel];
    assign operands_ready   = (| ready_r);
    assign head_ready       = ready_r[0];
    assign issue_idx        = sel;

`ifdef SIMULATION
    reg [SIZE-1:0][31:0] age_r;

    always @(posedge clk) begin
        for (integer j = 0; j < SIZE; ++j) begin
            if (ins[fire][j]) begin
                age_r[j] <= '0;
            end else begin
                age_r[j] <= age_r[src[fire][j]] + 1;
            end
        end
    end

    for (genvar j = 0; j < SIZE; ++j) begin : g_timeout
        `RUNTIME_ASSERT(~valid_r[j] || (age_r[j] < STALL_TIMEOUT),
            ("timeout: wid=%0d, slot=%0d, PC=0x%0h, tmask=%b, cycles=%0d, ready=%b (#%0d)",
                WIS, j, to_fullPC(data_r[j].PC), data_r[j].tmask, age_r[j], ready_r, data_r[j].uuid))
    end

    `RUNTIME_ASSERT(~fire || ready_r[sel],
        ("issue of a non-ready window entry: wid=%0d, slot=%0d (#%0d)", WIS, sel, staging_if.data.uuid))

`ifdef DBG_TRACE_PIPELINE
    always @(posedge clk) begin
        if (valid_r[0] && ~fire) begin
            `TRACE(4, ("%t: *** %s-stall: wid=%0d, PC=0x%0h, tmask=%b, cycles=%0d, valid=%b, ready=%b (#%0d)\n",
                $time, INSTANCE_ID, WIS, to_fullPC(data_r[0].PC), data_r[0].tmask, age_r[0],
                valid_r, ready_r, data_r[0].uuid))
        end
        if (fire && sel != 0) begin
            `TRACE(4, ("%t: %s-ooo-issue: wid=%0d, slot=%0d, PC=0x%0h, tmask=%b (#%0d)\n",
                $time, INSTANCE_ID, WIS, sel, to_fullPC(staging_if.data.PC), staging_if.data.tmask, staging_if.data.uuid))
        end
    end
`endif
`endif

endmodule
