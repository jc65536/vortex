#include <iostream>
#include <unistd.h>
#include <stdlib.h>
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
uint32_t mode  = MODE_STREAM;
uint32_t steps = 64;
uint32_t compute_mult = 2;

vx_device_h device = nullptr;
vx_buffer_h nodes_buffer = nullptr;
vx_buffer_h dst_buffer = nullptr;
vx_queue_h  queue = nullptr;
vx_module_h module_ = nullptr;
vx_kernel_h kernel = nullptr;
kernel_arg_t kernel_arg = {};

static const char* mode_names[NUM_MODES] = { "stream", "chase", "sync", "hetero" };

static void show_usage() {
   std::cout << "Vortex OoO issue-window benchmark." << std::endl;
   std::cout << "Usage: [-m mode: 0=stream 1=chase 2=sync 3=hetero] [-s steps] [-c hetero compute-warp step multiplier] [-k kernel] [-h]" << std::endl;
}

static void parse_args(int argc, char **argv) {
  int c;
  while ((c = getopt(argc, argv, "m:s:c:k:h")) != -1) {
    switch (c) {
    case 'm': mode = atoi(optarg); break;
    case 's': steps = atoi(optarg); break;
    case 'c': compute_mult = atoi(optarg); break;
    case 'k': kernel_file = optarg; break;
    case 'h': show_usage(); exit(0);
    default:  show_usage(); exit(-1);
    }
  }
  if (mode >= NUM_MODES || steps == 0) {
    show_usage();
    exit(-1);
  }
}

void cleanup() {
  if (device) {
    if (nodes_buffer) vx_buffer_release(nodes_buffer);
    if (dst_buffer)   vx_buffer_release(dst_buffer);
    if (kernel)  vx_kernel_release(kernel);
    if (module_) vx_module_release(module_);
    if (queue)   vx_queue_release(queue);
    vx_device_dump_perf(device, stdout);
    vx_device_release(device);
  }
}

int main(int argc, char *argv[]) {
  parse_args(argc, argv);

  RT_CHECK(vx_device_open(0, &device));
  vx_queue_info_t qi = { sizeof(qi), nullptr, VX_QUEUE_PRIORITY_NORMAL, 0 };
  RT_CHECK(vx_queue_create(device, &qi, &queue));

  uint64_t num_warps, num_threads;
  RT_CHECK(vx_device_query(device, VX_CAPS_NUM_WARPS, &num_warps));
  RT_CHECK(vx_device_query(device, VX_CAPS_NUM_THREADS, &num_threads));

  // One block filling every warp of one core, so a block barrier syncs them all.
  uint32_t P = num_warps * num_threads;
  uint32_t line = LINE_WORDS * sizeof(uint32_t);
  uint32_t num_nodes = steps * GROUPS * P;
  std::cout << "mode=" << mode_names[mode] << " steps=" << steps << " warps=" << num_warps
            << " threads=" << num_threads << " footprint=" << (num_nodes * line) / 1024 << "KB" << std::endl;

  kernel_arg.mode        = mode;
  kernel_arg.steps       = steps;
  kernel_arg.compute_mult = compute_mult;
  kernel_arg.num_points  = P;
  kernel_arg.num_threads = num_threads;

  uint32_t nodes_size = num_nodes * line;
  uint32_t dst_size   = P * NUM_RESULTS * sizeof(uint32_t);
  RT_CHECK(vx_buffer_create(device, nodes_size, VX_MEM_READ, &nodes_buffer));
  RT_CHECK(vx_buffer_address(nodes_buffer, &kernel_arg.nodes_addr));
  RT_CHECK(vx_buffer_create(device, dst_size, VX_MEM_READ_WRITE, &dst_buffer));
  RT_CHECK(vx_buffer_address(dst_buffer, &kernel_arg.dst_addr));

  // Node k of thread g sits at line (k * P + g); its first word points to node k+1.
  uint32_t base = (uint32_t)kernel_arg.nodes_addr;
  auto node_addr = [&](uint32_t k, uint32_t g) { return base + (k * P + g) * line; };
  std::vector<uint32_t> h_nodes(num_nodes * LINE_WORDS, 0);
  for (uint32_t k = 0; k < steps * GROUPS; ++k) {
    for (uint32_t g = 0; g < P; ++g) {
      uint32_t next = (k + 1 < steps * GROUPS) ? (k + 1) : k;
      h_nodes[(k * P + g) * LINE_WORDS] = node_addr(next, g);
    }
  }
  RT_CHECK(vx_enqueue_write(queue, nodes_buffer, 0, h_nodes.data(), nodes_size, 0, nullptr, nullptr));

  RT_CHECK(vx_module_load_file(device, kernel_file, &module_));
  RT_CHECK(vx_module_get_kernel(module_, "main", &kernel));

  vx_event_h launch_ev = nullptr, read_ev = nullptr;
  vx_launch_info_t li = {};
  li.struct_size  = sizeof(li);
  li.kernel       = kernel;
  li.args_host    = &kernel_arg;
  li.args_size    = sizeof(kernel_arg);
  li.ndim         = 1;
  li.grid_dim[0]  = 1;
  li.block_dim[0] = P;
  RT_CHECK(vx_enqueue_launch(queue, &li, 0, nullptr, &launch_ev));

  std::vector<uint32_t> h_dst(P * NUM_RESULTS, 0);
  RT_CHECK(vx_enqueue_read(queue, h_dst.data(), dst_buffer, 0, dst_size, 1, &launch_ev, &read_ev));
  RT_CHECK(vx_event_wait_value(read_ev, 1, VX_TIMEOUT_INFINITE));
  vx_event_release(read_ev);
  vx_event_release(launch_ev);

  int errors = 0;
  for (uint32_t g = 0; g < P; ++g) {
    bool compute = (mode == MODE_HETERO) && ((g / num_threads) & 1);
    uint32_t ref[NUM_RESULTS] = {};
    uint32_t nsteps = compute ? steps * compute_mult : steps;
    for (uint32_t s = 0; s < nsteps; ++s) {
      for (uint32_t j = 0; j < GROUPS; ++j) {
        uint32_t v = compute ? 1 : node_addr(s * GROUPS + j + 1 < steps * GROUPS ? s * GROUPS + j + 1 : s * GROUPS + j, g);
        ref[j] += v;
        for (uint32_t c = 0; c < 4; ++c)
          ref[4 + c] += (mode == MODE_CHASE) ? 2 * v : 2;
      }
    }
    for (uint32_t r = 0; r < NUM_RESULTS; ++r) {
      uint32_t cur = h_dst[g * NUM_RESULTS + r];
      if (cur != ref[r]) {
        if (errors < 20)
          std::cout << "error: thread " << g << " result " << r << ": actual 0x" << std::hex
                    << cur << ", expected 0x" << ref[r] << std::dec << std::endl;
        ++errors;
      }
    }
  }

  cleanup();

  if (errors != 0) {
    std::cout << "Found " << errors << " errors!" << std::endl;
    std::cout << "FAILED!" << std::endl;
    return errors;
  }
  std::cout << "PASSED!" << std::endl;
  return 0;
}
