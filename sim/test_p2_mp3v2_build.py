#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera WP-19: the Player 2 firmware build with Mera as its only MP3 decoder (plan P4; contract M-105, M-906). Helix and the MP3V2=0 build path were removed in B-1265
(D-T32); the byte-identity checks that compared the Mera image with the Helix image (M-907) went with them: nothing is left to compare. What stays:

  * M-906: the ELF has Mera's symbols and no Helix symbol, and the tree holds no Helix source (third_party/libhelix-mp3, tools/helix_tree.py) and fw2/build.sh no Helix path.
  * placement: init, reset, the unit self-test and intensity stereo are in the cold image; the frame call, the stages and the unit driver are in hot RAM; the
    DCT32 phase's hot code (stereo and mono) and the IMDCT's hot path each fit the 4 KiB I$ (plan 3.3); the arena is 20,480 B (FLAC's channel buffer, which
    Mera's 14,100-B state shares).
  * heap gap of the shipped Mera build (rule 6, tools/check_heap_gap.py's measure, D-C17): never below the link floor or more than the tolerance below the recorded
    baseline in tools/heap_gap_baseline.json (a ratchet that is only raised: a failure); against the plan's 35.5 KB DIAG=0 target it is REPORTED (a missed gate prints
    GATE MISSED and is an owner item, not a test failure). The numbers are the Mera build's own; before B-1265 they were also printed against the Helix build's.
  * rule 5: sim/test_p2_diag_split.py passes on the Mera build (its one diagnostic-only addition, the B-1219 stage counters, is registered in
    fw2/diag_features.json and checked by sim/test_mera_stages.py).
Builds go to a temporary directory (TAU_BUILD_OUT), never into dist/."""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import toolchain, check_heap_gap as HG
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)), flush=True)
    if not ok: fails += 1
NM = str(toolchain.riscv_bin() / "riscv-none-elf-nm")
OUTS = ("tau.rom", "tau-cold.bin", "fw2.elf")
TARGET_DIAG0 = 35.5 * 1024              # plan section 1 / P4: heap gap at least 35.5 KB DIAG=0


def build(tree, out, diag):
    env = dict(os.environ, TAU_BUILD_OUT=str(out), DIAG=str(diag))
    env.pop("PACKS", None)
    r = subprocess.run(["bash", "fw2/build.sh"], cwd=tree, env=env, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout[-1500:], r.stderr[-3000:]); sys.exit(f"fw2/build.sh DIAG={diag} failed in {tree}")
    p = Path(out) / "player2"
    return {n: hashlib.sha256((p / n).read_bytes()).hexdigest() for n in OUTS}, p / "fw2.elf"


def syms(elf):
    out = {}
    for l in subprocess.run([NM, "-S", str(elf)], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 4: out[p[3]] = (int(p[0], 16), int(p[1], 16))
        elif len(p) == 3: out[p[2]] = (int(p[0], 16), 0)
    return out


LOOPS = (("DCT32 slot loop, stereo", ("mp3v2_dct32", "mp3v2_dct32_core", "finish_slot", "mp3v2_unit_granule", "tau_poly_hw_start", "tau_poly_hw_finish")),
         ("DCT32 slot loop, mono", ("mp3v2_dct32", "mp3v2_dct32_core", "finish_slot", "mp3v2_unit_granule", "tau_poly_hw_start", "tau_poly_hw_finish_left")),
         ("IMDCT subband loop, long blocks", ("mp3v2_imdct_channel", "long_fast", "zero_sb")),
         ("IMDCT subband loop, short blocks", ("mp3v2_imdct_channel", "short_fast", "zero_sb")))


def alias_pairs(s, names, sets=128, line=32):
    """[(f, g, conflicting sets)] for the functions of one loop with two DIFFERENT code lines in one I$ set (set = address bits 11:5); two functions sharing one
    line (one ends where the next starts) do not conflict"""
    occ = {}
    for n in names:
        a, z = s.get(n, (0, 0))
        occ[n] = {x // line for x in range(a - a % line, a + max(z, 1), line)}
    out = []
    for i, f in enumerate(names):
        for g in names[i + 1:]:
            k = sum(1 for lf in occ[f] for lg in occ[g] if lf != lg and lf % sets == lg % sets)
            if k: out.append((f, g, k))
    return out


def copy_tree(dst):
    for d in ("fw2", "fw", "tools"):
        shutil.copytree(ROOT / d, dst / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


with tempfile.TemporaryDirectory() as td:
    T = Path(td)
    cur1 = {dg: build(ROOT, T / f"m1d{dg}", dg) for dg in (0, 1)}
    check("no Helix source in the tree and no Helix path in fw2/build.sh (D-T32)", not (ROOT / "third_party/libhelix-mp3").exists() and not (ROOT / "tools/helix_tree.py").exists()
          and "helix_tree" not in (ROOT / "fw2/build.sh").read_text() and "MP3V2=0" not in (ROOT / "fw2/build.sh").read_text().replace("MP3V2=0 build path", ""))

    # ---- M-906 and placement
    helix = ("MP3Decode", "MP3InitDecoder", "MP3FreeDecoder", "MP3FindSyncWord", "xmp3_Subband", "xmp3_IMDCT")
    mera = ("mp3v2_decode_frame", "mp3v2_init", "mp3v2_dct32_core", "tau_poly_hw_finish_left")
    for dg in (0, 1):
        s1 = syms(cur1[dg][1])
        check(f"M-906 DIAG={dg}: the ELF has no Helix symbol and has Mera's", not any(h in s1 for h in helix) and all(m in s1 for m in mera), [h for h in helix if h in s1])
        cold = ("mp3v2_init", "mp3v2_reset", "mp3v2_unit_selftest", "mp3v2_preroll_frames", "fc_intensity", "selftest_pcm")
        hot = ("mp3v2_decode_frame", "mp3v2_fb_decode", "long_fast", "short_fast", "mp3v2_dct32_core", "mp3v2_unit_granule", "tau_poly_hw_start", "tau_poly_hw_finish", "mp3v2_huff_tab")
        check(f"DIAG={dg}: once-per-track code and intensity stereo in the cold image ({', '.join(cold)})", all(n in s1 and s1[n][0] >= 0x01000000 for n in cold), {n: hex(s1.get(n, (0,))[0]) for n in cold})
        check(f"DIAG={dg}: the frame call, the stages and the unit driver in hot RAM", all(n in s1 and s1[n][0] < 0x00030000 for n in hot), {n: hex(s1.get(n, (0,))[0]) for n in hot})
        check(f"DIAG={dg}: the arena is 20,480 B (FLAC's channel buffer; Mera's state fits it)", s1.get("arena", (0, 0))[1] == 20480, s1.get("arena"))
        st = ("mp3v2_dct32_core", "mp3v2_dct32", "mp3v2_unit_granule", "finish_slot", "tau_poly_hw_start", "tau_poly_hw_finish")
        mo = st[:-1] + ("tau_poly_hw_finish_left",)
        im = ("long_fast", "mp3v2_imdct_channel", "zero_sb")
        for label, names in (("DCT32 phase, stereo", st), ("DCT32 phase, mono", mo), ("IMDCT", im)):
            sz = sum(s1.get(n, (0, 0))[1] for n in names)
            check(f"DIAG={dg}: {label} hot code {sz} B <= 4096 (4 KiB I$, plan 3.3)", sz <= 4096 and all(n in s1 for n in names), {n: s1.get(n) for n in names})
        # ---- the I$-alias test (WP-20; plan 3.3 rule 1): no two functions called from the same hot loop share a set of the 4 KiB direct-mapped I$
        for label, names in LOOPS:
            bad = alias_pairs(s1, names)
            check(f"DIAG={dg}: I$ alias, {label}: no two of {len(names)} functions share an I$ set", not bad and all(n in s1 for n in names), bad[:6])

    # red for the alias test: the link without the .text.mp3v2_hot.* rule (the layout before WP-20) has aliasing hot loops
    A = T / "alias_red"; copy_tree(A)
    ld = A / "fw2/platform/link.ld"; t = ld.read_text(); assert "*(SORT_BY_NAME(.text.mp3v2_hot.*)) " in t
    ld.write_text(t.replace("*(SORT_BY_NAME(.text.mp3v2_hot.*)) ", ""))
    _, ea = build(A, T / "alias_red_out", 0)
    sa = syms(ea); red = {label: alias_pairs(sa, names) for label, names in LOOPS}
    check("red: without the hot-section rule the alias test fails (%s)" % "; ".join("%s: %s" % (k, v[:2]) for k, v in red.items() if v), any(red.values()))

    # ---- heap gap (rule 6)
    base = json.loads(HG.BASELINE.read_text())
    for dg, name in ((0, "fw2-diag0"), (1, "fw2-diag1")):
        gap, floor = HG.elf_gap(cur1[dg][1])
        good, text = HG.verdict(name, gap, floor, base)
        check(f"Mera DIAG={dg}: {text}", good)
        if dg == 0:
            if gap >= TARGET_DIAG0: print(f"     heap gap target (plan): {gap} B >= {int(TARGET_DIAG0)} B: met")
            else: print(f"     GATE MISSED (owner item): heap gap {gap} B < {int(TARGET_DIAG0)} B (35.5 KB) by {int(TARGET_DIAG0) - gap} B")

# ---- rule 5 on the Mera build
r = subprocess.run([sys.executable, str(ROOT / "sim/test_p2_diag_split.py")], env=dict(os.environ), capture_output=True, text=True)
check("sim/test_p2_diag_split.py passes on the Mera build (rule 5)", r.returncode == 0, r.stdout[-1500:])
print("FAILED (%d)" % fails if fails else "PASSED")
sys.exit(1 if fails else 0)
