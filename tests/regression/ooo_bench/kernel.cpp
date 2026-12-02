#include <vx_spawn2.h>
#include "common.h"

// Each step is one asm block so the compiler cannot reorder the shadow work
// relative to the loads; the order is exactly what the issue stage sees.

#define STREAM_SHADOW              \
  "addi %[c0], %[c0], 1\n\t"       \
  "addi %[c1], %[c1], 1\n\t"       \
  "addi %[c2], %[c2], 1\n\t"       \
  "addi %[c3], %[c3], 1\n\t"       \
  "addi %[c0], %[c0], 1\n\t"       \
  "addi %[c1], %[c1], 1\n\t"       \
  "addi %[c2], %[c2], 1\n\t"       \
  "addi %[c3], %[c3], 1\n\t"

#define STREAM_GROUP(V, A, P)      \
  "lw   %[" V "], 0(%[" P "])\n\t" \
  "add  %[" A "], %[" A "], %[" V "]\n\t" \
  STREAM_SHADOW

#define COMPUTE_GROUP(V, A)        \
  "addi %[" V "], x0, 1\n\t"       \
  "add  %[" A "], %[" A "], %[" V "]\n\t" \
  STREAM_SHADOW

#define CHASE_GROUP(V, A, P)       \
  "lw   %[" V "], 0(%[" P "])\n\t" \
  "add  %[" A "], %[" A "], %[" V "]\n\t" \
  "add  %[c0], %[c0], %[" V "]\n\t" \
  "add  %[c1], %[c1], %[" V "]\n\t" \
  "add  %[c2], %[c2], %[" V "]\n\t" \
  "add  %[c3], %[c3], %[" V "]\n\t" \
  "add  %[c0], %[c0], %[" V "]\n\t" \
  "add  %[c1], %[c1], %[" V "]\n\t" \
  "add  %[c2], %[c2], %[" V "]\n\t" \
  "add  %[c3], %[c3], %[" V "]\n\t"

#define ACC_OPERANDS                                              \
  [a0]"+r"(r.a0), [a1]"+r"(r.a1), [a2]"+r"(r.a2), [a3]"+r"(r.a3), \
  [c0]"+r"(r.c0), [c1]"+r"(r.c1), [c2]"+r"(r.c2), [c3]"+r"(r.c3)

struct results_t { uint32_t a0, a1, a2, a3, c0, c1, c2, c3; };

// One loop per mode, so the mode test never sits inside a loop body.
template <uint32_t MODE>
static inline __attribute__((always_inline))
void run(results_t& r, uint32_t base, uint32_t steps, uint32_t gs) {
  uint32_t v0, v1, v2, v3;
  uint32_t q = base;
  uint32_t p0 = base;
  for (uint32_t s = 0; s < steps; ++s) {
    if constexpr (MODE == MODE_CHASE) {
      asm volatile(
        CHASE_GROUP("v0", "a0", "q")
        CHASE_GROUP("v1", "a1", "v0")
        CHASE_GROUP("v2", "a2", "v1")
        CHASE_GROUP("v3", "a3", "v2")
        "mv   %[q], %[v3]\n\t"
        : [v0]"=&r"(v0), [v1]"=&r"(v1), [v2]"=&r"(v2), [v3]"=&r"(v3),
          [q]"+r"(q), ACC_OPERANDS
        :
        : "memory");
    } else if constexpr (MODE == NUM_MODES) {
      asm volatile(
        COMPUTE_GROUP("v0", "a0")
        COMPUTE_GROUP("v1", "a1")
        COMPUTE_GROUP("v2", "a2")
        COMPUTE_GROUP("v3", "a3")
        : [v0]"=&r"(v0), [v1]"=&r"(v1), [v2]"=&r"(v2), [v3]"=&r"(v3), ACC_OPERANDS
        :
        : "memory");
    } else {
      if constexpr (MODE == MODE_SYNC)
        __syncthreads();
      uint32_t p1 = p0 + gs, p2 = p1 + gs, p3 = p2 + gs;
      asm volatile(
        STREAM_GROUP("v0", "a0", "p0")
        STREAM_GROUP("v1", "a1", "p1")
        STREAM_GROUP("v2", "a2", "p2")
        STREAM_GROUP("v3", "a3", "p3")
        : [v0]"=&r"(v0), [v1]"=&r"(v1), [v2]"=&r"(v2), [v3]"=&r"(v3), ACC_OPERANDS
        : [p0]"r"(p0), [p1]"r"(p1), [p2]"r"(p2), [p3]"r"(p3)
        : "memory");
      p0 = p3 + gs;
    }
  }
}

__kernel void kernel_main(kernel_arg_t* __UNIFORM__ arg) {
  uint32_t gid = blockIdx.x * blockDim.x + threadIdx.x;
  uint32_t line = LINE_WORDS * sizeof(uint32_t);
  uint32_t gs = arg->num_points * line;
  uint32_t base = (uint32_t)arg->nodes_addr + gid * line;
  uint32_t steps = arg->steps;

  results_t r = {};
  switch (arg->mode) {
  case MODE_STREAM: run<MODE_STREAM>(r, base, steps, gs); break;
  case MODE_CHASE:  run<MODE_CHASE>(r, base, steps, gs); break;
  case MODE_SYNC:   run<MODE_SYNC>(r, base, steps, gs); break;
  default:
    if ((threadIdx.x / arg->num_threads) & 1)
      run<NUM_MODES>(r, base, steps * arg->compute_mult, gs); // compute-only warp
    else
      run<MODE_STREAM>(r, base, steps, gs);
    break;
  }

  uint32_t* dst = (uint32_t*)arg->dst_addr + gid * NUM_RESULTS;
  dst[0] = r.a0; dst[1] = r.a1; dst[2] = r.a2; dst[3] = r.a3;
  dst[4] = r.c0; dst[5] = r.c1; dst[6] = r.c2; dst[7] = r.c3;
}
