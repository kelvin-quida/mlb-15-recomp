#!/usr/bin/env python3
"""Inspect offline Sony Edge Geometry (.edgebin) job dumps from spu_edge_probe."""

from __future__ import annotations

import argparse
import glob
import os
import struct
import sys
from typing import Any

SPU_LS_SIZE = 256 * 1024
SPU_GPR_BYTES = 128 * 16
EDGE_NUM_OPCODES = 47

HDR_FMT = "<8s4IQ13I47I"
OP_FMT = "<15I"
ATOMIC_FMT = "<8I128s128s144s"
DMA_HDR_FMT = "<10I"

HDR_SIZE = struct.calcsize(HDR_FMT)       # 272 bytes
OP_SIZE = struct.calcsize(OP_FMT)         # 60 bytes
ATOMIC_SIZE = struct.calcsize(ATOMIC_FMT) # 432 bytes
DMA_HDR_SIZE = struct.calcsize(DMA_HDR_FMT) # 40 bytes

MFC_CMD_NAMES = {
    0x20: "PUT",
    0x21: "PUTB",
    0x22: "PUTF",
    0x24: "PUTL",
    0x25: "PUTLB",
    0x26: "PUTLF",
    0x40: "GET",
    0x41: "GETB",
    0x42: "GETF",
    0x44: "GETL",
    0x45: "GETLB",
    0x46: "GETLF",
    0xB0: "PUTLLUC",
    0xB4: "PUTLLC",
    0xB8: "PUTQLLUC",
    0xD0: "GETLLAR",
}


def mfc_name(cmd: int) -> str:
    return MFC_CMD_NAMES.get(cmd & 0xFF, f"CMD_0x{cmd & 0xFF:02X}")


def be32_words(buf: bytes) -> list[int]:
    n = len(buf) // 4
    if n == 0:
        return []
    return list(struct.unpack(f">{n}I", buf[: n * 4]))


def hex_words(buf: bytes, max_words: int = 8) -> str:
    words = be32_words(buf)
    rem = len(buf) % 4
    parts = [f"{w:08X}" for w in words[:max_words]]
    if len(words) > max_words:
        parts.append(f"...(+{len(words) - max_words}w)")
    elif rem:
        parts.append(buf[len(words) * 4 :].hex().upper())
    return " ".join(parts)


def read_ls_be32(ls: bytes, lsa: int) -> int:
    off = lsa & (SPU_LS_SIZE - 4)
    return struct.unpack_from(">I", ls, off)[0]


