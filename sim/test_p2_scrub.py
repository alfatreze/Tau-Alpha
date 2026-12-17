#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host test for fw2/cores/scrub_core.h (scrub seek, docs/specs/features/playback/SCRUB_SEEK_SPEC.md): the step jump, the velocity curve against an independent float statement,
the clamps, the crossing time for tracks from 1 minute to 10 hours, tick-rate independence, ms to pairs, and the one-slot latest-wins seek request. Red then green: every mutant in
sim/mutants/scrub_core_h.mut must make the harness fail."""
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); import mutate     # mutant builds (sim/mutants/)

def build_run(bug, td):
    exe = Path(td) / ("h%d" % bug)
    r = subprocess.run(mutate.argv(["cc", "-O1", "-w", "-o", str(exe), str(ROOT / "sim/p2_scrub_harness.c"), "-lm"], bug), capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    return subprocess.run([str(exe)], capture_output=True, text=True)

def main():
    fails = 0
    with tempfile.TemporaryDirectory() as td:
        r = build_run(0, td); sys.stdout.write(r.stdout)
        if r.returncode: fails += 1
        ids = sorted(n for c in mutate.catalogue() if c["file"] == "fw2/cores/scrub_core.h" for n in c["mutants"])
        for n in ids:
            caught = build_run(n, td).returncode != 0
            print(("ok   " if caught else "FAIL ") + "mutant %d is caught" % n)
            if not caught: fails += 1
    print("PASSED" if not fails else "FAILED (%d)" % fails)
    sys.exit(1 if fails else 0)
if __name__ == "__main__": main()
