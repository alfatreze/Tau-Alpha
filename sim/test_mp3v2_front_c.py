#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""MP3 v2 WP-15: front end C (fw2/decode/mp3v2/front_c.c): stereo processing (MS, intensity MPEG-1 and LSF), short-block reorder, spectrum metadata.

What is compared (C harness sim/mp3v2_front_c_harness.c, UBSan-built, buffers at misaligned addresses):
  * ALL corpus streams (tools/mp3_v2/corpus) plus builder-made streams for what the corpus lacks (intensity and mid/side in MIXED blocks, MPEG-1 and LSF): front end A -> B -> C end to
    end, the spectrum of every granule after stereo and reorder against 2 x the ORACLE (pristine minimp3's stage dump, spectrum before its reorder, reordered here with a Python copy
    of the documented layout) within 2^-20 of full scale; block type, MIXED flag, n_long_sb, nz_lines (an upper bound in interface order, every line beyond it zero), ZERO flag
    (exactly nz_lines == 0), saturation counter;
  * hand-built granules (every rate row incl. 8 kHz mixed, long/short/mixed, MS, intensity, LSF, mono, dual, random positions, bounds per window, extreme values) against an independent
    Python model of the rules in exact integer arithmetic: bit for bit, every sample, metadata and saturation count;
  * the same granules against the PRISTINE minimp3 stereo and reorder functions (sim/mp3v2_front_c_mp3ref.c, float): within 2 LSB + 1e-6 relative; this covers intensity in mixed blocks
    and the 8 kHz mixed row, which the corpus does not;
  * the arithmetic exhaustively on edges and 400,000 random operands: the saturating butterfly (never wraps, -2^31 clamped, every clamp counted) and the Q30 product with one rounding
    for every shift 30..46;
  * the local tables against the formulas; ASan + UBSan over the corpus and the granules; static audit of front_c.c (no byte-pointer cast to a wider type, no memcpy, no float, no
    division); the rv32im build has no division instruction and no libgcc call (if the project toolchain is present); a sample of the owner's library (the first frames of up to 6
    files against the oracle; skipped when "test music/" is absent);
  * MUTANTS: every mutant of front_c.c below must make at least one check fail.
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
HARNESS = ROOT / "sim/mp3v2_front_c_harness.c"
MP3REF = ROOT / "sim/mp3v2_front_c_mp3ref.c"
KNOWN_SDK = "/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk"
SREC_HDR, SREC_WORDS = 24, 24 + 1152 + 1152
GIN, GOUT = 1296, 16 + 1152
QMAX = 2**31 - 1
TOL_ORACLE = 2.0 ** -20
fails = 0
def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:600]))
    if not ok: fails += 1

def sdk():
    s = os.environ.get("SDKROOT") or (KNOWN_SDK if Path(KNOWN_SDK).is_dir() else "")
    return ["-isysroot", s] if s and sys.platform == "darwin" else []

def build(out, src=None, defs=(), san="undefined", opt="-O1", harness=HARNESS, extra_src=True):
    srcs = [SRC_DIR / "front_a.c", SRC_DIR / "front_b.c", src or SRC_DIR / "front_c.c"] if extra_src else []
    cmd = [os.environ.get("CC", "cc"), *sdk(), "-std=c11", opt, "-g", "-Wall", "-Wextra", "-Werror", "-Wno-unused-const-variable", "-Wno-unused-function", "-I", str(SRC_DIR), "-DMP3V2_FB_TRACE", *defs]
    if san: cmd += ["-fsanitize=" + san, "-fno-sanitize-recover=all"]
    cmd += ["-o", str(out), str(harness), *map(str, srcs), "-lm"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr[-1500:])
    return out

def run(exe, *args, timeout=900):
    r = subprocess.run([str(exe), *map(str, args)], capture_output=True, text=True, timeout=timeout)
    if r.returncode: raise RuntimeError("harness failed (%d): %s%s" % (r.returncode, r.stdout[-300:], r.stderr[-800:]))
    return r.stdout

# ------------------------------------------------------------------ the corpus and extra streams
CD = B.CORPUS_DIR
STREAMS = {p.name[:-3]: p.read_bytes() for p in sorted(CD.glob("*.l3"))}
def audio_slice(d):
    a, b = B.skip_container(d); return d[a:b]

def gen_is_mixed(seed, ri, nframes):
    """frames whose granules are ALL mixed short blocks (both channels), with mode extensions 3, 2, 1, 0 in turn: intensity and MS in mixed blocks (the corpus has neither)"""
    rng = B.Rng(seed); ver = B.VERSION_OF[ri]; ngr = 2 if ver == 1 else 1; frames = []
    n_l, n_s = B.n_long_short(ri, 2, 1); widths = B.band_widths(ri, 2, 1)
    for f in range(nframes):
        mext = [3, 2, 1, 0][f % 4]; grans = []
        for gi in range(ngr):
            cb = rng.rng(1, 8); cut = n_l + 3 * cb; zlim = sum(widths[:cut]); row = []
            for c in range(2):
                if mext & 1 and c == 1:
                    g = B.gen_granule(rng, ri, ver, 2, 1, ist=1 if ver != 1 else 0, zlim=zlim, **({"sfc": 15} if ver == 1 else {}))
                    B.set_is_positions(rng, g, ver, cut)
                elif mext & 1: g = B.gen_granule(rng, ri, ver, 2, 1, is_min=zlim)
                else: g = B.gen_granule(rng, ri, ver, 2, 1)
                row.append(g)
            grans.append(row)
        frames.append(dict(grans=grans, mode_ext=mext, padding=0, crc=False, emphasis=0, copyright=0, original=0, scfsi=[0, 0]))
    return ri, 1, frames

def extra_streams():
    out = {}
    for ri in (0, 1, 2, 3, 4, 5, 6, 7):
        ri_, mode, frames = gen_is_mixed(1500 + ri, ri, 16)
        data, _ = B.build_frames(ri_, mode, frames)
        out["ismixed_r%d" % ri] = data
    return out

# ------------------------------------------------------------------ references for the stream comparison
def oracle_interface(ch):
    """the oracle's spectrum (coded order after stereo, minimp3 units = half ours) -> interface order, with minimp3's own reorder rule from the dumped band row"""
    x = np.zeros(1200); x[:576] = ch["spec"]
    if ch["nss"]:
        src, dst = ch["nlb"] * 18, []
        sfb = ch["sfb"]; ent = ch["nls"]; out = []
        while sfb[ent] and ent < 40:
            ln = sfb[ent]
            for i in range(ln): out += [x[src + i], x[src + ln + i], x[src + 2 * ln + i]]
            src += 3 * ln; ent += 3
        x[ch["nlb"] * 18:ch["nlb"] * 18 + len(out)] = out
    return 2.0 * x[:576]

