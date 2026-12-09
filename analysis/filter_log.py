from pathlib import Path

lines = Path(r"analysis\boot_test.log").read_text(encoding="utf-8", errors="replace").splitlines()
out = []
for i, l in enumerate(lines, 1):
    if any(x in l for x in ("ProgressBar", "timer_usleep", "DMA cmd=", "[rwh]", "SetPrepareFlip", "event_queue_receive(q=2", "sleeping ")):
        continue
    out.append(f"{i:4d}: {l}")

print(f"Total lines={len(lines)}, Filtered={len(out)}")
for l in out:
    print(l)
