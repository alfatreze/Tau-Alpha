#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""MP3 v2 WP-13: front end A (fw2/decode/mp3v2/front_a.c): header, bit reader, side information, reservoir, scale factors, band exponents.

What is compared (C harness sim/mp3v2_front_a_harness.c, UBSan-built, input at a misaligned address):
  * every header field, side-information field, scfsi flag, scale factor, intensity position, band width, region boundary, bit offset and band exponent of every granule-channel
    of ALL corpus streams (tools/mp3_v2/corpus) against the WP-08 parser (stream_builder.parse_stream, which works on the bytes) and an independent exponent formula;
  * against the ORACLE's stage dump (pristine minimp3): block type, mixed-band count, n_long/n_short band entries and the band-width row of every granule-channel, and the
    requantised spectrum rebuilt from the parsed q values with OUR band exponents (mono, stereo and mid/side granules; granules of intensity frames are skipped there
    and counted: their exponents are covered by the formula check);
  * the header parser exhaustively over all 2^21 values of header bytes 1-3 below the 3 sync bits against a numpy model, in three builds (default, MP3V2_MPEG25=0, MP3V2_LSF=0), and
    mp3v2_hdr_same_stream over 300k byte pairs against the contract's expression;
  * side-information range rules (big_values > 288, window switching with block type 0), the reservoir functions against a Python model (random sequences, both versions,
    concealment restarts, overflow), an ASan+UBSan run over the whole corpus, a static unaligned-access audit of front_a.c, and (if present) a sample of the owner's
    library ("test music/", or $MP3V2_TEST_MUSIC; skipped when absent).
  * MUTANTS: every mutant of front_a.c below must make at least one check fail.
