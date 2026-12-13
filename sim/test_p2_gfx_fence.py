#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Player 2 drawing-buffer fence (fw2/gfx/gfx.c gfx_set_target): the engine takes the drawing buffer (R_DBUF_CPU) per row, so a change made while commands are still queued sends them to the other buffer
(Talos v2 contract C-DBUF-4, finding D-T25 item 3: gfx_frame_begin and gfx_compose_begin had no fence before the write). The REAL gfx.c against a model of the slowest legal engine (sim/p2_gfx_fence_host.c)."""
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails += 1
with tempfile.TemporaryDirectory() as td:
    exe = Path(td) / "h"
    r = subprocess.run(["cc", "-O1", "-Wall", "-Werror", "-Wno-unused-function", "-Wno-unused-variable", "-DP2_DIAG=0", "-I", str(ROOT / "fw2"), "-I", str(ROOT / "fw2/cores"), "-o", str(exe), str(ROOT / "sim/p2_gfx_fence_host.c")], capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    out = subprocess.run([str(exe)], capture_output=True, text=True).stdout.split()
    v = {out[i]: int(out[i + 1]) for i in range(0, len(out), 2)}
check("frame begin is active", v["FRAME_BEGIN_ACTIVE"] == 1)
check("frame begin: no command is queued when the target changes", v["FRAME_BEGIN_BAD_TARGET"] == 0)
check("compose begin is active", v["COMPOSE_BEGIN_ACTIVE"] == 1)
check("compose begin: no command is queued when the target changes", v["COMPOSE_BEGIN_BAD_TARGET"] == 0)
check("compose present: no buffer-following command is queued at the target write (its copy blits are blit-class and may still be)", v["COMPOSE_PRESENT_BAD_TARGET"] == 0)
check("setting the target it already has costs no fence", v["SAME_TARGET_FENCES"] == 0)
check("a real target change fences first", v["CHANGE_TARGET_FENCES"] >= 1 and v["CHANGE_TARGET_BAD"] == 0)
check("no command is ever redirected", v["TOTAL_REDIRECTED_COMMANDS"] == 0)
print("PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
