#!/usr/bin/env python3
"""Mera WP-19: the Player 2 MP3 frame driver (fw2/cores/mp3_frames_core.h) built with P2_MP3V2=1, i.e. over the Mera decoder (fw2/decode/mp3v2/) and the REAL
fw2/decode/poly_hw.c (the P2_MP3V2 build: unrolled push and read) against a register-level model of the window unit (sim/mp3v2_unit_regs.c), driven through the
REAL stream reader (card model with latency, jitter, odd ring sizes): the MP3V2=1 equivalent of sim/test_p2_mp3.py (plan P4 exit gate).

  * every file: the driver's trimmed PCM equals Mera's own whole-file decode (tools/mp3v2/decode_harness.c over tools/mp3v2/frame_walk.h) with the gapless
    trim applied (window from an independent parse of the Xing/LAME tag); pairs_total == pairs delivered (P3); 0 errors, 0 unit anomalies (M-807, M-808);
  * odd rings and timings, junk between frames, a fake header, a truncated file (as the Helix test);
  * seeks: output equals the whole-file decode from the target (landing within 3 frames), with the per-file pre-roll of mp3v2_preroll_frames (M-604) and
    mp3v2_reset (M-204); the pre-roll of each file is reported; skip silence (lead and tail);
  * against Helix through the same driver (sim/test_p2_mp3.py's build): the same number of pairs on every file, and the largest sample difference (reported;
    the decoders differ in arithmetic: Mera is within 1 LSB of the float64 reference, B-1196);
  * mutants of the driver (BUG 1..7, the hooks of sim/test_p2_mp3.py, BUG 4 = no pre-roll) are each caught.
Needs the owner's test music (not in the repo): skipped when absent."""
import subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
for d in ("tools", "tools/mp3_v2", "tools/mp3v2"):
    if str(ROOT / d) not in sys.path: sys.path.insert(0, str(ROOT / d))
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + (("  " + str(extra)) if (extra and not ok) else ""), flush=True)
    if not ok: fails += 1
T = next((p / "test music" for p in ROOT.parents if (p / "test music").is_dir()), ROOT.parent / "test music")      # a worktree sits deeper than the main checkout
files = [T / "gapless_tone/Gapless Tone Test/01 MP3 tone A.mp3", T / "Test Album/02 MacCunn MP3 128 44k.mp3", T / "Test Album/05 MacCunn MP3 320 48k.mp3", T / "Test Album/11 Speech MP3 128 44k (Five Boons of Life, Twain, LibriVox).mp3"]
files = [f for f in files if f.exists()]
if not files:
    print("skip: test music not present"); sys.exit(0)
import backend_check as BC, decode_check as DC
from helix_tree import helix_tree
MERA = ["mp3v2_decode.c", "front_a.c", "front_b.c", "front_c.c", "imdct.c", "dct32.c", "unit_glue.c"]


def build_mera(d, bug):
    pt = BC.poly_tables()
    exe = d / f"p2mera_{bug}"
    cmd = ["cc", *DC._sdk(), "-std=gnu11", "-O2", "-w", f"-DBUG={bug}", "-DP2_HOST", "-DP2_MP3V2=1", "-include", str(ROOT / "tools/mp3v2/backend_host_regs.h"),
           '-DTABLES_H="tables.h"', "-I", str(pt), "-I", str(ROOT / "sim"), "-I", str(ROOT), "-I", str(ROOT / "fw2/cores"), "-o", str(exe),
           str(ROOT / "sim/p2_mp3_harness.c"), str(ROOT / "sim/mp3v2_unit_regs.c"), str(ROOT / "fw2/decode/poly_hw.c")] + [str(ROOT / "fw2/decode/mp3v2" / n) for n in MERA]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: print(r.stderr[-3000:]); sys.exit(1)
    return exe


