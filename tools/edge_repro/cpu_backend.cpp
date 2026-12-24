#include "rsx_d3d12_edge_gpu.h"

// Standalone replay validates CPU output without creating a D3D12 device.
extern "C" int rsx_d3d12_edge_gpu_is_ready(void) { return 0; }
extern "C" int rsx_d3d12_edge_gpu_submit(const EdgeGpuJobDesc*, const EdgeGpuChunk*,
                                         uint32_t, uint32_t*, uint32_t*) { return 0; }
extern "C" void rsx_d3d12_backend_ignore_main_rt_sync_label(uint32_t) {}
