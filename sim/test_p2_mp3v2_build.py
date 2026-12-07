#!/usr/bin/env python3
"""Mera WP-19: the MP3V2 source flag of fw2/build.sh (plan P4; contract M-105, M-906, M-907).

  * M-907, durable form: the MP3V2=0 image (tau.rom, tau-cold.bin, fw2.elf; DIAG=0 and DIAG=1) is byte-identical to the image built from a copy of the tree in
    which every P2_MP3V2 branch of the C sources is removed (unifdef -UP2_MP3V2): no Mera addition reaches the Helix build. Red: a copy whose poly_hw.c guard
    reads `#if 1` (the unrolled driver leaking into the Helix build) must give a different image.
  * M-907, pinned form (the plan's gate as worded): the MP3V2=0 image equals the image of the pre-integration commit (BASE, `git archive`), as long as nothing
    the firmware build reads has changed since BASE except WP-19's own files (else skipped with a note: the durable form still holds).
  * M-906: the MP3V2=1 ELF has no Helix symbol and has Mera's; the MP3V2=0 ELF has Helix and no Mera symbol.
  * placement: init, reset, the unit self-test and intensity stereo are in the cold image; the frame call, the stages and the unit driver are in hot RAM; the
    DCT32 phase's hot code (stereo and mono) and the IMDCT's hot path each fit the 4 KiB I$ (plan 3.3); the arena is 20,480 B (FLAC's channel buffer, which
    Mera's 14,100-B state shares).
  * heap gap of the MP3V2=1 build (rule 6, tools/check_heap_gap.py's measure): never below the link floor or more than the tolerance below the recorded
    baseline (a failure); against the plan's 35.5 KB DIAG=0 target it is REPORTED (a missed gate prints GATE MISSED and is an owner item, not a test failure).
  * rule 5: sim/test_p2_diag_split.py passes on the MP3V2=1 build (its one diagnostic-only addition, the B-1219 stage counters, is registered in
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
BASE = "ec0f403b"                       # main before WP-19 (Merge Mera WP-18)
WP19_FILES = {"fw2/build.sh", "fw2/cores/mp3_frames_core.h", "fw2/transport/mp3play.c", "fw2/platform/libc_min.c", "fw2/decode/poly_hw.c", "fw/mp3_poly_hw.h",
              "fw2/decode/mp3v2/unit_glue.c", "fw2/decode/mp3v2/unit_glue.h", "fw2/decode/mp3v2/mp3v2_decode.c",
              "fw2/platform/link.ld"}                # WP-20: the .text.mp3v2_hot.* rule (matches nothing in the Helix build; the pinned comparison proves it)
BUILD_INPUTS = ["fw2", "fw", "third_party", "tools/helix_tree.py", "tools/pack_cold.py", "tools/toolchain.py", "tools/tau_mm.py"]
OUTS = ("tau.rom", "tau-cold.bin", "fw2.elf")
DIRECTIVE = re.compile(r"^[ \t]*#[ \t]*(if|elif|ifdef|ifndef)\b[^\n]*\bP2_MP3V2\b", re.M)
TARGET_DIAG0 = 35.5 * 1024              # plan section 1 / P4: heap gap at least 35.5 KB DIAG=0


def build(tree, out, diag, mp3v2):
    env = dict(os.environ, TAU_BUILD_OUT=str(out), DIAG=str(diag), MP3V2=str(mp3v2))
    env.pop("PACKS", None)
    r = subprocess.run(["bash", "fw2/build.sh"], cwd=tree, env=env, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout[-1500:], r.stderr[-3000:]); sys.exit(f"fw2/build.sh DIAG={diag} MP3V2={mp3v2} failed in {tree}")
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
    for d in ("fw2", "fw", "third_party", "tools"):
        shutil.copytree(ROOT / d, dst / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


with tempfile.TemporaryDirectory() as td:
    T = Path(td)
    cur0 = {dg: build(ROOT, T / f"m0d{dg}", dg, 0) for dg in (0, 1)}
    cur1 = {dg: build(ROOT, T / f"m1d{dg}", dg, 1) for dg in (0, 1)}

    # ---- M-907, durable: unifdef -UP2_MP3V2 over every C source that names the flag
    U = T / "unifdef"; copy_tree(U)
    stripped = []
    for p in list((U / "fw2").rglob("*.[ch]")) + list((U / "fw").rglob("*.[ch]")):
        if DIRECTIVE.search(p.read_text(errors="ignore")):
            r = subprocess.run(["unifdef", "-UP2_MP3V2", "-o", str(p), str(p)], capture_output=True, text=True)
            if r.returncode not in (0, 1): sys.exit("unifdef failed: " + r.stderr)
            stripped.append(p.relative_to(U).as_posix())
    check("unifdef -UP2_MP3V2 leaves no P2_MP3V2 directive in the copy (%d files stripped: %s)" % (len(stripped), ", ".join(sorted(stripped))),
          stripped and not any(DIRECTIVE.search((U / s).read_text()) for s in stripped))
    for dg in (0, 1):
        h, _ = build(U, T / f"ud{dg}", dg, 0)
        check(f"M-907 DIAG={dg}: MP3V2=0 image == the image without any P2_MP3V2 branch (tau.rom {cur0[dg][0]['tau.rom'][:16]}, cold, ELF)", h == cur0[dg][0], (h, cur0[dg][0]))
    # red: the guard of the unrolled driver leaking into the Helix build
    R = T / "red"; copy_tree(R)
    ph = R / "fw2/decode/poly_hw.c"; s = ph.read_text(); assert "#if P2_MP3V2" in s
    ph.write_text(s.replace("#if P2_MP3V2", "#if 1", 1))
    h, _ = build(R, T / "redd0", 0, 0)
    check("red: a poly_hw.c guard leaking into the MP3V2=0 build changes its image (the comparison above can fail)", h["tau.rom"] != cur0[0][0]["tau.rom"])

    # ---- M-907, pinned to the pre-integration commit
    have = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", BASE + "^{commit}"], capture_output=True).returncode == 0
    if not have:
        print("note: commit %s absent: pinned comparison skipped" % BASE)
    else:
        changed = set(subprocess.run(["git", "-C", str(ROOT), "diff", "--name-only", BASE, "--", *BUILD_INPUTS], capture_output=True, text=True).stdout.split())
        changed |= set(subprocess.run(["git", "-C", str(ROOT), "ls-files", "--others", "--exclude-standard", "--", *BUILD_INPUTS], capture_output=True, text=True).stdout.split())
        other = sorted(changed - WP19_FILES - {f for f in changed if f.startswith("fw2/decode/mp3v2/")})
        if other:
            print("note: build inputs changed since %s outside WP-19 (%s): pinned comparison skipped; the unifdef form above holds" % (BASE, ", ".join(other[:6])))
        else:
            B = T / "base"; B.mkdir()
            a = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", BASE, "fw2", "fw", "third_party", "tools"], capture_output=True, check=True).stdout
            subprocess.run(["tar", "-x", "-C", str(B)], input=a, check=True)
            for dg in (0, 1):
                h, _ = build(B, T / f"bd{dg}", dg, 0)
                check(f"M-907 DIAG={dg}: MP3V2=0 image == {BASE}'s image (plan WP-19 gate): tau.rom {h['tau.rom'][:16]}, cold {h['tau-cold.bin'][:16]}, ELF {h['fw2.elf'][:16]}",
                      h == cur0[dg][0], (h, cur0[dg][0]))

    # ---- M-906 and placement
    helix = ("MP3Decode", "MP3InitDecoder", "MP3FreeDecoder", "MP3FindSyncWord", "xmp3_Subband", "xmp3_IMDCT")
    mera = ("mp3v2_decode_frame", "mp3v2_init", "mp3v2_dct32_core", "tau_poly_hw_finish_left")
    for dg in (0, 1):
        s1, s0 = syms(cur1[dg][1]), syms(cur0[dg][1])
        check(f"M-906 DIAG={dg}: the MP3V2=1 ELF has no Helix symbol and has Mera's", not any(h in s1 for h in helix) and all(m in s1 for m in mera), [h for h in helix if h in s1])
        check(f"DIAG={dg}: the MP3V2=0 ELF has Helix and no Mera symbol", all(h in s0 for h in ("MP3Decode", "MP3InitDecoder")) and not any(m in s0 for m in mera))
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
    _, ea = build(A, T / "alias_red_out", 0, 1)
    sa = syms(ea); red = {label: alias_pairs(sa, names) for label, names in LOOPS}
    check("red: without the hot-section rule the alias test fails (%s)" % "; ".join("%s: %s" % (k, v[:2]) for k, v in red.items() if v), any(red.values()))

    # ---- heap gap (rule 6)
    base = json.loads(HG.BASELINE.read_text())
    for dg, name in ((0, "fw2-diag0"), (1, "fw2-diag1")):
        gap, floor = HG.elf_gap(cur1[dg][1])
        g0, _ = HG.elf_gap(cur0[dg][1])
        good, text = HG.verdict(name, gap, floor, base)
        check(f"MP3V2=1 DIAG={dg}: {text}; Helix build {g0} B, so {gap - g0:+d} B", good)
        if dg == 0:
            if gap >= TARGET_DIAG0: print(f"     heap gap target (plan): {gap} B >= {int(TARGET_DIAG0)} B: met")
            else: print(f"     GATE MISSED (owner item): heap gap {gap} B < {int(TARGET_DIAG0)} B (35.5 KB) by {int(TARGET_DIAG0) - gap} B")

# ---- rule 5 on the Mera build
r = subprocess.run([sys.executable, str(ROOT / "sim/test_p2_diag_split.py")], env=dict(os.environ, MP3V2="1"), capture_output=True, text=True)
check("sim/test_p2_diag_split.py passes on the MP3V2=1 build (rule 5)", r.returncode == 0, r.stdout[-1500:])
print("FAILED (%d)" % fails if fails else "PASSED")
sys.exit(1 if fails else 0)
