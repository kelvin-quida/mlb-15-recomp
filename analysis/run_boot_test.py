import subprocess, time, os
from pathlib import Path

ws = Path(r"c:\Users\kazz0\Documents\mlb 15 recomp")
log_path = ws / "analysis" / "boot_test.log"
env = os.environ.copy()
env["PS3_STDIO_UNBUFFERED"] = "1"
env["PS3_FSLOG"] = "1"

with open(log_path, "wb") as lf:
    p = subprocess.Popen(
        [str(ws / "build" / "MLB15Recomp.exe"), str(ws / "input" / "EBOOT.ELF")],
        cwd=str(ws),
        env=env,
        stdout=lf,
        stderr=subprocess.STDOUT,
    )
    t0 = time.time()
    rc = None
    while time.time() - t0 < 15.0:
        rc = p.poll()
        if rc is not None:
            break
        time.sleep(0.25)
    if rc is None:
        p.terminate()
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()
            p.wait()
        status = "STILL RUNNING after 15s"
    else:
        status = f"EXITED with code {rc} (0x{rc & 0xFFFFFFFF:08X})"

out = log_path.read_text(encoding="utf-8", errors="replace")
lines = out.splitlines()
print(f"{status} | {len(lines)} lines | {len(out)} bytes")
print("=== FIRST 100 LINES ===")
for l in lines[:100]:
    print(l)
if len(lines) > 100:
    print("=== LAST 80 LINES ===")
    for l in lines[-80:]:
        print(l)
