#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Player 2 dependency rule (docs/specs/reference/PLAYER_V2_SPEC.md section 4): every `#include "..."` between fw2 modules must follow the allowed-dependency table, and the module
graph must have no cycle. `app` may call everything; nothing calls `app`; `cores`, `platform` and `counters` call only `cores`; diagnostics is a leaf that nothing
else includes. Usage: check_deps.py [fw2-dir]  (default ../fw2); exit 1 and a list of violations if the rule is broken.

Every include is in the model (B-1314): a quoted include resolves exactly as fw2/build.sh compiles it (the including file's directory, then fw2/cores, the build's only
-I) or it is a violation (no silent skip, no guessing by file name); an angle-bracket include may name only the freestanding C headers in SYSTEM_OK; generated/ files
may include only generated/ and cores/. A dependency can also hide in an `extern` declared inside a .c or .inc file (it needs no include): that is refused too, every
cross-file declaration lives in a header (the owner's), except the recorded EXTERN_OK lines. Writes to another module's variables: tools/check_writes.py.
Limits: an include inside `#if 0` still counts (conservative); a function prototype written in a .c file without `extern` is not detected."""
import re, sys
from pathlib import Path

ALLOWED = {
    "app":         {"transport", "queue", "ui", "settings", "decode", "stream", "aout", "gfx", "art", "diagnostics", "platform", "counters", "cores"},
    "transport":   {"decode", "stream", "aout", "queue", "platform", "counters", "cores"},
    "queue":       {"platform", "counters", "cores"},
    "ui":          {"transport", "settings", "aout", "gfx", "art", "queue", "platform", "counters", "cores"},
    "settings":    {"platform", "counters", "cores"},
    "decode":      {"stream", "platform", "counters", "cores"},
    "stream":      {"platform", "counters", "cores"},
    "aout":        {"platform", "counters", "cores"},
    "gfx":         {"platform", "counters", "cores"},
    "art":         {"gfx", "stream", "platform", "counters", "cores"},
    "diagnostics": {"transport", "queue", "ui", "settings", "decode", "stream", "aout", "gfx", "art", "platform", "counters", "cores"},
    "platform":    {"cores"},
    "counters":    {"cores"},
    "cores":       {"cores"},
    "generated":   {"cores"},
}
INC_DIRS = ("cores",)                                     # fw2/build.sh's -I list (INCS), searched after the including file's own directory
SYSTEM_OK = {"stdint.h", "stddef.h", "stdlib.h"}          # the freestanding headers fw2 uses (stdlib.h: abs/labs only, inlined by the compiler)
# `extern` inside a .c/.inc file: allowed only here, by file and symbol, with the reason.
EXTERN_OK = {
    ("decode/mp3v2/mp3v2_decode.c", "mp3v2_prof_back"): "the rv32 counting build's hook (MP3V2_DEC_PROFILE, tools/mp3v2/decode_rv32.c defines it); not in the firmware",
    ("ui/meter_layered_wave.c", "_pack_pstate_start"): "a meter built as a pack links against the pack script, not fw2/platform/link.ld; a meter may not include platform/linker_syms.h",
    ("ui/meter_layered_wave.c", "__psram_state_start"): "the same meter source built into the firmware (one declaration line for both builds of the meter)",
    ("ui/meters_registry.c", "*"): "the DECL X-macro over the generated METER_LIST declares each built-in meter's entry points (ui declaring ui, one line per manifest)",
}

# The meter module rule (docs/archive/finished/METERS_PLAYER2_PLAN.md): a meter (fw2/ui/meter_<key>.c) draws through gfx, reads its inputs from meter.h and the theme roles, and takes its logic from cores. It may include
# only these; it must not reach transport, settings, aout, art, queue, stream, diagnostics, the platform beyond the register map, or another meter. (Its own body, ui/<key>.inc, is allowed.) Nothing outside fw2/ may be included (the old player's fw/ tree is gone: its live cores are in fw2/cores).
METER_OK_FILES = {"ui/meter_grid.h", "ui/meter.h", "ui/theme.h", "platform/mmio.h"}
METER_OK_DIRS = {"gfx", "cores", "generated"}
def meter_violations(f, root, text):
    out = []
    for line_no, line in enumerate(text.splitlines(), 1):
        m = re.match(r'\s*#\s*include\s+"([^"]+)"', line)
        if not m: continue
        inc = m.group(1); tgt = (f.parent / inc).resolve()
        try: rel = tgt.relative_to(root.resolve()).as_posix()
        except ValueError:
            out.append(f"{f.relative_to(root)}:{line_no}: a meter module may not include a header outside fw2/ ({inc})")
            continue
        if rel in METER_OK_FILES or rel.split("/")[0] in METER_OK_DIRS: continue
        if rel == "ui/" + f.name[len("meter_"):-2] + ".inc": continue
        if f.name.startswith("meter_pack_") and rel in ("ui/meter_pack.h", "ui/meter_" + f.name[len("meter_pack_"):-2].removesuffix("_hang") + ".c", "ui/" + f.name.replace("_hang.c", ".c")): continue      # a pack's entry source: the pack ABI and the meter's own source                  # a meter's own body (meter_layered_wave.c includes layered_wave.inc)
        out.append(f"{f.relative_to(root)}:{line_no}: a meter module may include only meter.h, theme.h, gfx/, platform/mmio.h, cores/ and generated/ ({inc})")
    return out

# The one recorded exception (owner decision D-C14, Mera WP-19): the MP3 frame driver in cores/ is "pure glue" over a decoder and includes the decoder's
# pure-types API header (decode/mp3v2/mp3v2_api.h, the contract's driver/decoder boundary). Exactly this
# file -> this header is exempt (not the rest of decode/, not any other cores file); the edge is also left out of the cycle graph.
PAIR_OK = {("cores/mp3_frames_core.h", "decode/mp3v2/mp3v2_api.h")}

def module_of(path, root):
    rel = path.relative_to(root)
    return rel.parts[0] if len(rel.parts) > 1 else None

def scan(root):
    edges, viol, unknown = {}, [], set()
    for f in sorted(root.rglob("*")):
        if f.suffix not in (".c", ".h", ".inc", ".S") or not f.is_file(): continue
        src = module_of(f, root)
        if src is None: continue
        if src not in ALLOWED: unknown.add(src); continue
        text = re.sub(r"/\*.*?\*/", "", f.read_text(), flags=re.S)
        if src == "ui" and f.name.startswith("meter_") and f.suffix == ".c": viol.extend(meter_violations(f, root, text))
        rel_f = f.relative_to(root).as_posix()
        for line_no, line in enumerate(text.splitlines(), 1):
            me = re.search(r"(?:^|[;{])\s*extern\b([^;]*;)", line.split("//")[0]) if f.suffix in (".c", ".inc") else None
            if me:
                names = re.findall(r"(\w+)\s*(?:\[[^\]]*\]\s*)*(?:\(|,|;)", me.group(1))
                if (rel_f, "*") not in EXTERN_OK and (not names or (rel_f, names[0]) not in EXTERN_OK):
                    viol.append(f"{rel_f}:{line_no}: an extern declared in a .c/.inc file hides a dependency; declare it in its owner's header and include that ({line.strip()[:80]})")
            ma = re.match(r'\s*#\s*include\s*<([^>]+)>', line)
            if ma:
                if ma.group(1) not in SYSTEM_OK: viol.append(f"{rel_f}:{line_no}: <{ma.group(1)}> is not one of the freestanding headers fw2 may use ({', '.join(sorted(SYSTEM_OK))})")
                continue
            if re.match(r'\s*#\s*include\b', line) and not re.match(r'\s*#\s*include\s+"([^"]+)"', line):
                viol.append(f"{rel_f}:{line_no}: an include the checker cannot read ({line.strip()[:60]})"); continue
            m = re.match(r'\s*#\s*include\s+"([^"]+)"', line)
            if not m: continue
            inc = m.group(1)
            cand = [f.parent / inc] + [root / d / inc for d in INC_DIRS]
            tgt = next((c for c in cand if c.exists()), None)
            if tgt is None:
                viol.append(f"{rel_f}:{line_no}: \"{inc}\" does not resolve as fw2/build.sh compiles it (the file's directory, then {', '.join('fw2/' + d for d in INC_DIRS)})"); continue
            try: dst = module_of(tgt.resolve(), root.resolve())
            except ValueError:                             # a header outside fw2/: the firmware is one tree (the old fw/ leftovers moved into it, B-1312)
                viol.append(f"{f.relative_to(root)}:{line_no}: includes a header outside fw2/ ({inc})"); continue
            if dst is None or dst == src or (dst == "generated" and src != "generated"): continue
            if (f.relative_to(root).as_posix(), tgt.resolve().relative_to(root.resolve()).as_posix()) in PAIR_OK: continue
            edges.setdefault(src, set()).add(dst)
            if dst not in ALLOWED.get(src, set()):
                viol.append(f"{f.relative_to(root)}:{line_no}: {src} may not include {dst} ({inc})")
    # cycles
    state = {}
    def dfs(n, stack):
        state[n] = 1
        for m in sorted(edges.get(n, ())):
            if state.get(m) == 1: viol.append("cycle: " + " -> ".join(stack + [n, m]))
            elif m not in state: dfs(m, stack + [n])
        state[n] = 2
    for n in sorted(edges):
        if n not in state: dfs(n, [])
    for u in sorted(unknown): viol.append(f"unknown module directory fw2/{u} (add it to the table in tools/check_deps.py and to the spec)")
    return edges, viol

def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "fw2"
    edges, viol = scan(root)
    for v in viol: print("VIOLATION:", v)
    print(f"check_deps: {'FAIL' if viol else 'OK'} ({sum(len(v) for v in edges.values())} module edges)")
    return 1 if viol else 0

if __name__ == "__main__": sys.exit(main())