Exit 1 on any failure."""
import os, random, re, shutil, struct, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/mp3_v2")); sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools/mp3v2"))
import stream_builder as B
import oracle
import ref_backend as R

SRC_DIR = ROOT / "fw2/decode/mp3v2"
HARNESS = ROOT / "sim/mp3v2_front_a_harness.c"
KNOWN_SDK = "/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk"
fails = 0
def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:400]))
    if not ok: fails += 1

def sdk():
    s = os.environ.get("SDKROOT") or (KNOWN_SDK if Path(KNOWN_SDK).is_dir() else "")
    return ["-isysroot", s] if s and sys.platform == "darwin" else []

def build(out, src=None, defs=(), san="undefined"):
    src = src or SRC_DIR / "front_a.c"
    cmd = [os.environ.get("CC", "cc"), *sdk(), "-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-Wno-unused-const-variable", "-I", str(SRC_DIR), *defs]
    if san: cmd += ["-fsanitize=" + san, "-fno-sanitize-recover=all"]
    cmd += ["-o", str(out), str(HARNESS), str(src)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr[-1500:])
    return out

def run(exe, *args, inp=None, timeout=300):
    r = subprocess.run([str(exe), *map(str, args)], input=inp, capture_output=True, text=True, timeout=timeout)
    if r.returncode: raise RuntimeError("harness failed (%d): %s" % (r.returncode, r.stderr[-800:]))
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

def expected_e4(sd, scf, n_l, n_s):
    shift = 2 if sd["scale"] else 1
    out = []
    for i in range(n_l + n_s):
        e = scf[i] if i < len(scf) else 0
        if n_s and i >= n_l: e += sd["sbg"][(i - n_l) % 3] << (3 - shift)
        elif sd["preflag"] and not n_s and 11 <= i <= 20: e += B.PRETAB[i]
        out.append(sd["gg"] - 210 - (e << shift))
    return out

def part2_bits(f, gi, c, sd, ist_on):
    counts, slens, _ = B.scf_layout(f["hdr"]["ver"], sd["bt"], sd["mixed"], sd["sfc"], ist_on)
    reuse = f["hdr"]["ver"] == 1 and gi == 1 and sd["bt"] != 2
    bits = 0
    for i in range(4):
        if not counts[i]: break
        if reuse and f["scfsi"][c] & (8 >> i): continue
        bits += counts[i] * slens[i]
    return bits

def ist_expect(f, gi, c, dec):
    """intensity positions as the harness reports them: scf with 255 for the illegal LSF value, only for the right channel of an intensity LSF frame"""
    h = f["hdr"]
    out = []
    for i, v in enumerate(dec["scf"]):
        out.append(255 if (h["ver"] != 1 and dec["slen_of"][i] and v == (1 << dec["slen_of"][i]) - 1) else v)
    return out

def parse_out(text):
    fr = {}
    for line in text.splitlines():
        t = line.split()
        k = t[0]
        if k == "X": fr.setdefault("end", []).append(t[1:]); continue
        idx = int(t[1]); e = fr.setdefault(idx, {"G": {}, "I": {}})
        if k == "F": e["F"] = list(map(int, t[3:]))
        elif k == "T": e["T"] = 1
        elif k == "E": e["E"] = int(t[2])
        elif k == "S": e["S"] = list(map(int, t[2:]))
        elif k == "R": e["R"] = list(map(int, t[2:]))
        elif k == "M": e["M"] = 1
        elif k == "I": v = list(map(int, t[2:])); e["I"][(v[0], v[1])] = v[2:]
        elif k == "G":
            parts = " ".join(t[2:]).split("|"); head = list(map(int, parts[0].split()))
            e["G"][(head[0], head[1])] = dict(head=head[2:], scf=list(map(int, parts[1].split())), ist=list(map(int, parts[2].split())),
                                               e4=list(map(int, parts[3].split())), w=list(map(int, parts[4].split())))
    return fr

def compare_stream(name, data, out, stage=None, max_probs=8):
    """-> (problems, counters)"""
    probs, cnt = [], dict(frames=0, granules=0, spec_checked=0, spec_skipped_is=0, tags=0)
    def bad(msg):
        if len(probs) < max_probs: probs.append("%s: %s" % (name, msg))
    ref = ref_of(name, data)
    got = parse_out(out)
    k = 0   # stage record index
    for idx, f in enumerate(ref):
        if "hdr" not in f:
            if "end" not in got: bad("harness did not stop where the parser did (%s)" % f.get("error"))
            break
        h = f["hdr"]; nch = f["nch"]; ngr = 2 if h["ver"] == 1 else 1
        g = got.get(idx)
        if g is None: bad("frame %d missing" % idx); break
        cnt["frames"] += 1
        want = [{1: 0, 2: 1, 25: 2}[h["ver"]], h["ri"], B.RATES[h["ri"]], B.BR[1 if h["ver"] == 1 else 2][h["br_idx"]], B.frame_len(h["ver"], h["br_idx"], h["ri"], h["padding"]),
                1152 if h["ver"] == 1 else 576, h["mode"], h["mode_ext"], 1 if h["crc"] else 0, h["padding"], h["emphasis"]]
        if g.get("F") != want: bad("frame %d header %s != %s" % (idx, g.get("F"), want))
        if f["tag"]:
            cnt["tags"] += 1
            if "T" not in g: bad("frame %d: tag frame not recognised" % idx)
            k += ngr; continue
        if "E" in g or "S" not in g: bad("frame %d: side information rejected/missing (%s)" % (idx, g.get("E"))); k += ngr; continue
        mdb, priv, s0, s1 = g["S"][0], g["S"][1], g["S"][2], g["S"][3]
        if mdb != f["mdb"] or priv != 0 or [s0, s1][:nch] != f["scfsi"][:nch]: bad("frame %d mdb/scfsi %s vs %s %s" % (idx, g["S"], f["mdb"], f["scfsi"]))
        if "grans" not in f:
            if g["R"][0] != 1: bad("frame %d: expected WARMUP (rc 1), got %s" % (idx, g["R"]))
            k += ngr; continue
        if g["R"][0] != 0 or "M" in g: bad("frame %d: reservoir rc %s main-data check %s" % (idx, g["R"], "M" in g)); k += ngr; continue
        start_bit = g["R"][1]
        pos = start_bit
        is_frame = h["mode"] == 1 and bool(h["mode_ext"] & 1)
        ms = h["mode"] == 1 and bool(h["mode_ext"] & 2)
        for gi in range(ngr):
            chans = []
            for c in range(nch):
                sd, dec = f["grans"][gi][c]["side"], f["grans"][gi][c]["dec"]
                cnt["granules"] += 1
                I = g["I"].get((gi, c))
                want_i = [sd["part23"], sd["bv"], sd["gg"], sd["sfc"], 1 if sd["bt"] else 0, sd["bt"], sd["mixed"], sd["preflag"], sd["scale"], sd["c1t"], sd["tabs"][0], sd["tabs"][1], sd["tabs"][2],
                          sd["sbg"][0], sd["sbg"][1], sd["sbg"][2], sd["r0"], sd["r1"], 0]
                if I != want_i: bad("frame %d gr%d ch%d side info %s != %s" % (idx, gi, c, I, want_i))
                G = g["G"].get((gi, c))
                if G is None: bad("frame %d gr%d ch%d: no granule line" % (idx, gi, c)); continue
                hd = G["head"]
                if hd[0] != 0 or hd[1] != 0: bad("frame %d gr%d ch%d: conceal codes %s" % (idx, gi, c, hd[:2])); continue
                n_l, n_s = B.n_long_short(h["ri"], sd["bt"], sd["mixed"])
                widths = B.band_widths(h["ri"], sd["bt"], sd["mixed"])
                e0, e1 = B.region_edges(h["ri"], sd["bt"], sd["mixed"], sd["r0"], sd["r1"])
                ist_on = 1 if (is_frame and c == 1 and h["ver"] != 1) else 0
                p2 = part2_bits(f, gi, c, sd, ist_on)
                exp_head = [n_l, n_s, 2 * sd["bv"], e0, e1, pos, pos + p2, pos + sd["part23"]]
                if hd[2:10] != exp_head: bad("frame %d gr%d ch%d geometry %s != %s" % (idx, gi, c, hd[2:10], exp_head))
                if hd[10:] != [0, sd["bt"], 1 if (sd["bt"] == 2 and sd["mixed"]) else 0, h["ri"], sd["tabs"][0], sd["c1t"]] and not (hd[10] & 1):
                    bad("frame %d gr%d ch%d tail %s" % (idx, gi, c, hd[10:]))
                n = n_l + n_s
                if G["w"] != widths[:n]: bad("frame %d gr%d ch%d widths %s != %s" % (idx, gi, c, G["w"], widths[:n]))
                if G["scf"][:len(dec["scf"])] != dec["scf"] or any(G["scf"][len(dec["scf"]):len(dec["scf"]) + 3]): bad("frame %d gr%d ch%d scale factors %s != %s" % (idx, gi, c, G["scf"], dec["scf"]))
                if ist_on or h["ver"] != 1:
                    ie = ist_expect(f, gi, c, dec)
                    if G["ist"][:len(ie)] != ie and ist_on: bad("frame %d gr%d ch%d ist %s != %s" % (idx, gi, c, G["ist"], ie))
                e4 = expected_e4(sd, dec["scf"], n_l, n_s)
                if G["e4"] != e4: bad("frame %d gr%d ch%d exponents %s != %s" % (idx, gi, c, G["e4"], e4))
                if stage is not None and k < len(stage):
                    rc = stage[k]["ch"][c]
                    exp_nlb = ((2 if sd["mixed"] else 0) << (1 if h["ri"] == 8 else 0)) if sd["bt"] == 2 else None
                    if rc["bt"] != sd["bt"] or rc["nls"] != n_l or rc["nss"] != n_s or rc["sfb"][:n] != G["w"] or rc["sfb"][n] != 0 or (exp_nlb is not None and rc["nlb"] != exp_nlb):
                        bad("frame %d gr%d ch%d oracle band layout bt %d nls %d nss %d nlb %d vs ours" % (idx, gi, c, rc["bt"], rc["nls"], rc["nss"], rc["nlb"]))
                    if not is_frame:
                        x = np.zeros(576); p = 0
                        q = np.array(dec["q"], dtype=np.float64)
                        for i, w in enumerate(G["w"]):
                            ex = (G["e4"][i] - 4 - (2 if ms else 0)) / 4.0
                            x[p:p + w] = np.sign(q[p:p + w]) * np.abs(q[p:p + w]) ** (4.0 / 3.0) * 2.0 ** ex
                            p += w
                        chans.append(x)
                pos += sd["part23"]
            if stage is not None and k < len(stage):
                if not is_frame and len(chans) == nch:
                    if ms and nch == 2: chans = [chans[0] + chans[1], chans[0] - chans[1]]
                    for c in range(nch):
                        got_s = stage[k]["ch"][c]["spec"]
                        scale = max(1e-30, float(np.max(np.abs(got_s))), float(np.max(np.abs(chans[c]))))
                        err = float(np.max(np.abs(got_s - chans[c]))) / scale
                        cnt["spec_checked"] += 1
                        if err > 2e-5: bad("frame %d gr%d ch%d spectrum from our exponents differs from the oracle (%.2e of the peak)" % (idx, gi, c, err))
                elif is_frame: cnt["spec_skipped_is"] += nch
            k += 1
    return probs, cnt

# ------------------------------------------------------------------ the checks
def check_streams(exe, tmp, stage_recs, label, quiet=False, san_note=""):
    allp, tot = [], dict(frames=0, granules=0, spec_checked=0, spec_skipped_is=0, tags=0)
    for name, data in STREAMS.items():
        ap = tmp / (name + ".bin"); ap.write_bytes(audio_slice(data))
        out = run(exe, "stream", ap)
        probs, cnt = compare_stream(name, data, out, stage_recs.get(name))
        allp += probs
        for k in tot: tot[k] += cnt[k]
    return allp, tot

def model_hdr(variant):
    v = np.arange(1 << 21, dtype=np.uint32)
    b1, b2, b3 = 0xE0 | ((v >> 16) & 31), (v >> 8) & 255, v & 255
    mpeg25, lsf = variant
    vcode, lcode, bi, ri = (b1 >> 3) & 3, (b1 >> 1) & 3, b2 >> 4, (b2 >> 2) & 3
    sync = ((b1 & 0xE0) == 0xE0) if mpeg25 else ((b1 & 0xF0) == 0xF0)
    sync_bad = ~sync | (vcode == 1) | (lcode == 0) | (bi == 15) | (ri == 3)
    ver = np.where(vcode == 3, 0, np.where(vcode == 2, 1, 2))
    unsup = (~sync_bad) & (((ver != 0) & (not lsf)) | (lcode != 1) | (bi == 0))
    status = np.where(sync_bad, -2, np.where(unsup, -3, 0)).astype(np.int8)
    ok = status == 0
    br1, br2 = np.array(B.BR[1], dtype=np.int64), np.array(B.BR[2], dtype=np.int64)
    kbps = np.where(ver == 0, br1[np.minimum(bi, 14)], br2[np.minimum(bi, 14)])
    rates = np.array([[44100, 48000, 32000], [22050, 24000, 16000], [11025, 12000, 8000]], dtype=np.int64)
    rate = rates[np.minimum(ver, 2), np.minimum(ri, 2)]
    pad = (b2 >> 1) & 1
    fb = np.where(ver == 0, 144000, 72000) * kbps // rate + pad
    mode = b3 >> 6
    ch = np.where(mode == 3, 1, 2)
    side = np.where(ver == 0, np.where(ch == 1, 17, 32), np.where(ch == 1, 9, 17))
    rec = np.zeros((1 << 21, 20), dtype=np.uint8)
    rec[:, 0] = status.view(np.uint8)
    def put(col, arr, nb=1):
        a = np.where(ok, arr, 0).astype(np.int64)
        for j in range(nb): rec[:, col + j] = ((a >> (8 * j)) & 255).astype(np.uint8)
    put(1, ver); put(2, ch); put(3, mode); put(4, (b3 >> 4) & 3); put(5, (b1 & 1) == 0); put(6, pad); put(7, b3 & 3)
    put(8, kbps, 2); put(10, np.where(ver == 0, 1152, 576), 2); put(12, fb, 2); put(14, side, 2); put(16, rate, 3); put(19, np.full_like(v, 3))
    return rec

def check_headers(tmp):
    for label, defs, var in (("default", (), (True, True)), ("MP3V2_MPEG25=0", ("-DMP3V2_MPEG25=0",), (False, True)), ("MP3V2_LSF=0 MPEG25=0", ("-DMP3V2_LSF=0", "-DMP3V2_MPEG25=0"), (False, False))):
        exe = build(tmp / ("h_" + str(abs(hash(label)))), defs=defs)
        out = tmp / "hdr.bin"; run(exe, "hdrscan", out)
        got = np.fromfile(out, dtype=np.uint8).reshape(-1, 20)
        want = model_hdr(var)
        diff = np.nonzero(np.any(got != want, axis=1))[0]
        stat = np.bincount((want[:, 0].view(np.int8) * -1).astype(np.int64), minlength=4)
        check("header parser, all 2^21 values of bytes 1-3 below the 3 sync bits, build %s (ok %d, sync_bad %d, unsupported %d)" % (label, stat[0], stat[2], stat[3]), len(diff) == 0,
              "first diff at %05x: got %s want %s" % (diff[0], got[diff[0]].tolist(), want[diff[0]].tolist()) if len(diff) else "")
    r = random.Random(13)
    pairs = bytearray(); exp = bytearray()
    for _ in range(300000):
        a = [0xFF, r.choice([0xFB, 0xFA, 0xF3, 0xE3, r.randrange(256)]), r.randrange(256), r.randrange(256)]
        b = [r.choice([0xFF, 0xFF, 0x7F, r.randrange(256)]), a[1] if r.random() < 0.5 else r.randrange(256), a[2] if r.random() < 0.5 else r.randrange(256), r.randrange(256)]
        if r.random() < 0.3: b[1] = a[1] ^ r.choice([0, 1]); b[2] = a[2] ^ r.choice([0, 1, 2, 4, 8, 16])
        pairs += bytes(a + b); exp.append(1 if (b[0] == 0xFF and (b[1] & 0xFE) == (a[1] & 0xFE) and (b[2] & 0x0C) == (a[2] & 0x0C)) else 0)
    exe = build(tmp / "h_same")
    pf = tmp / "pairs.bin"; pf.write_bytes(bytes(pairs)); run(exe, "same", pf, tmp / "same.out")
    check("mp3v2_hdr_same_stream equals the contract expression (300k pairs, %d same)" % sum(exp), (tmp / "same.out").read_bytes() == bytes(exp))

def si_bytes(ver, nch, mdb, sides, scfsi=(0, 0)):
    return B.write_side_info(ver, nch, mdb, list(scfsi), sides)

def check_side_info(exe):
    base = dict(part23=100, bv=50, gg=150, sfc=3, bt=0, mixed=0, tabs=[1, 2, 3], sbg=[0, 0, 0], r0=3, r1=2, preflag=0, scale=0, c1t=0)
    def line(hdr, si): return "%s %s\n" % (hdr, si.hex())
    cases = []
    H_LSF_MONO = "FFF350C0"
    cases.append(("valid LSF mono", line(H_LSF_MONO, si_bytes(2, 1, 77, [[dict(base)]])), "0 77 50"))
    cases.append(("big_values 288 accepted", line(H_LSF_MONO, si_bytes(2, 1, 1, [[dict(base, bv=288)]])), "0 1 288"))
    cases.append(("big_values 289 rejected", line(H_LSF_MONO, si_bytes(2, 1, 1, [[dict(base, bv=289)]])), "1 1 289"))
    cases.append(("big_values 511 rejected (MPEG-1 stereo)", line("FFFB9064", si_bytes(1, 2, 5, [[dict(base, bv=511), dict(base)], [dict(base), dict(base)]])), "1 5 511"))
    w = B.BitWriter()   # LSF mono, window switching with block_type 0
    w.put(9, 8); w.put(0, 1); w.put(100, 12); w.put(50, 9); w.put(150, 8); w.put(3, 9); w.put(1, 1); w.put(0, 2); w.put(0, 1); w.put(1, 5); w.put(2, 5); w.put(0, 9); w.put(0, 1); w.put(0, 1)
    cases.append(("window switching with block_type 0 rejected", line(H_LSF_MONO, w.tobytes()), "1 9 50"))
    w = B.BitWriter()   # same with block_type 2 (accepted)
    w.put(9, 8); w.put(0, 1); w.put(100, 12); w.put(50, 9); w.put(150, 8); w.put(3, 9); w.put(1, 1); w.put(2, 2); w.put(0, 1); w.put(1, 5); w.put(2, 5); w.put(0, 9); w.put(0, 1); w.put(0, 1)
    cases.append(("window switching with block_type 2 accepted", line(H_LSF_MONO, w.tobytes()), "0 9 50"))
    out = run(exe, "si", inp="".join(c[1] for c in cases)).splitlines()
    for (nm, _, want), got in zip(cases, out): check("side info range rule: " + nm, got == want, "%s vs %s" % (got, want))

def res_model(ver, script):
    cap = 511 if ver == 0 else 255
    md, since, out = b"", 0, []
    for mdb, plen, seed, conc in script:
        if conc: md, since = b"", 0
        pay = bytes(((seed + i * 7) & 255) for i in range(plen))
        res = len(md)
        if res + plen > 1932: out.append("-1 0 %d %d %d %d" % (res, res, since, 0)); continue
        data = md + pay; total = len(data); avail = min(res, since)
        rc = 1 if mdb > avail else 0
        start = (res - mdb) * 8 if rc == 0 else 0
        keep = min(total, cap); md = data[total - keep:]; since = min(since + plen, cap)
        s = 0
        for b in md: s = (s * 31 + b) & (2**64 - 1)
        out.append("%d %d %d %d %d %d" % (rc, start, total, len(md), since, s))
    return out

def check_reservoir(exe):
    r = random.Random(77)
    for ver, tag in ((0, "MPEG-1"), (1, "LSF")):
        script = []
        for i in range(400):
            cap = 511 if ver == 0 else 255
            script.append((r.choice([0, r.randrange(0, cap + 1), r.randrange(0, 600)]), r.choice([r.randrange(100, 1400), r.randrange(20, 200)]), r.randrange(256), 1 if r.random() < 0.05 else 0))
        script.append((0, 1500, 1, 0)); script.append((cap, 300, 2, 0))
        inp = "ver %d\n" % ver + "".join("frame %d %d %d %d\n" % s for s in script)
        got = run(exe, "res", inp=inp).splitlines()
        want = res_model(ver, script)
        want = [w if not w.startswith("-1") else w for w in want]
        # an overflow frame prints rc -1 with the unchanged state; compare only rc for those
        ok = len(got) == len(want)
        for g, w in zip(got, want):
            if w.startswith("-1"): ok &= g.startswith("-1")
            else: ok &= g == w
        check("reservoir functions vs model, %s (%d frames incl. restarts, warm-up and overflow)" % (tag, len(script)), ok, next(((g, w) for g, w in zip(got, want) if g != w and not w.startswith("-1")), ""))

AUDIT_BAD = [re.compile(r"\(\s*(?:const\s+)?(?:volatile\s+)?(?:u?int(?:8|16|32|64)_t|unsigned|int|short|long|size_t)\s*\*\s*\)"),
             re.compile(r"\bmemcpy\s*\(|\bmemmove\s*\(")]
def audit_text(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    bad = []
    for m in AUDIT_BAD[0].finditer(text):
        if "uint8_t" in m.group(0): continue                    # a cast to a byte pointer cannot trap
        bad.append(m.group(0))
    bad += [m.group(0) for m in AUDIT_BAD[1].finditer(text)]
    return bad

# mutants: (name, old, new) applied to front_a.c; each old string must occur exactly once
MUTANTS = [
    ("side info: big_values read as 8 bits", "g->big_values = (uint16_t)mp3v2_bs_get(&bs, 9);", "g->big_values = (uint16_t)mp3v2_bs_get(&bs, 8);"),
    ("side info: big_values > 288 check removed", "if (g->big_values > 288u) return MP3V2_CONCEAL_SIDE_INFO;", ""),
    ("side info: block_type 0 with window switching accepted", "if (g->block_type == 0u) return MP3V2_CONCEAL_SIDE_INFO;", ""),
    ("scale factors: scfsi sense inverted", "if (use_scfsi && scfsi[g]) {", "if (use_scfsi && !scfsi[g]) {"),
    ("scale factors: scalefac_scale shift 1 << scale", "sh = gi->scalefac_scale ? 2u : 1u;", "sh = gi->scalefac_scale ? 1u : 1u;"),
    ("band exponent: subblock_gain weight 4 instead of 8", "base - 8 * (int32_t)gi->subblock_gain", "base - 4 * (int32_t)gi->subblock_gain"),
    ("band exponent: pretab range ends at band 19 (band 20 has pretab 2)", "i >= 11u && i <= 20u", "i >= 11u && i <= 19u"),
    ("band exponent: preflag ignored", "if (gi->preflag && !p->n_short", "if (0 && !p->n_short"),
    ("LSF: intensity row set not used for the right channel", "uint32_t isr = (MP3V2_FA_IS(h) && ch == 1u) ? 1u : 0u,", "uint32_t isr = 0u * ch,"),
    ("LSF: illegal intensity marker removed", "tmp[vi + k] = (uint8_t)((lsf && s == (1u << bits) - 1u) ? MP3V2_FA_IST_ILLEGAL : s);", "tmp[vi + k] = (uint8_t)s;"),
    ("region 0 one band short", "nb0 = (uint32_t)gi->region0_count + 1u,", "nb0 = (uint32_t)gi->region0_count,"),
    ("window-switched short region 0 is 8 entries", "(kind == KIND_SHORT) ? 9u : 8u", "8u"),
    ("mixed block long-band count swapped", "p->n_long = mp3v2_sfb_mixed_nlong[ri];", "p->n_long = (ri < 3u) ? 6u : 8u;"),
    ("reservoir: start offset one bit late", "*start_bit = (res_bytes - main_data_begin) * 8u;", "*start_bit = (res_bytes - main_data_begin) * 8u + 1u;"),
    ("reservoir: warm-up rule off by one", "if (main_data_begin > avail) return 1;", "if (main_data_begin > avail + 1u) return 1;"),
    ("reservoir: cap 511 for LSF", "return h->version == MP3V2_VER_MPEG1 ? MP3V2_RESERVOIR_MPEG1 : MP3V2_RESERVOIR_LSF;", "return MP3V2_RESERVOIR_MPEG1;"),
    ("header: LSF frame length uses the MPEG-1 numerator", "num = (ver == 0u) ? 144000u : 72000u;", "num = 144000u;"),
    ("header: MPEG-2.5 rate row", "(ver == 0u ? 0u : ver == 1u ? 3u : 6u) + ri];", "(ver == 0u ? 0u : 3u) + ri];"),
    ("header: CRC flag inverted", "(((b1 & 1u) == 0u) ? 1u : 0u)", "(((b1 & 1u) == 0u) ? 0u : 1u)"),
    ("header: same_stream ignores the sample-rate bits", "((b[2] ^ a[2]) & 0x0Cu) == 0u", "1"),
    ("bit reader: unaligned 16-bit load in same_stream (behaviour-neutral, must trip the audit/UBSan)",
     "return b[0] == 0xFFu && ((b[1] ^ a[1]) & 0xFEu) == 0u && ((b[2] ^ a[2]) & 0x0Cu) == 0u;",
     "return b[0] == 0xFFu && ((((*(const uint16_t *)(a + 1)) ^ (*(const uint16_t *)(b + 1))) & 0x0CFEu) == 0u);"),
]

def main():
    global fails
    tmp = Path(tempfile.mkdtemp(prefix="mp3v2_fa_"))
    try:
        # oracle stage dumps (once)
        stage_exe = oracle.build_stage()
        stage = {}
        for name, data in STREAMS.items():
            sp = tmp / (name + ".stage"); oracle.decode(stage_exe, ROOT / "tools/mp3_v2/corpus" / (name + ".l3"), stage=sp)
            stage[name] = R.read_stage(sp)
        exe = build(tmp / "fa_ubsan")
        probs, tot = check_streams(exe, tmp, stage, "ubsan")
        check("corpus (%d streams, %d frames, %d tag frames, %d granule-channels): header, side info, scfsi, scale factors, intensity positions, widths, regions, bit offsets, exponents equal the WP-08 parser; "
              "band layout equals the oracle; requantised spectrum from our exponents equals the oracle on %d granule-channels (%d in intensity frames skipped)"
              % (len(STREAMS), tot["frames"], tot["tags"], tot["granules"], tot["spec_checked"], tot["spec_skipped_is"]), not probs, probs[:3])
        check("coverage of the comparison is real (granule-channels >= 500, oracle spectra >= 400)", tot["granules"] >= 500 and tot["spec_checked"] >= 400, tot)
        # sanitizers
        asan = build(tmp / "fa_asan", san="address,undefined")
        p2, _ = check_streams(asan, tmp, {}, "asan")
        check("ASan + UBSan build runs the whole corpus clean (misaligned input buffers) and gives the same results", not p2, p2[:2])
        check_headers(tmp)
        check_side_info(exe)
        check_reservoir(exe)
        src_text = (SRC_DIR / "front_a.c").read_text()
        check("unaligned-access audit of front_a.c: no cast of a byte pointer to a wider type, no memcpy/memmove", not audit_text(src_text), audit_text(src_text))
        check("audit self-test: the audit catches a 32-bit load", bool(audit_text("x = *(const uint32_t *)p;")) and not audit_text("y = (uint8_t *)out;"))
        # library sample
        music = Path(os.environ.get("MP3V2_TEST_MUSIC") or ROOT / "test music")
        if music.is_dir():
            files = sorted(p for p in music.rglob("*") if p.suffix.lower() == ".mp3")[:6]
            lp, nfr = [], 0
            for fp in files:
                d = audio_slice(fp.read_bytes()); p, n = 0, 0
                while p + 4 <= len(d) and n < 60:
                    hh = B.parse_header(d[p:p + 4])
                    if not hh: break
                    fl = B.frame_len(hh["ver"], hh["br_idx"], hh["ri"], hh["padding"])
                    if p + fl > len(d): break
                    p += fl; n += 1
                name = "lib_" + fp.stem[:20]
                data = d[:p]; (tmp / "lib.bin").write_bytes(data)
                out = run(exe, "stream", tmp / "lib.bin")
                pr, cn = compare_stream(name, data, out, None)
                lp += pr; nfr += cn["frames"]
            check("library sample (%d files, %d frames): front end A equals the parser" % (len(files), nfr), not lp and nfr > 0, lp[:3])
        else:
            print("note: no 'test music/' directory (set MP3V2_TEST_MUSIC to override): library sample skipped")
        # mutants
        killed = 0
        for i, (nm, old, new) in enumerate(MUTANTS):
            if src_text.count(old) != 1: check("mutant source anchor present once: " + nm, False, "occurs %d times" % src_text.count(old)); continue
            mdir = tmp / ("m%d" % i); mdir.mkdir()
            (mdir / "front_a.c").write_text(src_text.replace(old, new))
            dead = False
            if audit_text((mdir / "front_a.c").read_text()): dead = True
            if not dead:
                try:
                    mexe = build(mdir / "x", src=mdir / "front_a.c")
                except RuntimeError: dead = True        # does not even compile: counts as caught, reported
                if not dead:
                    try:
                        mp, _ = check_streams(mexe, mdir, stage, "m")
                        dead = bool(mp)
                        if not dead:
                            hh_out = mdir / "h.bin"; run(mexe, "hdrscan", hh_out)
                            dead = bool(np.any(np.fromfile(hh_out, dtype=np.uint8).reshape(-1, 20) != model_hdr((True, True))))
                        if not dead:
                            buf = []
                            fails_before = fails
                            import io, contextlib
                            with contextlib.redirect_stdout(io.StringIO()) as cap:
                                check_reservoir(mexe); check_side_info(mexe)
                            dead = "FAIL" in cap.getvalue(); fails = fails_before
                        if not dead:
                            pf = mdir / "pairs.bin"; pf.write_bytes(bytes([0xFF, 0xFB, 0x90, 0x00, 0xFF, 0xFB, 0x90, 0x00, 0xFF, 0xFB, 0x90, 0x00, 0xFF, 0xFB, 0x94, 0x00]))
                            run(mexe, "same", pf, mdir / "s.out"); dead = (mdir / "s.out").read_bytes() != bytes([1, 0])
                    except RuntimeError: dead = True    # sanitizer trap: caught
            check("mutant killed: " + nm, dead)
            killed += dead
        check("mutants killed: %d of %d" % (killed, len(MUTANTS)), killed == len(MUTANTS) and len(MUTANTS) >= 8)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED %d" % fails if fails else "all checks passed")
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
