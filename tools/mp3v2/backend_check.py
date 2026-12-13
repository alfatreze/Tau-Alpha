#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera WP-17: driver for the back end through the window unit (own code, Tau Alpha).

Builds tools/mp3v2/backend_unit_harness.c (fw2/decode/mp3v2/imdct.c + dct32.c + unit_glue.c + the REAL fw2/decode/poly_hw.c over a register-level model of the
unit whose arithmetic is sim/mp3_poly_model_core.h), feeds it the spectrum interface records of a stream (the float oracle's stage dump converted to the
interface order and Q4.28, as WP-12 and WP-16 do) and compares its PCM with the float64 reference tools/mp3v2/ref_backend.py in both domains of the review:
(a) WIDE, the unit's sum before its rounding, against the float64 output x 32768; (b) 16-BIT, the unit's output against the float64 output rounded half up.
Also builds tools/mp3v2/backend_rv32.c for the project's RV32IM simulator (tools/mp3_v2_measure/rvprof.c) and counts instructions per granule.

  backend_check.py corpus                         every WP-08 corpus stream (tools/mp3_v2/corpus/*.l3)
  backend_check.py library [--frames N] [--files K]   the owner's library (read-only; skipped when absent)
  backend_check.py rv32 [--frames N] [--files K]      instructions per frame on the library (stereo and mono)
Library use: build(), stream(), corpus(), library(), rv32_counts(), dct_only()."""
import hashlib, json, os, shutil, struct, subprocess, sys, tempfile
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"):
    sys.path.insert(0, str(ROOT / d))
DEC = ROOT / "fw2/decode/mp3v2"
MINE = ["dct32.c", "dct32.h", "dct32_core.h", "unit_glue.c", "unit_glue.h"]
THEIRS = ["imdct.c", "imdct.h", "imdct_tables.h", "spectrum.h", "mp3v2_api.h", "tables.h", "mera_stages.h"]
HARN = Path(__file__).with_name("backend_unit_harness.c")
REGS = Path(__file__).with_name("backend_host_regs.h")
RV32 = Path(__file__).with_name("backend_rv32.c")
RV32_REGS = Path(__file__).with_name("backend_rv32_regs.h")
POLY_HW = ROOT / "fw2/decode/poly_hw.c"
OUT = ROOT / "build/mp3v2"
FLAGS = ["-O2", "-std=c11", "-Wall", "-Wextra", "-Werror", "-ffp-contract=off"]
QMAX = 2 ** 31 - 1
GRF_MIXED, GRF_RESET, GRF_ZERO = 1, 2, 4
LIB = next((p / "test music" for p in ROOT.parents if (p / "test music").is_dir()), ROOT.parent / "test music")   # the owner's library (read-only)


def _sdk():
    import oracle
    return oracle._sdk_args()


def poly_tables():
    """the unit's ROM tables for the golden model (tools/gen_mp3_poly_rom.py from the standard-derived window, as tools/mp3_v2/window_abi_check.py does)"""
    import gen_mp3_poly_rom as G, mp3_window_derive as W
    d = OUT / "poly_rom"; d.mkdir(parents=True, exist_ok=True)
    txt = G.render_h(*W.tables())
    p = d / "tables.h"
    if not p.exists() or p.read_text() != txt: p.write_text(txt)
    return d


def tree(src_dir=None):
    """a source tree with fw2/decode/mp3v2 and fw/mp3_poly_hw.h at their relative places; src_dir overrides the WP-17 files (mutants)"""
    if not src_dir:
        return ROOT
    t = Path(src_dir)
    (t / "fw2/decode/mp3v2").mkdir(parents=True, exist_ok=True); (t / "fw").mkdir(exist_ok=True)
    for n in THEIRS + MINE:
        dst = t / "fw2/decode/mp3v2" / n
        if not dst.exists(): shutil.copy(DEC / n, dst)
    shutil.copy(ROOT / "fw/mp3_poly_hw.h", t / "fw/mp3_poly_hw.h")
    return t


def build(src_dir=None, defines=(), sanitize=False, name="backend_unit_harness", werror=True):
    OUT.mkdir(parents=True, exist_ok=True)
    t = tree(src_dir)
    d = t / "fw2/decode/mp3v2"
    pt = poly_tables()
    extra = ["-fsanitize=undefined", "-fno-sanitize-recover=all"] if sanitize else []
    if not werror: extra.append("-Wno-error")                       # mutants: a warning must not pass for a kill
    srcs = [HARN, d / "imdct.c", d / "dct32.c", d / "unit_glue.c", POLY_HW]
    key = hashlib.sha256(b"".join(p.read_bytes() for p in srcs + [d / n for n in MINE + THEIRS] + [REGS, pt / "tables.h", ROOT / "sim/mp3_poly_model_core.h"])
                         + " ".join(FLAGS + list(defines) + extra).encode()).hexdigest()
    exe = OUT / (name + "_" + key[:12])
    if not exe.exists():
        cmd = [os.environ.get("CC", "cc"), *_sdk(), *FLAGS, "-Wno-unused-function", *extra, *["-D" + x for x in defines], "-DP2_HOST", "-include", str(REGS),
               '-DTABLES_H="tables.h"', "-I", str(pt), "-I", str(ROOT / "sim"), "-I", str(t), "-I", str(d), "-o", str(exe), *map(str, srcs)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("harness build failed: " + r.stderr[-1500:])
    return exe


def run(exe, rec, pcm=None, wide=None, args=()):
    a = [str(exe), str(rec)] + (["--pcm", str(pcm)] if pcm else []) + (["--wide", str(wide)] if wide else []) + [str(x) for x in args]
    r = subprocess.run(a, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("harness failed (%d): %s" % (r.returncode, r.stderr.strip()[-600:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def dct_only(exe, slots):
    """slots (n, 32) int Q5.27 -> (words (n, 32) int64, sat)"""
    with tempfile.TemporaryDirectory() as td:
        i, o = Path(td) / "s.i32", Path(td) / "w.i32"
        np.asarray(slots, dtype="<i4").tofile(i)
        r = subprocess.run([str(exe), "--dct", str(i), str(o)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("dct run failed (%d): %s" % (r.returncode, r.stderr.strip()[-600:]))
        return np.fromfile(o, dtype="<i4").astype(np.int64).reshape(-1, 32), json.loads(r.stdout)["sat"]


# ------------------------------------------------------------------ records from an oracle stage dump
def q28(x):
    return np.clip(np.floor(np.asarray(x) * 2.0 ** 28 + 0.5), -QMAX, QMAX).astype(np.int64)


def granule_records(gr):
    """stage granules -> the harness input (bytes): per granule [nch, clear] then the WP-16 record of each channel (interface order, Q4.28)"""
    import imdct_check as I
    b = bytearray()
    for g in gr:
        b += struct.pack("<4i", g["nch"], 1 if g["qmf_zero"] else 0, 0, 0)
        for c, d in enumerate(g["ch"]):
            mp = I.iface_map(d["bt"], d["nlb"], d["sfb"], d["nls"], d["nss"])
            x = np.zeros(576)
            for p, i in enumerate(mp):
                if i is not None: x[i] = 2.0 * d["spec"][p]          # minimp3's half scale -> the standard's
            xr = q28(x)
            nl = d["nlb"] if d["bt"] == 2 else 32
            fl = (GRF_RESET if d["ovz"] else 0) | (GRF_MIXED if d["bt"] == 2 and nl else 0)
            b += struct.pack("<8i", c, d["bt"], fl, nl, I.nz_of(xr), 0, 0, 0) + xr.astype("<i4").tobytes()
    return bytes(b)


def reference(gr):
    """float64 reference (ref_backend, WP-06): PCM (T, nch) in standard units, and the 'ideal words' baseline (the same unit fed with correctly rounded words
    of the exact subband samples): its wide values (T, nch)"""
    import ref_backend as R
    b = R.Backend(spec_scale=R.MINIMP3_SPEC_UNIT)
    nch = gr[0]["nch"] if gr else 1
    pcm, ideal, hist = [[] for _ in range(nch)], [[] for _ in range(nch)], [None] * nch
    for g in gr:
        if g["qmf_zero"]: b.hist[:] = 0; hist = [None] * nch
        for c, ch in enumerate(g["ch"]):
            if ch["ovz"]: b.overlap[c] = 0
            sub = b.imdct_granule(c, ch["bt"], ch["nlb"], ch["spec"], ch["sfb"], ch["nls"], ch["nss"])
            pcm[c].append(b.synth(c, sub))
            w, _ = R.unit_words(sub.T)
            pre, _, hist[c] = R.unit_window(w, hist[c])
            ideal[c].append(pre.reshape(-1))
    return (np.stack([np.concatenate(p) for p in pcm], axis=1) if gr else np.zeros((0, 1)),
            np.stack([np.concatenate(p) for p in ideal], axis=1) if gr else np.zeros((0, 1)))


def stage(mp3, frames=None, td=None):
    import oracle, ref_backend as R
    st = Path(td) / "s.stage"
    oracle.decode(oracle.build_stage(), mp3, stage=st, frames=frames)
    return R.read_stage(st)


def prepare(gr):
    """the parts of a stream's comparison that do not depend on the build: harness input, float64 reference, ideal-words baseline"""
    ref, ideal = reference(gr)
    return dict(rec=granule_records(gr), nch=gr[0]["nch"] if gr else 1, ref=ref, ideal=ideal, granules=len(gr))


def compare(exe, gr, td, args=(), keep=False, prep=None):
    """one stream through the harness and the reference -> dict (domains, counters); prep: a prepare() result (reused across builds)"""
    import ref_backend as R
    td = Path(td)
    rec, pcmf, widef = td / "in.rec", td / "out.s16", td / "out.wide"
    prep = prep or prepare(gr)
    rec.write_bytes(prep["rec"])
    res = run(exe, rec, pcm=pcmf, wide=widef, args=args)
    if not prep["granules"]:
        return res
    nch = prep["nch"]
    q16 = np.fromfile(pcmf, dtype="<i2").astype(np.int64).reshape(-1, nch)
    wide = np.fromfile(widef, dtype="<f8").reshape(-1, 2, 32)                      # per computed slot: channel 0, channel 1
    pre = np.transpose(wide, (0, 2, 1)).reshape(-1, 2)[:, :nch]
    ref, ideal = prep["ref"], prep["ideal"]
    res["mono_right_equals_left"] = bool(nch == 2 or np.array_equal(wide[:, 0], wide[:, 1]))
    res["q16"] = q16
    if len(pre) != len(ref) or len(q16) != len(ref):
        res["length_mismatch"] = [len(pre), len(q16), len(ref)]
        return res
    res["domains"] = R.compare_domains(ref, pre=pre, q16=q16)
    res["wide_ideal_words"] = R.compare_domains(ref, pre=ideal)["wide"]
    res["wide_fixed_vs_ideal_max"] = float(np.max(np.abs(pre - ideal))) if len(pre) else 0.0
    res["s16_equals_unit_of_wide"] = bool(np.array_equal(q16, np.clip(np.floor(pre + 0.5), -32768, 32767)))   # the PCM is the unit's rounding of `pre`
    res["nch"] = nch
    res["peak_ref"] = float(np.max(np.abs(ref))) if len(ref) else 0.0
    if keep: res["_arrays"] = (ref, pre, q16)
    return res


def corpus(exe=None, files=None, frames=None, args=()):
    exe = exe or build()
    out = {}
    files = files or sorted((ROOT / "tools/mp3_v2/corpus").glob("*.l3"))
    for f in files:
        with tempfile.TemporaryDirectory() as td:
            out[f.name] = compare(exe, stage(f, frames, td), td, args=args)
    return out


def aggregate(results):
    agg = dict(files=0, wide_max=0.0, wide_ideal_max=0.0, wide_fix_vs_ideal=0.0, wide_rms2=0.0, n=0, s16_equal=0, s16_one=0, s16_more=0, sat_word=0, imdct_sat=0,
               silent=0, protocol=0, canary=0, worst_file="", s16_from_wide=True, mono_ok=True, lengths_ok=True)
    for name, r in results.items():
        agg["files"] += 1
        agg["sat_word"] += r["sat_word"]; agg["imdct_sat"] += r["imdct_sat"]; agg["silent"] += r["silent_slots"]
        agg["protocol"] += r["ignored_push"] + r["ignored_go"] + r["read_busy"]; agg["canary"] += r["canary"]
        if "length_mismatch" in r: agg["lengths_ok"] = False
        if "domains" not in r: continue
        w, s = r["domains"]["wide"], r["domains"]["s16"]
        if w["max"] > agg["wide_max"]: agg["wide_max"] = w["max"]; agg["worst_file"] = name
        agg["wide_ideal_max"] = max(agg["wide_ideal_max"], r["wide_ideal_words"]["max"])
        agg["wide_fix_vs_ideal"] = max(agg["wide_fix_vs_ideal"], r["wide_fixed_vs_ideal_max"])
        agg["wide_rms2"] += w["rms"] ** 2 * w["n"]; agg["n"] += w["n"]
        agg["s16_equal"] += s["equal"]; agg["s16_one"] += s["one_lsb"]; agg["s16_more"] += s["more"]
        agg["s16_from_wide"] &= r["s16_equals_unit_of_wide"]; agg["mono_ok"] &= r["mono_right_equals_left"]
    agg["wide_rms"] = (agg.pop("wide_rms2") / agg["n"]) ** 0.5 if agg["n"] else 0.0
    return agg


def library(root=None, frames=60, files=None, exe=None, args=(), verbose=False):
    root = Path(root) if root else LIB
    mp3s = sorted(root.rglob("*.mp3"))
    if files: mp3s = mp3s[:files]
    exe = exe or build()
    out = {}
    for f in mp3s:
        with tempfile.TemporaryDirectory() as td:
            try:
                gr = stage(f, frames, td)
            except Exception:
                continue
            out[f.name] = compare(exe, gr, td, args=args)
            if verbose and "domains" in out[f.name]:
                d = out[f.name]["domains"]
                print("%-60s wide %.4f 16-bit 1 LSB %d more %d" % (f.name[:60], d["wide"]["max"], d["s16"]["one_lsb"], d["s16"]["more"]), flush=True)
    return out


# ------------------------------------------------------------------ rv32 instruction counts
def rv32_build(defines=(), src_dir=None):
    tc = subprocess.check_output([sys.executable, str(ROOT / "tools/toolchain.py"), "bin"], text=True).strip().splitlines()[-1]
    M = ROOT / "tools/mp3_v2_measure"
    t = tree(src_dir); d = t / "fw2/decode/mp3v2"
    OUT.mkdir(parents=True, exist_ok=True)
    elf = OUT / ("backend_rv32_" + hashlib.sha256(" ".join(defines).encode() + str(src_dir).encode()).hexdigest()[:8] + ".elf")
    srcs = [RV32, d / "imdct.c", d / "dct32.c", d / "unit_glue.c", POLY_HW, M / "crt0.S"]
    r = subprocess.run([str(Path(tc) / "riscv-none-elf-gcc"), "-march=rv32im", "-mabi=ilp32", "-mno-relax", "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-function", "-ffreestanding", "-nostartfiles", "-nostdlib", "-ffunction-sections", "-fdata-sections", *["-D" + x for x in defines],
                        "-DP2_HOST", "-include", str(RV32_REGS), "-I", str(t), "-I", str(d), "-Wl,--gc-sections", "-T", str(M / "link.ld"), "-o", str(elf),
                        *map(str, srcs), "-lgcc"], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("rv32 build failed: " + r.stderr[-1500:])
    sz = subprocess.run([str(Path(tc) / "riscv-none-elf-nm"), "-S", "--size-sort", str(elf)], capture_output=True, text=True).stdout
    sizes = {p[3]: int(p[1], 16) for p in (l.split() for l in sz.splitlines()) if len(p) == 4}
    return elf, sizes


# the DCT32 phase's hot code: the stereo path (WP-19: the silent path and the unaligned read are out of line and cold; mono reads with tau_poly_hw_finish_left instead)
HOT = ("mp3v2_dct32_core", "mp3v2_dct32", "mp3v2_unit_granule", "finish_slot", "tau_poly_hw_start", "tau_poly_hw_finish")
HOT_MONO = ("mp3v2_dct32_core", "mp3v2_dct32", "mp3v2_unit_granule", "finish_slot", "tau_poly_hw_start", "tau_poly_hw_finish_left")


def rv32_run(elf, data):
    M = ROOT / "tools/mp3_v2_measure"
    OUT.mkdir(parents=True, exist_ok=True)
    rvp = OUT / "rvprof_wp17"
    if not rvp.exists():
        sdk = os.environ.get("SDKROOT", "/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk")
        subprocess.run(["cc", "-isysroot", sdk, "-O2", "-o", str(rvp), str(M / "rvprof.c")], check=True, capture_output=True)
    with tempfile.TemporaryDirectory() as td:
        inp = Path(td) / "in.rec"; inp.write_bytes(data)
        r = subprocess.run([str(rvp), str(elf), str(inp), str(Path(td) / "prof.txt")], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("rv32 run failed: %s %s" % (r.stdout[-300:], r.stderr[-300:]))
    out = {}
    for tok in r.stdout.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = [int(x) for x in v.split(",") if x] if k in ("I", "G", "N") else v
    return out


def rv32_counts(gr, elf):
    """per granule: (imdct instructions, DCT32 + glue instructions, nch)"""
    o = rv32_run(elf, granule_records(gr))
    return list(zip(o.get("I", []), o.get("G", []), o.get("N", []))), o


def per_frame(rows, lsf):
    k = 1 if lsf else 2
    out = []
    for i in range(0, len(rows) - k + 1, k):
        out.append((sum(r[0] for r in rows[i:i + k]), sum(r[1] for r in rows[i:i + k])))
    return out


def rv32_library(root=None, frames=60, files=None, defines=()):
    import oracle
    root = Path(root) if root else LIB
    mp3s = sorted(root.rglob("*.mp3"))
    if files: mp3s = mp3s[:files]
    elf, sizes = rv32_build(defines)
    res = dict(stereo=[], mono=[])
    for f in mp3s:
        with tempfile.TemporaryDirectory() as td:
            try:
                gr = stage(f, frames, td)
            except Exception:
                continue
            if not gr: continue
            info = oracle.decode(oracle.build(), f, frames=1)
            rows, _ = rv32_counts(gr, elf)
            res["mono" if gr[0]["nch"] == 1 else "stereo"] += per_frame(rows, info.get("hz", 44100) < 32000)
    out = {"sizes": {k: v for k, v in sizes.items() if k.startswith("mp3v2_dct32") or k in ("mp3v2_unit_granule", "finish_slot", "silent_slot", "dct32_scaled",
                                                                                                "tau_poly_hw_start", "tau_poly_hw_finish", "tau_poly_hw_finish_left", "mp3v2_unit_selftest")}}
    for k in ("stereo", "mono"):
        v = res[k]
        if not v: out[k] = None; continue
        g = np.array([x[1] for x in v]); t = np.array([x[0] + x[1] for x in v])
        out[k] = dict(frames=len(v), glue_mean=float(g.mean()), glue_p99=float(np.percentile(g, 99)), glue_max=int(g.max()),
                      backend_mean=float(t.mean()), backend_p99=float(np.percentile(t, 99)), backend_max=int(t.max()))
    return out


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "corpus"
    kw = {k[2:]: int(argv[argv.index(k) + 1]) for k in ("--frames", "--files") if k in argv}
    if cmd == "corpus":
        r = corpus(); [print(n, json.dumps({k: v for k, v in d.items() if k in ("domains", "sat_word", "silent_slots")})) for n, d in r.items()]
        print(json.dumps(aggregate(r)))
    elif cmd == "library":
        if not LIB.is_dir(): print("library folder absent: skipped"); return 0
        print(json.dumps(aggregate(library(frames=kw.get("frames", 60), files=kw.get("files"), verbose=True))))
    elif cmd == "rv32":
        if not LIB.is_dir(): print("library folder absent: skipped"); return 0
        print(json.dumps(rv32_library(frames=kw.get("frames", 60), files=kw.get("files"))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
