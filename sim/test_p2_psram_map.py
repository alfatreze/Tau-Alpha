#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""No two users of PSRAM may share bytes. The table below is the map: each region's address is read from the source that owns it, so a moved constant is seen; every PSRAM address literal in fw2/ must be a region's start.
(B-1455: the statistics, Up next and playlist buffers had been put inside the meter presets' region.)"""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = {"PS_BASE": 0xA4000000}
# (name, file, define, size in bytes)
MAP = [
    ("library index", "fw2/stream/library.c", "LIB_IMG", 0x400000),
    ("name sidecar", "fw2/stream/library.c", "NAMES_IMG", 0x100000),
    ("play queue", "fw2/stream/library.c", "LIB_Q", 0x8000),
    ("natural order", "fw2/stream/library.c", "LIB_ORIG", 0x8000),
    ("assets staging", "fw2/stream/assets.c", "ASSETS_PSRAM_BASE", 0x10000),
    ("report scratch", "fw2/diagnostics/report_page.c", "PS_SCRATCH", 0x10000),
    ("tone presets", "fw2/aout/halcyon.c", "HAL_PRST_PSRAM", 0x10000),
    ("meter presets (METR)", "fw2/platform/psram_alias.h", "PSRAM_METR", 0x10000),
    ("meter state", "fw2/platform/link.ld", "psram_state", 0x2000),
    ("statistics lists", "fw2/transport/ustate.c", "ST_IDS", 0x100),
    ("statistics keys", "fw2/transport/ustate.c", "ST_KEYS", 0x100),
    ("statistics run", "fw2/transport/ustate.c", "ST_RUN_AT", 0x200),
    ("up next", "fw2/transport/mp3play.c", "q.up", 0x208),
    ("playlists", "fw2/transport/ustate.c", "UL_BUF", 10156),
    ("playlist keys", "fw2/stream/library.c", "UL_WANT", 300 * 8),
    ("playlist ids", "fw2/stream/library.c", "UL_IDS", 300 * 2),
    ("lyrics words", "fw2/ui/lyrics_host.c", "LY_BUF", 16384),
    ("lyrics lines", "fw2/ui/lyrics_host.c", "LY_AT", 800),
    ("user themes", "fw2/ui/theme.c", "TH_USER_AT", 724),
    ("glyph cell cache", "fw2/gfx/cjk.c", "CJK_CACHE_AT", 1524),
    ("language file", "fw2/ui/lang.c", "LANG_AT", 0x20000),
    ("tempo left", "fw2/transport/mp3play_internal.h", "TEMPO_PS_L", 0x10000),
    ("tempo right", "fw2/transport/mp3play_internal.h", "TEMPO_PS_R", 0x10000),
    ("cold image", "fw2/platform/link.ld", "pcode", 0x100000),
    ("meter bin TOC", "fw2/platform/psram_alias.h", "PSRAM_MTOC", 0x10000),
    ("meter bin previews", "fw2/platform/psram_alias.h", "PSRAM_MPV", 0x50000),
    ("meter window", "fw2/cores/meterbin_core.h", "MB_WINDOW", 0x10000),
    ("user state", "fw2/transport/ustate.c", "US_PSRAM", 0x20000),
]
# the same bytes named twice on purpose, and names that are not regions of their own
ALIASES = {("fw2/cores/meter_pack_core.h", "MTR_PACK_SLOT_BASE"), ("fw2/platform/link.ld", "pcold"), ("fw2/aout/aout.c", "P2_RING_WINDOW")}
LIT = re.compile(r"0x(?:A4|24)[0-9A-Fa-f]{6}(?=u?\b)|PS_BASE \+ 0x[0-9A-Fa-f]+")


def value(tok):
    if tok.startswith("PS_BASE"): return BASE["PS_BASE"] + int(tok.split("0x")[1], 16)
    return int(tok, 16) | 0x80000000


def code_lines(p):
    return [re.sub(r"/\*.*?\*/|//.*", "", ln).split("/*")[0] for ln in p.read_text(errors="replace").splitlines()]


def address(f, name):
    for ln in code_lines(ROOT / f):
        if re.search(r"(#define\s+%s\b|^\s*%s\s*:|\b%s\s*=)" % ((re.escape(name),) * 3), ln):
            m = LIT.search(ln)
            if m: return value(m.group(0))
    raise SystemExit(f"FAIL: {name} not found in {f}")


fails = 0


def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ((" " + str(extra)) if (extra and not ok) else ""))
    if not ok: fails += 1


def overlaps(regions):
    r = sorted(regions)
    return [f"{a[2]} ({a[0]:#x}..{a[1]:#x}) and {b[2]} ({b[0]:#x})" for a, b in zip(r, r[1:]) if b[0] < a[1]]


regions = [(address(f, n), address(f, n) + size, label) for label, f, n, size in MAP]
check("no two regions share a byte", not overlaps(regions), overlaps(regions))
check("the check sees an overlap (red)", bool(overlaps(regions + [(0xA4550400, 0xA4550608, "a buffer inside METR")])))
known = {value(f"{a:#x}") for a, _b, _n in regions} | {address(f, n) for f, n in ALIASES}
stray = []
for p in sorted(ROOT.glob("fw2/**/*")):
    if p.suffix not in (".c", ".h", ".ld") or "generated" in p.parts: continue
    for i, ln in enumerate(code_lines(p), 1):
        if "PSRAM_DATA_ALIAS_BIT" in ln or "define PS_BASE" in ln: continue
        stray += [f"{p.relative_to(ROOT)}:{i} {m.group(0)}" for m in LIT.finditer(ln) if value(m.group(0)) not in known]
check("every PSRAM address in fw2/ is a region of the map", not stray, stray[:8])
print("FAILED" if fails else "PASSED", fails)
sys.exit(1 if fails else 0)
