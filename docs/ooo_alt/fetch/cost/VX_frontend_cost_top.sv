// Cost boundary for the alt-fetch early-unlock experiment: VX_scheduler + VX_fetch
// (the two modules the change touches besides one AND gate in VX_decode), with
// every interface flattened to plain ports so sv2v/Yosys can take it as a top.
// Same wiring as VX_core: scheduler.schedule_if -> fetch; fetch <-> icache bus.

`include "VX_define.vh"

module VX_frontend_cost_top import VX_gpu_pkg::*; (
    input  wire clk,
    input  wire reset,

    // warp control (SFU -> scheduler)
    input  wire                   wc_wspawn_valid,
    input  wire                   wc_tmc_valid,
    input  wire                   wc_split_valid,
    input  wire                   wc_sjoin_valid,
    input  wire                   wc_bar_valid,
    input  wire                   wc_wsync_valid,
    input  wire [NW_WIDTH-1:0]    wc_wid,
    input  tmc_t                  wc_tmc,
    input  wspawn_t               wc_wspawn,
    input  split_t                wc_split,
    input  join_t                 wc_sjoin,
    input  barrier_t              wc_bar,
    input  wire [BAR_ADDR_W-1:0]  wc_bar_addr,
    output wire                   wc_bar_phase,
    output wire [`VX_CFG_NUM_WARPS-1:0] wc_warp_pending_alm_empty,
    input  wire [NW_WIDTH-1:0]    wc_dvstack_wid,
    output wire [DV_STACK_SIZEW-1:0] wc_dvstack_ptr,

    // branch resolution (ALU -> scheduler)
    input  wire [`VX_CFG_NUM_ALU_BLOCKS-1:0]               br_valid,
    input  wire [`VX_CFG_NUM_ALU_BLOCKS-1:0][NW_WIDTH-1:0] br_wid,
    input  wire [`VX_CFG_NUM_ALU_BLOCKS-1:0]               br_taken,
    input  wire [`VX_CFG_NUM_ALU_BLOCKS-1:0][PC_BITS-1:0]  br_dest,
    input  wire [`VX_CFG_NUM_ALU_BLOCKS-1:0]               br_is_trap,
    input  wire [`VX_CFG_NUM_ALU_BLOCKS-1:0]               br_is_mret,
    input  wire [`VX_CFG_NUM_ALU_BLOCKS-1:0][3:0]          br_trap_cause,

    // decode -> scheduler
    input  wire                   ds_valid,
    input  wire                   ds_unlock,
    input  wire [NW_WIDTH-1:0]    ds_wid,

    // issue / commit -> scheduler
    input  wire [`VX_CFG_ISSUE_WIDTH-1:0]                   is_valid,
    input  wire [`VX_CFG_ISSUE_WIDTH-1:0][ISSUE_WIS_W-1:0]  is_wis,
    input  wire [`VX_CFG_NUM_WARPS-1:0] cs_committed_warps,

    // KMU
    input  wire                   kmu_valid,
    input  wire                   kmu_kind,
    input  wire                   kmu_eop,
    input  wire [KMU_DEST_W-1:0]  kmu_dest,
    input  wire [KMU_DATAW-1:0]   kmu_data,
    output wire                   kmu_ready,

    // CSR side
    output wire [PERF_CTR_BITS-1:0] csr_cycles,
    output wire [PERF_CTR_BITS-1:0] csr_instret,
    output wire [`VX_CFG_NUM_WARPS-1:0] csr_active_warps,
    output wire [`VX_CFG_NUM_WARPS-1:0][`VX_CFG_NUM_THREADS-1:0] csr_thread_masks,
    output wire [`VX_CFG_MEM_ADDR_WIDTH-1:0] csr_mscratch,
    output cta_csrs_t             csr_cta_csrs,
    output cta_lane_t [`VX_CFG_NUM_THREADS-1:0] csr_cta_lane,
    output wire [`VX_CFG_XLEN-1:0] csr_mstatus,
    output wire [`VX_CFG_XLEN-1:0] csr_mtvec,
    output wire [`VX_CFG_XLEN-1:0] csr_mepc,
    output wire [`VX_CFG_XLEN-1:0] csr_mcause,
    output wire [`VX_CFG_XLEN-1:0] csr_mtval,
    input  wire [NW_WIDTH-1:0]    csr_rd_wid,
    input  wire [NCTA_WIDTH-1:0]  csr_rd_cta_id,
    input  wire                   csr_wr_valid,
    input  wire [NW_WIDTH-1:0]    csr_wr_wid,
    input  wire [`VX_CFG_MEM_ADDR_WIDTH-1:0] csr_wr_data,
    input  wire [NUM_TRAP_CSRS-1:0] csr_trap_wr_valid,
    input  wire [`VX_CFG_XLEN-1:0] csr_trap_wr_data,

    // global barrier bus
    output wire                   gbar_req_valid,
    output gbar_req_t             gbar_req_data,
    input  wire                   gbar_req_ready,
    input  wire                   gbar_rsp_valid,
    input  gbar_rsp_t             gbar_rsp_data,
    output wire                   gbar_rsp_ready,

    // icache bus
    output wire                   ic_req_valid,
    output wire [ICACHE_ADDR_WIDTH-1:0] ic_req_addr,
    output wire [ICACHE_FETCH_TAG_WIDTH-1:0] ic_req_tag,
    input  wire                   ic_req_ready,
    input  wire                   ic_rsp_valid,
    input  wire [31:0]            ic_rsp_data,
    input  wire [ICACHE_FETCH_TAG_WIDTH-1:0] ic_rsp_tag,
    output wire                   ic_rsp_ready,

    // fetch -> decode
    output wire                   f_valid,
    output fetch_t                f_data,
    input  wire                   f_ready,
    input  wire [`VX_CFG_NUM_WARPS-1:0] f_ibuf_pop,

    output wire                   busy
);
    VX_warp_ctl_if      warp_ctl_if();
    VX_branch_ctl_if    branch_ctl_if[`VX_CFG_NUM_ALU_BLOCKS]();
    VX_decode_sched_if  decode_sched_if();
    VX_issue_sched_if   issue_sched_if[`VX_CFG_ISSUE_WIDTH]();
    VX_commit_sched_if  commit_sched_if();
    VX_kmu_bus_if       kmu_bus_if();
    VX_schedule_if      schedule_if();
    VX_sched_csr_if     sched_csr_if();
    VX_gbar_bus_if      gbar_bus_if();
    VX_fetch_if         fetch_if();
    VX_mem_bus_if #(
        .DATA_SIZE (ICACHE_WORD_SIZE),
        .TAG_WIDTH (ICACHE_FETCH_TAG_WIDTH)
    ) icache_bus_if();

    assign warp_ctl_if.wspawn_valid = wc_wspawn_valid;
    assign warp_ctl_if.tmc_valid    = wc_tmc_valid;
    assign warp_ctl_if.split_valid  = wc_split_valid;
    assign warp_ctl_if.sjoin_valid  = wc_sjoin_valid;
    assign warp_ctl_if.bar_valid    = wc_bar_valid;
    assign warp_ctl_if.wsync_valid  = wc_wsync_valid;
    assign warp_ctl_if.wid          = wc_wid;
    assign warp_ctl_if.tmc          = wc_tmc;
    assign warp_ctl_if.wspawn       = wc_wspawn;
    assign warp_ctl_if.split        = wc_split;
    assign warp_ctl_if.sjoin        = wc_sjoin;
    assign warp_ctl_if.bar          = wc_bar;
    assign warp_ctl_if.bar_addr     = wc_bar_addr;
    assign warp_ctl_if.dvstack_wid  = wc_dvstack_wid;
    assign wc_bar_phase              = warp_ctl_if.bar_phase;
    assign wc_warp_pending_alm_empty = warp_ctl_if.warp_pending_alm_empty;
    assign wc_dvstack_ptr            = warp_ctl_if.dvstack_ptr;

    for (genvar i = 0; i < `VX_CFG_NUM_ALU_BLOCKS; ++i) begin : g_br
        assign branch_ctl_if[i].valid      = br_valid[i];
        assign branch_ctl_if[i].wid        = br_wid[i];
        assign branch_ctl_if[i].taken      = br_taken[i];
        assign branch_ctl_if[i].dest       = br_dest[i];
        assign branch_ctl_if[i].is_trap    = br_is_trap[i];
        assign branch_ctl_if[i].is_mret    = br_is_mret[i];
        assign branch_ctl_if[i].trap_cause = br_trap_cause[i];
    end

    assign decode_sched_if.valid  = ds_valid;
    assign decode_sched_if.unlock = ds_unlock;
    assign decode_sched_if.wid    = ds_wid;

    for (genvar i = 0; i < `VX_CFG_ISSUE_WIDTH; ++i) begin : g_is
        assign issue_sched_if[i].valid = is_valid[i];
        assign issue_sched_if[i].wis   = is_wis[i];
    end
    assign commit_sched_if.committed_warps = cs_committed_warps;

    assign kmu_bus_if.valid = kmu_valid;
    assign kmu_bus_if.kind  = kmu_kind;
    assign kmu_bus_if.eop   = kmu_eop;
    assign kmu_bus_if.dest  = kmu_dest;
    assign kmu_bus_if.data  = kmu_data;
    assign kmu_ready        = kmu_bus_if.ready;

    assign csr_cycles       = sched_csr_if.cycles;
    assign csr_instret      = sched_csr_if.instret;
    assign csr_active_warps = sched_csr_if.active_warps;
    assign csr_thread_masks = sched_csr_if.thread_masks;
    assign csr_mscratch     = sched_csr_if.mscratch;
    assign csr_cta_csrs     = sched_csr_if.cta_csrs;
    assign csr_cta_lane     = sched_csr_if.cta_lane;
    assign csr_mstatus      = sched_csr_if.csr_mstatus;
    assign csr_mtvec        = sched_csr_if.csr_mtvec;
    assign csr_mepc         = sched_csr_if.csr_mepc;
    assign csr_mcause       = sched_csr_if.csr_mcause;
    assign csr_mtval        = sched_csr_if.csr_mtval;
    assign sched_csr_if.csr_rd_wid        = csr_rd_wid;
    assign sched_csr_if.csr_rd_cta_id     = csr_rd_cta_id;
    assign sched_csr_if.csr_wr_valid      = csr_wr_valid;
    assign sched_csr_if.csr_wr_wid        = csr_wr_wid;
    assign sched_csr_if.csr_wr_data       = csr_wr_data;
    assign sched_csr_if.trap_csr_wr_valid = csr_trap_wr_valid;
    assign sched_csr_if.trap_csr_wr_data  = csr_trap_wr_data;

    assign gbar_req_valid        = gbar_bus_if.req_valid;
    assign gbar_req_data         = gbar_bus_if.req_data;
    assign gbar_bus_if.req_ready = gbar_req_ready;
    assign gbar_bus_if.rsp_valid = gbar_rsp_valid;
    assign gbar_bus_if.rsp_data  = gbar_rsp_data;
    assign gbar_rsp_ready        = gbar_bus_if.rsp_ready;

    assign ic_req_valid = icache_bus_if.req_valid;
    assign ic_req_addr  = icache_bus_if.req_data.addr;
    assign ic_req_tag   = icache_bus_if.req_data.tag;
    assign icache_bus_if.req_ready = ic_req_ready;
    assign icache_bus_if.rsp_valid = ic_rsp_valid;
    assign icache_bus_if.rsp_data.data = ic_rsp_data;
    assign icache_bus_if.rsp_data.tag  = ic_rsp_tag;
    assign ic_rsp_ready = icache_bus_if.rsp_ready;

    assign f_valid = fetch_if.valid;
    assign f_data  = fetch_if.data;
    assign fetch_if.ready    = f_ready;
    assign fetch_if.ibuf_pop = f_ibuf_pop;

    VX_scheduler #(
        .INSTANCE_ID ("sched"),
        .CORE_ID (0)
    ) scheduler (
        .clk            (clk),
        .reset          (reset),
        .warp_ctl_if    (warp_ctl_if),
        .branch_ctl_if  (branch_ctl_if),
        .decode_sched_if(decode_sched_if),
        .issue_sched_if (issue_sched_if),
        .commit_sched_if(commit_sched_if),
        .kmu_bus_if     (kmu_bus_if),
        .schedule_if    (schedule_if),
        .sched_csr_if   (sched_csr_if),
        .gbar_bus_if    (gbar_bus_if),
        .busy           (busy)
    );

    VX_fetch #(
        .INSTANCE_ID ("fetch")
    ) fetch (
        .clk            (clk),
        .reset          (reset),
        .icache_bus_if  (icache_bus_if),
        .schedule_if    (schedule_if),
        .fetch_if       (fetch_if)
    );

endmodule
