#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""MP3 v2 WP-12: the fixed-point pipeline model (tools/mp3v2/fixed_model.c, driver tools/mp3v2/fixed_model.py) and the format decision of
docs/specs/features/mera/MP3_V2_FIXED_POINT_FORMATS.md.

RED first (each narrowed or cheapened format must violate its bound, so the gates can see a bad format):
  * spectrum Q14.18 (frac 18): requantisation error above 2^-20 of full scale;
  * pow43 table Q16: requantisation relative error above 2^-20;
  * spectrum Q8.24 (frac 24): whole-chain error (requantisation .. subband samples) above 2^-22;
  * subband samples Q4.28 instead of Q5.27 (no guard bit) with the finer Q31/Q30 coefficients: the 64-bit DCT32 accumulator wraps on the random stress
    spectra; Q31 IMDCT / Q30 DCT32 coefficients wrap both accumulators on louder stress spectra (the decided Q28/Q26 saturate there, counted, never wrap);
  * truncating mulh products with 32-bit accumulation (direct form): PCM wide-domain error above the 2^-21 full-scale budget (systematic bias).
GREEN (the decided formats):
  * the model's pow43 / expfrac / alias / window constants equal fw2/decode/mp3v2/tables.h;
  * requantisation, exhaustive over every reachable (|q|, E4) (E4 from every legal global_gain, subblock_gain, scalefac_scale, scalefac, preflag/pretab
    and the MS fold) and eight pre-gains: error <= 2^-20 of full scale and relative error <= 2^-20 before the final rounding, saturation exactly where the
    value exceeds the format, unity pre-gain bit-identical to no pre-gain; MS and intensity arithmetic <= 2^-22;
  * the whole chain from (q, E4, MS) on random stress spectra: subband samples within 2^-22 of the float64 chain, no saturation, no accumulator wrap;
  * the synthetic stream catalog (tools/mp3_v2/synth_stream.py through the float oracle): the C double reference equals tools/mp3v2/ref_backend.py, chain
    <= 2^-22, PCM wide domain <= 2^-21 of full scale (0.0156 LSB, the budget incl. the unit's own 0.0048 LSB word rounding), 16-bit output never more than 1 LSB from the rounded reference, no saturation;
  * two of the owner's library files (300 frames each), when present (skipped with a note otherwise): the same gates.
Exit 1 on any failure."""
import sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"): sys.path.insert(0, str(ROOT / d))
import fixed_model as M

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)))
    if not ok: fails += 1

REQ = 2.0 ** -20                   # requantisation bound (full scale = 1.0 in the standard's scale)
CHAIN = 2.0 ** -22                 # whole-chain bound
WIDE_LSB = 2.0 ** -21 * 32768      # PCM wide-domain budget (0.0156 LSB): the unit's own word rounding is 0.0048 of it (WP-06); see the formats document


def req_ok(d):
    return d["max_abs_err_fs"] <= REQ and d["max_rel_pre_table"] <= REQ and d["max_rel_pre_escape"] <= REQ and d["saturation_wrong"] == 0


def sat(d):
    return M.total_saturation(d)


def stream_gates(name, d):
    check("%s: chain error %.2e <= 2^-22 (subband samples)" % (name, d["chain_subband"]["max"]), d["chain_subband"]["max"] <= CHAIN, d["chain_subband"])
    check("%s: no saturation, no accumulator wrap" % name, sat(d) == 0, {k: d[k] for k in M.SAT_KEYS if d[k]})
    if "domains" in d:
        check("%s: C double reference equals ref_backend (%.1e)" % (name, d["xcheck_vs_ref_backend"]), d["xcheck_vs_ref_backend"] <= 1e-12)
        w = d["domains"]["wide"]["max"]
        check("%s: PCM wide domain %.4f LSB <= %.4f" % (name, w, WIDE_LSB), w <= WIDE_LSB)
        check("%s: 16-bit output within 1 LSB of the rounded reference" % name, d["domains"]["s16"]["more"] == 0, d["domains"]["s16"])


def main():
    M.build()
    # ---------------- red cases
    r = M.requant(frac=18)
    check("RED spectrum frac 18: requantisation error %.2e above 2^-20" % r["max_abs_err_lib_range"], not req_ok(r) and r["max_abs_err_lib_range"] > REQ)
    r = M.requant(tq=16)
    check("RED pow43 table Q16: relative error %.2e above 2^-20" % r["max_rel_pre_table"], not req_ok(r))
    r = M.random_chain(granules=600, frac=24)
    check("RED spectrum frac 24: chain error %.2e above 2^-22" % r["chain_subband"]["max"], r["chain_subband"]["max"] > CHAIN)
    r = M.random_chain(granules=1500, seed=2, subfrac=28, imdct_q=31, dct_q=30)
    check("RED subband samples Q4.28 with Q31/Q30 coefficients: the stress spectra wrap the 64-bit DCT32 accumulator (%d events)" % r["wrap_acc64_dct"], r["wrap_acc64_dct"] > 0)
    r = M.random_chain(granules=600, peak=4.0, imdct_q=31, dct_q=30)
    check("RED Q31 IMDCT / Q30 DCT32 coefficients: louder stress spectra (peak 4) wrap the 64-bit accumulators (%d, %d)" % (r["wrap_acc64_imdct"], r["wrap_acc64_dct"]),
          r["wrap_acc64_imdct"] > 0 and r["wrap_acc64_dct"] > 0)
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "s.mp3"; p.write_bytes(M.catalog()["mpeg1 stereo 44.1 kHz, all block types"])
        r = M.stream_chain(p, mode="mulh", imdct_q=31)
        check("RED truncating mulh products (Q31 coefficients): PCM wide error %.4f LSB above %.4f" % (r["domains"]["wide"]["max"], WIDE_LSB), r["domains"]["wide"]["max"] > WIDE_LSB)

    # ---------------- requantisation (exhaustive)
    r = M.requant()
    check("model constants equal fw2/decode/mp3v2/tables.h (pow43 Q22, expfrac, alias, windows)", r["table_mismatch"] == 0, r["table_mismatch"])
    check("E4 range of every legal combination is [-404, 45] (%d combinations) and every E4 in it is tested" % r["combinations"], (r["e4_min"], r["e4_max"]) == (-404, 45),
          (r["e4_min"], r["e4_max"]))
    check("%d evaluations = 8 gains x 450 E4 x 8,206 |q|" % r["evaluations"], r["evaluations"] == 8 * 450 * 8206)
    check("requantisation error %.3e (2^%.2f) <= 2^-20 of full scale, every non-saturating value" % (r["max_abs_err_fs"], r["log2_max_abs"]), r["max_abs_err_fs"] <= REQ)
    check("relative error before rounding: table %.2e, escape (cubic) %.2e <= 2^-20" % (r["max_rel_pre_table"], r["max_rel_pre_escape"]),
          r["max_rel_pre_table"] <= REQ and r["max_rel_pre_escape"] <= REQ)
    check("saturation exactly where the value exceeds +-8 full scale (%d saturated, %d wrong)" % (r["saturated"], r["saturation_wrong"]), r["saturation_wrong"] == 0)
    check("unity pre-gain is bit-identical to the path without a pre-gain", r["unity_gain_diff"] == 0, r["unity_gain_diff"])
    check("MS (folded 1/sqrt2) %.1e, intensity %.1e, MS+intensity %.1e <= 2^-22" % (r["ms_max_err"], r["is_max_err"], r["is_ms_max_err"]),
          max(r["ms_max_err"], r["is_max_err"], r["is_ms_max_err"]) <= CHAIN)
    q2 = M.requant(interp=2)
    check("the quadratic escape alternative also meets 2^-20 (%.2e) but with less margin than cubic" % q2["max_abs_err_fs"],
          q2["max_abs_err_fs"] <= REQ and q2["max_abs_err_fs"] > r["max_abs_err_fs"])

    # ---------------- whole chain on random stress spectra
    for seed in (1, 2):
        r = M.random_chain(granules=1500, seed=seed)
        check("random chain seed %d: requant..subband error %.2e (2^%.2f) <= 2^-22" % (seed, r["chain_subband"]["max"], r["chain_subband"]["log2_max"]),
              r["chain_subband"]["max"] <= CHAIN)
        check("random chain seed %d: no saturation or wrap (max subband %.2f)" % (seed, r["max_abs_subband"]), sat(r) == 0)
        check("random chain seed %d: all block types and mixed present" % seed, min(r["types"]) > 0 and r["mixed"] > 0, r["types"])

    r = M.random_chain(granules=600, peak=4.0)
    check("decided coefficients (IMDCT Q28, DCT32 Q26): peak-4 stress spectra saturate (%d events, counted) but never wrap" % sat(r),
          r["wrap_acc64_imdct"] == 0 and r["wrap_acc64_dct"] == 0 and r["sat_imdct"] + r["sat_overlap"] > 0)

    # ---------------- synthetic streams through the oracle
    for name, d in M.streams().items():
        stream_gates(name, d)

    # ---------------- the owner's library (skip when absent)
    files = sorted(Path(M.LIB).rglob("*.mp3")) if Path(M.LIB).is_dir() else []
    if not files:
        print("note: library folder absent (%s): library cases skipped" % M.LIB)
    for f in files[1:3]:
        d = M.stream_chain(f, frames_limit=300)
        stream_gates("library file %d" % (files.index(f) + 1), d)

    print("FAILURES: %d" % fails if fails else "all fixed-model checks passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
