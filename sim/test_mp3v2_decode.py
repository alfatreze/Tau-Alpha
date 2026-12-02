#!/usr/bin/env python3
"""Mera WP-18: the whole decoder (fw2/decode/mp3v2/mp3v2_decode.c, the granule loop) against the contract rules assigned to WP-18
(docs/features/MP3_V2_CONTRACT.md: M-101, M-103, M-201..M-207, M-305, M-307, M-308, M-314, M-403..M-406, M-601..M-603, M-1001, M-1006).

Driver: tools/mp3v2/decode_check.py (host harness tools/mp3v2/decode_harness.c over the register-level unit model; rv32 harness tools/mp3v2/decode_rv32.c on the
project's RV32IM simulator). The float64 reference is the float oracle's stage dump (minimp3) through tools/mp3v2/ref_backend.py.

  * accuracy: every WP-08 corpus stream frame by frame against the float64 reference, wide domain <= 0.0156 LSB, 16-bit within 1 LSB; a library sample (skipped
    when "test music/" is absent);
  * crafted corruptions of corpus streams (side information, scale factors, Huffman area, main data, a tool compiled out, region counts past the table): reason,
    counters, the zero-spectrum path against the reference with those granules zeroed, the reservoir restart and the WARMUP that follows, positions, exactness after;
  * reset, init, snapshot, call trace, canary, DISCONT, pre-gain flag, BAD_ARG, DROPPED, the 8 kHz mixed counter, pre-roll formula and seek landing, Helix pairs;
  * ASan + UBSan over the corpus and the corruptions; no .data/.bss in the decoder objects; host = rv32 (push checksum, statuses, flags, stats); golden hashes;
  * rv32 instructions per call (corpus) reported against the plan's gates (a missed gate is printed "GATE MISSED", never relaxed: owner items);
  * MUTANTS of mp3v2_decode.c and front_b.c: each must make a rule check fail (red), the real source passes them all (green).
MERA_DEC_NO_MUTANTS=1 skips the mutants. Exit 1 on any failure."""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"):
    sys.path.insert(0, str(ROOT / d))
os.environ.setdefault("SDKROOT", "/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk")
import decode_check as D
import stream_builder as SB

OK_, WARM, CONC, DROP = 0, 1, 2, 3
R_SIDE, R_SCF, R_HUFF, R_TOOL, R_MAIN = 1, 2, 3, 4, 5
GATE_WIDE = 0.0156
fails = 0
quiet = False


def check(name, ok, detail=""):
    global fails
    if not quiet: print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:600]))
    if not ok: fails += 1
    return ok


def note(s):
    if not quiet: print(s)


# ------------------------------------------------------------------ stream helpers
def frames_of(d):
    """(pos, len, hdr) of every frame after the container, as the walker finds them in builder streams"""
    a, b = SB.skip_container(d)
    out, p = [], a
    while p + 4 <= b:
        h = SB.parse_header(d[p:p + 4])
        if not h: p += 1; continue
        n = SB.frame_len(h["ver"], h["br_idx"], h["ri"], h["padding"])
        if p + n > b: break
        out.append((p, n, h)); p += n
    return out


def nch_of(h): return 1 if h["mode"] == 3 else 2
def payload_bytes(f): p, n, h = f; return n - 4 - (2 if h["crc"] else 0) - SB.si_size(h["ver"], nch_of(h))


def side_of(d, f):
    p, n, h = f
    off = p + 4 + (2 if h["crc"] else 0)
    return off, SB.parse_side_info(h["ver"], nch_of(h), d[off:off + SB.si_size(h["ver"], nch_of(h))])


def with_side(d, f, fn):
    """d with frame f's side information rewritten by fn(mdb, scfsi, sides) -> (mdb, scfsi, sides)"""
    p, n, h = f
    off, (mdb, scfsi, sides) = side_of(d, f)
    mdb, scfsi, sides = fn(mdb, scfsi, sides)
    si = SB.write_side_info(h["ver"], nch_of(h), mdb, scfsi, sides)
    return d[:off] + si + d[off + len(si):]


def scf_bits(h, sd, c, g, scfsi):
    ist = 1 if (h["ver"] != 1 and h["mode"] == 1 and h["mode_ext"] & 1 and c == 1) else 0
    counts, slens, _ = SB.scf_layout(h["ver"], sd["bt"], sd["mixed"], sd["sfc"], ist)
    bits = 0
    for i in range(4):
        if h["ver"] == 1 and g == 1 and sd["bt"] != 2 and scfsi[c] & (8 >> i): continue
        bits += counts[i] * slens[i]
    return bits


def pcm_offsets(rec):
    """sample offset (int16 units) of each recorded frame's PCM"""
    offs, o = {}, 0
    for r in rec:
        offs[int(r[0])] = o
        if r[1] in (OK_, WARM, CONC): o += int(r[7]) * int(r[6])
    return offs, o


def rec_status(rec): return {int(r[0]): int(r[1]) for r in rec}


# ------------------------------------------------------------------ the reference with zeroed granules (M-305: the zero-spectrum path)
def wide_vs_ref(pre, ref):
    import ref_backend as R
    return R.compare_domains(ref, pre=pre, q16=np.clip(np.floor(pre + 0.5), -32768, 32767).astype(np.int16))["wide"]["max"]


def zero_ref_max(exe, clean_path, data, zero, frames):
    """as above, through ref_backend.compare_domains (the same domains as the corpus comparison)"""
    import ref_backend as R
    gr, dec, _ = D.oracle_frames(clean_path)
    res = D.run(exe, data, outputs=("pcm", "rec", "wide"))
    rec, wide = res["rec"], res["wide"]
    if len(dec) != len(rec): return "frame count differs"
    b = R.Backend(spec_scale=R.MINIMP3_SPEC_UNIT)
    gi, slot, pres, refs = 0, 0, [], []
    for f in range(len(rec)):
        st_, ch, spf = rec[f, 1], rec[f, 6], rec[f, 7]
        ngr, n = spf // 576, rec[f, 1] in (OK_, WARM, CONC)
        if dec[f]:
            for g in range(ngr):
                G = gr[gi]; gi += 1
                if G["qmf_zero"]: b.hist[:] = 0
                cols = []
                for c, chd in enumerate(G["ch"]):
                    if chd["ovz"]: b.overlap[c] = 0
                    spec = np.zeros(len(chd["spec"])) if (f in zero and g >= zero[f]) else chd["spec"]
                    cols.append(b.synth(c, b.imdct_granule(c, chd["bt"], chd["nlb"], spec, chd["sfb"], chd["nls"], chd["nss"])))
                if n and f in frames:
                    refs.append(np.stack(cols, axis=1))
                    pres.append(np.transpose(wide[slot + 18 * g: slot + 18 * (g + 1)], (0, 2, 1)).reshape(-1, 2)[:, :ch])
        slot += 18 * ngr if n else 0
    if not refs: return "nothing compared"
    return wide_vs_ref(np.concatenate(pres), np.concatenate(refs))


