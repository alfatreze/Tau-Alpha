#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera WP-20: static stack bound of the Mera decode call chain (contract M-104; plan section 1: worst stack <= 1.5 KB, Helix peak 1,672 B). Own code (Tau Alpha).

Method: compile the decoder's sources (fw2/decode/mp3v2/*.c and fw2/decode/poly_hw.c) with fw2/build.sh's exact flags plus -fstack-usage, so every
function's frame comes from the compiler (.su files; every entry must be "static": no alloca, no variable-length array); link them as the firmware does
(--gc-sections, entry points kept) and take the call graph from the linked code (`objdump -d`: every jal/jalr with a resolved target, tail calls included).
An indirect call (jalr through a register with no known target) or recursion makes the bound unknown, and the tool says so instead of reporting a number.
The bound of a root = its frame + the largest bound of its callees. Roots: mp3v2_decode_frame (every frame), mp3v2_init and mp3v2_reset (per track / seek).

  stack_bound.py [--json] [--src DIR]     (DIR: a tree with fw2/ and fw/, default this repository)
Library: bound(src=ROOT) -> {'roots': {name: (bytes, path)}, 'frames': {...}, 'unknown': [...]}."""
import json, os, re, shlex, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import toolchain
BIN = toolchain.riscv_bin()
SRCS = ["mp3v2_decode.c", "front_a.c", "front_b.c", "front_c.c", "imdct.c", "dct32.c", "unit_glue.c"]
ROOTS = ("mp3v2_decode_frame", "mp3v2_init", "mp3v2_reset")
GATE = 1536


def flags():
    """fw2/build.sh's CFLAGS and the Mera defines, read from the script so a change there is followed"""
    s = (ROOT / "fw2/build.sh").read_text()
    m = re.search(r"^CFLAGS=\((.*)\)$", s, re.M)
    cf = shlex.split(m.group(1))
    return cf + ["-DP2_COLD=1", "-DP2_MP3PLAY", "-DP2_LISTPLAY", "-DMP3V2_COLD_SECTION", "-DTAU_POLY_FW=1", "-DTAU_POLY_REQUIRED=1", "-DP2_DIAG=0"]


def bound(src=ROOT):
    src = Path(src)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td); objs = []
        files = [src / "fw2/decode/mp3v2" / n for n in SRCS] + [src / "fw2/decode/poly_hw.c"]
        for f in files:
            o = td / (f.stem + ".o")
            r = subprocess.run([str(BIN / "riscv-none-elf-gcc"), *flags(), "-I", str(src / "fw2/cores"), "-I", str(src / "fw"), "-fstack-usage", "-c", str(f), "-o", str(o)],
                               capture_output=True, text=True, cwd=td)
            if r.returncode: raise RuntimeError(r.stderr[-2000:])
            objs.append(o)
        frames, kinds = {}, {}
        for su in td.glob("*.su"):
            for l in su.read_text().splitlines():
                loc, n, kind = l.rsplit("\t", 2)
                name = re.sub(r"\.(constprop|isra|part)(\.\d+)?", "", loc.split(":")[-1])
                frames[name] = max(frames.get(name, 0), int(n)); kinds[name] = kind
        elf = td / "m.elf"
        keep = sum((["-Wl,-u," + r] for r in ROOTS), [])
        r = subprocess.run([str(BIN / "riscv-none-elf-gcc"), *flags(), "-Wl,--gc-sections", "-Wl,-e,mp3v2_decode_frame", *keep, "-Wl,--unresolved-symbols=ignore-all",
                            "-Wl,--no-warn-rwx-segments", "-o", str(elf), *map(str, objs), "-lgcc"], capture_output=True, text=True)
        if r.returncode: raise RuntimeError(r.stderr[-2000:])
        dis = subprocess.run([str(BIN / "riscv-none-elf-objdump"), "-d", "--no-show-raw-insn", str(elf)], capture_output=True, text=True, check=True).stdout
    calls, unknown, cur = {}, [], None
    for l in dis.splitlines():
        m = re.match(r"^[0-9a-f]+ <([^>]+)>:", l)
        if m: cur = re.sub(r"\.(constprop|isra|part)(\.\d+)?", "", m.group(1)); calls.setdefault(cur, set()); continue
        if not cur: continue
        m = re.search(r"\s(jal|jalr|jr|j)\s+(\S+)", l)
        if not m: continue
        op, args = m.group(1), m.group(2)
        t = re.search(r"<([^>+]+)(\+0x[0-9a-f]+)?>", l)
        tgt = re.sub(r"\.(constprop|isra|part)(\.\d+)?", "", t.group(1)) if t else None
        if op in ("jal", "jalr") or (op == "jr" and tgt):
            if tgt and tgt != cur: calls[cur].add(tgt)
            elif tgt == cur and not (t and t.group(2)): unknown.append(cur + ": calls itself")
            elif not tgt and not (op == "jalr" and args.startswith("ra")) and op != "jr": unknown.append("%s: indirect call %s" % (cur, l.strip()))
        elif op == "j" and tgt and tgt != cur and not t.group(2): calls[cur].add(tgt)            # a tail call to another function's entry
    # auipc+jalr pairs: objdump annotates the auipc with the target, the jalr with "# <target>"; the regex above takes the jalr's annotation
    memo, path, libgcc = {}, {}, set()
    def walk(f, stack=()):
        if f in stack: unknown.append("recursion: " + " -> ".join(stack + (f,))); return 0
        if f in memo: return memo[f]
        best, bp = 0, ()
        for c in calls.get(f, ()):
            b = walk(c, stack + (f,))
            if b > best: best, bp = b, path.get(c, (c,))
        if f not in frames and f in calls:
            if f.startswith("__") and not calls[f]: libgcc.add(f)             # a libgcc leaf routine (64-bit shifts): it keeps no frame, checked by its disassembly below
            else: unknown.append(f + ": no stack-usage entry")
        memo[f] = frames.get(f, 0) + best; path[f] = (f,) + bp
        return memo[f]
    roots = {r: (walk(r), path.get(r, (r,))) for r in ROOTS}
    not_static = sorted(n for n, k in kinds.items() if k != "static")
    for f in sorted(libgcc):                                                     # a leaf with no frame never moves sp
        body = dis.split("<%s>:" % f, 1)[1].split("\n\n", 1)[0]
        if re.search(r"\bsp\b", body): unknown.append(f + ": libgcc routine touches sp")
    return dict(roots=roots, frames=frames, unknown=sorted(set(unknown)), not_static=not_static, libgcc=sorted(libgcc), calls={k: sorted(v) for k, v in calls.items()})


def main(argv):
    src = Path(argv[argv.index("--src") + 1]) if "--src" in argv else ROOT
    b = bound(src)
    if "--json" in argv: print(json.dumps(b, indent=1)); return 0
    for r, (n, p) in b["roots"].items():
        print("%-20s %5d B  (gate %d)  %s" % (r, n, GATE, " -> ".join("%s(%d)" % (f, b["frames"].get(f, 0)) for f in p)))
    print("not static: %s" % (b["not_static"] or "none"))
    print("libgcc leaves (no frame): %s" % (", ".join(b["libgcc"]) or "none"))
    print("unknown: %s" % (b["unknown"] or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
