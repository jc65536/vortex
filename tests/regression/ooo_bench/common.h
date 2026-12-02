#ifndef _COMMON_H_
#define _COMMON_H_

#include <stdint.h>

// Loads per step; each is followed by its consumer and SHADOW_OPS other ops.
#define GROUPS      4
#define SHADOW_OPS  8
// One load per 64-byte line, so every load touches a new line.
#define LINE_WORDS  16
#define NUM_RESULTS 8

enum {
  MODE_STREAM = 0, // independent loads, independent shadow work
  MODE_CHASE,      // each load's address and shadow work depend on the last load
  MODE_SYNC,       // MODE_STREAM with a block barrier every step
  MODE_HETERO,     // even warps MODE_STREAM, odd warps memory-free ops for compute_mult x steps
  NUM_MODES
};

typedef struct {
  uint32_t mode;
  uint32_t steps;
  uint32_t compute_mult;
  uint32_t num_points;
  uint32_t num_threads;
  uint64_t nodes_addr;
  uint64_t dst_addr;
} kernel_arg_t;

#endif