def parse_edgebin(path: str) -> dict[str, Any]:
    with open(path, "rb") as f:
        data = f.read()

    if len(data) < HDR_SIZE:
        raise ValueError(f"{path}: file too small ({len(data)} < {HDR_SIZE})")

    vals = struct.unpack_from(HDR_FMT, data, 0)
    magic = vals[0]
    if magic != b"EDGEJOB1":
        raise ValueError(f"{path}: bad magic {magic!r} (expected b'EDGEJOB1')")

    version, header_size = vals[1], vals[2]
    if version != 1 or header_size < HDR_SIZE:
        raise ValueError(f"{path}: unsupported version={version} header_size={header_size}")

    header = {
        "version": version,
        "header_size": header_size,
        "job_seq": vals[3],
        "spu_id": vals[4],
        "duration_ns": vals[5],
        "entry_pc": vals[6],
        "ret_pc": vals[7],
        "job_desc_lsa": vals[8],
        "r4_flag": vals[9],
        "edge_ctx_lsa": vals[10],
        "num_verts": vals[11],
        "num_active_verts": vals[12],
        "num_idx_in": vals[13],
        "num_idx_out": vals[14],
        "op_count": vals[15],
        "dma_count": vals[16],
        "atomic_count": vals[17],
        "rsx_patch_count": vals[18],
        "op_hist": list(vals[19 : 19 + EDGE_NUM_OPCODES]),
    }

    pos = header_size
    fixed_need = SPU_GPR_BYTES + SPU_LS_SIZE + SPU_GPR_BYTES + SPU_LS_SIZE
    if pos + fixed_need > len(data):
        raise ValueError(f"{path}: truncated state blobs")

    entry_gprs = data[pos : pos + SPU_GPR_BYTES]
    pos += SPU_GPR_BYTES
    entry_ls = data[pos : pos + SPU_LS_SIZE]
    pos += SPU_LS_SIZE
    exit_gprs = data[pos : pos + SPU_GPR_BYTES]
    pos += SPU_GPR_BYTES
    exit_ls = data[pos : pos + SPU_LS_SIZE]
    pos += SPU_LS_SIZE

    ops = []
    for _ in range(header["op_count"]):
        if pos + OP_SIZE > len(data):
            raise ValueError(f"{path}: truncated op event")
        ov = struct.unpack_from(OP_FMT, data, pos)
        pos += OP_SIZE
        ops.append(
            {
                "seq": ov[0],
                "op": ov[1],
                "handler_pc": ov[2],
                "edge_ctx_lsa": ov[3],
                "bytecode_cursor": ov[4],
                "cmd_words": ov[5:9],
                "num_verts": ov[9],
                "num_active_verts": ov[10],
                "num_idx": ov[11],
                "max_idx": ov[12],
                "out_info_lsa": ov[13],
                "jts_field": ov[14],
            }
        )

    atomics = []
    for _ in range(header["atomic_count"]):
        if pos + ATOMIC_SIZE > len(data):
            raise ValueError(f"{path}: truncated atomic event")
        av = struct.unpack_from(ATOMIC_FMT, data, pos)
        pos += ATOMIC_SIZE
        atomics.append(
            {
                "seq": av[0],
                "cmd": av[1],
                "ea": av[2],
                "lsa": av[3],
                "atomic_stat": av[4],
                "req_bytes": av[5],
                "out_info_lsa": av[6],
                "has_out_info": av[7],
                "before_line": av[8],
                "after_line": av[9],
                "out_info_bytes": av[10],
            }
        )

    dmas = []
    for _ in range(header["dma_count"]):
        if pos + DMA_HDR_SIZE > len(data):
            raise ValueError(f"{path}: truncated dma header")
        dv = struct.unpack_from(DMA_HDR_FMT, data, pos)
        pos += DMA_HDR_SIZE
        before_len, payload_len = dv[8], dv[9]
        if pos + before_len + payload_len > len(data):
            raise ValueError(f"{path}: truncated dma payload")
        before_bytes = data[pos : pos + before_len]
        pos += before_len
        payload_bytes = data[pos : pos + payload_len]
        pos += payload_len
        dmas.append(
            {
                "seq": dv[0],
                "cmd": dv[1],
                "ea": dv[2],
                "lsa": dv[3],
                "size": dv[4],
                "tag": dv[5],
                "is_put": dv[6],
                "is_rsx_patch": dv[7],
                "before": before_bytes,
                "payload": payload_bytes,
            }
        )

    if pos != len(data):
        raise ValueError(f"{path}: trailing bytes ({len(data) - pos} unread bytes)")

    return {
        "path": path,
        "header": header,
        "entry_gprs": entry_gprs,
        "entry_ls": entry_ls,
        "exit_gprs": exit_gprs,
        "exit_ls": exit_ls,
        "ops": ops,
        "atomics": atomics,
        "dmas": dmas,
    }


def format_out_info(buf: bytes) -> str:
    # EdgeGeomOutputBufferInfo key fields (big-endian 32-bit words; 144 bytes):
    # +0x00 sharedInfo (Ring), +0x04 location, +0x10 startEa, +0x14 endEa,
    # +0x18 currentEa, +0x1C allocFailedCount, +0x20 rsxLabelEa, etc.
    w = be32_words(buf)
    pairs = []
    for idx in range(min(12, len(w))):
        if w[idx] != 0 or idx < 8:
            pairs.append(f"+0x{idx*4:02X}={w[idx]:08X}")
    return " ".join(pairs)


