#!/usr/bin/env python3
"""Mera WP-17: DCT32 + the window-unit glue (fw2/decode/mp3v2/dct32.c, dct32_core.h, unit_glue.c) through the REAL driver fw2/decode/poly_hw.c and a
register-level model of the unit whose arithmetic is the golden model sim/mp3_poly_model_core.h (tools/mp3v2/backend_unit_harness.c), against the float64
reference tools/mp3v2/ref_backend.py. Derivation and formats: docs/features/MP3_V2_DCT32_DERIVATION.md. Host only; the rv32 part runs on the project's
RV32IM simulator with the unit stubbed (the plan's instruction gate).

Checks:
  * generator: tools/mp3v2/gen_dct32.py --check (the factorisation equals the DCT-II matrix and the no-wrap proof holds, both asserted by the generator);
  * DCT32 stage: words against round(2^23 X) in float64 on random slots at every block scale (max error <= 0.85 x 2^s words, rms, the mean of the word
    rounding), zero in -> zero out, the range-check edges, inputs at the format's limit: saturated words exactly +-(2^31 - 1), never wrapped, counted;
    UBSan (trapping) clean;
  * the whole back end on the 27 WP-08 corpus streams: PCM in the wide domain within the WP-12 gate 2^-21 = 0.0156 LSB of the float64 reference, 16-bit
    output never more than 1 LSB from the rounded reference, the 16-bit output is the unit's rounding of the wide value, no protocol slip, every sample
    written, mono through the unit with the right half equal to the left (B-1172); the loud synthetic stream (peaks 10 full scale) clips exactly;
  * the owner's library (a sample; skipped when `test music/` is absent): 16-bit never more than 1 LSB; the wide domain with the default build (D-C11's
    bias-compensated IMDCT) is REPORTED against the gate (it misses it: see the audit entry), and the exact-IMDCT build must meet it (so the DCT32 and glue meet
    their share);
  * timing never changes the PCM (M-1004: random unit busy times); the failure rule (M-208): an absent unit, a unit that never finishes a slot, a clear that
    never finishes -> counted silence, nothing else; the self-test (M-209): a good unit passes and changes nothing, a faulty unit is caught, counted and
    disabled; the self-test table equals tools/mp3_v2/window_abi_check.py --selftest;
  * saturation (M-801, M-802, M-805): spectra at the format's limit saturate words (counted, flag set), no undefined behaviour;
  * pre-gain (D-C04, M-502): the WP-12 chain with the REAL back end, pre-gain unity versus no pre-gain path: bit-identical words; pre-gains below unity
    within the chain gate;
  * the WP-12 chain re-run with the real IMDCT and DCT32 (D-C11's open question): requantiser output to subband samples <= 2^-22 on random stress
    spectra (3 seeds) and on the library sample;
  * rv32: the pushed words are bit-identical to the host build (checksum, M-1001); instructions per frame for DCT32 + glue and for the whole back end
    (IMDCT + DCT32 + glue), stereo and mono, against the plan's gate (stereo <= 200 k, mono <= 150 k, on the mean); the hot code under 4 KiB;
  * mutants: each of the MUTANTS below must fail at least one of the quick checks.
Exit 1 on any failure."""
import json, math, re, shutil, struct, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"): sys.path.insert(0, str(ROOT / d))
import backend_check as B

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)), flush=True)
    if not ok: fails += 1

WIDE_GATE = 2.0 ** -21 * 2 ** 15                                     # 2^-21 of full scale in LSB = 0.015625 (formats document section 5)
CHAIN_GATE = 2.0 ** -22
TD = Path(tempfile.mkdtemp(prefix="mp3v2_wp17_"))
F_UNIT_SILENT, F_SATURATED = 1 << 5, 1 << 6
XMAT = np.cos(np.arange(32)[:, None] * (2 * np.arange(32)[None, :] + 1) * np.pi / 64)
MORDER = np.array([0 if P == 0 else (15 + P if P <= 16 else 32 - P) for P in range(32)])