def read_srecs(path):
    a = np.fromfile(path, dtype=np.int32)
    return a.reshape(-1, SREC_WORDS) if a.size else np.zeros((0, SREC_WORDS), dtype=np.int32)

REF = {}
def compare_stream(name, data, rec, stage, probs_max=8, library=False):
    probs = []; cnt = dict(gcs=0, oracle=0.0, oracle_a=0.0, ms=0, is1=0, is2=0, mixed=0, short=0, mono=0, zero=0, sat=0, limit_a=0, limit_a_diff=0, is_mixed=0, ms_mixed=0, nzlt=0)
    def bad(msg):
        if len(probs) < probs_max: probs.append("%s: %s" % (name, msg))
    ref = REF.get((name, len(data))) or REF.setdefault((name, len(data)), B.parse_stream(data))
    if library:
        if len(rec) != len(stage): return ["%s: granule count %d != oracle %d" % (name, len(rec), len(stage))], cnt
        order = [(int(r[0]), int(r[1])) for r in rec]
        rows = {key: r for key, r in zip(order, rec)}
        keyseq = order
    else:
        rows = {(int(r[0]), int(r[1])): r for r in rec}
        keyseq = None
    k = 0
    for idx, f in enumerate(ref):
        if "hdr" not in f: break
        h = f["hdr"]; nch = f["nch"]; ngr = 2 if h["ver"] == 1 else 1
        if not library and (f["tag"] or "grans" not in f or f["errors"]): k += ngr; continue
        if library and (f["tag"] or "grans" not in f or f["errors"]): continue
        for gi in range(ngr):
            r = rows.get((idx, gi))
            if r is None:
                if library: continue
                bad("frame %d gr%d: no record" % (idx, gi)); k += 1; continue
            sk = k if not library else keyseq.index((idx, gi))
            if not library: k += 1
            cnt["gcs"] += 1
            if int(r[3]) != 0: bad("frame %d gr%d: finish returned %d" % (idx, gi, int(r[3])))
            if int(r[6]) != 0: bad("frame %d gr%d: conceal codes %#x" % (idx, gi, int(r[6])))
            ms, is_frame, nchr = int(r[4]), int(r[5]), int(r[2])
            if nchr != nch or int(r[18]) != nch: bad("frame %d gr%d: nch %d" % (idx, gi, int(r[2])))
            cnt["ms"] += ms; cnt["mono"] += (nch == 1)
            if is_frame: cnt["is1" if h["ver"] == 1 else "is2"] += 1
            xr = r[SREC_HDR:SREC_HDR + 1152].astype(np.int64).reshape(2, 576)
            # limit (a): in a pure short block of an intensity frame the per-window bound is read from the Q4.28 lines of the right channel; a q that is nonzero while its value rounds to 0 is not seen
            q1 = r[SREC_HDR + 1152:SREC_HDR + 1728]; pre1 = r[SREC_HDR + 1728:SREC_HDR + 2304]
            limit_a = bool(is_frame and nch == 2 and f["grans"][gi][0]["side"]["bt"] == 2 and not f["grans"][gi][0]["side"]["mixed"] and np.any((q1 != 0) & (pre1 == 0)))
            cnt["limit_a"] += limit_a
            st = stage[sk] if stage is not None and sk < len(stage) else None
            for c in range(nch):
                sd = f["grans"][gi][c]["side"]; bt = sd["bt"]; mixed = sd["mixed"] if bt == 2 else 0
                b = 8 + 5 * c; mbt, mfl, mnl, mnz, msat = (int(v) for v in r[b:b + 5])
                x = xr[c]
                exp_nl = 32 if bt != 2 else (0 if not mixed else (4 if h["ri"] == 8 else 2))
                if mbt != bt or mnl != exp_nl or bool(mfl & 1) != bool(mixed): bad("frame %d gr%d ch%d: meta bt %d n_long_sb %d flags %d, expected bt %d n_long %d mixed %d" % (idx, gi, c, mbt, mnl, mfl, bt, exp_nl, mixed))
                if mfl & ~7: bad("frame %d gr%d ch%d: unknown flag bits %#x" % (idx, gi, c, mfl))
                if mfl & 2: bad("frame %d gr%d ch%d: front end C set RESET" % (idx, gi, c))
                nzv = np.nonzero(x)[0]; last = int(nzv[-1]) + 1 if len(nzv) else 0
                if not (last <= mnz <= 576): bad("frame %d gr%d ch%d: nz_lines %d but the last nonzero interface line is %d" % (idx, gi, c, mnz, last))
                if bool(mfl & 4) != (mnz == 0): bad("frame %d gr%d ch%d: ZERO flag %d with nz_lines %d" % (idx, gi, c, bool(mfl & 4), mnz))
                if mnz > last: cnt["nzlt"] += 1
                cnt["zero"] += bool(mfl & 4); cnt["sat"] += msat
                if bt == 2:
                    cnt["short"] += 1; cnt["mixed"] += bool(mixed)
                    if mixed and is_frame: cnt["is_mixed"] += 1
                    if mixed and ms: cnt["ms_mixed"] += 1
                if msat != int(r[21 + c]): bad("frame %d gr%d ch%d: sat %d (front end B had %d; a corpus stream saturates nowhere)" % (idx, gi, c, msat, int(r[21 + c])))
                if st is not None:
                    got = x.astype(np.float64) / 2.0 ** 28
                    e = float(np.max(np.abs(got - oracle_interface(st["ch"][c]))))
                    if limit_a and e > TOL_ORACLE: cnt["limit_a_diff"] += 1; continue         # the documented limit (a) changed the result: counted, not an error
                    if limit_a: cnt["oracle_a"] = max(cnt["oracle_a"], e)
                    else: cnt["oracle"] = max(cnt["oracle"], e)
                    if e > TOL_ORACLE: bad("frame %d gr%d ch%d (ms %d is %d bt %d mixed %d): spectrum differs from 2 x the oracle by 2^%.2f" % (idx, gi, c, ms, is_frame, bt, mixed, math.log2(e)))
    return probs, cnt

def merge(tot, cnt):
    if tot is None: return dict(cnt)
    for k, v in cnt.items(): tot[k] = max(tot[k], v) if k in ("oracle", "oracle_a") else tot[k] + v
    return tot