# ------------------------------------------------------------------ the corruption suite (M-305, M-306 reasons, M-307, M-405)
def pick_frame(d, fl, want):
    """the first frame index >= 3 (and before the last 3) whose side information satisfies want(h, mdb, scfsi, sides)"""
    for k in range(3, len(fl) - 3):
        _, (mdb, scfsi, sides) = side_of(d, fl[k])
        if want(fl[k][2], mdb, scfsi, sides): return k
    return None


def corruptions():
    """(name, reason, granule that fails: 0 or 'last', want, edit)"""
    def last(sides): return sides[-1][-1]
    def bv289(mdb, scfsi, sides): sides[0][0]["bv"] = 289; return mdb, scfsi, sides
    def scf_cut(h):
        def e(mdb, scfsi, sides):
            g, c = len(sides) - 1, len(sides[-1]) - 1
            sides[g][c]["part23"] = scf_bits(h, sides[g][c], c, g, scfsi) - 1; return mdb, scfsi, sides
        return e
    def huff_cut(h, g, c):
        def e(mdb, scfsi, sides):
            gg, cc = g % len(sides), c % len(sides[0])
            sides[gg][cc]["part23"] = scf_bits(h, sides[gg][cc], cc, gg, scfsi) + 1; return mdb, scfsi, sides
        return e
    def main_big(mdb, scfsi, sides): last(sides)["part23"] = 4095; return mdb, scfsi, sides
    return [
        ("side info big_values 289", R_SIDE, lambda h, s: 0, lambda h, m, sc, s: True, lambda h: bv289),
        ("scale factors past part2_3_length (last granule-channel)", R_SCF, lambda h, s: len(s) - 1,
         lambda h, m, sc, s: scf_bits(h, s[-1][-1], len(s[-1]) - 1, len(s) - 1, sc) > 1, scf_cut),
        ("Huffman past part2_3_length (granule 0)", R_HUFF, lambda h, s: 0, lambda h, m, sc, s: s[0][0]["bv"] > 4 and s[0][0]["bt"] == 0, lambda h: huff_cut(h, 0, 0)),
        ("Huffman past part2_3_length (last granule)", R_HUFF, lambda h, s: len(s) - 1, lambda h, m, sc, s: s[-1][-1]["bv"] > 4 and s[-1][-1]["bt"] == 0,
         lambda h: huff_cut(h, -1, -1)),
        ("part2_3_length beyond the main data", R_MAIN, lambda h, s: 0, lambda h, m, sc, s: True, lambda h: main_big),
    ]


CORRUPT_STREAMS = ["random_m1_44k_joint", "random_m1_44k_mono", "random_m2_22k_joint", "reservoir_m1_44k_joint", "reservoir_m2_22k_stereo", "deep_m1_44k_32", "deep_m2_22k_16"]
_DEEP = {}


def stream_path(name):
    """a corpus stream, or a deep-reservoir stream of the WP-11 edge test (main_data_begin at its maximum: a concealment is followed by WARMUP frames)"""
    if not name.startswith("deep_"): return D.CORPUS / (name + ".l3")
    if name not in _DEEP:
        import test_mp3_driver_edge as E
        td = Path(tempfile.mkdtemp(prefix="meradeep"))
        args = {"deep_m1_44k_32": (0, 1, 1), "deep_m2_22k_16": (3, 1, 2)}[name]
        p = td / (name + ".mp3"); p.write_bytes(bytes(E.deep_stream(*args))); _DEEP[name] = p
    return _DEEP[name]


def run_corruption(exe, name, cname, reason, gfail_of, want, edit, tmp, ref=True, out=None):
    path = stream_path(name)
    d = path.read_bytes()
    fl = frames_of(d)
    k = pick_frame(d, fl, lambda h, m, sc, s: want(h, m, sc, s))
    if k is None: note("     (no frame for '%s' in %s)" % (cname, name)); return None
    h = fl[k][2]
    _, (mdb, scfsi, sides) = side_of(d, fl[k])
    gfail = gfail_of(h, sides)
    bad = with_side(d, fl[k], edit(h))
    clean = D.run(exe, path, outputs=("pcm", "rec"))
    r = D.run(exe, bad, outputs=("pcm", "rec"))
    rc, rb = clean["rec"], r["rec"]
    tag = "%s / %s:" % (name, cname)
    ks = rec_status(rb)
    ok = check("M-305/M-306 %s frame %d CONCEALED with reason %d" % (tag, k, reason), ks.get(k) == CONC and rb[k, 4] == reason and (rb[k, 2] & D.F_CONCEALED),
               (ks.get(k), rb[k, 4] if k < len(rb) else None))
    check("M-306 %s stats.concealed 1, last_conceal %d" % (tag, reason), r["stats"]["concealed"] == 1 and r["stats"]["last_conceal"] == reason, r["stats"])
    check("M-403/M-405 %s pairs and frames unchanged (one frame in, spf out)" % tag, r["pairs"] == clean["pairs"] and len(rb) == len(rc), (r["pairs"], clean["pairs"]))
    oc, _ = pcm_offsets(rc); ob, _ = pcm_offsets(rb)
    check("M-305 %s PCM before the concealed frame unchanged" % tag, np.array_equal(r["pcm"][:ob[k]], clean["pcm"][:oc[k]]))
    # M-307 / M-304: after the restart point the frames are WARMUP exactly while main_data_begin exceeds the bytes received since it
    R_ = 511 if h["ver"] == 1 else 255
    avail, j, rule_ok, detail = payload_bytes(fl[k]), k + 1, True, []
    while j < len(fl):
        _, (mj, _, _) = side_of(d, fl[j])
        exp = WARM if mj > min(avail, R_) else OK_
        if ks.get(j) != exp: rule_ok = False; detail.append((j, mj, avail, ks.get(j)))
        if exp == OK_: break
        avail += payload_bytes(fl[j]); j += 1
    jok = j
    check("M-307 %s reservoir restarted at the concealed frame: WARMUP exactly while main_data_begin > bytes since (then OK at frame %d)" % (tag, jok), rule_ok, detail)
    # M-405 / M-601: content returns exactly once the overlap and the unit history are clean again
    lsf = h["ver"] != 1
    e = jok + (2 if lsf else 1)
    if e < len(fl):
        check("M-405 %s PCM from frame %d on equals the clean decode" % (tag, e), np.array_equal(r["pcm"][ob[e]:], clean["pcm"][oc[e]:]))
    if ref:
        zero = {k: gfail}
        for f_ in range(k + 1, jok): zero[f_] = 0
        w = zero_ref_max(exe, path, bad, zero, set(range(max(0, k - 1), min(len(fl), e + 1))))
        check("M-305 %s concealed and warm-up granules are the zero-spectrum path (wide %s LSB vs the reference with them zeroed, gate %.4f)" % (tag, w if isinstance(w, str) else "%.4f" % w, GATE_WIDE),
              not isinstance(w, str) and w <= GATE_WIDE, w)
    if out is not None: out.append(dict(stream=name, kind=cname, frame=k, gfail=gfail, ok_at=jok, data=bad))
    return ok