def build_helix(d):
    H = helix_tree()
    src = d / "hsrc"; src.mkdir(exist_ok=True)
    for f in list((H / "real").glob("*.c")) + list((H / "real").glob("*.h")): (src / f.name).write_bytes(f.read_bytes())
    (src / "assembly.h").write_bytes((ROOT / "sim/helix_host/assembly.h").read_bytes())
    for f in ("mp3dec.c", "mp3tabs.c"): (src / f).write_bytes((H / f).read_bytes())
    exe = d / "p2helix"
    r = subprocess.run(["cc", "-std=gnu11", "-O2", "-w", "-DBUG=0", "-I", str(src), "-I", str(H / "pub"), "-I", str(ROOT / "fw2/cores"), "-o", str(exe), str(ROOT / "sim/p2_mp3_harness.c")]
                       + [str(p) for p in src.glob("*.c")], capture_output=True, text=True)
    if r.returncode: print(r.stderr[-3000:]); sys.exit(1)
    return exe


def lame(b):
    o = 10 + ((b[6] << 21) | (b[7] << 14) | (b[8] << 7) | b[9]) if b[:3] == b"ID3" else 0
    for i in range(o, o + 80):
        if b[i:i + 4] in (b"Xing", b"Info"):
            fl = int.from_bytes(b[i + 4:i + 8], "big"); e = i + 8; fr = 0
            if fl & 1: fr = int.from_bytes(b[e:e + 4], "big"); e += 4
            if fl & 2: e += 4
            if fl & 4: e += 100
            if fl & 8: e += 4
            x = b[e + 21:e + 24]
            return fr, (x[0] << 4) | (x[1] >> 4), ((x[1] & 15) << 8) | x[2]
    return 0, 0, 0


def run(exe, path, out, cap=24576, seed=1, lat=5000, jit=2000, seek=0, nout=0, tail=0):
    r = subprocess.run([str(exe), str(path), str(out), str(cap), str(seed), str(lat), str(jit), str(seek), str(nout), str(tail)], capture_output=True, text=True)
    return {k: int(v) for k, v in (l.split("=") for l in r.stdout.split())}


_ref_cache = {}
def expected(ref, path, d):
    """Mera's whole-file decode of `path` (frame walker, the tag frame as the driver passes it), and the tag numbers"""
    key = (str(path), path.stat().st_mtime_ns)
    if key not in _ref_cache:
        out = d / "ref.s16"
        subprocess.run([str(ref), str(path), "--pcm", str(out)], capture_output=True, text=True)
        _ref_cache[key] = out.read_bytes()
    fr, de, pa = lame(path.read_bytes())
    return _ref_cache[key], fr, de, pa


def window(pcm, r, fr, de, pa):
    ch, spf = r.get("ch", 0), r.get("spf", 0)
    if not ch or not spf: return b"", 0, 0                          # the driver decoded nothing (a mutant): nothing is expected to match
    if fr and (de or pa) and pa >= 529:
        S, P = spf + de + 529, fr * spf - de - pa
        return pcm[S * ch * 2:(S + P) * ch * 2], S, P
    return pcm, 0, len(pcm) // (2 * ch)