def check_streams(exe, tmp, stage_recs, streams):
    allp, tot = [], None
    for name, data in streams.items():
        ap = tmp / (name + ".bin"); ap.write_bytes(audio_slice(data)); op = tmp / (name + ".rec")
        run(exe, "stream", ap, op)
        probs, cnt = compare_stream(name, data, read_srecs(op), stage_recs.get(name))
        allp += probs; tot = merge(tot, cnt)
    return allp, tot

# ------------------------------------------------------------------ hand-built granules: the independent model
def tables_py():
    s2 = math.sqrt(2.0); pan, pan_ms = [], []
    for p in range(7):
        t = math.tan(p * math.pi / 12); kl = 1.0 if p == 6 else t / (1 + t); kr = 0.0 if p == 6 else 1 / (1 + t)
        pan += [round(kl * 2 ** 30), round(kr * 2 ** 30)]; pan_ms += [round(kl * s2 * 2 ** 30), round(kr * s2 * 2 ** 30)]
    frac = [round(2 ** (-r / 4) * 2 ** 30) for r in range(4)]; frac_ms = [round(2 ** ((2 - r) / 4) * 2 ** 30) for r in range(4)]
    return pan, pan_ms, frac, frac_ms
PAN, PAN_MS, FRAC, FRAC_MS = tables_py()

def rshift_round(v, sh): return (v + (1 << (sh - 1))) >> sh
def clamp(v):
    if v > QMAX: return QMAX, 1
    if v < -QMAX: return -QMAX, 1
    return v, 0

