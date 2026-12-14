"""Convert a retail PS3 SELF (EBOOT.BIN) to ELF, using the key files in a
scetool-style `ps3keys` directory (app-key-XXXX / app-iv-XXXX).

Usage: python self2elf.py EBOOT.BIN OUT.elf KEYS_DIR
"""
import os
import struct
import sys
import zlib
from Crypto.Cipher import AES


def u16(b, o): return struct.unpack(">H", b[o:o + 2])[0]
def u32(b, o): return struct.unpack(">I", b[o:o + 4])[0]
def u64(b, o): return struct.unpack(">Q", b[o:o + 8])[0]


def ctr(key, iv, data):
    return AES.new(key, AES.MODE_CTR, nonce=b"", initial_value=iv).decrypt(data)


def main(src, dst, keydir):
    d = open(src, "rb").read()
    assert d[:4] == b"SCE\0", "not a SELF"
    krev = u16(d, 8)
    meta_off = u32(d, 0xC)
    hdr_len = u64(d, 0x10)
    app_info = u64(d, 0x28)
    elf_off, phdr_off, shdr_off, segext_off = (u64(d, 0x30), u64(d, 0x38),
                                               u64(d, 0x40), u64(d, 0x48))
    key = open(os.path.join(keydir, "app-key-%04X" % krev), "rb").read()
    iv = open(os.path.join(keydir, "app-iv-%04X" % krev), "rb").read()
    mi = AES.new(key, AES.MODE_CBC, iv).decrypt(d[0x20 + meta_off:0x20 + meta_off + 0x40])
    mkey, miv = mi[:16], mi[32:48]
    base = 0x20 + meta_off + 0x40
    meta = ctr(mkey, miv, d[base:hdr_len])
    nsec, nkey = u32(meta, 0xC), u32(meta, 0x10)
    secs = []
    for i in range(nsec):
        o = 0x20 + i * 0x30
        secs.append(dict(off=u64(meta, o), size=u64(meta, o + 8), type=u32(meta, o + 0x10),
                         idx=u32(meta, o + 0x14), enc=u32(meta, o + 0x20),
                         ki=u32(meta, o + 0x24), ii=u32(meta, o + 0x28),
                         comp=u32(meta, o + 0x2C)))
    kbase = 0x20 + nsec * 0x30
    keys = [meta[kbase + 16 * i:kbase + 16 * i + 16] for i in range(nkey)]

    # ELF header (ELF64 BE)
    eh = d[elf_off:elf_off + 64]
    assert eh[:4] == b"\x7fELF"
    e_phoff, e_shoff = u64(eh, 0x20), u64(eh, 0x28)
    e_phnum, e_shnum = u16(eh, 0x38), u16(eh, 0x3C)
    ph = d[phdr_off:phdr_off + 56 * e_phnum]
    out = bytearray()

    def put(off, data):
        if len(out) < off + len(data):
            out.extend(b"\0" * (off + len(data) - len(out)))
        out[off:off + len(data)] = data

    put(0, eh)
    put(e_phoff, ph)
    for j in range(e_phnum):
        p_off, p_filesz = u64(ph, 56 * j + 8), u64(ph, 56 * j + 32)
        if p_filesz == 0:
            continue
        so, ss = u64(d, segext_off + 0x20 * j), u64(d, segext_off + 0x20 * j + 8)
        s = next((x for x in secs if x["type"] == 2 and x["off"] == so and x["size"] == ss), None)
        if s is None:  # non-LOAD phdr contained inside a LOAD segment
            continue
        raw = d[so:so + ss]
        if s["enc"] == 3:
            raw = ctr(keys[s["ki"]], keys[s["ii"]], raw)
        if s["comp"] == 2:
            raw = zlib.decompress(raw)
        assert len(raw) >= p_filesz, (j, len(raw), p_filesz)
        put(p_off, raw[:p_filesz])
    put(e_shoff, d[shdr_off:shdr_off + 64 * e_shnum])
    open(dst, "wb").write(out)
    print("wrote", dst, len(out), "bytes, phnum", e_phnum)


if __name__ == "__main__":
    main(*sys.argv[1:4])

