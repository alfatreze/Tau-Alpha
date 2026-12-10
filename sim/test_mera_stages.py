#!/usr/bin/env python3
"""B-1219: the Mera per-stage cycle counters (fw2/decode/mp3v2/mera_stages.h; a registered diagnostic feature, fw2/diag_features.json "mera_stage_counters").

  * register: the entry lists exactly the mp.st_* fields of fw2/transport/mp3play.h, in order, after every other field (the JTAG watch counts offsets).
  * builds (MP3V2=1): the Diagnostic Build has mera_st_cyc and stage_fold and an mp 4 x 9 bytes larger; the normal build has neither, and its image equals the image
    of a copy of the tree with every MERA_T / MERA_LAP use removed (the macros vanish when off; MP3V2=0 is checked by sim/test_p2_mp3v2_build.py's unifdef form).
  * the rv32 model (tools/mp3v2/stream_rv32.c, the player's mp3d_step, cycle model with the B-1213 bus costs): with -DMERA_STAGES=1 each bucket agrees within 1 %
    with the cycles rvprof attributes to the functions it claims (DCT32 + glue, IMDCT gross, antialias, front B, front C), the buckets nest (alias <= IMDCT, the five
    stages <= the frame call <= the step), and the overhead per OK 1152-sample frame is small: instructions under 0.15 %, model cycles reported, not gated (D-C18; the
    cycle figure includes the I$/D$ layout shift of the larger image, which moves either way).
  * pocket_dbg.struct_fields counts the conditional tail; tools/dbg/stage_report.py turns synthetic captures into the right table.
HOST ONLY: nothing here ran on a Pocket."""
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools/mp3v2")); sys.path.insert(0, str(ROOT / "tools/dbg"))
import toolchain
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)), flush=True)
    if not ok: fails += 1
NM = str(toolchain.riscv_bin() / "riscv-none-elf-nm")
FIELDS = ["st_step", "st_instr", "st_outside", "st_fa", "st_fb", "st_fc", "st_alias", "st_imdct", "st_dct"]

# ---- register and header
import pocket_dbg as PD
reg = json.loads((ROOT / "fw2/diag_features.json").read_text())
ent = reg.get("mera_stage_counters", {})
names = PD.struct_fields(ROOT / "fw2/transport/mp3play.h")
check("register: mera_stage_counters lists the mp.st_* fields in header order", ent.get("mp_fields") == FIELDS and names[-len(FIELDS):] == FIELDS, (ent.get("mp_fields"), names[-10:]))
check("register: the guard is P2_DIAG && P2_MP3V2 and the heap cost is recorded", ent.get("flag") == "P2_DIAG && P2_MP3V2" and isinstance(ent.get("heap_cost_bytes"), int), ent)
h = (ROOT / "fw2/transport/mp3play.h").read_text()
check("mp3play.h: the st_* fields are the struct's last, inside '#if P2_DIAG && P2_MP3V2'", re.search(r"#if P2_DIAG && P2_MP3V2\n(?:\s*/\*.*?\*/\s*)?\s*uint32_t st_step[^\n]*\n#endif\n} mp_t;", h, re.S) is not None)


def nm(elf):
    out = {}
    for l in subprocess.run([NM, "-S", str(elf)], capture_output=True, text=True, check=True).stdout.splitlines():
        p = l.split()
        if len(p) == 4: out[p[3]] = int(p[1], 16)
        elif len(p) == 3: out[p[2]] = 0
    return out


def build(tree, out, diag):
    env = dict(os.environ, TAU_BUILD_OUT=str(out), DIAG=str(diag), MP3V2="1"); env.pop("PACKS", None)
    r = subprocess.run(["bash", "fw2/build.sh"], cwd=tree, env=env, capture_output=True, text=True)
    if r.returncode: print(r.stdout[-1500:], r.stderr[-2000:]); sys.exit(f"fw2/build.sh DIAG={diag} MP3V2=1 failed in {tree}")
    p = Path(out) / "player2"
    return {n: (p / n).read_bytes() for n in ("tau.rom", "tau-cold.bin")}, p / "fw2.elf"


