#include <iostream>
#include <unistd.h>
#include <string.h>
#include <vector>
#include <vortex2.h>
#include "common.h"

#define RT_CHECK(_expr)                                         \
   do {                                                         \
     int _ret = _expr;                                          \
     if (0 == _ret)                                             \
       break;                                                   \
     printf("Error: '%s' returned %d!\n", #_expr, (int)_ret);   \
     cleanup();                                                 \
     exit(-1);                                                  \
   } while (false)

///////////////////////////////////////////////////////////////////////////////

const char* kernel_file = "kernel.vxbin";

vx_device_h device = nullptr;
vx_buffer_h src_buffer = nullptr;
vx_buffer_h fsrc_buffer = nullptr;
vx_buffer_h dst_buffer = nullptr;
vx_buffer_h scratch_buffer = nullptr;
vx_queue_h  queue = nullptr;
vx_module_h module_ = nullptr;
vx_kernel_h kernel = nullptr;
kernel_arg_t kernel_arg = {};

static const char* result_names[NUM_RESULTS] = {
  "war_sum", "war_new", "waw_load", "waw_div", "raw_chain", "indep",
  "st_ld", "st_st_ld", "fence", "csr_order", "frm_rtz", "frm_rne",
  "fflags", "fcsr_waw_a", "fcsr_waw_b"
};

static void show_usage() {
   std::cout << "Vortex Test." << std::endl;
   std::cout << "Usage: [-k: kernel] [-h: help]" << std::endl;
}

static void parse_args(int argc, char **argv) {
  int c;
  while ((c = getopt(argc, argv, "k:h")) != -1) {
    switch (c) {
    case 'k':
      kernel_file = optarg;
      break;
    case 'h':
      show_usage();
      exit(0);
      break;
    default:
      show_usage();
      exit(-1);
    }
  }
}

void cleanup() {
  if (device) {
    if (src_buffer)     vx_buffer_release(src_buffer);
    if (fsrc_buffer)    vx_buffer_release(fsrc_buffer);
    if (dst_buffer)     vx_buffer_release(dst_buffer);
    if (scratch_buffer) vx_buffer_release(scratch_buffer);
    if (kernel)  vx_kernel_release(kernel);
    if (module_) vx_module_release(module_);
    if (queue)   vx_queue_release(queue);
    vx_device_dump_perf(device, stdout);
    vx_device_release(device);
  }
}

static int32_t src_value(uint32_t gid, uint32_t k) {
  return (int32_t)(gid * SRC_STRIDE + k + 1);
}

static void reference(uint32_t gid, int32_t* ref) {
  int32_t g = (int32_t)gid;
  int32_t s2 = src_value(gid, 2);
  ref[R_WAR_SUM]    = src_value(gid, 0) + g;
  ref[R_WAR_NEW]    = 999;
  ref[R_WAW_LOAD]   = 7;
  ref[R_WAW_DIV]    = 5;
  ref[R_RAW_CHAIN]  = (s2 + 1) * 2 + s2;
  ref[R_INDEP]      = (g + 7) * (g + 7);
  ref[R_ST_LD]      = src_value(gid, 3) + 5;
  ref[R_ST_ST_LD]   = g + 1000;
  ref[R_FENCE]      = src_value(gid, 5) + 1;
  ref[R_CSR_ORDER]  = 1;
  ref[R_FRM_RTZ]    = 0x3eaaaaaa;
  ref[R_FRM_RNE]    = 0x3eaaaaab;
  ref[R_FFLAGS]     = 0x1; // NX
  ref[R_FCSR_WAW_A] = 0x40800000; // 4.0f
  ref[R_FCSR_WAW_B] = 0x41100000; // 9.0f
}

int main(int argc, char *argv[]) {
  parse_args(argc, argv);

  std::cout << "open device connection" << std::endl;
  RT_CHECK(vx_device_open(0, &device));

  vx_queue_info_t qi = { sizeof(qi), nullptr, VX_QUEUE_PRIORITY_NORMAL, 0 };
  RT_CHECK(vx_queue_create(device, &qi, &queue));

  uint64_t num_cores, num_warps, num_threads;
  RT_CHECK(vx_device_query(device, VX_CAPS_NUM_CORES, &num_cores));
  RT_CHECK(vx_device_query(device, VX_CAPS_NUM_WARPS, &num_warps));
  RT_CHECK(vx_device_query(device, VX_CAPS_NUM_THREADS, &num_threads));

  uint32_t num_points = num_cores * num_warps * num_threads;
  std::cout << "number of points: " << num_points << std::endl;

  kernel_arg.num_points = num_points;

  uint32_t src_size     = num_points * SRC_STRIDE * sizeof(int32_t);
  uint32_t fsrc_size    = num_points * sizeof(float);
  uint32_t dst_size     = num_points * DST_STRIDE * sizeof(int32_t);
  uint32_t scratch_size = num_points * SCRATCH_STRIDE * sizeof(int32_t);

  std::cout << "allocate device memory" << std::endl;
  RT_CHECK(vx_buffer_create(device, src_size, VX_MEM_READ, &src_buffer));
  RT_CHECK(vx_buffer_address(src_buffer, &kernel_arg.src_addr));
  RT_CHECK(vx_buffer_create(device, fsrc_size, VX_MEM_READ, &fsrc_buffer));
  RT_CHECK(vx_buffer_address(fsrc_buffer, &kernel_arg.fsrc_addr));
  RT_CHECK(vx_buffer_create(device, dst_size, VX_MEM_READ_WRITE, &dst_buffer));
  RT_CHECK(vx_buffer_address(dst_buffer, &kernel_arg.dst_addr));
  RT_CHECK(vx_buffer_create(device, scratch_size, VX_MEM_READ_WRITE, &scratch_buffer));
  RT_CHECK(vx_buffer_address(scratch_buffer, &kernel_arg.scratch_addr));

  std::vector<int32_t> h_src(num_points * SRC_STRIDE);
  std::vector<float>   h_fsrc(num_points, 1.0f);
  std::vector<int32_t> h_dst(num_points * DST_STRIDE, -1);
  for (uint32_t g = 0; g < num_points; ++g) {
    for (uint32_t k = 0; k < SRC_STRIDE; ++k) {
      h_src[g * SRC_STRIDE + k] = src_value(g, k);
    }
  }

  std::cout << "upload source buffers" << std::endl;
  RT_CHECK(vx_enqueue_write(queue, src_buffer, 0, h_src.data(), src_size, 0, nullptr, nullptr));
  RT_CHECK(vx_enqueue_write(queue, fsrc_buffer, 0, h_fsrc.data(), fsrc_size, 0, nullptr, nullptr));
  RT_CHECK(vx_enqueue_write(queue, dst_buffer, 0, h_dst.data(), dst_size, 0, nullptr, nullptr));

  std::cout << "load kernel module" << std::endl;
  RT_CHECK(vx_module_load_file(device, kernel_file, &module_));
  RT_CHECK(vx_module_get_kernel(module_, "main", &kernel));

  std::cout << "launch kernel" << std::endl;
  vx_event_h launch_ev = nullptr, read_ev = nullptr;
  {
    uint32_t n = num_points;
    uint32_t grid_dim[1], block_dim[1];
    RT_CHECK(vx_device_max_occupancy_grid(device, 1, &n, grid_dim, block_dim));
    vx_launch_info_t li = {};
    li.struct_size  = sizeof(li);
    li.kernel       = kernel;
    li.args_host    = &kernel_arg;
    li.args_size    = sizeof(kernel_arg);
    li.ndim         = 1;
    li.grid_dim[0]  = grid_dim[0];
    li.block_dim[0] = block_dim[0];
    RT_CHECK(vx_enqueue_launch(queue, &li, 0, nullptr, &launch_ev));
  }

  std::cout << "download destination buffer" << std::endl;
  RT_CHECK(vx_enqueue_read(queue, h_dst.data(), dst_buffer, 0, dst_size, 1, &launch_ev, &read_ev));
  RT_CHECK(vx_event_wait_value(read_ev, 1, VX_TIMEOUT_INFINITE));
  vx_event_release(read_ev);
  vx_event_release(launch_ev);

  std::cout << "verify result" << std::endl;
  int errors = 0;
  for (uint32_t g = 0; g < num_points; ++g) {
    int32_t ref[NUM_RESULTS];
    reference(g, ref);
    for (uint32_t k = 0; k < NUM_RESULTS; ++k) {
      int32_t cur = h_dst[g * DST_STRIDE + k];
      if (cur != ref[k]) {
        if (errors < 100) {
          std::cout << "error: thread " << std::dec << g << " " << result_names[k]
                    << std::hex << ": actual 0x" << cur << ", expected 0x" << ref[k] << std::dec << std::endl;
        }
        ++errors;
      }
    }
  }

  std::cout << "cleanup" << std::endl;
  cleanup();

  if (errors != 0) {
    std::cout << "Found " << std::dec << errors << " errors!" << std::endl;
    std::cout << "FAILED!" << std::endl;
    return errors;
  }

  std::cout << "PASSED!" << std::endl;
  return 0;
}
