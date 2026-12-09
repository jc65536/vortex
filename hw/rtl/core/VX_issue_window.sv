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
    input wire                      wb_rel_valid,   // this warp's writeback releases wb_rel_rd this cycle
    input wire [NUM_REGS_BITS-1:0]  wb_rel_rd,
    input wire [NUM_XREGS-1:0]      wb_inuse_xregs,
    input wire [NUM_EX_UNITS-1:0]   fu_goingfull,

    output wire                     operands_ready,
    output wire [`LOG2UP(SIZE)-1:0] issue_idx,

    VX_ibuffer_if.slave             ibuffer_if,
    VX_ibuffer_if.master            staging_if
);
    `UNUSED_SPARAM (INSTANCE_ID)
    `UNUSED_PARAM (WIS)
    `STATIC_ASSERT ((SIZE > 1), ("invalid parameter: SIZE=%0d", SIZE))

    localparam IDX_W = `LOG2UP(SIZE);

    // Which of an entry's GPR operands {rs3, rs2, rs1, rd} name register r.
    function automatic logic [3:0] opd_hit(
        input logic                     wb,
        input logic [NUM_REGS_BITS-1:0] rd,
        input logic [NUM_SRC_OPDS-1:0]  used_rs,
        input logic [NUM_REGS_BITS-1:0] rs1,
        input logic [NUM_REGS_BITS-1:0] rs2,
        input logic [NUM_REGS_BITS-1:0] rs3,
        input logic [NUM_REGS_BITS-1:0] r
    );
        opd_hit = {used_rs[2] && rs3 == r, used_rs[1] && rs2 == r, used_rs[0] && rs1 == r, wb && rd == r};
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

    // Payload the window never inspects: it stays in a fixed slot from insert
    // to issue (only its LOG2(SIZE)-bit slot index moves with the queue), so
    // it costs no shift muxes. data_r keeps the fields the hazard logic reads.
    typedef struct packed {
        logic [UUID_WIDTH-1:0]           uuid;
        logic [NCTA_WIDTH-1:0]           cta_id;
        logic [`VX_CFG_NUM_THREADS-1:0]  tmask;
        logic [PC_BITS-1:0]              PC;
        op_args_t                        op_args;
        logic [BYTESEL_BITS-1:0]         bytesel;
    } pay_t;

    `IGNORE_UNUSED_BEGIN
    function automatic pay_t get_pay(input ibuffer_t d);
        get_pay = '{uuid: d.uuid, cta_id: d.cta_id, tmask: d.tmask, PC: d.PC, op_args: d.op_args, bytesel: d.bytesel};
    endfunction
    `IGNORE_UNUSED_END

    function automatic ibuffer_t put_pay(input ibuffer_t d, input pay_t p);
        put_pay = d;
        put_pay.uuid    = p.uuid;
        put_pay.cta_id  = p.cta_id;
        put_pay.tmask   = p.tmask;
        put_pay.PC      = p.PC;
        put_pay.op_args = p.op_args;
        put_pay.bytesel = p.bytesel;
    endfunction

    reg [SIZE-1:0]           valid_r;
    reg [SIZE-1:0]           ready_r;
    ibuffer_t                data_r [SIZE];   // payload fields unused (constant 0)
    pay_t                    pay_r  [SIZE];   // indexed by slot, not age
    reg [SIZE-1:0][IDX_W-1:0] slot_r;         // [j]: payload slot of age-position j
    reg [SIZE-1:0]           used_r;          // payload slot holds a resident entry
    reg [SIZE-1:0][SIZE-1:0] rw_r;  // [j][i]: j depends on older i
    reg [SIZE-1:0][SIZE-1:0] war_r;
    // Per-operand GPR busy bits {rs3, rs2, rs1, rd} of each entry: wb_inuse_regs
    // looked up once at insertion, then kept equal to it incrementally (set when
    // this warp's issue reserves the register, cleared when its writeback
    // releases it), instead of a full NUM_REGS-wide lookup per entry per cycle.
    reg [SIZE-1:0][3:0]      opb_r;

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
    wire [SIZE-1:0][3:0] opb_c, rsv_c;
    ibuffer_t n;
    assign n = ibuffer_if.data;
    `UNUSED_VAR (n)

    // Register the issuing entry reserves this cycle (consumed only when fire).
    ibuffer_t iss;
    assign iss = data_r[sel];
    `UNUSED_VAR (iss)

    for (genvar i = 0; i < SIZE; ++i) begin : g_entries
        ibuffer_t e;
        assign e = data_r[i];
        `UNUSED_VAR (e)
        // Equals the wb_inuse_regs lookup of the entry's operands (bits are only
        // ever set for used operands, so the release compare needs no mask).
        assign opb_c[i]  = opb_r[i] & ~({4{wb_rel_valid}} & {e.rs3 == wb_rel_rd, e.rs2 == wb_rel_rd,
                                                             e.rs1 == wb_rel_rd, e.rd == wb_rel_rd});
        assign rsv_c[i]  = {4{iss.wb}} & opd_hit(e.wb, e.rd, e.used_rs, e.rs1, e.rs2, e.rs3, iss.rd);
        assign busy_c[i] = (| opb_c[i])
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

    wire [3:0] opb_in = {n.used_rs[2] && wb_inuse_regs[n.rs3], n.used_rs[1] && wb_inuse_regs[n.rs2],
                         n.used_rs[0] && wb_inuse_regs[n.rs1], n.wb && wb_inuse_regs[n.rd]};
    wire [3:0] rsv_in = {4{iss.wb}} & opd_hit(n.wb, n.rd, n.used_rs, n.rs1, n.rs2, n.rs3, iss.rd);
    wire busy_in = (| opb_in)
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
    reg [1:0][SIZE-1:0][3:0]      nxt_opb;
    reg [1:0][SIZE-1:0][IDX_W-1:0] nxt_slot;

    // Payload slot for an incoming entry: the lowest free one, or, when the
    // window is full (insertion only happens if an entry issues), the issuing
    // entry's slot.
    reg [IDX_W-1:0] free_slot;
    always @(*) begin
        free_slot = '0;
        for (integer i = SIZE-1; i >= 0; --i) begin
            if (~used_r[i]) begin
                free_slot = IDX_W'(i);
            end
        end
    end
    wire [IDX_W-1:0] alloc = valid_r[SIZE-1] ? slot_r[sel] : free_slot;
    wire ibuf_fire = ibuffer_if.valid && ibuffer_if.ready;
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
                    nxt_slot[o][j] = alloc;
                    nxt_busy[o][j] = busy_in;
                    nxt_gf[o][j]   = gf_in;
                    nxt_ser[o][j]  = ser_in;
                    nxt_lsu[o][j]  = lsu_in;
                    nxt_rsv[o][j]  = (o != 0) && rw_in[sel];
                    nxt_opb[o][j]  = opb_in | ((o != 0) ? rsv_in : 4'b0);
                    for (integer i = 0; i < j; ++i) begin
                        nxt_rw[o][j][i]  = rw_in[src[o][i]];
                        nxt_war[o][j][i] = war_in[src[o][i]];
                    end
                end else begin
                    nxt_data[o][j] = data_r[s];
                    nxt_slot[o][j] = slot_r[s];
                    nxt_busy[o][j] = busy_c[s];
                    nxt_gf[o][j]   = gf_c[s];
                    nxt_ser[o][j]  = ser_c[s];
                    nxt_lsu[o][j]  = lsu_c[s];
                    nxt_rsv[o][j]  = (o != 0) && rw_r[s][sel];
                    nxt_opb[o][j]  = opb_c[s] | ((o != 0) ? rsv_c[s] : 4'b0);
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
            used_r  <= '0;
        end else begin
            valid_r <= nxt_valid[fire];
            ready_r <= nxt_ready[fire];
            used_r  <= (used_r & ~(fire ? (SIZE'(1) << slot_r[sel]) : '0))
                     | (ibuf_fire ? (SIZE'(1) << alloc) : '0);
        end
        for (integer j = 0; j < SIZE; ++j) begin
            data_r[j] <= put_pay(nxt_data[fire][j], '0);
        end
        if (ibuf_fire) begin
            pay_r[alloc] <= get_pay(ibuffer_if.data);
        end
        slot_r <= nxt_slot[fire];
        rw_r  <= nxt_rw[fire];
        opb_r <= nxt_opb[fire];
        war_r <= nxt_war[fire];
    end

    assign ibuffer_if.ready = ~valid_r[SIZE-1] || fire;

    // Entries are contiguous from slot 0, so slot 0 tells whether any is held.
    assign staging_if.valid = valid_r[0];
    assign staging_if.data  = put_pay(data_r[sel], pay_r[slot_r[sel]]);
    assign operands_ready   = (| ready_r);
    assign issue_idx        = sel;

`ifdef SIMULATION
    reg [SIZE-1:0][31:0] age_r;
    ibuffer_t ent [SIZE];   // full entry view for messages
    for (genvar j = 0; j < SIZE; ++j) begin : g_ent
        assign ent[j] = put_pay(data_r[j], pay_r[slot_r[j]]);
    end

    // Resident entries occupy distinct payload slots, exactly the used ones.
    always @(posedge clk) begin
        if (~reset) begin
            automatic logic [SIZE-1:0] m = '0;
            for (integer j = 0; j < SIZE; ++j) begin
                if (valid_r[j]) begin
                    `ASSERT(~m[slot_r[j]], ("duplicate payload slot: wid=%0d, slot=%0d", WIS, slot_r[j]));
                    m[slot_r[j]] = 1'b1;
                end
            end
            `ASSERT(m == used_r, ("payload slot map mismatch: wid=%0d, used=%b, map=%b", WIS, used_r, m));
        end
    end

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
                WIS, j, to_fullPC(ent[j].PC), ent[j].tmask, age_r[j], ready_r, ent[j].uuid))
    end

    // The incremental operand busy bits must equal the full scoreboard lookup.
    for (genvar j = 0; j < SIZE; ++j) begin : g_opb_check
        `RUNTIME_ASSERT(~valid_r[j] || (opb_c[j] == {data_r[j].used_rs[2] && wb_inuse_regs[data_r[j].rs3],
                                                     data_r[j].used_rs[1] && wb_inuse_regs[data_r[j].rs2],
                                                     data_r[j].used_rs[0] && wb_inuse_regs[data_r[j].rs1],
                                                     data_r[j].wb && wb_inuse_regs[data_r[j].rd]}),
            ("operand busy mismatch: wid=%0d, slot=%0d, opb=%b (#%0d)", WIS, j, opb_c[j], ent[j].uuid))
    end

    `RUNTIME_ASSERT(~fire || ready_r[sel],
        ("issue of a non-ready window entry: wid=%0d, slot=%0d (#%0d)", WIS, sel, staging_if.data.uuid))

`ifdef DBG_TRACE_PIPELINE
    always @(posedge clk) begin
        if (valid_r[0] && ~fire) begin
            `TRACE(4, ("%t: *** %s-stall: wid=%0d, PC=0x%0h, tmask=%b, cycles=%0d, valid=%b, ready=%b (#%0d)\n",
                $time, INSTANCE_ID, WIS, to_fullPC(ent[0].PC), ent[0].tmask, age_r[0],
                valid_r, ready_r, ent[0].uuid))
        end
        if (fire && sel != 0) begin
            `TRACE(4, ("%t: %s-ooo-issue: wid=%0d, slot=%0d, PC=0x%0h, tmask=%b (#%0d)\n",
                $time, INSTANCE_ID, WIS, sel, to_fullPC(staging_if.data.PC), staging_if.data.tmask, staging_if.data.uuid))
        end
    end
`endif
`endif

endmodule
