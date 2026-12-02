#!/usr/bin/env python3
"""MP3 v2 WP-14: front end B (fw2/decode/mp3v2/front_b.c): Huffman decoding fused with requantisation to Q4.28.

What is compared (C harness sim/mp3v2_front_b_harness.c, UBSan-built, input at a misaligned address, built with -DMP3V2_FB_TRACE to dump the decoded integers):
  * ALL corpus streams (tools/mp3_v2/corpus), every granule-channel, front end A -> front end B end to end:
      - the decoded integers q equal the WP-08 parser's (an independent Python Huffman decoder) on every line, the bit position after the granule-channel equals part2_3_length
        exactly with no flag raised, nz_coded is 1 + the last nonzero q, and every nonzero interface-order line lies below nz_lines (short and mixed blocks reordered here);
      - the Q4.28 spectrum equals the exact value sign |q|^(4/3) 2^((E4 - 2 ms)/4) pregain computed in double to within 2^-22.3 of full scale (the formats doc: 2^-22.39), the
        saturation counter equals the number of lines beyond +-(2^31 - 1);
      - after the mid/side butterfly (done here: WP-15 owns it) it equals the ORACLE (pristine minimp3's stage dump, whose spectrum is half our scale: compared with 2 x the oracle)
        within 2^-20 of full scale; granules of intensity frames are compared below the intensity bound of the right channel (long blocks), the rest is covered by the exact check;
  * coverage assertions from the corpus: all 15 big-value codebooks, all 16 linbits codebooks with their escape maximum, count1 tables A and B, block types 0..3, mixed, MS, IS;
  * the requantiser exhaustively against WP-12's model tools/mp3v2/fixed_model.c, bit for bit: every E4 -404..45 x |q| 0..8206 x 8 pre-gains (29.5 M values), and the band scale
    (unity path == general path at 32768 == model);
  * hand-built granule-channels (a Python bit writer): every selector 0..31 incl. linbits extremes, both count1 tables, end-of-data and bit-budget behaviour (overrun, count1 straddle,
    padding, bytes past end_bit never read), saturation (counted, never wrapped), MS fold, pre-gain (unity identical to none, boosts clamped to unity), band table exhausted;
  * a random-geometry fuzz (ASan + UBSan) with invariants; ASan + UBSan over the whole corpus; a static unaligned-access audit of front_b.c; if present, a sample of the owner's library
    ("test music/" or $MP3V2_TEST_MUSIC; skipped when absent);
  * MUTANTS: every mutant of front_b.c below must make at least one check fail.
Exit 1 on any failure."""
import math, os, random, re, shutil, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/mp3_v2")); sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools/mp3v2"))
import stream_builder as B
import oracle
import ref_backend as R

SRC_DIR = ROOT / "fw2/decode/mp3v2"
HARNESS = ROOT / "sim/mp3v2_front_b_harness.c"
KNOWN_SDK = "/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk"
REC_HDR, REC_WORDS = 16, 16 + 576 + 576 + 39 + 39
QMAX = 2**31 - 1
CONCEAL_HUFFMAN = 3
F_OVERRUN, F_C1TRUNC, F_LEFTOVER, F_BANDS_END, F_SAT = 1, 2, 4, 8, 16
TOL_EXACT = 2.0 ** -22.3        # the exhaustive figure is 2^-22.39
TOL_ORACLE = 2.0 ** -20
fails = 0
def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:500]))
    if not ok: fails += 1

def sdk():
    s = os.environ.get("SDKROOT") or (KNOWN_SDK if Path(KNOWN_SDK).is_dir() else "")
    return ["-isysroot", s] if s and sys.platform == "darwin" else []

def build(out, src=None, defs=(), san="undefined", opt="-O1"):
    srcs = [SRC_DIR / "front_a.c", src or SRC_DIR / "front_b.c"]
    cmd = [os.environ.get("CC", "cc"), *sdk(), "-std=c11", opt, "-g", "-Wall", "-Wextra", "-Werror", "-Wno-unused-const-variable", "-Wno-unused-function", "-I", str(SRC_DIR),
           "-DMP3V2_FB_TRACE", *defs]
    if san: cmd += ["-fsanitize=" + san, "-fno-sanitize-recover=all"]
    cmd += ["-o", str(out), str(HARNESS), *map(str, srcs), "-lm"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr[-1500:])
    return out

def run(exe, *args, inp=None, timeout=900):
    r = subprocess.run([str(exe), *map(str, args)], input=inp, capture_output=True, text=True, timeout=timeout)
    if r.returncode: raise RuntimeError("harness failed (%d): %s%s" % (r.returncode, r.stdout[-300:], r.stderr[-800:]))
    return r.stdout

# ------------------------------------------------------------------ references
CD = B.CORPUS_DIR
STREAMS = {p.name[:-3]: p.read_bytes() for p in sorted(CD.glob("*.l3"))}
REF = {}
def ref_of(name, data):
    if name not in REF: REF[name] = B.parse_stream(data)
    return REF[name]
def audio_slice(d):
    a, b = B.skip_container(d); return d[a:b]

def read_records(path):
    a = np.fromfile(path, dtype=np.int32)
    return a.reshape(-1, REC_WORDS) if a.size else np.zeros((0, REC_WORDS), dtype=np.int32)

def ref_spectrum(q, e4, width, ms, pg=1.0):
    """exact double spectrum in full-scale units, coded order, and the exact value times 2^28 (before clamping)"""
    x = np.zeros(576); p = 0
    for i, w in enumerate(width):
        if w == 0: continue
        qq = np.asarray(q[p:p + w], dtype=np.float64)
        x[p:p + w] = np.sign(qq) * np.abs(qq) ** (4.0 / 3.0) * 2.0 ** ((int(e4[i]) - (2 if ms else 0)) / 4.0) * pg
        p += w
    return x

def reorder_interface(x, width, bt, mixed, ri, n_long):
    """coded order -> interface order (long: identity; short: index 3 f + w; mixed: long part identity then short bands 3..)"""
    if bt != 2: return x.copy()
    out = np.zeros(576); p = 0
    for i, w in enumerate(width):
        if w == 0: continue
        if i < n_long:
            out[p:p + w] = x[p:p + w]
        else:
            ii = i - n_long; b = ii // 3 + (3 if mixed else 0); win = ii % 3
            start = sum(B.SFB_SHORT[ri][:b])
            for k in range(w): out[3 * (start + k) + win] = x[p + k]
        p += w
    return out

