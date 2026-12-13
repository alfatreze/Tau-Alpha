#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""MP3 decoder v2, WP-12: driver for the fixed-point pipeline model tools/mp3v2/fixed_model.c (own code, Tau Alpha).

The C model holds the fixed-point arithmetic (docs/specs/features/mera/MP3_V2_FIXED_POINT_FORMATS.md) and an exact double reference of every stage; this driver builds it,
feeds it the float oracle's stage dumps (tools/mp3_v2/oracle.py, the spectrum after stereo processing in minimp3's half scale), cross-checks the C double reference
against the WP-06 float64 model (tools/mp3v2/ref_backend.py), and measures the window unit's wide domain (a) and 16-bit domain (b) from the model's words.

  fixed_model.py requant [--interp 2|3] [--frac F] [--tq Q]        exhaustive requantisation test (JSON)
  fixed_model.py random [--granules N] [--mode p64|mulh] [...]      the whole chain from (q, E4, MS) on random spectra (JSON)
  fixed_model.py streams [--mode p64|mulh]                          the synthetic stream catalog (tools/mp3_v2/synth_stream.py) through oracle + model
  fixed_model.py library [ROOT] [--frames N] [--mode p64|mulh] [--domains]   every .mp3 below ROOT (the owner's library; read-only; skipped when absent)
Library use: build(), run(), requant(), random_chain(), stream_chain(), catalog(), library()."""
import hashlib, json, os, subprocess, sys, tempfile, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"):
    sys.path.insert(0, str(ROOT / d))
SRC = Path(__file__).with_name("fixed_model.c")
TABLES = ROOT / "fw2/decode/mp3v2/tables.h"
OUT = ROOT / "build/mp3v2"
FLAGS = ["-O2", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-const-variable", "-ffp-contract=off"]
LIB = next((p / "test music" for p in ROOT.parents if (p / "test music").is_dir()), ROOT.parent / "test music")   # the owner's library (a sibling of the checkout)


REAL_SRC = [TABLES.parent / n for n in ("imdct.c", "imdct.h", "imdct_tables.h", "dct32.c", "dct32.h", "dct32_core.h", "mera_stages.h")]


def build(real=False):
    """real (WP-17): the chain's fixed back end is the REAL one instead of this model's direct forms: True (both), "imdct" (fw2/decode/mp3v2/imdct.c only) or
    "dct32" (dct32.c only)"""
    import oracle
    OUT.mkdir(parents=True, exist_ok=True)
    tag = {True: "real", "imdct": "real_imdct", "dct32": "real_dct32"}.get(real, "")
    name = "fixed_model_" + tag if tag else "fixed_model"
    exe, stamp = OUT / name, OUT / (name + ".stamp")
    defs = os.environ.get("MERA_DEFINES", "").split() if real else []     # e.g. "MP3V2_IMDCT_EXACT=1 MP3V2_DCT32_EXACT=1": the exact builds of the real stages
    if defs: name += "_" + hashlib.sha256(" ".join(defs).encode()).hexdigest()[:8]
    extra = b"".join(p.read_bytes() for p in REAL_SRC) + tag.encode() + " ".join(defs).encode() if real else b""
    key = hashlib.sha256(SRC.read_bytes() + TABLES.read_bytes() + (TABLES.parent / "spectrum.h").read_bytes() + extra + " ".join(FLAGS).encode()).hexdigest()
    if exe.exists() and stamp.exists() and stamp.read_text() == key:
        return exe
    define = {True: "MERA_REAL_BACKEND", "imdct": "MERA_REAL_IMDCT", "dct32": "MERA_REAL_DCT32"}.get(real)
    srcs = [str(SRC)] + ([str(TABLES.parent / "imdct.c"), str(TABLES.parent / "dct32.c"), "-D" + define, "-Wno-unused-function", *["-D" + d for d in defs]] if real else [])   # clang warns about unused static inline helpers only in a main file
    subprocess.run([os.environ.get("CC", "cc"), *oracle._sdk_args(), *FLAGS, "-I", str(TABLES.parent), "-o", str(exe), *srcs, "-lm"], check=True)
    stamp.write_text(key)
    return exe


def run(*args, real=False):
    r = subprocess.run([str(build(real)), *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("fixed_model %s failed: %s" % (" ".join(map(str, args)), r.stderr.strip()))
    return json.loads(r.stdout.strip().splitlines()[-1])


def _opts(frac=None, tq=None, interp=None, mode=None, subfrac=None, imdct_q=None, dct_q=None):
    o = []
    if imdct_q is not None: o += ["--imdct-q", imdct_q]
    if dct_q is not None: o += ["--dct-q", dct_q]
    if frac is not None: o += ["--frac", frac]
    if subfrac is not None: o += ["--subfrac", subfrac]
    if tq is not None: o += ["--tq", tq]
    if interp is not None: o += ["--interp", interp]
    if mode is not None: o += ["--mode", mode]
    return o


def requant(**kw):
    return run("requant", *_opts(**kw))


def random_chain(granules=2000, seed=1, peak=1.6, real=False, pregain=None, words_out=None, **kw):
    """the whole chain from (q, E4, MS) on random stress spectra (every line up to `peak` full scale, legal block sequences); real: the WP-16/WP-17 back end;
    pregain: Q15 pre-gain folded into the band scale (None: the path without a pre-gain)"""
    extra = (["--pregain", pregain] if pregain is not None else []) + (["--words-out", words_out] if words_out else [])
    return run("random", "--granules", granules, "--seed", seed, "--peak", peak, *extra, *_opts(**kw), real=real)


# ------------------------------------------------------------------ synthetic streams (the WP-06 catalog, rebuilt here from synth_stream.py)
LEGAL = [0, 0, 1, 2, 2, 3, 0, 1, 3, 0, 1, 2, 2, 2, 3, 1, 2, 3, 0, 0, 0, 1, 2, 3]


def frames(version, mode, mode_ext=0, mixed=False, sr_idx=0, types=LEGAL, gain=194, pairs=288, seed=100, br=14):
    import synth_stream as S
    ngr = 2 if version == 1 else 1
    ch = 1 if mode == 3 else 2
    out = []
    for i in range(0, len(types), ngr):
        bt = []
        for g in range(ngr): bt += [types[i + g]] * ch
        out.append(S.frame(version=version, mode=mode, mode_ext=mode_ext, window=[1 if b else 0 for b in bt], block_type=bt, mixed=[1 if (mixed and b == 2) else 0 for b in bt],
                           gain=gain, seed=seed + i, pairs=pairs, sr_idx=sr_idx, br_idx=br))
    return b"".join(out)


def catalog():
    return {
        "mpeg1 stereo 44.1 kHz, all block types": frames(1, 0),
        "mpeg1 joint stereo MS 48 kHz": frames(1, 1, 2, sr_idx=1, gain=195, seed=300),
        "mpeg1 mono 32 kHz": frames(1, 3, sr_idx=2, gain=194, seed=500),
        "mpeg2 LSF stereo 22.05 kHz": frames(2, 0, seed=700),
        "mpeg2 LSF mono 16 kHz": frames(2, 3, sr_idx=2, gain=196, seed=900),
        "mpeg2.5 stereo 11.025 kHz": frames(25, 0, seed=1100),
        "mpeg1 mixed blocks": frames(1, 0, mixed=True, types=[2] * 8, seed=1300),
        "mpeg2 LSF mixed blocks": frames(2, 0, mixed=True, types=[2] * 6, seed=1500),
        "mpeg1 loud (gain 200), all block types": frames(1, 0, gain=200, seed=1900),
    }


def stream_chain(mp3, frames_limit=None, domains=True, mode=None, frac=None, subfrac=None, imdct_q=None, dct_q=None, real=False):
    """oracle stage dump of one file -> fixed model chain (JSON) plus, when domains: the cross-check of the C double reference against ref_backend and the
    unit's wide/16-bit domains computed from the model's fixed words"""
    import oracle, ref_backend as R
    exe = oracle.build_stage()
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        info = oracle.decode(exe, mp3, stage=td / "s.stage", f32=td / "s.f32", frames=frames_limit)
        args = ["chain", td / "s.stage", *_opts(mode=mode, frac=frac, subfrac=subfrac, imdct_q=imdct_q, dct_q=dct_q)]
        if domains: args += ["--sub-out", td / "sub.f64", "--words-out", td / "w.i32"]
        res = run(*args, real=real)
        res["info"] = info
        if not domains:
            return res
        gr = R.read_stage(td / "s.stage")
        sub_c = np.fromfile(td / "sub.f64", dtype="<f8").reshape(-1, 32, 18)
        words = np.fromfile(td / "w.i32", dtype="<i4").astype(np.int64).reshape(-1, 18, 32)
        b = R.Backend(spec_scale=R.MINIMP3_SPEC_UNIT)
        nch = gr[0]["nch"] if gr else 1
        xdiff, ref_pcm, wsl = 0.0, [[] for _ in range(nch)], [[] for _ in range(nch)]
        hist = [None] * nch
        pres, qs = [[] for _ in range(nch)], [[] for _ in range(nch)]
        hist_i, pres_i = [None] * nch, [[] for _ in range(nch)]          # baseline: the same unit fed with ideally rounded words of the exact subband samples
        r = 0
        for g in gr:
            if g["qmf_zero"]:
                b.hist[:] = 0; hist = [None] * nch; hist_i = [None] * nch
            for c, ch in enumerate(g["ch"]):
                if ch["ovz"]: b.overlap[c] = 0
                sub = b.imdct_granule(c, ch["bt"], ch["nlb"], ch["spec"], ch["sfb"], ch["nls"], ch["nss"])
                xdiff = max(xdiff, float(np.max(np.abs(sub - sub_c[r]))))
                ref_pcm[c].append(b.synth(c, sub))
                pre, q, hist[c] = R.unit_window(words[r], hist[c])
                pres[c].append(pre.reshape(-1)); qs[c].append(q.reshape(-1))
                wi, _ = R.unit_words(sub.T)
                pre_i, _, hist_i[c] = R.unit_window(wi, hist_i[c])
                pres_i[c].append(pre_i.reshape(-1))
                r += 1
        res["xcheck_vs_ref_backend"] = xdiff
        if r:
            ref = np.stack([np.concatenate(ref_pcm[c]) for c in range(nch)], axis=1)
            pre = np.stack([np.concatenate(pres[c]) for c in range(nch)], axis=1)
            q16 = np.stack([np.concatenate(qs[c]) for c in range(nch)], axis=1)
            res["domains"] = R.compare_domains(ref, pre=pre, q16=q16)
            res["domains_ideal_words"] = R.compare_domains(ref, pre=np.stack([np.concatenate(pres_i[c]) for c in range(nch)], axis=1))
            res["wide_fixed_vs_ideal_max_lsb"] = float(np.max(np.abs(pre - np.stack([np.concatenate(pres_i[c]) for c in range(nch)], axis=1))))
            res["peak_pcm"] = float(np.max(np.abs(ref)))
        return res


def streams(mode=None, frac=None, verbose=False):
    out = {}
    with tempfile.TemporaryDirectory() as td:
        for name, data in catalog().items():
            p = Path(td) / "s.mp3"; p.write_bytes(data)
            out[name] = stream_chain(p, mode=mode, frac=frac)
            if verbose:
                d = out[name]
                print("%-42s sub 2^%.2f word 2^%.2f wide max %.4f (ideal words %.4f, fixed-ideal %.4f) LSB rms %.5f, 16-bit equal %d / 1 LSB %d / more %d, sat %d, xcheck %.1e" % (
                    name, d["chain_subband"]["log2_max"], d["chain_word"]["log2_max"], d["domains"]["wide"]["max"], d["domains_ideal_words"]["wide"]["max"],
                    d["wide_fixed_vs_ideal_max_lsb"], d["domains"]["wide"]["rms"],
                    d["domains"]["s16"]["equal"], d["domains"]["s16"]["one_lsb"], d["domains"]["s16"]["more"], total_saturation(d), d["xcheck_vs_ref_backend"]), flush=True)
    return out


SAT_KEYS = ("sat_requant", "sat_stereo_ms", "sat_stereo_is", "sat_alias", "sat_imdct", "sat_overlap", "sat_inversion", "sat_word", "wrap_acc64_imdct", "wrap_acc64_dct", "wrap_acc32_mulh")


def total_saturation(d):
    return sum(d[k] for k in SAT_KEYS)


def library(root=LIB, frames_limit=None, mode=None, verbose=True, domains=False, real=False, files=None, **fmt):
    """every .mp3 below root through oracle + model (chain only unless domains: then also the unit's wide and 16-bit domains, slower). -> aggregate"""
    files = sorted(Path(root).rglob("*.mp3"))[:files] if files else sorted(Path(root).rglob("*.mp3"))
    agg = dict(files=0, granule_channels=0, sat=0, worst_sub=0.0, worst_word=0.0, worst_imdct=0.0, worst_alias=0.0, worst_dct=0.0, max_xr=0.0, max_alias=0.0,
               max_sub=0.0, max_word=0.0, secs=0.0, types=[0, 0, 0, 0], mixed=0, rms_sub2=0.0, n_sub=0,
               wide_max=0.0, wide_ideal_max=0.0, wide_fix_vs_ideal=0.0, wide_rms2=0.0, n_pcm=0, s16_equal=0, s16_one=0, s16_more=0, xcheck=0.0)
    for f in files:
        t0 = time.time()
        d = stream_chain(f, frames_limit=frames_limit, domains=domains, mode=mode, real=real, **fmt)
        if domains and "domains" in d:
            w, s = d["domains"]["wide"], d["domains"]["s16"]
            agg["wide_max"] = max(agg["wide_max"], w["max"]); agg["wide_ideal_max"] = max(agg["wide_ideal_max"], d["domains_ideal_words"]["wide"]["max"])
            agg["wide_fix_vs_ideal"] = max(agg["wide_fix_vs_ideal"], d["wide_fixed_vs_ideal_max_lsb"]); agg["xcheck"] = max(agg["xcheck"], d["xcheck_vs_ref_backend"])
            agg["wide_rms2"] += w["rms"] ** 2 * w["n"]; agg["n_pcm"] += w["n"]
            agg["s16_equal"] += s["equal"]; agg["s16_one"] += s["one_lsb"]; agg["s16_more"] += s["more"]
        dt = time.time() - t0
        agg["files"] += 1; agg["granule_channels"] += d["granule_channels"]; agg["sat"] += total_saturation(d); agg["secs"] += dt
        for k, s in (("worst_sub", "chain_subband"), ("worst_word", "chain_word"), ("worst_imdct", "stage_imdct"), ("worst_alias", "stage_alias"), ("worst_dct", "stage_dct32")):
            agg[k] = max(agg[k], d[s]["max"])
        for k, s in (("max_xr", "max_abs_xr"), ("max_alias", "max_abs_alias"), ("max_sub", "max_abs_subband"), ("max_word", "max_word")):
            agg[k] = max(agg[k], d[s])
        for i in range(4): agg["types"][i] += d["types"][i]
        agg["mixed"] += d["mixed"]
        agg["rms_sub2"] += d["chain_subband"]["rms"] ** 2 * d["chain_subband"]["n"]; agg["n_sub"] += d["chain_subband"]["n"]
        if verbose:
            print("%3d sub 2^%.2f word 2^%.2f imdct 2^%.2f xr %.4f sub %.4f word 2^%.2f sat %d %.1fs" % (
                agg["files"], d["chain_subband"]["log2_max"], d["chain_word"]["log2_max"], d["stage_imdct"]["log2_max"], d["max_abs_xr"], d["max_abs_subband"],
                d["log2_max_word"], total_saturation(d), dt), flush=True)
    agg["rms_sub"] = (agg.pop("rms_sub2") / agg["n_sub"]) ** 0.5 if agg["n_sub"] else 0.0
    w2 = agg.pop("wide_rms2")
    agg["wide_rms"] = (w2 / agg["n_pcm"]) ** 0.5 if agg["n_pcm"] else 0.0
    return agg


def _arg(argv, name, default=None, conv=str):
    return conv(argv[argv.index(name) + 1]) if name in argv else default


def main(argv):
    if len(argv) < 2:
        print(__doc__); return 2
    cmd = argv[1]
    kw = dict(mode=_arg(argv, "--mode"), frac=_arg(argv, "--frac", None, int), subfrac=_arg(argv, "--subfrac", None, int), imdct_q=_arg(argv, "--imdct-q", None, int),
              dct_q=_arg(argv, "--dct-q", None, int))
    if cmd == "requant":
        print(json.dumps(requant(frac=kw["frac"], tq=_arg(argv, "--tq", None, int), interp=_arg(argv, "--interp", None, int)))); return 0
    lkw = {k: v for k, v in kw.items() if k != "frac"}
    if cmd == "random":
        print(json.dumps(random_chain(granules=_arg(argv, "--granules", 2000, int), seed=_arg(argv, "--seed", 1, int), peak=_arg(argv, "--peak", 1.6, float),
                                      interp=_arg(argv, "--interp", None, int), **kw))); return 0
    if cmd == "streams":
        streams(verbose=True, mode=kw["mode"], frac=kw["frac"]); return 0
    if cmd == "library":
        root = argv[2] if len(argv) > 2 and not argv[2].startswith("--") else LIB
        if not Path(root).is_dir():
            print("library folder absent: skipped"); return 0
        print(json.dumps(library(root, frames_limit=_arg(argv, "--frames", None, int), domains="--domains" in argv, **lkw))); return 0
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
