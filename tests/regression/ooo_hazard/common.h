#ifndef _COMMON_H_
#define _COMMON_H_

// Words per thread in each buffer.
#define SRC_STRIDE     16
#define DST_STRIDE     16
#define SCRATCH_STRIDE 4

enum {
  R_WAR_SUM = 0,  // older reader blocked on a load, younger writer of its source
  R_WAR_NEW,
  R_WAW_LOAD,     // younger write lands after a load-dependent write
  R_WAW_DIV,      // younger write lands after a long-latency divide
  R_RAW_CHAIN,
  R_INDEP,        // independent chain that may pass the blocked load
  R_ST_LD,        // load after a dependent store to the same address
  R_ST_ST_LD,     // two stores then a load, same address
  R_FENCE,
  R_CSR_ORDER,    // instret read after older work is monotonic
  R_FRM_RTZ,      // fdiv under a CSR-set rounding mode
  R_FRM_RNE,
  R_FFLAGS,
  R_FCSR_WAW_A,   // FP ops that both write fflags
  R_FCSR_WAW_B,
  NUM_RESULTS
};

typedef struct {
  uint32_t num_points;
  uint64_t src_addr;
  uint64_t fsrc_addr;
  uint64_t dst_addr;
  uint64_t scratch_addr;
} kernel_arg_t;

#endif