# ------------------------------------------------------------------ DCT32 stage
def dct_ref(slots):
    """exact words 2^23 X[m(P)] in float64 (unrounded) from Q5.27 slots"""
    return (np.asarray(slots, dtype=np.float64) / 2 ** 27) @ XMAT.T[:, MORDER] * 2 ** 23


def block_scale(slots):
    m = np.bitwise_or.reduce(np.where(slots < 0, -slots - 1, slots).astype(np.int64), axis=1)
    s = np.zeros(len(slots), dtype=int)
    for i, v in enumerate(m):
        while (int(v) >> int(s[i])) >= 2 ** 26: s[i] += 1
    return s


def dct_stage(exe, quick=False):
    """-> list of (name, ok, detail)"""
    out = []
    rng = np.random.default_rng(17)
    n = 1500 if quick else 6000
    worst, stats = 0.0, {}
    for amp in (0.01, 0.3, 0.49, 0.9, 1.9, 3.9, 7.9, 15.9):
        x = np.round((rng.random((n, 32)) * 2 - 1) * amp * 2 ** 27).astype(np.int64)
        x = np.clip(x, -(2 ** 31 - 1), 2 ** 31 - 1)
        w, sat = B.dct_only(exe, x)
        e = w - dct_ref(x)
        s = block_scale(x)
        lim = 0.85 * 2.0 ** s
        ok = sat == 0 and bool(np.all(np.abs(e) <= lim[:, None]))
        stats[amp] = (float(np.max(np.abs(e))), float(np.sqrt(np.mean(e * e))), float(np.mean(e)), int(s.max()))
        out.append(("dct32 random amp %.2f FS: max %.3f words (<= 0.85 x 2^s, s <= %d), rms %.3f, sat 0" % (amp, stats[amp][0], s.max(), stats[amp][1]), ok,
                    "max %.3f sat %d" % (stats[amp][0], sat)))
    # the hot path (s = 0): rms and the mean of round-half-up from Q27 to 2^23 (+1/32 word); s = 1: +1/16 (half to even on the inputs keeps it there)
    out.append(("dct32 s = 0: rms %.4f <= 0.31 words, mean %.4f = 1/32 +- 0.008" % (stats[0.3][1], stats[0.3][2]), stats[0.3][1] <= 0.31 and abs(stats[0.3][2] - 1 / 32) <= 0.008, stats[0.3]))
    out.append(("dct32 s = 1: mean %.4f = 1/16 +- 0.015" % stats[0.9][2], abs(stats[0.9][2] - 1 / 16) <= 0.015, stats[0.9]))
    # zero, edges of the range check, limits
    edge = [np.zeros(32), np.full(32, -2 ** 26), np.full(32, 2 ** 26 - 1), np.r_[np.full(16, 2 ** 27 - 1), np.zeros(16)], np.r_[np.zeros(16), np.full(16, -2 ** 27)],
            np.full(32, 2 ** 31 - 1), np.full(32, -(2 ** 31 - 1)), np.tile([2 ** 31 - 1, -(2 ** 31 - 1)], 16), np.r_[2 ** 31 - 1, np.zeros(31)],
            (np.arange(32) % 3 - 1) * (2 ** 31 - 1), np.full(32, 1), np.full(32, -1),
            np.full(32, 3 * 2 ** 26), np.tile([3 * 2 ** 26, -3 * 2 ** 26], 16)]      # inputs in range, a_k (then b_k) = 3 x 2^27 out of range
    x = np.array(edge, dtype=np.int64)
    w, sat = B.dct_only(exe, x)
    ref = dct_ref(x)
    sref = np.clip(ref, -(2 ** 31 - 1), 2 ** 31 - 1)
    exp_sat = int(np.sum(np.abs(np.round(ref)) > 2 ** 31 - 1))
    s = block_scale(x)
    # the analytic bound (derivation note section 4): core error <= 15.2 LSB of Q27, plus at s > 0 the input rounding (1/2 LSB x L1 32), scaled by 2^(s-4), plus 1/2
    lim = np.where(s > 0, 0.5 + 31.2 * 2.0 ** (s - 4), 0.5 + 15.2 / 16)
    ok_vals = bool(np.all(np.abs(w - sref) <= lim[:, None]))
    # a zero slot: the bias constants leave words of at most +-1, which the unit turns into exact zeros (|sum| <= 715,784 / 2^26 = 0.0107 LSB, ABI section 5)
    out.append(("dct32 zero slot -> words within +-1 (max %d)" % np.max(np.abs(w[0])), bool(np.all(np.abs(w[0]) <= 1)), w[0]))
    out.append(("dct32 edges and limits: every word within the analytic bound of the clamped exact value", ok_vals, np.max(np.abs(w - sref) - lim[:, None])))
    out.append(("dct32 limits: saturated words exactly +-(2^31 - 1), %d counted (expected %d), never wrapped" % (sat, exp_sat),
                sat == exp_sat and bool(np.all(np.abs(w) <= 2 ** 31 - 1)) and bool(np.all(np.sign(w[np.abs(ref) > 2 ** 24]) == np.sign(ref[np.abs(ref) > 2 ** 24]))), (sat, exp_sat)))
    return out, stats


