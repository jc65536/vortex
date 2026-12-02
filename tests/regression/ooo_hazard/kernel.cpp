#include <vx_spawn2.h>
#include "common.h"

// Each block starts with a long-latency producer (a load or a divide) and
// follows it with instructions that an out-of-order issue window could move
// ahead of a blocked consumer. Results must match in-order execution.
__kernel void kernel_main(kernel_arg_t* __UNIFORM__ arg) {
  uint32_t gid = blockIdx.x * blockDim.x + threadIdx.x;
  if (gid >= arg->num_points)
    return;

  int32_t* src = (int32_t*)arg->src_addr + gid * SRC_STRIDE;
  float*   fsrc = (float*)arg->fsrc_addr + gid;
  int32_t* dst = (int32_t*)arg->dst_addr + gid * DST_STRIDE;
  int32_t* scr = (int32_t*)arg->scratch_addr + gid * SCRATCH_STRIDE;
  int32_t a, b, c;

  // WAR: the add reads t2 while blocked on t0; the younger addi rewrites t2.
  asm volatile(
    "mv   t2, %[g]\n\t"
    "lw   t0, 0(%[p])\n\t"
    "add  %[a], t0, t2\n\t"
    "addi t2, x0, 999\n\t"
    "mv   %[b], t2\n\t"
    : [a]"=&r"(a), [b]"=&r"(b) : [p]"r"(src), [g]"r"(gid) : "t0", "t2", "memory");
  dst[R_WAR_SUM] = a;
  dst[R_WAR_NEW] = b;

  // WAW behind a load-dependent write.
  asm volatile(
    "lw   t0, 4(%[p])\n\t"
    "add  t1, t0, t0\n\t"
    "addi t1, x0, 7\n\t"
    "mv   %[a], t1\n\t"
    : [a]"=&r"(a) : [p]"r"(src) : "t0", "t1", "memory");
  dst[R_WAW_LOAD] = a;

  // WAW behind a divide.
  asm volatile(
    "addi t2, x0, 3\n\t"
    "div  t1, %[g], t2\n\t"
    "addi t1, x0, 5\n\t"
    "mv   %[a], t1\n\t"
    : [a]"=&r"(a) : [g]"r"(gid + 100) : "t1", "t2");
  dst[R_WAW_DIV] = a;

  // RAW chain on a load, interleaved with an independent chain.
  asm volatile(
    "lw   t0, 8(%[p])\n\t"
    "addi t3, %[g], 3\n\t"
    "addi t1, t0, 1\n\t"
    "addi t3, t3, 4\n\t"
    "slli t1, t1, 1\n\t"
    "mul  t3, t3, t3\n\t"
    "add  t1, t1, t0\n\t"
    "mv   %[a], t1\n\t"
    "mv   %[b], t3\n\t"
    : [a]"=&r"(a), [b]"=&r"(b) : [p]"r"(src), [g]"r"(gid) : "t0", "t1", "t3", "memory");
  dst[R_RAW_CHAIN] = a;
  dst[R_INDEP] = b;

  // Store of load-dependent data, then a load of the same address.
  asm volatile(
    "lw   t0, 12(%[p])\n\t"
    "addi t0, t0, 5\n\t"
    "sw   t0, 0(%[q])\n\t"
    "lw   %[a], 0(%[q])\n\t"
    : [a]"=&r"(a) : [p]"r"(src), [q]"r"(scr + 0) : "t0", "memory");
  dst[R_ST_LD] = a;

  // A late store, a store whose data is ready early, then a load.
  asm volatile(
    "lw   t0, 16(%[p])\n\t"
    "sw   t0, 0(%[q])\n\t"
    "addi t1, %[g], 1000\n\t"
    "sw   t1, 0(%[q])\n\t"
    "lw   %[a], 0(%[q])\n\t"
    : [a]"=&r"(a) : [p]"r"(src), [q]"r"(scr + 1), [g]"r"(gid) : "t0", "t1", "memory");
  dst[R_ST_ST_LD] = a;

  // Fence between a store and a load, with ALU work behind the fence.
  asm volatile(
    "lw    t0, 20(%[p])\n\t"
    "sw    t0, 0(%[q])\n\t"
    "fence\n\t"
    "addi  t1, x0, 1\n\t"
    "lw    %[a], 0(%[q])\n\t"
    "add   %[a], %[a], t1\n\t"
    : [a]"=&r"(a) : [p]"r"(src), [q]"r"(scr + 2) : "t0", "t1", "memory");
  dst[R_FENCE] = a;

  // CSR reads observe program order.
  asm volatile(
    "csrr  t0, minstret\n\t"
    "lw    t1, 24(%[p])\n\t"
    "add   t1, t1, t1\n\t"
    "csrr  t2, minstret\n\t"
    "sltu  %[a], t0, t2\n\t"
    : [a]"=&r"(a) : [p]"r"(src) : "t0", "t1", "t2", "memory");
  dst[R_CSR_ORDER] = a;

  // Rounding-mode writes order against the FP ops around them. The FPU reads
  // frm at execute, so the restore waits on the first quotient's consumer.
  float three = 3.0f;
  asm volatile(
    "csrw   fflags, x0\n\t"
    "csrwi  frm, 1\n\t"
    "flw    ft0, 0(%[fp])\n\t"
    "fdiv.s ft1, ft0, %[f3]\n\t"
    "fmv.x.w %[a], ft1\n\t"
    "csrwi  frm, 0\n\t"
    "fdiv.s ft2, ft0, %[f3]\n\t"
    "fmv.x.w %[b], ft2\n\t"
    "csrr   %[c], fflags\n\t"
    : [a]"=&r"(a), [b]"=&r"(b), [c]"=&r"(c) : [fp]"r"(fsrc), [f3]"f"(three) : "ft0", "ft1", "ft2", "memory");
  dst[R_FRM_RTZ] = a;
  dst[R_FRM_RNE] = b;
  dst[R_FFLAGS]  = c;

  // Two FP ops that both write fflags; the younger one is otherwise ready.
  asm volatile(
    "flw    ft0, 0(%[fp])\n\t"
    "fadd.s ft3, ft0, %[f3]\n\t"
    "fmul.s ft4, %[f3], %[f3]\n\t"
    "fmv.x.w %[a], ft3\n\t"
    "fmv.x.w %[b], ft4\n\t"
    : [a]"=&r"(a), [b]"=&r"(b) : [fp]"r"(fsrc), [f3]"f"(three) : "ft0", "ft3", "ft4", "memory");
  dst[R_FCSR_WAW_A] = a;
  dst[R_FCSR_WAW_B] = b;
}
