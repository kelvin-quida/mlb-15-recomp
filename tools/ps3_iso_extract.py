"""Extract files from an encrypted (3k3y/Redump style) PS3 ISO using a disc key.

Usage:
  python ps3_iso_extract.py ISO DKEY_HEX list [dir]
  python ps3_iso_extract.py ISO DKEY_HEX get /PS3_GAME/USRDIR/EBOOT.BIN OUTFILE
"""
import struct
import sys
from Crypto.Cipher import AES

SEC = 2048


class PS3Iso:
    def __init__(self, path, key_hex):
        self.f = open(path, "rb")
        self.key = bytes.fromhex(key_hex)
        assert len(self.key) == 16
        h = self.f.read(SEC)
        n = struct.unpack(">I", h[:4])[0]
        b = struct.unpack(">%dI" % (2 * n), h[8:8 + 8 * n])
        # region i: [b[i], b[i+1]] ; odd regions encrypted. Layout derived from table.
        self.unenc = [(b[2 * i], b[2 * i + 1]) for i in range(n)]
        self.total = self.f.seek(0, 2) // SEC

    def encrypted(self, s):
        for a, e in self.unenc:
            if a <= s <= e:
                return False
        return True

    def read(self, sector, count):
        """Read count sectors starting at sector, decrypting as needed."""
        self.f.seek(sector * SEC)
        data = self.f.read(count * SEC)
        out = bytearray()
        for i in range(len(data) // SEC):
            s = sector + i
            chunk = data[i * SEC:(i + 1) * SEC]
            if self.encrypted(s):
                iv = b"\x00" * 12 + struct.pack(">I", s)
                chunk = AES.new(self.key, AES.MODE_CBC, iv).decrypt(chunk)
            out += chunk
        return bytes(out)

    def listdir(self, lba, size):
        data = self.read(lba, (size + SEC - 1) // SEC)
        ents, p = [], 0
        while p < len(data):
            ln = data[p]
            if ln == 0:
                p = (p // SEC + 1) * SEC
                continue
            elba = struct.unpack("<I", data[p + 2:p + 6])[0]
            esz = struct.unpack("<I", data[p + 10:p + 14])[0]
            flags = data[p + 25]
            nl = data[p + 32]
            name = data[p + 33:p + 33 + nl]
            if name not in (b"\x00", b"\x01"):
                nm = name.decode("latin1").split(";")[0]
                ents.append((nm, elba, esz, bool(flags & 2)))
            p += ln
        return ents

    def root(self):
        pvd = self.read(16, 1)
        assert pvd[1:6] == b"CD001", "not ISO9660"
        r = pvd[156:190]
        return struct.unpack("<I", r[2:6])[0], struct.unpack("<I", r[10:14])[0]

    def find(self, path):
        lba, size = self.root()
        parts = [p for p in path.split("/") if p]
        ent = (None, lba, size, True)
        for part in parts:
            for e in self.listdir(ent[1], ent[2]):
                if e[0].upper() == part.upper():
                    ent = e
                    break
            else:
                raise FileNotFoundError(path)
        return ent

    def extract(self, path, out):
        _, lba, size, _ = self.find(path)
        done = 0
        with open(out, "wb") as o:
            while done < size:
                n = min(2048, (size - done + SEC - 1) // SEC)  # 4 MiB chunks
                buf = self.read(lba + done // SEC, n)
                o.write(buf[:size - done])
                done += len(buf)
        return size


if __name__ == "__main__":
    iso = PS3Iso(sys.argv[1], sys.argv[2])
    cmd = sys.argv[3]
    if cmd == "list":
        d = iso.find(sys.argv[4] if len(sys.argv) > 4 else "/")
        for n, l, s, isdir in iso.listdir(d[1], d[2]):
            print(("<DIR> " if isdir else "      ") + n, s)
    elif cmd == "get":
        print("wrote", iso.extract(sys.argv[4], sys.argv[5]), "bytes")