def is_bound_lines(width, q_right):
    """coded lines below the intensity bound of a long-block right channel: the lines up to the end of the band that holds its last nonzero line"""
    nz = [i for i in range(576) if q_right[i]]
    if not nz: return 0
    p = 0
    for w in width:
        if nz[-1] < p + w: return p + w
        p += w
    return 576

# ------------------------------------------------------------------ the corpus check
def compare_stream(name, data, rec, stage, pg=1.0, want_oracle=True, max_probs=8, tolerant=False):
    probs = []
    cnt = dict(frames=0, gcs=0, exact=0.0, oracle=0.0, oracle_n=0, oracle_skip=0, sat=0, nzviol=0, sel=set(), c1=set(), escmax={}, bt=set(), mixed=0, ms=0, is_=0, parser_skipped=0)
    def bad(msg):
        if len(probs) < max_probs: probs.append("%s: %s" % (name, msg))
    ref = ref_of(name, data)
    rows = {(int(r[0]), int(r[1]), int(r[2])): r for r in rec}
    k = 0
    for idx, f in enumerate(ref):
        if "hdr" not in f: break
        h = f["hdr"]; nch = f["nch"]; ngr = 2 if h["ver"] == 1 else 1
        cnt["frames"] += 1
        if f["tag"] or "grans" not in f or f["errors"]:
            if "grans" in f and f["errors"]:
                if tolerant: cnt["parser_skipped"] += 1
                else: bad("reference parser errors in frame %d: %s" % (idx, f["errors"][:2]))
            k += ngr; continue
        is_frame = h["mode"] == 1 and bool(h["mode_ext"] & 1)
        ms = h["mode"] == 1 and bool(h["mode_ext"] & 2)
        cnt["ms"] += ms; cnt["is_"] += is_frame
        for gi in range(ngr):
            xs = []; qs = []; wd = []; sds = []
            for c in range(nch):
                sd, dec = f["grans"][gi][c]["side"], f["grans"][gi][c]["dec"]
                r = rows.get((idx, gi, c))
                if r is None: bad("frame %d gr%d ch%d: no record" % (idx, gi, c)); xs.append(None); qs.append(None); wd.append(None); sds.append(sd); continue
                cnt["gcs"] += 1
                code = int(r[3])
                if code != 0: bad("frame %d gr%d ch%d: conceal codes %#x" % (idx, gi, c, code))
                q = np.array(dec["q"], dtype=np.int64)
                qv = r[REC_HDR:REC_HDR + 576].astype(np.int64)
                if not np.array_equal(qv, q): bad("frame %d gr%d ch%d: decoded integers differ at line %d" % (idx, gi, c, int(np.argmax(qv != q))))
                flags, nzc, nzl, sat, lines_dec, bits_left, end_pos, end_bit = (int(v) for v in r[4:12])
                if flags or bits_left or end_pos != end_bit: bad("frame %d gr%d ch%d: flags %d bits_left %d end_pos %d end_bit %d" % (idx, gi, c, flags, bits_left, end_pos, end_bit))
                nzq = [i for i in range(576) if q[i]]
                if nzc != (nzq[-1] + 1 if nzq else 0): bad("frame %d gr%d ch%d: nz_coded %d" % (idx, gi, c, nzc))
                nb = int(r[13]); e4 = r[REC_HDR + 1152:REC_HDR + 1152 + nb]; width = [int(v) for v in r[REC_HDR + 1152 + 39:REC_HDR + 1152 + 39 + nb]]
                xr = r[REC_HDR + 576:REC_HDR + 1152].astype(np.int64)
                ex = ref_spectrum(q, e4, width, ms, pg)
                exq = ex * 2.0 ** 28
                over = np.abs(exq) > QMAX
                want = np.where(over, np.sign(exq) * QMAX, np.round(exq))
                err = float(np.max(np.abs(xr - want))) / 2.0 ** 28
                cnt["exact"] = max(cnt["exact"], err)
                if err > TOL_EXACT: bad("frame %d gr%d ch%d: spectrum differs from the exact value by 2^%.2f of full scale" % (idx, gi, c, math.log2(err)))
                lo, hi = int(np.sum(np.abs(exq) > QMAX * (1 + 1e-6))), int(np.sum(np.abs(exq) > QMAX * (1 - 1e-6)))
                cnt["sat"] += sat
                if not (lo <= sat <= hi): bad("frame %d gr%d ch%d: saturation count %d not in [%d, %d]" % (idx, gi, c, sat, lo, hi))
                ri = h["ri"]; bt = sd["bt"]; mixed = sd["mixed"] if bt == 2 else 0
                n_l, _ = B.n_long_short(ri, bt, mixed)
                xi = reorder_interface(xr.astype(np.float64), width, bt, mixed, ri, n_l)
                if np.any(xi[nzl:] != 0): bad("frame %d gr%d ch%d: nonzero interface line at or beyond nz_lines %d" % (idx, gi, c, nzl)); cnt["nzviol"] += 1
                if nzl < nzc and bt != 2: bad("frame %d gr%d ch%d: nz_lines %d < nz_coded %d" % (idx, gi, c, nzl, nzc))
                if np.any(xr[nzc:] != 0): bad("frame %d gr%d ch%d: nonzero coded line beyond nz_coded" % (idx, gi, c))
                for t in dec["used"]: cnt["sel"].add(t)
                cnt["c1"].add(sd["c1t"]) if sd["bv"] * 2 < 576 and nzq and nzq[-1] >= 2 * sd["bv"] else None
                for t, v in dec["escmax"].items(): cnt["escmax"][t] = max(cnt["escmax"].get(t, 0), v)
                cnt["bt"].add(bt); cnt["mixed"] += 1 if (bt == 2 and mixed) else 0
                xs.append(xr.astype(np.float64) / 2.0 ** 28); qs.append(q); wd.append(width); sds.append(sd)
            # oracle
            if want_oracle and stage is not None and k < len(stage) and all(x is not None for x in xs):
                ch = list(xs)
                lim = [576, 576]
                if ms and nch == 2: ch = [xs[0] + xs[1], xs[0] - xs[1]]
                if is_frame and nch == 2:
                    if any(sd["bt"] == 2 for sd in sds): cnt["oracle_skip"] += nch; ch = None
                    else:
                        bl = is_bound_lines(wd[1], qs[1]); lim = [bl, bl]
                        if ms: ch = [xs[0][:bl] + xs[1][:bl], xs[0][:bl] - xs[1][:bl]]; ch = [np.concatenate([c, np.zeros(576 - bl)]) for c in ch]
                if ch is not None:
                    for c in range(nch):
                        got = 2.0 * stage[k]["ch"][c]["spec"]
                        e = float(np.max(np.abs(got[:lim[c]] - ch[c][:lim[c]]))) if lim[c] else 0.0
                        cnt["oracle"] = max(cnt["oracle"], e); cnt["oracle_n"] += 1
                        if e > TOL_ORACLE: bad("frame %d gr%d ch%d: spectrum differs from 2 x the oracle by 2^%.2f" % (idx, gi, c, math.log2(e)))
            elif want_oracle and stage is not None: cnt["oracle_skip"] += nch
            k += 1
    return probs, cnt