# ------------------------------------------------------------------ streams
STREAMS = {}


def prep_stream(path, frames=None):
    key = (str(path), frames)
    if key not in STREAMS:
        d = TD / ("s%d" % len(STREAMS)); d.mkdir()
        gr = B.stage(path, frames, d)
        STREAMS[key] = (gr, B.prepare(gr))
    return STREAMS[key]


def run_stream(exe, path, args=(), frames=None):
    gr, prep = prep_stream(path, frames)
    d = TD / "run"; d.mkdir(exist_ok=True)
    return B.compare(exe, gr, d, args=args, prep=prep)


def stream_ok(r, wide=True):
    d = r.get("domains")
    if not d: return False, "no domains (lengths %s)" % r.get("length_mismatch")
    bad = []
    if wide and d["wide"]["max"] > WIDE_GATE: bad.append("wide %.4f" % d["wide"]["max"])
    if d["s16"]["more"]: bad.append("16-bit more than 1 LSB: %d" % d["s16"]["more"])
    if not r["s16_equals_unit_of_wide"]: bad.append("16-bit is not the rounding of the wide value")
    if r["ignored_push"] or r["ignored_go"] or r["read_busy"]: bad.append("protocol slips")
    if r["canary"] or r["silent_slots"] or r["sat_word"]: bad.append("canary/silent/sat %d/%d/%d" % (r["canary"], r["silent_slots"], r["sat_word"]))
    if not r["mono_right_equals_left"]: bad.append("mono right != left")
    return not bad, ", ".join(bad)


def extreme_records(td):
    """granules whose spectra sit at the format's limit (every line +-(2^31 - 1), long blocks), to drive the IMDCT and the word clamp"""
    b = bytearray()
    for g in range(4):
        b += struct.pack("<4i", 2, 1 if g == 0 else 0, 0, 0)
        for c in range(2):
            xr = np.where((np.arange(576) + g + c) % 2, 2 ** 31 - 1, -(2 ** 31 - 1)).astype("<i4")
            b += struct.pack("<8i", c, 0, 2 if g == 0 else 0, 32, 576, 0, 0, 0) + xr.tobytes()
    p = Path(td) / "extreme.rec"; p.write_bytes(bytes(b))
    return p


def quick_suite(exe, label=""):
    """the checks every mutant is run against -> number of failed checks"""
    nf = 0
    res, _ = dct_stage(exe, quick=True)
    nf += sum(1 for _, ok, _ in res if not ok)
    for name in ("blocks_m1_44k_stereo.l3", "random_m1_44k_mono.l3"):
        try:
            r = run_stream(exe, ROOT / "tools/mp3_v2/corpus" / name)
            nf += 0 if stream_ok(r)[0] else 1
        except Exception:
            nf += 1
    nf += sum(1 for ok in failure_checks(exe, quick=True) if not ok[1])
    try:
        r = B.run(exe, extreme_records(TD))
        nf += 0 if (r["sat_word"] > 0 and r["flags"] & F_SATURATED) else 1
    except Exception:
        nf += 1
    return nf


