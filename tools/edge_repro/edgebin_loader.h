#pragma once

#include <cstdint>
#include <string>
#include <vector>

struct EdgeBinHeader {
    char magic[8];
    uint32_t version;
    uint32_t header_size;
    uint32_t job_seq;
    uint32_t spu_id;
    uint64_t duration_ns;
    uint32_t entry_pc;
    uint32_t ret_pc;
    uint32_t job_desc_lsa;
    uint32_t r4_flag;
    uint32_t edge_ctx_lsa;
    uint32_t num_verts;
    uint32_t num_active_verts;
    uint32_t num_idx_in;
    uint32_t num_idx_out;
    uint32_t op_count;
    uint32_t dma_count;
    uint32_t atomic_count;
    uint32_t rsx_patch_count;
    uint32_t op_hist[47];
};

struct EdgeBinOpEvent {
    uint32_t seq;
    uint32_t op;
    uint32_t handler_pc;
    uint32_t edge_ctx_lsa;
    uint32_t bytecode_cursor;
    uint32_t cmd_words[4];
    uint32_t num_verts;
    uint32_t num_active_verts;
    uint32_t num_idx;
    uint32_t max_idx;
    uint32_t out_info_lsa;
    uint32_t jts_field;
};

struct EdgeBinAtomicEvent {
    uint32_t seq;
    uint32_t cmd;
    uint32_t ea;
    uint32_t lsa;
    uint32_t atomic_stat;
    uint32_t req_bytes;
    uint32_t out_info_lsa;
    uint32_t has_out_info;
    uint8_t before_line[128];
    uint8_t after_line[128];
    uint8_t out_info_bytes[144];
};

struct EdgeBinDmaEvent {
    uint32_t seq;
    uint32_t cmd;
    uint32_t ea;
    uint32_t lsa;
    uint32_t size;
    uint32_t tag;
    uint32_t is_put;
    uint32_t is_rsx_patch;
    uint32_t before_len;
    uint32_t payload_len;
    std::vector<uint8_t> before;
    std::vector<uint8_t> payload;
};

struct EdgeBinDump {
    std::string path;
    EdgeBinHeader header{};
    std::vector<uint8_t> entry_gprs;
    std::vector<uint8_t> exit_gprs;
    std::vector<uint8_t> entry_ls;
    std::vector<uint8_t> exit_ls;
    std::vector<EdgeBinOpEvent> ops;
    std::vector<EdgeBinAtomicEvent> atomics;
    std::vector<EdgeBinDmaEvent> dmas;

    uint32_t input_base_lsa = 0;
    uint32_t input_size = 0;
    uint32_t inferred_spu_id = 0;

    const uint8_t* input_buf() const noexcept {
        if (input_base_lsa >= entry_ls.size()) {
            return nullptr;
        }
        return entry_ls.data() + input_base_lsa;
    }
};

bool load_edgebin_file(const std::string& path, EdgeBinDump& out, std::string& err);