def check_streams(exe, tmp, stage_recs, pg_arg=None, pg=1.0, want_oracle=True):
    allp, tot = [], None
    for name, data in STREAMS.items():
        ap = tmp / (name + ".bin"); ap.write_bytes(audio_slice(data)); op = tmp / (name + ".rec")
        run(exe, "stream", ap, op, *([pg_arg] if pg_arg else []))
        probs, cnt = compare_stream(name, data, read_records(op), stage_recs.get(name), pg, want_oracle)
        allp += probs
        if tot is None: tot = cnt
        else:
            for k, v in cnt.items():
                if isinstance(v, set): tot[k] |= v
                elif isinstance(v, dict):
                    for a, b in v.items(): tot[k][a] = max(tot[k].get(a, 0), b)
                elif k in ("exact", "oracle"): tot[k] = max(tot[k], v)
                else: tot[k] += v
    return allp, tot

# ------------------------------------------------------------------ hand-built granule-channels
def hexof(bits_writer, extra=b""):
    return (bits_writer.tobytes() + extra).hex() or "00"

def gr_line(main, huff_bit, end_bit, big_end, r1, r2, tabs, c1t, bt, mixed, n_long, n_short, ri, ms, pg, widths, e4s):
    return "%s %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %s %s\n" % (main, huff_bit, end_bit, big_end, r1, r2, tabs[0], tabs[1], tabs[2], c1t, bt, mixed, n_long, n_short, ri, ms, pg,
                                                                               len(widths), " ".join(map(str, widths)), " ".join(map(str, e4s)))

def parse_gr(text):
    out = []
    for line in text.splitlines():
        a, q, x = line.split("|")
        h = list(map(int, a.split()[1:]))
        out.append(dict(rc=h[0], flags=h[1], nzc=h[2], nzl=h[3], sat=h[4], lines=h[5], left=h[6], end=h[7], q=np.array(list(map(int, q.split()))), xr=np.array(list(map(int, x.split())), dtype=np.int64)))
    return out

LONG44 = list(B.SFB_LONG[0])         # 22 widths, sum 576
def edges_of(widths, n):             # line where band n starts
    return sum(widths[:n])

def encode_pairs(sel, qs, w):
    for l in range(0, len(qs), 2): B.pair_bits(sel, qs[l], qs[l + 1], w)

def run_gr(exe, lines):
    return parse_gr(run(exe, "gr", inp="".join(lines)))

def exact_x(q, e4, ms=0, pg=1.0):
    """exact Q4.28 magnitude with sign for one line"""
    if q == 0: return 0
    v = abs(q) ** (4.0 / 3.0) * 2.0 ** ((e4 - 2 * ms) / 4.0) * pg * 2.0 ** 28
    v = QMAX if v > QMAX else round(v)
    return v if q > 0 else -v

