#!/usr/bin/env python3
"""MP3 decoder v2 ("Mera"), WP-11: driver edge tests on the CURRENT Helix-based driver (fw2/cores/mp3_frames_core.h, mp3_trim.h, lame_tag.h).

These tests DEFINE what Mera must preserve (docs/features/MP3_V2_CONTRACT.md, rules M-nnn, named in every check). They run the real driver over the real Helix decoder, the
real stream reader and a card model (sim/mp3_driver_edge_harness.c), against an independent oracle: a whole-file Helix decode (sim/mp3_decode_host.c) with the trim applied from
a Python parse of the Xing/LAME tag, and a Python frame walker that finds the frames in the bytes without the driver. Streams come from the WP-08 corpus (tools/mp3_v2/corpus)
and from small seeded variants built here (tags, junk, tails, trims, deep bit reservoirs).

Everything here is GREEN on today's driver. Where the driver is wrong the test does NOT fail and the driver is NOT fixed: the case prints a "KNOWN DEFECT" line with its
reproducer (counted, listed in docs/features/MP3_V2_DRIVER_EDGE_FINDINGS.md). A defect that stops reproducing prints "defect no longer reproduces" (also not a failure).
"EXPECTED DIFFERENCE" lines are places where the contract deliberately changes today's behaviour (pre-roll length O2, error counting M-807).

Red cases first: the driver's own mutants (BUG=1 tag not skipped, 2 trim ignored, 3 window too small, 4 seek without warm-up, 5 landing not dropped, 7 sync trusted without
the next header) are built and every one must be caught by this file; so must a doctored comparison.
The six-file gapless set (Test Album, MP3 against FLAC) is skipped when the owner's test music is absent."""
import json, struct, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools/mp3_v2"))
from helix_tree import helix_tree
import synth_stream as SS

CORPUS = ROOT / "tools/mp3_v2/corpus"
H = helix_tree()          # pristine upstream Helix + third_party/libhelix-mp3/tau.patch
TMP = Path(tempfile.mkdtemp(prefix="mp3edge"))


# ------------------------------------------------------------------ reporting
class Rec:
    def __init__(self, quiet=False): self.quiet, self.fails, self.checks, self.defects, self.fixed, self.diffs, self.notes, self.log = quiet, 0, 0, [], [], [], [], []
    def check(self, name, ok, extra=""):
        self.checks += 1; self.log.append((name, bool(ok)))
        if not ok: self.fails += 1
        if not self.quiet: print(("ok   " if ok else "FAIL ") + name + (("  " + str(extra)) if (extra and not ok) else ""))
    def defect(self, did, rule, text, repro, reproduces, observed=""):
        if reproduces:
            self.defects.append(did)
            if not self.quiet: print(f"KNOWN DEFECT {did} [{rule}] {text} | reproducer: {repro} | observed: {observed}")
        else:
            self.fixed.append(did)
            if not self.quiet: print(f"defect no longer reproduces: {did} [{rule}] {text}")
    def contract(self, did, rule, text, observed=""):
        self.notes.append(did)
        if not self.quiet: print(f"CONTRACT NOTE {did} [{rule}] {text} | observed: {observed}")
    def diff(self, did, rule, text, observed=""):
        self.diffs.append(did)
        if not self.quiet: print(f"EXPECTED DIFFERENCE {did} [{rule}] {text} | observed: {observed}")


