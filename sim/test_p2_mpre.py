#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Meter preset bookkeeping (fw2/ui/meters.c): select validates (out of range = the first, an unknown meter is ignored), next wraps at each meter's own count, the module is told every change, and the names come from the module.
Mutants: next skips one, no range check."""
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); import meters_src     # the meter host as one editable text (fw2/ui/meters*.c)
fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails += 1
sys.path.insert(0, str(ROOT / "tools"))
import tau_assets as ta
def build(td, mutant):
    d = Path(td)
    for sub in ("ui", "gfx", "platform", "cores", "generated", "sim", "transport"): (d / sub).mkdir()
    src = meters_src.load()
    if mutant == "skips": a = "(pre[cur] + 1u) % meters_npre(cur)"; assert a in src; src = src.replace(a, "(pre[cur] + 2u) % meters_npre(cur)")
    if mutant == "evict_newest": a = "if (s == TUNE_SLOTS) s = tune_newer ? 0u : 1u;"; assert a in src; src = src.replace(a, "if (s == TUNE_SLOTS) s = tune_newer ? 1u : 0u;")
    if mutant == "norange": a = "if (p >= meters_npre(m)) p = 0u;"; assert a in src; src = src.replace(a, "")
    if mutant == "offbyone": a = "const uint32_t at = e.off + p * e.psize"; assert a in src; src = src.replace(a, "const uint32_t at = e.off + 1u + p * e.psize")
    src.write(d / "ui")
    for f in ("ui/meters_settings.c", "ui/meters_settings.h", "cores/bytes_core.h", "cores/mset_file_core.h", "ui/meter_pack.h", "cores/lyrics_row.h", "cores/meter_desc_core.h", "cores/mpreset_core.h", "cores/mpreset_host.h", "cores/meter_pack_core.h", "cores/meterbin_core.h", "cores/shipped_meter_ids.h", "cores/library_core.h", "ui/meter.h", "ui/meters_toc.h", "ui/meters_stats.h", "ui/meters_cost.h", "gfx/gfx_engine.h", "transport/mp3play_status.h", "ui/theme.h", "gfx/gfx.h", "platform/mmio.h", "platform/platform.h", "platform/psram_alias.h", "ui/ui_consts.h", "cores/spectrum_core.h", "cores/metr_core.h", "cores/tune_core.h", "cores/meter_budget_core.h", "cores/pack_strike_core.h", "cores/audio_stats_core.h", "cores/helios_core.h", "cores/gfx_touch_core.h", "cores/trstr_core.h", "generated/meter_presets.h", "generated/lw_presets.h", "generated/meter_registry.h"): (d / f).write_text((ROOT / "fw2" / f).read_text())
    (d / "sim/h.c").write_text((ROOT / "sim/p2_mpre_harness.c").read_text().replace('"../fw2/ui/meters.c"', '"../ui/meters.c"'))
    (d / "sim/p2_dyn_register.h").write_text((ROOT / "sim/p2_dyn_register.h").read_text())
    sys.path.insert(0, str(ROOT / "tools/player2")); import meter_desc as _md
    for k in ("winamp_scope", "chladni", "layered_wave", "vu_master", "waterfall_grid"): (d / ("%s.desc" % k)).write_bytes(_md.for_meter(k))
    r = subprocess.run(["cc", "-std=gnu11", "-O1", "-w", "-DP2_HOST", "-include", str(ROOT / "sim/p2_host_regs.h"), "-o", str(d / "h"), str(d / "sim/h.c")], capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    return d
import json
sys.path.insert(0, str(ROOT / "tools/player2")); import meter_manifest as mm
def man(k): return mm.load(ROOT / "meters" / k / "meter.json")
DESCS = ["winamp_scope", "chladni", "layered_wave", "vu_master", "waterfall_grid"]
def vals(k, p): d = man(k); return " ".join(str(d["presets"][p]["values"][x["key"]]) for x in d["params"])
def dvals(k): return " ".join(str(x["default"]) for x in man(k)["params"])
GOOD = ["rows 5 count 6", "of3 0 of2 0", "mv3 " + dvals("layered_wave"), "chladni_after5 0 name DEFAULT", "mv2 " + dvals("chladni"), "vu_wrap 0", "bars_next 0 last0 0"]      # a meter has ONE preset of its own, DEFAULT (B-970): every selection is it and next wraps to it
def run_plain(d): return subprocess.run([str(d / "h"), "-"] + [str(d / ("%s.desc" % k)) for k in DESCS], capture_output=True, text=True).stdout.strip().split("\n")
KEYS = (("winamp_bars", 3), ("winamp_scope", 2), ("chladni", 4), ("layered_wave", 5), ("vu_master", 2), ("waterfall_grid", 3))      # every meter: Winamp Bars is built in, the others are rows through their descriptors
def metr_spec():
    reg = ta.registry(); ms = []
    for key, n in KEYS:
        ms.append({"key": key, "default_preset": n - 1, "presets": [{"name": "USER %d" % i, "values": dict(p["values"])} for i, p in enumerate(reg[key]["presets"][:n])]})
    return {"meters": ms}
def metr_expected(spec):
    reg = ta.registry(); out = ["loaded %d" % len(spec["meters"])]
    for m, e in enumerate(spec["meters"]):      # METR presets apply to every meter: the built-in Winamp Bars when it is selected, a pack meter again right after its pack is loaded (P2.4)
        keys = [p["key"] for p in reg[e["key"]]["params"]]
        out.append(f"meter {m} npre {len(e['presets'])} boot {e['default_preset']}")
        for p in e["presets"]: out.append(p["name"] + "".join(" %d" % p["values"][k] for k in keys))
    return out
def run_metr(d, blob):
    f = d / "metr.bin"; f.write_bytes(blob)
    return subprocess.run([str(d / "h"), str(f)] + [str(d / ("%s.desc" % k)) for k in DESCS], capture_output=True, text=True).stdout.strip().split("\n")
def run_tune(d): return subprocess.run([str(d / "h"), "-t"] + [str(d / ("%s.desc" % k)) for k in DESCS], capture_output=True, text=True).stdout.strip().split("\n")
GOOD_TUNE = ["empty A 99 B 99 newer 0", "tuned 1 A 1 B 99 newer 0", "tuned 2 A 1 B 2 newer 1", "tuned 3 evicts the oldest A 3 B 2 newer 0", "tuned 2 again replaces its own slot A 3 B 2 newer 1",
             "preset of 3 reselected drops its tuning A 99 B 2 newer 1", "both presets reselected A 99 B 99 newer 1", "boot restore A 99 B 2 newer 1", "restored custom2 1 custom1 0 v2 1"]
with tempfile.TemporaryDirectory() as td:
    d = build(td, None)
    check("the tuning pool: two slots, a meter keeps its own slot, the one saved least recently is evicted, a reselected preset drops its tuning, a boot restores what its preset still matches", run_tune(d) == GOOD_TUNE)
    check("select validates, next wraps per meter, names come from the module", run_plain(d) == GOOD)
    spec = metr_spec(); blob = ta.pack_meters(spec)
    check("a METR file replaces the presets: counts, names, values and boot presets equal the Python writer's", run_metr(d, blob) == metr_expected(spec))
with tempfile.TemporaryDirectory() as td: check("mutant evict_newest (the pool evicts the slot saved last) is caught", run_tune(build(td, "evict_newest")) != GOOD_TUNE)
# (the mutants "skips" and "norange" need a meter with several presets: since B-970 only the preset FILES give a list, covered in test_p2_mpreset_meters)
with tempfile.TemporaryDirectory() as td:
    d = build(td, "offbyone"); check("mutant offbyone (a preset is read from the wrong byte) is caught", run_metr(d, ta.pack_meters(metr_spec())) != metr_expected(metr_spec()))
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
