#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host test for fw2/cores/cue_seg_core.h (cue tracks in the transport, docs/specs/features/library/CUE_CHAPTERS_SCOPE.md sections 5.3 and 6): plain tracks seek as before, segments are held inside
themselves, and a pump model with random frame sizes hands one segment over to the next without a seam and cuts one that nothing continues. Red then green: every mutant in
sim/mutants/cue_seg_core_h.mut must make the harness fail."""
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); import mutate     # mutant builds (sim/mutants/)

def build_run(bug, td):
    exe = Path(td) / ("h%d" % bug)
    r = subprocess.run(mutate.argv(["cc", "-O1", "-w", "-o", str(exe), str(ROOT / "sim/p2_cue_seg_harness.c"), "-lm"], bug), capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    return subprocess.run([str(exe)], capture_output=True, text=True)

def main():
    fails = 0
    with tempfile.TemporaryDirectory() as td:
        r = build_run(0, td); sys.stdout.write(r.stdout)
        if r.returncode: fails += 1
        ids = sorted(n for c in mutate.catalogue() if c["file"] == "fw2/cores/cue_seg_core.h" for n in c["mutants"])
        for n in ids:
            caught = build_run(n, td).returncode != 0
            print(("ok   " if caught else "FAIL ") + "mutant %d is caught" % n)
            if not caught: fails += 1
    print("PASSED" if not fails else "FAILED (%d)" % fails)
    sys.exit(1 if fails else 0)
if __name__ == "__main__": main()
