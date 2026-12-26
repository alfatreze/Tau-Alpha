#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The per-meter draw-command budget (fw2/cores/meter_budget_core.h, used by fw2/ui/meters.c; manifest p2.cmds): the commands a drawn tick issues (the gfx_cmds counter, which every engine command passes) are judged
against the meter's ceiling. A tick over it raises the meter's own degrade level (0..2: every 2nd / 4th window drawn, the meter is told through mtr_in_t.degrade); MB_RECOVER clean ticks lower it again; a forced repaint is not
judged; the governor's level wins when it is higher; the meter on screen has its own level, a swap is a new start (the level is part of the one active-meter record, P2.4). Beam exposure: the rows a tick wrote (gfx_touch) against the beam (helios_core.h): inside = exposed, ahead / behind / blanking / no counter / nothing visible / stash only = not. Mutants: a tick exactly at the ceiling counts as over; no hysteresis; nothing is judged; forced repaints are judged; the own level is ignored."""
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); import meters_src     # the meter host as one editable text (fw2/ui/meters*.c)
sys.path.insert(0, str(ROOT / "sim")); import mutate     # mutant builds (sim/mutants/)
fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails += 1
def build(td, mutant):
    d = Path(td)
    for sub in ("ui", "gfx", "platform", "cores", "generated", "sim", "transport"): (d / sub).mkdir()
    src = meters_src.load()
    if mutant == "nojudge": a = "mb_judge(&act.budget, meter_stats.cmds_last, cmd_limit_of(cur));"; assert a in src; src = src.replace(a, "")
    if mutant == "judgeforce": a = "if (!in.force) { mb_judge("; assert a in src; src = src.replace(a, "if (1) { mb_judge(")
    if mutant == "ownignored": a = "mb_effective(mp3play_degrade_now(), act.budget.level)"; assert a in src; src = src.replace(a, "mp3play_degrade_now()")
    if mutant == "noexpose": a = "if (!hl_rows_safe("; assert a in src; src = src.replace(a, "if (0 && !hl_rows_safe(")
    if mutant == "exposeall": a = "if (!hl_rows_safe("; assert a in src; src = src.replace(a, "if (1 || !hl_rows_safe(")
    bug = {"atceiling": 1, "nohysteresis": 2}.get(mutant, 0)       # mutants 1 and 2 of the copied sources (sim/mutants/meter_budget_core_h.mut)
    src.write(d / "ui")
    files = ("ui/meters_settings.c", "ui/meters_settings.h", "cores/bytes_core.h", "cores/mset_file_core.h", "ui/meter_pack.h", "cores/lyrics_row.h", "cores/meter_desc_core.h", "cores/mpreset_core.h", "cores/mpreset_host.h", "cores/meter_pack_core.h", "cores/meterbin_core.h", "cores/shipped_meter_ids.h", "cores/library_core.h", "ui/meter.h", "ui/meters_toc.h", "ui/meters_stats.h", "ui/meters_cost.h", "gfx/gfx_engine.h", "transport/mp3play_status.h", "ui/theme.h", "gfx/gfx.h", "platform/mmio.h", "platform/platform.h", "platform/psram_alias.h", "ui/ui_consts.h", "cores/spectrum_core.h", "cores/metr_core.h", "cores/tune_core.h", "cores/meter_budget_core.h", "cores/pack_strike_core.h", "cores/audio_stats_core.h", "cores/helios_core.h", "cores/gfx_touch_core.h", "cores/trstr_core.h", "generated/meter_presets.h", "generated/lw_presets.h", "generated/meter_registry.h")
    for f, text in mutate.texts(["fw2/" + f for f in files], bug).items(): (d / f[4:]).write_text(text)
    (d / "sim/h.c").write_text((ROOT / "sim/p2_meter_budget_harness.c").read_text().replace('"../fw2/ui/meters.c"', '"../ui/meters.c"').replace('"../fw2/cores/gfx_touch_core.h"', '"../cores/gfx_touch_core.h"').replace('"../fw2/generated/meter_registry.h"', '"../generated/meter_registry.h"').replace('"../fw2/cores/meter_pack_core.h"', '"../cores/meter_pack_core.h"').replace('"../fw2/ui/meter.h"', '"../ui/meter.h"'))
    (d / "sim/p2_dyn_register.h").write_text((ROOT / "sim/p2_dyn_register.h").read_text())
    r = subprocess.run(["cc", "-std=gnu11", "-O1", "-w", "-DP2_HOST", "-include", str(ROOT / "sim/p2_host_regs.h"), "-o", str(d / "h"), str(d / "sim/h.c")], capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    return d
sys.path.insert(0, str(ROOT / "tools/player2")); import meter_desc as _md
def run(d):
    (d / "vu.desc").write_bytes(_md.for_meter("vu_master"))
    return subprocess.run([str(d / "h"), str(d / "vu.desc")], capture_output=True, text=True).stdout.strip().split("\n")
import re
B = int(re.search(r"meter_cmd_budget\[METER_N\] = \{ (\d+)", (ROOT / "fw2/generated/meter_registry.h").read_text()).group(1))       # Winamp Bars' ceiling (the first meter): the expectations follow the manifest
GOOD = [g.replace("@B1", str(B + 1)).replace("@B", str(B)) for g in ['ceiling bars @B', 'inside self 0 over 0 last @B', 'exactly at the ceiling: self 0 over 0', 'one over: self 1 over 1', 'max @B1', 'over for 8 windows: drawn 3 self 2', 'the meter was told degrade 2', 'a forced repaint is not judged: over 4 self 2', 'back inside for 64 windows: drawn 16 self 1', 'and a while longer: self 0', "the governor's level wins when higher: told 1", 'the meter on screen has its own level: vu self 1', 'a swap is a new start: bars self 0', 'beam inside: rows 50-150 direct 1 exposed 1', 'beam well ahead of the rows: direct 1 exposed 0', 'beam already past: direct 1 exposed 0', 'vertical blanking: direct 1 exposed 0', 'no beam counter: direct 1 exposed 0', 'nothing visible drawn: rows 0 direct 0', 'stash rows only: direct 0 exposed 0']]
with tempfile.TemporaryDirectory() as td:
    out = run(build(td, None))
    for g, o in zip(GOOD, out): check(g, g == o)
    check("every step printed", len(out) == len(GOOD))
for m, name in (("atceiling", "a tick exactly at the ceiling counts as over"), ("nohysteresis", "one good tick lowers the level"), ("nojudge", "nothing is judged"), ("judgeforce", "forced repaints are judged"), ("ownignored", "the own level is ignored"), ("noexpose", "the beam exposure is never counted"), ("exposeall", "every direct tick counts as exposed")):
    with tempfile.TemporaryDirectory() as td:
        check("mutant (%s) is caught" % name, run(build(td, m)) != GOOD)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
