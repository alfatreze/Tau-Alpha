#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""MP3 decoder v2, WP-08: the synthetic Layer III stream builder (own code, Apache-2.0; written from the layout of ISO/IEC 11172-3 and 13818-3).

It writes LEGAL MPEG-1 / MPEG-2 / MPEG-2.5 Layer III streams from random but seeded content, exercising every decoder feature, parses streams back (the parser
works on the BYTES, not on the writer's intent), measures coverage from the parsed streams, and checks the streams against the float oracle (tools/mp3_v2/oracle.*):
decoded frame count, and with the stage build the requantised spectrum of every granule against a formula evaluated here from the parsed values.

    stream_builder.py build  [--out DIR]     write the corpus (corpus/*.l3, MANIFEST.json, COVERAGE.txt) from the seeds in CORPUS
    stream_builder.py check  [--out DIR]     rebuild, compare with the committed corpus byte for byte, coverage must be 100 %, every stream must decode in the oracle
    stream_builder.py report [FILES...]      coverage report of the given streams (default: the corpus files)
    stream_builder.py negative [--out DIR]   write the NEGATIVE stream (an ILLEGAL block-type sequence); never part of the corpus or of the coverage

What is exercised (the coverage checker REQUIRES every item, see required_items()): all nine sample rates (MPEG-1 44.1/48/32, MPEG-2 22.05/24/16, MPEG-2.5
11.025/12/8 kHz), mono / stereo / joint stereo / dual channel, all 29 non-empty Huffman selectors (with escape values up to the extreme of each linbits width),
count1 tables A and B, big_values and region splits, long / start / short / stop / mixed blocks in LEGAL sequences only, MS and intensity stereo (MPEG-1 and LSF,
intensity positions 0..6), scfsi, preflag, scalefac_scale, subblock_gain, all MPEG-1 scalefac_compress values and the LSF scale-factor rows, the bit reservoir
(main_data_begin > 0), CRC, padding, and container frames (ID3v2 with footer, ID3v1, APEv2, Xing, Info with LAME tag, VBRI).

LEGAL block-type sequences per channel: long(0) -> long | start(1); start -> short(2); short -> short | stop(3); stop -> long | start. Mixed blocks are short blocks with
mixed_block_flag = 1 (the flag stays the same inside one short run). minimp3's windowing matches the standard only on legal sequences, so the corpus holds no other;
build_illegal_stream() writes one illegal sequence on purpose (long straight to short, short straight to long) for negative tests; its file name starts with NEG_.

Not covered (stated, not hidden): mixed blocks at 8 kHz (minimp3's mixed band row for that rate has the wrong shape, WP-09 report section 4), free-format
bitrates, Layer I/II, bad-CRC streams, corrupt frames (fuzzing is WP-21), intensity stereo in mixed blocks, private bits (always 0: minimp3 reads them as scfsi on
granule 0, a quirk that would make the stream decode differently from the standard)."""
import hashlib, json, math, struct, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools/mp3_v2")); sys.path.insert(0, str(ROOT / "tools/mp3v2"))
import extract_mp3v2_tables as E
import synth_stream as S

CORPUS_DIR = Path(__file__).resolve().parent / "corpus"

# ------------------------------------------------------------------ the tables (data from the WP-09 model)
_raw, _t, _lines = E.read_minimp3(E.MINIMP3)
M = E.build_model(_raw, _t, _lines)
RATES = M["rates"]                       # 44100 48000 32000 22050 24000 16000 11025 12000 8000
SFB_LONG, SFB_SHORT, SFB_MIXED = M["sfb_long"], M["sfb_short"], M["sfb_mixed"]
SLEN1, SLEN2, LSF_MOD, PARTS, PRETAB = M["slen1"], M["slen2"], M["lsf_mod"], M["scf_partitions"], M["pretab"]
BR = {1: M["bitrate_l3"][0], 2: M["bitrate_l3"][1]}
SELECTORS = [t for t in range(32) if t not in (0, 4, 14)]       # the 29 non-empty selectors
LINBITS = M["linbits"]
ENC, DEC, XMAX = {}, {}, {}
for _s in SELECTORS:
    _book = M["books"][M["tabindex"][_s]]
    ENC[_s] = {(x, y): (c, l) for c, l, x, y in _book}
    DEC[_s] = {(l, c): (x, y) for c, l, x, y in _book}
    XMAX[_s] = max(max(x, y) for _, _, x, y in _book)
C1, C1D = {"A": {}, "B": {}}, {"A": {}, "B": {}}
for _k in "AB":
    for c, l, v, w, x, y in M["count1"][_k]:
        C1[_k][(v, w, x, y)] = (c, l); C1D[_k][(l, c)] = (v, w, x, y)
VERSION_OF = [1, 1, 1, 2, 2, 2, 25, 25, 25]
VBITS = {1: 3, 2: 2, 25: 0}
BITS_VER = {3: 1, 2: 2, 0: 25}
VNAME = {1: "1", 2: "2", 25: "2.5"}
MODE_NAMES = ["stereo", "joint", "dual", "mono"]
M64 = 2**64 - 1


class Rng:
    """xorshift64*: pure Python, identical on every platform and Python version (corpus hashes must not depend on numpy or random)"""
    def __init__(self, seed):
        self.s = ((seed + 1) * 0x9E3779B97F4A7C15) & M64 or 1
        for _ in range(4): self.u32()
    def u32(self):
        x = self.s; x ^= x >> 12; x ^= (x << 25) & M64; x ^= x >> 27; self.s = x
        return ((x * 0x2545F4914F6CDD1D) & M64) >> 32
    def below(self, n): return self.u32() % n
    def rng(self, a, b): return a + self.below(b - a + 1)
    def chance(self, p): return (self.u32() / 4294967296.0) < p
    def choice(self, seq): return seq[self.below(len(seq))]


class BitWriter:
    def __init__(self): self.bits = []
    def put(self, v, n):
        assert 0 <= v < (1 << n) or n == 0, (v, n)
        for i in range(n - 1, -1, -1): self.bits.append((v >> i) & 1)
    def extend(self, other): self.bits += other.bits
    def n(self): return len(self.bits)
    def tobytes(self):
        b = self.bits + [0] * (-len(self.bits) % 8)
        return bytes(sum(b[i + j] << (7 - j) for j in range(8)) for i in range(0, len(b), 8))


class FitError(Exception): pass


# ------------------------------------------------------------------ band layout
def band_widths(ri, bt, mixed):
    """band widths in BITSTREAM order: long 22; short: 13 bands x 3 windows (band-major); mixed: n_long long widths, then short bands 3..12 x 3 windows"""
    if bt != 2: return list(SFB_LONG[ri])
    if mixed: return list(SFB_MIXED[ri][1])
    return [w for w in SFB_SHORT[ri] for _ in range(3)]


def n_long_short(ri, bt, mixed):
    """entries that are long bands, entries that are short (band x window) entries"""
    if bt != 2: return 22, 0
    if mixed: return SFB_MIXED[ri][0], len(SFB_MIXED[ri][1]) - SFB_MIXED[ri][0]
    return 0, 39


def region_edges(ri, bt, mixed, r0, r1):
    """line where region 1 and region 2 start (bitstream order). Window switching: fixed (region 0 = 8 entries, 9 for plain short blocks; region 1 to the end)"""
    w = band_widths(ri, bt, mixed)
    if bt == 0:
        e0 = min(576, sum(w[:r0 + 1])); return e0, min(576, e0 + sum(w[r0 + 1:r0 + 2 + r1]))
    n0 = 9 if (bt == 2 and not mixed) else 8
    return min(576, sum(w[:n0])), 576


# ------------------------------------------------------------------ scale-factor coding
def scf_layout(ver, bt, mixed, sfc, ist):
    """-> (counts[4], slens[4], row): scale factors per group and their widths. ist = 1 for the right channel of an intensity-stereo LSF frame"""
    typ = 0 if bt != 2 else (1 if mixed else 2)
    if ver == 1:
        return PARTS[typ][0:4], [SLEN1[sfc], SLEN1[sfc], SLEN2[sfc], SLEN2[sfc]], 0
    v, r = sfc >> ist, 0
    while True:
        row = ist * 3 + r
        mp = 1
        for m in LSF_MOD[row]: mp *= m
        if v < mp: break
        v -= mp; r += 1
    slens, mp = [0] * 4, 1
    for i in (3, 2, 1, 0):
        slens[i] = v // mp % LSF_MOD[row][i]; mp *= LSF_MOD[row][i]
    base = (ist * 3 + r + 1) * 4
    return PARTS[typ][base:base + 4], slens, r


def lsf_sfc(ist, r, digits, iscale=0):
    """inverse of scf_layout for LSF: row r of the set (0..2), digits = the four slen values"""
    off = 0
    for k in range(r):
        mp = 1
        for m in LSF_MOD[ist * 3 + k]: mp *= m
        off += mp
    v, mp = 0, 1
    for i in (3, 2, 1, 0):
        assert 0 <= digits[i] < LSF_MOD[ist * 3 + r][i]
        v += digits[i] * mp; mp *= LSF_MOD[ist * 3 + r][i]
    return ((off + v) << ist) | (iscale if ist else 0)


# ------------------------------------------------------------------ header and frame geometry
def frame_len(ver, br_idx, ri, padding):
    return (144 if ver == 1 else 72) * BR[1 if ver == 1 else 2][br_idx] * 1000 // RATES[ri] + padding


def si_size(ver, nch): return {(1, 1): 17, (1, 2): 32}.get((ver, nch), 9 if nch == 1 else 17)


def make_header(ver, crc, br_idx, ri, padding, mode, mode_ext, emphasis=0, private=0, copyright=0, original=0):
    h = 0xFFE00000 | (VBITS[ver] << 19) | (1 << 17) | ((0 if crc else 1) << 16) | (br_idx << 12) | ((ri % 3) << 10) | (padding << 9) | (private << 8) \
        | (mode << 6) | (mode_ext << 4) | (copyright << 3) | (original << 2) | emphasis
    return struct.pack(">I", h)


def crc16(data, crc=0xFFFF):
    for b in data:
        crc ^= b << 8
        for _ in range(8): crc = (((crc << 1) ^ 0x8005) & 0xFFFF) if crc & 0x8000 else ((crc << 1) & 0xFFFF)
    return crc


# ------------------------------------------------------------------ granule encoding
def pair_bits(t, x, y, w):
    """one big_values pair (x, y) with linbits and sign bits, selector t"""
    lb = LINBITS[t]
    ax, ay = min(abs(x), 15), min(abs(y), 15)
    c, l = ENC[t][(ax, ay)]
    w.put(c, l)
    for v, a in ((x, ax), (y, ay)):
        if a == 15 and lb: w.put(abs(v) - 15, lb)
        if v: w.put(1 if v < 0 else 0, 1)


def encode_granule(g, ri, ver, ist, scfsi_bits):
    """g: dict(bt, mixed, gg, sfc, scale, preflag, sbg[3], tabs[3], r0, r1, c1t, scf[transmitted scale factors], q[576], bv optional). scfsi_bits: 4 bits of this channel
    when this is granule 1 (the flagged groups are copied from granule 0 and not written). -> (BitWriter, side-info dict)"""
    bt, mixed = g["bt"], g["mixed"]
    counts, slens, _ = scf_layout(ver, bt, mixed, g["sfc"], ist)
    w = BitWriter()
    pos = 0
    for i in range(4):
        cnt = counts[i]
        if not cnt: break
        vals = g["scf"][pos:pos + cnt]; pos += cnt
        assert len(vals) == cnt
        if scfsi_bits & (8 >> i): continue
        for v in vals: w.put(v, slens[i])
    assert pos == len(g["scf"]), (pos, len(g["scf"]))
    q = g["q"]
    assert len(q) == 576
    last_big = max([i for i in range(576) if abs(q[i]) > 1] or [-1])
    bv = g.get("bv")
    if bv is None: bv = (last_big + 2) // 2
    assert 2 * bv > last_big and bv <= 288
    e0, e1 = region_edges(ri, bt, mixed, g["r0"], g["r1"])
    tabs = g["tabs"]
    for k, (a, b) in enumerate(((0, e0), (e0, e1), (e1, 576))):
        a2, b2 = a, min(b, 2 * bv)
        if a2 >= b2: continue
        t = tabs[k]
        assert not (bt and k == 2)
        assert t in XMAX, "selector %d carries values" % t
        for l in range(a2, b2, 2):
            lim = 15 + (1 << LINBITS[t]) - 1 if LINBITS[t] else XMAX[t]
            assert max(abs(q[l]), abs(q[l + 1])) <= lim, "value does not fit selector %d" % t
            pair_bits(t, q[l], q[l + 1], w)
    last_nz = max([i for i in range(576) if q[i]] or [-1])
    nq = (last_nz - 2 * bv) // 4 + 1 if last_nz >= 2 * bv else 0
    assert 2 * bv + 4 * nq <= 576
    tab = "B" if g["c1t"] else "A"
    for k in range(nq):
        quad = tuple(q[2 * bv + 4 * k + j] for j in range(4))
        assert all(abs(v) <= 1 for v in quad), "count1 value above 1"
        c, l = C1[tab][tuple(abs(v) for v in quad)]
        w.put(c, l)
        for v in quad:
            if v: w.put(1 if v < 0 else 0, 1)
    side = dict(part23=w.n(), bv=bv, gg=g["gg"], sfc=g["sfc"], bt=bt, mixed=mixed, tabs=list(tabs), sbg=list(g["sbg"]), r0=g["r0"], r1=g["r1"],
                preflag=g["preflag"], scale=g["scale"], c1t=g["c1t"])
    if side["part23"] >= 4096: raise FitError("part2_3_length does not fit 12 bits")
    return w, side


def write_side_info(ver, nch, mdb, scfsi, sides):
    w = BitWriter()
    if ver == 1:
        w.put(mdb, 9); w.put(0, 5 if nch == 1 else 3)
        for c in range(nch): w.put(scfsi[c], 4)
    else:
        w.put(mdb, 8); w.put(0, 1 if nch == 1 else 2)
    for gr in sides:
        for sd in gr:
            w.put(sd["part23"], 12); w.put(sd["bv"], 9); w.put(sd["gg"], 8); w.put(sd["sfc"], 4 if ver == 1 else 9)
            if sd["bt"]:
                w.put(1, 1); w.put(sd["bt"], 2); w.put(sd["mixed"], 1); w.put(sd["tabs"][0], 5); w.put(sd["tabs"][1], 5)
                for k in range(3): w.put(sd["sbg"][k], 3)
            else:
                w.put(0, 1)
                for k in range(3): w.put(sd["tabs"][k], 5)
                w.put(sd["r0"], 4); w.put(sd["r1"], 3)
            if ver == 1: w.put(sd["preflag"], 1)
            w.put(sd["scale"], 1); w.put(sd["c1t"], 1)
    b = w.tobytes()
    assert len(b) == si_size(ver, nch), (len(b), ver, nch)
    return b


# ------------------------------------------------------------------ stream assembly (frames, bit reservoir)
def build_frames(ri, mode, frames, br_idx=None):
    """frames: list of dict(grans=[[g_ch0, g_ch1], ...] one list per granule, mode_ext, scfsi=[a, b], crc, padding, emphasis, copyright, original, private_bit, mdb optional).
    Lays the granule data over the bit reservoir and returns (stream bytes, per-frame info). br_idx None: the smallest bitrate index that fits."""
    ver = VERSION_OF[ri]
    if br_idx is None:
        for b in range(1, 15):
            try: return build_frames(ri, mode, frames, b)
            except FitError: continue
        raise FitError("no bitrate fits")
    nch = 1 if mode == 3 else 2
    cap = 511 if ver == 1 else 255
    enc = []
    for f in frames:
        ist_on = bool(f.get("mode_ext", 0) & 1) and mode == 1
        scfsi = list(f.get("scfsi", [0, 0])) if ver == 1 else [0, 0]
        sides, data = [], BitWriter()
        for gi, grow in enumerate(f["grans"]):
            row = []
            for c in range(nch):
                bits, sd = encode_granule(grow[c], ri, ver, 1 if (ist_on and c == 1 and ver != 1) else 0, scfsi[c] if gi == 1 else 0)
                data.extend(bits); row.append(sd)
            sides.append(row)
        enc.append((sides, data, scfsi))
    area_pos, cur, main, heads, info = 0, 0, bytearray(), [], []
    for i, f in enumerate(frames):
        sides, data, scfsi = enc[i]
        pad = f.get("padding", 0)
        fl = frame_len(ver, br_idx, ri, pad)
        crc = f.get("crc", False)
        C = fl - 4 - (2 if crc else 0) - si_size(ver, nch)
        L = (data.n() + 7) // 8
        want = f.get("mdb")
        P = area_pos - want if want is not None else (area_pos if L <= C else area_pos + C - L)
        mdb = area_pos - P
        if P < cur or P + L > area_pos + C or mdb > cap or (i == 0 and mdb):
            raise FitError("frame %d does not fit at bitrate index %d (data %d bytes, area %d, reservoir %d)" % (i, br_idx, L, C, mdb))
        if len(main) < area_pos + C: main += bytes(area_pos + C - len(main))
        main[P:P + L] = data.tobytes()
        cur = P + L
        si = write_side_info(ver, nch, mdb, scfsi, sides)
        hdr = make_header(ver, crc, br_idx, ri, pad, mode, f.get("mode_ext", 0), f.get("emphasis", 0), f.get("private_bit", 0), f.get("copyright", 0), f.get("original", 0))
        heads.append((hdr, struct.pack(">H", crc16(hdr[2:] + si)) if crc else b"", si, area_pos, C))
        info.append(dict(mdb=mdb, bytes=fl, data_bytes=L))
        area_pos += C
    out = bytearray()
    for hdr, crcb, si, a, C in heads: out += hdr + crcb + si + bytes(main[a:a + C])
    return bytes(out), info


# ------------------------------------------------------------------ content generation
def gen_pairs(rng, t, n, extreme_first=False):
    """n pairs for selector t: values 0..xmax(t), escapes where the table has linbits (the first pair then holds the extreme escape value 15 + 2^linbits - 1)"""
    xm, lb = XMAX[t], LINBITS[t]
    vals = []
    for k in range(n):
        pr = []
        for j in range(2):
            if rng.chance(0.3): v = 0
            elif xm >= 15 and rng.chance(0.25): v = 15 + (rng.below(1 << lb) if lb else 0)
            else: v = rng.rng(1, max(1, xm))
            if extreme_first and k == 0 and lb: v = 15 + (1 << lb) - 1 if j == 0 else 15
            pr.append(-v if (v and rng.chance(0.5)) else v)
        vals.append(pr)
    return vals


def pick_gain(rng, q):
    mx = max([abs(v) for v in q] or [1]) or 1
    return max(1, min(255, int(round(214 + 4 * math.log2(0.05 / (mx ** (4 / 3))))) + rng.rng(-4, 4)))


def gen_granule(rng, ri, ver, bt, mixed, ist=0, zlim=None, is_min=None, **o):
    """One granule. Options: tabs, r0, r1, nbig (pairs), nq (count1 quads), c1t, sfc, scale, preflag, sbg. zlim: right channel of an intensity frame (no nonzero line at or above it);
    is_min: left channel of an intensity frame (values reach beyond this line)"""
    ws = bt != 0
    tabs = list(o.get("tabs") or [rng.choice(SELECTORS) for _ in range(3)])
    if ws: tabs = tabs[:2] + [0]
    r0 = o["r0"] if o.get("r0") is not None else rng.rng(1, 4)
    r1 = o["r1"] if o.get("r1") is not None else rng.rng(1, 4)
    if ws: r0 = r1 = 0
    e0, e1 = region_edges(ri, bt, mixed, r0, r1)
    nbig = o.get("nbig")
    if nbig is None: nbig = (e0 if ws else e1) // 2 + rng.rng(2, 10)
    if zlim: nbig = max(1, min(nbig, zlim // 2 - 2))
    if is_min: nbig = max(nbig, is_min // 2 + 4)
    nbig = min(nbig, 288)
    q = [0] * 576
    for k, (a, b) in enumerate(((0, e0), (e0, e1), (e1, 576))):
        a2, b2 = a, min(b, 2 * nbig)
        if a2 >= b2 or (ws and k == 2): continue
        for j, (x, y) in enumerate(gen_pairs(rng, tabs[k], (b2 - a2) // 2, extreme_first=True)): q[a2 + 2 * j], q[a2 + 2 * j + 1] = x, y
    c1t = o["c1t"] if "c1t" in o else rng.below(2)
    nq = o["nq"] if "nq" in o else rng.rng(0, 14)
    lim = zlim or 576
    nq = min(nq, max(0, (lim - 2 * nbig) // 4))
    for k in range(nq):
        for j in range(4):
            if rng.chance(0.45): q[2 * nbig + 4 * k + j] = rng.choice([-1, 1])
    if nq and not any(q[2 * nbig:2 * nbig + 4 * nq]): q[2 * nbig + 4 * nq - 1] = 1
    if zlim:
        for l in range(zlim, 576): q[l] = 0
        if not any(q[zlim - 8:zlim]): q[zlim - 2] = 1
    sfc = o.get("sfc")
    if sfc is None:
        if ver == 1: sfc = rng.below(16)
        else:
            row = rng.below(2) if (ist or bt == 2) else rng.below(3)       # rows 0..2 (row 2 = preflag, long blocks only; the intensity set stays below sfc 500)
            sfc = lsf_sfc(ist, row, [rng.below(LSF_MOD[ist * 3 + row][i]) for i in range(4)], rng.below(2))
    counts, slens, _ = scf_layout(ver, bt, mixed, sfc, ist)
    scf = [(rng.rng(0, (1 << slens[i]) - 1) if slens[i] else 0) for i in range(4) for _ in range(counts[i])]
    if ver == 1: preflag = o["preflag"] if "preflag" in o else (rng.below(2) if bt != 2 else 0)
    else: preflag = 1 if sfc >= 500 else 0
    sbg = [rng.below(8) for _ in range(3)] if bt == 2 else [0, 0, 0]
    return dict(bt=bt, mixed=mixed, gg=pick_gain(rng, q), sfc=sfc, scale=o["scale"] if "scale" in o else rng.below(2), preflag=preflag, sbg=sbg, tabs=tabs, r0=r0, r1=r1,
                c1t=c1t, scf=scf, q=q)


def set_is_positions(rng, g, ver, cut_entry):
    """right channel of an intensity frame: the scale factors of the entries at or above cut_entry become legal intensity positions (MPEG-1: 0..6, LSF: below the width maximum)"""
    counts, slens, _ = scf_layout(ver, g["bt"], g["mixed"], g["sfc"], 1 if ver != 1 else 0)
    pos = 0
    for i in range(4):
        for _ in range(counts[i]):
            if pos >= cut_entry:
                mx = (1 << slens[i]) - 1
                g["scf"][pos] = rng.rng(0, min(6, mx) if ver == 1 else max(0, mx - 1)) if mx else 0
            pos += 1


def legal_next(rng, prev, pshort=0.5):
    if prev in (0, 3): return 1 if rng.chance(0.35) else 0
    if prev == 1: return 2
    return 2 if rng.chance(pshort) else 3


def block_plan(rng, n, pshort=0.5, illegal_at=None):
    seq, prev = [], 0
    for k in range(n):
        nxt = (2 if prev == 0 else 0) if illegal_at == k else legal_next(rng, prev, pshort)
        seq.append(nxt); prev = nxt
    return seq


def gen_frames(rng, ri, mode, nframes, p=None):
    """random LEGAL frames exercising the features (p: options pshort, mixed, padding, crc, scfsi, same_blocks)"""
    p = p or {}
    ver = VERSION_OF[ri]
    nch = 1 if mode == 3 else 2
    ngr = 2 if ver == 1 else 1
    total = nframes * ngr
    mode_ext = [([3, 2, 1, 0, 2, 3, 1, 0][f % 8] if mode == 1 else 0) for f in range(nframes)]
    seqs = []
    for c in range(nch):
        seqs.append(seqs[0] if (c and (mode == 1 or p.get("same_blocks"))) else block_plan(rng, total, p.get("pshort", 0.5)))
    mix = []
    for c in range(nch):
        if c and mode == 1: mix.append(mix[0]); continue
        m, k = [0] * total, 0
        while k < total:
            if seqs[c][k] != 2: k += 1; continue
            e = k
            while e + 1 < total and seqs[c][e + 1] == 2: e += 1
            ok = ri != 8 and rng.chance(p.get("mixed", 0.5)) and not any(mode_ext[j // ngr] & 1 for j in range(k, e + 1))
            for j in range(k, e + 1): m[j] = 1 if ok else 0
            k = e + 1
        mix.append(m)
    frames = []
    for f in range(nframes):
        is_on = bool(mode_ext[f] & 1)
        grans = []
        for gi in range(ngr):
            k = f * ngr + gi
            if is_on:
                bt0 = seqs[0][k]
                widths = band_widths(ri, bt0, 0)
                cb = rng.rng(2, 14) if bt0 != 2 else rng.rng(2, 9)
                cut = cb + 1 if bt0 != 2 else 3 * (cb + 1)
                zlim = sum(widths[:cut])
            row = []
            for c in range(nch):
                bt, mx = seqs[c][k], mix[c][k]
                if is_on and c == 1:
                    g = gen_granule(rng, ri, ver, bt, mx, ist=1 if ver != 1 else 0, zlim=zlim, **({"sfc": 15} if ver == 1 else {}))
                    set_is_positions(rng, g, ver, cut)
                elif is_on: g = gen_granule(rng, ri, ver, bt, mx, is_min=zlim)
                else: g = gen_granule(rng, ri, ver, bt, mx)
                row.append(g)
            grans.append(row)
        fr = dict(grans=grans, mode_ext=mode_ext[f], padding=1 if rng.chance(p.get("padding", 0.25)) else 0, crc=rng.chance(p.get("crc", 0.25)),
                  emphasis=rng.below(4) if p.get("emphasis") else 0, copyright=rng.below(2), original=rng.below(2), scfsi=[0, 0])
        if ver == 1:   # scfsi: granule 1 reuses whole groups of granule 0 (long layouts only; never the right channel of an intensity frame)
            for c in range(nch):
                g0, g1 = grans[0][c], grans[1][c]
                if g0["bt"] != 2 and g1["bt"] != 2 and not (is_on and c == 1) and rng.chance(p.get("scfsi", 0.6)):
                    cn, _, _ = scf_layout(ver, 0, 0, g1["sfc"], 0)
                    pos = 0
                    for gidx in range(4):
                        if rng.chance(0.55):
                            fr["scfsi"][c] |= 8 >> gidx
                            g1["scf"][pos:pos + cn[gidx]] = g0["scf"][pos:pos + cn[gidx]]
                        pos += cn[gidx]
        frames.append(fr)
    return frames


# ------------------------------------------------------------------ corpus definition
def stream_tables(seed):
    """every selector (29) with extreme escapes, count1 A and B, many region splits; MPEG-1 44.1 stereo, long blocks only"""
    rng = Rng(seed)
    sels = SELECTORS + SELECTORS[:5]
    k, frames = 0, []
    for f in range(4):
        grans = []
        for gi in range(2):
            row = []
            for c in range(2):
                row.append(gen_granule(rng, 0, 1, 0, 0, tabs=[sels[(k + j) % len(sels)] for j in range(3)], r0=rng.rng(1, 5), r1=rng.rng(1, 5), c1t=(f + gi + c) & 1, nq=rng.rng(4, 12)))
                k += 3
            grans.append(row)
        frames.append(dict(grans=grans))
    return 0, 0, frames, {}


def stream_random(seed, ri, mode, nframes):
    rng = Rng(seed)
    return ri, mode, gen_frames(rng, ri, mode, nframes), {}


TOUR = [(0, 0), (0, 0), (1, 0), (2, 0), (2, 0), (3, 0), (0, 0), (1, 0), (2, 1), (2, 1), (3, 0), (1, 0), (2, 0), (3, 0), (0, 0), (0, 0)]


def stream_blocks(seed, ri, mode, nframes):
    """a fixed LEGAL tour of every block type incl. mixed (not at 8 kHz), the same for both channels"""
    rng = Rng(seed)
    ver, nch = VERSION_OF[ri], (1 if mode == 3 else 2)
    ngr = 2 if ver == 1 else 1
    frames = []
    for f in range(nframes):
        grans = []
        for gi in range(ngr):
            bt, mx = TOUR[(f * ngr + gi) % len(TOUR)]
            grans.append([gen_granule(rng, ri, ver, bt, 0 if ri == 8 else mx, nbig=rng.rng(20, 40), nq=rng.rng(2, 10)) for _ in range(nch)])
        frames.append(dict(grans=grans))
    return ri, mode, frames, {}


def stream_reservoir(seed, ri, mode, br_idx):
    """small frames then big ones: main_data_begin > 0 on the big frames"""
    rng = Rng(seed)
    ver, nch = VERSION_OF[ri], (1 if mode == 3 else 2)
    ngr = 2 if ver == 1 else 1
    frames = []
    for f in range(9):
        big = f % 3 == 2
        t = rng.choice([s for s in SELECTORS if XMAX[s] >= 7])
        frames.append(dict(grans=[[gen_granule(rng, ri, ver, 0, 0, nbig=(rng.rng(55, 80) if big else rng.rng(4, 8)), nq=(rng.rng(10, 25) if big else 1), tabs=[t] * 3)
                                   for _ in range(nch)] for _ in range(ngr)]))
    return ri, mode, frames, {}


def stream_container(seed, kind):
    """tags and info frames around ordinary frames (the Xing/Info/VBRI frames are silent frames)"""
    rng = Rng(seed)
    return 0, 1, gen_frames(rng, 0, 1, 5, dict(mixed=0.2)), dict(container=kind)


CORPUS = []


def _reg(name, fn, *a): CORPUS.append((name, fn, a))


_reg("tables_m1_44k_stereo", stream_tables, 101)
_reg("blocks_m1_44k_stereo", stream_blocks, 102, 0, 0, 8)
_reg("blocks_m1_48k_joint", stream_blocks, 103, 1, 1, 8)
_reg("blocks_m2_22k_stereo", stream_blocks, 104, 3, 0, 9)
_reg("blocks_m25_11k_mono", stream_blocks, 105, 6, 3, 9)
_reg("blocks_m25_8k_joint", stream_blocks, 106, 8, 1, 9)
for _i, (_ri, _n) in enumerate([(0, 8), (1, 8), (2, 8), (3, 10), (4, 10), (5, 10), (6, 10), (7, 10), (8, 10)]):
    _reg("random_%s_joint" % ["m1_44k", "m1_48k", "m1_32k", "m2_22k", "m2_24k", "m2_16k", "m25_11k", "m25_12k", "m25_8k"][_ri], stream_random, 200 + _i, _ri, 1, _n)
_reg("random_m1_44k_dual", stream_random, 220, 0, 2, 6)
_reg("random_m1_48k_mono", stream_random, 221, 1, 3, 8)
_reg("random_m1_32k_mono", stream_random, 222, 2, 3, 8)
_reg("random_m1_44k_mono", stream_random, 223, 0, 3, 8)
_reg("random_m2_24k_mono", stream_random, 224, 4, 3, 10)
_reg("random_m25_12k_stereo", stream_random, 225, 7, 0, 10)
_reg("reservoir_m1_44k_joint", stream_reservoir, 301, 0, 1, 4)
_reg("reservoir_m2_22k_stereo", stream_reservoir, 302, 3, 0, 7)
_reg("container_xing", stream_container, 401, "xing")
_reg("container_info_lame", stream_container, 402, "info_lame")
_reg("container_vbri", stream_container, 403, "vbri")
_reg("container_tags", stream_container, 404, "tags")


def build_stream(spec):
    name, fn, a = spec
    ri, mode, frames, opts = fn(*a)
    data, info = build_frames(ri, mode, frames, opts.get("br_idx"))
    kind = opts.get("container")
    if kind:
        ver, br = VERSION_OF[ri], (data[2] >> 4) & 15
        if kind in ("xing", "info_lame"):
            first = S.xing_frame(ver, mode, br, ri % 3, kind=b"Xing" if kind == "xing" else b"Info", frames=len(frames), nbytes=len(data), lame=(kind == "info_lame"))
            data = S.id3v2(120) + first + data
        elif kind == "vbri": data = S.vbri_frame(ver, mode, br, ri % 3, frames=len(frames), nbytes=len(data)) + data
        else: data = S.id3v2(60, footer=True) + data + S.apev2(40) + S.id3v1()
    return data


def build_illegal_stream(seed=900, ri=0):
    """NEGATIVE test stream, deliberately ILLEGAL: the block-type sequence goes from long straight to short and from short straight to long. A decoder may produce anything
    for it (minimp3's windowing does not match the standard on such sequences). Never part of the corpus or the coverage."""
    rng = Rng(seed)
    ver = VERSION_OF[ri]
    ngr = 2 if ver == 1 else 1
    seq = [0, 0, 2, 2, 0, 0, 3, 0]
    frames = [dict(grans=[[gen_granule(rng, ri, ver, seq[(f * ngr + gi) % len(seq)], 0, nbig=20, nq=4) for _ in range(2)] for gi in range(ngr)]) for f in range(4)]
    return build_frames(ri, 0, frames)[0]


# ------------------------------------------------------------------ parser (works on the bytes)
class BitReader:
    def __init__(self, buf): self.buf, self.total, self.big = buf, len(buf) * 8, (int.from_bytes(buf, "big") if buf else 0)
    def get(self, pos, n):
        if n == 0: return 0
        if pos < 0 or pos + n > self.total: raise EOFError
        return (self.big >> (self.total - pos - n)) & ((1 << n) - 1)


def skip_container(d):
    """-> (start, end) of the audio part: ID3v2 in front, ID3v1 and APEv2 behind are stripped (as the oracle does)"""
    p, left = 0, len(d)
    if left >= 10 and d[:3] == b"ID3":
        sz = 10 + ((d[6] << 21) | (d[7] << 14) | (d[8] << 7) | d[9]) + (10 if d[5] & 0x10 else 0)
        p = min(sz, left); left -= p
    if left >= 128 and d[p + left - 128:p + left - 125] == b"TAG": left -= 128
    if left >= 32 and d[p + left - 32:p + left - 24] == b"APETAGEX":
        sz = struct.unpack("<I", d[p + left - 20:p + left - 16])[0]; fl = struct.unpack("<I", d[p + left - 12:p + left - 8])[0]
        cut = sz + (32 if fl & 0x80000000 else 0)
        left = left - cut if cut <= left else 0
    return p, p + left


def parse_header(h):
    v = struct.unpack(">I", h)[0]
    if (v >> 21) != 0x7FF: return None
    vb, layer = (v >> 19) & 3, (v >> 17) & 3
    if vb == 1 or layer != 1: return None
    ver = BITS_VER[vb]
    br_idx, sr_idx = (v >> 12) & 15, (v >> 10) & 3
    if br_idx in (0, 15) or sr_idx == 3: return None
    return dict(ver=ver, crc=not ((v >> 16) & 1), br_idx=br_idx, ri={1: 0, 2: 3, 25: 6}[ver] + sr_idx, padding=(v >> 9) & 1, private=(v >> 8) & 1, mode=(v >> 6) & 3,
                mode_ext=(v >> 4) & 3, copyright=(v >> 3) & 1, original=(v >> 2) & 1, emphasis=v & 3)


def parse_side_info(ver, nch, si):
    r = BitReader(si)
    pos = 0
    def g(n):
        nonlocal pos
        v = r.get(pos, n); pos += n; return v
    if ver == 1: mdb = g(9); g(5 if nch == 1 else 3); scfsi = [g(4) for _ in range(nch)]
    else: mdb = g(8); g(1 if nch == 1 else 2); scfsi = [0, 0]
    sides = []
    for _ in range(2 if ver == 1 else 1):
        row = []
        for _c in range(nch):
            sd = dict(part23=g(12), bv=g(9), gg=g(8), sfc=g(4 if ver == 1 else 9))
            if g(1):
                sd["bt"] = g(2); sd["mixed"] = g(1); sd["tabs"] = [g(5), g(5), 0]; sd["sbg"] = [g(3), g(3), g(3)]; sd["r0"] = sd["r1"] = 0
            else:
                sd["bt"] = 0; sd["mixed"] = 0; sd["tabs"] = [g(5), g(5), g(5)]; sd["r0"] = g(4); sd["r1"] = g(3); sd["sbg"] = [0, 0, 0]
            sd["preflag"] = g(1) if ver == 1 else (1 if sd["sfc"] >= 500 else 0)
            sd["scale"] = g(1); sd["c1t"] = g(1)
            row.append(sd)
        sides.append(row)
    return mdb, scfsi, sides


def read_pair_code(rd, pos, t):
    code = 0
    for ln in range(1, 21):
        code = (code << 1) | rd.get(pos, 1); pos += 1
        if (ln, code) in DEC[t]: return DEC[t][(ln, code)], pos
    raise ValueError("no code in table %d" % t)


def decode_granule(rd, pos, end, ver, ri, sd, ist, scfsi_bits, prev_scf):
    """-> dict(q, scf, slen_of, row, err, nq, used (selectors with at least one pair), esc, escmax)"""
    res = dict(err=[], used=set(), esc={}, escmax={}, nq=0, q=[0] * 576, scf=[], slen_of=[], row=0)
    try:
        counts, slens, res["row"] = scf_layout(ver, sd["bt"], sd["mixed"], sd["sfc"], ist)
        p0 = 0
        for i in range(4):
            cnt = counts[i]
            if not cnt: break
            if scfsi_bits & (8 >> i) and prev_scf is not None: res["scf"] += prev_scf[p0:p0 + cnt]
            else:
                for _ in range(cnt): res["scf"].append(rd.get(pos, slens[i])); pos += slens[i]
            res["slen_of"] += [slens[i]] * cnt
            p0 += cnt
        q = res["q"]
        e0, e1 = region_edges(ri, sd["bt"], sd["mixed"], sd["r0"], sd["r1"])
        for k, (a, b) in enumerate(((0, e0), (e0, e1), (e1, 576))):
            a2, b2 = a, min(b, 2 * sd["bv"])
            if a2 >= b2: continue
            t = sd["tabs"][k]
            if sd["bt"] and k == 2: continue
            if t not in XMAX: res["err"].append("selector %d carries data" % t); return res
            res["used"].add(t)
            lb = LINBITS[t]
            for l in range(a2, b2, 2):
                (x, y), pos = read_pair_code(rd, pos, t)
                vals = []
                for v in (x, y):
                    if v == 15 and lb:
                        ex = rd.get(pos, lb); pos += lb; v += ex
                        res["esc"][t] = 1; res["escmax"][t] = max(res["escmax"].get(t, 0), ex)
                    if v:
                        if rd.get(pos, 1): v = -v
                        pos += 1
                    vals.append(v)
                q[l], q[l + 1] = vals
        l, tabc = 2 * sd["bv"], ("B" if sd["c1t"] else "A")
        while pos < end and l + 4 <= 576:
            code, quad = 0, None
            for ln in range(1, 7):
                code = (code << 1) | rd.get(pos + ln - 1, 1)
                if (ln, code) in C1D[tabc]: quad = C1D[tabc][(ln, code)]; break
            if quad is None: res["err"].append("count1 code"); break
            if pos + ln > end: break
            pos += ln
            for j, v in enumerate(quad):
                if v: q[l + j] = -1 if rd.get(pos, 1) else 1; pos += 1
            l += 4; res["nq"] += 1
        if pos != end: res["err"].append("part2_3_length mismatch (%d bits)" % (end - pos))
    except (EOFError, ValueError) as e:
        res["err"].append("decode: %s" % e)
    return res


def parse_stream(d):
    """-> list of frames: dict(hdr, nch, tag, errors, mdb, scfsi, sides, grans[gr][ch] = dict(side, dec)) or dict(error=...)"""
    a, b = skip_container(d)
    p, frames, seg, prev_scf = a, [], bytearray(), {}
    while p + 4 <= b:
        h = parse_header(d[p:p + 4])
        if not h: frames.append(dict(error="lost sync at byte %d" % p)); break
        nch = 1 if h["mode"] == 3 else 2
        fl = frame_len(h["ver"], h["br_idx"], h["ri"], h["padding"])
        if p + fl > b: frames.append(dict(error="truncated frame at byte %d" % p)); break
        fb = d[p:p + fl]
        off = 4 + (2 if h["crc"] else 0)
        si = fb[off:off + si_size(h["ver"], nch)]
        body = off + len(si)
        f = dict(hdr=h, nch=nch, pos=p, bytes=fl, tag=None, errors=[])
        for tg, o in ((b"Xing", body), (b"Info", body), (b"VBRI", 36)):
            if fb[o:o + 4] == tg: f["tag"] = tg.decode()
        if h["crc"] and struct.unpack(">H", fb[4:6])[0] != crc16(fb[2:4] + si): f["errors"].append("bad CRC")
        p += fl
        if f["tag"]: seg, prev_scf = bytearray(), {}; frames.append(f); continue
        mdb, scfsi, sides = parse_side_info(h["ver"], nch, si)
        f.update(mdb=mdb, scfsi=scfsi, sides=sides)
        start = len(seg); seg += fb[body:]
        frames.append(f)
        if start - mdb < 0: f["errors"].append("main_data_begin %d reaches before the stream data" % mdb); continue
        rd, pos, is_on = BitReader(bytes(seg)), (start - mdb) * 8, bool(h["mode_ext"] & 1) and h["mode"] == 1
        f["grans"] = []
        for gi, row in enumerate(sides):
            gr = []
            for c, sd in enumerate(row):
                dec = decode_granule(rd, pos, pos + sd["part23"], h["ver"], h["ri"], sd, 1 if (is_on and c == 1 and h["ver"] != 1) else 0, scfsi[c] if gi == 1 else 0,
                                     prev_scf.get(c) if gi == 1 else None)
                prev_scf[c] = dec["scf"]; pos += sd["part23"]
                f["errors"] += ["gr%d ch%d: %s" % (gi, c, e) for e in dec["err"]]
                gr.append(dict(side=sd, dec=dec))
            f["grans"].append(gr)
        if pos > len(seg) * 8: f["errors"].append("granule data beyond the frame")
    return frames


# ------------------------------------------------------------------ stereo bands and the expected spectrum
def is_info(frame, gr):
    """{entry index: intensity position} of the bands that use intensity stereo in granule gr, or None when the frame has no intensity flag. The standard's rule: bands above the
    last nonzero band of the right channel (per window for short blocks) use the right channel's scale factor as intensity position (< 7 MPEG-1, < 64 LSF); the last band
    has no scale factor and takes the one below it (default position when that band carries data: 3 for MPEG-1, 0 for LSF)."""
    h = frame["hdr"]
    if not (h["mode"] == 1 and h["mode_ext"] & 1): return None
    L, R = frame["grans"][gr]
    sd, ver = L["side"], h["ver"]
    widths = band_widths(h["ri"], sd["bt"], sd["mixed"])
    n_l, n_s = n_long_short(h["ri"], sd["bt"], sd["mixed"])
    nsfb = n_l + n_s
    q = R["dec"]["q"]
    maxb, pos = [-1, -1, -1], 0
    for i, w in enumerate(widths):
        if any(q[pos + k] or q[pos + k + 1] for k in range(0, w, 2)): maxb[i % 3] = i
        pos += w
    if n_l: maxb = [max(maxb)] * 3
    nblk = 3 if n_s else 1
    scf, slen_of = R["dec"]["scf"], R["dec"]["slen_of"]
    ist = [None] * (nsfb + 1)
    for i, v in enumerate(scf): ist[i] = None if (ver != 1 and slen_of[i] and v == (1 << slen_of[i]) - 1) else v
    for i in range(nblk):
        itop = nsfb - nblk + i
        ist[itop] = (3 if ver == 1 else 0) if maxb[i] >= itop - nblk else ist[itop - nblk]
    maxpos = 7 if ver == 1 else 64
    return {i: ist[i] for i in range(nsfb) if i > maxb[i % 3] and ist[i] is not None and ist[i] < maxpos}


def expected_spectra(frame, gr):
    """minimp3-unit spectra (requantised, after stereo processing, bitstream order) of the channels of granule gr, computed from the PARSED values with the standard's formulas
    (minimp3's units are half the standard's: its gain offset is 214 where the standard's is 210)"""
    h = frame["hdr"]
    ri = h["ri"]
    ms = h["mode"] == 1 and bool(h["mode_ext"] & 2)
    chans = []
    for c in range(frame["nch"]):
        sd, dec = frame["grans"][gr][c]["side"], frame["grans"][gr][c]["dec"]
        widths = band_widths(ri, sd["bt"], sd["mixed"])
        n_l, n_s = n_long_short(ri, sd["bt"], sd["mixed"])
        shift = 2 if sd["scale"] else 1
        x, pos = [0.0] * 576, 0
        for i, w in enumerate(widths):
            e = dec["scf"][i] if i < len(dec["scf"]) else 0
            if n_s and i >= n_l: e += sd["sbg"][(i - n_l) % 3] << (3 - shift)
            elif sd["preflag"] and not n_s and 11 <= i <= 20: e += PRETAB[i]
            ex = (sd["gg"] - 214 - (2 if ms else 0) - (e << shift)) / 4.0
            for l in range(pos, pos + w):
                v = dec["q"][l]
                if v: x[l] = math.copysign(abs(v) ** (4.0 / 3.0), v) * 2.0 ** ex
            pos += w
        chans.append(x)
    if len(chans) == 2:
        Lc, Rc = chans
        info = is_info(frame, gr)
        sd = frame["grans"][gr][0]["side"]
        pos = 0
        for i, w in enumerate(band_widths(ri, sd["bt"], sd["mixed"])):
            if info is not None and i in info:
                ip, s = info[i], (math.sqrt(2.0) if ms else 1.0)
                if h["ver"] == 1:
                    t = math.tan(ip * math.pi / 12.0) if ip < 6 else None
                    kl, kr = (t / (1 + t), 1 / (1 + t)) if t is not None else (1.0, 0.0)
                else:
                    kl, kr = 1.0, 2.0 ** (-(((ip + 1) >> 1) << (frame["grans"][gr][1]["side"]["sfc"] & 1)) / 4.0)
                    if ip & 1: kl, kr = kr, 1.0
                for l in range(pos, pos + w): xl = Lc[l]; Lc[l] = xl * kl * s; Rc[l] = xl * kr * s
            elif ms:
                for l in range(pos, pos + w): a, b = Lc[l], Rc[l]; Lc[l] = a + b; Rc[l] = a - b
            pos += w
    return chans


# ------------------------------------------------------------------ coverage
def analyse(parsed):
    """parsed: {name: frames} -> (items {key: count}, violations [str]); everything is measured on the parsed bytes"""
    items, viol, regions = {}, [], set()
    def add(k): items[k] = items.get(k, 0) + 1
    for name, frames in parsed.items():
        last = {}
        for fi, f in enumerate(frames):
            if "error" in f: viol.append("%s: %s" % (name, f["error"])); continue
            for e in f["errors"]: viol.append("%s frame %d: %s" % (name, fi, e))
            h = f["hdr"]
            add("rate:%d:mpeg%s" % (RATES[h["ri"]], VNAME[h["ver"]])); add("mode:" + MODE_NAMES[h["mode"]])
            if h["mode"] == 3: add("mode:mono:v" + VNAME[h["ver"]])
            if h["crc"]: add("crc")
            if h["padding"]: add("padding")
            if f["tag"]: add("container:" + f["tag"]); continue
            if h["mode"] == 1 and h["mode_ext"] & 2: add("ms")
            if h["mode"] == 1 and h["mode_ext"] == 3: add("ms+is")
            if f["mdb"] > 0:
                add("reservoir:" + ("mpeg1" if h["ver"] == 1 else "lsf")); items["mdb_max"] = max(items.get("mdb_max", 0), f["mdb"])
            if h["ver"] == 1:
                for c in range(f["nch"]):
                    for gidx in range(4):
                        if f["scfsi"][c] & (8 >> gidx): add("scfsi:g%d" % gidx)
            for gi, row in enumerate(f["grans"]):
                isb = is_info(f, gi)
                if isb:
                    add("is:" + ("mpeg1" if h["ver"] == 1 else "lsf"))
                    if h["ver"] == 1:
                        for ip in set(isb.values()): add("is_pos:%d" % ip)
                for c, g in enumerate(row):
                    sd, dec, bt = g["side"], g["dec"], g["side"]["bt"]
                    add("bt:%d" % bt)
                    if bt == 2: add("bt:mixed" if sd["mixed"] else "bt:short_plain")
                    if bt == 2 and sd["mixed"]: add("mixed:" + ("mpeg1" if h["ver"] == 1 else "lsf"))
                    prev = last.get(c, (0, 0))
                    if bt not in {0: (0, 1), 3: (0, 1), 1: (2,), 2: (2, 3)}[prev[0]]: viol.append("%s frame %d gr %d ch %d: ILLEGAL block-type sequence %d -> %d" % (name, fi, gi, c, prev[0], bt))
                    if bt == 2 and prev[0] == 2 and sd["mixed"] != prev[1]: viol.append("%s frame %d gr %d ch %d: mixed flag changes inside a short run" % (name, fi, gi, c))
                    last[c] = (bt, sd["mixed"])
                    for t in dec["used"]: add("sel:%d" % t)
                    for t in dec["esc"]: add("esc:%d" % t)
                    for t, ex in dec["escmax"].items():
                        if ex == (1 << LINBITS[t]) - 1: add("escmax:%d" % t)
                    if dec["nq"]: add("count1:" + ("B" if sd["c1t"] else "A"))
                    if sd["scale"]: add("scalefac_scale")
                    if bt == 2:
                        for w in range(3):
                            if sd["sbg"][w]: add("sbg:w%d" % w)
                    elif sd["preflag"]: add("preflag:" + ("mpeg1" if h["ver"] == 1 else "lsf"))
                    add("sfc:%d" % sd["sfc"]) if h["ver"] == 1 else add("lsf_row:%d" % dec["row"])
                    if bt == 0: regions.add((sd["r0"], sd["r1"]))
                    else: add("region:window_switching")
    items["region_splits"] = len(regions)
    return items, viol


MIN_REGION_SPLITS = 8


def required_items():
    req = ["rate:%d:mpeg%s" % (hz, VNAME[VERSION_OF[i]]) for i, hz in enumerate(RATES)]
    req += ["mode:stereo", "mode:joint", "mode:dual", "mode:mono", "mode:mono:v1", "mode:mono:v2", "mode:mono:v2.5"]
    req += ["sel:%d" % t for t in SELECTORS] + ["esc:%d" % t for t in SELECTORS if LINBITS[t]] + ["escmax:%d" % t for t in SELECTORS if LINBITS[t]]
    req += ["bt:0", "bt:1", "bt:2", "bt:3", "bt:mixed", "bt:short_plain", "mixed:mpeg1", "mixed:lsf", "region:window_switching"]
    req += ["ms", "ms+is", "is:mpeg1", "is:lsf"] + ["is_pos:%d" % i for i in range(7)]
    req += ["count1:A", "count1:B", "scfsi:g0", "scfsi:g1", "scfsi:g2", "scfsi:g3", "preflag:mpeg1", "preflag:lsf", "scalefac_scale", "sbg:w0", "sbg:w1", "sbg:w2"]
    req += ["sfc:%d" % i for i in range(16)] + ["lsf_row:%d" % i for i in range(3)]
    req += ["reservoir:mpeg1", "reservoir:lsf", "crc", "padding", "container:Xing", "container:Info", "container:VBRI"]
    return req


def coverage_missing(items, viol):
    miss = [k for k in required_items() if not items.get(k)]
    if items.get("region_splits", 0) < MIN_REGION_SPLITS: miss.append("region_splits>=%d (have %d)" % (MIN_REGION_SPLITS, items.get("region_splits", 0)))
    return miss + ["VIOLATION " + v for v in viol]


def coverage_text(items, viol, nstreams, nbytes):
    req = required_items()
    miss = coverage_missing(items, viol)
    lines = ["MP3 v2 stream builder coverage: %d streams, %d bytes" % (nstreams, nbytes),
             "required items: %d, covered: %d" % (len(req) + 1, len(req) + 1 - len([m for m in miss if not m.startswith("VIOLATION")])),
             "missing / violations: " + ("none" if not miss else "; ".join(miss)), ""]
    lines += ["  %-26s %s" % (k, items[k]) for k in sorted(items)]
    lines += ["", "not covered by design: mixed blocks at 8 kHz, free format, Layer I/II, bad CRC, corrupt frames (WP-21), intensity stereo in mixed blocks, private bits"]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ oracle checks
def oracle_check(path, frames, stage=False, tol=2e-5):
    """decode with the oracle; -> list of problems (empty = ok): frame count, rate, channels, and with stage=True the requantised spectrum of every granule against expected_spectra()"""
    import oracle
    probs = []
    dec_frames = [f for f in frames if "hdr" in f]
    with tempfile.TemporaryDirectory() as td:
        sp = Path(td) / "s.stage"
        info = oracle.decode(oracle.build_stage() if stage else oracle.build(), path, stage=sp if stage else None)
        if info["frames"] != len(dec_frames) or info["decoded"] != len(dec_frames):
            probs.append("oracle saw %d frames and decoded %d, the stream has %d" % (info["frames"], info["decoded"], len(dec_frames)))
        h = dec_frames[-1]["hdr"]
        if info["hz"] != RATES[h["ri"]]: probs.append("oracle rate %d, expected %d" % (info["hz"], RATES[h["ri"]]))
        if info["channels"] != dec_frames[-1]["nch"]: probs.append("oracle channels %d" % info["channels"])
        if stage and not probs:
            import ref_backend as R
            recs, k = R.read_stage(sp), 0
            if len(recs) != sum(2 if f["hdr"]["ver"] == 1 else 1 for f in dec_frames): return probs + ["stage dump has %d granules, unexpected" % len(recs)]
            for f in dec_frames:
                for gi in range(2 if f["hdr"]["ver"] == 1 else 1):
                    if not f["tag"]:
                        ex = expected_spectra(f, gi)
                        for c in range(f["nch"]):
                            got = recs[k]["ch"][c]["spec"]
                            scale = max(1e-30, max(abs(v) for v in got), max(abs(v) for v in ex[c]))
                            err = max(abs(got[i] - ex[c][i]) for i in range(576)) / scale
                            if err > tol: probs.append("granule %d ch %d: spectrum differs from the formula (%.2e of the peak)" % (k, c, err))
                    k += 1
    return probs


# ------------------------------------------------------------------ driver
def build_all(): return {spec[0]: build_stream(spec) for spec in CORPUS}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["build", "check", "report", "negative"])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--out", type=Path, default=CORPUS_DIR)
    a = ap.parse_args(argv)
    if a.cmd == "negative":
        a.out.mkdir(parents=True, exist_ok=True)
        p = a.out / "NEG_illegal_block_sequence.l3"; p.write_bytes(build_illegal_stream()); print("wrote", p); return 0
    if a.cmd == "report":
        streams = {Path(f).name: Path(f).read_bytes() for f in (a.files or sorted(str(x) for x in CORPUS_DIR.glob("*.l3")))}
    else: streams = build_all()
    parsed = {n: parse_stream(d) for n, d in streams.items()}
    items, viol = analyse(parsed)
    txt = coverage_text(items, viol, len(streams), sum(len(d) for d in streams.values()))
    miss = coverage_missing(items, viol)
    if a.cmd == "build":
        a.out.mkdir(parents=True, exist_ok=True)
        for old in a.out.glob("*.l3"): old.unlink()
        for n, d in streams.items(): (a.out / (n + ".l3")).write_bytes(d)
        man = dict(generator="tools/mp3_v2/stream_builder.py", note="regenerate with: python3 tools/mp3_v2/stream_builder.py build",
                   streams=[dict(name=n, builder=fn.__name__, args=list(args), bytes=len(streams[n]), sha256=hashlib.sha256(streams[n]).hexdigest()) for n, fn, args in CORPUS])
        (a.out / "MANIFEST.json").write_text(json.dumps(man, indent=1) + "\n")
        (a.out / "COVERAGE.txt").write_text(txt)
        print("\n".join(txt.splitlines()[:3]))
        return 1 if miss else 0
    if a.cmd == "check":
        bad = []
        for m in json.loads((a.out / "MANIFEST.json").read_text())["streams"]:
            d = streams.get(m["name"])
            if d is None or hashlib.sha256(d).hexdigest() != m["sha256"]: bad.append("stream %s differs from the manifest" % m["name"])
            elif (a.out / (m["name"] + ".l3")).read_bytes() != d: bad.append("committed file %s differs from the generator" % m["name"])
        for n, d in streams.items():
            with tempfile.NamedTemporaryFile(suffix=".l3") as tf:
                tf.write(d); tf.flush()
                bad += ["%s: %s" % (n, pr) for pr in oracle_check(tf.name, parsed[n], stage=True)]
        bad += miss
        print(txt.splitlines()[0]); print("\n".join(bad) if bad else "corpus ok: reproduced byte for byte, coverage complete, every stream decodes in the oracle with the expected spectrum")
        return 1 if bad else 0
    print(txt)
    return 1 if miss else 0


if __name__ == "__main__":
    sys.exit(main())
