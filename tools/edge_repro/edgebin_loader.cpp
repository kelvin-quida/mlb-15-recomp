#include "edgebin_loader.h"

#include <algorithm>
#include <cstring>
#include <fstream>

namespace {

inline uint32_t rd_le32(const uint8_t* p) noexcept {
    uint32_t v;
    std::memcpy(&v, p, 4);
    return v;
}

inline uint64_t rd_le64(const uint8_t* p) noexcept {
    uint64_t v;
    std::memcpy(&v, p, 8);
    return v;
}

inline uint32_t rd_be32(const uint8_t* p) noexcept {
    uint32_t v;
    std::memcpy(&v, p, 4);
    return ((v & 0x000000FFu) << 24) |
           ((v & 0x0000FF00u) << 8) |
           ((v & 0x00FF0000u) >> 8) |
           ((v & 0xFF000000u) >> 24);
}

constexpr size_t kEdgeBinHeaderSize = 272;
constexpr size_t kSpuGprBytes = 2048;
constexpr size_t kSpuLsSize = 262144;
constexpr size_t kOpEventBytes = 60;
constexpr size_t kAtomicEventBytes = 432;
constexpr size_t kDmaHdrBytes = 40;

} // namespace

bool load_edgebin_file(const std::string& path, EdgeBinDump& out, std::string& err) {
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    if (!f) {
        err = "Failed to open file: " + path;
        return false;
    }
    const std::streamsize file_sz = f.tellg();
    if (file_sz < static_cast<std::streamsize>(kEdgeBinHeaderSize + 2 * kSpuGprBytes + 2 * kSpuLsSize)) {
        err = "File too small for EDGEJOB1 header + LS snapshot: " + path;
        return false;
    }
    f.seekg(0, std::ios::beg);
    std::vector<uint8_t> buf(static_cast<size_t>(file_sz));
    if (!f.read(reinterpret_cast<char*>(buf.data()), file_sz)) {
        err = "Failed to read file: " + path;
        return false;
    }

    size_t pos = 0;
    const uint8_t* h = buf.data();
    if (std::memcmp(h, "EDGEJOB1", 8) != 0) {
        err = "Invalid magic in " + path;
        return false;
    }

    out = EdgeBinDump{};
    out.path = path;
    std::memcpy(out.header.magic, h + 0, 8);
    out.header.version = rd_le32(h + 8);
    out.header.header_size = rd_le32(h + 12);
    out.header.job_seq = rd_le32(h + 16);
    out.header.spu_id = rd_le32(h + 20);
    out.header.duration_ns = rd_le64(h + 24);
    out.header.entry_pc = rd_le32(h + 32);
    out.header.ret_pc = rd_le32(h + 36);
    out.header.job_desc_lsa = rd_le32(h + 40);
    out.header.r4_flag = rd_le32(h + 44);
    out.header.edge_ctx_lsa = rd_le32(h + 48);
    out.header.num_verts = rd_le32(h + 52);
    out.header.num_active_verts = rd_le32(h + 56);
    out.header.num_idx_in = rd_le32(h + 60);
    out.header.num_idx_out = rd_le32(h + 64);
    out.header.op_count = rd_le32(h + 68);
    out.header.dma_count = rd_le32(h + 72);
    out.header.atomic_count = rd_le32(h + 76);
    out.header.rsx_patch_count = rd_le32(h + 80);
    for (int i = 0; i < 47; ++i) {
        out.header.op_hist[i] = rd_le32(h + 84 + i * 4);
    }

    if (out.header.version != 1 || out.header.header_size < kEdgeBinHeaderSize) {
        err = "Unsupported version/header size in " + path;
        return false;
    }

    pos = out.header.header_size;
    auto read_blob = [&](std::vector<uint8_t>& dst, size_t n) -> bool {
        if (pos + n > buf.size()) {
            return false;
        }
        dst.assign(buf.data() + pos, buf.data() + pos + n);
        pos += n;
        return true;
    };

    if (!read_blob(out.entry_gprs, kSpuGprBytes) ||
        !read_blob(out.entry_ls, kSpuLsSize) ||
        !read_blob(out.exit_gprs, kSpuGprBytes) ||
        !read_blob(out.exit_ls, kSpuLsSize)) {
        err = "Truncated GPR/LS snapshot in " + path;
        return false;
    }

    out.ops.resize(out.header.op_count);
    for (uint32_t i = 0; i < out.header.op_count; ++i) {
        if (pos + kOpEventBytes > buf.size()) {
            err = "Truncated op event in " + path;
            return false;
        }
        const uint8_t* p = buf.data() + pos;
        EdgeBinOpEvent& ev = out.ops[i];
        ev.seq = rd_le32(p + 0);
        ev.op = rd_le32(p + 4);
        ev.handler_pc = rd_le32(p + 8);
        ev.edge_ctx_lsa = rd_le32(p + 12);
        ev.bytecode_cursor = rd_le32(p + 16);
        ev.cmd_words[0] = rd_le32(p + 20);
        ev.cmd_words[1] = rd_le32(p + 24);
        ev.cmd_words[2] = rd_le32(p + 28);
        ev.cmd_words[3] = rd_le32(p + 32);
        ev.num_verts = rd_le32(p + 36);
        ev.num_active_verts = rd_le32(p + 40);
        ev.num_idx = rd_le32(p + 44);
        ev.max_idx = rd_le32(p + 48);
        ev.out_info_lsa = rd_le32(p + 52);
        ev.jts_field = rd_le32(p + 56);
        pos += kOpEventBytes;
    }

    out.atomics.resize(out.header.atomic_count);
    for (uint32_t i = 0; i < out.header.atomic_count; ++i) {
        if (pos + kAtomicEventBytes > buf.size()) {
            err = "Truncated atomic event in " + path;
            return false;
        }
        const uint8_t* p = buf.data() + pos;
        EdgeBinAtomicEvent& ev = out.atomics[i];
        ev.seq = rd_le32(p + 0);
        ev.cmd = rd_le32(p + 4);
        ev.ea = rd_le32(p + 8);
        ev.lsa = rd_le32(p + 12);
        ev.atomic_stat = rd_le32(p + 16);
        ev.req_bytes = rd_le32(p + 20);
        ev.out_info_lsa = rd_le32(p + 24);
        ev.has_out_info = rd_le32(p + 28);
        std::memcpy(ev.before_line, p + 32, 128);
        std::memcpy(ev.after_line, p + 160, 128);
        std::memcpy(ev.out_info_bytes, p + 288, 144);
        pos += kAtomicEventBytes;
    }

    out.dmas.resize(out.header.dma_count);
    for (uint32_t i = 0; i < out.header.dma_count; ++i) {
        if (pos + kDmaHdrBytes > buf.size()) {
            err = "Truncated DMA header in " + path;
            return false;
        }
        const uint8_t* p = buf.data() + pos;
        EdgeBinDmaEvent& ev = out.dmas[i];
        ev.seq = rd_le32(p + 0);
        ev.cmd = rd_le32(p + 4);
        ev.ea = rd_le32(p + 8);
        ev.lsa = rd_le32(p + 12);
        ev.size = rd_le32(p + 16);
        ev.tag = rd_le32(p + 20);
        ev.is_put = rd_le32(p + 24);
        ev.is_rsx_patch = rd_le32(p + 28);
        ev.before_len = rd_le32(p + 32);
        ev.payload_len = rd_le32(p + 36);
        pos += kDmaHdrBytes;
        if (pos + ev.before_len + ev.payload_len > buf.size()) {
            err = "Truncated DMA payload in " + path;
            return false;
        }
        ev.before.assign(buf.data() + pos, buf.data() + pos + ev.before_len);
        pos += ev.before_len;
        ev.payload.assign(buf.data() + pos, buf.data() + pos + ev.payload_len);
        pos += ev.payload_len;
    }

    // Read input_base from exit_ls + edge_ctx_lsa + 0x90 (preserved even though op31
    // initiates the next job's async DMA into input_base on SPU — input_buf itself is read from entry_ls!).
    if (out.header.edge_ctx_lsa + 0x1E0u <= out.exit_ls.size()) {
        out.input_base_lsa = rd_be32(out.exit_ls.data() + out.header.edge_ctx_lsa + 0x90u);
        if (out.input_base_lsa < out.entry_ls.size()) {
            out.input_size = static_cast<uint32_t>(out.entry_ls.size() - out.input_base_lsa);
        }

        const uint32_t out_info_lsa = rd_be32(out.exit_ls.data() + out.header.edge_ctx_lsa + 0x1D0u);
        if (out_info_lsa != 0u && out_info_lsa + 144u <= out.exit_ls.size()) {
            const uint32_t ring_base = rd_be32(out.exit_ls.data() + out_info_lsa + 0x10u);
            const uint32_t jts_tail = rd_be32(out.exit_ls.data() + out_info_lsa + 0x28u);
            out.inferred_spu_id = out.header.spu_id;
            if (jts_tail != 0u) {
                for (const auto& dma : out.dmas) {
                    if (!dma.is_put && dma.size == 16u &&
                        dma.lsa == out.header.edge_ctx_lsa + 0x80u &&
                        dma.ea >= ring_base && ((dma.ea - ring_base) % 16u) == 0u) {
                        out.inferred_spu_id = (dma.ea - ring_base) / 16u;
                        break;
                    }
                }
            }
        }
    }

    return true;
}
