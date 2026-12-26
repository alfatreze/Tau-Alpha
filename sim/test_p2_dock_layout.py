#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The docked player (P2_WIDE=1), the parts that are pure logic: the picture grids have three columns at 400 and five at 640 (fw2/cores/grid_core.h), every step stays inside the grid and both
directions undo each other, and Settings > Appearance has DOCKED VIEW in the wide build only. The positions of the layouts are checked by sim/test_p2_layout.py; what is drawn, by nothing in this suite."""
import subprocess, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parents[1]
SRC = r'''
#include <stdio.h>
#include <string.h>
#include "menupages_core.h"
#if P2_WIDE
uint16_t gfx_scr_w = 400;
#endif
static int grid(void)
{
    int bad = 0;
    for (uint32_t n = 1; n <= 30; n++) for (uint32_t s = 0; s < n; s++) {
        const uint32_t r = mg_grid_step(s, n, 1, 0), l = mg_grid_step(s, n, -1, 0), d = mg_grid_step(s, n, 0, 1), u = mg_grid_step(s, n, 0, -1);
        if (r >= n || l >= n || d >= n || u >= n) bad++;
        if (mg_grid_step(r, n, -1, 0) != s || mg_grid_step(l, n, 1, 0) != s) bad++;
        if (s + MG_COLS < n && d != s + MG_COLS) bad++;                       /* down is the tile below */
        if (s >= MG_COLS && u != s - MG_COLS) bad++;
    }
    return bad;
}
int main(void)
{
    int dock = 0, k = 0;
    for (unsigned i = 0; i < sizeof mg_appear_rows / sizeof mg_appear_rows[0]; i++) if (!strcmp(mg_appear_rows[i].label, "DOCKED VIEW")) { dock++; k = (int)i; }
    printf("dock %d after %s\n", dock, k ? mg_appear_rows[k - 1].label : "-");
    printf("cols %u themes %u meters %u bad %d\n", (unsigned)MG_COLS, (unsigned)MG_VIS_TGRID, (unsigned)MG_VIS_MGRID, grid());
#if P2_WIDE
    gfx_scr_w = 640;
    printf("cols %u themes %u meters %u bad %d\n", (unsigned)MG_COLS, (unsigned)MG_VIS_TGRID, (unsigned)MG_VIS_MGRID, grid());
#endif
    return 0;
}
'''
fails = 0
def check(n, ok, x=""):
    global fails
    print(("ok   " if ok else "FAIL ") + n + ("" if ok else "  " + str(x))); fails += not ok
def run(wide, src=SRC, core=None):
    with tempfile.TemporaryDirectory() as t:
        t = Path(t); (t / "h.c").write_text(src)
        if core: (t / "grid_core.h").write_text(core)
        inc = ["-I", str(t)] if core else []
        if core:
            for p in (R / "fw2/cores").glob("*.h"):
                if p.name != "grid_core.h": (t / p.name).write_text(p.read_text())
        else: inc = ["-I", str(R / "fw2/cores")]
        r = subprocess.run(["cc", "-std=gnu11", "-w", "-DP2_DIAG=0", "-DP2_WIDE=%d" % wide, *inc, "-o", str(t / "h"), str(t / "h.c")], capture_output=True, text=True)
        if r.returncode: print(r.stderr); sys.exit(1)
        return subprocess.run([str(t / "h")], capture_output=True, text=True).stdout.splitlines()
a, b = run(0), run(1)
check("the handheld build: no DOCKED VIEW row, grids of three columns", a == ["dock 0 after -", "cols 3 themes 12 meters 9 bad 0"], a)
check("the wide build: one DOCKED VIEW row, after FONT", b[0] == "dock 1 after FONT", b)
check("the wide build at 400: the handheld grids", b[1] == a[1], b)
check("the wide build at 640: five columns, 20 themes and 15 meters on a page, every step right", b[2] == "cols 5 themes 20 meters 15 bad 0", b)
g = (R / "fw2/cores/grid_core.h").read_text(); s = "sel / MG_COLS, last"; assert s in g
check("control: a grid that steps by three columns at 640 is caught", run(1, core=g.replace(s, "sel / 3u, last"))[2].split()[-1] != "0")
# a pack gets the docked width only when it says it can take it (ABI 1.4): every shipped one does, and the arrays sized by the width hold 640 columns
import re
rd = lambda f: (R / f).read_text()
core, packs, tick = rd("fw2/cores/meter_pack_core.h"), rd("fw2/ui/meters_packs.c"), rd("fw2/ui/meters_tick.c")
wide = int(re.search(r"#define MTR_PACK_WIDE_MINOR (\d+)u", core).group(1))
check("a pack below the wide minor stays 400 wide, in the middle", "act.wide = (uint8_t)((r->abi & 0xFFu) >= MTR_PACK_WIDE_MINOR);" in packs and "!act.wide && bw > MTR_BOX_MAX ? MTR_BOX_MAX : bw" in tick)
for k in ("winamp_bars", "winamp_scope", "vu_master", "chladni", "layered_wave", "waterfall_grid", "sound_map", "lyrics"):
    m = re.search(r"#define MTR_PACK_NEEDS_MINOR (\d+)", rd("fw2/ui/meter_pack_%s.c" % k)); check("%s takes the docked width" % k, m and int(m.group(1)) == wide, m and m.group(0))
num = lambda f, n: int(re.search(r"#define %s\s+(\d+)u" % n, rd(f)).group(1))
check("the grids hold every cell of 640 x 323 at the smallest cell", num("fw2/ui/meter_waterfall_grid.c", "WF_COLS") >= 640 // 6 and num("fw2/ui/meter_sound_map.c", "SMP_COLS") >= 640 // 6 and num("fw2/ui/meter_sound_map.c", "SMP_HIST") >= 640 // 6)
print("PASSED" if not fails else "FAILED"); sys.exit(bool(fails))
