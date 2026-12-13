#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera WP-16: the back end's first stage, fw2/decode/mp3v2/imdct.c (alias reduction, IMDCT, windows, overlap-add, frequency inversion), against the
float64 direct form of the standard's formulas (tools/mp3v2/imdct_harness.c, cross-checked here against tools/mp3v2/ref_backend.py).
Derivation and formats: docs/specs/features/mera/MP3_V2_IMDCT_DERIVATION.md. Host only; the rv32 part runs on the project's RV32IM simulator.

Checks:
  * tables: tools/mp3v2/gen_imdct_tables.py --check; the alias tables equal fw2/decode/mp3v2/tables.h; the factorisation (section 3 of the note) equals the
    direct DCT-IV in float64 for N = 18 and 6; the C reference equals ref_backend.py on corpus streams;
  * stage error <= 2^-22 of full scale on the 27 WP-08 corpus streams (all block types, mixed, MPEG-1/2/2.5) and on random
    stress spectra (legal window-switching sequences, mixed blocks with 2 and 4 long subbands, RESET, ZERO with garbage in xr, loose nz_lines), for the
    default arithmetic and for MP3V2_IMDCT_EXACT=1; the bias (mean error before the frequency inversion, on dense spectra) |mean| <= 2^-28;
    the coherent bias (per output slot, the mean over granules and subbands before the inversion, x 32: what the DCT32 adds in phase) <= 2^-22 on
    sparse spectra (zero lines inside nonzero subbands, the library's case: D-C11 follow-up) and on dense spectra;
  * the skipping path equals the full path (MP3V2_IMDCT_NO_SKIP=1) bit for bit, both arithmetics;
  * overlap state: carried across granules (a ZERO granule emits the previous tail), cleared by RESET, a RESET makes the output independent of history;
  * no undefined behaviour (UBSan, trapping) on stress spectra up to the format's limit (8 full scale), where saturation is counted and symmetric;
  * rv32: host and rv32 outputs are bit-identical (checksum); instructions per granule-channel recorded; code size of the hot path under the 4 KiB I$;
  * mutants: each of the MUTANTS below must fail at least one of the gates above.
Exit 1 on any failure."""
import sys, tempfile, shutil, struct, math
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"): sys.path.insert(0, str(ROOT / d))
import imdct_check as C

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)))
    if not ok: fails += 1

BOUND = 2.0 ** -22
BIAS = 2.0 ** -28
SLOT_BIAS = 2.0 ** -22
TD = Path(tempfile.mkdtemp(prefix="mp3v2_imdct_"))


def run_recs(exe, recs, name="r", sub=False):
    p = TD / (name + ".rec"); p.write_bytes(C.pack(recs))
    so = TD / (name + ".sub") if sub else None
    r = C.run(exe, p, sub_out=so)
    return (r, so.read_bytes()) if sub else r


def checksum(raw):
    v = np.frombuffer(raw, dtype="<i4").astype(np.uint64)
    s = 0
    for x in v.tolist(): s = (s * 31 + x) & 0xFFFFFFFF
    return s


# ------------------------------------------------------------------ data
CORPUS = C.corpus_records()
RAND = [C.random_records(seed=s, granules=1000) for s in (1, 2, 3)]
LOUD = C.random_records(seed=9, granules=300, peak=8.0)
DENSE = C.dense_records()
SPARSE = C.sparse_records()


def slot_bias(exe, recs, name="sb"):
    """max over the 18 output slots of |mean error before the frequency inversion| (over granules and subbands) x 32: the part of the stage error that the
    DCT32 sums in phase across the subbands (a per-sample bias that is the same in every subband; the random part averages out)"""
    p = TD / (name + ".rec"); p.write_bytes(C.pack(recs))
    so, ro = TD / (name + ".sub"), TD / (name + ".ref")
    C.run(exe, p, sub_out=so, ref_out=ro)
    s = np.fromfile(so, dtype="<i4").reshape(-1, 18, 32) / 2.0 ** 27
    r = np.fromfile(ro, dtype="<f8").reshape(-1, 18, 32)
    sign = np.ones((18, 32)); sign[1::2, 1::2] = -1
    return float(np.max(np.abs(((s - r) * sign).mean(axis=(0, 2))))) * 32


def gates(exe, exe_full, corpus, rand, label):
    """-> list of failure strings (empty = passes): error, bias, saturation on legal-range data, skip == full"""
    bad = []
    for name, recs, _ in corpus:
        r, a = run_recs(exe, recs, "c", sub=True)
        _, b = run_recs(exe_full, recs, "cf", sub=True)
        if r["max_err"] > BOUND: bad.append("%s %s error 2^%.2f" % (label, name, r["log2_max_err"]))
        if r["sat"]: bad.append("%s %s saturated" % (label, name))
        if a != b: bad.append("%s %s skip != full" % (label, name))
    for i, recs in enumerate(rand):
        r, a = run_recs(exe, recs, "r", sub=True)
        _, b = run_recs(exe_full, recs, "rf", sub=True)
        if r["max_err"] > BOUND: bad.append("%s random %d error 2^%.2f" % (label, i, r["log2_max_err"]))
        if r["sat"]: bad.append("%s random %d saturated" % (label, i))
        if a != b: bad.append("%s random %d skip != full" % (label, i))
    r = run_recs(exe, DENSE, "d")
    if abs(r["mean_err_uninverted"]) > BIAS: bad.append("%s bias %.2e (dense spectra, before inversion)" % (label, r["mean_err_uninverted"]))
    if r["max_err"] > BOUND: bad.append("%s dense error 2^%.2f" % (label, r["log2_max_err"]))
    for dn, recs in (("sparse", SPARSE), ("dense", DENSE)):
        b = slot_bias(exe, recs)
        if b > SLOT_BIAS: bad.append("%s coherent bias 2^%.2f (%s spectra, per slot x 32)" % (label, math.log2(b), dn))
    return bad


def state_gates(exe):
    bad = []
    rng = np.random.default_rng(4)
    x = C.q28((rng.random(576) * 2 - 1) * 0.3)
    garbage = rng.integers(-2 ** 31 + 1, 2 ** 31 - 1, 576)
    seq = [(0, 0, C.GRF_RESET, 32, 576, x), (0, 0, C.GRF_ZERO, 32, 0, garbage)]
    r, raw = run_recs(exe, seq, "s1", sub=True)
    second = np.frombuffer(raw, dtype="<i4")[576:]
    if not np.any(second): bad.append("state: the overlap tail is not carried into the next granule")
    if r["max_err"] > BOUND: bad.append("state: carried tail differs from the reference (2^%.2f)" % r["log2_max_err"])
    seq2 = [seq[0], (0, 0, C.GRF_ZERO | C.GRF_RESET, 32, 0, garbage)]
    _, raw = run_recs(exe, seq2, "s2", sub=True)
    if np.any(np.frombuffer(raw, dtype="<i4")[576:]): bad.append("state: RESET does not clear the overlap")
    B = C.random_records(seed=5, granules=40)
    B = [(c, bt, (fl | C.GRF_RESET) if i < 2 else fl, nl, nz, xr) for i, (c, bt, fl, nl, nz, xr) in enumerate(B)]
    A = C.random_records(seed=6, granules=40)
    _, alone = run_recs(exe, B, "s3", sub=True)
    _, after = run_recs(exe, A + B, "s4", sub=True)
    if after[-len(alone):] != alone: bad.append("state: output after RESET depends on the history")
    return bad


def main():
    # ---------------- tables and the factorisation
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "tools/mp3v2/gen_imdct_tables.py"), "--check"], capture_output=True, text=True)
    check("imdct_tables.h is what gen_imdct_tables.py writes (from the formulas)", r.returncode == 0, r.stdout)
    import gen_imdct_tables as G
    T = G.tables(); txt = (ROOT / "fw2/decode/mp3v2/tables.h").read_text()
    def arr(name):
        body = txt[txt.index(name + "[8] = {") + len(name) + 7: txt.index("};", txt.index(name + "[8] = {"))]
        return [int(v) for v in body.replace("\n", " ").split(",") if v.strip()]
    check("alias cs/ca (Q31) equal WP-09's tables.h", T["mp3v2_aa_cs"] == arr("mp3v2_alias_cs_q31") and T["mp3v2_aa_ca"] == arr("mp3v2_alias_ca_q31"))
    check("unsigned Q32 alias tables are 2x the Q31 ones within 1 LSB", all(abs(u - 2 * q) <= 1 for u, q in zip(T["mp3v2_aa_cs_u32"], T["mp3v2_aa_cs"]))
          and all(abs(u + 2 * q) <= 1 for u, q in zip(T["mp3v2_aa_ca_u32"], T["mp3v2_aa_ca"])))
    worst = 0.0
    rng = np.random.default_rng(3)
    for N in (18, 6):
        for _ in range(20):
            X = rng.standard_normal(N)
            direct = np.array([sum(X[k] * math.cos(math.pi / N * (n + .5) * (k + .5)) for k in range(N)) for n in range(N)])
            M = N // 2
            u = np.array([X[2 * m] + 1j * X[N - 1 - 2 * m] for m in range(M)]) * np.exp(-1j * np.pi * (np.arange(M) + 0.125) / N)
            U = np.fft.fft(u)
            Z = U * np.exp(-1j * np.pi * (np.arange(M) + 0.125) / N)
            y = np.zeros(N); y[0::2] = Z.real; y[N - 1::-2] = -Z.imag
            worst = max(worst, np.max(np.abs(y - direct)))
    check("the DCT-IV factorisation of the note (pre-twiddle, N/2-point DFT, post-twiddle) equals the direct form (N = 18, 6)", worst < 1e-12, worst)
    sign_ok = all(G.ymap(18, i) == ((1, i + 9) if i < 9 else (-1, 26 - i) if i < 27 else (-1, i - 27)) for i in range(36))
    check("IMDCT output symmetry x_i = y(i+9), -y(26-i), -y(i-27) (section 2)", sign_ok)

    # ---------------- builds
    exe = C.build(); exe_full = C.build(defines=["MP3V2_IMDCT_NO_SKIP=1"])
    exe_x = C.build(defines=["MP3V2_IMDCT_EXACT=1"]); exe_xf = C.build(defines=["MP3V2_IMDCT_EXACT=1", "MP3V2_IMDCT_NO_SKIP=1"])

    # ---------------- the C reference against ref_backend.py (the WP-06 float64 model)
    import ref_backend as R
    dmax = 0.0
    for name, recs, maps in CORPUS[:8]:
        p = TD / "x.rec"; p.write_bytes(C.pack(recs)); ro = TD / "x.ref"
        C.run(exe, p, ref_out=ro)
        ref = np.fromfile(ro, dtype="<f8").reshape(-1, 18, 32)
        b = R.Backend(spec_scale=R.MINIMP3_SPEC_UNIT)
        for j, ((ch, bt, fl, nl, nz, xr), (mp, d)) in enumerate(zip(recs, maps)):
            if fl & C.GRF_RESET: b.reset(ch)
            xq = np.asarray(xr, dtype=np.float64) / 2.0 ** 28
            spec = np.zeros(576)
            for pi, ii in enumerate(mp):
                if ii is not None: spec[pi] = xq[ii] * R.MINIMP3_SPEC_UNIT
            out = b.imdct_granule(ch, d["bt"], d["nlb"], spec, d["sfb"], d["nls"], d["nss"])
            dmax = max(dmax, np.max(np.abs(out.T - ref[j])))
    check("the harness's float64 reference equals ref_backend.py (8 corpus streams, all granules)", dmax < 1e-12, dmax)

    # ---------------- accuracy, skip == full, both arithmetics
    for e, f, label in ((exe, exe_full, "default"), (exe_x, exe_xf, "exact")):
        worst_c = max(run_recs(e, recs, "c")["log2_max_err"] for _, recs, _ in CORPUS)
        rr = [run_recs(e, recs, "r") for recs in RAND]
        rd = run_recs(e, DENSE, "d")
        print("     %s arithmetic: corpus max error 2^%.2f; random stress max 2^%.2f, rms %.2e; dense max 2^%.2f, bias (before inversion) %.2e;"
              " coherent bias sparse 2^%.2f, dense 2^%.2f" % (label, worst_c, max(x["log2_max_err"] for x in rr), max(x["rms_err"] for x in rr), rd["log2_max_err"],
                                                             rd["mean_err_uninverted"], math.log2(slot_bias(e, SPARSE)), math.log2(slot_bias(e, DENSE))))
        bad = gates(e, f, CORPUS, RAND, label)
        check("%s arithmetic: stage error <= 2^-22, |bias| <= 2^-28 (dense spectra), coherent bias <= 2^-22 (sparse and dense), no saturation, skip == full"
              " (27 streams, 3 x 2000 random granule-channels)" % label, not bad, bad[:4])
    types = run_recs(exe, sum(RAND, []), "all")["types"]
    corpus_types = [sum(run_recs(exe, recs, "c")["types"][k] for _, recs, _ in CORPUS) for k in range(5)]
    check("coverage: normal, start, short, stop and mixed granule-channels in both data sets", min(types) > 50 and min(corpus_types) > 5, (types, corpus_types))
    nl4 = sum(1 for recs in RAND for r in recs if r[1] == 2 and r[3] == 4)
    check("coverage: mixed blocks with 4 long subbands (MPEG-2.5 8 kHz rule)", nl4 > 20, nl4)

    # ---------------- state
    sb = state_gates(exe)
    check("overlap state: carried across granules, cleared by RESET, independent of history after RESET", not sb, sb)

    # ---------------- loud data: saturation counted, symmetric, no UB
    exe_u = C.build(defines=["MP3V2_IMDCT_NO_SKIP=0"], sanitize=True, name="imdct_ubsan")
    try:
        ru, raw = run_recs(exe_u, LOUD, "u", sub=True)
        v = np.frombuffer(raw, dtype="<i4")
        check("UBSan: no undefined behaviour at the format's limit (8 full scale per line); saturations counted (%d), never -2^31" % ru["sat"],
              ru["sat"] > 0 and v.min() > -2 ** 31)
        okc = all(run_recs(exe_u, recs, "uc")["sat"] == 0 for _, recs, _ in CORPUS[:6])
        r1 = run_recs(exe_u, RAND[0], "ur")
        check("UBSan: corpus and random stress spectra run clean", okc and r1["sat"] == 0)
    except RuntimeError as e:
        check("UBSan runs clean", False, e)

    # ---------------- rv32: bit-exact with the host, instruction counts, code size
    allrecs = sum((recs for _, recs, _ in CORPUS[:4]), [])
    try:
        rv = C.rv32_counts(allrecs)
        hs = checksum(b"".join(run_recs(exe, allrecs, "hall", sub=True)[1:]))
        check("rv32 output equals the host output bit for bit (checksum over %d granule-channels)" % len(allrecs), int(rv["misc"]["checksum"]) == hs,
              (rv["misc"], hs))
        check("rv32 build pulls in no libgcc routine", not rv["libgcc"], rv["libgcc"])
        sz = rv["sizes"]
        hot = sz.get("long_fast", 0) + sz.get("mp3v2_imdct_channel", 0) + sz.get("zero_sb", 0)
        check("hot path (long_fast + mp3v2_imdct_channel + zero_sb) %d B <= 4 KiB I$; alias %d B, post table %d B" % (hot, sz.get("alias", 0), sz.get("mp3v2_post18", 0)),
              0 < hot <= 4096 and sz.get("alias", 0) <= 4096)
        rng = np.random.default_rng(5)
        full = [(0, 0, 0, 32, 576, C.q28((rng.random(576) * 2 - 1) * 0.02)) for _ in range(8)]
        short = [(0, 2, 0, 0, 576, C.q28((rng.random(576) * 2 - 1) * 0.02)) for _ in range(8)]
        cf = int(np.mean(C.rv32_counts(full)["counts"][2:])); cs = int(np.mean(C.rv32_counts(short)["counts"][2:]))
        cc = C.rv32_counts(allrecs)["counts"]
        print("     rv32 instructions per granule-channel: full-band long %d, full-band short %d, corpus mean %d max %d" % (cf, cs, int(np.mean(cc)), max(cc)))
        check("rv32 instruction ceilings (regression guard): full-band long <= 36,000, full-band short <= 27,000 per granule-channel", cf <= 36000 and cs <= 27000, (cf, cs))
    except (RuntimeError, FileNotFoundError, IndexError) as e:
        check("rv32 harness runs", False, e)

    # ---------------- mutants
    mut_corpus = [c for c in CORPUS if c[0].startswith("blocks_")] + CORPUS[-3:]
    mut_rand = [C.random_records(seed=1, granules=400)]
    killed = 0
    for name, fname, old, new in MUTANTS:
        d = TD / ("m_" + name); d.mkdir()
        for p in C.SRC: shutil.copy(C.DEC / p.name, d / p.name)
        src = (d / fname).read_text()
        if src.count(old) < 1:
            check("mutant %s applies" % name, False, old); continue
        (d / fname).write_text(src.replace(old, new, 1))
        try:
            e = C.build(src_dir=d); f = C.build(src_dir=d, defines=["MP3V2_IMDCT_NO_SKIP=1"])
            bad = gates(e, f, mut_corpus, mut_rand, name) + state_gates(e)
        except (RuntimeError, Exception) as ex:
            bad = ["crash: %s" % str(ex)[:80]]
        killed += bool(bad)
        check("mutant %-14s fails the gates (%s)" % (name, bad[0] if bad else "SURVIVED"), bool(bad))
    print("     mutants killed: %d / %d" % (killed, len(MUTANTS)))

    shutil.rmtree(TD, ignore_errors=True)
    print("FAILURES: %d" % fails if fails else "all imdct checks passed")
    sys.exit(1 if fails else 0)


MUTANTS = [
    ("alias_sign", "imdct.c", "up[i] = (int32_t)((uint32_t)mulhsu(u, cs) - (uint32_t)mulhsu(l, ca));", "up[i] = (int32_t)((uint32_t)mulhsu(u, cs) + (uint32_t)mulhsu(l, ca));"),
    ("alias_bounds", "imdct.c", "int nb = bt != MP3V2_BT_SHORT ? 31 :", "int nb = bt != MP3V2_BT_SHORT ? 30 :"),
    ("pre_twiddle", "imdct.c", "r[n2] = PAIR(a, c, b, sn);", "r[n2] = PAIR(a, sn, b, c);"),
    ("dft3_sign", "imdct.c", "re[b] = mr + ki; im[b] = mi - kr;", "re[b] = mr - ki; im[b] = mi - kr;"),
    ("twiddle_idx", "imdct.c", "if (m1 == 2) { twiddle(r, i3, 1, 1, 0); twiddle(r, i3, 2, 2, 0); }", "if (m1 == 2) { twiddle(r, i3, 1, 0, 0); twiddle(r, i3, 2, 2, 0); }"),
    ("inversion", "imdct.c", "    int32_t nm = (sb & 1) ? -1 : 0;\n    const int32_t *pc = mp3v2_post18", "    int32_t nm = (sb & 1) ? 0 : -1;\n    const int32_t *pc = mp3v2_post18"),
    ("overlap_swap", "imdct.c", "pv[q_] = PAIR(ur_, c_[4], -ui_, c_[5]); pv[17 - q_] = PAIR(ur_, c_[6], -ui_, c_[7]);", "pv[17 - q_] = PAIR(ur_, c_[4], -ui_, c_[5]); pv[q_] = PAIR(ur_, c_[6], -ui_, c_[7]);"),
    ("window_type", "imdct.c", "int t = bt == MP3V2_BT_START ? 1 : bt == MP3V2_BT_STOP ? 2 : 0;", "int t = bt == MP3V2_BT_START ? 2 : bt == MP3V2_BT_STOP ? 1 : 0;"),
    ("mixed_edge", "imdct.c", "        if (sb < nl) {", "        if (sb <= nl) {"),
    ("skip_limit", "imdct.c", "int lim = nb > 0 && nb + 1 > sbz ? nb + 1 : sbz;", "int lim = sbz;"),
    ("reset_ignored", "imdct.c", "if (meta->flags & MP3V2_GRF_RESET) mp3v2_imdct_reset(st);", "if (0) mp3v2_imdct_reset(st);"),
    ("no_bias", "imdct.c", "(uint32_t)mulh((a), (b)) - (uint32_t)mulh(-(c), (d))))", "(uint32_t)mulh((a), (b)) + (uint32_t)mulh((c), (d))))"),
    ("floors_plus_1", "imdct.c", "(uint32_t)mulh((a), (b)) - (uint32_t)mulh(-(c), (d))))", "(uint32_t)mulh((a), (b)) + (uint32_t)mulh((c), (d)) + 1u))"),
    ("post_b_sign", "imdct.c", "int32_t o0_ = PAIR(ur_, c_[0], -ui_, c_[1])", "int32_t o0_ = PAIR(ur_, c_[0], ui_, c_[1])"),
    ("short_order", "imdct.c", "int32_t a = 2 * x[3 * (2 * m) + w], b = 2 * x[3 * (5 - 2 * m) + w];", "int32_t a = 2 * x[3 * (2 * m) + (w + 1) % 3], b = 2 * x[3 * (5 - 2 * m) + (w + 1) % 3];"),
    ("short_window", "imdct_tables.h", "static const int32_t mp3v2_post6[24] = {\n    155727927,", "static const int32_t mp3v2_post6[24] = {\n    -155727927,"),
    ("block_scale", "imdct.c", "#define T0BITS 27", "#define T0BITS 29"),
]

if __name__ == "__main__":
    main()