def scenarios(exe, ref, d):
    res = {}
    for f in files:
        pcm, fr, de, pa = expected(ref, f, d)
        r = run(exe, f, d / "o.pcm"); got = (d / "o.pcm").read_bytes()
        want, _, _ = window(pcm, r, fr, de, pa)
        res[f.name] = (got == want and len(want) > 0, r, len(got), len(want))
    f = files[0]; pcm, fr, de, pa = expected(ref, f, d)
    r0 = run(exe, f, d / "o.pcm"); want, _, _ = window(pcm, r0, fr, de, pa)
    ok = len(want) > 0
    for cap, seed, lat, jit in ((24576, 2, 3000, 6000), (12288 + 100, 3, 9000, 9000), (8192 + 7, 4, 1000, 100), (30000, 5, 20000, 1)):
        run(exe, f, d / "o2.pcm", cap, seed, lat, jit); ok &= (d / "o2.pcm").read_bytes() == want
    res["odd rings and timings"] = (ok, r0, 0, 0)
    b = bytearray(f.read_bytes()); mid = len(b) // 2
    b[mid:mid] = bytes((i * 37 + 11) & 0xFF for i in range(777))
    (d / "junk.mp3").write_bytes(bytes(b))
    rj = run(exe, d / "junk.mp3", d / "oj.pcm"); gotj = (d / "oj.pcm").read_bytes()
    res["junk between frames: resynced, ends cleanly, most of the audio kept"] = (rj["resyncs"] >= 1 and rj["status"] == 1 and len(gotj) > 0.9 * len(want), rj, len(gotj), len(want))
    for label, tail in (("sync-like junk", bytes([0xFF, 0xFB, 0x90, 0x00]) * 25), ("a cut-off frame header", bytes([0xFF, 0xFB, 0x90, 0x44]) + bytes(60))):      # B-1226: the end of the file is not a resync
        (d / "tail.mp3").write_bytes(f.read_bytes() + tail)
        rt = run(exe, d / "tail.mp3", d / "ot.pcm"); gott = (d / "ot.pcm").read_bytes()
        res[f"{label} after the last frame: resyncs stay 0, same audio, ends cleanly"] = (rt["resyncs"] == 0 and rt["status"] == 1 and gott == want, rt, len(gott), len(want))
    f2 = [x for x in files if "MacCunn MP3 128" in x.name]
    if f2:
        b = f2[0].read_bytes(); o = 10 + ((b[6] << 21) | (b[7] << 14) | (b[8] << 7) | b[9]); n = 0
        while n < 2000 and o + 4 < len(b):
            assert b[o] == 0xFF; o += 144 * 128000 // 44100 + ((b[o + 2] >> 1) & 1); n += 1
        (d / "fake.mp3").write_bytes(b[:o] + b"\xFF\xFB\x90\x00" + bytes((i * 91 + 5) & 0x7F for i in range(96)) + b[o:])
        run(exe, f2[0], d / "oc.pcm"); run(exe, d / "fake.mp3", d / "of.pcm")
        res["a fake header between frames: the real frames around it all survive"] = ((d / "of.pcm").read_bytes() == (d / "oc.pcm").read_bytes() and len((d / "oc.pcm").read_bytes()) > 0, {}, 0, 0)
    (d / "trunc.mp3").write_bytes(f.read_bytes()[: len(f.read_bytes()) // 3 + 5])
    rt = run(exe, d / "trunc.mp3", d / "ot.pcm")
    res["truncated file ends cleanly"] = (rt["status"] == 1 and rt["pairs_out"] > 0, rt, 0, 0)
    return res


def seek_tests(exe, ref, d):
    import random
    out = {}
    for f in files:
        pcm, fr, de, pa = expected(ref, f, d)
        r0 = run(exe, f, d / "o.pcm"); ch, spf = r0["ch"], r0["spf"]
        want, S, P = window(pcm, r0, fr, de, pa)
        rnd = random.Random(7); N = 12000
        targets = [1, 700, spf, spf * 3 + 5, spf * 50 + 600, 3000, 4000, 5000, 7000, 9000, 20000, 60000, 150000, P // 2, P // 3 + 11, (P * 9) // 10, max(P - N - 3, 1)] + [rnd.randrange(1, max(P - N, 2)) for _ in range(4)]
        res = []
        for Tg in targets:
            rr = run(exe, f, d / "s.pcm", seek=Tg, nout=N); got = (d / "s.pcm").read_bytes()
            shift = None
            for k in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5):
                a = Tg + k * spf
                if a >= 0 and len(got) > 0 and got == want[a * ch * 2:(a + N) * ch * 2][:len(got)]: shift = k; break
            res.append((Tg, rr["plan_ok"], rr["status"], shift is not None and len(got) >= N * ch * 2 * 0.9, shift, rr["errors"], rr["warm"]))
        out[f.name] = res
    return out


def skip_tests(exe, ref, d):
    out = {}
    for f in files:
        pcm, fr, de, pa = expected(ref, f, d)
        r0 = run(exe, f, d / "o.pcm"); ch, spf = r0["ch"], r0["spf"]
        if not (fr and (de or pa) and pa >= 529): continue
        want, S, P = window(pcm, r0, fr, de, pa)
        res = []
        for lead, tail in ((0, 4000), (0, 90000), (5000, 3000), (120000, 80000), (300000, 0)):
            if lead + tail + 20000 >= P: continue
            rr = run(exe, f, d / "k.pcm", seek=lead, tail=tail); got = (d / "k.pcm").read_bytes()
            shift = None
            for k in (0, 1, -1, 2, -2, 3, -3):
                a = lead + k * spf if lead else 0
                e = (P - tail + k * spf) if lead else (P - tail)
                if a >= 0 and got == want[a * ch * 2:e * ch * 2] and len(got) > 0: shift = k; break
            if shift is None and b"Xing" in f.read_bytes()[:2000] and lead:
                for k in (0, 1, -1, 2, -2, 3, -3):
                    a = lead + k * spf
                    if a >= 0 and len(got) > 0 and got == want[a * ch * 2:a * ch * 2 + len(got)] and abs(len(got) // (ch * 2) - (P - tail - lead)) <= 4 * spf: shift = k; break
            res.append((lead, tail, shift is not None, shift, rr["pairs_total"] == P - tail))
        out[f.name] = res
    return out


with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    ref = DC.build()
    exe0 = build_mera(d, 0)
    good = scenarios(exe0, ref, d)
    for k, (ok, r, g, w) in good.items():
        check(f"{k}: trimmed PCM equals Mera's whole-file decode" if k.endswith("mp3") else k, ok, (g, w))
    for k, (ok, r, g, w) in good.items():
        if not k.endswith("mp3"): continue
        check(f"{k}: pairs_total (the P3 expectation) == pairs delivered", r["pairs_total"] in (0, r["pairs_out"]) and (r["pairs_total"] or not r["xing"]), (r["pairs_total"], r["pairs_out"]))
        check(f"{k}: errors 0 (M-807), unit on, self-test passed, no silent slot or ignored push (M-208, M-808), no saturation (M-804); tag frames {r['st_tag']}",
              r["errors"] == 0 and r["concealed"] == 0 and r["dropped"] == 0 and r["unit_on"] == 1 and r["unit_mismatch"] == 0 and r["unit_timeout"] == 0
              and r["unit_silent"] == 0 and r["unit_ign"] == 0 and r["st_sat"] == 0, r)
    sk = seek_tests(exe0, ref, d)
    for k, res in sk.items():
        bad = [x for x in res if not (x[1] and x[3])]
        check(f"{k}: {len(res)} seeks play correct, continuous audio from the target (pre-roll {res[0][6]} frames, M-604; shifts {sorted(set(x[4] for x in res if x[4] is not None))}); errors 0 after every seek (M-807)",
              not bad and all(abs(x[4]) <= 3 for x in res) and all(x[5] == 0 for x in res), bad or [x for x in res if x[5]])
    sk2 = skip_tests(exe0, ref, d)
    for k, res in sk2.items():
        check(f"{k}: skip silence (lead {[x[0] for x in res]}, tail {[x[1] for x in res]}) plays exactly the window, P3 expectation follows", bool(res) and all(x[2] and x[4] for x in res), res)
    r = good[files[0].name][1]; check("ID3v2 tag skipped by a seek", r["tag"] > 0, r)
    # against Helix through the same driver
    hx = build_helix(d)
    for f in files:
        rh = run(hx, f, d / "h.pcm"); rm = run(exe0, f, d / "m.pcm")
        a = np.frombuffer((d / "h.pcm").read_bytes(), dtype=np.int16).astype(np.int32); b = np.frombuffer((d / "m.pcm").read_bytes(), dtype=np.int16).astype(np.int32)
        same = len(a) == len(b) and rh["pairs_out"] == rm["pairs_out"] and rh["pairs_total"] == rm["pairs_total"]
        diff = int(np.abs(a - b).max()) if same and len(a) else -1
        n1 = int(np.count_nonzero(np.abs(a - b) > 1)) if same else -1
        check(f"{f.name}: same pairs as Helix through the driver ({rm['pairs_out']}); largest sample difference {diff} LSB, {n1} samples differ by more than 1 LSB (reported)", same, (rh["pairs_out"], rm["pairs_out"]))
    for bug, name in ((1, "tag not skipped"), (2, "trim ignored"), (3, "frame window too small"), (4, "seek without pre-roll"), (5, "seek landing not dropped"), (6, "tail forgotten"), (7, "sync word trusted without the next header")):
        eb = build_mera(d, bug)
        caught = any(not v[0] for v in scenarios(eb, ref, d).values())
        if not caught: caught = any(not (x[1] and x[3]) or abs(x[4] or 0) > 3 for res in seek_tests(eb, ref, d).values() for x in res)
        if not caught: caught = any(not (x[2] and x[4]) for res in skip_tests(eb, ref, d).values() for x in res)
        check(f"mutant {bug} ({name}) is caught", caught)
print("FAILED" if fails else "all ok", fails)
sys.exit(1 if fails else 0)