# ------------------------------------------------------------------ the suites
def suite_accuracy(exe, files=None):
    rs = {f.name: D.compare_stream(exe, f) for f in (files or D.corpus_files())}
    a = D.aggregate(rs)
    check("accuracy: corpus frame-aligned with the reference (%d streams, %d frames compared)" % (a["files"], a["compared"]), a["aligned"] and a["compared"] >= (150 if files is None else 40), a)
    check("accuracy: wide domain max %.5f LSB <= %.4f (worst %s)" % (a["wide_max"], GATE_WIDE, a["worst"]), a["wide_max"] <= GATE_WIDE, a)
    check("accuracy: 16-bit within 1 LSB (%d of %d samples at 1 LSB, %d beyond)" % (a["s16_one"], a["n"], a["s16_more"]), a["s16_more"] == 0, a)
    check("accuracy: 16-bit = the unit's rounding of the wide sums", a["s16_from_wide"], a)
    nok = sum(r.get("ours_not_ok_where_oracle_decoded", 0) for r in rs.values())
    check("accuracy: every frame the oracle decoded is OK here (corpus has no damage)", nok == 0, nok)
    return a


def suite_basic(exe):
    files = D.corpus_files()
    tot = dict(canary=0, consumed=0, pairs_bad=0, discont_bad=0, protocol=0, len_bad=0)
    for f in files:
        r = D.run(exe, f, outputs=("pcm", "rec"))
        rec = r["rec"]
        tot["canary"] += r["canary_bad"]; tot["consumed"] += r["consumed_bad"]; tot["protocol"] += r["protocol"]
        exp_pairs = int(sum(int(x[7]) for x in rec if x[1] in (OK_, WARM, CONC)))
        tot["pairs_bad"] += exp_pairs != r["pairs"] or r["frames_out"] != r["frames_found"]
        tot["len_bad"] += len(r["pcm"]) != int(sum(int(x[7]) * int(x[6]) for x in rec if x[1] in (OK_, WARM, CONC)))
        dis = [int(x[0]) for x in rec if x[2] & D.F_DISCONT]
        tot["discont_bad"] += dis != [0]
    check("M-202 nothing written past spf x ch (canary) over the corpus", tot["canary"] == 0, tot)
    check("M-207 every call consumes exactly one frame (fi.consumed = frame length; 0 for status < 0)", tot["consumed"] == 0, tot)
    check("M-206/M-403 pairs = spf x (OK + WARMUP + CONCEALED), one record per frame, no flush", tot["pairs_bad"] == 0 and tot["len_bad"] == 0, tot)
    check("M-205 DISCONT on the first frame after init and on no other (corpus)", tot["discont_bad"] == 0, tot)
    check("window-unit protocol clean (no push/go/read while busy)", tot["protocol"] == 0, tot)


def suite_sequence(exe):
    A, B = D.CORPUS / "random_m1_44k_joint.l3", D.CORPUS / "random_m2_22k_joint.l3"
    ra, rb = D.run(exe, A), D.run(exe, B)
    r2 = D.run(exe, A, args=["--second", B])
    check("M-203 a second stream after mp3v2_init equals the two decoded separately (PCM and records)",
          np.array_equal(r2["pcm"], np.concatenate([ra["pcm"], rb["pcm"]])) and np.array_equal(r2["rec"][:, 1:], np.concatenate([ra["rec"], rb["rec"]])[:, 1:]))
    for s in (A, D.CORPUS / "random_m1_44k_mono.l3", B, D.CORPUS / "blocks_m1_44k_stereo.l3"):
        for L in (3, 5):
            ri = D.run(exe, s, args=["--land", L])
            rr = D.run(exe, s, args=["--land", L, "--prefix", L], outputs=("pcm", "rec", "calls"))
            same = np.array_equal(ri["pcm"], rr["pcm"]) and np.array_equal(ri["rec"], rr["rec"])
            check("M-204 %s: reset after %d frames then decode = init then decode (PCM, statuses, flags)" % (s.stem, L), same)
            check("M-204 %s: reset keeps the stats (restarts %d, frames %d)" % (s.stem, rr["stats"]["restarts"], rr["stats"]["frames"]),
                  rr["stats"]["restarts"] == 1 and rr["stats"]["frames"] == ri["stats"]["frames"] + L, rr["stats"])
            check("M-205 %s: DISCONT on the first frame after the reset (land %d) only" % (s.stem, L), [int(x[0]) for x in rr["rec"] if x[2] & D.F_DISCONT] == [L])
            check("M-201 %s: call trace init, decode per frame, reset, decode per frame" % s.stem, re.fullmatch("ID{%d}RD+" % L, rr["calls"]) is not None, rr["calls"][:40])
    r = D.run(exe, A, args=["--pregain-at", 7, 16384], outputs=("pcm", "rec", "calls"))
    pg = [int(x[0]) for x in r["rec"] if x[2] & D.F_PG]
    check("M-201/M-503 pre-gain set between frames: PREGAIN_CHANGED on that frame only, counted per frame", pg == [7] and r["stats"]["pregain_frames"] == len(r["rec"]) - 7, (pg, r["stats"]["pregain_frames"]))
    check("M-201 call trace with a pre-gain change: I D.. P D..", re.fullmatch("ID{7}PD+", r["calls"]) is not None, r["calls"][:40])
    for s in (A, B, D.CORPUS / "reservoir_m1_44k_joint.l3", D.CORPUS / "random_m1_48k_mono.l3"):
        r = D.run(exe, s, args=["--snapshot", 6])
        check("M-103 %s: a byte copy of the state at another address decodes on identically (PCM and stats)" % s.stem, r["snap_equal"] == 1, r["snap_equal"])
    r = D.run(exe, A, args=["--badarg"])
    check("BAD_ARG: NULL state/input/pcm/info and an uninitialised state are refused", r["badarg_ok"] == 1)
    check("M-209 the unit self-test passes at init against the model", r["selftest_ok"] == 1)