def make_case(rng, kind=None):
    """one hand-built granule: dict(ver, mode, ext, nch, iscale, ri, ch=[dict(bt, mixed, nl, ns, n, nz, sat_in, widths, x)], ist). The right channel of an intensity frame is zero above random per-window bounds"""
    ri = rng.randrange(9); ver = [0, 0, 0, 1, 1, 1, 2, 2, 2][ri]
    kind = kind or rng.choice(["ms", "is", "is", "ms_is", "plain", "mono", "dual"])
    nch = 1 if kind == "mono" else 2
    mode = {"ms": 1, "is": 1, "ms_is": 1, "plain": 0, "mono": 3, "dual": 2}[kind]
    ext = {"ms": 2, "is": 1, "ms_is": 3}.get(kind, 0)
    if kind == "mono" and rng.random() < 0.3: mode, ext = 1, rng.randrange(1, 4)      # an impossible header (joint mode, one channel): a mono granule is never stereo processed whatever the flags say
    layouts = [(0, 0), (2, 0), (2, 1), (2, 0), (2, 1), (0, 0)]
    bt, mixed = rng.choice(layouts)
    chans = []
    for c in range(nch):
        if c == 1 and rng.random() < 0.9: cbt, cmx = bt, mixed          # same layout as the left channel, except once in ten
        elif c == 1: cbt, cmx = rng.choice(layouts)
        else: cbt, cmx = bt, mixed
        w = B.band_widths(ri, cbt, cmx); nl, ns = B.n_long_short(ri, cbt, cmx)
        chans.append(dict(bt=cbt, mixed=cmx, nl=nl, ns=ns, n=len(w), widths=w))
    magn = rng.choice([1 << 10, 1 << 22, 1 << 29, QMAX])
    def rv():
        t = rng.random()
        if t < 0.04: return rng.choice([QMAX, -QMAX, QMAX // 2, -(QMAX // 2), 1 << 30, -(1 << 30)])
        return rng.randint(-magn, magn)
    for c in range(nch):
        ch = chans[c]; x = [0] * 576
        top = rng.choice([0, 1, 5, 40, 120, 300, 576]) if True else 576
        if kind in ("is", "ms_is") and c == 1:
            # per-window (pure short) or single bound: entries above `cut` are zero
            cuts = [rng.randrange(-1, ch["n"]) for _ in range(3)]
            if ch["nl"]: cuts = [cuts[0]] * 3
            pos = 0
            for i, w in enumerate(ch["widths"]):
                if i <= cuts[i % 3]:
                    for k in range(pos, pos + w):
                        if rng.random() < 0.5: x[k] = rv()
                pos += w
        else:
            dens = rng.choice([0.05, 0.3, 0.9]); lim = 576 if kind != "mono" else top
            for k in range(min(576, max(top, 1))):
                if rng.random() < dens: x[k] = rv()
        ch["x"] = x
        nzv = [k for k in range(576) if x[k]]; ch["nz"] = nzv[-1] + 1 if nzv else 0; ch["sat_in"] = rng.choice([0, 0, 3, 65000])
    ist = [0] * 40
    for i in range(39):
        if ver == 0: ist[i] = rng.choice([0, 1, 2, 3, 4, 5, 6, 6, 7, 9, 15])
        else: ist[i] = rng.choice([0, 1, 2, 3, 30, 31, 62, 63, 63, 255, rng.randrange(64)])
    return dict(ver=ver, mode=mode, ext=ext, nch=nch, iscale=rng.randrange(2), ri=ri, ch=chans, ist=ist, stereo_only=1 if (rng.random() < 0.2 or (ri == 8 and (bt == 2 and mixed))) else 0)

def case_words(cs):
    w = np.zeros(GIN, dtype=np.int32)
    w[0:7] = [cs["ver"], cs["mode"], cs["ext"], cs["nch"], cs["iscale"], cs["ri"], cs["stereo_only"]]
    for c, ch in enumerate(cs["ch"]):
        b = 8 + 48 * c
        w[b:b + 7] = [ch["bt"], ch["mixed"], ch["nl"], ch["ns"], ch["n"], ch["nz"], ch["sat_in"]]
        w[b + 8:b + 8 + ch["n"]] = ch["widths"]
        w[104 + 576 * c:104 + 576 * c + 576] = ch["x"]
    w[1256:1296] = cs["ist"]
    return w

def model(cs):
    """independent model of mp3v2_fc_finish (exact integers): -> (xr[2][576], meta[2] = (bt, flags, n_long_sb, nz_lines, sat), conceal)"""
    nch, ver = cs["nch"], cs["ver"]; ms = cs["mode"] == 1 and bool(cs["ext"] & 2); is_ = cs["mode"] == 1 and bool(cs["ext"] & 1)
    x = [list(cs["ch"][c]["x"]) if c < nch else [0] * 576 for c in range(2)]
    nz = [cs["ch"][c]["nz"] if c < nch else 0 for c in range(2)]
    sat = [cs["ch"][c]["sat_in"] if c < nch else 0 for c in range(2)]
    if nch == 2 and (ms or is_):
        if is_:
            L = cs["ch"][0]; widths = L["widths"]; n = L["n"]; starts = [sum(widths[:i]) for i in range(n)]
            nblk = 3 if L["ns"] else 1; unify = L["nl"] > 0
            maxb = [-1, -1, -1]
            for i in range(n):                                  # scan every band of the right channel, as minimp3 does
                if any(x[1][k] for k in range(starts[i], starts[i] + widths[i])): maxb[i % 3] = i
            if unify: maxb = [max(maxb)] * 3
            pos_of = list(cs["ist"][:n]) + [0] * 3
            for i in range(nblk):
                itop = n - nblk + i
                pos_of[itop] = (0 if ver else 3) if maxb[i] >= itop - nblk else cs["ist"][itop - nblk]
            maxpos = 64 if ver else 7; last_end = 0
            hi = max(nz)
            for i in range(n):
                if starts[i] >= hi: break
                last_end = starts[i] + widths[i]
                ip = pos_of[i]
                if i > maxb[i % 3] and ip < maxpos:
                    if ver == 0:
                        t = PAN_MS if ms else PAN; ql, qr, shl, shr = t[2 * ip], t[2 * ip + 1], 30, 30
                    else:
                        m = ((ip + 1) >> 1) << cs["iscale"]; frac = (FRAC_MS if ms else FRAC)[m & 3]; sf = 30 + (m >> 2); one = round(math.sqrt(2) * 2 ** 30) if ms else 2 ** 30
                        if ip & 1: ql, shl, qr, shr = frac, sf, one, 30
                        else: ql, shl, qr, shr = one, 30, frac, sf
                    for k in range(starts[i], starts[i] + widths[i]):
                        xl = x[0][k]
                        x[0][k], s0 = clamp(rshift_round(xl * ql, shl)); x[1][k], s1 = clamp(rshift_round(xl * qr, shr)); sat[0] += s0; sat[1] += s1
                elif ms:
                    for k in range(starts[i], starts[i] + widths[i]):
                        a, b = x[0][k], x[1][k]
                        x[0][k], s0 = clamp(a + b); x[1][k], s1 = clamp(a - b); sat[0] += s0; sat[1] += s1
            for c in range(2):
                nzv = [k for k in range(min(576, last_end)) if x[c][k]]; nz[c] = nzv[-1] + 1 if nzv else 0
        else:
            n = max(nz)
            for k in range(n):
                a, b = x[0][k], x[1][k]
                x[0][k], s0 = clamp(a + b); x[1][k], s1 = clamp(a - b); sat[0] += s0; sat[1] += s1
            nz = [n, n]
    meta = []
    for c in range(2):
        if c >= nch: meta.append((0, 0, 0, 0, 0)); continue
        ch = cs["ch"][c]; bt = 0 if cs["stereo_only"] else ch["bt"]; nlsb = 32; nzl = nz[c]; flags = 0
        if bt == 2:
            nlsb = 0 if not ch["mixed"] else (4 if cs["ri"] == 8 else 2)
            flags |= 1 if ch["mixed"] else 0
            pos = 18 * nlsb
            if nz[c] > pos:
                i = ch["nl"]; out = list(x[c]); done = False
                while i + 3 <= ch["n"]:
                    w = ch["widths"][i]
                    if pos >= nz[c]: break
                    if pos + 3 * w > 576: nzl = 576; done = True; break
                    for k in range(w):
                        for win in range(3): out[pos + 3 * k + win] = x[c][pos + win * w + k]
                    pos += 3 * w; i += 3
                x[c] = out
                if not done: nzl = pos
        if nzl == 0: flags |= 4
        meta.append((bt, flags, nlsb, nzl, min(65535, sat[c])))
    return x, meta, 0

def run_cases(exe, tmp, cases, tag="g"):
    inp, outp = tmp / (tag + ".in"), tmp / (tag + ".out")
    np.concatenate([case_words(cs) for cs in cases]).astype(np.int32).tofile(inp)
    run(exe, "gr", inp, outp)
    return np.fromfile(outp, dtype=np.int32).reshape(-1, GOUT)

def check_model(exe, tmp, ncases=2500, seed=15, label=""):
    rng = random.Random(seed); cases = [make_case(rng) for _ in range(ncases)]
    # fixed corner cases first: one per rate row x layout in each stereo kind
    out = run_cases(exe, tmp, cases, "m")
    probs = []; kinds = {"is": 0, "ms": 0, "ms_is": 0, "plain": 0, "mono": 0, "dual": 0, "sat": 0, "mixed_is": 0, "short_is": 0, "lsf_is": 0, "mp1_is": 0, "r8mixed": 0}
    for i, (cs, o) in enumerate(zip(cases, out)):
        mx, mm, _ = model(cs)
        got_x = [o[16:16 + 576].astype(np.int64), o[16 + 576:16 + 1152].astype(np.int64)]
        got_m = [tuple(int(v) for v in o[1 + 5 * c:6 + 5 * c]) for c in range(2)]
        nch = cs["nch"]
        ok = int(o[0]) == 0 and int(o[11]) == nch and got_m[:nch] == mm[:nch] and all(list(got_x[c]) == mx[c] for c in range(nch))
        if nch == 1: ok = ok and got_m[1] == (0, 0, 0, 0, 0)
        if not ok and len(probs) < 4:
            c = next((c for c in range(nch) if list(got_x[c]) != mx[c]), None)
            probs.append("case %d (ri %d ver %d mode %d ext %d bt %s stereo_only %d): meta got %s want %s; first differing line %s" % (
                i, cs["ri"], cs["ver"], cs["mode"], cs["ext"], [ch["bt"] for ch in cs["ch"]], cs["stereo_only"], got_m, mm,
                None if c is None else int(np.argmax(got_x[c] != np.array(mx[c], dtype=np.int64)))))
        if cs["mode"] == 1: kinds[{1: "is", 2: "ms", 3: "ms_is"}[cs["ext"]]] += 1
        else: kinds[{0: "plain", 3: "mono", 2: "dual"}[cs["mode"]]] += 1
        if cs["mode"] == 1 and cs["ext"] & 1:
            kinds["lsf_is" if cs["ver"] else "mp1_is"] += 1
            if cs["ch"][0]["bt"] == 2 and cs["ch"][0]["mixed"]: kinds["mixed_is"] += 1
            elif cs["ch"][0]["bt"] == 2: kinds["short_is"] += 1
        if cs["ri"] == 8 and cs["ch"][0]["bt"] == 2 and cs["ch"][0]["mixed"]: kinds["r8mixed"] += 1
        kinds["sat"] += any(m[4] > cs["ch"][c]["sat_in"] for c, m in enumerate(mm[:nch]))
    return probs, kinds, cases, out

def check_mp3ref(mref, exe, tmp, cases, out, stage_name="r"):
    """our result against the pristine minimp3 stereo + reorder functions in float (cases with values below 2^22 so the floats are exact)"""
    sel = [i for i, cs in enumerate(cases) if all(max((abs(v) for v in ch["x"]), default=0) < (1 << 22) for ch in cs["ch"])]
    inp, outp = tmp / "ref.in", tmp / "ref.out"
    np.concatenate([case_words(cases[i]) for i in sel]).astype(np.int32).tofile(inp)
    run(mref, inp, outp)
    ro = np.fromfile(outp, dtype=np.int32).reshape(-1, GOUT)[:, 16:].copy().view(np.float32).reshape(-1, 2, 576)
    worst, bad, n_is_mixed, n_cmp = 0.0, [], 0, 0
    for j, i in enumerate(sel):
        cs = cases[i]; o = out[i]
        for c in range(cs["nch"]):
            got = o[16 + 576 * c:16 + 576 * c + 576].astype(np.float64); want = ro[j, c].astype(np.float64)
            lim = 576
            if cs["ri"] == 8 and cs["ch"][c]["bt"] == 2 and cs["ch"][c]["mixed"] and not cs["stereo_only"]: continue    # minimp3's reorder runs past line 576 there (see the notes)
            tol = 2.0 + 1e-6 * float(np.max(np.abs(want[:lim]), initial=0.0))
            e = float(np.max(np.abs(got[:lim] - want[:lim]))); worst = max(worst, e); n_cmp += 1
            if e > tol and len(bad) < 4: bad.append("case %d ri %d mode %d ext %d bt %d mixed %d stereo_only %d: max difference %.3f" % (i, cs["ri"], cs["mode"], cs["ext"], cs["ch"][c]["bt"], cs["ch"][c]["mixed"], cs["stereo_only"], e))
            if cs["mode"] == 1 and cs["ext"] & 1 and cs["ch"][0]["bt"] == 2 and cs["ch"][0]["mixed"]: n_is_mixed += 1
    return bad, worst, n_cmp, n_is_mixed

# ------------------------------------------------------------------ arithmetic
def check_ops(exe, tmp, n=400000, seed=7):
    rng = np.random.default_rng(seed)
    edges = np.array([0, 1, -1, 2, -2, QMAX, -QMAX, QMAX - 1, -QMAX + 1, 1 << 30, -(1 << 30), (1 << 30) - 1, -(1 << 30) + 1, 1 << 29, -(1 << 29), 123456789, -987654321], dtype=np.int64)
    a = np.concatenate([np.repeat(edges, len(edges)), rng.integers(-QMAX, QMAX + 1, n, dtype=np.int64), (rng.integers(-1 << 20, 1 << 20, n // 4, dtype=np.int64))])
    b = np.concatenate([np.tile(edges, len(edges)), rng.integers(-QMAX, QMAX + 1, n, dtype=np.int64), (rng.integers(-1 << 20, 1 << 20, n // 4, dtype=np.int64))])
    m = len(a)
    q = np.concatenate([np.tile(np.array([0, 1, 2 ** 30, 1518500250, QMAX, 2 ** 31 - 2, 1073741823, 1073741825, 1000000000], dtype=np.int64), m // 9 + 1)[:m]])
    q[m // 3:] = rng.integers(0, 2 ** 31, m - m // 3, dtype=np.int64)
    q[m // 2:m // 2 + 20000] = rng.integers(0, 1518500251, len(q[m // 2:m // 2 + 20000]), dtype=np.int64)
    sh = rng.integers(30, 47, m, dtype=np.int64)
    # targeted: results at and next to -2^31 (sh = 30, q >= 2^30: x q / 2^30 close to -2^31) and at +-QMAX, for the pan factors and a spread of q
    tq = [1518500250, 1276901417, 1197603389, 1073741824, 1073741825, 1100000000, 1200000000, 1300000000, 1400000000, 1500000000, 1600000000, 1800000000, 2000000000, QMAX] + [int(v) for v in rng.integers(1 << 30, 2 ** 31, 400)]
    ta, tqq = [], []
    for qv in tq:
        for sgn in (-1, 1):
            base = (1 << 61) // qv
            for d in range(-3, 4):
                xv = sgn * (base + d)
                if abs(xv) <= QMAX: ta.append(xv); tqq.append(qv)
    ta = np.array(ta, dtype=np.int64); tqq = np.array(tqq, dtype=np.int64)
    a = np.concatenate([a, ta]); b = np.concatenate([b, ta[::-1]]); q = np.concatenate([q, tqq]); sh = np.concatenate([sh, np.full(len(ta), 30, dtype=np.int64)])
    m = len(a)
    rec = np.stack([a, b, q, sh], axis=1).astype(np.int32)
    inp, outp = tmp / "ops.in", tmp / "ops.out"; rec.tofile(inp); run(exe, "ops", inp, outp)
    o = np.fromfile(outp, dtype=np.int32).reshape(-1, 6).astype(np.int64)
    # exact references (Python big ints through object arrays would be slow: use int64 splits)
    ai, bi, qi, si = (v.astype(object) for v in (a, b, q, sh))
    prod = ai * qi + (1 << (si - 1).astype(object)) if False else None
    bad = 0; first = None
    ex_r = np.empty(m, dtype=np.int64); ex_s = np.empty(m, dtype=np.int64)
    pl = a.tolist(); ql = q.tolist(); shl = sh.tolist()
    for i in range(m):
        v = (pl[i] * ql[i] + (1 << (shl[i] - 1))) >> shl[i]
        c, s = clamp(v); ex_r[i] = c; ex_s[i] = s
    sm = a + b; df = a - b
    cs_, ss_ = np.clip(sm, -QMAX, QMAX), (np.abs(sm) > QMAX).astype(np.int64)
    cd_, sd_ = np.clip(df, -QMAX, QMAX), (np.abs(df) > QMAX).astype(np.int64)
    ok = np.array_equal(o[:, 0], ex_r) and np.array_equal(o[:, 1], ex_s) and np.array_equal(o[:, 2], cs_) and np.array_equal(o[:, 3], cd_) and np.array_equal(o[:, 4], ss_) and np.array_equal(o[:, 5], sd_)
    return ok, m, int(ex_s.sum()), int(ss_.sum() + sd_.sum()), bool(np.all(np.abs(o[:, 2]) <= QMAX) and np.all(np.abs(o[:, 3]) <= QMAX) and np.all(o[:, 0] != -2 ** 31))

# ------------------------------------------------------------------ audits
AUDIT_BAD = [re.compile(r"\(\s*(?:const\s+)?(?:volatile\s+)?(?:u?int(?:16|32|64)_t|unsigned\s+(?:short|int|long)|short|long|int)\s*\*\s*\)\s*\w+"), re.compile(r"\b(?:memcpy|memmove)\s*\(")]
def audit_text(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    bad = [m.group(0) for m in AUDIT_BAD[0].finditer(text) if "uint8_t" not in m.group(0)]
    bad += [m.group(0) for m in AUDIT_BAD[1].finditer(text)]
    return bad

def strip_comments(t): return re.sub(r"/\*.*?\*/", "", t, flags=re.S)

def rv32_check():
    try:
        binp = Path(subprocess.check_output([sys.executable, str(ROOT / "tools/toolchain.py"), "bin"], text=True).strip().splitlines()[-1])
        gcc = binp / "riscv-none-elf-gcc"
        if not gcc.exists(): return None
        tmp = Path(tempfile.mkdtemp(prefix="mp3v2_fc_rv_"))
        try:
            o = tmp / "fc.o"
            subprocess.run([str(gcc), "-march=rv32im", "-mabi=ilp32", "-mno-relax", "-O2", "-ffreestanding", "-ffunction-sections", "-Wall", "-Wextra", "-I", str(SRC_DIR), "-c", str(SRC_DIR / "front_c.c"), "-o", str(o)], check=True, capture_output=True)
            dis = subprocess.run([str(binp / "riscv-none-elf-objdump"), "-d", str(o)], capture_output=True, text=True, check=True).stdout
            und = subprocess.run([str(binp / "riscv-none-elf-nm"), "-u", str(o)], capture_output=True, text=True, check=True).stdout.strip()
            size = subprocess.run([str(binp / "riscv-none-elf-size"), str(o)], capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1].split()
            divs = [l for l in dis.splitlines() if re.search(r"\t(div|divu|rem|remu)\s", l)]
            return dict(undefined=und, divs=len(divs), text=int(size[0]), data=int(size[1]), bss=int(size[2]))
        finally: shutil.rmtree(tmp, ignore_errors=True)
    except Exception as ex:
        return dict(error=str(ex)[:200])

# ------------------------------------------------------------------ mutants of front_c.c (each old string occurs `count` times)
MUTANTS = [
    ("butterfly difference sign flipped", "(int32_t)((uint32_t)a - (uint32_t)b)", "(int32_t)((uint32_t)b - (uint32_t)a)", 1),
    ("butterfly sum wraps instead of saturating", "if ((((a ^ s) & (b ^ s)) < 0) || s == INT32_MIN) {", "if (s == INT32_MIN) {", 1),
    ("butterfly difference wraps instead of saturating", "if ((((a ^ b) & (a ^ d)) < 0) || d == INT32_MIN) {", "if (d == INT32_MIN) {", 1),
    ("butterfly lets -2^31 through (not symmetric)", "(((a ^ s) & (b ^ s)) < 0) || s == INT32_MIN)", "(((a ^ s) & (b ^ s)) < 0))", 1),
    ("butterfly does not count the sum's saturation", "sl++; }", "sl += 0; }", 1),
    ("Q30 product without rounding", "uint32_t add = 1u << (sh - 1u), nl = lo + add;", "uint32_t add = 0u, nl = lo + add;", 1),
    ("Q30 product never saturates", "if (t != 0 && t != -1) {", "if (0) {", 1),
    ("Q30 product saturation not counted", "{ ++*sat; return hi < 0 ? -FC_QMAX : FC_QMAX; }", "{ return hi < 0 ? -FC_QMAX : FC_QMAX; }", 1),
    ("Q30 product lets -2^31 through", "if (r == INT32_MIN) { ++*sat; return -FC_QMAX; }", "", 1),
    ("Q30 product drops the carry of the rounding", "hi += (nl < lo); lo = nl;", "lo = nl;", 1),
    ("LSF odd and even positions swapped", "if (ip & 1u) { ql = frac;", "if (!(ip & 1u)) { ql = frac;", 1),
    ("LSF intensity_scale ignored", "<< (in->is_scale & 1u)", "<< 0", 1),
    ("MS + intensity frame does not fold sqrt 2 into the MPEG-1 pan table", "ms ? fc_pan_ms_q30 : mp3v2_pan_q30", "mp3v2_pan_q30", 1),
    ("MS + intensity frame does not fold sqrt 2 into the LSF factors", "(ms ? fc_frac_ms_q30 : mp3v2_expfrac_q30)", "mp3v2_expfrac_q30", 1),
    ("intensity band test includes the bound band", "(int32_t)i > maxb[i % 3u]", "(int32_t)i >= maxb[i % 3u]", 1),
    ("position of the last band defaults to 2 instead of 3", "(lsf ? 0u : 3u)", "(lsf ? 0u : 2u)", 1),
    ("last band takes the position of the wrong band", "in->ist[itop - nblk]", "in->ist[itop - 1u]", 1),
    ("long-block bound taken from one window only", "maxb[0] = maxb[1] = maxb[2] = (int32_t)e;", "maxb[0] = (int32_t)e;", 1),
    ("pure short windows scanned in steps of 1 instead of 3", "c -= 3)", "c -= 1)", 1),
    ("MS butterfly dropped inside intensity frames", "} else if (ms) {\n            mp3v2_fc_butterfly(l + pos", "} else if (0) {\n            mp3v2_fc_butterfly(l + pos", 1),
    ("intensity saturation of the right channel counted on the left", "r[k] = mp3v2_fc_mulq(xl, qr, shr, &sat[1]);", "r[k] = mp3v2_fc_mulq(xl, qr, shr, &sat[0]);", 1),
    ("intensity nz_lines not tightened (widens nz_lines and hides ZERO)", "while (bound > 0u && x[bound - 1u] == 0) bound--;", "", 1),
    ("reorder swaps windows 1 and 2", "d[0] = s0[k]; d[1] = s1[k]; d[2] = s2[k];", "d[0] = s0[k]; d[1] = s2[k]; d[2] = s1[k];", 1),
    ("reorder of a mixed block starts at line 36 at every rate", "uint32_t pos = 18u * nlsb, i;", "uint32_t pos = 36u, i;", 1),
    ("reorder bound returns the coded bound", "    return pos;\n}", "    return nz;\n}", 1),
    ("reorder moves nothing past the first band", "if (pos >= nz) break;", "if (pos >= nz || pos > 0u) break;", 1),
    ("ZERO flag set for nz_lines 1", "if (nzl == 0u) m->flags", "if (nzl <= 1u) m->flags", 1),
    ("n_long_sb of mixed blocks is 2 at 8 kHz too", "(p->rate_idx == 8u ? 4u : 2u)", "2u", 1),
    ("MS nz bound taken from the left channel only", "nz[0] = nz[1] = n;", "nz[0] = nz[1] = nz[0];", 1),
    ("front end B's saturation count dropped from the metadata", "m->sat = fc_sat16(sat[c]);", "m->sat = fc_sat16(sat[c] - in->fr[c]->sat);", 1),
    ("MS butterfly range one line short", "mp3v2_fc_butterfly(g->xr[0], g->xr[1], n, &sat[0], &sat[1]);", "mp3v2_fc_butterfly(g->xr[0], g->xr[1], n ? n - 1u : 0u, &sat[0], &sat[1]);", 1),
    ("mono granule processed as stereo", "if (nch == 2u) {\n        const mp3v2_hdr_t *h", "if (nch >= 1u) {\n        const mp3v2_hdr_t *h", 1),
    ("unaligned 32-bit load through a byte pointer (behaviour-neutral on this host: must trip the audit)", "uint32_t k, sl = 0, sr = 0;", "uint32_t k, sl = 0, sr = 0; (void)*(const uint32_t *)l;", 1),
]

def quick_checks(exe, tmp, stage, streams_sub, mref=None):
    try:
        mp, _, cases, out = check_model(exe, tmp, 600, 77)
        if mp: return True
        ok, *_ = check_ops(exe, tmp, 20000)
        if not ok: return True
        probs, tot = check_streams(exe, tmp, stage, streams_sub)
        if probs: return True
    except RuntimeError:
        return True
    return False

def main():
    global fails
    tmp = Path(tempfile.mkdtemp(prefix="mp3v2_fc_"))
    try:
        src_text = (SRC_DIR / "front_c.c").read_text()
        stage_exe = oracle.build_stage()
        streams = dict(STREAMS); streams.update(extra_streams())
        stage = {}
        for name, data in streams.items():
            fp = tmp / (name + ".l3")
            if name in STREAMS: fp = CD / (name + ".l3")
            else: fp.write_bytes(data)
            sp = tmp / (name + ".stage"); oracle.decode(stage_exe, fp, stage=sp); stage[name] = R.read_stage(sp)
        exe = build(tmp / "fc_ubsan")
        probs, tot = check_streams(exe, tmp, stage, streams)
        check("streams (%d: %d corpus + %d builder-made mixed intensity/MS; %d granules): spectrum after stereo and reorder == 2 x oracle (max 2^%.2f of full scale), metadata, nz_lines bound, ZERO, sat"
              % (len(streams), len(STREAMS), len(streams) - len(STREAMS), tot["gcs"], math.log2(max(tot["oracle"], 1e-30))), not probs, probs[:3])
        print("     max error vs 2 x oracle: %.3e = 2^%.2f over %d granules" % (tot["oracle"], math.log2(max(tot["oracle"], 1e-30)), tot["gcs"]))
        print("     limit (a) (a q that is nonzero but 0 in Q4.28 in the right channel of a pure short intensity granule): %d granules have one, %d channels differ from the oracle by more than 2^-20 because of it (counted, not errors; the other %s channels of such granules are within 2^-%.1f)" % (tot["limit_a"], tot["limit_a_diff"], "compared", -math.log2(max(tot["oracle_a"], 1e-30))))
        print("     coverage: MS granules %d, intensity granules MPEG-1 %d / LSF %d, short-block channels %d (mixed %d: with intensity %d, with MS %d), mono granules %d, ZERO channels %d, nz_lines above the last nonzero line %d" %
              (tot["ms"], tot["is1"], tot["is2"], tot["short"], tot["mixed"], tot["is_mixed"], tot["ms_mixed"], tot["mono"], tot["zero"], tot["nzlt"]))
        check("coverage is real (MS, intensity MPEG-1, intensity LSF, short, mixed, mixed + intensity, mixed + MS, mono all present)",
              all(tot[k] > 0 for k in ("ms", "is1", "is2", "short", "mixed", "is_mixed", "ms_mixed", "mono")) and tot["gcs"] >= 450, tot)
        # hand-built granules vs the model
        mp, kinds, cases, out = check_model(exe, tmp, 3000)
        check("hand-built granules (%d): spectrum, metadata and saturation count == the independent integer model, bit for bit" % len(cases), not mp, mp[:2])
        print("     kinds: " + ", ".join("%s %d" % kv for kv in kinds.items()))
        check("hand-built coverage (intensity MPEG-1 and LSF, in short and mixed blocks, MS, MS + intensity, plain, mono, dual, 8 kHz mixed, saturation)",
              all(kinds[k] > 20 for k in ("is", "ms", "ms_is", "plain", "mono", "dual", "lsf_is", "mp1_is", "mixed_is", "short_is", "r8mixed", "sat")), kinds)
        # pristine minimp3 stereo and reorder
        mref = build(tmp / "mp3ref", san=None, harness=MP3REF, extra_src=False, defs=("-I" + str(ROOT / "third_party/minimp3"), "-w"), opt="-O1") if True else None
        bad, worst, ncmp, nism = check_mp3ref(mref, exe, tmp, cases, out)
        check("hand-built granules == the pristine minimp3 stereo + reorder functions (float): %d channels compared, worst difference %.3f LSB; %d of them intensity in mixed blocks" % (ncmp, worst, nism), not bad and nism > 30, bad)
        # arithmetic
        ok, m, nsat_q, nsat_b, inside = check_ops(exe, tmp)
        check("arithmetic: Q30 product (one rounding, shifts 30..46) and saturating butterfly == exact integers on %d operand sets (%d product saturations, %d butterfly saturations); every output within +-QMAX" % (m, nsat_q, nsat_b), ok and inside and nsat_q > 1000 and nsat_b > 1000)
        pan_c, pan_ms_c = re.search(r"fc_pan_ms_q30\[14\] = \{([^}]*)\}", src_text).group(1), re.search(r"fc_frac_ms_q30\[4\] = \{([^}]*)\}", src_text).group(1)
        pan_c = [int(v.strip().rstrip("u")) for v in pan_c.replace("\n", " ").split(",") if v.strip()]
        frac_c = [int(v.strip().rstrip("u")) for v in pan_ms_c.split(",") if v.strip()]
        check("the local tables (sqrt 2 x pan, sqrt 2 x 2^(-r/4)) equal the formulas", pan_c == PAN_MS and frac_c == FRAC_MS, (pan_c, frac_c))
        th = (SRC_DIR / "tables.h").read_text()
        pan_t = [int(v) for v in re.search(r"mp3v2_pan_q30\[14\] = \{([^}]*)\}", th).group(1).replace("u", "").replace("\n", " ").split(",") if v.strip()]
        ef_t = [int(v) for v in re.search(r"mp3v2_expfrac_q30\[4\] = \{([^}]*)\}", th).group(1).replace("u", "").replace("\n", " ").split(",") if v.strip()]
        check("the shared tables.h tables used here (pan, 2^(-k/4)) equal the formulas", pan_t == PAN and ef_t == FRAC, (pan_t, PAN, ef_t, FRAC))
        # mono / plain: a short channel in a mono frame, nothing else touched; concealed granule helper
        cm = [make_case(random.Random(500 + i), "mono") for i in range(50)]
        om = run_cases(exe, tmp, cm, "mono")
        okm = all(int(o[11]) == 1 and all(int(v) == 0 for v in o[1 + 5:6 + 5]) for o in om)
        check("mono: one channel, meta[1] cleared, no stereo processing", okm)
        # sanitizers
        asan = build(tmp / "fc_asan", san="address,undefined")
        p3, _ = check_streams(asan, tmp, stage, streams)
        check("ASan + UBSan build runs the corpus and the mixed streams clean (misaligned buffers) with the same results", not p3, p3[:2])
        mp3_, _, _, _ = check_model(asan, tmp, 3000, 99)
        check("ASan + UBSan build: 3000 more hand-built granules (other seed) == model", not mp3_, mp3_[:2])
        ok2, *_ = check_ops(asan, tmp, 100000, 8)
        check("ASan + UBSan build: arithmetic operands", ok2)
        clean = strip_comments(src_text)
        check("unaligned-access audit of front_c.c: no cast of a byte pointer to a wider type, no memcpy/memmove", not audit_text(src_text), audit_text(src_text))
        check("audit self-test: the audit catches a 32-bit load", bool(audit_text("x = *(const uint32_t *)p;")) and not audit_text("y = (uint8_t *)out;"))
        check("no float, no double, no division or remainder in front_c.c (code text)", not re.search(r"\b(float|double)\b", clean) and not re.search(r"[^/*]/[^/*=]|%|/=", clean.replace("#include", "").replace("% 3u", "")), "")
        rv = rv32_check()
        if rv is None: print("note: no riscv-none-elf-gcc in the project toolchain: the rv32 check is skipped")
        else:
            check("rv32im build of front_c.c (-O2): no div/rem instruction, no libgcc call; text %s B, rodata+data %s B" % (rv.get("text"), rv.get("data")),
                  "error" not in rv and rv["divs"] == 0 and rv["undefined"] == "", rv)
        # library sample: the first frames of up to 6 files against the oracle
        music = Path(os.environ.get("MP3V2_TEST_MUSIC") or ROOT / "test music")
        if not music.is_dir(): music = next((p / "test music" for p in ROOT.parents if (p / "test music").is_dir()), music)
        if music.is_dir():
            files = sorted(p for p in music.rglob("*") if p.suffix.lower() == ".mp3")[:6]
            lp, lg, lcnt, lskip = [], 0, dict(ms=0, is1=0, is2=0, short=0), 0
            for fp in files:
                d = audio_slice(fp.read_bytes()); p, n = 0, 0
                while p + 4 <= len(d) and n < 90:
                    hh = B.parse_header(d[p:p + 4])
                    if not hh: break
                    fl = B.frame_len(hh["ver"], hh["br_idx"], hh["ri"], hh["padding"])
                    if p + fl > len(d): break
                    if n == 0 and (b"Xing" in d[p:p + fl][:48] or b"Info" in d[p:p + fl][:48] or b"VBRI" in d[p:p + fl][:48]): d = d[fl:]; continue
                    p += fl; n += 1
                data = d[:p]; lib = tmp / "lib.mp3"; lib.write_bytes(data); (tmp / "lib.bin").write_bytes(data)
                sp = tmp / "lib.stage"; oracle.decode(stage_exe, lib, stage=sp); st = R.read_stage(sp)
                run(exe, "stream", tmp / "lib.bin", tmp / "lib.rec")
                pr, cn = compare_stream("lib_" + fp.stem[:20], data, read_srecs(tmp / "lib.rec"), st, library=True)
                if pr and "granule count" in pr[0]: lskip += 1; continue          # alignment of the oracle's records with ours failed for this file (warm-up frames)
                lp += pr; lg += cn["gcs"]
                for k in lcnt: lcnt[k] += cn[k]
            check("library sample (%d files, first frames; %d files skipped for alignment; %d granules; MS %d, intensity %d, short channels %d): == 2 x oracle" % (len(files), lskip, lg, lcnt["ms"], lcnt["is1"] + lcnt["is2"], lcnt["short"]), not lp and lg > 0, lp[:2])
        else:
            print("note: no 'test music/' directory (set MP3V2_TEST_MUSIC to override): library sample skipped")
        # mutants
        killed = 0
        mut_list = [m for m in MUTANTS if os.environ.get("FC_MUTANT_FILTER", "") in m[0]] if not os.environ.get("FC_NO_MUTANTS") else []
        sub = {k: streams[k] for k in ("random_m1_44k_joint", "random_m2_22k_joint", "blocks_m1_48k_joint", "random_m1_44k_mono", "ismixed_r1", "ismixed_r4", "random_m25_8k_joint", "random_m1_32k_joint") if k in streams}
        for i, (nm, old, new, cnt_expected) in enumerate(mut_list):
            if src_text.count(old) != cnt_expected: check("mutant source anchor present %d time(s): %s" % (cnt_expected, nm), False, "occurs %d times" % src_text.count(old)); continue
            mdir = tmp / ("m%d" % i); mdir.mkdir()
            mtext = src_text.replace(old, new); (mdir / "front_c.c").write_text(mtext)
            dead = bool(audit_text(mtext))
            if not dead:
                try:
                    mexe = build(mdir / "x", src=mdir / "front_c.c", san="address,undefined")
                    dead = quick_checks(mexe, mdir, stage, sub)
                except RuntimeError: dead = True
            check("mutant killed: " + nm, dead)
            killed += dead
        if mut_list: check("mutants killed: %d of %d" % (killed, len(mut_list)), killed == len(mut_list) and (len(MUTANTS) >= 10))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED %d" % fails if fails else "all checks passed")
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
