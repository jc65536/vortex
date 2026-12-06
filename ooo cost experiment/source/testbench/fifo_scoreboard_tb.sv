`timescale 1ns/1ps
module fifo_scoreboard_tb;
    import VX_gpu_pkg::*;
    logic clk = 0;
    always #5 clk = ~clk;
    logic reset = 1;
    wire [NUM_EX_UNITS-1:0] fu_release;
    logic wb_valid = 0;
    logic [$bits(writeback_t)-1:0] wb_data = '0;
    logic in_valid = '0;
    logic [$bits(decode_t)-1:0] in_data = '0;
    wire in_ready;
    wire [PER_ISSUE_WARPS-1:0] ibuf_pop;
    wire out_valid;
    wire [$bits(scoreboard_t)-1:0] out_data;
    logic out_ready = 1;
    scoreboard_t output_entry;
    assign output_entry = out_data;
    assign fu_release = (out_valid && out_ready)
                      ? (NUM_EX_UNITS'(1) << output_entry.ex_type) : '0;
    VX_fifo_scoreboard_cost_top dut(.*);

    bit payload_mode = 0;
    int payload_outputs = 0;
    bit [PER_ISSUE_WARPS-1:0] payload_seen = '0;
    scoreboard_t payload_expected[PER_ISSUE_WARPS];
    bit capacity_mode = 0;
    int capacity_outputs = 0;
    bit seen_first, seen_older, seen_younger, released, issued_early;
    always @(posedge clk) begin
        if (!reset && out_valid && out_ready) begin
            if (payload_mode) begin
                if (payload_seen[output_entry.wis]) $fatal(1, "Duplicate warp output");
                if (output_entry !== payload_expected[output_entry.wis])
                    $fatal(1, "Warp payload mismatch wis=%0d", output_entry.wis);
                payload_seen[output_entry.wis] = 1;
                ++payload_outputs;
            end else if (capacity_mode && output_entry.PC != 1) begin
                if (output_entry.PC != PC_BITS'(2 + capacity_outputs))
                    $fatal(1, "Capacity drain order mismatch");
                ++capacity_outputs;
            end else case (output_entry.PC)
                1: seen_first = 1;
                2: seen_older = 1;
                3: begin
                    seen_younger = 1;
                    if (!released) issued_early = 1;
                end
                default: $fatal(1, "Unexpected output PC");
            endcase
        end
    end

    function automatic decode_t entry(input int pc, input int rd);
        decode_t e;
        e = '0;
        e.PC = PC_BITS'(pc);
        e.tmask = '1;
        e.ex_type = EX_BITS'(EX_ALU);
        e.wb = 1;
        e.rd = NUM_REGS_BITS'(rd);
        return e;
    endfunction

    task automatic send_entry(input decode_t e);
        @(negedge clk);
        in_data = e;
        in_valid = 1;
        do @(posedge clk); while (!in_ready);
        @(negedge clk);
        in_valid = 0;
    endtask

    task automatic writeback(input int rd, input bit special);
        writeback_t w;
        w = '0;
        w.wb = 1;
        w.rd = NUM_REGS_BITS'(rd);
        w.eop_wis = 1;
        w.sop = 1;
        w.eop = 1;
        if (special) w.wr_xregs = 1;
        @(negedge clk);
        wb_data = w;
        wb_valid = 1;
        @(negedge clk);
        wb_valid = 0;
    endtask

    task automatic run_case(input int kind);
        decode_t first, older, younger;
        @(negedge clk);
        reset = 1;
        in_valid = '0;
        wb_valid = 0;
        seen_first = 0;
        seen_older = 0;
        seen_younger = 0;
        released = 0;
        issued_early = 0;
        repeat (4) @(negedge clk);
        reset = 0;
        first = entry(1, 1);
        older = entry(2, 3);
        older.used_rs[0] = 1;
        older.rs1 = NUM_REGS_BITS'(1);
        younger = entry(3, 5);
        case (kind)
            1: begin younger.used_rs[0] = 1; younger.rs1 = NUM_REGS_BITS'(3); end
            2: younger.rd = NUM_REGS_BITS'(3);
            3: begin
                older.used_rs[1] = 1;
                older.rs2 = NUM_REGS_BITS'(6);
                younger.rd = NUM_REGS_BITS'(6);
            end
            4: begin
                older.ex_type = EX_BITS'(EX_LSU);
                younger.ex_type = EX_BITS'(EX_LSU);
            end
            5: older.ex_type = EX_BITS'(EX_SFU);
            6: begin older.wr_xregs = 1; younger.rd_xregs = 1; end
            default: begin end
        endcase
        send_entry(first);
        wait (seen_first);
        fork
            begin send_entry(older); send_entry(younger); end
            begin
                repeat (30) @(negedge clk);
                released = 1;
                writeback(1, 0);
            end
            begin
                wait (seen_older);
                repeat (4) @(negedge clk);
                writeback(3, kind == 6);
            end
        join
        wait (seen_younger);
        if (issued_early != (`EXPECT_OOO && kind == 0))
            $fatal(1, "case=%0d W=%0d unexpected bypass=%0d", kind, (`TOTAL_CAPACITY - 4), issued_early);
        $display("PASS case=%0d W=%0d bypass=%0d", kind, (`TOTAL_CAPACITY - 4), issued_early);
    endtask

    task automatic check_capacity;
        decode_t e;
        @(negedge clk);
        reset = 1;
        in_valid = '0;
        wb_valid = 0;
        capacity_mode = 1;
        capacity_outputs = 0;
        seen_first = 0;
        repeat (4) @(negedge clk);
        reset = 0;
        send_entry(entry(1, 1));
        wait (seen_first);
        for (int k = 0; k < `TOTAL_CAPACITY; ++k) begin
            e = entry(2 + k, 10 + k);
            e.used_rs[0] = 1;
            e.rs1 = NUM_REGS_BITS'(1);
            send_entry(e);
        end
        e = entry(2 + `TOTAL_CAPACITY, 10 + `TOTAL_CAPACITY);
        e.used_rs[0] = 1;
        e.rs1 = NUM_REGS_BITS'(1);
        @(negedge clk);
        in_data = e;
        in_valid = 1;
        repeat (3) begin
            @(negedge clk);
            if (in_ready) $fatal(1, "FIFO plus staging/window accepted an extra blocked entry");
        end
        in_valid = 0;
        writeback(1, 0);
        send_entry(e);
        wait (capacity_outputs == `TOTAL_CAPACITY + 1);
        $display("PASS case=7 capacity=%0d extra_backpressured=1 expect_ooo=%0d", `TOTAL_CAPACITY, `EXPECT_OOO);
    endtask

    function automatic scoreboard_t expected_output(input decode_t d);
        scoreboard_t s;
        s.uuid = d.uuid;
        s.wis = ISSUE_WIS_W'(d.wid);
        s.cta_id = d.cta_id;
        s.tmask = d.tmask;
        s.PC = d.PC;
        s.ex_type = d.ex_type;
        s.op_type = d.op_type;
        s.op_args = d.op_args;
        s.wb = d.wb;
        s.wr_xregs = d.wr_xregs;
        s.used_rs = d.used_rs;
        s.rd = d.rd;
        s.bytesel = d.bytesel;
        s.rs1 = d.rs1;
        s.rs2 = d.rs2;
        s.rs3 = d.rs3;
        return s;
    endfunction

    task automatic check_warps_and_payload;
        decode_t d;
        @(negedge clk);
        reset = 1;
        capacity_mode = 0;
        payload_mode = 1;
        payload_outputs = 0;
        payload_seen = '0;
        out_ready = 0;
        in_valid = 0;
        wb_valid = 0;
        repeat (4) @(negedge clk);
        reset = 0;
        for (int w = 0; w < PER_ISSUE_WARPS; ++w) begin
            d = entry(100 + w, 10 + w);
            d.wid = NW_WIDTH'(w);
            d.wb = 0;
            d.uuid = UUID_WIDTH'(w);
            d.cta_id = NCTA_WIDTH'(w);
            d.tmask = 4'(1 << w);
            d.op_type = INST_OP_BITS'(w);
            d.op_args = op_args_t'(64'h123456789abc0000 ^ (64'h1111 * (w + 1)));
            d.bytesel = BYTESEL_BITS'(w);
            d.rs1 = NUM_REGS_BITS'(2 + w);
            d.rs2 = NUM_REGS_BITS'(7 + w);
            d.rs3 = NUM_REGS_BITS'(20 + w);
            payload_expected[w] = expected_output(d);
            send_entry(d);
        end
        repeat (10) @(negedge clk);
        out_ready = 1;
        wait (payload_outputs == PER_ISSUE_WARPS);
        repeat (10) @(negedge clk);
        if (payload_seen != '1) $fatal(1, "Missing warp output");
        $display("PASS case=8 all_warps=%0d payload_and_backpressure=1", PER_ISSUE_WARPS);
    endtask

    initial begin
        for (int kind = 0; kind < 7; ++kind) run_case(kind);
        check_capacity;
        check_warps_and_payload;
        $display("ALL PASS integrated_fifo expect_ooo=%0d", `EXPECT_OOO);
        $finish;
    end
    initial begin
        #20000;
        $fatal(1, "Test timed out");
    end
endmodule