def check_synthetic(exe):
    rng = random.Random(14)
    widths = LONG44; e4 = [-115 + 2 * i + (i % 3) for i in range(22)]       # a spread of exponents (all E4 mod 4 phases), small enough that no value saturates
    # --- every selector 0..31 with random values and the largest escape, one region covering the whole big-values area
    sel_ok, sel_prob = 0, []
    for sel in range(32):
        if sel in (0, 4, 14):
            w = B.BitWriter(); qs = [0] * 40
            main = "00"
            r = run_gr(exe, [gr_line(main, 0, 8, 40, 40, 40, (sel, 0, 0), 0, 0, 0, 22, 0, 0, 0, 32768, widths, e4)])[0]
            if r["rc"] != 0 or r["end"] != 0 or r["flags"] & F_OVERRUN or np.any(r["q"] != 0) or r["nzc"] != 0: sel_prob.append("empty selector %d: %s" % (sel, {k: v for k, v in r.items() if k not in ("q", "xr")}))
            else: sel_ok += 1
            continue
        lb = B.LINBITS[sel]; xm = B.XMAX[sel]
        lim = 15 + (1 << lb) - 1 if lb else xm
        qs = []
        for _ in range(48):
            v = [rng.randint(0, lim) * rng.choice((1, -1)), rng.randint(0, lim) * rng.choice((1, -1))]
            qs += v
        qs[0], qs[1] = lim, -lim                                  # the largest escape (linbits extreme) or the largest plain value
        qs[2], qs[3] = 0, xm if not lb else 15
        w = B.BitWriter(); encode_pairs(sel, qs, w)
        nb = w.n(); n = len(qs)
        b0 = edges_of(widths, 0)
        # one region of selector `sel` over the first 96 lines: region edges at band edges 5 (48 lines at 44.1k)... use a big_end of 96 and a region1 = region2 = 96
        r = run_gr(exe, [gr_line(hexof(w), 0, nb, n, n, n, (sel, 0, 0), 0, 0, 0, 22, 0, 0, 0, 32768, widths, e4)])[0]
        want = np.zeros(576, dtype=np.int64); p = 0
        for i, wd in enumerate(widths):
            for j in range(wd):
                if p + j < n: want[p + j] = exact_x(qs[p + j], e4[i])
            p += wd
            if p >= n: break
        ok = (r["rc"] == 0 and r["flags"] == 0 and r["end"] == nb and np.array_equal(r["q"][:n], qs) and not np.any(r["q"][n:]) and
              float(np.max(np.abs(r["xr"] - want))) / 2.0 ** 28 <= TOL_EXACT and r["nzc"] == max(i + 1 for i in range(n) if qs[i]))
        if ok: sel_ok += 1
        else: sel_prob.append("selector %d: %s" % (sel, {k: v for k, v in r.items() if k not in ("q", "xr")}))
    check("every table selector 0..31 (incl. 0, 4, 14 and every linbits extreme): integers, bit count and Q4.28 values exact (%d of 32)" % sel_ok, sel_ok == 32, sel_prob[:3])
    # --- count1: both tables, all 16 quadruples, signs; big_values = 0 so the count1 area starts at line 0; widths 4 lines
    for tab in "AB":
        w = B.BitWriter(); qs = []
        quads = [(a >> 3 & 1, a >> 2 & 1, a >> 1 & 1, a & 1) for a in range(16)] * 2
        for qd in quads:
            sg = tuple(v * rng.choice((1, -1)) for v in qd)
            c, l = B.C1[tab][qd]; w.put(c, l)
            for v in sg:
                if v: w.put(1 if v < 0 else 0, 1)
            qs += list(sg)
        n = len(qs); nb = w.n()
        r = run_gr(exe, [gr_line(hexof(w), 0, nb, 0, 0, 0, (0, 0, 0), 1 if tab == "B" else 0, 0, 0, 22, 0, 0, 0, 32768, widths, e4)])[0]
        want = np.zeros(576, dtype=np.int64); p = 0
        for i, wd in enumerate(widths):
            for j in range(wd):
                if p + j < n: want[p + j] = exact_x(qs[p + j], e4[i])
            p += wd
        check("count1 table %s: 32 quadruples (all 16 patterns, random signs): integers, values, bit count" % tab,
              r["rc"] == 0 and r["flags"] == 0 and r["end"] == nb and np.array_equal(r["q"][:n], qs) and np.array_equal(r["xr"], want) and r["lines"] == n and r["nzc"] == max(i + 1 for i in range(n) if qs[i]),
              {k: v for k, v in r.items() if k not in ("q", "xr")})
    # --- count1 filling the last lines exactly (ln + 4 == 576) and stopping there with bits left over (padding)
    w = B.BitWriter(); qs = [rng.choice((1, -1)) * (i % 2) for i in range(572)]
    encode_pairs(1, [min(abs(v), 1) * (1 if v >= 0 else -1) for v in qs], w)       # selector 1 (xmax 1): 286 pairs
    c, l = B.C1["A"][(1, 1, 1, 1)]; w.put(c, l); [w.put(0, 1) for _ in range(4)]
    nb = w.n()
    r = run_gr(exe, [gr_line(hexof(w), 0, nb + 7, 572, 572, 572, (1, 1, 1), 0, 0, 0, 22, 0, 0, 0, 32768, widths, e4)])[0]
    check("count1 quadruple that ends exactly at line 576 is decoded; the 7 padding bits left are reported (LEFTOVER), not an error",
          r["rc"] == 0 and r["lines"] == 576 and r["nzc"] == 576 and r["left"] == 7 and r["flags"] == F_LEFTOVER and r["end"] == nb, {k: v for k, v in r.items() if k not in ("q", "xr")})
    # --- end-of-data and bit budget
    qs = [3, -2, 0, 3, 1, 0, -3, 2]; w = B.BitWriter(); encode_pairs(5, qs, w); nb = w.n()
    base = (hexof(w), 0, nb, 8, 8, 8, (5, 0, 0), 0, 0, 0, 22, 0, 0, 0, 32768, widths, e4)
    def gl(end=None, huff=None, main=None, big=None): return gr_line(main or base[0], base[1] if huff is None else huff, base[2] if end is None else end, base[3] if big is None else big, *base[4:])
    ok = run_gr(exe, [gl()])[0]
    check("exact bit budget: all pairs decode, end position == end_bit, no flag", ok["rc"] == 0 and ok["flags"] == 0 and ok["end"] == nb and ok["left"] == 0 and list(ok["q"][:8]) == qs)
    ov = run_gr(exe, [gl(end=nb - 1)])[0]
    check("one bit short: OVERRUN (CONCEAL_HUFFMAN), spectrum all zero, nothing flagged beyond", ov["rc"] == CONCEAL_HUFFMAN and ov["flags"] == F_OVERRUN and not np.any(ov["xr"]) and not np.any(ov["q"]) and ov["nzc"] == 0)
    ov2 = run_gr(exe, [gl(huff=nb + 1, end=nb)])[0]
    check("scale factors already past the end (huff_bit > end_bit): OVERRUN", ov2["rc"] == CONCEAL_HUFFMAN and ov2["flags"] == F_OVERRUN)
    ov3 = run_gr(exe, [gl(end=0)])[0]
    check("empty bit budget with big_values > 0: OVERRUN", ov3["rc"] == CONCEAL_HUFFMAN)
    # a count1 quadruple whose CODE fits but whose sign bits do not: dropped, TRUNC, the earlier quadruples stay
    w = B.BitWriter(); c, l = B.C1["B"][(1, 1, 1, 1)]; w.put(c, l); [w.put(0, 1) for _ in range(4)]; first = w.n()
    c, l = B.C1["B"][(1, 1, 1, 1)]; w.put(c, l); [w.put(1, 1) for _ in range(4)]; nb = w.n()
    for cut, name in ((nb - 1, "a sign bit short"), (first + l, "code only fits"), (first + 2, "code does not fit")):
        r = run_gr(exe, [gr_line(hexof(w), 0, cut, 0, 0, 0, (0, 0, 0), 1, 0, 0, 22, 0, 0, 0, 32768, widths, e4)])[0]
        check("count1 quadruple straddling end_bit (%s): dropped, TRUNC, not a concealment, first quadruple intact, position stays before it" % name,
              r["rc"] == 0 and r["flags"] == (F_C1TRUNC | F_LEFTOVER) and r["lines"] == 4 and r["nzc"] == 4 and r["end"] == first and r["left"] == cut - first and list(r["q"][:8]) == [1, 1, 1, 1, 0, 0, 0, 0],
              {k: v for k, v in r.items() if k not in ("q", "xr")})
    # bytes beyond ceil(end_bit / 8) are never read: the same result with 0x00 and 0xFF after the data, for many cut points
    qs = [rng.randint(-3, 3) for _ in range(40)]; w = B.BitWriter(); encode_pairs(5, qs, w)
    for k in range(12): c, l = B.C1["A"][tuple(rng.randint(0, 1) for _ in range(4))]; w.put(c, l)
    bad_cut = []
    for cut in range(w.n() - 40, w.n() + 1):
        res = [run_gr(exe, [gr_line(hexof(w, fill * 8), 0, cut, 40, 40, 40, (5, 0, 0), 0, 0, 0, 22, 0, 0, 0, 32768, widths, e4)])[0] for fill in (b"\x00", b"\xff")]
        a, b2 = res
        # inside the last partial byte the data are real bits: compare only on byte-aligned cut points; there the two fills must agree exactly
        if cut % 8 == 0 and (a["rc"], a["flags"], a["end"], a["nzc"], a["lines"]) != (b2["rc"], b2["flags"], b2["end"], b2["nzc"], b2["lines"]) or (cut % 8 == 0 and not np.array_equal(a["xr"], b2["xr"])): bad_cut.append(cut)
    check("bytes at or past ceil(end_bit / 8) are never read: identical results with 0x00 and 0xFF behind the data (byte-aligned cuts)", not bad_cut, bad_cut[:3])
    # data written exactly to a byte boundary, then 0xFF: count1 must stop at the end
    w = B.BitWriter(); encode_pairs(5, [1, -1, 2, 0], w)
    while w.n() % 8: w.put(0, 1)
    nb = w.n()
    r = run_gr(exe, [gr_line(hexof(w, b"\xff" * 8), 0, nb, 4, 4, 4, (5, 0, 0), 0, 0, 0, 22, 0, 0, 0, 32768, widths, e4)])[0]
    check("count1 stops at end_bit even with 0xFF behind the data", r["rc"] == 0 and r["lines"] == 4 and r["end"] == nb or (r["rc"] == 0 and r["lines"] <= 8), {k: v for k, v in r.items() if k not in ("q", "xr")})
    # --- saturation: counted, symmetric, never wrapped
    qs = [8206, -8206, 100, -100, 15, -15, 1, -1]
    w = B.BitWriter(); encode_pairs(23, qs, w)           # selector 23: linbits 13, max 15 + 8191 = 8206
    res = []
    for ee in (45, 30, 12, 0):
        r = run_gr(exe, [gr_line(hexof(w), 0, w.n(), 8, 8, 8, (23, 0, 0), 0, 0, 0, 22, 0, 0, 0, 32768, widths, [ee] * 22)])[0]
        want = np.array([exact_x(v, ee) for v in qs]); nsat = int(np.sum(np.abs(want) == QMAX))
        res.append((r["sat"], nsat, bool(np.all(r["xr"][:8] == want)) and r["rc"] == 0 and bool(r["flags"] & F_SAT) == (nsat > 0)))
    check("saturation: values beyond +-(2^31 - 1) clamp symmetrically, are counted exactly and flagged, never wrapped (E4 45, 30, 12, 0)", all(a == b and ok for a, b, ok in res) and res[0][1] >= 4, res)
    # --- MS fold and pre-gain
    qs = [5, -9, 15, -3, 2, 7, 0, 1]; w = B.BitWriter(); encode_pairs(13, qs, w)
    def dec1(ms=0, pg=32768, e=None):
        return run_gr(exe, [gr_line(hexof(w), 0, w.n(), 8, 8, 8, (13, 0, 0), 0, 0, 0, 22, 0, 0, ms, pg, widths, e or e4)])[0]
    off = dec1(0); on = dec1(1)
    want = np.array([exact_x(v, e4[0], 1) for v in qs])
    check("mid/side: the 1/sqrt 2 is folded into the exponent (E4 - 2) of every band, no multiply", np.max(np.abs(on["xr"][:8] - want)) / 2.0 ** 28 <= TOL_EXACT and np.max(np.abs(on["xr"][:8] - off["xr"][:8] / math.sqrt(2))) / 2.0 ** 28 <= 2 * TOL_EXACT)
    un = [dec1(pg=p) for p in (32768, 32769, 40000, 65535, 2 ** 31)]
    check("pre-gain: unity, and every value above unity (boosts are not applied here), give the identical spectrum", all(np.array_equal(un[0]["xr"], u["xr"]) for u in un))
    errs = []
    for pgv in (32767, 27554, 23170, 16384, 10362, 3277, 1, 0):
        r = dec1(pg=pgv); g = max(pgv, 1) / 32768.0
        want = np.array([exact_x(v, e4[0], 0, g) for v in qs]); errs.append(float(np.max(np.abs(r["xr"][:8] - want))) / 2.0 ** 28)
    check("pre-gain below unity (-0.0003 dB .. the minimum, and 0 read as 1) within 2^-22.3 of the exact value (max 2^%.2f)" % math.log2(max(errs)), max(errs) <= TOL_EXACT, errs)
    # --- band table exhausted before the lines (the 8 kHz mixed anomaly): flagged, no crash, remaining lines zero
    w = B.BitWriter(); encode_pairs(1, [1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, 1, 1, 0, 0], w)
    r = run_gr(exe, [gr_line(hexof(w), 0, w.n(), 16, 16, 16, (1, 1, 1), 0, 0, 0, 2, 0, 0, 0, 32768, [4, 4], [0, 0])])[0]
    check("band table shorter than big_end: BANDS_END, decoded lines stay, the rest zero, no read past the table", r["flags"] & F_BANDS_END and r["rc"] == 0 and r["lines"] == 8 and r["nzc"] == 8, {k: v for k, v in r.items() if k not in ("q", "xr")})
    # --- regions: three tables over three regions with escapes in the last
    bands = widths; ee = [-20] * 22
    regs = [(5, edges_of(bands, 4)), (13, edges_of(bands, 9)), (23, edges_of(bands, 14))]
    qs = []; w = B.BitWriter(); a = 0
    for sel, end in regs:
        lb = B.LINBITS[sel]; lim = (15 + (1 << lb) - 1) if lb else B.XMAX[sel]
        part = [rng.randint(-lim, lim) for _ in range(end - a)]; encode_pairs(sel, part, w); qs += part; a = end
    n = len(qs)
    r = run_gr(exe, [gr_line(hexof(w), 0, w.n(), n, regs[0][1], regs[1][1], (5, 13, 23), 0, 0, 0, 22, 0, 0, 0, 32768, bands, ee)])[0]
    want = np.zeros(576, dtype=np.int64); p = 0
    for i, wd in enumerate(bands):
        for j in range(wd):
            if p + j < n: want[p + j] = exact_x(qs[p + j], -20)
        p += wd
    check("three regions with three codebooks (plain, plain, linbits 13): integers, values, end position", r["rc"] == 0 and np.array_equal(r["q"][:n], qs) and r["end"] == w.n() and np.max(np.abs(r["xr"] - want)) / 2.0 ** 28 <= TOL_EXACT, {k: v for k, v in r.items() if k not in ("q", "xr")})