def failure_checks(exe, quick=False):
    """M-208 / M-209 / M-1004 on one stereo and one mono stream -> list of (name, ok, detail)"""
    out = []
    for name in (("blocks_m1_44k_stereo.l3",) if quick else ("blocks_m1_44k_stereo.l3", "random_m1_44k_mono.l3")):
        p = ROOT / "tools/mp3_v2/corpus" / name
        try:
            base = run_stream(exe, p)
        except Exception as e:
            out.append(("%s: base run" % name, False, e)); continue
        q = base["q16"]; nch = q.shape[1]
        slots = base["granules"] * 18
        r = run_stream(exe, p, args=["--randbusy", "5"])
        out.append(("%s: random unit busy times give the same PCM (M-1004)" % name, np.array_equal(r["q16"], q) and r["stat_timeout"] == 0, ""))
        r = run_stream(exe, p, args=["--absent"])
        out.append(("%s: absent unit -> %d of %d slots counted silence, PCM all zero, flag set" % (name, r["silent_slots"], slots),
                    r["silent_slots"] == slots and r["stat_silent"] == slots and not np.any(r["q16"]) and r["flags"] & F_UNIT_SILENT and r["gos"] == 0 and r["canary"] == 0, ""))
        N = 40
        r = run_stream(exe, p, args=["--never", str(N)])
        rows = N * 32
        out.append(("%s: a unit that never finishes slot %d -> earlier slots unchanged, the rest counted silence, timeout counted, unit disabled" % (name, N),
                    np.array_equal(r["q16"][:rows], q[:rows]) and not np.any(r["q16"][rows:]) and r["silent_slots"] == slots - N and r["stat_timeout"] == 1
                    and r["enable"] == 0 and r["canary"] == 0 and r["flags"] & F_UNIT_SILENT, (r["silent_slots"], slots - N, r["stat_timeout"])))
        r = run_stream(exe, p, args=["--never-clear"])
        out.append(("%s: a clear that never finishes -> every slot counted silence" % name,
                    r["silent_slots"] == slots and not np.any(r["q16"]) and r["stat_timeout"] == 1 and r["canary"] == 0, (r["silent_slots"], r["stat_timeout"])))
        r = run_stream(exe, p, args=["--selftest"])
        out.append(("%s: self-test on a good unit passes and changes nothing (M-209)" % name,
                    r["selftest_pass"] == r["selftest_runs"] >= 1 and np.array_equal(r["q16"], q) and r["stat_mismatch"] == 0, (r["selftest_runs"], r["selftest_pass"])))
        r = run_stream(exe, p, args=["--selftest", "--corrupt"])
        out.append(("%s: self-test catches a faulty unit: mismatch counted, unit disabled, every slot counted silence" % name,
                    r["selftest_pass"] == 0 and r["stat_mismatch"] == 1 and r["enable"] == 0 and r["silent_slots"] == slots and not np.any(r["q16"]), (r["stat_mismatch"], r["silent_slots"])))
        if not quick:
            r = run_stream(exe, p, args=["--corrupt"])
            out.append(("%s: (control) the faulty unit without the self-test does change the PCM" % name, not np.array_equal(r["q16"], q), ""))
    return out