# ------------------------------------------------------------------ building and running
def cc(sources, exe, defs=()):
    r = subprocess.run(["cc", "-std=gnu11", "-O2", "-w"] + list(defs) + ["-I", str(exe.parent / "src"), "-I", str(H / "pub"), "-I", str(ROOT / "fw2/cores"), "-o", str(exe)] + [str(s) for s in sources],
                       capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    return exe


def helix_src(d):
    src = d / "src"; src.mkdir(parents=True)
    for f in list((H / "real").glob("*.c")) + list((H / "real").glob("*.h")): (src / f.name).write_bytes(f.read_bytes())
    (src / "assembly.h").write_bytes((ROOT / "sim/helix_host/assembly.h").read_bytes())
    for f in ("mp3dec.c", "mp3tabs.c"): (src / f).write_bytes((H / f).read_bytes())
    return [p for p in src.glob("*.c")]


def build(bug, tag=None):
    d = TMP / f"b{tag or bug}"; lib = helix_src(d)
    return cc([ROOT / "sim/mp3_driver_edge_harness.c"] + lib, d / "drv", [f"-DBUG={bug}"])


def build_ref():
    d = TMP / "ref"; lib = helix_src(d)
    return cc([ROOT / "sim/mp3_decode_host.c"] + lib, d / "ref")


class Drv:
    """one driver build; run() returns the report dict plus the PCM bytes the blocks carried"""
    def __init__(self, exe): self.exe, self.n = exe, 0
    def run(self, data, cap=24576, seed=1, lat=5000, jit=2000, seek=0, nout=0, tail=0, warm=-1):
        self.n += 1
        p, o = TMP / f"in{id(self)}.bin", TMP / f"out{id(self)}.pcm"
        p.write_bytes(data)
        r = subprocess.run([str(self.exe), str(p), str(o), str(cap), str(seed), str(lat), str(jit), str(seek), str(nout), str(tail), str(warm)], capture_output=True, text=True)
        d = {k: int(v) for k, v in (l.split("=") for l in r.stdout.split())}
        d["pcm"] = o.read_bytes()
        return d


REF = None
def ref_decode(data):
    """whole-file Helix decode (no driver): the PCM, and its channel count"""
    p = TMP / "ref_in.bin"; p.write_bytes(data)
    r = subprocess.run([str(REF), str(p)], capture_output=True)
    words = r.stderr.decode().split()
    ch = int(words[3]) if len(words) > 3 else 0
    return r.stdout, ch, int(words[1]) if words else 0


# ------------------------------------------------------------------ the independent oracle: frame walker, tag parse, trim
BITR = {1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320], 2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
RATE = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def hdr_info(h):
    """-> dict for a Layer III header at h[0:4], None when not one (free format and bad indices included)"""
    if len(h) < 4 or h[0] != 0xFF or (h[1] & 0xE0) != 0xE0: return None
    v, layer, br, sr = (h[1] >> 3) & 3, (h[1] >> 1) & 3, h[2] >> 4, (h[2] >> 2) & 3
    if v == 1 or layer != 1 or br in (0, 15) or sr == 3: return None
    ver = 1 if v == 3 else 2
    kbps, rate = BITR[ver][br], RATE[v][sr]
    n = (144 if ver == 1 else 72) * kbps * 1000 // rate + ((h[2] >> 1) & 1)
    ch = 1 if (h[3] >> 6) == 3 else 2
    return dict(len=n, ver=ver, v=v, kbps=kbps, rate=rate, ch=ch, spf=1152 if ver == 1 else 576, crc=not (h[1] & 1))


def tag_kind(b, off, hi):
    side = {(1, 1): 17, (1, 2): 32}.get((hi["ver"], hi["ch"]), 9 if hi["ch"] == 1 else 17)
    base = off + 4 + (2 if hi["crc"] else 0) + side
    for i in range(0, 64):
        if b[off + 4 + i:off + 8 + i] in (b"Xing", b"Info"): return b[off + 4 + i:off + 8 + i].decode()
    if b[off + 36:off + 40] == b"VBRI": return "VBRI"
    return None


def skip_id3v2(b):
    if b[:3] != b"ID3": return 0
    return 10 + ((b[6] << 21) | (b[7] << 14) | (b[8] << 7) | b[9]) + (10 if b[5] & 0x10 else 0)


def walk(b):
    """frames found by walking the bytes (no driver, no Helix): [(offset, header info, tag kind)] from the end of the ID3v2 tag until the first position that is not a header"""
    p, out = skip_id3v2(b), []
    while p + 4 <= len(b):
        hi = hdr_info(b[p:p + 4])
        if not hi or p + hi["len"] > len(b): break
        out.append((p, hi, tag_kind(b, p, hi) if not out else None)); p += hi["len"]
    return out


def model_frames(b):
    """a Python model of the driver's acceptance rule (mp3d_confirm), written from the contract's M-703/M-709/M-711 text, not from the C: scan byte by byte for a valid Layer III
    header; accept it when the next header sits where this one says the frame ends (same version, layer and sample-rate index), or when fewer than len + 4 bytes remain, or when
    fewer than 400 bytes follow the frame at the end of the file; otherwise skip one byte. -> the list of accepted frame offsets"""
    p, out = skip_id3v2(b), []
    while p + 4 <= len(b):
        hi = hdr_info(b[p:p + 4])
        if hi is None: p += 1; continue
        rem = len(b) - p; n = hi["len"]
        if rem < n + 4: ok = True
        else:
            nx = b[p + n:p + n + 3]
            ok = nx[0] == 0xFF and (nx[1] & 0xFE) == (b[p + 1] & 0xFE) and (nx[2] & 0x0C) == (b[p + 2] & 0x0C)
            if not ok: ok = rem - n < 400
        if ok and rem >= n: out.append(p); p += n
        elif ok: break
        else: p += 1
    return out


def lame_numbers(b, off, hi):
    """(frames, delay, padding) of the Xing/Info frame at `off`, from the bytes (0s when absent)"""
    for i in range(off + 4, off + 4 + 64):
        if b[i:i + 4] in (b"Xing", b"Info"):
            fl = int.from_bytes(b[i + 4:i + 8], "big"); e = i + 8; fr = 0
            if fl & 1: fr = int.from_bytes(b[e:e + 4], "big"); e += 4
            if fl & 2: e += 4
            if fl & 4: e += 100
            if fl & 8: e += 4
            x = b[e + 21:e + 24]
            if len(x) < 3 or any(c < 0x20 or c > 0x7E for c in b[e:e + 4]): return fr, 0, 0
            return fr, (x[0] << 4) | (x[1] >> 4), ((x[1] & 15) << 8) | x[2]
    return 0, 0, 0


def trim_window(b, found):
    """-> (S, P) in decoded-stream pairs when mp3_trim_cfg would trim this file, else None; computed here from the formula of mp3_trim.h, not by calling it"""
    if not found or found[0][2] not in ("Xing", "Info"): return None
    fr, de, pa = lame_numbers(b, found[0][0], found[0][1]); spf = found[0][1]["spf"]
    if not fr or (not de and not pa) or pa < 529 or de + pa >= fr * spf: return None
    return spf + de + 529, fr * spf - de - pa


def expected_pcm(data, ref_pcm, ch):
    """what the driver must deliver: the whole-file decode with the gapless trim cut out when the tag asks for it"""
    f = walk(data); w = trim_window(data, f)
    if w is None: return ref_pcm
    S, P = w
    return ref_pcm[S * ch * 2:(S + P) * ch * 2]


# ------------------------------------------------------------------ stream material
def corpus():
    m = json.load((CORPUS / "MANIFEST.json").open())
    return {s["name"]: (CORPUS / (s["name"] + ".l3")).read_bytes() for s in m["streams"]}


def id3v2(size, body=None, flags=0, footer=False, ver=3):
    body = body if body is not None else b"\x00" * size
    assert len(body) == size
    sz = SS.synchsafe(size)
    out = b"ID3" + bytes([ver, 0, flags | (0x10 if footer else 0)]) + sz + body
    if footer: out += b"3DI" + bytes([ver, 0, flags | 0x10]) + sz
    return out


def pad_bytes(n, seed=7, ff=False):
    x, o = seed, bytearray()
    while len(o) < n:
        x = (x * 1664525 + 1013904223) & 0xFFFFFFFF; b = (x >> 16) & 0xFF
        o.append(b if ff or b != 0xFF else 0x55)
    return bytes(o)


def info_frame(a_first_hdr, kind=b"Info", frames=8, delay=576, padding=1100, lame=True, mode=None):
    """a Xing/Info frame in the geometry of the audio frame whose header is given (so the frame sizes line up)"""
    hi = hdr_info(a_first_hdr); br_idx, sr_idx = a_first_hdr[2] >> 4, (a_first_hdr[2] >> 2) & 3
    mode = (a_first_hdr[3] >> 6) if mode is None else mode
    return SS.xing_frame(hi["ver"], mode, br_idx, sr_idx, kind=kind, frames=frames, nbytes=40000, toc=False, delay=delay, padding=padding, lame=lame)


def audio(c, name):
    """a corpus stream's frames only (no container)"""
    d = c[name]; f = walk(d); a = d[f[0][0]:f[-1][0] + f[-1][1]["len"]]; return a, walk(a)


# ------------------------------------------------------------------ deep reservoir streams (pre-roll stress); the WP-08 builder with the main_data_begin of every frame forced
def deep_stream(ri, mode, br_idx, nframes=34, seed=900):
    import stream_builder as SB
    rng = SB.Rng(seed); ver = SB.VERSION_OF[ri]; nch = 1 if mode == 3 else 2; ngr = 2 if ver == 1 else 1; cap = 511 if ver == 1 else 255
    C = SB.frame_len(ver, br_idx, ri, 0) - 4 - SB.si_size(ver, nch)
    frames, cur = [], 0
    for f in range(nframes):
        grans = [[SB.gen_granule(rng, ri, ver, 0, 0, nbig=1, nq=0, sfc=0, preflag=0, tabs=[1, 1, 1]) for _ in range(nch)] for _ in range(ngr)]
        L = 0
        for gi, row in enumerate(grans):
            for c in range(nch): L += SB.encode_granule(row[c], ri, ver, 0, 0)[0].n()
        L = (L + 7) // 8; area = f * C
        mdb = min(cap, area - cur) if f else 0
        frames.append(dict(grans=grans, mdb=mdb)); cur = area - mdb + L
    return SB.build_frames(ri, mode, frames, br_idx)[0]


def formula_preroll(ver, ch, kbps, rate):
    """contract section 6 / M-602: ceil(R / p) + 1, p the payload of the unpadded frame"""
    R = 511 if ver == 1 else 255
    side = {(1, 1): 17, (1, 2): 32}.get((ver, ch), 9 if ch == 1 else 17)
    p = (144 if ver == 1 else 72) * kbps * 1000 // rate - 4 - side
    return -(-R // p) + 1


# ------------------------------------------------------------------ suites
def suite_core(R, D, A_hdr_stream):
    """checks that catch the driver's own mutants (run on every build); returns nothing, records in R"""
    A, Af = A_hdr_stream
    base = D.run(A)
    # ID3v2 skipped by a seek, even with whole frames inside the tag (M-705)
    body = A[:Af[3][0]] * 1                                                    # the first three frames of the audio, as tag content
    tg = id3v2(len(body), body)
    r = D.run(tg + A)
    R.check("M-705 ID3v2 whose body holds three whole frames is skipped by a seek (PCM and tag_bytes)", r["pcm"] == base["pcm"] and r["tag"] == len(tg), (r["tag"], len(tg), r["pairs_out"], base["pairs_out"]))
    # junk + a fake header with a valid-looking frame length but nothing after it (M-711)
    fake = b"\xFF\xFB\x90\x00" + pad_bytes(96, 5)
    cut = Af[4][0]
    r = D.run(A[:cut] + fake + A[cut:])
    R.check("M-711 a fake frame header between two frames is not decoded (PCM equals the clean decode)", r["pcm"] == base["pcm"], (r["pairs_out"], base["pairs_out"]))
    # trim (M-404, M-707)
    inf = info_frame(A[:4], frames=len(Af), delay=576, padding=1100)
    T = inf + A
    ref_pcm, ch, _ = ref_decode(T); want = expected_pcm(T, ref_pcm, ch)
    r = D.run(T)
    R.check("M-404 Info/LAME file: driver PCM equals the whole-file decode with S = spf + delay + 529, P = frames x spf - delay - padding", r["pcm"] == want and len(want) > 0 and r["trimmed"] == 1, (len(r["pcm"]), len(want)))
    # a frame needing the full window (32 kHz, 320 kb/s, padded: 1441 bytes; M-702)
    big = max_frame_stream()
    rb = D.run(big); fb = walk(big)
    R.check("M-702 frames of the maximum size (1441 bytes) are all found and decoded", rb["status"] == 1 and rb["frames"] == len(fb) and rb["pairs_out"] == len(fb) * 1152, (rb["status"], rb["frames"], len(fb)))
    # seek (M-601, M-604) on the deep-reservoir stream: pre-roll 5 is enough for 128 kb/s
    seek_core(R, D)


_MAXF = None
def max_frame_stream():
    global _MAXF
    if _MAXF is None:
        import stream_builder as SB
        rng = SB.Rng(77)
        frames = [dict(grans=[[SB.gen_granule(rng, 2, 1, 0, 0, nbig=40, nq=4) for _ in range(2)] for _ in range(2)], padding=1) for _ in range(6)]
        _MAXF = SB.build_frames(2, 0, frames, 14)[0]
        assert len(_MAXF) == 6 * 1441, len(_MAXF)
    return _MAXF


_SEEKCACHE = {}
def seek_streams():
    if not _SEEKCACHE:
        _SEEKCACHE["m1_44k_st_128k"] = deep_stream(0, 0, 9, nframes=40)
    return _SEEKCACHE


def exact_from(D, data, T, warm=-1, want=None, shifts=(0,)):
    """seek to pair T (warm frames of pre-roll) and compare the driver's output with the continuous decode from the landed position; -> (ok, shift in frames or None, report)"""
    cont = want if want is not None else D.run(data)
    ch, spf = cont["ch"], cont["spf"]
    r = D.run(data, seek=T, warm=warm)
    got = r["pcm"]
    for k in shifts:
        a = T + k * spf
        if a >= 0 and len(got) > 0 and got == cont["pcm"][a * ch * 2:a * ch * 2 + len(got)] and a * ch * 2 + len(got) == len(cont["pcm"]): return True, k, r
    return False, None, r


def seek_core(R, D):
    s = seek_streams()["m1_44k_st_128k"]; cont = D.run(s); spf = cont["spf"]
    ok = all(exact_from(D, s, f * spf + 300, want=cont)[0] for f in (7, 12, 20, 33))
    R.check("M-601 seek with the driver's pre-roll: output from a target equals the continuous decode from there (128 kb/s deep-reservoir stream, bit-exact)", ok)
    # deep stream at 32 kb/s needs more than MP3D_WARM: the continuous decode itself must be right, the seek is the question (reported below, not asserted here)
    d32 = deep_stream(0, 0, 1, nframes=34); c32 = D.run(d32)
    R.check("M-403 32 kb/s deep-reservoir stream: whole-stream decode delivers every frame", c32["frames"] == 34 and c32["pairs_out"] == 34 * 1152 and c32["errors"] == 0, (c32["frames"], c32["pairs_out"], c32["errors"]))
    ok32, _, _ = exact_from(D, d32, 25 * 1152 + 300, warm=9, want=c32)
    R.check("M-602 32 kb/s stream: a pre-roll of the contract's ceil(511/68)+1 = 9 frames lands bit-exact", ok32)
    ok0, _, _ = exact_from(D, d32, 25 * 1152 + 300, warm=0, want=c32)
    R.check("M-601 32 kb/s stream: a seek WITHOUT pre-roll is NOT exact (the test can tell a missing warm-up)", not ok0)


def main():
    global REF
    R = Rec()
    REF = build_ref()
    exe0 = build(0); D = Drv(exe0)
    c = corpus()
    A_data, Af = audio(c, "random_m1_44k_joint")
    A = (A_data, Af)

    # ---- red cases first: mutants of the driver and a doctored comparison must be caught
    print("== red cases (mutants of the driver are built and must be caught) ==")
    for bug, name in ((1, "ID3v2 tag not skipped"), (2, "trim ignored"), (3, "frame window too small"), (4, "seek without warm-up"), (5, "seek landing not dropped"), (7, "sync word trusted without the next header")):
        RM = Rec(quiet=True); Dm = Drv(build(bug))
        suite_core(RM, Dm, A)
        R.check(f"red: driver mutant BUG={bug} ({name}) is caught", RM.fails > 0, [n for n, ok in RM.log if not ok])
    base = D.run(A_data); doctored = bytearray(base["pcm"]); doctored[len(doctored) // 2] ^= 1
    R.check("red: a one-bit change in the delivered PCM is seen by the comparison used everywhere below", bytes(doctored) != base["pcm"])

    print("== core checks on today's driver ==")
    suite_core(R, D, A)

    # ---- corpus: frame-count invariant, M-701 accept set, MPEG-2.5, whole-file equality
    print("== corpus: frame count, pairs, whole-file equality ==")
    m25 = []
    for name, data in c.items():
        f = walk(data); r = D.run(data); rp, rch, _ = ref_decode(data)
        if f[0][1]["v"] == 0:
            m25.append((name, len(f), r["pairs_out"])); continue
        spf = f[0][1]["spf"]; w = trim_window(data, f)
        R.check(f"M-403 {name}: frames decoded ({r['frames']}) == frames found by walking the bytes ({len(f)})", r["frames"] == len(f) and r["status"] == 1, (r["frames"], len(f), r["status"]))
        want_pairs = w[1] if w else len(f) * spf
        R.check(f"M-403 {name}: pairs delivered ({r['pairs_out']}) == {'P of the trim' if w else 'frames x spf'} ({want_pairs}), and the PCM holds exactly that many", r["pairs_out"] == want_pairs and len(r["pcm"]) == want_pairs * r["ch"] * 2, (r["pairs_out"], want_pairs))
        R.check(f"M-401 {name}: driver PCM equals the whole-file Helix decode (trim applied)", r["pcm"] == expected_pcm(data, rp, rch) and len(r["pcm"]) > 0)
    R.check("M-701 the MPEG-2.5 corpus streams end cleanly (EOF, no error state)", all(D.run(c[n])["status"] == 1 for n, _, _ in m25) and len(m25) > 0)
    R.defect("DEF-1", "M-704", "MPEG-2.5 is not decoded: Helix's sync is 12 bits, so no frame of an 11/12/8 kHz stream is found (silent skip, status EOF)",
             "tools/mp3_v2/corpus/{" + ",".join(n for n, _, _ in m25) + "}.l3 through p2_mp3_harness", all(p == 0 and fr > 0 for _, fr, p in m25) and len(m25) > 0, f"{len(m25)} streams, 0 pairs, frames present: {[fr for _, fr, _ in m25]}")

    # ---- Xing without LAME numbers (discrepancy 12)
    x = D.run(c["container_xing"]); fx = walk(c["container_xing"])
    R.check("M-707 Xing frame found: frame count read (xing=5) and the tag frame is the first frame", x["xing"] == 5 and fx[0][2] == "Xing", x["xing"])
    R.check("M-403 untrimmed Xing file: pairs delivered = (frames + 1) x spf (the tag frame is decoded as spf of silence)", x["pairs_out"] == (x["xing"] + 1) * 1152 and x["trimmed"] == 0)
    R.check("M-401 the Xing frame decodes to exact silence (first spf pairs all zero)", x["pcm"][:1152 * 4] == bytes(1152 * 4))
    R.defect("DEF-2", "disc.12", "untrimmed Xing/Info file: pairs_total (the P3 expectation) = frames x spf leaves out the tag frame, whose spf pairs of silence the driver does output",
             "tools/mp3_v2/corpus/container_xing.l3", x["pairs_total"] != x["pairs_out"], f"pairs_total {x['pairs_total']}, pairs_out {x['pairs_out']} (difference {x['pairs_out'] - x['pairs_total']} = spf)")

    # ---- VBRI (M-408, M-708)
    v = D.run(c["container_vbri"]); fv = walk(c["container_vbri"])
    R.check("M-408 VBRI file is not trimmed and delivers (frames + 1) x spf pairs", v["trimmed"] == 0 and v["pairs_out"] == len(fv) * 1152 and v["frames"] == len(fv))
    R.check("M-401 the VBRI frame of the corpus decodes to exact silence (side information is zero)", v["pcm"][:1152 * 4] == bytes(1152 * 4))
    R.defect("DEF-3", "M-708", "a VBRI frame is not recognised (mp3d_parse_info looks only for 'Xing'/'Info'): it is decoded by Helix as an audio frame, its frame count is not read (xing=0, pairs_total=0)",
             "tools/mp3_v2/corpus/container_vbri.l3", fv[0][2] == "VBRI" and v["xing"] == 0 and v["pairs_total"] == 0, f"xing={v['xing']} pairs_total={v['pairs_total']}; the frame's PCM is silent only because its side information is zero")

    # ---- ID3v2 variants (M-705, M-706)
    print("== ID3v2 ==")
    base = D.run(A_data)
    frames3 = A_data[:Af[3][0]]
    cases = [("size 0", id3v2(0), 10), ("with footer (flag 0x10): footer bytes counted", id3v2(300, footer=True), 10 + 300 + 10),
             ("with extended header (flag 0x40) holding whole frames", id3v2(len(frames3) + 20, b"\x00\x00\x00\x06\x01\x00\x00\x00\x00\x00" + frames3 + pad_bytes(10, 3), flags=0x40), 10 + len(frames3) + 20),
             ("unsynchronisation (flag 0x80), 0xFF 0x00 pairs and false syncs in the body", id3v2(400, (b"\xFF\x00" * 50) + (b"\xFF\xFB\x90\x00" * 75), flags=0x80), 10 + 400),
             ("footer and extended header together", id3v2(120, b"\x00\x00\x00\x06\x01\x00\x00\x00\x00\x00" + pad_bytes(110, 9), flags=0x40, footer=True), 10 + 120 + 10),
             ("ID3v2.4 header (version byte 4)", id3v2(64, pad_bytes(64, 11), ver=4), 10 + 64),
             ("cover-sized tag (300,000 bytes) with whole frames inside", id3v2(300000, frames3 + pad_bytes(300000 - len(frames3), 13, ff=True)), 10 + 300000)]
    for label, tg, tagb in cases:
        for cap in (24576, 8192 + 7):
            r = D.run(tg + A_data, cap=cap)
            R.check(f"M-705 ID3v2 {label} (ring {cap}): PCM equals the tagless decode, tag_bytes = {tagb}", r["pcm"] == base["pcm"] and r["tag"] == tagb, (r["tag"], tagb, r["pairs_out"], base["pairs_out"]))
    gap = id3v2(100) + bytes(417)
    r = D.run(gap + A_data)
    R.check("M-706 417 zero bytes after the tag are junk for the sync search (PCM equal, first_off = tag + 417)", r["pcm"] == base["pcm"] and r["first_off"] == 110 + 417, (r["first_off"], r["pairs_out"]))
    r = D.run(id3v2(100) + id3v2(60) + A_data)
    R.check("M-706 a second ID3v2 tag after the first is junk for the sync search (PCM equal)", r["pcm"] == base["pcm"] and r["skipped"] >= 70, (r["skipped"], r["pairs_out"]))
    r = D.run(bytes(200) + A_data)
    R.check("M-706 non-frame bytes before the first frame (no tag) are skipped and never decoded; first_off after them", r["pcm"] == base["pcm"] and r["first_off"] == 200 and r["skipped"] == 200, (r["first_off"], r["skipped"]))

    # ---- junk between and after frames (M-711, M-403)
    print("== junk ==")
    def junk_case(label, data, expect_clean):
        r = D.run(data); mf = model_frames(data)
        R.check(f"M-711 {label}: frames decoded ({r['frames']}) == the acceptance model's ({len(mf)}); every accepted frame is delivered (pairs between (frames - errors) and frames x spf); clean EOF",
                r["frames"] == len(mf) and (r["frames"] - r["errors"]) * 1152 <= r["pairs_out"] <= r["frames"] * 1152 and r["status"] == 1, (r["frames"], len(mf), r["pairs_out"], r["errors"]))
        if expect_clean: R.check(f"M-711 {label}: nothing is lost: every frame decoded, PCM equal to the clean decode", r["pcm"] == base["pcm"] and r["frames"] == len(Af), (r["frames"], len(Af)))
        return r, len(mf)
    lossy = []
    for label, junk in (("1 byte", b"\x00"), ("3 bytes", pad_bytes(3, 21)), ("777 pseudo-random bytes without 0xFF", pad_bytes(777, 23)), ("500 random bytes with 0xFF allowed", pad_bytes(500, 25, ff=True)),
                        ("1500 bytes (more than the frame window)", pad_bytes(1500, 29))):
        junk_case(f"junk ({label}) at the very start of the file", junk + A_data, True)
        for where in (3, len(Af) - 1):
            off = Af[where][0]
            r, nm = junk_case(f"junk ({label}) before frame {where}", A_data[:off] + junk + A_data[off:], False)
            if nm < len(Af): lossy.append((label, where, nm))
    off = Af[3][0]
    junk_case("a fake header with a plausible length and no frame behind it, before frame 3", A_data[:off] + b"\xFF\xFB\x90\x00" + pad_bytes(96, 27) + A_data[off:], True)
    off = Af[-1][0]; fk = A_data[:off] + b"\xFF\xFB\x90\x00" + pad_bytes(96, 27) + A_data[off:]
    r = D.run(fk); rpk, _, nrefk = ref_decode(fk)
    R.check("M-308 a fake header 100 bytes before the end (a 417-byte frame cannot fit) is accepted by the at-end rule, fails to decode and ends the file: the driver delivers exactly what whole-file Helix delivers (both lose the real last frame; v2's DROPPED rule is the remedy)",
            r["status"] == 1 and r["frames"] == nrefk and r["pcm"] == rpk, (r["frames"], nrefk, r["errors"]))
    off = Af[3][0]
    r = D.run(A_data[:off] + pad_bytes(777, 31) + A_data[off:])
    R.check("M-711 junk is skipped one byte at a time: skipped bytes = the junk (777) plus the one frame before it that the confirmation rejected (" + str(Af[2][1]["len"]) + ")", r["skipped"] == 777 + Af[2][1]["len"], r["skipped"])
    R.defect("DEF-12", "M-711", "junk between two frames costs the frame BEFORE the junk: its confirmation reads the junk as 'no next header' and rejects it (any junk of 1 byte or more in the middle of a file; Helix without confirmation loses nothing)",
             "tools/mp3_v2/corpus/random_m1_44k_joint.l3 frames with one 0x00 byte inserted before frame 3", any(w == 3 and l == "1 byte" for l, w, _ in lossy), f"frames lost by case (label, before frame, frames kept of {len(Af)}): {lossy}")
    R.contract("CN-3", "M-709/M-711", "M-709 says tail output 'equals Helix's' and M-711 says resync happens 'within the same byte count as Helix': both hold only while the byte after a frame is a header or the file ends within 400 bytes; one junk byte between frames or a 400-byte tail costs a whole frame that Helix keeps (DEF-4, DEF-11, DEF-12: one cause, the next-header confirmation)", "see DEF-4, DEF-11, DEF-12")
    rjh, _, nref = ref_decode(A_data[:Af[3][0]] + b"\x00" + A_data[Af[3][0]:])
    R.check("M-711 whole-file Helix decodes all frames of the same 1-byte-junk stream (the loss is the driver's confirmation)", nref == len(Af), nref)

    # ---- tails (M-709, M-710, M-308)
    print("== tails ==")
    ape = lambda n: b"\x00" * n + b"APETAGEX" + struct.pack("<IIII", 2000, n + 32, 1, 0) + b"\x00" * 8      # n body bytes + the 32-byte footer: the tail is n + 32 bytes
    id1 = b"TAG" + b"Title".ljust(30, b"\0") + b"Artist".ljust(30, b"\0") + b"Album".ljust(30, b"\0") + b"2026" + b"Comment".ljust(30, b"\0") + b"\x00\xFF"
    id1p = b"TAG+" + b"\x00" * 223
    inf = info_frame(A_data[:4], frames=len(Af), delay=576, padding=1100)
    inf_nolame = info_frame(A_data[:4], kind=b"Xing", frames=len(Af), lame=False)
    fronts = [("no tag frame", b""), ("Info + LAME numbers (trimmed)", inf), ("Xing without LAME numbers (untrimmed)", inf_nolame)]
    tails = [("ID3v1 (128 B)", id1), ("TAG+ (227 B) + ID3v1", id1p + id1), ("APEv2 footer, 40-byte body", ape(40)), ("APEv2 + ID3v1", ape(40) + id1), ("300 zero bytes", bytes(300))]
    for fl, front in fronts:
        clean = D.run(front + A_data)
        rp, rch, _ = ref_decode(front + A_data)
        R.check(f"M-709 [{fl}] clean file: driver equals the whole-file decode with trim (precondition)", clean["pcm"] == expected_pcm(front + A_data, rp, rch))
        for tl, tail in tails:
            r = D.run(front + A_data + tail)
            R.check(f"M-709 [{fl}] {tl} after the last frame: never audio, output equals the tailless decode, clean EOF", r["pcm"] == clean["pcm"] and r["status"] == 1, (r["pairs_out"], clean["pairs_out"], r["status"]))
    # a tail that is long: the end-of-stream confirmation accepts the last frame only when fewer than 400 bytes follow it
    lost = {}
    clean = D.run(A_data)
    for n in (100, 367, 368, 1000, 5000):                       # tail sizes 132, 399, 400, 1032, 5032 bytes
        r = D.run(A_data + ape(n))
        lost[n + 32] = (clean["pairs_out"] - r["pairs_out"]) // 1152
    R.check("M-709 APEv2 tails of up to 399 bytes after the last frame lose no frame", lost[132] == 0 and lost[399] == 0, lost)
    R.defect("DEF-4", "M-709/M-308", "a tail of 400 bytes or more after the last frame (the confirmation at the end allows fewer than 400; a long APEv2, cover art, padding) makes mp3d_confirm reject the LAST frame: the final spf pairs are never played; Helix decodes it",
             "tools/mp3_v2/corpus/random_m1_44k_joint.l3 frames + 368 zero bytes + a 32-byte 'APETAGEX' footer (a 400-byte tail)", lost[400] == 1 and lost[1032] == 1 and lost[5032] == 1, f"last-frame losses by tail size in bytes: {lost}")
    ref_t, _, _ = ref_decode(A_data + ape(1000))
    R.check("M-710 whole-file Helix decodes the last frame of the same long-tail stream (the loss is the driver's confirmation, not the stream)", len(ref_t) == len(base["pcm"]))
    # a false sync inside a short tail: accepted by the at-end rule and decoded as audio?
    for label, tail in (("false sync + 60 junk bytes after the last frame", b"\xFF\xFB\x90\x00" + pad_bytes(60, 33)), ("false sync + 300 junk bytes", b"\xFF\xFB\x90\x00" + pad_bytes(300, 35))):
        r = D.run(A_data + tail)
        R.check(f"M-308 {label}: driver output equals the clean decode (nothing extra delivered)", r["pcm"] == base["pcm"], (r["pairs_out"], base["pairs_out"], r["frames"], r["errors"]))

    # ---- frame loss by a damaged header (M-407)
    print("== damaged header ==")
    for k in (2, 5):
        dmg = bytearray(A_data); dmg[Af[k][0]] = 0x00
        r = D.run(bytes(dmg)); rp, _, rframes = ref_decode(bytes(dmg))
        R.check(f"M-407 sync byte of frame {k} damaged: later positions shift by whole frames and nothing else moves (today: frames {r['frames']} = {len(Af)} - 2, pairs = {r['frames']} x spf)",
                r["frames"] == len(Af) - 2 and r["pairs_out"] == r["frames"] * 1152 and r["resyncs"] >= 1 and r["status"] == 1, (r["frames"], r["pairs_out"], r["resyncs"]))
        R.check(f"M-407 frame {k} damaged: whole-file Helix (no confirmation) loses exactly one frame ({rframes} of {len(Af)})", rframes == len(Af) - 1, rframes)
        if k == 2: R.defect("DEF-11", "M-407", "a damaged frame header costs TWO frames, not one: mp3d_confirm of the frame BEFORE it reads the damaged header as 'no next frame' and rejects it too (Helix without confirmation loses one)",
                 f"tools/mp3_v2/corpus/random_m1_44k_joint.l3 with the sync byte of frame {k} set to 0", r["frames"] == len(Af) - 2 and rframes == len(Af) - 1, f"driver {r['frames']} frames, whole-file Helix {rframes}")
    R.contract("CN-1", "M-407", "the contract says a frame lost to resync shifts every later position by spf 'in both decoders'; the current driver shifts by 2 x spf for one damaged header (DEF-11), so v2's driver (which keeps today's confirmation, M-711) will too", "see DEF-11")

    # ---- trim equality on synthetic Info/LAME numbers (M-404, M-405, M-707)
    print("== trim ==")
    n = len(Af)
    trim_cases = [(576, 1100, "typical"), (1105, 529, "padding exactly 529: trimmed"), (0, 600, "delay 0"), (2000, 700, "delay beyond a frame"), (576, 528, "padding 528: refused (below the decoder's 529)"),
                  (0, 0, "both zero: not trimmed"), (4000, 8000, "delay + padding beyond the stream: refused")]
    for de, pa, label in trim_cases:
        inf = info_frame(A_data[:4], frames=n, delay=de, padding=pa)
        data = inf + A_data; rp, rch, _ = ref_decode(data)
        r = D.run(data); w = trim_window(data, walk(data))
        want = expected_pcm(data, rp, rch)
        R.check(f"M-404 Info/LAME delay {de} padding {pa} ({label}): PCM equals the whole-file decode with the tag's trim; trimmed={r['trimmed']} {'P' if w else 'untrimmed'}={len(want) // (rch * 2)}",
                r["pcm"] == want and r["trimmed"] == (1 if w else 0) and r["pairs_out"] == len(want) // (rch * 2), (r["pairs_out"], len(want) // (rch * 2), r["trimmed"]))
        if w: R.check(f"M-404 delay {de} padding {pa}: pairs_total (P3 expectation) == pairs delivered == P", r["pairs_total"] == r["pairs_out"] == w[1], (r["pairs_total"], r["pairs_out"], w[1]))
    refused = D.run(info_frame(A_data[:4], frames=n, delay=576, padding=528) + A_data)
    R.defect("DEF-5", "disc.12", "Info/LAME file the trim refuses (padding < 529): untrimmed, pairs_total = frames x spf is spf short of the pairs delivered, as for a Xing file without LAME numbers",
             "Info(LAME delay 576, padding 528, frames 8) + tools/mp3_v2/corpus/random_m1_44k_joint.l3 frames", refused["trimmed"] == 0 and refused["pairs_total"] + 1152 == refused["pairs_out"], f"pairs_total {refused['pairs_total']}, pairs_out {refused['pairs_out']}")
    # tag frame count disagrees with the file
    more = D.run(info_frame(A_data[:4], frames=n + 5, delay=576, padding=1100) + A_data)
    fewer = D.run(info_frame(A_data[:4], frames=n - 3, delay=576, padding=1100) + A_data)
    R.check("M-404 tag says fewer frames than the file holds: the track ends where the tag says (the padding frames are not decoded to the end)", fewer["pairs_out"] == (n - 3) * 1152 - 576 - 1100 and fewer["status"] == 1, (fewer["pairs_out"], (n - 3) * 1152 - 576 - 1100))
    R.check("M-303 tag says more frames than the file holds (truncated file): clean EOF, fewer pairs than P, no error state", more["status"] == 1 and more["pairs_out"] < more["pairs_total"], (more["pairs_out"], more["pairs_total"]))
    # one frame lost mid-stream moves nothing else (M-405 for the position rule): content aside, the length is spf shorter
    dmg = bytearray(A_data); dmg[Af[4][0]] = 0
    rd = D.run(info_frame(A_data[:4], frames=n, delay=576, padding=1100) + bytes(dmg))
    S0, P0 = 1152 + 576 + 529, n * 1152 - 576 - 1100
    R.check("M-405 a damaged frame mid-stream in a trimmed file: S and P are unchanged (positions count decoded frames), the track ends when the frames run out: pairs = min(frames x spf, S + P) - S, and the P3 expectation is missed",
            rd["pairs_out"] == min(rd["frames"] * 1152, S0 + P0) - S0 and rd["pairs_total"] == P0 and rd["pairs_out"] < rd["pairs_total"], (rd["pairs_out"], rd["frames"], rd["pairs_total"]))

    # ---- free format (M-712)
    print("== free format, channel and rate changes ==")
    ff = bytearray(A_data)
    for fr in Af: ff[fr[0] + 2] &= 0x0F          # bitrate index 0 = free format, the frame lengths in the file stay as they were
    rf = D.run(bytes(ff)); rpf, _, nref = ref_decode(bytes(ff))
    R.check("M-712 free-format frames are skipped as junk: no frame, no pair, clean EOF (today's behaviour, kept in release 1)", rf["frames"] == 0 and rf["pairs_out"] == 0 and rf["status"] == 1, (rf["frames"], rf["pairs_out"]))
    R.defect("DEF-6", "M-712", "free format is rejected by mp3d_confirm (bitrate 0) before Helix sees the frame, although Helix has a free-bitrate path; kept in release 1 by decision (the contract says UNSUPPORTED)",
             "tools/mp3_v2/corpus/random_m1_44k_joint.l3 with bitrate index 0 patched into every header", rf["pairs_out"] == 0 and len(rpf) > 0, f"driver 0 pairs; whole-file Helix delivers {len(rpf) // 4} pairs ({nref} frames)")

    # channel count and rate latched from the first decoded frame (M-904, M-311, M-713)
    mono_a, mf = audio(c, "random_m1_44k_mono")
    both = mono_a + A_data
    rb = D.run(both); rpb, rchb, _ = ref_decode(both)
    R.defect("DEF-7", "M-904/M-311", "the channel count is latched from the first frame: after mono frames, stereo frames are delivered as 'mono' blocks (half their samples are lost), rate and spf are latched too",
             "random_m1_44k_mono.l3 frames followed by random_m1_44k_joint.l3 frames (same 44.1 kHz)", rb["ch"] == 1 and len(rb["pcm"]) < len(rpb), f"driver ch={rb['ch']} delivers {len(rb['pcm'])} bytes, whole-file Helix {len(rpb)}")
    r48, _ = audio(c, "random_m1_48k_joint")
    rr = D.run(A_data + r48)
    R.defect("DEF-8", "M-904", "the sample rate is latched from the first frame: after a 44.1 to 48 kHz change inside one file the blocks keep reporting 44,100 Hz (the harness shows d.rate); and the frame before the change is rejected by the confirmation (its successor has another sample-rate index)",
             "random_m1_44k_joint.l3 frames followed by random_m1_48k_joint.l3 frames", rr["rate"] == 44100 and rr["frames"] >= 2 * len(Af) - 1, f"rate={rr['rate']}, frames={rr['frames']} of {2 * len(Af)} (the frame before the change is rejected by the confirmation)")
    # the Info frame's own channel mode (WP-03 finding: it can differ from the audio's)
    inf_mono = info_frame(A_data[:4], frames=n, delay=576, padding=1100, mode=3)
    rm = D.run(inf_mono + A_data); rpm, rchm, _ = ref_decode(inf_mono + A_data)
    R.defect("DEF-9", "M-713", "the channel count is latched from the first DECODED frame, which is the Info frame: an Info frame flagged mono in front of stereo audio makes the whole file 'mono' (half the samples lost)",
             "Info(LAME, mode = mono) + tools/mp3_v2/corpus/random_m1_44k_joint.l3 frames", rm["ch"] == 1, f"driver ch={rm['ch']}, delivers {len(rm['pcm'])} bytes; whole-file Helix ch={rchm}")

    # ---- the six-file gapless set (skipped when the test music is absent)
    print("== six-file gapless set (Test Album) ==")
    real_files(R, D)

    # ---- seek pre-roll
    print("== seek pre-roll ==")
    seek_report(R, D, c)

    print(f"checks {R.checks}, failed {R.fails}; KNOWN DEFECT lines {len(R.defects)} ({', '.join(sorted(set(R.defects)))}); EXPECTED DIFFERENCE lines {len(R.diffs)}; CONTRACT NOTE lines {len(R.notes)}; defects no longer reproducing {R.fixed}")
    print("FAILED" if R.fails else "all ok", R.fails)
    return 1 if R.fails else 0


# ------------------------------------------------------------------ real files
def find_music():
    for p in [ROOT, *ROOT.parents]:
        t = p / "test music" / "Test Album"
        if t.is_dir(): return t
    return None


def flac_pcm(path):
    import numpy as np
    out = TMP / "f.wav"
    if subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16", str(path), str(out)], capture_output=True).returncode: return None
    b = out.read_bytes(); i = 12
    while i < len(b):
        sz = int.from_bytes(b[i + 4:i + 8], "little")
        if b[i:i + 4] == b"data": return np.frombuffer(b[i + 8:i + 8 + sz], dtype="<i2").reshape(-1, 2).astype(np.int64)
        i += 8 + sz + (sz & 1)


def real_files(R, D):
    T = find_music()
    pairs = [("02 MacCunn MP3 128 44k.mp3", "01 MacCunn FLAC 44k.flac"), ("03 MacCunn MP3 320 44k.mp3", "01 MacCunn FLAC 44k.flac"), ("05 MacCunn MP3 320 48k.mp3", "04 MacCunn FLAC 48k.flac"),
             ("07 Clementi MP3 128 44k.mp3", "06 Clementi FLAC 44k.flac"), ("08 Clementi MP3 320 44k.mp3", "06 Clementi FLAC 44k.flac"), ("10 Clementi MP3 320 48k.mp3", "09 Clementi FLAC 48k.flac")]
    if T is None or not any((T / m).exists() for m, _ in pairs):
        print("SKIP six-file gapless set: test music not present"); return
    try: import numpy as np
    except ImportError: print("SKIP six-file gapless set: numpy missing"); return
    for mp3, fl in pairs:
        if not (T / mp3).exists() or not (T / fl).exists(): print(f"SKIP {mp3}: file missing"); continue
        data = (T / mp3).read_bytes(); found = walk(data); r = D.run(data)
        w = trim_window(data, found)
        R.check(f"M-404 {mp3}: the tag asks for a trim and the driver trims (trimmed=1)", w is not None and r["trimmed"] == 1)
        if not w: continue
        rp, rch, _ = ref_decode(data)
        R.check(f"M-404 {mp3}: driver PCM equals the whole-file Helix decode cut at S = spf + delay + 529, P = frames x spf - delay - padding", r["pcm"] == rp[w[0] * rch * 2:(w[0] + w[1]) * rch * 2])
        R.check(f"M-403 {mp3}: frames decoded ({r['frames']}) == frames found by the walker ({len(found)}); pairs_total == pairs_out == P ({w[1]})", r["frames"] == len(found) and r["pairs_total"] == r["pairs_out"] == w[1], (r["frames"], len(found), r["pairs_total"], r["pairs_out"], w[1]))
        f = flac_pcm(T / fl)
        if f is None: print(f"SKIP {mp3}: FLAC comparison (afconvert failed)"); continue
        R.check(f"M-404 {mp3}: trimmed length {r['pairs_out']} equals the FLAC's sample count {len(f)}", r["pairs_out"] == len(f))
        m = np.frombuffer(r["pcm"], dtype="<i2").reshape(-1, 2).astype(np.int64)
        if len(m) == len(f):
            def snr(a, b): return 10 * np.log10((np.mean(b.astype(float) ** 2) + 1e-9) / (np.mean((a - b) ** 2.0) + 1e-9))
            nn = min(100000, len(f))
            for nm, sl in (("start", slice(0, nn)), ("end", slice(len(f) - nn, len(f)))):
                best = max((snr(np.roll(m[:, 0], lag)[sl], f[sl, 0]), -lag) for lag in (-2, -1, 0, 1, 2))
                R.check(f"M-404 {mp3}: {nm} aligned with the FLAC at lag 0 (SNR {best[0]:.1f} dB)", best[1] == 0)
        # seek equality on the real file: five targets, landing within a few frames, output equals the continuous decode
        cont = r; spf = r["spf"]; P = w[1]
        for T0 in (spf * 3 + 5, 20000, P // 3 + 11, P // 2, (P * 9) // 10):
            ok, k, rr = exact_from(D, data, T0, want=cont, shifts=(0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5))
            R.check(f"M-601 {mp3}: seek to pair {T0} lands within 5 frames (shift {k}) and delivers the continuous decode from there", ok and abs(k) <= 5, (rr["pairs_out"], rr["plan_off"]))


# ------------------------------------------------------------------ seek pre-roll: equality, and which streams need more than MP3D_WARM
def min_warm(D, data, T, cont, lo=0, hi=18, shifts=(0, 1, -1, 2, -2, 3, -3)):
    """smallest pre-roll (frames) for which the seek is bit-exact against the continuous decode, None when none up to hi"""
    for wm in range(lo, hi + 1):
        ok, k, _ = exact_from(D, data, T, warm=wm, want=cont, shifts=shifts)
        if ok: return wm
    return None


def seek_report(R, D, c):
    warm_default = D.run(corpus()["random_m1_44k_joint"], seek=0)["warm_default"]
    # corpus streams: seek to every frame, default pre-roll, landing shift allowed (the corpus has random padding bits, so the CBR landing estimate is a frame or two off)
    need = {}
    for name, data in c.items():
        f = walk(data)
        if f[0][1]["v"] == 0 or len(f) < 6: continue
        cont = D.run(data); spf = f[0][1]["spf"]
        w = trim_window(data, f); S = w[0] if w else 0
        worst, bad = 0, []
        for fi in range(1, len(f)):
            T = fi * spf + 300 - S if fi * spf + 300 > S else 1
            ok, k, r = exact_from(D, data, T, want=cont, shifts=(0, 1, -1, 2, -2, 3, -3))
            if not ok: bad.append(fi)
            m = min_warm(D, data, T, cont, hi=warm_default + 3) if not ok else min(warm_default, 0)
            if m is None: m = warm_default + 99
            worst = max(worst, m if not ok else 0)
        need[name] = (worst, bad)
        R.check(f"M-601 {name}: seek to each frame with the driver's pre-roll ({warm_default}) lands and delivers the continuous decode from there", not bad, bad)
    over = {n: v for n, v in need.items() if v[0] > warm_default or v[1]}
    R.check("M-604 no WP-08 corpus stream needs more than MP3D_WARM at any of its frames (the corpus reservoirs are shallow, main_data_begin <= 163)", not over, over)
    # deep reservoirs: the streams that DO need more
    deep = [("deep_m1_44k_stereo_32k", 0, 0, 1), ("deep_m1_48k_stereo_32k", 1, 0, 1), ("deep_m1_44k_mono_32k", 0, 3, 1), ("deep_m2_22k_stereo_16k", 3, 0, 2), ("deep_m2_22k_mono_8k", 3, 3, 1)]
    needs, contract_lsf = [], []
    for name, ri, mode, br in deep:
        data = deep_stream(ri, mode, br, nframes=40)
        f = walk(data); cont = D.run(data)
        R.check(f"M-403 {name}: whole-stream decode delivers every frame ({len(f)}) with no error", cont["frames"] == len(f) and cont["pairs_out"] == len(f) * f[0][1]["spf"] and cont["errors"] == 0 and cont["status"] == 1, (cont["frames"], len(f), cont["errors"]))
        hi = f[0][1]; spf = hi["spf"]; T = 30 * spf + 300
        mw = min_warm(D, data, T, cont, hi=26, shifts=(0,))
        fp = formula_preroll(hi["ver"], hi["ch"], hi["kbps"], hi["rate"])
        if hi["ver"] == 1:
            R.check(f"M-602 {name}: measured pre-roll ({mw}) == the contract formula ceil(R/p)+1 = {fp} (MPEG-1: two granules per frame, so one frame of overlap)", mw == fp, (mw, fp))
        else:
            R.check(f"M-602 {name}: measured pre-roll ({mw}) == the contract formula + 1 = {fp + 1} (LSF has ONE granule per frame: the target frame's first 15 slots also need the granule before the previous one)", mw == fp + 1, (mw, fp))
            contract_lsf.append((name, mw, fp))
        if mw is not None and min(mw, 16) > warm_default:
            needs.append((name, mw, fp))
            ok_d, _, rd = exact_from(D, data, T, want=cont, shifts=(0,))
            R.check(f"M-601 {name}: with MP3D_WARM = {warm_default} the seek to a deep-reservoir frame is NOT exact (it needs {mw}); the test sees the difference", not ok_d)
    R.contract("CN-2", "M-602", "the pre-roll formula ceil(R/p) + 1 is exact for MPEG-1 but ONE FRAME SHORT for LSF (MPEG-2/2.5, one granule per frame): the frame before the previous one is needed for the overlap of the first 15 of 18 slots; LSF needs ceil(R/p) + 2 (12 for 16 kb/s stereo at 22.05 kHz, where the contract's table says 10)",
               f"measured (stream, minimum, formula): {contract_lsf}")
    R.diff("DIFF-1", "M-604/O2", f"streams that need MORE pre-roll than the constant MP3D_WARM = {warm_default} (measured minimum, contract formula): {[(n, m, f) for n, m, f in needs]}; v2 replaces the constant by mp3v2_preroll_frames (owner item O2)",
           f"{len(needs)} of {len(deep)} deep streams, none of the {len(need)} corpus streams")
    m8 = [x for x in deep if x[0] == "deep_m2_22k_mono_8k"][0]
    data8 = deep_stream(*m8[1:], nframes=40); cont8 = D.run(data8); T8 = 30 * 576 + 300
    r16 = D.run(data8, seek=T8, warm=16)
    R.check("M-603 LSF mono 8 kb/s needs 22 frames (formula 21, cap 16): with the cap (16) the seek ends cleanly and nothing is delivered beyond the stream", r16["status"] == 1 and r16["plan_ok"] == 1 and r16["pairs_out"] <= cont8["pairs_out"] - T8, (r16["status"], r16["pairs_out"]))
    R.diff("DIFF-3", "M-406/M-603", "at the cap the driver's seek delivers FEWER pairs than the track holds from the target (frames Helix refuses are skipped and their pairs are missing, the source position of later blocks is still right); v2's WARMUP frames keep the position and are silent",
           f"LSF mono 8 kb/s, seek to pair {T8} with 16 frames of pre-roll: {r16['pairs_out']} pairs delivered of {cont8['pairs_out'] - T8}, errors={r16['errors']}")
    R.defect("DEF-10", "M-601/M-604", f"with the fixed MP3D_WARM = {warm_default} a seek into a deep-reservoir stream at 32 kb/s (or LSF 8-16 kb/s) is not exact: the target frame errors (main-data underflow) and its pairs are missing",
             "sim/test_mp3_driver_edge.py deep_stream(ri, mode, br_idx=1) with main_data_begin forced to the reservoir; seek to pair 30 x spf + 300", len(needs) > 0, f"{[(n, m) for n, m, f in needs]}")
    # M-807 observation: a clean seek counts errors today
    s = deep_stream(0, 0, 1, nframes=40); cont = D.run(s)
    r = D.run(s, seek=30 * 1152 + 300, warm=9)
    errs = D.run(s, seek=30 * 1152 + 300, warm=3)["errors"]
    R.diff("DIFF-2", "M-807", "Helix counts warm-up underflow after a seek as errors; v2 counts only CONCEALED + DROPPED (WARMUP is not an error)", f"clean 32 kb/s stream, seek with 3 frames of pre-roll: errors={errs}; with 9 frames: errors={r['errors']}")
    R.check("M-807 a clean file decoded continuously has errors = 0 (the counter is clean until a seek or damage)", cont["errors"] == 0)


if __name__ == "__main__":
    sys.exit(main())
