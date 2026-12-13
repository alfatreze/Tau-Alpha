#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""B-1213: re-derives the CPU bus costs (sim/run_soc_cycles.py --check, ~30 s of Icarus) and fails when the shipped RTL's cache fill, store, MMIO or uncached-alias cost moves from the recorded numbers."""
import shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
if not shutil.which("iverilog") or not shutil.which("vvp"):
    print("iverilog absent: skipped"); sys.exit(0)
r = subprocess.run([sys.executable, str(ROOT / "sim" / "run_soc_cycles.py"), "--check"], cwd=ROOT, capture_output=True, text=True)
print(r.stdout[-600:], r.stderr[-1500:])
sys.exit(0 if r.returncode == 0 and "PASSED: run_soc_cycles" in r.stdout else 1)