def suite_dropped(exe):
    A = D.CORPUS / "random_m1_44k_joint.l3"
    c = D.run(exe, A); cu = D.run(exe, A, args=["--unconfirmed-last"])
    check("M-308 an unconfirmed last frame that decodes is OK (not dropped)", cu["stats"]["dropped"] == 0 and np.array_equal(c["pcm"], cu["pcm"]))
    done = set()
    for name in ("random_m1_44k_joint", "reservoir_m1_44k_joint", "random_m1_48k_joint", "random_m2_22k_joint", "blocks_m1_44k_stereo"):
        path = D.CORPUS / (name + ".l3"); d = path.read_bytes(); fl = frames_of(d); h = fl[-1][2]
        _, (m, sc, s) = side_of(d, fl[-1])
        for cname, reason, gf, want, edit in corruptions():
            if cname in done or not want(h, m, sc, s): continue
            done.add(cname)
            bad = with_side(d, fl[-1], edit(h))
            c = D.run(exe, path)
            r = D.run(exe, bad, args=["--unconfirmed-last"])
            last = r["rec"][-1]
            check("M-308 %s: unconfirmed last frame with '%s' (granule %d): DROPPED, consumed, no PCM, counted, reason %d" % (name, cname, gf(h, s), reason),
                  last[1] == DROP and last[3] == fl[-1][1] and r["pairs"] == c["pairs"] - (1152 if h["ver"] == 1 else 576) and r["stats"]["dropped"] == 1
                  and last[4] == reason and r["canary_bad"] == 0 and np.array_equal(r["pcm"], c["pcm"][:len(r["pcm"])]), last)
            rc = D.run(exe, bad)
            check("M-308 %s: the same frame without the flag is CONCEALED" % name, rc["rec"][-1][1] == CONC)
    check("M-308 every concealment kind tried on an unconfirmed last frame (%d of %d)" % (len(done), len(corruptions())), len(done) == len(corruptions()), sorted(done))


def suite_corruption(exe, sexe=None, quick=False):
    made = []
    streams = CORRUPT_STREAMS[:3] if quick else CORRUPT_STREAMS
    for name in streams:
        for cname, reason, gf, want, edit in corruptions():
            run_corruption(exe, name, cname, reason, gf, want, edit, None, ref=True, out=made)
    # region counts past the band table: clamped by front end A, counted, never concealed (M-306 corrected)
    for name in ("random_m1_44k_joint", "random_m2_22k_joint"):
        path = D.CORPUS / (name + ".l3"); d = path.read_bytes(); fl = frames_of(d)
        hit = next(((k, g, c) for k in range(1, len(fl) - 1) for g, row in enumerate(side_of(d, fl[k])[1][2]) for c, sd in enumerate(row) if sd["bt"] == 0), None)
        if hit is None: check("M-306 %s: a long-block granule to clamp" % name, False); continue
        k, g0, c0 = hit
        def e(mdb, scfsi, sides): sides[g0][c0]["r0"], sides[g0][c0]["r1"] = 15, 7; return mdb, scfsi, sides
        bad = with_side(d, fl[k], e)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "clamp.l3"; p.write_bytes(bad)
            cr = D.compare_stream(exe, p)
        st = cr.get("statuses", {})
        dom = cr.get("domains", {}).get("wide", {}).get("max", 99)
        clean = D.run(exe, path); r = D.run(exe, bad); oc, _ = pcm_offsets(clean["rec"]); ob, _ = pcm_offsets(r["rec"]); e = k + (3 if fl[k][2]["ver"] != 1 else 2)
        check("M-306 %s: region counts past the table (frame %d) are clamped, never concealed; the frames after it decode as before" % (name, k),
              set(st) <= {"OK"} and r["stats"]["concealed"] == 0 and np.array_equal(r["pcm"][ob[e]:], clean["pcm"][oc[e]:]), (cr.get("statuses"), r["stats"]["concealed"]))
        note("     note: on that frame minimp3 differs from v2 by %.2f LSB (wide): the standard leaves region ends past the table undefined; front A's clamp is D-C11/M-306" % dom)
    # a tool compiled out: intensity frames are CONCEALED with TOOL_OFF, the others decode
    texe = D.build(defines=["MP3V2_INTENSITY=0"], name="decode_harness_noint")
    for name in ("random_m1_44k_joint", "random_m2_22k_joint"):
        path = D.CORPUS / (name + ".l3"); d = path.read_bytes(); fl = frames_of(d)
        r = D.run(texe, path); ks = rec_status(r["rec"])
        is_f = {i for i, f in enumerate(fl) if f[2]["mode"] == 1 and f[2]["mode_ext"] & 1}
        conc = {int(x[0]) for x in r["rec"] if x[1] == CONC}
        reasons = {int(x[4]) for x in r["rec"] if x[1] == CONC}
        check("M-306 %s with MP3V2_INTENSITY=0: %d intensity frames concealed with TOOL_OFF (or WARMUP), no other frame concealed" % (name, len(conc)),
              conc and conc <= is_f and reasons == {R_TOOL} and all(ks.get(i) in (CONC, WARM) for i in is_f), (sorted(conc), sorted(is_f), reasons))
    if sexe:
        bad_runs = 0
        for m in made:
            try: D.run(sexe, m["data"], outputs=("rec",))
            except RuntimeError as e: bad_runs += 1; note("     ASan/UBSan: %s %s" % (m["stream"], str(e)[:300]))
        check("ASan + UBSan clean over the %d corrupted streams" % len(made), bad_runs == 0 and len(made) >= 15, (bad_runs, len(made)))
    return made