with tempfile.TemporaryDirectory() as td:
    T = Path(td)
    i0, e0 = build(ROOT, T / "d0", 0); i1, e1 = build(ROOT, T / "d1", 1)
    s0, s1 = nm(e0), nm(e1)
    check("DIAG=1 MP3V2=1: mera_st_cyc (24 B) and stage_fold exist", s1.get("mera_st_cyc") == 24 and "stage_fold" in s1, (s1.get("mera_st_cyc"), "stage_fold" in s1))
    check("DIAG=0 MP3V2=1: no mera_st_cyc, no stage_fold", "mera_st_cyc" not in s0 and "stage_fold" not in s0)
    check(f"mp is 4 x 9 bytes larger in the Diagnostic Build ({s0.get('mp')} -> {s1.get('mp')}) and its size matches the header's field count", s1.get("mp", 0) - s0.get("mp", 0) == 36 and s1.get("mp") == 4 * len(names), (s0.get("mp"), s1.get("mp"), len(names)))
    # the copy without any use of the macros
    C = T / "copy"
    for d in ("fw2", "fw", "third_party", "tools"): shutil.copytree(ROOT / d, C / d, ignore=shutil.ignore_patterns("__pycache__", "build", "dist"), symlinks=True)
    n_use = 0
    for f in list((C / "fw2").rglob("*.c")) + list((C / "fw2").rglob("*.h")):
        if f.name == "mera_stages.h": continue
        t = f.read_text(); u = re.sub(r"MERA_T\(\w+\);\s*|MERA_LAP\([^;]*\);\s*", "", t)
        if u != t: n_use += len(re.findall(r"MERA_T\(|MERA_LAP\(", t)); f.write_text(u)
    c0, _ = build(C, T / "c0", 0)
    check(f"DIAG=0 MP3V2=1 image == the image without the {n_use} MERA_T / MERA_LAP uses (tau.rom and cold image)", n_use >= 10 and c0 == i0, n_use)
    c1, _ = build(C, T / "c1", 1)
    check("red: in the Diagnostic Build the uses do change the image (the comparison can fail)", c1 != i1)

# ---- the rv32 model
import cycle_model as CM, decode_check as D
import numpy as np
E0 = CM.mera_elf(stream=True); E1 = CM.mera_elf(stream=True, defines=("MERA_STAGES=1",))
files = D.library_files()[:3] if D.LIB.is_dir() else []
inputs = [(f.name, f, D.truncate_frames(f, 150)) for f in files] or [(p.name, None, p.read_bytes()) for p in sorted(D.CORPUS.glob("blocks_m1_*.l3"))]
print("inputs:", ", ".join(n for n, _, _ in inputs) + ("" if files else " (library absent: corpus files)"))
DCT = ("mp3v2_unit_granule", "mp3v2_dct32", "mp3v2_dct32_core", "finish_slot", "silent_slot", "tau_poly_hw_start", "tau_poly_hw_finish", "tau_poly_hw_finish_left")
IMD = ("mp3v2_imdct_channel", "alias", "long_fast", "short_fast", "zero_sb", "long_sb", "short_sb", "finish", "mp3v2_imdct_reset", "dft3", "dft9", "rh2")
worst_i = worst_k = 0.0
for name, path, data in inputs:
    r0 = CM.run_mera(E0, path, data=data, extra=CM.bus_args(E0), miss=20); r1 = CM.run_mera(E1, path, data=data, extra=CM.bus_args(E1), miss=20)
    ok0 = [(t, k) for (t, k, s, c, p) in r0["rows"] if s == 0 and p == 1152]; ok1 = [(t, k) for (t, k, s, c, p) in r1["rows"] if s == 0 and p == 1152]
    ti0, ti1 = np.mean([t for t, _ in ok0]), np.mean([t for t, _ in ok1]); tk0, tk1 = np.mean([k for _, k in ok0]), np.mean([k for _, k in ok1])
    di, dk = 100 * (ti1 / ti0 - 1), 100 * (tk1 / tk0 - 1); worst_i = max(worst_i, di); worst_k = max(worst_k, dk)
    check(f"{name[:40]}: same OK frames with and without the counters ({len(ok0)})", len(ok0) == len(ok1) and len(ok0) > 0)
    print(f"     overhead per OK frame: {ti1 - ti0:+.0f} instructions ({di:+.3f} %), {tk1 - tk0:+.0f} model cycles ({dk:+.3f} %)")
    per = r1["per"]; g = lambda ns: sum(per.get(n, {}).get("c", 0) for n in ns)
    Q = r1["keys"]["Q"]; V = r1["keys"]["V"]
    fb_fns = [n for n in per if n.startswith("fb_") or n == "mp3v2_fb_decode"]; fc_fns = [n for n in per if n.startswith("fc_") or n in ("mp3v2_fc_finish", "mp3v2_fc_butterfly")]
    for label, q, ref in (("front B", Q[0], g(fb_fns)), ("front C", Q[1], g(fc_fns)), ("antialias", Q[2], g(("alias",))), ("IMDCT gross", Q[3], g(IMD)), ("DCT32 + glue", Q[4], g(DCT))):
        check(f"{name[:40]}: bucket {label} {q} cycles = rvprof's {ref} for its functions within 1 %", ref > 0 and abs(q - ref) <= 0.01 * ref, (q, ref))
    fb, fc, al, im, dc, fr, st = V
    check(f"{name[:40]}: block steps nest: alias <= IMDCT, FB+FC+IMDCT+DCT < frame call < step, every bucket > 0", 0 < al <= im and fb + fc + im + dc < fr < st and min(V) > 0, V)
    n = len(ok1)
    print("     per block (model cycles): " + ", ".join(f"{k} {v / n:.0f}" for k, v in zip(("FB", "FC", "ALIAS", "IMDCT-gross", "DCT", "FRAME", "STEP"), V)) + f", front A {(fr - fb - fc - im - dc) / n:.0f}, outside {(st - fr) / n:.0f}")