def print_dump(dump: dict[str, Any], max_ops: int = 64, show_all_dmas: bool = True) -> None:
    h = dump["header"]
    dur_ms = h["duration_ns"] * 1e-6
    print(f"=== {os.path.basename(dump['path'])} ===")
    print(
        f"job_seq={h['job_seq']} spu_id={h['spu_id']} dur={dur_ms:.3f}ms "
        f"entry=0x{h['entry_pc']:05X} ret=0x{h['ret_pc']:05X} "
        f"job_desc_lsa=0x{h['job_desc_lsa']:05X} r4=0x{h['r4_flag']:08X} edge_ctx_lsa=0x{h['edge_ctx_lsa']:05X}"
    )
    print(
        f"verts={h['num_verts']} active={h['num_active_verts']} "
        f"idx={h['num_idx_in']}->{h['num_idx_out']} "
        f"ops={h['op_count']} atomics={h['atomic_count']} dmas={h['dma_count']} rsx_patches={h['rsx_patch_count']}"
    )

    hist_parts = [f"op{i}={c}" for i, c in enumerate(h["op_hist"]) if c]
    if hist_parts:
        print("op_hist: " + " ".join(hist_parts))

    if h["edge_ctx_lsa"]:
        ctx_lsa = h["edge_ctx_lsa"]
        print(
            "exit_ctx_fields: "
            f"+0xF0(cursor)=0x{read_ls_be32(dump['exit_ls'], ctx_lsa + 0xF0):05X} "
            f"+0x100(verts)={read_ls_be32(dump['exit_ls'], ctx_lsa + 0x100)} "
            f"+0x104(act_verts)={read_ls_be32(dump['exit_ls'], ctx_lsa + 0x104)} "
            f"+0x114(idx)={read_ls_be32(dump['exit_ls'], ctx_lsa + 0x114)} "
            f"+0x1D0(out_info)=0x{read_ls_be32(dump['exit_ls'], ctx_lsa + 0x1D0):05X} "
            f"+0x340(jts)=0x{read_ls_be32(dump['exit_ls'], ctx_lsa + 0x340):08X}"
        )

    ops = dump["ops"]
    if ops:
        print(f"-- VM Opcode Trace ({len(ops)} events) --")
        for ev in ops[:max_ops]:
            cw = " ".join(f"{w:08X}" for w in ev["cmd_words"])
            print(
                f"  #{ev['seq']:03d} op={ev['op']:2d} pc=0x{ev['handler_pc']:05X} "
                f"cur=0x{ev['bytecode_cursor']:05X} cmd=[{cw}] "
                f"v={ev['num_verts']}/{ev['num_active_verts']} idx={ev['num_idx']}/{ev['max_idx']} "
                f"out=0x{ev['out_info_lsa']:05X} jts=0x{ev['jts_field']:08X}"
            )
        if len(ops) > max_ops:
            print(f"  ... ({len(ops) - max_ops} more ops omitted; pass --max-ops to show all)")

    atomics = dump["atomics"]
    if atomics:
        print(f"-- Atomic Events ({len(atomics)}) --")
        for ev in atomics:
            b_words = be32_words(ev["before_line"])
            a_words = be32_words(ev["after_line"])
            diffs = [
                f"w[{i}]:{b_words[i]:08X}->{a_words[i]:08X}"
                for i in range(min(len(b_words), len(a_words)))
                if b_words[i] != a_words[i]
            ]
            diff_str = " ".join(diffs) if diffs else "(no line change)"
            print(
                f"  #{ev['seq']:03d} {mfc_name(ev['cmd']):7s} ea=0x{ev['ea']:08X} lsa=0x{ev['lsa']:05X} "
                f"stat={ev['atomic_stat']} req=0x{ev['req_bytes']:X} | {diff_str}"
            )
            print(f"       BEFORE[0..7]: {hex_words(ev['before_line'], 8)}")
            print(f"       AFTER [0..7]: {hex_words(ev['after_line'], 8)}")
            if ev["has_out_info"]:
                print(f"       OutInfo@0x{ev['out_info_lsa']:05X}: {format_out_info(ev['out_info_bytes'])}")

    dmas = dump["dmas"]
    if dmas:
        print(f"-- DMA Events ({len(dmas)}, RSX patches={h['rsx_patch_count']}) --")
        for ev in dmas:
            if not show_all_dmas and not ev["is_rsx_patch"]:
                continue
            tag = " [RSX-PATCH]" if ev["is_rsx_patch"] else ""
            print(
                f"  #{ev['seq']:03d} {mfc_name(ev['cmd']):6s} ea=0x{ev['ea']:08X} lsa=0x{ev['lsa']:05X} "
                f"size=0x{ev['size']:X} ({ev['size']}) tag={ev['tag']}{tag}"
            )
            if ev["before"]:
                print(f"       BEFORE : {hex_words(ev['before'], 8)}")
            if ev["payload"]:
                print(f"       PAYLOAD: {hex_words(ev['payload'], 8)}")


def resolve_inputs(paths: list[str]) -> list[str]:
    files: list[str] = []
    for p in paths:
        if os.path.isdir(p):
            files.extend(sorted(glob.glob(os.path.join(p, "*.edgebin"))))
        else:
            matched = sorted(glob.glob(p))
            files.extend(matched if matched else [p])
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inspect Sony Edge Geometry .edgebin captures")
    ap.add_argument("inputs", nargs="+", help=".edgebin files or directories containing them")
    ap.add_argument("--max-ops", type=int, default=64, help="Max VM opcode events to display per job")
    ap.add_argument("--patches-only", action="store_true", help="Show only RSX patch DMAs in DMA section")
    args = ap.parse_args(argv)

    files = resolve_inputs(args.inputs)
    if not files:
        print("No .edgebin files found.", file=sys.stderr)
        return 1

    for path in files:
        dump = parse_edgebin(path)
        print_dump(dump, max_ops=args.max_ops, show_all_dmas=not args.patches_only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
