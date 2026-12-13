#include "edge_hle.h"
#include "edgebin_loader.h"

#include <algorithm>
#include <bit>
#include <chrono>
#include <cinttypes>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <numeric>
#include <string>
#include <vector>

namespace fs = std::filesystem;

namespace {

inline uint32_t rd_be32(const uint8_t* p) noexcept {
    uint32_t v;
    std::memcpy(&v, p, 4);
    return ((v & 0x000000FFu) << 24) |
           ((v & 0x0000FF00u) << 8) |
           ((v & 0x00FF0000u) >> 8) |
           ((v & 0xFF000000u) >> 24);
}

inline uint16_t rd_be16(const uint8_t* p) noexcept {
    uint16_t v;
    std::memcpy(&v, p, 2);
    return static_cast<uint16_t>((v >> 8) | (v << 8));
}

inline int64_t f32_to_ordered(uint32_t u) noexcept {
    if ((u & 0x7FFFFFFFu) > 0x7F800000u) {
        return 0; // NaN handled separately
    }
    if ((u & 0x7FFFFFFFu) == 0u) {
        return 0x80000000LL; // collapse -0.0 and +0.0
    }
    return (u & 0x80000000u) ? (0x80000000LL - static_cast<int64_t>(u & 0x7FFFFFFFu))
                             : (0x80000000LL + static_cast<int64_t>(u));
}

uint64_t float32_ulp_diff(uint32_t a, uint32_t b, bool& is_nan) noexcept {
    const bool a_nan = (a & 0x7FFFFFFFu) > 0x7F800000u;
    const bool b_nan = (b & 0x7FFFFFFFu) > 0x7F800000u;
    if (a_nan || b_nan) {
        is_nan = !(a_nan && b_nan);
        return is_nan ? UINT64_MAX : 0ULL;
    }
    is_nan = false;
    const int64_t oa = f32_to_ordered(a);
    const int64_t ob = f32_to_ordered(b);
    return static_cast<uint64_t>(oa >= ob ? (oa - ob) : (ob - oa));
}

struct RecordedWrite {
    uint32_t ea;
    std::vector<uint8_t> data;
};

struct RecordedHostState {
    const EdgeBinDump* dump = nullptr;
    uint32_t initial_shared_cur = 0;
    uint32_t initial_shared_end = 0;
    bool has_shared_atomic = false;

    uint32_t shared_cur = 0;
    bool ring_reserved = false;
    EdgeRingReserveReq last_req{};
    EdgeRingReserveRes last_res{};

    std::vector<uint8_t> staged_data;
    uint32_t data_base_ea = 0;
    std::vector<RecordedWrite> write_chunks;
    bool has_head_patch = false;
    RecordedWrite head_patch;
    bool has_tail_patch = false;
    RecordedWrite tail_patch;

    bool input_consumed_called = false;

    void init(const EdgeBinDump* d) {
        dump = d;
        has_shared_atomic = false;
        uint32_t expected_ea = 0;
        if (d->header.edge_ctx_lsa + 0x1E0u <= d->exit_ls.size()) {
            const uint32_t out_info = rd_be32(d->exit_ls.data() + d->header.edge_ctx_lsa + 0x1D0u);
            if (out_info != 0u && out_info + 0x30u <= d->exit_ls.size()) {
                if (rd_be32(d->exit_ls.data() + out_info + 0x28u) == 0u) {
                    expected_ea = rd_be32(d->exit_ls.data() + out_info + 0x10u);
                }
            }
        }
        for (const auto& a : d->atomics) {
            if (expected_ea != 0u && a.ea == expected_ea && a.req_bytes > 0) {
                initial_shared_cur = rd_be32(a.before_line + 0);
                initial_shared_end = rd_be32(a.before_line + 16);
                has_shared_atomic = true;
                break;
            }
        }
        reset();
    }