def suite_mixed8k(exe, sexe):
    """M-314: MPEG-2.5 8 kHz frames whose granules are all mixed blocks (built as the front C test builds them; the corpus has none), under ASan/UBSan"""
    import test_mp3v2_front_c as FC
    hits = []
    with tempfile.TemporaryDirectory() as td:
        for seed in (1508, 1509):
            ri, mode, frames = FC.gen_is_mixed(seed, 8, 12)
            data, _ = SB.build_frames(ri, mode, frames)
            d = bytes(data); fl = frames_of(d)
            r = sexe and D.run(sexe, d, outputs=("rec",))
            ks = rec_status(r["rec"])
            n = 0
            for i, fr in enumerate(fl):
                _, (_, _, sides) = side_of(d, fr)
                if ks.get(i) == OK_: n += sum(1 for row in sides if any(sd["bt"] == 2 and sd["mixed"] for sd in row))
            hits.append((seed, len(fl), n, r["stats"]["mixed8k"], r["stats"]["concealed"], r["canary_bad"]))
    check("M-314 8 kHz mixed granules decoded under ASan/UBSan, each counted in stats.mixed8k, never concealed (seed, frames, mixed granules, counted, concealed, canary: %s)" % hits,
          all(h[2] > 0 and h[2] == h[3] and h[4] == 0 and h[5] == 0 for h in hits), hits)


