"""Lift the BCUS00236 startup overlay after generating the other SPU jobs."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ps3recomp" / "tools"))
START_JOB_SHA256 = "7b347f7c06cb2215c3e972e0248fc0794a8f993ccd64d97815f82b943c910c73"


def lift_start_job(jobs: Path, elf):
    import lift_jobmods
    from ppu_loader import read_vaddr

    raw = read_vaddr(elf, 0x00FF8100, 0x2C10)
    if not raw or hashlib.sha256(raw).hexdigest() != START_JOB_SHA256:
        raise ValueError("Unexpected MLB 15 startup job")
    name = "jobmod_start"
    with tempfile.TemporaryDirectory(prefix="mlb15-start-") as directory:
        job = lift_jobmods.lift_module(raw, name, str(jobs), str(Path(directory) / "start.elf"),
                                       True, base=0x4000, code_end=0x67E0)
    if not job or job["unsupported"] or job["entry"] != 0x4030:
        raise ValueError("Failed to lift the startup job")
    manifest = json.loads((jobs / "jobmods_manifest.json").read_text())
    image = lift_jobmods.JOBMOD_IMAGE_BASE + len(manifest)
    sig = ", ".join(f"0x{x:02x}" for x in raw[:16])
    with (jobs / name / "spu_recomp.c").open("a", encoding="utf-8") as f:
        f.write(f"""
extern void spu_begin_image(int);
extern void spu_overlay_register_sig(const uint8_t sig[16], int image_id);
__attribute__((constructor)) static void mlb15_register_start_job(void)
{{
    spu_begin_image({image});
    jobmod_start_spu_recomp_register();
    spu_begin_image(0);
    spu_overlay_register_sig((const uint8_t[16]){{{sig}}}, {image});
}}
""")


if __name__ == "__main__":
    from elf_parser import ELFFile

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    parser.add_argument("--jobs", type=Path, default=ROOT / "spu")
    args = parser.parse_args()
    elf = ELFFile(str(args.elf))
    elf.load()
    lift_start_job(args.jobs, elf)