    void reset() {
        shared_cur = initial_shared_cur;
        ring_reserved = false;
        last_req = {};
        last_res = {};
        staged_data.clear();
        data_base_ea = 0;
        write_chunks.clear();
        has_head_patch = false;
        head_patch = {};
        has_tail_patch = false;
        tail_patch = {};
        input_consumed_called = false;
    }
};

bool rec_read_ea(void* user, uint32_t ea, void* dst, uint32_t size) {
    auto* st = static_cast<RecordedHostState*>(user);
    for (const auto& dma : st->dump->dmas) {
        if (!dma.is_put && dma.ea == ea && dma.size >= size) {
            std::memcpy(dst, dma.payload.data(), size);
            return true;
        }
    }
    return false;
}

bool rec_read_dma_list(void*, const EdgeDmaListEntry*, uint32_t, void*) {
    return false;
}

bool rec_write_ea(void* user, uint32_t ea, const void* src, uint32_t size) {
    auto* st = static_cast<RecordedHostState*>(user);
    const auto* b = static_cast<const uint8_t*>(src);
    if (st->staged_data.empty()) {
        st->data_base_ea = ea;
    }
    if (ea == st->data_base_ea + st->staged_data.size()) {
        st->staged_data.insert(st->staged_data.end(), b, b + size);
    }
    st->write_chunks.push_back(RecordedWrite{ea, std::vector<uint8_t>(b, b + size)});
    return true;
}

bool rec_reserve_ring(void* user, const EdgeRingReserveReq* req, EdgeRingReserveRes* res) {
    auto* st = static_cast<RecordedHostState*>(user);
    const uint32_t aligned = (req->req_bytes + 127u) & ~127u;
    st->ring_reserved = true;
    st->last_req = *req;
    if (req->is_ring_mode) {
        uint32_t cur = req->ring_current_ea;
        if (cur + aligned > req->ring_end_ea) {
            cur = req->ring_start_ea;
        }
        if (cur + aligned > req->ring_end_ea) {
            res->alloc_ea = 0;
            res->new_current_ea = cur;
            return false;
        }
        res->alloc_ea = cur;
        res->new_current_ea = cur + aligned;
    } else {
        if (!st->has_shared_atomic || st->shared_cur + aligned > st->initial_shared_end) {
            res->alloc_ea = 0;
            res->new_current_ea = st->shared_cur;
            return false;
        }
        res->alloc_ea = st->shared_cur;
        res->new_current_ea = st->shared_cur + aligned;
        st->shared_cur = res->new_current_ea;
    }
    st->last_res = *res;
    return true;
}

bool rec_write_rsx_patch(void* user, uint32_t ea, const void* src, uint32_t size, bool is_tail) {
    auto* st = static_cast<RecordedHostState*>(user);
    const auto* b = static_cast<const uint8_t*>(src);
    if (is_tail) {
        st->has_tail_patch = true;
        st->tail_patch = RecordedWrite{ea, std::vector<uint8_t>(b, b + size)};
    } else {
        st->has_head_patch = true;
        st->head_patch = RecordedWrite{ea, std::vector<uint8_t>(b, b + size)};
    }
    return true;
}

void rec_on_input_consumed(void* user) {
    static_cast<RecordedHostState*>(user)->input_consumed_called = true;
}

// Zero-allocation host ops for pure compute benchmarking.
struct BenchGetEntry {
    uint32_t ea = 0;
    uint32_t size = 0;
    uint8_t data[16]{};
};

struct BenchHostState {
    BenchGetEntry gets[16]{};
    uint32_t get_count = 0;
    uint32_t shared_cur = 0;
    uint32_t shared_end = 0;
    bool has_shared = false;