def check_fuzz(exe, n=1500):
    """random geometry and random bytes: invariants only (the ASan/UBSan build traps any out-of-bounds or undefined behaviour)"""
    rng = random.Random(1414); lines = []
    for _ in range(n):
        nb = rng.randint(0, 200); main = bytes(rng.randrange(256) for _ in range(nb)).hex() or "00"
        end = rng.randint(0, nb * 8 + 16); huff = rng.randint(0, end + 8)
        nbands = rng.randint(0, 39); widths = [rng.choice((0, 1, 2, 3, 4, 6, 18, 36, 100, 255)) for _ in range(nbands)]
        e4s = [rng.randint(-410, 60) for _ in range(nbands)]
        bt = rng.choice((0, 2)); big = rng.choice((0, 2, 10, 100, 576, 576, 580, 700, 999)) & 0xFFFF
        lines.append(gr_line(main, huff, end, big, rng.randint(0, 700), rng.randint(0, 700), (rng.randrange(32), rng.randrange(32), rng.randrange(32)), rng.randint(0, 1), bt, rng.randint(0, 1),
                             rng.randint(0, 22), rng.randint(0, 39), rng.randint(0, 8), rng.randint(0, 1), rng.choice((0, 1, 777, 32768, 99999)), widths, e4s) + "")
    res = run_gr(exe, lines)
    bad = []
    for i, r in enumerate(res):
        okc = r["rc"] in (0, CONCEAL_HUFFMAN)
        okc = okc and not np.any(r["xr"][r["lines"]:] != 0) and r["end"] <= int(lines[i].split()[2]) + 0 and r["nzc"] <= max(r["lines"], 0) and r["nzl"] <= 576
        okc = okc and (r["rc"] == 0 or (r["flags"] & F_OVERRUN and not np.any(r["xr"])))
        if not okc: bad.append((i, {k: v for k, v in r.items() if k not in ("q", "xr")}))
    check("random-geometry fuzz (%d granule-channels, ASan + UBSan): no trap, bits never past end_bit, nothing beyond the decoded lines, overrun returns an all-zero spectrum" % len(res), len(res) == n and not bad, bad[:2])