MUTANTS = [
    ("word rounding dropped (truncation)", "dct32.c", "if (!mp3v2_dct32_core(s, w, 4, 8, k)) return 0;", "if (!mp3v2_dct32_core(s, w, 4, 0, k)) return 0;"),
    ("bias constants of the truncated pairs removed", "dct32.c", "#define K2(n) (n)", "#define K2(n) 0"),
    ("push order: X[16] and X[17] swapped", "dct32_core.h", "/* X[16] */", None),
    ("a coefficient off by 2^-12", "dct32_core.h", "static const uint32_t mp3v2_dct32_k", None),
    ("a product's sign flipped", "dct32_core.h", "- TR(", "+ TR("),
    ("range check too wide (2^29)", "dct32_core.h", "if (o >= (1u << 28)) return 1;", "if (o >= (1u << 30)) return 1;"),
    ("scaled path: inputs rounded half up", "dct32.c", "q += (r > half || (r == half && (q & 1)));", "q += (r >= half);"),
    ("scaled path: word shift off by one", "dct32.c", "mp3v2_dct32_core(t, w, 4 - sc,", "mp3v2_dct32_core(t, w, 5 - sc,"),
    ("s = 5: no saturation (wraps)", "dct32.c", "if (v > MP3V2_QMAX / 2) { w[i] = MP3V2_QMAX; sat++; }", "if (0) { w[i] = MP3V2_QMAX; sat++; }"),
    ("mono: second channel from stale words, right half read", "unit_glue.c", "int32_t *w1 = nch == 2 ? work + 32 : work;", "int32_t *w1 = work + 32;"),
    ("silent slot not zeroed", "unit_glue.c", "for (int i = 0; i < n; i++) pcm[i] = 0;", ""),
    ("silent slot not counted", "unit_glue.c", "    cnt->silent_slots++;\n", ""),
    ("no pipelining discipline: start before the previous finish", "unit_glue.c",
     "        if (pending) fl |= finish_slot(pcm, t - 1, nch, cnt);\n        pending = tau_poly_hw_start((const int *)work, (const int *)w1);",
     "        int st_ = tau_poly_hw_start((const int *)work, (const int *)w1);\n        if (pending) fl |= finish_slot(pcm, t - 1, nch, cnt);\n        pending = st_;"),
    ("last slot of the granule never read", "unit_glue.c", "    if (pending) fl |= finish_slot(pcm, 17, nch, cnt);\n", ""),
    ("self-test comparison disabled", "unit_glue.c", "if (pcm[2 * j] != selftest_pcm[0][j] || pcm[2 * j + 1] != selftest_pcm[1][j]) {", "if (0) {"),
    ("saturation flag not raised", "unit_glue.c", "fl |= MP3V2_F_SATURATED;", ""),
]


def make_mutant(i, desc, fname, old, new):
    d = TD / ("mut%02d" % i)
    if d.exists(): shutil.rmtree(d)
    B.tree(d)
    p = d / "fw2/decode/mp3v2" / fname
    s = p.read_text()
    if fname == "dct32_core.h" and new is None and "X[16]" in old:
        s = s.replace("w[1] = ", "w[@] = ").replace("w[2] = ", "w[1] = ").replace("w[@] = ", "w[2] = ")
    elif fname == "dct32_core.h" and new is None:
        m = re.search(r"0x([0-9A-F]{8})u", s)
        v = int(m.group(1), 16) + (1 << 20)
        s = s[:m.start()] + "0x%08Xu" % v + s[m.end():]
    else:
        assert old in s, (desc, old)
        s = s.replace(old, new, 1)
    if "right half read" in desc:
        t = "o[j] = tmp[2 * j];"; assert t in s; s = s.replace(t, "o[j] = tmp[2 * j + 1];")
    p.write_text(s)
    return d