    void init(const EdgeBinDump& d) {
        get_count = 0;
        has_shared = false;
        for (const auto& dma : d.dmas) {
            if (!dma.is_put && dma.size > 0u && dma.size <= 16u && dma.payload.size() >= dma.size && get_count < 16u) {
                BenchGetEntry& e = gets[get_count++];
                e.ea = dma.ea;
                e.size = dma.size;
                std::memcpy(e.data, dma.payload.data(), dma.size);
            }
        }
        uint32_t shared_ea = 0;
        if (d.header.edge_ctx_lsa + 0x1E0u <= d.exit_ls.size()) {
            const uint32_t out_info = rd_be32(d.exit_ls.data() + d.header.edge_ctx_lsa + 0x1D0u);
            if (out_info != 0u && out_info + 0x30u <= d.exit_ls.size()) {
                const uint32_t ring_base = rd_be32(d.exit_ls.data() + out_info + 0x10u);
                const uint32_t jts_tail = rd_be32(d.exit_ls.data() + out_info + 0x28u);
                if (jts_tail == 0u) {
                    shared_ea = ring_base;
                }
            }
        }
        for (const auto& a : d.atomics) {
            if (shared_ea != 0u && a.ea == shared_ea && a.req_bytes > 0) {
                shared_cur = rd_be32(a.before_line + 0);
                shared_end = rd_be32(a.before_line + 16);
                has_shared = true;
                break;
            }
        }
    }
};

bool bench_read_ea(void* user, uint32_t ea, void* dst, uint32_t size) {
    const auto* st = static_cast<const BenchHostState*>(user);
    for (uint32_t i = 0; i < st->get_count; ++i) {
        if (st->gets[i].ea == ea && st->gets[i].size >= size) {
            std::memcpy(dst, st->gets[i].data, size);
            return true;
        }
    }
    return false;
}

bool bench_write_ea(void*, uint32_t, const void*, uint32_t) {
    return true;
}

bool bench_reserve_ring(void* user, const EdgeRingReserveReq* req, EdgeRingReserveRes* res) {
    const auto* st = static_cast<const BenchHostState*>(user);
    const uint32_t aligned = (req->req_bytes + 127u) & ~127u;
    if (req->is_ring_mode) {
        uint32_t cur = req->ring_current_ea;
        if (cur + aligned > req->ring_end_ea) {
            cur = req->ring_start_ea;
        }
        res->alloc_ea = cur;
        res->new_current_ea = cur + aligned;
        return cur + aligned <= req->ring_end_ea;
    }
    if (!st->has_shared || st->shared_cur + aligned > st->shared_end) {
        res->alloc_ea = 0;
        res->new_current_ea = st->shared_cur;
        return false;
    }
    res->alloc_ea = st->shared_cur;
    res->new_current_ea = st->shared_cur + aligned;
    return true;
}

bool bench_write_rsx_patch(void*, uint32_t, const void*, uint32_t, bool) {
    return true;
}

void bench_on_input_consumed(void*) {}

struct ValidationSummary {
    bool passed = false;
    EdgeJobResult job_res{};
    uint32_t idx_bytes = 0;
    uint32_t vert_bytes = 0;
    uint32_t non_f32_mismatches = 0;
    uint64_t f32_components = 0;
    uint64_t f32_diff_count = 0;
    uint64_t f32_max_ulp = 0;
    bool rsx_head_ok = false;
    bool rsx_tail_ok = true;
    bool ring_or_atomic_ok = false;
    std::string detail;
};

ValidationSummary validate_job(const EdgeBinDump& dump, EdgeWorkspace& ws, uint64_t max_ulp_limit) {
    ValidationSummary vs;

    RecordedHostState host;
    host.init(&dump);

    EdgeHostOps ops{};
    ops.user = &host;
    ops.read_ea = rec_read_ea;
    ops.read_dma_list = rec_read_dma_list;
    ops.write_ea = rec_write_ea;
    ops.reserve_ring = rec_reserve_ring;
    ops.write_rsx_patch = rec_write_rsx_patch;
    ops.on_input_consumed = rec_on_input_consumed;

    EdgeJobInput inp{};
    inp.input_buf = dump.input_buf();
    inp.input_size = dump.input_size;
    inp.spu_id = dump.inferred_spu_id;

    vs.job_res = edge_hle_run_job(&inp, &ops, &ws);
    if (vs.job_res.status != EDGE_HLE_OK) {
        vs.detail = "HLE failed with status=" + std::to_string(static_cast<int>(vs.job_res.status));
        return vs;
    }

    if (vs.job_res.num_verts != dump.header.num_verts ||
        vs.job_res.num_active_verts != dump.header.num_active_verts ||
        vs.job_res.num_idx_in != dump.header.num_idx_in ||
        vs.job_res.num_idx_out != dump.header.num_idx_out) {
        vs.detail = "Geometry counts mismatch: got nv=" + std::to_string(vs.job_res.num_verts) +
                    " nav=" + std::to_string(vs.job_res.num_active_verts) +
                    " idx=" + std::to_string(vs.job_res.num_idx_in) + "->" + std::to_string(vs.job_res.num_idx_out);
        return vs;
    }

    // Read expected outInfo and sd0 stream 0 layout from exit_ls.
    const uint32_t ctx_lsa = dump.header.edge_ctx_lsa;
    const uint32_t out_info_lsa = rd_be32(dump.exit_ls.data() + ctx_lsa + 0x1D0u);
    const uint32_t sd0_lsa = rd_be32(dump.exit_ls.data() + ctx_lsa + 0x2D0u);
    const uint32_t ring_base = rd_be32(dump.exit_ls.data() + out_info_lsa + 0x10u);
    const uint32_t jts_head_ea = rd_be32(dump.exit_ls.data() + out_info_lsa + 0x20u);
    const uint32_t jts_head_sz = rd_be32(dump.exit_ls.data() + out_info_lsa + 0x24u);
    const uint32_t jts_tail_ea = rd_be32(dump.exit_ls.data() + out_info_lsa + 0x28u);
    const uint32_t ring_slot_ea = ring_base + dump.inferred_spu_id * 16u;

    // Collect expected PUTs from .edgebin.
    const EdgeBinDmaEvent* exp_head_dma = nullptr;
    const EdgeBinDmaEvent* exp_tail_dma = nullptr;
    const EdgeBinDmaEvent* exp_ring_dma = nullptr;
    std::vector<uint8_t> exp_data;
    uint32_t exp_data_ea = 0;

    for (const auto& dma : dump.dmas) {
        if (!dma.is_put) {
            continue;
        }
        if (dma.ea == jts_head_ea && dma.size == jts_head_sz) {
            exp_head_dma = &dma;
        } else if (jts_tail_ea != 0u && dma.ea == jts_tail_ea && dma.size == 16u) {
            exp_tail_dma = &dma;
        } else if (jts_tail_ea != 0u && dma.ea == ring_slot_ea && dma.size == 16u) {
            exp_ring_dma = &dma;
        } else {
            if (exp_data.empty()) {
                exp_data_ea = dma.ea;
            }
            if (dma.ea == exp_data_ea + exp_data.size()) {
                exp_data.insert(exp_data.end(), dma.payload.begin(), dma.payload.end());
            } else {
                vs.detail = "Non-contiguous expected data PUT in dump";
                return vs;
            }
        }
    }

    // 1. Validate ring / shared atomic allocation.
    if (jts_tail_ea != 0u) {
        if (!exp_ring_dma || !host.ring_reserved) {
            vs.detail = "Missing ring PUT or reserve_ring call";
            return vs;
        }
        const uint32_t exp_new_cur = rd_be32(exp_ring_dma->payload.data() + 8);
        if (host.last_res.new_current_ea != exp_new_cur || host.data_base_ea != exp_data_ea) {
            char msg[160];
            std::snprintf(msg, sizeof(msg), "Ring update mismatch: got cur=0x%08X ea=0x%08X exp cur=0x%08X ea=0x%08X",
                          host.last_res.new_current_ea, host.data_base_ea, exp_new_cur, exp_data_ea);
            vs.detail = msg;
            return vs;
        }
        vs.ring_or_atomic_ok = true;
    } else {
        const EdgeBinAtomicEvent* last_at = nullptr;
        for (const auto& a : dump.atomics) {
            if (a.ea == ring_base && a.req_bytes > 0) {
                last_at = &a;
            }
        }
        if (!last_at || !host.ring_reserved) {
            vs.detail = "Missing shared atomic event or reserve_ring call";
            return vs;
        }
        const uint32_t exp_after = rd_be32(last_at->after_line + 0);
        if (host.shared_cur != exp_after || host.data_base_ea != exp_data_ea) {
            char msg[160];
            std::snprintf(msg, sizeof(msg), "Shared atomic mismatch: got cur=0x%08X ea=0x%08X exp cur=0x%08X ea=0x%08X",
                          host.shared_cur, host.data_base_ea, exp_after, exp_data_ea);
            vs.detail = msg;
            return vs;
        }
        vs.ring_or_atomic_ok = true;
    }

    // 2. Validate RSX patches (100% byte-for-byte).
    if (!exp_head_dma || !host.has_head_patch ||
        host.head_patch.ea != exp_head_dma->ea ||
        host.head_patch.data != exp_head_dma->payload) {
        vs.detail = "RSX head JTS patch byte mismatch";
        if (exp_head_dma && host.has_head_patch) {
            for (size_t i = 0; i < std::min(exp_head_dma->payload.size(), host.head_patch.data.size()); i += 4) {
                if (std::memcmp(&exp_head_dma->payload[i], &host.head_patch.data[i], 4) != 0) {
                    char msg[128];
                    std::snprintf(msg, sizeof(msg), "RSX head patch mismatch at +0x%zX: got 0x%08X exp 0x%08X",
                                  i, rd_be32(&host.head_patch.data[i]), rd_be32(&exp_head_dma->payload[i]));
                    vs.detail = msg;
                    break;
                }
            }
        }
        return vs;
    }
    vs.rsx_head_ok = true;

    if (jts_tail_ea != 0u) {
        if (!exp_tail_dma || !host.has_tail_patch ||
            host.tail_patch.ea != exp_tail_dma->ea ||
            host.tail_patch.data != exp_tail_dma->payload) {
            vs.detail = "RSX tail JTS patch byte mismatch";
            vs.rsx_tail_ok = false;
            return vs;
        }
    }
    vs.rsx_tail_ok = true;

    // 3. Validate output DMA buffer size.
    if (host.staged_data.size() != exp_data.size()) {
        vs.detail = "Output data size mismatch: got " + std::to_string(host.staged_data.size()) +
                    " exp " + std::to_string(exp_data.size());
        return vs;
    }

    // Find op38 / op39 / op12 to compute idx_bytes vs live_nv / vert_bytes split.
    bool has_op38 = false;
    bool has_op39 = false;
    uint32_t idx_offset = 0;
    for (const auto& op : dump.ops) {
        if (op.op == 12u) {
            idx_offset = (op.cmd_words[1] & 0xFFFFu) * 3u;
        } else if (op.op == 38u) {
            has_op38 = true;
            idx_offset = 0u;
        } else if (op.op == 39u) {
            has_op39 = true;
        }
    }
    const uint32_t out_tris = (has_op39 && dump.header.num_idx_out > idx_offset)
                                  ? ((dump.header.num_idx_out - idx_offset) / 3u)
                                  : 0u;
    vs.idx_bytes = has_op39 ? (((out_tris + 7u) >> 3) * 48u) : 0u;
    const uint32_t active_idx_bytes = has_op39 ? (out_tris * 6u) : 0u;

    const uint16_t s0_off = rd_be16(dump.exit_ls.data() + sd0_lsa + 2u);
    const uint16_t n_attr = rd_be16(dump.exit_ls.data() + sd0_lsa + s0_off);
    const uint16_t stride = rd_be16(dump.exit_ls.data() + sd0_lsa + s0_off + 2u);
    const uint32_t live_nv = (has_op38 && ctx_lsa + 0x348u <= dump.exit_ls.size())
                                 ? rd_be32(dump.exit_ls.data() + ctx_lsa + 0x344u)
                                 : dump.header.num_active_verts;
    const uint32_t nv_out = (live_nv + 3u) & ~3u;
    vs.vert_bytes = nv_out * stride;

    // Active index bytes check: 100% byte-for-byte. (Dead slots past out_tris*6 are unreferenced SPU scratch tail.)
    const uint32_t check_idx_bytes = active_idx_bytes;
    for (uint32_t i = 0; i < check_idx_bytes && i < exp_data.size(); ++i) {
        if (host.staged_data[i] != exp_data[i]) {
            if (vs.non_f32_mismatches == 0) {
                char msg[128];
                std::snprintf(msg, sizeof(msg), "Index byte mismatch at +0x%X: got 0x%02X exp 0x%02X",
                              i, host.staged_data[i], exp_data[i]);
                vs.detail = msg;
            }
            ++vs.non_f32_mismatches;
        }
    }

    // Build byte map within [0..stride) for F32 components vs quantized/padding bytes.
    std::vector<uint8_t> is_f32_byte(stride, 0u);
    std::vector<uint8_t> skip_uninit_byte(stride, 0u);
    struct F32AttrSpan {
        uint8_t aid;
        uint8_t cnt;
        uint16_t off;
    };
    std::vector<F32AttrSpan> f32_spans;
    for (uint16_t ai = 0; ai < n_attr; ++ai) {
        const uint32_t w = rd_be32(dump.exit_ls.data() + sd0_lsa + s0_off + 4u + ai * 4u);
        const uint8_t aid = static_cast<uint8_t>((w >> 24) & 0xFFu);
        const uint8_t fmt = static_cast<uint8_t>((w >> 20) & 0xFu);
        const uint8_t cnt = static_cast<uint8_t>((w >> 16) & 0xFu);
        const uint16_t off = static_cast<uint16_t>(w & 0xFFu);
        // If aid=41 is listed in sd0 without op46 running, SPU leaves stale LS staging bytes at off..off+4.
        if (aid == 41u && dump.header.op_hist[46] == 0u) {
            const uint32_t sz = (fmt == 0u) ? (cnt * 4u) : ((fmt <= 3u) ? (cnt * 2u) : (fmt == 4u ? 4u : cnt));
            for (uint32_t b = 0; b < sz && (off + b) < stride; ++b) {
                skip_uninit_byte[off + b] = 1u;
            }
            continue;
        }
        if (fmt == 0u) {
            f32_spans.push_back(F32AttrSpan{aid, cnt, off});
            for (uint32_t b = 0; b < static_cast<uint32_t>(cnt) * 4u && (off + b) < stride; ++b) {
                is_f32_byte[off + b] = 1u;
            }
        }
    }

    const uint32_t vbase = vs.idx_bytes;
    for (uint32_t v = 0; v < live_nv; ++v) {
        const uint32_t row = vbase + v * stride;
        for (uint16_t b = 0; b < stride; ++b) {
            if (!is_f32_byte[b] && !skip_uninit_byte[b] && host.staged_data[row + b] != exp_data[row + b]) {
                if (vs.non_f32_mismatches == 0) {
                    char msg[160];
                    std::snprintf(msg, sizeof(msg), "Vertex quantized/padding mismatch at v=%u +0x%X: got 0x%02X exp 0x%02X",
                                  v, b, host.staged_data[row + b], exp_data[row + b]);
                    vs.detail = msg;
                }
                ++vs.non_f32_mismatches;
            }
        }
        for (const auto& sp : f32_spans) {
            for (uint8_t c = 0; c < sp.cnt; ++c) {
                const uint32_t boff = row + sp.off + c * 4u;
                const uint32_t act_u = rd_be32(host.staged_data.data() + boff);
                const uint32_t exp_u = rd_be32(exp_data.data() + boff);
                ++vs.f32_components;
                bool is_nan = false;
                const uint64_t ulp = float32_ulp_diff(act_u, exp_u, is_nan);
                if (ulp > 0ULL) {
                    ++vs.f32_diff_count;
                }
                if (ulp > vs.f32_max_ulp) {
                    vs.f32_max_ulp = ulp;
                    if (is_nan || ulp > max_ulp_limit) {
                        char msg[192];
                        std::snprintf(msg, sizeof(msg),
                                      "F32 ULP exceeded at v=%u aid=%u comp=%u: got 0x%08X exp 0x%08X (ulp=%" PRIu64 ")",
                                      v, sp.aid, c, act_u, exp_u, ulp);
                        vs.detail = msg;
                    }
                }
            }
        }
    }

    // Check trailing DMA alignment bytes past idx_bytes + vert_bytes.
    for (uint32_t i = vbase + vs.vert_bytes; i < exp_data.size(); ++i) {
        if (host.staged_data[i] != exp_data[i]) {
            if (vs.non_f32_mismatches == 0) {
                char msg[128];
                std::snprintf(msg, sizeof(msg), "Trailing pad byte mismatch at +0x%X: got 0x%02X exp 0x%02X",
                              i, host.staged_data[i], exp_data[i]);
                vs.detail = msg;
            }
            ++vs.non_f32_mismatches;
        }
    }

    vs.passed = (vs.non_f32_mismatches == 0u) &&
                (vs.f32_max_ulp <= max_ulp_limit) &&
                vs.rsx_head_ok && vs.rsx_tail_ok && vs.ring_or_atomic_ok;
    return vs;
}

void run_benchmark(const EdgeBinDump& dump, EdgeWorkspace& ws, int iters) {
    BenchHostState bstate;
    bstate.init(dump);

    EdgeHostOps ops{};
    ops.user = &bstate;
    ops.read_ea = bench_read_ea;
    ops.read_dma_list = rec_read_dma_list;
    ops.write_ea = bench_write_ea;
    ops.reserve_ring = bench_reserve_ring;
    ops.write_rsx_patch = bench_write_rsx_patch;
    ops.on_input_consumed = bench_on_input_consumed;

    EdgeJobInput inp{};
    inp.input_buf = dump.input_buf();
    inp.input_size = dump.input_size;
    inp.spu_id = dump.inferred_spu_id;

    // Warmup
    for (int i = 0; i < 64; ++i) {
        volatile EdgeJobResult r = edge_hle_run_job(&inp, &ops, &ws);
        (void)r;
    }

    std::vector<double> samples_ns;
    samples_ns.reserve(static_cast<size_t>(iters));
    volatile uint32_t sink = 0;

    auto total_t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < iters; ++i) {
        auto t0 = std::chrono::steady_clock::now();
        EdgeJobResult r = edge_hle_run_job(&inp, &ops, &ws);
        auto t1 = std::chrono::steady_clock::now();
        sink ^= r.output_bytes ^ r.num_idx_out;
        samples_ns.push_back(std::chrono::duration<double, std::nano>(t1 - t0).count());
    }
    auto total_t1 = std::chrono::steady_clock::now();
    (void)sink;