def suite_preroll(exe):
    out = subprocess.run([str(exe), "--preroll-table"], capture_output=True, text=True, check=True).stdout.split("\n")
    rows = [l.split() for l in out if l and l[0].isdigit()]
    bad = []
    for v, ri, br, mode, side, kbps, rate, ncbr, nvbr in [list(map(int, r)) for r in rows]:
        lsf = v != 0
        R_ = 255 if lsf else 511
        for vbr, got in ((0, ncbr), (1, nvbr)):
            k = (8 if lsf else 32) if vbr else kbps
            p = (72000 if lsf else 144000) * k // rate - 4 - side
            n = -(-R_ // max(p, 1)) + (2 if lsf else 1)
            if got != min(n, 24): bad.append((v, ri, br, mode, vbr, got, n))
    nul = [l for l in out if l.startswith("null")]
    check("M-602/M-603 mp3v2_preroll_frames = ceil(R/p) + 1 (MPEG-1) / + 2 (LSF), capped at 24, for every version, rate, bitrate, mode, CBR and VBR (%d headers)" % len(rows),
          len(rows) == 3 * 3 * 14 * 4 and not bad and nul == ["null 0"], bad[:6])
    t = {(int(r[0]), int(r[1]), int(r[2]), int(r[3])): (int(r[7]), int(r[8])) for r in rows}
    check("M-602 WP-11 measurements: 22.05 kHz stereo 16 kb/s -> 11, 22.05 kHz mono 8 kb/s -> 22; 128 kb/s MPEG-1 -> 3",
          t[(1, 0, 2, 0)][0] == 11 and t[(1, 0, 1, 3)][0] == 22 and t[(0, 0, 9, 0)][0] == 3, (t[(1, 0, 2, 0)], t[(1, 0, 1, 3)], t[(0, 0, 9, 0)]))


def suite_seek(exe):
    """M-601 (exactness condition) and M-602 (the pre-roll is enough): landing with --land (init, then decode from frame L)"""
    import test_mp3_driver_edge as E
    lit_lsf_miss = 0
    with tempfile.TemporaryDirectory() as td:
        cases = [("deep_m1_44k_32", E.deep_stream(0, 1, 1)), ("deep_m1_48k_mono_40", E.deep_stream(1, 3, 2)), ("deep_m2_22k_16", E.deep_stream(3, 1, 2)),
                 ("deep_m25_11k_mono_16", E.deep_stream(6, 3, 2, nframes=40))]
        cases += [(p.stem, p.read_bytes()) for p in (D.CORPUS / "reservoir_m1_44k_joint.l3", D.CORPUS / "random_m1_44k_joint.l3", D.CORPUS / "random_m2_24k_joint.l3",
                                                       D.CORPUS / "random_m25_8k_joint.l3")]
        for name, data in cases:
            p = Path(td) / (name + ".mp3"); p.write_bytes(data)
            full = D.run(exe, p); fo, _ = pcm_offsets(full["rec"])
            fl = frames_of(data); h = fl[0][2]; lsf = h["ver"] != 1
            cbr = len({f[2]["br_idx"] for f in fl}) == 1
            out = subprocess.run([str(exe), "--preroll-table"], capture_output=True, text=True, check=True).stdout.split("\n")
            v = {1: 0, 2: 1, 25: 2}[h["ver"]]
            row = next(l.split() for l in out if l.split()[:4] == [str(v), str(h["ri"] % 3), str(h["br_idx"]), str(h["mode"])])
            n = int(row[7] if cbr else row[8])
            exact_ok, cond_ok, tried = True, True, 0
            for T in range(n, len(fl), max(1, (len(fl) - n) // 6)):
                L = T - n
                r = D.run(exe, p, args=["--land", L]); ro, _ = pcm_offsets(r["rec"]); ks = rec_status(r["rec"])
                tried += 1
                if n < 24 and not np.array_equal(r["pcm"][ro[T]:], full["pcm"][fo[T]:]): exact_ok = False
                # M-601: the first frame whose predecessor(s) returned OK decodes exactly (LSF: two, the finding of WP-18)
                f1 = next((i for i in range(L, len(fl)) if ks.get(i) == OK_), None)
                if f1 is None: continue
                e = f1 + (2 if lsf else 1)
                if e < len(fl) and not np.array_equal(r["pcm"][ro[e]:], full["pcm"][fo[e]:]): cond_ok = False
                if lsf and f1 + 1 < len(fl) and not np.array_equal(r["pcm"][ro[f1 + 1]:ro[f1 + 1] + 576 * nch_of(h)], full["pcm"][fo[f1 + 1]:fo[f1 + 1] + 576 * nch_of(h)]): lit_lsf_miss += 1
            check("M-602 %s: landing %d frames early (pre-roll %d%s) gives the full decode's PCM from the target (%d targets)" % (name, n, n, "" if cbr else " VBR", tried), exact_ok)
            check("M-601 %s: after reset, PCM is exact from the frame after the first OK frame (%s)" % (name, "two OK frames: LSF" if lsf else "one"), cond_ok)
    note("FINDING M-601 (LSF): the literal 'frame before returned OK' is not enough for LSF; frame f1+1 differed in %d landings (one granule per frame: the unit history"
         " reaches the granule before; M-602 already counts +2)" % lit_lsf_miss)


def suite_helix(exe, made):
    """M-406: v2 pairs = Helix pairs + spf x (frames Helix skipped); on the clean corpus v2 = Helix (tag frames aside)"""
    import test_mp3_driver_edge as E
    E.REF = E.build_ref()
    res = []
    for f in D.corpus_files()[:12]:
        d = f.read_bytes()
        pcm, ch, _ = E.ref_decode(d)
        r = D.run(exe, f, outputs=("rec",))
        hp = len(pcm) // 2 // max(ch, 1)
        spf = int(r["rec"][-1][7]) if len(r["rec"]) else 0
        tags = int(sum(1 for x in r["rec"] if x[2] & D.F_TAG))
        res.append((f.stem, r["pairs"], hp, spf, tags))
    nohelix = [x[0] for x in res if x[2] == 0]
    res = [x for x in res if x[2] > 0]
    clean_ok = all(p == hp + spf * t or p == hp for _, p, hp, spf, t in res)
    check("M-406 clean corpus: v2 pairs = Helix pairs (+ spf per tag frame Helix leaves out), %d streams" % len(res), clean_ok and len(res) >= 8,
          [x for x in res if not (x[1] == x[2] + x[3] * x[4] or x[1] == x[2])])
    if nohelix: note("     M-406 Helix decodes nothing from %s (MPEG-2.5 block streams; v2 decodes them within the gates): left out of the differential" % nohelix)
    diffs = []
    for m in made:
        pcm, ch, _ = E.ref_decode(m["data"])
        r = D.run(exe, m["data"], outputs=("rec",))
        rec = r["rec"]; spf = int(rec[-1][7]); hp = len(pcm) // 2 // max(ch, 1)
        extra = (r["pairs"] - hp)
        nonok = int(sum(1 for x in rec if x[1] in (WARM, CONC)))
        diffs.append((m["stream"], m["kind"][:20], extra // spf if spf else None, extra % spf if spf else None, nonok))
    good = all(x[3] == 0 and 0 <= x[2] <= x[4] + 1 for x in diffs)
    check("M-406 corrupted streams: v2 pairs - Helix pairs is a whole number of frames, at most the CONCEALED + WARMUP frames (+1 tag)", good, [x for x in diffs if not (x[3] == 0 and 0 <= x[2] <= x[4] + 1)][:5])
    note("     M-406 frames Helix skipped that v2 outputs, per corrupted stream: %s" % sorted({x[2] for x in diffs}))


def fnv_hash(rec, stats):
    h = 2166136261
    for x in rec:
        for v in (int(x[1]) + 8, int(x[2]) & 0xFFFF, int(x[4])):
            h = ((h ^ (v & 0xFFFFFFFF)) * 16777619) & 0xFFFFFFFF
    for k in ("frames", "ok", "warmup", "concealed", "dropped", "tag_frames", "restarts", "rate_changes", "sat_requant", "sat_imdct", "sat_word", "unit_silent_slots",
              "rail_samples", "pregain_frames", "warmup_run_max", "last_conceal", "mixed8k"):
        h = ((h ^ stats[k]) * 16777619) & 0xFFFFFFFF
    return h


def suite_rv32(exe, made):
    try:
        elf = D.rv32_build(checksum=True); elfp = D.rv32_build()
    except Exception as e:
        note("rv32 toolchain absent: M-1001 and the counts skipped (%s)" % str(e)[:120]); return None
    subset = [D.CORPUS / n for n in ("random_m1_44k_joint.l3", "random_m2_22k_joint.l3", "random_m1_44k_mono.l3", "blocks_m25_8k_joint.l3", "container_xing.l3")]
    bad = []
    for f in subset:
        o = D.rv32_run(elf, f.read_bytes()); r = D.run(exe, f, outputs=("rec",))
        if o.get("X") != r["push_checksum"] or o.get("H") != fnv_hash(r["rec"], r["stats"]) or o.get("Z") != r["state_bytes"]: bad.append((f.stem, o.get("X"), r["push_checksum"], o.get("H"), fnv_hash(r["rec"], r["stats"])))
    for m in made[:4]:
        o = D.rv32_run(elf, m["data"]); r = D.run(exe, m["data"], outputs=("rec",))
        if o.get("X") != r["push_checksum"] or o.get("H") != fnv_hash(r["rec"], r["stats"]): bad.append((m["stream"], m["kind"]))
    check("M-1001 host = rv32: unit input words, statuses, flags, reasons and stats bit-identical (%d streams incl. corrupted)" % (len(subset) + min(4, len(made))), not bad, bad)
    rows = []
    for f in D.corpus_files():
        r_, _ = D.rv32_frames(elfp, f.read_bytes()); rows += r_
    s = D.summarise(rows)
    mx = max(r[0] for r in rows)
    note("     rv32 corpus, instructions per call: max %d (any status)" % mx)
    for key, gate in (("stereo", 200000), ("mono", 150000)):
        v = s.get(key)
        if not v: continue
        note("     rv32 corpus %s (%d frames): whole mean %.0f p99 %.0f max %d; back end mean %.0f p99 %.0f max %d (gate %d)" % (
            key, v["frames"], v["whole_mean"], v["whole_p99"], v["whole_max"], v["back_mean"], v["back_p99"], v["back_max"], gate))
        note(("     GATE MISSED (owner item, not relaxed): back end %s p99 %.0f / max %d > %d" % (key, v["back_p99"], v["back_max"], gate)) if v["back_max"] > gate
             else "     gate met: back end %s max %d <= %d" % (key, v["back_max"], gate))
    check("M-207 one call is one frame on rv32: every call's instructions below two stereo frames' mean (%d < %d)" % (mx, int(2 * s["stereo"]["whole_mean"])), mx < 2 * s["stereo"]["whole_mean"])
    return s


def suite_static():
    hdr = (D.DEC / "mp3v2_api.h").read_text()
    exe = D.build()
    sz = D.run(exe, D.CORPUS / "random_m1_44k_joint.l3", outputs=())["state_bytes"]
    budget, cap = 10240, 14336
    check("M-101 state %d B within the cap %d B (header static assert)" % (sz, cap), sz <= cap and "sizeof(mp3v2_state_t) <= MP3V2_STATE_BYTES_CAP" in hdr)
    note(("     GATE MISSED (owner item, not relaxed): state %d B > budget %d B (full-storage overlap +2,320 B, out-of-place subband buffer +2,304 B: notes)" % (sz, budget))
         if sz > budget else "     state budget met")
    try:
        tc = subprocess.check_output([sys.executable, str(ROOT / "tools/toolchain.py"), "bin"], text=True).strip().splitlines()[-1]
    except Exception:
        note("     toolchain absent: nm check skipped"); return
    bad = []
    with tempfile.TemporaryDirectory() as td:
        for n in D.STAGES:
            o = Path(td) / (n + ".o")
            subprocess.run([str(Path(tc) / "riscv-none-elf-gcc"), "-march=rv32im", "-mabi=ilp32", "-O2", "-std=c11", "-ffreestanding", "-DP2_HOST", "-include", str(D.RV32_REGS),
                            "-I", str(ROOT), "-I", str(D.DEC), "-c", "-o", str(o), str(D.DEC / n)], check=True, capture_output=True)
            for l in subprocess.check_output([str(Path(tc) / "riscv-none-elf-nm"), "-S", str(o)], text=True).splitlines():
                w = l.split()
                if len(w) >= 3 and w[-2] in "BbDdGgSsC" and w[-1] != "mera_rv32_regs": bad.append((n, l))   # the stub register file of the -include
    check("M-101 no .data/.bss/.sdata/.sbss in the decoder objects (nm -S, rv32): the state is the caller's", not bad, bad[:6])
    for n in ("mp3v2_decode.c",):
        t = (D.DEC / n).read_text()
        body = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
        check("M-101/M-1001 %s: no heap, no float, no libc call" % n, not re.search(r"\b(malloc|calloc|realloc|free|float|double|memcpy|memset|printf)\b|#include <", body),
              re.findall(r"\b(malloc|calloc|realloc|free|float|double|memcpy|memset|printf)\b|#include <", body))


def suite_golden(exe):
    if not D.GOLDEN.exists():
        check("M-1006 golden file present", False, D.GOLDEN); return
    g = json.loads(D.GOLDEN.read_text()); now = D.golden_all(exe)
    diff = [k for k in g if g[k] != now.get(k)] + [k for k in now if k not in g]
    check("M-1006 golden hashes per corpus stream (PCM, spectrum per granule, statuses, unit words, frames, pairs): %d streams" % len(g), not diff and len(g) == len(D.corpus_files()), diff)


def suite_library(exe):
    if not D.LIB.is_dir(): note("library: 'test music/' absent: skipped"); return
    files = D.library_files()
    pick = files[:: max(1, len(files) // 6)][:6]
    rs = {f.name: D.compare_stream(exe, f, 40) for f in pick}
    a = D.aggregate(rs)
    check("library sample (%d files, %d frames compared): aligned, wide %.4f LSB <= %.4f, 16-bit within 1 LSB" % (a["files"], a["compared"], a["wide_max"], GATE_WIDE),
          a["aligned"] and a["wide_max"] <= GATE_WIDE and a["s16_more"] == 0, a)


def suite_trim():
    r = subprocess.run([sys.executable, str(ROOT / "sim/test_mp3_trim.py")], capture_output=True, text=True)
    check("M-404 sim/test_mp3_trim.py unchanged and green (mp3_trim.h / lame_tag.h untouched by WP-18)", r.returncode == 0, r.stdout[-300:] + r.stderr[-300:])


def suite_asan():
    sexe = D.build(sanitize=True, name="decode_harness_asan")
    bad = []
    for f in D.corpus_files():
        try: D.run(sexe, f, outputs=("rec",))
        except RuntimeError as e: bad.append((f.stem, str(e)[:300]))
    for f in (D.CORPUS / "random_m1_44k_joint.l3",):
        for a in (["--land", 5, "--prefix", 5], ["--snapshot", 4], ["--badarg"], ["--unconfirmed-last"], ["--absent"]):
            try: D.run(sexe, f, args=a, outputs=("rec",))
            except RuntimeError as e: bad.append((f.stem, a, str(e)[:300]))
    check("ASan + UBSan clean over the corpus and every harness mode", not bad, bad[:3])
    return sexe


def suite_absent(exe):
    r = D.run(exe, D.CORPUS / "random_m1_44k_joint.l3", args=["--absent"])
    check("unit absent (tau_poly_hw_enable 0): every frame still returns its spf pairs (silence), no protocol traffic", r["pairs"] == D.run(exe, D.CORPUS / "random_m1_44k_joint.l3")["pairs"] and r["gos"] == 0, (r["pairs"], r["gos"]))


# ------------------------------------------------------------------ mutants (each must be caught by the quick checks)
MUTANTS = [
    ("mp3v2_decode.c", "RESET not ORed into the next granule", "{ gr->meta[c].flags |= MP3V2_GRF_RESET;", "{ (void)gr;", 1),
    ("mp3v2_decode.c", "a concealed frame is no restart point (reservoir kept as after a decoded frame)",
     "        if (assembled) for (i = 0; i < pbytes; i++) st->main_data[i] = st->main_data[res0 + i];\n        else for (i = 0; i < pbytes; i++) st->main_data[i] = payload[i];\n"
     "        mp3v2_fa_reservoir_restart(&st->res_bytes, &st->since_restart);\n        mp3v2_fa_reservoir_commit(st->main_data, &st->res_bytes, &st->since_restart, pbytes, pbytes, &h);",
     "        if (!assembled) for (i = 0; i < pbytes; i++) st->main_data[i] = payload[i];\n"
     "        mp3v2_fa_reservoir_commit(st->main_data, &st->res_bytes, &st->since_restart, assembled ? total : pbytes, pbytes, &h);", 1),
    ("mp3v2_decode.c", "8 kHz mixed granule not counted", "st->stats.mixed8k += m8;", "(void)m8;", 1),
    ("mp3v2_decode.c", "DISCONT not raised", "{ flags |= MP3V2_F_DISCONT; st->discont_pending = 0; }", "{ st->discont_pending = 0; }", 1),
    ("mp3v2_decode.c", "PREGAIN_CHANGED not raised", "if (pregain != st->pregain_last) flags |= MP3V2_F_PREGAIN_CHANGED;", "", 1),
    ("mp3v2_decode.c", "LSF pre-roll +1 instead of +2", "(lsf ? 2u : 1u)", "1u", 1),
    ("mp3v2_decode.c", "pre-roll not capped", "return n < MP3V2_PREROLL_MAX_FRAMES ? n : MP3V2_PREROLL_MAX_FRAMES;", "return n;", 1),
    ("mp3v2_decode.c", "concealed granules decoded from whatever spectrum is there", "if (conceal != MP3V2_CONCEAL_NONE || warm) mp3v2_fc_mark_zero", "if (warm) mp3v2_fc_mark_zero", 1),
    ("mp3v2_decode.c", "UNCONFIRMED frames not pre-checked (granule-1 error not DROPPED)", "&& (in_flags & MP3V2_IN_UNCONFIRMED)) conceal = front_only", "&& 0) conceal = front_only", 1),
    ("mp3v2_decode.c", "stats.concealed not counted", "st->stats.concealed++;", "", 1),
    ("mp3v2_decode.c", "concealed frame's own payload not kept", "for (i = 0; i < pbytes; i++) st->main_data[i] = st->main_data[res0 + i];", "for (i = 0; i < pbytes; i++) st->main_data[i] = 0;", 1),
    ("mp3v2_decode.c", "warm-up frame decoded instead of zeroed", "if (a == 1) warm = 1;", "if (a == 1) warm = 0;", 1),
    ("mp3v2_decode.c", "reset keeps the reservoir", "    mp3v2_fa_reservoir_restart(&st->res_bytes, &st->since_restart);\n    st->warmup_run = 0;", "    st->warmup_run = 0;", 1),
    ("mp3v2_decode.c", "intensity scale from granule 1's side info", "st->side.gr[0][1].scalefac_compress & 1u", "st->side.gr[1][1].scalefac_compress & 1u", 1),
    ("front_b.c", "last nonzero entry not recorded for big values", "if (nzc != nz0 && pshort) nze[wi] = (int8_t)ei;", "(void)nz0;", 1),
    ("front_b.c", "last nonzero entry not recorded for count1", "if (pshort) nze[wi] = (int8_t)ei;", "(void)0;", 1),
]


def quick_checks(exe):
    """the rule checks a mutant must fail; returns the number of failures (quietly)"""
    global fails, quiet
    f0, q0 = fails, quiet
    quiet = True
    try:
        suite_basic(exe)
        suite_sequence(exe)
        suite_dropped(exe)
        suite_preroll(exe)
        for name in ("random_m1_44k_joint", "reservoir_m1_44k_joint", "random_m2_22k_joint", "deep_m1_44k_32", "deep_m2_22k_16"):
            for cname, reason, gf, want, edit in corruptions():
                run_corruption(exe, name, cname, reason, gf, want, edit, None, ref=True)
        suite_mixed8k(exe, exe)
        suite_accuracy(exe, [D.CORPUS / n for n in ("random_m2_16k_joint.l3", "random_m1_44k_joint.l3", "blocks_m1_44k_stereo.l3", "random_m25_8k_joint.l3",
                                                       "random_m1_48k_joint.l3", "blocks_m2_22k_stereo.l3")])
    except Exception as e:
        fails += 1
        print("     (mutant run raised: %s)" % str(e)[:200])
    n = fails - f0
    fails, quiet = f0, q0
    return n


def main():
    exe = D.build()
    print("== static, state, accuracy")
    suite_static()
    suite_accuracy(exe)
    suite_library(exe)
    print("== sequence, reset, snapshot, flags, positions")
    suite_basic(exe)
    suite_sequence(exe)
    suite_absent(exe)
    suite_dropped(exe)
    print("== ASan / UBSan")
    sexe = suite_asan()
    print("== concealment (crafted corruptions)")
    made = suite_corruption(exe, sexe)
    suite_mixed8k(exe, sexe)
    print("== seek: pre-roll and exactness")
    suite_preroll(exe)
    suite_seek(exe)
    print("== Helix differential, trim")
    suite_helix(exe, made)
    suite_trim()
    print("== host = rv32, instruction counts, golden")
    suite_rv32(exe, made)
    suite_golden(exe)
    if not os.environ.get("MERA_DEC_NO_MUTANTS"):
        print("== mutants")
        base = quick_checks(exe)
        check("quick checks green on the real source (the mutants' baseline)", base == 0, base)
        killed, total = 0, 0
        import shutil
        for fname, nm, old, new, cnt in MUTANTS:
            src = (D.DEC / fname).read_text()
            if src.count(old) != cnt:
                check("mutant anchor present: %s" % nm, False, "occurs %d times" % src.count(old)); continue
            total += 1
            with tempfile.TemporaryDirectory() as td:
                t = D.tree(td)
                (t / "fw2/decode/mp3v2" / fname).write_text(src.replace(old, new))
                try:
                    mexe = D.build(src_dir=t, name="decode_harness_mut", werror=False)
                    dead = quick_checks(mexe) > 0
                except RuntimeError as e:
                    dead = False; print("     mutant did not build: %s" % str(e)[:200])
            killed += dead
            check("mutant killed: " + nm, dead)
        check("mutants killed: %d of %d" % (killed, total), killed == total and total >= 15)
    print("FAIL: %d" % fails if fails else "PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
