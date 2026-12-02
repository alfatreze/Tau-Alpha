#!/usr/bin/env python3
"""Mera WP-20: linked size of the MP3 decoder by function and table, measured from a built Player 2 image (own code, Tau Alpha).

Reads `nm -S` of the linked fw2.elf and of each decoder object (fw2/build.sh compiles every source to OUT/obj/<name>.o), so every byte is attributed to the symbol
the linker kept (sections dropped by --gc-sections are not counted). Hot = an address in the 192 KB on-chip RAM; cold = the PSRAM image (.cold_text/.cold_data).

  size_attrib.py <player2-out-dir> [--json] [--min N] [obj ...]      (default objects: Mera's seven stage files and the unit driver; with MP3V2=0 pass Helix's)
Library: attribute(out_dir, objs) -> {obj: [(size, name, type, addr)]}, totals(rows) -> (hot, cold)."""
import json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import toolchain
NM = str(toolchain.riscv_bin() / "riscv-none-elf-nm")
MERA = ["mp3v2_decode", "front_a", "front_b", "front_c", "imdct", "dct32", "unit_glue", "poly_hw"]
HELIX = ["mp3dec", "mp3tabs", "bitstream", "buffers", "dct32", "dequant", "dqchan", "huffman", "hufftabs", "imdct", "polyphase", "scalfact", "stproc", "subband", "trigtabs", "poly_hw"]
HOT_END = 0x30000


def _nm(path):
    out = []
    for l in subprocess.run([NM, "-S", "--defined-only", str(path)], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 4: out.append((int(p[0], 16), int(p[1], 16), p[2], p[3]))
    return out


def attribute(out_dir, objs=MERA):
    out_dir = Path(out_dir)
    esym = {}
    for a, s, t, n in _nm(out_dir / "fw2.elf"):
        esym.setdefault(n, []).append((a, s, t))
    res, seen = {}, set()
    for o in objs:
        rows = []
        for _, _, _, n in _nm(out_dir / "obj" / (o + ".o")):
            if n in seen: continue                # a static of the same name in two objects: the ELF has both; count each address once
            for a, s, t in esym.get(n, []):
                if (n, a) in seen: continue
                seen.add((n, a)); rows.append((s, n, t, a))
        rows.sort(reverse=True)
        res[o] = rows
    return res


def totals(rows):
    return sum(s for s, n, t, a in rows if a < HOT_END), sum(s for s, n, t, a in rows if a >= HOT_END)


def main(argv):
    js = "--json" in argv
    mn = 64
    if "--min" in argv: mn = int(argv[argv.index("--min") + 1]); del argv[argv.index("--min"):argv.index("--min") + 2]
    args = [a for a in argv if not a.startswith("--")]
    res = attribute(args[0], args[1:] or MERA)
    if js:
        print(json.dumps({o: [[s, n, t, a] for s, n, t, a in r] for o, r in res.items()})); return 0
    H = C = 0
    for o, r in res.items():
        h, c = totals(r); H += h; C += c
        print("== %-14s hot %6d  cold %5d" % (o, h, c))
        for s, n, t, a in r:
            if s >= mn: print("   %6d %s %-34s %08x%s" % (s, t, n, a, "  COLD" if a >= HOT_END else ""))
    print("TOTAL hot %d cold %d" % (H, C))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