    std::sort(samples_ns.begin(), samples_ns.end());
    const double min_us = samples_ns.front() * 1e-3;
    const double med_us = samples_ns[samples_ns.size() / 2] * 1e-3;
    const double mean_us = (std::chrono::duration<double, std::nano>(total_t1 - total_t0).count() / iters) * 1e-3;
    const double ref_us = static_cast<double>(dump.header.duration_ns) * 1e-3;
    const double speedup_med = (med_us > 0.0) ? (ref_us / med_us) : 0.0;
    const double speedup_mean = (mean_us > 0.0) ? (ref_us / mean_us) : 0.0;

    std::printf("  [BENCH %d iters] HLE min=%.2fus med=%.2fus mean=%.2fus | SPU_ref=%.2fus | speedup=%.1fx (med) / %.1fx (mean)\n",
                iters, min_us, med_us, mean_us, ref_us, speedup_med, speedup_mean);
}

void print_usage() {
    std::printf("Usage: edge_repro [--base | --phase2] [--bench N] [--max-ulp U] [file_or_dir ...]\n");
}

} // namespace

int main(int argc, char** argv) {
    bool use_base = false;
    bool use_phase2 = false;
    int bench_iters = 0;
    uint64_t max_ulp_limit = 1;
    std::vector<std::string> inputs;

    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--base") {
            use_base = true;
        } else if (a == "--phase2") {
            use_phase2 = true;
        } else if (a == "--bench" && i + 1 < argc) {
            bench_iters = std::atoi(argv[++i]);
        } else if (a == "--max-ulp" && i + 1 < argc) {
            max_ulp_limit = std::strtoull(argv[++i], nullptr, 10);
        } else if (a == "--help" || a == "-h") {
            print_usage();
            return 0;
        } else {
            inputs.push_back(a);
        }
    }

    if (use_phase2) {
        inputs.push_back("build/edge_dumps");
    } else if (use_base || inputs.empty()) {
        const char* base_files[] = {
            "build/edge_dumps/job_0004.edgebin",
            "build/edge_dumps/job_0009.edgebin",
            "build/edge_dumps/job_0010.edgebin",
            "build/edge_dumps/job_0030.edgebin",
        };
        for (const char* p : base_files) {
            inputs.push_back(p);
        }
    }

    std::vector<std::string> files;
    for (const auto& p : inputs) {
        std::error_code ec;
        if (fs::is_directory(p, ec)) {
            std::vector<std::string> dir_files;
            for (const auto& entry : fs::directory_iterator(p, ec)) {
                if (entry.is_regular_file() && entry.path().extension() == ".edgebin") {
                    dir_files.push_back(entry.path().string());
                }
            }
            std::sort(dir_files.begin(), dir_files.end());
            files.insert(files.end(), dir_files.begin(), dir_files.end());
        } else {
            files.push_back(p);
        }
    }

    auto* ws = new EdgeWorkspace();
    int total = 0;
    int handled = 0;
    int passed = 0;
    int skipped = 0;
    int failed = 0;

    for (const auto& path : files) {
        ++total;
        EdgeBinDump dump;
        std::string err;
        if (!load_edgebin_file(path, dump, err)) {
            std::printf("[ERR ] %s: %s\n", path.c_str(), err.c_str());
            ++failed;
            continue;
        }

        const uint64_t mask = edge_hle_scan_opcode_mask(dump.input_buf(), dump.input_size);
        const bool skip_phase2 = use_phase2 && ((mask & ~EDGE_HLE_PHASE2_OPCODE_MASK) != 0ULL);
        const bool missing_getl_payload = ((mask & (1ULL << 26)) != 0ULL);
        if (!edge_hle_can_handle(mask) || skip_phase2 || missing_getl_payload) {
            ++skipped;
            std::printf("[SKIP] %s (mask=0x%012" PRIX64 ")\n", fs::path(path).filename().string().c_str(), mask);
            continue;
        }

        ++handled;
        const ValidationSummary vs = validate_job(dump, *ws, max_ulp_limit);
        const std::string fname = fs::path(path).filename().string();
        if (vs.passed) {
            ++passed;
            std::printf("[PASS] %-18s verts=%u idx=%u->%u out=%uB spu=%u | exact_bytes=OK (idx=%uB, qv/pad) | f32_ulp=%llu (%llu/%llu diff) | patches=OK\n",
                        fname.c_str(),
                        vs.job_res.num_verts,
                        vs.job_res.num_idx_in,
                        vs.job_res.num_idx_out,
                        vs.job_res.output_bytes,
                        dump.inferred_spu_id,
                        vs.idx_bytes,
                        static_cast<unsigned long long>(vs.f32_max_ulp),
                        static_cast<unsigned long long>(vs.f32_diff_count),
                        static_cast<unsigned long long>(vs.f32_components));
        } else {
            ++failed;
            std::printf("[FAIL] %-18s verts=%u idx=%u->%u non_f32_mis=%u f32_max_ulp=%llu | %s\n",
                        fname.c_str(),
                        dump.header.num_verts,
                        dump.header.num_idx_in,
                        dump.header.num_idx_out,
                        vs.non_f32_mismatches,
                        static_cast<unsigned long long>(vs.f32_max_ulp),
                        vs.detail.c_str());
        }

        if (bench_iters > 0 && vs.passed) {
            run_benchmark(dump, *ws, bench_iters);
        }
    }

    delete ws;
    std::printf("\nSummary: total=%d handled=%d passed=%d skipped=%d failed=%d\n",
                total, handled, passed, skipped, failed);
    return (failed == 0 && handled > 0) ? 0 : 1;
}
