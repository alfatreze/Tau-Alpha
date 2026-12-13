#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Golden-model vectors and ROM check for the hardware MP3 window unit (B-292; Helix-free since B-1265).

  * the committed ROM include src/fpga/core/tau_mp3_poly_rom.svh equals a fresh generation (tools/gen_mp3_poly_rom.py from tools/mp3_window_derive.py);
  * sim/mp3_poly_model.c (the golden model of the unit, sim/mp3_poly_model_core.h) writes the RTL test vectors to build/rtl/mp3_poly_vectors.txt (stereo slots of seven
    amplitude classes: 170 slots, including clipped samples), which sim/tb_tau_mp3_poly.v replays against the RTL (make test-rtl-mp3-poly).
The model itself is proven against the MPEG-1 synthesis by the Mera tests (Mera's back end through this model against the CC0 minimp3 float oracle:
sim/test_mp3v2_backend_unit.py, sim/test_mp3v2_decode.py); before B-1265 it was also diffed against Helix's PolyphaseStereo (history and archive)."""
import shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gen_mp3_poly_rom as G
fails = 0
def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + detail))
    if not ok: fails += 1
taps, cf = G.build_map(), G.coefs()
check("committed ROM include matches a fresh generation", (ROOT / "src/fpga/core/tau_mp3_poly_rom.svh").read_text() == G.render_sv(taps, cf))
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    (td / "tables.h").write_text(G.render_h(taps, cf))
    shutil.copy(ROOT / "sim/mp3_poly_model_core.h", td / "mp3_poly_model_core.h")
    exe = td / "model"
    r = subprocess.run(["cc", "-std=gnu11", "-O1", "-w", "-DTABLES_H=\"tables.h\"", "-I", str(td), "-o", str(exe), str(ROOT / "sim/mp3_poly_model.c")], capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    out_dir = ROOT / "build/rtl"; out_dir.mkdir(parents=True, exist_ok=True)
    p = subprocess.run([str(exe), str(out_dir / "mp3_poly_vectors.txt")], capture_output=True, text=True)
    check("the model ran and wrote the vectors", p.returncode == 0 and "slots 170" in p.stdout, p.stdout)
    check("the vectors include clipped samples (the clip path is exercised)", "samples clipped 0" not in p.stdout, p.stdout)
    n = len((out_dir / "mp3_poly_vectors.txt").read_text().split())
    check("vector file size: 170 slots x (64 input + 32 expected) words", n == 170 * 96, str(n))
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