check(f"instruction overhead under 0.15 % per OK frame (worst {worst_i:.3f} %)", worst_i < 0.15)
print(f"     model-cycle difference per OK frame (worst {worst_k:.3f} %): reported, NOT a gate (D-C18): it is dominated by the I$/D$ layout shift, which moves either way by about a point)")

# ---- the reader, on synthetic captures
import stage_report as SR
def wprobe(vals): return sum(((0xF << 32) | (1 << 36) | (v & 0xFFFFFFFF)) << (52 * i) for i, v in enumerate(vals))
def pprobe(cyc): return (cyc & 0xFFFFFFFF) << 16
blocks = 1000; per_block = {"st_step": 7000, "st_instr": 5000, "st_outside": 500, "st_fa": 800, "st_fb": 1500, "st_fc": 200, "st_alias": 300, "st_imdct": 1700, "st_dct": 2000}
lines = []
for g, fields in enumerate(SR.GROUPS):
    a = [0xFFFFFF00, 0xFFFFF000, 7, 9]                 # wrap-around starting values
    b = [(a[0] + blocks) & 0xFFFFFFFF] + [(a[i + 1] + per_block[f] * blocks) & 0xFFFFFFFF for i, f in enumerate(fields)]
    lines += [f"W1_{g} {wprobe(a)}", f"P1_{g} {pprobe(100)}", f"W2_{g} {wprobe(b)}", f"P2_{g} {pprobe(100 + 2_000_000_000)}"]
out = SR.table(SR.deltas(SR.parse_output("\n".join(lines))))
want_us = 1500 * 64 / SR.CLK_HZ * 1e6
row = next(l for l in out if l.startswith("front B"))
check(f"stage_report: front B = 1500 x 64 cycles = {want_us:.0f} us per block, {100 * 1500 / 7000:.1f} % of the step", f"{want_us:9.0f}" in row and f"{100 * 1500 / 7000:8.1f} %" in row, row)
check("stage_report: instructions per block 320,000 and CPI 1.40", any("instructions per block 320,000; CPI 1.40" in l for l in out), out[-2:])
check("stage_report: the sum of the stages is the step (synthetic: 7000 x 64 cycles)", any(l.startswith("sum of the stages") and "100.0 %" in l for l in out), out)
check("stage_report: three Tcl captures with 4 watch slots each", sum(1 for l in SR.tcl_lines([[0, 4, 8, 12]] * 3, 30) if l.startswith("dbg_write_watch")) == 3)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
