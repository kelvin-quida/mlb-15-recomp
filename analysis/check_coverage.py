import json, re, sys
from pathlib import Path

scratch = Path(r"C:\Users\kazz0\.gemini\antigravity\brain\91dd7646-fe14-4c1e-9606-afd7acdad107\scratch")
ws = Path(r"c:\Users\kazz0\Documents\mlb 15 recomp")

sys.path.insert(0, str(scratch / "ps3recomp" / "tools"))
from nid_database import compute_nid, get_default_db
db = get_default_db()

imports = json.loads((ws / "analysis" / "EBOOT.imports.json").read_text())
cpp = (ws / "analysis" / "test_hle_nids.cpp").read_text()
handled = set(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{8})", cpp))

for fname in ["ppu_sysprx.cpp", "ppu_fs.cpp"]:
    txt = (scratch / "ps3recomp" / "runtime" / "ppu" / fname).read_text(encoding="utf-8", errors="ignore")
    for m in re.finditer(r'ps3_compute_nid\("([^"]+)"\)', txt):
        handled.add(compute_nid(m.group(1)))
    for m in re.finditer(r'ps3_hle_register(?:_ctx|_fast)?\(\s*0x([0-9A-Fa-f]+)', txt):
        handled.add(int(m.group(1), 16))
    for m in re.finditer(r'\b(?:REG|REG_CTX|REG_FAST|REG_HLE)\(\s*(\w+)', txt):
        handled.add(compute_nid(m.group(1)))
    for m in re.finditer(r'\{\s*"(\w+)"\s*,', txt):
        handled.add(compute_nid(m.group(1)))

missing = {}
found = 0
for imp in imports:
    nid = imp["nid"] if isinstance(imp["nid"], int) else int(imp["nid"], 16)
    if nid in handled:
        found += 1
    else:
        name = imp.get("name") or db.lookup_name(nid) or f"nid_0x{nid:08X}"
        missing.setdefault(imp["library"], []).append((f"0x{nid:08X}", name))

print(f"True HLE coverage: {found}/{len(imports)} ({100*found/len(imports):.1f}%)")
for lib, items in sorted(missing.items(), key=lambda x: -len(x[1])):
    print(f"  [{lib}] ({len(items)} missing):")
    for nid_s, name in items:
        print(f"    {nid_s}  {name}")