def main():
    import fixed_model as F
    exe = B.build()
    # ---- generator
    r = subprocess.run([sys.executable, str(ROOT / "tools/mp3v2/gen_dct32.py"), "--check"], capture_output=True, text=True)
    check("gen_dct32.py --check (factorisation = DCT-II, no-wrap proof, header up to date)", r.returncode == 0, r.stdout + r.stderr)
    st = subprocess.run([sys.executable, str(ROOT / "tools/mp3v2/gen_dct32.py"), "--stats"], capture_output=True, text=True).stdout
    print("     generator:", st.strip()[:200])
    # ---- DCT32 stage, default and exact builds, and UBSan
    res, stats = dct_stage(exe)
    for c in res: check(*c)
    ex = B.build(defines=("MP3V2_DCT32_EXACT=1",))
    res_x, _ = dct_stage(ex, quick=True)
    check("dct32 exact build (every product rounded): same gates", all(ok for _, ok, _ in res_x), [n for n, ok, _ in res_x if not ok])
    ub = B.build(sanitize=True, name="backend_unit_ubsan")
    res_u, _ = dct_stage(ub, quick=True)
    check("dct32 under UBSan (trapping): no undefined behaviour at any scale or limit", all(ok for _, ok, _ in res_u), [n for n, ok, _ in res_u if not ok])
    try:
        r = B.run(ub, extreme_records(TD))
        check("back end at the format's limit under UBSan: IMDCT and words saturate (counted %d / %d), flag SATURATED, no undefined behaviour"
              % (r["imdct_sat"], r["sat_word"]), r["sat_word"] > 0 and r["imdct_sat"] > 0 and r["flags"] & F_SATURATED and r["canary"] == 0, r)
    except Exception as e:
        check("back end at the format's limit under UBSan", False, e)
    # ---- self-test table
    txt = subprocess.run([sys.executable, str(ROOT / "tools/mp3_v2/window_abi_check.py"), "--selftest"], capture_output=True, text=True).stdout
    want = [[int(v) for v in re.findall(r"-?\d+", l.split(":", 1)[1])] for l in txt.splitlines() if l.startswith(("ch0:", "ch1:"))]
    src = (ROOT / "fw2/decode/mp3v2/unit_glue.c").read_text()
    body = src.split("selftest_pcm[2][32] = {", 1)[1].split("};", 1)[0]
    have = [int(v) for v in re.findall(r"-?\d+", body)]
    check("self-test table equals window_abi_check.py --selftest (64 values)", len(want) == 2 and have == want[0] + want[1], (len(have),))
    # ---- corpus through the unit
    agg = dict(wide=0.0, more=0, one=0, n=0, worst="")
    for f in sorted((ROOT / "tools/mp3_v2/corpus").glob("*.l3")):
        r = run_stream(exe, f)
        ok, why = stream_ok(r)
        check("corpus %-28s wide %.4f LSB, 16-bit 1 LSB %d / more %d%s" % (f.name, r["domains"]["wide"]["max"], r["domains"]["s16"]["one_lsb"],
                                                                         r["domains"]["s16"]["more"], " (mono via the unit)" if r["nch"] == 1 else ""), ok, why)
        if r["domains"]["wide"]["max"] > agg["wide"]: agg["wide"], agg["worst"] = r["domains"]["wide"]["max"], f.name
        agg["more"] += r["domains"]["s16"]["more"]; agg["one"] += r["domains"]["s16"]["one_lsb"]; agg["n"] += r["domains"]["s16"]["n"]
    print("     corpus: wide max %.4f LSB (%s), 16-bit 1 LSB %d of %d, more 0" % (agg["wide"], agg["worst"], agg["one"], agg["n"]))
    with tempfile.TemporaryDirectory() as td:
        loud = Path(td) / "loud.mp3"; loud.write_bytes(F.catalog()["mpeg1 loud (gain 200), all block types"])
        r = run_stream(exe, loud)
        ok, why = stream_ok(r, wide=False)
        check("loud synthetic stream, default build (output peak %.1f full scale): clips exactly as the reference, 16-bit more 0, words not saturated"
              " (wide %.4f LSB reported, not gated: the D-C11 fast IMDCT)" % (r["peak_ref"], r["domains"]["wide"]["max"]), ok and r["peak_ref"] > 2, why)
        if r["domains"]["wide"]["max"] > WIDE_GATE:
            print("     NOTE (D-C11): default build misses the wide gate on the loud stream: %.4f > %.4f LSB" % (r["domains"]["wide"]["max"], WIDE_GATE))
        r = run_stream(B.build(defines=("MP3V2_IMDCT_EXACT=1",)), loud)
        ok, why = stream_ok(r)
        check("loud synthetic stream, exact-IMDCT build: wide %.4f LSB <= %.4f, 16-bit more 0" % (r["domains"]["wide"]["max"], WIDE_GATE), ok, why)
    # ---- failure rule, self-test, timing
    for c in failure_checks(exe): check(*c)
    # ---- the library sample
    if B.LIB.is_dir():
        files = sorted(B.LIB.rglob("*.mp3"))[::3]
        out = {}
        for k, defs in (("default", ()), ("exact IMDCT", ("MP3V2_IMDCT_EXACT=1",))):
            e2 = exe if not defs else B.build(defines=defs)
            agg = dict(wide=0.0, more=0, one=0, n=0, files=0, worst="", s16_ok=True)
            for f in files:
                try:
                    r = run_stream(e2, f, frames=24)
                except Exception:
                    continue
                if "domains" not in r: continue
                d = r["domains"]; agg["files"] += 1
                if d["wide"]["max"] > agg["wide"]: agg["wide"], agg["worst"] = d["wide"]["max"], f.name
                agg["more"] += d["s16"]["more"]; agg["one"] += d["s16"]["one_lsb"]; agg["n"] += d["s16"]["n"]
                agg["s16_ok"] &= r["s16_equals_unit_of_wide"] and not (r["ignored_push"] or r["ignored_go"] or r["canary"] or r["sat_word"])
            out[k] = agg
            check("library sample, %s build (%d files x 24 frames, %d samples): 16-bit never more than 1 LSB (1 LSB: %d), no protocol slip or saturation"
                  % (k, agg["files"], agg["n"], agg["one"]), agg["files"] > 0 and agg["more"] == 0 and agg["s16_ok"], agg)
        check("library sample, exact-IMDCT build: wide domain %.4f LSB <= the WP-12 gate %.4f (the DCT32 and glue meet their share)" % (out["exact IMDCT"]["wide"], WIDE_GATE),
              out["exact IMDCT"]["wide"] <= WIDE_GATE, out["exact IMDCT"])
        w = out["default"]["wide"]
        print(("     NOTE  " if w <= WIDE_GATE else "     KNOWN (D-C11) ") + "library sample, default build (bias-compensated IMDCT): wide domain %.4f LSB against the gate %.4f (worst: %s)"
              % (w, WIDE_GATE, out["default"]["worst"]))
        check("library sample, default build: wide domain below the recorded ceiling 0.035 LSB (no silent growth; the gate miss is D-C11's, reported)", w <= 0.035, w)
    else:
        print("     library folder absent: library checks skipped")
    # ---- WP-12 chain with the real back end; pre-gain
    worst = 0.0
    for seed in (1, 2, 3):
        c = F.random_chain(granules=3000, seed=seed, real=True)
        worst = max(worst, c["chain_subband"]["max"])
        check("WP-12 random chain, real IMDCT + DCT32, seed %d: requantiser -> subband samples %.3e = 2^%.2f <= 2^-22, no wrap" % (seed, c["chain_subband"]["max"], c["chain_subband"]["log2_max"]),
              c["chain_subband"]["max"] <= CHAIN_GATE and c["wrap_acc64_dct"] == 0 and c["wrap_acc64_imdct"] == 0, c["chain_subband"])
    print("     whole chain with the real IMDCT, stress: worst 2^%.2f (gate 2^-22)" % math.log2(worst))
    if B.LIB.is_dir():
        a = F.library(frames_limit=24, files=None, real=True, verbose=False)
        check("WP-12 chain on the library (59 files x 24 frames), real back end: subband samples %.3e = 2^%.2f <= 2^-22, 0 saturations" % (a["worst_sub"], math.log2(a["worst_sub"])),
              a["worst_sub"] <= CHAIN_GATE and a["sat"] == 0, a)
    f1, f2 = TD / "w_nogain.i32", TD / "w_unity.i32"
    F.random_chain(granules=600, seed=4, real=True, words_out=f1)
    F.random_chain(granules=600, seed=4, real=True, pregain=32768, words_out=f2)
    check("pre-gain unity (folded into the band scale) gives words bit-identical to the path without a pre-gain (M-502)", f1.read_bytes() == f2.read_bytes() and f1.stat().st_size > 0, "")
    for g in (16384, 27585, 1):
        c = F.random_chain(granules=1000, seed=5, real=True, pregain=g)
        check("pre-gain %d / 32768: chain to subband samples 2^%.2f <= 2^-22 against the scaled exact chain, words 2^%.2f" % (g, c["chain_subband"]["log2_max"], c["chain_word"]["log2_max"]),
              c["chain_subband"]["max"] <= CHAIN_GATE, c["chain_subband"])
    # ---- rv32
    elf, sizes = B.rv32_build()
    cel, _ = B.rv32_build(defines=("MERA_RV32_CHECKSUM",))
    for name in ("blocks_m1_44k_stereo.l3", "random_m1_44k_mono.l3"):
        gr, prep = prep_stream(ROOT / "tools/mp3_v2/corpus" / name)
        host = B.run(exe, _rec(prep))
        o = B.rv32_run(cel, prep["rec"])
        check("rv32 pushes the same words as the host build (%s, checksum %s)" % (name, o.get("S")), str(host["push_checksum"]) == o.get("S"), (host["push_checksum"], o.get("S")))
    rows, o = B.rv32_counts(prep_stream(ROOT / "tools/mp3_v2/corpus/blocks_m1_44k_stereo.l3")[0], elf)
    print("     rv32: one DCT32 %s instructions (hot path), %s (scaled path); stereo granule DCT32 + glue %d" % (o["D0"], o["D1"], rows[0][1]))
    hot = sum(sizes.get(n, 0) for n in B.HOT)
    check("hot code (DCT32 core and entry, glue, the driver's start/finish) %d bytes <= 4096 (plan 3.3)" % hot, hot <= 4096, {n: sizes.get(n) for n in B.HOT})
    if B.LIB.is_dir():
        c = B.rv32_library(frames=24)
        s, m = c["stereo"], c["mono"]
        print("     rv32 library: stereo frames %d: DCT32+glue mean %.0f p99 %.0f max %d; whole back end mean %.0f p99 %.0f max %d"
              % (s["frames"], s["glue_mean"], s["glue_p99"], s["glue_max"], s["backend_mean"], s["backend_p99"], s["backend_max"]))
        if m: print("     rv32 library: mono frames %d: DCT32+glue mean %.0f max %d; whole back end mean %.0f p99 %.0f max %d"
                    % (m["frames"], m["glue_mean"], m["glue_max"], m["backend_mean"], m["backend_p99"], m["backend_max"]))
        check("rv32 stereo: whole back end mean %.0f <= 200,000 instructions per frame (DCT32 + glue %.0f)" % (s["backend_mean"], s["glue_mean"]), s["backend_mean"] <= 200000, s)
        if m: check("rv32 mono: whole back end mean %.0f <= 150,000 instructions per frame (DCT32 + glue %.0f)" % (m["backend_mean"], m["glue_mean"]), m["backend_mean"] <= 150000, m)
    # ---- mutants
    print("     mutants (each must fail at least one quick check):")
    killed = 0
    for i, (desc, fname, old, new) in enumerate(MUTANTS):
        d = make_mutant(i, desc, fname, old, new)
        try:
            me = B.build(src_dir=d, name="backend_unit_mut%02d" % i, werror=False)
        except Exception as e:
            me, nf = None, 0                                            # a mutant that does not build is not a kill
            print("       (build error, not counted as killed: %s)" % str(e)[-200:])
        if me: nf = quick_suite(me)
        killed += nf > 0
        check("mutant killed: %s (%d failed checks)" % (desc, nf), nf > 0, "")
    print("     mutants killed: %d / %d" % (killed, len(MUTANTS)))
    check("at least 10 mutants and all killed", len(MUTANTS) >= 10 and killed == len(MUTANTS), killed)
    shutil.rmtree(TD, ignore_errors=True)
    print("FAILED: %d" % fails if fails else "all checks passed")
    return 1 if fails else 0


def _rec(prep):
    p = TD / "rv32_cmp.rec"; p.write_bytes(prep["rec"]); return p


if __name__ == "__main__":
    sys.exit(main())
