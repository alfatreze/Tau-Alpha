#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The firmware's crossfeed register bits (fw2/cores/xfeed_core.h) against the model of the SoC's R_AUDIO_CFG lines, which are also read from tau_soc.v so that a change there is seen here."""
import subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import toolchain

soc = (ROOT / "src/fpga/core/tau_soc.v").read_text()
fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails += 1


check("tau_soc.v: the write loads the preset from bits 3:2 only with bit 7", "R_AUDIO_CFG: begin audio16_reg <= dDAT_MOSI[0]; if (dDAT_MOSI[7]) xf_mode_reg <= dDAT_MOSI[3:2]; end" in soc)
check("tau_soc.v: the read gives built-in (bit 4), preset (3:2), slot switch (1) and slot (0)",
      "R_AUDIO_CFG:   mmio_rdata = {27'd0, (CROSSFEED_ENABLE != 0), (CROSSFEED_ENABLE != 0) ? xf_mode_reg : 2'd0, (AUDIO16_ENABLE != 0), audio_full16};" in soc)

SRC = r'''#include <stdio.h>
#include "../fw2/cores/xfeed_core.h"
int main(void) { for (unsigned m = 0; m < 5; m++) for (unsigned c = 0; c < 32; c++) printf("%u %u %u %u %u\n", m, c, xf_word(m, c), xf_mode(c), (unsigned)xf_present(c)); return 0; }
'''
with tempfile.TemporaryDirectory() as td:
    c = Path(td) / "x.c"; c.write_text(SRC.replace("../fw2", str(ROOT / "fw2")))
    exe = Path(td) / "x"
    subprocess.run(["cc", "-Wall", "-Werror", "-o", str(exe), str(c)], env=toolchain.host_env(), check=True)
    rows = [tuple(map(int, ln.split())) for ln in subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.splitlines()]
check("a write always loads, carries the preset (out of range = off) and keeps the slot bit",
      len(rows) == 160 and all(w == (0x80 | ((m if m < 4 else 0) << 2) | (cfg & 1)) for m, cfg, w, _, _ in rows))
check("the preset and built-in bits are read back", all(md == (cfg >> 2) & 3 and pr == (cfg >> 4) & 1 for _, cfg, _, md, pr in rows))
print("FAILED" if fails else "PASSED", fails)
sys.exit(1 if fails else 0)
