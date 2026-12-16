#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Layer check for the meter code (docs/specs/features/meters/METER_MODULE_SPEC.md section 14): engine primitives <- meter_core <- meter modules <- host.
Fails if a lower layer reaches upward or a module reaches past its contract.

  fw2/cores/meter_core.h, fw2/cores/meter_module.h   portable: only <stdint.h>; no MMIO (REG(, R_*), no fb_*, no UI state, no float
The Player 2 meter modules (fw2/ui/meter_<key>.c) are held to their include contract by tools/check_deps.py.
"""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
bad = []


def strip(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return re.sub(r"//[^\n]*", "", s)


PORTABLE = [ROOT / "fw2" / "cores" / "meter_core.h", ROOT / "fw2" / "cores" / "meter_module.h"]
for core in PORTABLE:
    if not core.exists():
        continue
    t = strip(core.read_text())
    for inc in re.findall(r'#include\s*[<"]([^>"]+)[>"]', t):
        if inc != "stdint.h":
            bad.append(f"{core.name} includes {inc}: portable meter headers may only include <stdint.h>")
    for pat, why in [(r"\bREG\s*\(", "MMIO access"), (r"\bR_[A-Z0-9_]+\b", "a hardware register"), (r"\bfb_[a-z_]+\s*\(", "an engine call"),
                     (r"\bui_[a-z_]+\b", "player.c UI state"), (r"\b(float|double)\b", "floating point (rv32im has none)"),
                     (r"0xA0[0-9A-Fa-f]{6}", "a raw SDRAM address")]:
        if re.search(pat, t):
            bad.append(f"{core.name} uses {why}")

if bad:
    print("meter layer violations:\n  " + "\n  ".join(bad), file=sys.stderr)
    sys.exit(1)
print(f"meter layers OK ({sum(p.exists() for p in PORTABLE)} portable header(s))")
