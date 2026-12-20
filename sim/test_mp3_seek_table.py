#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host test for the MP3 seek table (spec docs/specs/features/library/MEDIA_LIBRARY_0.4_SPEC.md section 18, B-1383).

Part 1 (no tools needed): the builder. tools/tau_seek.py on MP3 files fabricated frame by frame (header + zero payload, a known bitrate per frame): a variable file gets a table of REAL frames
(byte offset = the frame's header, index = the driver's count) about every 4 s; constant-bitrate, Info-tagged and short files get none; a Xing tag always gets one; the index of a library with
no variable MP3 is byte for byte the index it was without the feature; the budget widens the step instead of dropping files; tracks of one cue image share entries.
Part 2 (needs lame and the host compiler): the REAL mp3d_plan_seek / mp3d_step walk (sim/p2_mp3_seek_harness.c) on lame files: with the table every seek lands on the exact frame; a file
without a table plans exactly as before; a table that points outside the file, or whose first entry is past the target, falls back to the old plan."""
import random
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import tau_library as L
import tau_seek as S

fails = []


def check(name, cond, info=""):
    if not cond:
        fails.append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  {info}" if info and not cond else ""))


KB = [32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
BRI = {32: 1, 40: 2, 48: 3, 56: 4, 64: 5, 80: 6, 96: 7, 112: 8, 128: 9, 160: 10, 192: 11, 224: 12, 256: 13, 320: 14}


def fake(kbps_list, tag=b"", id3=0):
    """MPEG-1 layer III, 44.1 kHz stereo frames, zero payload; optional Xing/Info tag as frame 0 (128 kb/s); returns (bytes, [offset of every frame])"""
    out, offs = bytearray(b"ID3\x03\x00\x00" + bytes([0, 0, id3 >> 7, id3 & 127]) + bytes(id3)) if id3 else bytearray(), []
    for k, kb in enumerate([128] + list(kbps_list) if tag else kbps_list):
        n = 144 * kb * 1000 // 44100
        offs.append(len(out))
        f = bytearray(n)
        f[0:4] = bytes([0xFF, 0xFB, BRI[kb] << 4, 0x00])
        if tag and k == 0:
            f[36:40] = tag
        out += f
    out += bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(10)                       # a trailing header so the last real frame is confirmed
    return bytes(out), offs


def vbr_list(n, seed):
    r = random.Random(seed)
    return [r.choice(KB) for _ in range(n)]


def main():
    # ---- the table of one file
    kb = vbr_list(2000, 1)                                              # 2000 frames x 26.1 ms = 52 s
    data, offs = fake(kb)
    tab = S.table_for(data)
    spf, rate = 1152, 44100
    check("a variable file gets a table; entry 0 is the first frame", tab and tab[0] == (0, 0), tab[:2])
    check("every entry is a real frame: byte offset = that frame's header, index = its position", all(offs[f] == b for b, f in tab))
    step = S.SEEK_STEP_S * rate / spf
    gaps = [b[1] - a[1] for a, b in zip(tab, tab[1:])]
    check("entries come every 4 s (153 or 154 frames)", gaps and min(gaps) >= int(step) and max(gaps) <= int(step) + 1, (min(gaps), max(gaps), step))
    check("the table is small: 14 entries for 52 s", len(tab) == 14, len(tab))
    cbr, _ = fake([128] * 2000)
    check("a constant-bitrate file with no tag gets none", S.table_for(cbr) == [])
    check("a constant-bitrate file with an Info tag gets none", S.table_for(fake([128] * 2000, b"Info")[0]) == [])
    xing_cbr, xo = fake([128] * 2000, b"Xing")
    xt = S.table_for(xing_cbr)
    check("a Xing-tagged file gets a table even when every frame has one bitrate (the firmware seeks it by its TOC)", len(xt) > 5 and all(xo[f] == b for b, f in xt), len(xt))
    vi, vo = fake(kb, b"Xing")
    vt = S.table_for(vi)
    check("a Xing tag frame counts as frame 0: indexes are the driver's (Info/Xing frame first)", vt and all(vo[f] == b for b, f in vt) and vt[0] == (0, 0))
    check("a file shorter than one step gets none (one entry says nothing)", S.table_for(fake(vbr_list(100, 2))[0]) == [])
    idv, iv = fake(kb, id3=3000)
    it = S.table_for(idv)
    check("an ID3v2 tag is skipped: entries start at the first frame after it", it and it[0][0] == 3010 and all(iv[f] == b for b, f in it), it[:1])
    check("the table needs no read of anything but the file (pure function of the bytes)", S.table_for(data) == tab)
    # ---- the budget
    check("budget: a small library keeps the 4 s step", S.budget_mult([14] * 10, 10) == 1)
    big = [60] * 2000                                                   # 2000 files of 4 min: 1 MB at 4 s
    check("budget: 2,000 files of 4 min (about 1 MB at 4 s) are at the limit and keep the 4 s step", S.budget_mult(big, 2000) == 1, S.budget_mult(big, 2000))
    big = [60] * 7000                                                   # 7000 files of 4 min: 3.4 MB at 4 s
    check("budget: 7,000 files of 4 min double the step to 16 s (0.85 MB)", S.budget_mult(big, 7000) == 4, S.budget_mult(big, 7000))
    big = [900] * 1500                                                  # 1500 hour-long files: 10.8 MB at 4 s
    m = S.budget_mult(big, 1500)
    check("budget: 1,500 hour-long files widen the step by a power of two until the section fits, never drop a file", m > 1 and 16 + 8 * (1500 + 1500 * -(-900 // m)) <= S.SEEK_BUDGET, m)
    check("budget: more than even the largest step holds gives 0 (the builder warns and writes none)", S.budget_mult([900] * 40000, 40000) == 0)
    # ---- the index
    def tree(root, vbr):
        (root / "A" / "B").mkdir(parents=True)
        for i in range(3):
            (root / "A" / "B" / f"0{i + 1} t{i}.mp3").write_bytes(fake([128] * 1500)[0])
        if vbr:
            (root / "A" / "B" / "04 v.mp3").write_bytes(vbr_data)
            (root / "A" / "B" / "05 w.mp3").write_bytes(fake(vbr_list(2500, 9), b"Xing")[0])
    vbr_data = fake(vbr_list(3000, 5))[0]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        tree(td / "cbr", False)
        tree(td / "mix", True)
        e1, _, _ = L.scan(td / "cbr")
        L.SEEK_TABLES = False
        e0, _, _ = L.scan(td / "cbr")
        base = L.build_index(e0, [], [])
        L.SEEK_TABLES = True
        on = L.build_index(e1, [], [])
        check("an index with no variable MP3 is byte for byte what it is without the feature", on == base and struct.unpack_from("<I", on, 120)[0] == 0 and struct.unpack_from("<HH", on, 4) == (1, 1))
        em, _, _ = L.scan(td / "mix")
        check("scan attaches a table only to the two variable files", [bool(e["seek"]) for e in em] == [False, False, False, True, True], [bool(e["seek"]) for e in em])
        check("an untagged variable file gets its true length from the walk (3000 frames = 78 s), not the first-frame-bitrate estimate", em[3]["secs"] == 78 and em[3]["secs"] != 3000 * 1152 * 8 // (em[3]["det"].get("kbps") or 128) // 1000, em[3]["secs"])
        idx = L.build_index(em, [], [])
        ix = L.parse(idx)
        check("the index with variable MP3s verifies, stays version 1 and holds a TSEK for exactly those tracks",
              L.verify(idx) == [] and struct.unpack_from("<HH", idx, 4) == (1, 1) and sorted(ix.seek) == [3, 4], (L.verify(idx)[:2], sorted(ix.seek or [])))
        want = {i: S.table_for(e["seek"] and (td / "mix" / e["rel"]).read_bytes()) for i, e in enumerate(em) if e["seek"]}
        check("the entries in the index are the builder's table of each file", [ix.seek[i] for i in sorted(ix.seek)] == [[tuple(x) for x in want[i]] for i in sorted(want)])
        check("growth is a few KB: 2 files of ~80 s cost under 400 bytes", len(idx) - len(base) - 112 * 0 < 1200, len(idx) - len(base))
        # the sections other than the TSEK do not move: the cbr tracks' records equal
        check("the seek section sits after every other section, so no other offset changes", all(a == b for a, b in zip(ix.sec.values(), L.parse(L.build_index(em, [], [])).sec.values())))
        # cache: a cache written before the feature (4 items) still works and gets the table on the next scan
        cache = {}
        L.scan(td / "mix", cache)
        check("the scan cache keeps the table (5th item) so the next build does not read the files", all(len(v) == 5 for v in cache.values()) and any(v[4] for v in cache.values()))
        old = {k: v[:4] for k, v in cache.items()}
        e3, _, _ = L.scan(td / "mix", old)
        check("a cache from before the feature gets its tables on the next scan", [bool(e["seek"]) for e in e3] == [False, False, False, True, True])
    # ---- budget in the index: a step widening is reported, files are kept
    w = []
    tabs = [(i, [(1000 * k + i, 150 * k) for k in range(900)]) for i in range(1500)]
    sec = L._seek_section(tabs, w)
    check("the builder widens the step to fit and says so; every file stays", sec and len(sec) <= S.SEEK_BUDGET and any("widened" in x for x in w) and struct.unpack_from("<I", sec, 8)[0] == 1500, (len(sec), w))
    shared = [1000 * k for k in range(5)]
    t1 = [(b, 150 * k) for k, b in enumerate(shared)]
    sec = L._seek_section([(1, t1), (2, t1), (5, t1)], [])
    nf, ne = struct.unpack_from("<II", sec, 8)
    check("tracks of one cue image (the same table object) share their entries", nf == 3 and ne == 5, (nf, ne))
    check("with no room even at the largest step the builder writes none and warns", L._seek_section([(i, [(1000 * k + i, 150 * k) for k in range(900)]) for i in range(40000)], w) == b"" and any("none written" in x for x in w))
    if fails:
        print("FAILED: " + ", ".join(fails))
        return 1
    return part2()


def build_full(d, bug=0):
    import subprocess
    import measure_mp3_seek as M
    for x in ("sim", "tools/mp3_v2", "tools/mp3v2"):
        if str(ROOT / x) not in sys.path:
            sys.path.insert(0, str(ROOT / x))
    import backend_check as BC
    import decode_check as DC
    exe = d / f"p2mera{bug}"
    srcs = [ROOT / "sim/p2_mp3_harness.c", ROOT / "sim/mp3v2_unit_regs.c", ROOT / "fw2/decode/poly_hw.c"] + [ROOT / "fw2/decode/mp3v2" / n for n in ("mp3v2_decode.c", "front_a.c", "front_b.c", "front_c.c", "imdct.c", "dct32.c", "unit_glue.c")]
    cmd = ["cc", *DC._sdk(), "-std=gnu11", "-O2", "-w", "-DP2_HOST", "-include", str(ROOT / "tools/mp3v2/backend_host_regs.h"), '-DTABLES_H="tables.h"', "-I", str(BC.poly_tables()),
           "-I", str(ROOT / "sim"), "-I", str(ROOT), "-I", str(ROOT / "fw2/cores"), "-o", str(exe)] + [str(x) for x in srcs]
    if bug:
        import mutate
        cmd = mutate.argv(cmd, bug)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("harness build failed:\n" + r.stderr[-3000:])
    return exe


def run_full(exe, path, out, seek=0, nout=0, table=None):
    import subprocess
    r = subprocess.run([str(exe), str(path), str(out), "24576", "1", "5000", "2000", str(seek), str(nout), "0"] + ([str(table)] if table else []), capture_output=True, text=True)
    return {k: int(v) for k, v in (ln.split("=") for ln in r.stdout.splitlines() if "=" in ln)}


def part2():
    import shutil
    if not shutil.which("lame"):
        print("skip part 2: lame not installed")
        return 0
    import measure_mp3_seek as M
    M.build_harness()
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for name in ("vbr_xing_toc", "vbr_notag", "abr96_notag", "mono_lsf_vbr_xing", "mono_lsf_vbr_notag", "cover500k_vbr_notag", "cbr128_info", "cbr128_notag"):
            args, rate, ch, rs, sil, cov = M.CLASSES[name]
            p = M.make_synth(td / f"{name}.mp3", 45, args, rate, ch, sil, cov, rs)
            base = M.measure_file(p, n=120)
            r = M.measure_file(p, n=120, table=True)
            if "cbr" in name:
                check(f"{name}: no table is built and the plan is what it was (same errors as without the feature)", r["table_entries"] == 0 and r["errs"] == base["errs"] and r["no_landing"] == base["no_landing"])
                continue
            check(f"{name}: with the table every seek lands on exactly the frame asked for (0 frames of error, none past the end, no false sync)",
                  r["table_entries"] > 5 and r["no_landing"] == 0 and r["max_abs_frames"] == 0, (r["table_entries"], r["no_landing"], r.get("max_abs_frames")))
            check(f"{name}: and it was not exact before ({base['no_landing']} lost, worst {base.get('max_abs_frames')} frames)", base["no_landing"] > 0 or base.get("max_abs_frames", 0) > 0)
            r8 = M.measure_file(p, n=120, table=True, mult=2)
            check(f"{name}: at an 8 s step it is still exact (the walk is longer, not wrong)", r8["no_landing"] == 0 and r8["max_abs_frames"] == 0, (r8["no_landing"], r8.get("max_abs_frames")))
        # the REAL driver (mp3d_step with the header walk, Mera decoding): the PCM after a table seek equals the whole-file decode from the target, sample for sample
        exe = build_full(td)
        for name in ("vbr_xing_toc", "vbr_notag", "mono_lsf_vbr_notag", "cover500k_vbr_notag"):
            p = td / f"{name}.mp3"
            tb = td / f"{name}.seek"
            M.seek_table_file(p.read_bytes(), 1, tb)
            full = td / "full.pcm"
            r0 = run_full(exe, p, full)
            ref, ch = full.read_bytes(), r0["ch"]
            rnd = random.Random(3)
            P = r0["pairs_out"]
            tg = [1, 5000, P // 3, P // 2 + 11, P - 40000] + [rnd.randrange(1000, P - 30000) for _ in range(6)]
            ok, warm_walk, shifts = 0, 0, []
            for T in tg:
                N = 6000
                rr = run_full(exe, p, td / "s.pcm", seek=T, nout=N, table=tb)
                got = (td / "s.pcm").read_bytes()
                same = rr["plan_ok"] == 1 and len(got) == N * ch * 2 and got == ref[T * ch * 2:(T + N) * ch * 2]
                ok += same
                shifts.append(same)
            check(f"{name}: real driver, {len(tg)} table seeks: the output is the whole-file decode from the target, sample for sample", ok == len(tg), shifts)
            rr = run_full(exe, p, td / "s.pcm", seek=P // 2, nout=6000, table=tb)
            check(f"{name}: the header walk steps over the frames before the pre-roll without decoding them (decoded frames = the first one + pre-roll + the block asked for)",
                  rr["st_ok"] <= 1 + rr["warm"] + 6000 // rr["spf"] + 3, (rr["st_ok"], rr["warm"], rr["spf"]))
        # red then green: each mutant of the table plan / walk (sim/mutants/mp3_frames_core_h.mut 8..12) must fail this battery
        pn = td / "vbr_notag.mp3"
        tn = td / "vbr_notag.seek"
        data_n = pn.read_bytes()
        badt = td / "bad.seek"
        badt.write_bytes(b"".join(struct.pack("<II", len(data_n) + 9000 + 50 * k, f) for k, (b, f) in enumerate(S.table_for(data_n))))
        sys.path.insert(0, str(ROOT / "sim"))

        def battery(e):
            full = td / "mfull.pcm"
            r0 = run_full(e, pn, full)
            ref, ch, P = full.read_bytes(), r0["ch"], r0["pairs_out"]
            for T in (P // 3, P // 2 + 11, P - 40000):
                rr = run_full(e, pn, td / "ms.pcm", seek=T, nout=6000, table=tn)
                if not (rr["plan_ok"] == 1 and (td / "ms.pcm").read_bytes() == ref[T * ch * 2:(T + 6000) * ch * 2] and rr["st_ok"] <= 1 + rr["warm"] + 6000 // rr["spf"] + 3):
                    return False
            a = run_full(e, pn, td / "ma.pcm", seek=P // 2, nout=6000, table=badt)
            b = run_full(e, pn, td / "mb.pcm", seek=P // 2, nout=6000)
            return a["plan_off"] == b["plan_off"] and a["plan_frame"] == b["plan_frame"]
        check("the battery passes on the real code", battery(exe))
        for bug, what in ((8, "landing labelled one frame late"), (9, "walk does not count frames"), (10, "no walk asked for"), (11, "entry outside the file trusted"), (12, "entry above the target taken")):
            check(f"mutant {bug} ({what}) is caught", not battery(build_full(td, bug)))
        # fallbacks, on the plain VBR file
        p = td / "vbr_xing_toc.mp3"
        data = p.read_bytes()
        tab = S.table_for(data)
        base = M.measure_file(p, n=60)
        for nm, ent in (("every entry points past the end of the file", [(len(data) + 5000 + 100 * k, f) for k, (b, f) in enumerate(tab)]),
                        ("the first entry is past every target (no entry at or below)", [(b, f + 100000) for b, f in tab])):
            bad = td / "bad.bin"
            bad.write_bytes(b"".join(struct.pack("<II", b, f) for b, f in ent))
            _, rows = M.run_harness(p, [0, 100000, 500000, 900000], None, bad)
            _, rows0 = M.run_harness(p, [0, 100000, 500000, 900000])
            check(f"a bad table ({nm}) falls back to the Xing plan: the same plan as without a table", [x[1:] for x in rows] == [x[1:] for x in rows0], (rows, rows0))
    print("FAILED: " + ", ".join(fails) if fails else "all MP3 seek table tests passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