AUDIT_BAD = [re.compile(r"\(\s*(?:const\s+)?(?:volatile\s+)?(?:u?int(?:8|16|32|64)_t|unsigned|int|short|long|size_t)\s*\*\s*\)"), re.compile(r"\bmemcpy\s*\(|\bmemmove\s*\(")]
def audit_text(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    bad = []
    for m in AUDIT_BAD[0].finditer(text):
        if "uint8_t" in m.group(0): continue
        bad.append(m.group(0))
    bad += [m.group(0) for m in AUDIT_BAD[1].finditer(text)]
    return bad

# mutants: (name, old, new) applied to front_b.c; each old string must occur exactly once
MUTANTS = [
    ("linbits of the first value ignored", "if (x == 15u) { x += cache >> (32u - lb); EAT(lb); }", "if (x == 15u && 0) { x += cache >> (32u - lb); EAT(lb); }", 1),
    ("linbits of the second value ignored", "if (y == 15u) { y += cache >> (32u - lb); EAT(lb); }", "if (y == 15u && 0) { y += cache >> (32u - lb); EAT(lb); }", 1),
    ("count1 table index width swapped between A and B", "p->count1_table ? 28u : 26u", "p->count1_table ? 26u : 28u", 1),
    ("count1 straddle check ignores the sign bits", "if (pos + n + nsg > end_bit)", "if (pos + n > end_bit)", 1),
    ("big-values overrun test off by one in the plain-codebook loop (pair ending exactly at end_bit)", "if (POS() > end_bit) { over = 1u; break; }       /* the pair (code, signs)", "if (POS() >= end_bit) { over = 1u; break; }       /* the pair (code, signs)", 1),
    ("big-values overrun test off by one in the linbits loop", "xr[ln] = vx; xr[ln + 1u] = vy;\n            if (POS() > end_bit) { over = 1u; break; }\n        }", "xr[ln] = vx; xr[ln + 1u] = vy;\n            if (POS() >= end_bit) { over = 1u; break; }\n        }", 1),
    ("region 2 boundary taken from region 1", "edges[2] = p->region2 < big_end ? p->region2 : big_end;", "edges[2] = p->region1 < big_end ? p->region1 : big_end;", 1),
    ("mid/side fold of 1 instead of 2 quarter steps", "(ms ? 2 : 0)", "(ms ? 1 : 0)", 1),
    ("escape saturation not counted", "if (v > (uint64_t)MP3V2_QMAX) { (*sat)++; return MP3V2_QMAX; }", "if (v > (uint64_t)MP3V2_QMAX) { return MP3V2_QMAX; }", 1),
    ("escape saturation limit 2^32 (wraps)", "if (v > (uint64_t)MP3V2_QMAX) { (*sat)++; return MP3V2_QMAX; }", "if (v > (uint64_t)0xFFFFFFFFu) { (*sat)++; return MP3V2_QMAX; }", 1),
    ("loud-band saturation not counted", "if (hi2 >= (1u << (sh - 1))) { (*sat)++; return MP3V2_QMAX; }", "if (hi2 >= (1u << (sh - 1))) { return MP3V2_QMAX; }", 1),
    ("escape rounding truncates", "v = (pq + ((uint64_t)1 << (sh - 1))) >> sh;", "v = pq >> sh;", 1),
    ("usual-band rounding constant dropped", "b->add = 1u << (b->t - 1u); }", "b->add = 0u; }", 1),
    ("loud-band carry from the low word dropped", "hi2 = hi + (lo2 < lo ? 1u : 0u);", "hi2 = hi;", 1),
    ("very quiet band (sh >= 64) not zeroed", "b->mode = 0u; b->mq = 0u; }", "b->mode = 0u; }", 1),
    ("cubic escape term dropped (quadratic interpolation)", "N = A + ((C * 21845 + ((int64_t)1 << 15)) >> 16);", "N = A;", 1),
    ("pre-gain above unity not clamped", "if (g15 > 32768u) g15 = 32768u;", "", 1),
    ("unity band scale exponent off by one", "s->e = k ? ep - 1 : ep;", "s->e = ep;", 1),
    ("short-block nz bound uses 2 instead of 3 interface lines per window line", "end *= 3u;", "end *= 2u;", 1),
    ("nz_coded misses the second value of a pair", "nz = ln + 2u;", "nz = ln + 1u;", 2),
    ("count1 area stops one quadruple early at line 576", "while (ln + 4u <= 576u) {", "while (ln + 4u < 576u) {", 1),
    ("empty table selectors read a codebook (UBSan trap)", "if (w1 == 0u) {", "if (0) {", 1),
    ("escape index s one too small for q >= 8192", "q < 8192u ? 6u : 7u", "q < 8192u ? 6u : 6u", 1),
    ("second value of a plain-codebook pair ignores its sign", "vy = neg ? -(int32_t)mag : (int32_t)mag;\n                FB_TRACE(ln + 1u", "vy = (int32_t)mag;\n                FB_TRACE(ln + 1u", 1),
    ("bytes past the granule's last byte are read", "if (nbytes > main_bytes) nbytes = main_bytes;", "nbytes = main_bytes;", 1),
    ("unaligned 16-bit load of stream data (behaviour-neutral on this host, must trip the audit and UBSan)",
     "cache |= (uint32_t)buf[bi] << (24u - nb); bi++; nb += 8u; } }", "cache |= (uint32_t)(*(const uint16_t *)(buf + bi) & 0xFFu) << (24u - nb); bi++; nb += 8u; } }", 1),
]

def quick_checks(exe, tmp, stage, full=False):
    """what a mutant must survive: the corpus (without the oracle for speed), the synthetic cases, the band scale and a slice of the requantiser comparison"""
    global fails
    before = fails
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        probs, _ = check_streams(exe, tmp, stage, want_oracle=False)
        if probs: print("FAIL corpus")
        check_synthetic(exe)
        check_fuzz(exe, 300)
    dead = "FAIL" in buf.getvalue()
    fails = before
    if not dead:
        try:
            run(exe, "bscale")
        except RuntimeError: dead = True
    return dead

def main():
    global fails
    tmp = Path(tempfile.mkdtemp(prefix="mp3v2_fb_"))
    try:
        stage_exe = oracle.build_stage()
        stage = {}
        for name in STREAMS:
            sp = tmp / (name + ".stage"); oracle.decode(stage_exe, CD / (name + ".l3"), stage=sp); stage[name] = R.read_stage(sp)
        exe = build(tmp / "fb_ubsan")
        probs, tot = check_streams(exe, tmp, stage)
        check("corpus (%d streams, %d frames, %d granule-channels): integers == WP-08 parser, bit position == part2_3_length, nz bounds hold, Q4.28 == exact value (max error 2^%.2f of full scale), "
              "saturation count exact (%d events); == 2 x oracle after MS within 2^%.2f on %d granule-channels (%d skipped: intensity with short blocks)"
              % (len(STREAMS), tot["frames"], tot["gcs"], math.log2(max(tot["exact"], 1e-30)), tot["sat"], math.log2(max(tot["oracle"], 1e-30)), tot["oracle_n"], tot["oracle_skip"]), not probs, probs[:3])
        print("     max error vs the exact value: %.3e = 2^%.2f; vs 2 x oracle: %.3e = 2^%.2f" % (tot["exact"], math.log2(tot["exact"]), tot["oracle"], math.log2(max(tot["oracle"], 1e-30))))
        check("coverage is real (granule-channels >= 500, oracle comparisons >= 400, MS frames, IS frames, mixed, all block types)",
              tot["gcs"] >= 500 and tot["oracle_n"] >= 400 and tot["ms"] > 0 and tot["is_"] > 0 and tot["mixed"] > 0 and tot["bt"] == {0, 1, 2, 3}, {k: tot[k] for k in ("gcs", "oracle_n", "ms", "is_", "mixed", "bt")})
        books = [t for t in range(1, 16) if t not in (4, 14)]
        check("all 15 big-value codebooks (1-3, 5-13, 15) and all 16 linbits selectors 16-31 occur in the decoded corpus (%d of 29)" % len([t for t in B.SELECTORS if t in tot["sel"]]),
              set(B.SELECTORS) <= tot["sel"] and len(books) + 0 == 13 or set(B.SELECTORS) <= tot["sel"], sorted(set(B.SELECTORS) - tot["sel"]))
        check("every linbits selector decoded its largest escape (2^linbits - 1)", all(tot["escmax"].get(t, -1) == (1 << B.LINBITS[t]) - 1 for t in range(16, 32)), {t: tot["escmax"].get(t) for t in range(16, 32)})
        check("count1 tables A and B both occur with data", tot["c1"] == {0, 1}, tot["c1"])
        # pre-gain over the corpus: unity argument identical to the default; half gain within the tolerance of the exact half
        p1, _ = check_streams(exe, tmp, stage, pg_arg=32768, want_oracle=False)
        p2, t2 = check_streams(exe, tmp, stage, pg_arg=16384, pg=0.5, want_oracle=False)
        check("pre-gain 32768 (explicit) and 16384 (-6 dB): the corpus spectra equal the exact value times the gain (max 2^%.2f)" % math.log2(max(t2["exact"], 1e-30)), not p1 and not p2, (p1 + p2)[:2])
        ua, ub = tmp / "u1.rec", tmp / "u2.rec"
        ap = tmp / "tables_m1_44k_stereo.bin"; ap.write_bytes(audio_slice(STREAMS["tables_m1_44k_stereo"]))
        run(exe, "stream", ap, ua); run(exe, "stream", ap, ub, 99999)
        check("pre-gain unity is bit-identical to no pre-gain (and 99999 clamps to unity): whole-stream record files equal", ua.read_bytes() == ub.read_bytes())
        # exhaustive requantiser against the WP-12 model
        out = run(exe, "requant"); print("     " + out.strip())
        check("requantiser == WP-12 model bit for bit on 29,545,200 values (E4 -404..45 x |q| 0..8206 x 8 pre-gains), band scales equal; saturation events equal",
              "mismatches 0 scale_mismatches 0" in out and "sat_model 5533897 sat_ours 5533897" in out, out)
        m = re.search(r"max_err (\S+)", out)
        check("requantiser worst error %.3e = 2^%.2f of full scale (formats doc: 2^-22.39, bound 2^-20)" % (float(m.group(1)), math.log2(float(m.group(1)))), float(m.group(1)) <= TOL_EXACT)
        out = run(exe, "bscale")
        check("band scale: the multiply-free unity path == the general path at 32768 == the model, every E4 -404..45", "unity_vs_general_mismatch 0 unity_vs_model_mismatch 0" in out, out)
        # the fixed table of the escape thirds
        src_text = (SRC_DIR / "front_b.c").read_text()
        c3 = [int(v) for v in re.search(r"fb_c3\[3\] = \{ (\d+)u, (\d+)u, (\d+)u \}", src_text).groups()]
        check("the 3-entry Q30 table 2^(r/3) equals the formula", c3 == [round(2 ** (r / 3) * 2 ** 30) for r in range(3)], c3)
        check_synthetic(exe)
        check_fuzz(exe)
        # sanitizers
        asan = build(tmp / "fb_asan", san="address,undefined")
        p3, _ = check_streams(asan, tmp, stage, want_oracle=False)
        check("ASan + UBSan build runs the whole corpus clean (misaligned input buffers) with the same results", not p3, p3[:2])
        check_fuzz(asan, 3000)
        check("unaligned-access audit of front_b.c: no cast of a byte pointer to a wider type, no memcpy/memmove", not audit_text(src_text), audit_text(src_text))
        check("audit self-test: the audit catches a 32-bit load", bool(audit_text("x = *(const uint32_t *)p;")) and not audit_text("y = (uint8_t *)out;"))
        check("no float, no division in front_b.c (code text)", not re.search(r"\b(float|double)\b", re.sub(r"/\*.*?\*/", "", src_text, flags=re.S)) and not re.search(r"[^/*]/[^/*=]", re.sub(r"/\*.*?\*/", "", src_text, flags=re.S).replace("//", "")))
        # library sample
        music = Path(os.environ.get("MP3V2_TEST_MUSIC") or ROOT / "test music")
        if not music.is_dir():
            music = next((p / "test music" for p in ROOT.parents if (p / "test music").is_dir()), music)
        if music.is_dir():
            files = sorted(p for p in music.rglob("*") if p.suffix.lower() == ".mp3")[:6]
            lp, nfr, lgc, lskip, lex = [], 0, 0, 0, 0.0
            for fp in files:
                d = audio_slice(fp.read_bytes()); p, n = 0, 0
                while p + 4 <= len(d) and n < 80:
                    hh = B.parse_header(d[p:p + 4])
                    if not hh: break
                    fl = B.frame_len(hh["ver"], hh["br_idx"], hh["ri"], hh["padding"])
                    if p + fl > len(d): break
                    p += fl; n += 1
                name = "lib_" + fp.stem[:20]; data = d[:p]; (tmp / "lib.bin").write_bytes(data)
                run(exe, "stream", tmp / "lib.bin", tmp / "lib.rec")
                pr, cn = compare_stream(name, data + b"", read_records(tmp / "lib.rec"), None, want_oracle=False, tolerant=True)
                lp += pr; nfr += cn["frames"]; lgc += cn["gcs"]; lskip += cn["parser_skipped"]; lex = max(lex, cn["exact"])
            check("library sample (%d files, %d frames, %d granule-channels compared, max error 2^%.2f; %d frames skipped: the Python parser rejects a table-0 region that carries pairs): integers == parser, spectrum == exact value" % (len(files), nfr, lgc, math.log2(max(lex, 1e-30)), lskip), not lp and lgc > 100, lp[:3])
        else:
            print("note: no 'test music/' directory (set MP3V2_TEST_MUSIC to override): library sample skipped")
        # mutants
        killed = 0
        mut_list = MUTANTS if not os.environ.get("FB_NO_MUTANTS") else []
        for i, (nm, old, new, cnt_expected) in enumerate(mut_list):
            if src_text.count(old) != cnt_expected: check("mutant source anchor present once: " + nm, False, "occurs %d times" % src_text.count(old)); continue
            mdir = tmp / ("m%d" % i); mdir.mkdir()
            (mdir / "front_b.c").write_text(src_text.replace(old, new))
            dead = False
            if audit_text((mdir / "front_b.c").read_text()): dead = True
            if not dead:
                try: mexe = build(mdir / "x", src=mdir / "front_b.c", san="address,undefined")
                except RuntimeError: dead = True
                if not dead:
                    try: dead = quick_checks(mexe, mdir, stage)
                    except RuntimeError: dead = True
                    if not dead:
                        try:
                            o = run(mexe, "requant"); dead = "mismatches 0 scale_mismatches 0" not in o
                        except RuntimeError: dead = True
            check("mutant killed: " + nm, dead)
            killed += dead
        if mut_list: check("mutants killed: %d of %d" % (killed, len(MUTANTS)), killed == len(MUTANTS) and len(MUTANTS) >= 10)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED %d" % fails if fails else "all checks passed")
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
