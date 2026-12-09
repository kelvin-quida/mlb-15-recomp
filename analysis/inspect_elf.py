import json
from pathlib import Path

ws = Path(r"c:\Users\kazz0\Documents\mlb 15 recomp")
raw = (ws / "analysis" / "elf_summary.json").read_bytes()
d = json.loads(raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"))
print("=== Sections ===")
for i, s in enumerate(d["section_headers"]):
    print(f"{i:2d}: {s['name']:14s} type={s['type']:5s} flags={s['flags']:6s} addr={s['addr']:10s} size={s['size']:10s}")

for name in ["EBOOT.functions.json", "functions.json"]:
    funcs = json.loads((ws / "analysis" / name).read_text())
    starts = [int(f["start"], 16) if isinstance(f["start"], str) else f["start"] for f in funcs]
    ends = [int(f["end"], 16) if isinstance(f["end"], str) else f["end"] for f in funcs]
    above = sum(1 for s in starts if s >= 0xE84EE8)
    print(f"\n=== {name} ===")
    print("Total:", len(funcs), "Min start:", hex(min(starts)), "Max end:", hex(max(ends)), "Above 0xE84EE8:", above)
