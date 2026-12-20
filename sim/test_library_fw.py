#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Runs the real firmware library core (fw2/cores/library_core.h, built by the vendored RISC-V toolchain) under tools/rv32sim.py
against indexes made by tools/tau_library.py, and compares every result with the Python reference reader:
E-codes over a corruption matrix, and hashes of all paths, titles, albums, artists, order tables, jump tables,
shuffle permutations (exact xorshift32 / Fisher-Yates) and album queues.
TAU_BIG=1 also runs the 7,180-track synthetic library (about 10 s)."""
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "sim"))
import tau_library as L
import test_library_index as T

sys.path.insert(0, str(ROOT / "tools")); import toolchain
GCC = Path(toolchain.riscv("gcc"))
fails = []


def check(name, cond, info=""):
    if not cond:
        fails.append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  {info}" if info and not cond else ""))


def build(out, hmem):
    cmd = [str(GCC), "-march=rv32im", "-mabi=ilp32", "-mno-relax", "-O2", "-ffreestanding", "-nostdlib", "-nostartfiles",
           "-Wall", "-Wextra", "-Wno-unused-function", f"-DHMEM={hmem}", "-Wl,--no-warn-rwx-segments",
           "-T", str(ROOT / "tools/host/link.ld"), str(ROOT / "tools/host/start.S"),
           str(ROOT / "tools/host/library_harness.c"), "-o", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode or "warning" in r.stderr:
        print(r.stderr)
        raise SystemExit("harness build failed or warned")


def run(elf, blob, tmp):
    f = Path(tmp) / "idx.bin"
    f.write_bytes(blob)
    r = subprocess.run([sys.executable, str(ROOT / "tools/rv32sim.py"), str(elf), str(f)], capture_output=True, text=True)
    return [ln for ln in r.stdout.splitlines() if not ln.startswith("[")]


def fnv(bs):
    h = 2166136261
    for b in bs:
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return h


def le16(v):
    return bytes([v & 255, (v >> 8) & 255])


def expected(data):
    ix = L.parse(data)
    n = ix.n
    exp = {}
    exp["LOAD"] = f"LOAD OK {n['tracks']} {n['albums']} {n['artists']} {n['playlists']} 0x{ix.build_id:08X}"
    exp["HEADER"] = "HEADER 0x%08X" % fnv(data[:128])
    exp["PATHS"] = "PATHS 0x%08X" % fnv(b"".join(L.track_path(ix, i).encode() + b"\n" for i in range(n["tracks"])))
    tb = b""
    for t in ix.tracks:
        tb += ix.str(t[0]).encode() + b"\n" + le16(t[2]) + le16(t[3]) + le16(t[4]) + bytes([t[5]])
    exp["TRACKS"] = "TRACKS 0x%08X" % fnv(tb)
    ab = b""
    for a in ix.albums:
        ab += ix.str(a[0]).encode() + b"\n" + ix.str(a[1]).encode() + b"\n" + le16(a[2]) + le16(a[3]) + le16(a[4]) + le16(a[5])
    if ix.details:
        db = b""
        for d in ix.details:
            db += bytes([d["codec"], d["ch"], d["bits"], d["flags"]]) + struct.pack("<IIHHhhHHHH", d["rate"], d["size"], d["kbps"], d["cover_kib"], d["tg"], d["ag"], d["tp"], d["ap"], d["delay"], d["pad"])
            db += (ix.str(d["enc_off"]).encode() + b"\n") if d["enc_off"] else b"-"
        exp["DETAILS"] = "DETAILS 0x%08X" % fnv(db)
    exp["ALBUMS"] = "ALBUMS 0x%08X" % fnv(ab)
    if ix.marks is not None:                                              # version 2: marks and chapters (the harness prints MARKS only when the index has the section)
        mb = b""
        for t, (a, b) in zip(ix.tracks, ix.marks):
            kind = b"C" if t[6] & L.TF_CUE else b"H" if t[6] & L.TF_CHAP else b"-"
            mb += kind + (struct.pack("<II", a, b) if kind != b"-" else b"\x00" * 8)
        for st, to in ix.chapters:
            mb += struct.pack("<I", st) + ix.str(to).encode() + b"\n"
        exp["MARKS"] = f"MARKS {len(ix.chapters)} hash 0x%08X" % fnv(mb)
    if ix.seek:                                                           # the MP3 seek table (spec section 18)
        sb = b""
        for t in sorted(ix.seek):
            sb += struct.pack("<HH", t, len(ix.seek[t])) + b"".join(struct.pack("<II", *e) for e in ix.seek[t])
        exp["SEEK"] = f"SEEK {len(ix.seek)} hash 0x%08X" % fnv(sb)
    rb = b""
    for a in ix.artists:
        rb += ix.str(a[0]).encode() + b"\n" + le16(a[1]) + le16(a[2])
    exp["ARTISTS"] = "ARTISTS 0x%08X" % fnv(rb)
    ao, _ = ix.sec["album_by_title"]
    to, _ = ix.sec["track_by_title"]
    ob = data[ao:ao + 2 * n["albums"]] + data[to:to + 2 * n["tracks"]]
    exp["ORDER"] = "ORDER 0x%08X" % fnv(ob)
    lo, _ = ix.sec["letters"]
    exp["LETTERS"] = "LETTERS 0x%08X" % fnv(data[lo:lo + 162])
    lb = b""
    for nm, first, cnt in ix.lists:
        lb += ix.str(nm).encode() + b"\n" + le16(cnt) + b"".join(le16(t) for t in ix.items[first:first + cnt])
    exp["LISTS"] = "LISTS 0x%08X" % fnv(lb)
    if ix.lists:
        f0, fl = ix.lists[0], ix.lists[-1]
        qb = b"".join(le16(t) for t in ix.items[f0[1]:f0[1] + f0[2]]) + b"".join(le16(t) for t in ix.items[fl[1]:fl[1] + fl[2]])
        exp["QLIST"] = f"QLIST {f0[2]} {fl[2]} hash 0x%08X" % fnv(qb)
    jb = b""
    for v, (cnt, name_at) in enumerate(((n["artists"], lambda p: ix.str(ix.artists[p][0])),
                                        (n["albums"], lambda p: ix.str(ix.albums[struct.unpack_from("<H", data, ix.sec["album_by_title"][0] + 2 * p)[0]][0])),
                                        (n["tracks"], lambda p: ix.str(ix.tracks[struct.unpack_from("<H", data, ix.sec["track_by_title"][0] + 2 * p)[0]][0])))):
        cls = [L.sort_key(name_at(p))[0] for p in range(cnt)]          # independent of the jump table
        for p in range(0, cnt, 7 if cnt > 300 else 1):
            nxt = next((q for q in range(p + 1, cnt) if cls[q] > cls[p]), p)
            start = next(q for q in range(cnt) if cls[q] == cls[p])
            if start < p:
                prv = start
            else:
                prev_cls = [c for c in set(cls) if c < cls[p]]
                prv = next(q for q in range(cnt) if cls[q] == max(prev_cls)) if prev_cls else p
            jb += le16(prv) + le16(nxt)
    exp["JUMPS"] = "JUMPS 0x%08X" % fnv(jb)
    for seed in (1, 12345):
        q = list(range(n["tracks"]))
        s = seed
        for i in range(n["tracks"], 1, -1):
            x = s or 0x9E3779B9
            x ^= (x << 13) & 0xFFFFFFFF
            x ^= x >> 17
            x ^= (x << 5) & 0xFFFFFFFF
            s = x
            j = x % i
            q[i - 1], q[j] = q[j], q[i - 1]
        exp[f"SHUF {seed}"] = f"SHUF {seed} dup 0 hash 0x%08X" % fnv(b"".join(le16(v) for v in q))
    if n["albums"]:
        a0, al = ix.albums[0], ix.albums[-1]
        qb = b"".join(le16(a0[4] + i) for i in range(a0[5])) + b"".join(le16(al[4] + i) for i in range(al[5]))
        exp["QALB"] = f"QALB {a0[5]} {al[5]} hash 0x%08X" % fnv(qb)
    return exp


def compare(name, data, elf, tmp):
    out = run(elf, data, tmp)
    exp = expected(data)
    got = {}
    for ln in out:
        for k in ("LOAD", "HEADER", "PATHS", "TRACKS", "DETAILS", "ALBUMS", "ARTISTS", "ORDER", "LETTERS", "JUMPS", "LISTS", "QLIST", "SHUF 1 ", "SHUF 12345", "QALB", "MARKS", "SEEK"):
            if ln.startswith(k):
                got[k.strip() if not k.startswith("SHUF") else k.strip()] = ln
    okall = True
    for k, v in exp.items():
        g = got.get(k)
        if g != v:
            okall = False
            print(f"   mismatch {k}: firmware {g!r} vs reference {v!r}")
    check(name, okall and not any(ln.startswith("PATHFAIL") and ln != "PATHFAIL 0" for ln in out))


def code_of(data):
    try:
        L.parse(data)
        return 0
    except L.LibError as e:
        return e.code


def main():
    if not GCC.exists():
        print("SKIP: vendored RISC-V toolchain not found; firmware library core not run")
        return 0
    with tempfile.TemporaryDirectory() as td:
        small, big = Path(td) / "small.elf", Path(td) / "big.elf"
        build(small, 1 << 16)
        build(big, 3 << 19)
        root = Path(td) / "common"
        T.tree(root)
        entries, pls, _ = L.scan(root, playlists=True)
        d1 = L.build_index(entries, pls, [])
        compare("small tree: every readback matches the reference (paths, titles, albums, artists, order, letters, shuffle, queues)",
                d1, small, td)
        ix = L.parse(d1)
        tr_off = ix.sec["tracks"][0]

        def flip(off, data=d1):
            b = bytearray(data)
            b[off] ^= 0xFF
            return bytes(b)

        def seal_hdr(b):
            b = bytearray(b)
            struct.pack_into("<I", b, 124, zlib.crc32(bytes(b[:124])) & 0xFFFFFFFF)
            return bytes(b)

        def seal_all(b):
            b = bytearray(b)
            c = zlib.crc32(bytes(b[128:])) & 0xFFFFFFFF
            struct.pack_into("<I", b, 24, c)
            struct.pack_into("<I", b, 16, c)
            return seal_hdr(bytes(b))
        swapped = bytearray(d1)
        cases = [
            ("bad magic", flip(0)), ("header CRC", flip(33)), ("version above reader", seal_hdr(T._set16(d1, 6, 3))),
            ("truncated", d1[:-16]), ("appended", d1 + b"\x00" * 16), ("short file", d1[:64]),
            ("body flip", flip(tr_off + 3)), ("string flip", flip(ix.sec["strings"][0] + 5)),
            ("count above cap", seal_hdr(T._set16(d1, 34, 2049))),
            ("section out of range", seal_hdr(T._set32(d1, 48 + 16, len(d1) + 16))),
            ("section misaligned", seal_hdr(T._set32(d1, 48 + 16, tr_off + 4))),
            ("track string offset", seal_all(T._set32(d1, tr_off, 0x7FFFFF))),
            ("track album id", seal_all(T._set16(d1, tr_off + 12, 999))),
            ("playlist section length odd", seal_all(T._set32(d1, 48 + 8 * 7 + 4, ix.sec["playlists"][1] + 1))),
            ("playlist range past its items", seal_all(T._set16(d1, ix.sec["playlists"][0] + 6, 999))),
            ("playlist item is not a track", seal_all(T._set16(d1, ix.sec["playlists"][0] + 8 * ix.n["playlists"], 999))),
        ]
        for name, blob in cases:
            want = code_of(blob)
            out = run(small, blob, td)
            check(f"corruption '{name}': firmware E-code equals reference (E{want})", out and out[0] == f"LOAD E{want}", out[:1])
        out = run(small, b"", td)
        check("empty slot -> E10", out and out[0] == "LOAD E10", out[:1])
        mixes = [dict(name="Mix A", rel_ids=list(range(0, 400, 7))), dict(name="Mix B", rel_ids=[5, 3, 5, 399])]
        syn = L.build_index(L.synth(400, 40, 20), mixes)
        big_idx = L.build_index(L.synth(400, 40, 20), mixes)
        check("synthetic 400-track index verifies", L.verify(big_idx) == [])
        compare("400-track synthetic: readbacks match", syn, big, td)
        # B-727: the optional track details section
        dsyn = L.build_index(L.synth(400, 40, 20, details=True), mixes)
        check("synthetic index with details verifies and carries 400 records", L.verify(dsyn) == [] and L.parse(dsyn).details and len(L.parse(dsyn).details) == 400)
        compare("400 tracks with details: every record and encoder string read back equals the reference (DETAILS hash included)", dsyn, big, td)
        dix = L.parse(dsyn)
        dso = struct.unpack_from("<I", dsyn, 112)[0]
        out = run(big, dsyn, td)
        check("firmware sees the details section (DETAILS line printed)", any(ln.startswith("DETAILS") for ln in out), out[:3])
        out = run(big, big_idx, td)
        check("an index without details prints no DETAILS line and still loads", out and out[0].startswith("LOAD OK") and not any(ln.startswith("DETAILS") for ln in out))
        bad_count = seal_all(T._set32(dsyn, dso + 8, 399))
        out = run(big, bad_count, td)
        check("details with a wrong record count: the library still loads, details are ignored", out and out[0].startswith("LOAD OK") and not any(ln.startswith("DETAILS") for ln in out), out[:2])
        bad_magic = seal_all(T._set32(dsyn, dso, 0x12345678))
        out = run(big, bad_magic, td)
        check("details with a wrong magic: the library still loads, details are ignored", out and out[0].startswith("LOAD OK") and not any(ln.startswith("DETAILS") for ln in out), out[:2])
        bad_len = seal_hdr(T._set32(dsyn, 116, struct.unpack_from("<I", dsyn, 116)[0] + 32))
        out = run(big, bad_len, td)
        check("details length not matching the track count: loads, details ignored", out and out[0].startswith("LOAD OK") and not any(ln.startswith("DETAILS") for ln in out), out[:2])
        # the committed (version 1) loader must accept the new index unchanged: build the harness against the header as it was before B-727
        old_hdr = subprocess.run(["git", "show", "HEAD:fw2/cores/library_core.h"], cwd=ROOT, capture_output=True, text=True)
        if old_hdr.returncode == 0 and "det_off" not in old_hdr.stdout:
            oroot = Path(td) / "old"; (oroot / "fw2/cores").mkdir(parents=True); (oroot / "tools/host").mkdir(parents=True)
            (oroot / "fw2/cores/library_core.h").write_text(old_hdr.stdout)
            for f in ("hostio.h", "link.ld", "start.S"):
                (oroot / "tools/host" / f).write_text((ROOT / "tools/host" / f).read_text())
            h = (ROOT / "tools/host/library_harness.c").read_text()
            a, b2 = h.index("    if (l.det_off) {"), h.index('        out("DETAILS");\n    }\n') + len('        out("DETAILS");\n    }\n')
            (oroot / "tools/host/library_harness.c").write_text(h[:a] + h[b2:])
            oelf = Path(td) / "old.elf"
            cmd = [str(GCC), "-march=rv32im", "-mabi=ilp32", "-mno-relax", "-O2", "-ffreestanding", "-nostdlib", "-nostartfiles", "-Wall", "-Wextra", "-Wno-unused-function",
                   f"-DHMEM={3 << 19}", "-Wl,--no-warn-rwx-segments", "-T", str(oroot / "tools/host/link.ld"), str(oroot / "tools/host/start.S"), str(oroot / "tools/host/library_harness.c"), "-o", str(oelf)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            check("the pre-B-727 harness builds", r.returncode == 0, r.stderr[:200])
            if r.returncode == 0:
                new_out = [ln for ln in run(big, dsyn, td) if not ln.startswith("DETAILS")]
                old_out = run(oelf, dsyn, td)
                check("the version 1 loader (before B-727) loads the index WITH details and reads back identical tracks, albums, artists, order and queues", old_out == new_out and old_out and old_out[0].startswith("LOAD OK"), old_out[:2])
        # ---- spec section 17: index version 2, cue tracks and chapters
        v1 = L.build_index(L.synth(400, 40, 20))
        check("an index with no cue and no chapter is version 1 with an empty extension field (byte for byte as before)",
              struct.unpack_from("<HH", v1, 4) == (1, 1) and v1[120:124] == b"\x00\x00\x00\x00" and L.parse(v1).marks is None)
        v2 = L.build_index(L.synth_cue(300, 10, 8, 12))
        check("synthetic version 2 index (300 cue tracks, 8 books of 12 chapters) verifies", L.verify(v2) == [] and struct.unpack_from("<HH", v2, 4) == (2, 2), L.verify(v2)[:2])
        compare("version 2: marks, chapters and chapter titles read back equal the reference (MARKS hash), every other section too", v2, big, td)
        out = run(big, v2, td)
        check("the firmware prints a MARKS line only for a version 2 index", any(ln.startswith("MARKS 96 ") for ln in out) and not any(ln.startswith("MARKS") for ln in run(big, v1, td)),
            out[:2])
        x2 = L.parse(v2)
        eo = struct.unpack_from("<I", v2, 120)[0]
        mk_off = eo + 16
        ch_off = mk_off + 8 * x2.n["tracks"]
        flagged = [i for i, t in enumerate(x2.tracks) if t[6] & L.TF_CUE]
        booked = [i for i, t in enumerate(x2.tracks) if t[6] & L.TF_CHAP]
        tr = x2.sec["tracks"][0]

        def tflag(i, v, data=v2):
            b = bytearray(data); b[tr + 16 * i + 15] = v
            return seal_all(bytes(b))
        v2cases = [
            ("marks offset misaligned", seal_hdr(T._set32(v2, 120, eo + 4))),
            ("marks offset outside the file", seal_hdr(T._set32(v2, 120, len(v2) + 16))),
            ("marks magic", seal_all(T._set32(v2, eo, 0x12345678))),
            ("marks section version", seal_all(T._set16(v2, eo + 4, 2))),
            ("marks record size", seal_all(T._set16(v2, eo + 6, 12))),
            ("marks count differs from the track count", seal_all(T._set32(v2, eo + 8, 299))),
            ("chapters above the cap", seal_all(T._set32(v2, eo + 12, 16385))),
            ("chapter table longer than the file", seal_all(T._set32(v2, eo + 12, 16384))),
            ("cue end not above start", seal_all(T._set32(T._set32(v2, mk_off + 8 * flagged[1], 500), mk_off + 8 * flagged[1] + 4, 500))),
            ("CUE and CHAP on one track", tflag(booked[0], 3)),
            ("CUE flag on a plain track set in a version 2 index with a zero extension", seal_hdr(T._set32(v2, 120, 0))),
            ("chapter run past the table", seal_all(T._set32(v2, mk_off + 8 * booked[0] + 4, 999))),
            ("chapter run empty", seal_all(T._set32(v2, mk_off + 8 * booked[0] + 4, 0))),
            ("chapter run not consecutive", seal_all(T._set32(v2, mk_off + 8 * booked[1], 3))),
            ("chapter starts do not increase", seal_all(T._set32(v2, ch_off + 8 * 1, 0))),
            ("chapter title offset out of the pool", seal_all(T._set32(v2, ch_off + 4, 0x7FFFFF))),
            ("chapters nobody uses", seal_all(T._set32(v2, mk_off + 8 * booked[-1] + 4, 11))),
            ("a flag bit set on a plain version 1 style track (no marks section)", tflag(0, 1, v1)),
            ("version 2 header on an index whose extension field is zero", seal_hdr(T._set16(T._set16(v1, 4, 2), 6, 2))),
            ("min reader 3", seal_hdr(T._set16(v2, 6, 3))),
            ("flip in the marks", seal_hdr(T._set32(v2, 120, eo)[:eo + 17] + bytes([v2[eo + 17] ^ 1]) + v2[eo + 18:])),
        ]
        for name, blob in v2cases:
            want = code_of(blob)
            out = run(big, blob, td)
            check(f"v2 corruption '{name}': firmware E-code equals reference (E{want})", out and out[0] == f"LOAD E{want}" if want else out and out[0].startswith("LOAD OK"), (want, out[:1]))
        expect = {"marks offset misaligned": 15, "marks offset outside the file": 15, "marks magic": 15, "marks section version": 15, "marks record size": 15,
                  "marks count differs from the track count": 15, "chapters above the cap": 14, "chapter table longer than the file": 15, "cue end not above start": 17,
                  "CUE and CHAP on one track": 17, "chapter run past the table": 17, "chapter run empty": 17, "chapter run not consecutive": 17,
                  "chapter starts do not increase": 17, "chapter title offset out of the pool": 17, "chapters nobody uses": 17,
                  "a flag bit set on a plain version 1 style track (no marks section)": 17, "min reader 3": 11}
        for name, blob in v2cases:
            if name in expect:
                check(f"v2 corruption '{name}' gives the spec's E{expect[name]}", code_of(blob) == expect[name], code_of(blob))
        # the loader that shipped before this section (parent commit) refuses a version 2 index and still loads version 1
        old = subprocess.run(["git", "show", "1717a339:fw2/cores/library_core.h"], cwd=ROOT, capture_output=True, text=True)
        oldh = subprocess.run(["git", "show", "1717a339:tools/host/library_harness.c"], cwd=ROOT, capture_output=True, text=True)
        if old.returncode == 0 and oldh.returncode == 0:
            oroot = Path(td) / "old2"; (oroot / "fw2/cores").mkdir(parents=True); (oroot / "tools/host").mkdir(parents=True)
            (oroot / "fw2/cores/library_core.h").write_text(old.stdout)
            (oroot / "tools/host/library_harness.c").write_text(oldh.stdout)
            for f in ("hostio.h", "link.ld", "start.S"):
                (oroot / "tools/host" / f).write_text((ROOT / "tools/host" / f).read_text())
            (oroot / "fw2/cores/bytes_core.h").write_text((ROOT / "fw2/cores/bytes_core.h").read_text())
            oelf = Path(td) / "old2.elf"
            r = subprocess.run([str(GCC), "-march=rv32im", "-mabi=ilp32", "-mno-relax", "-O2", "-ffreestanding", "-nostdlib", "-nostartfiles", "-Wall", "-Wextra", "-Wno-unused-function",
                                f"-DHMEM={3 << 19}", "-Wl,--no-warn-rwx-segments", "-T", str(oroot / "tools/host/link.ld"), str(oroot / "tools/host/start.S"),
                                str(oroot / "tools/host/library_harness.c"), "-o", str(oelf)], capture_output=True, text=True)
            check("the pre-section loader builds", r.returncode == 0, r.stderr[:200])
            if r.returncode == 0:
                check("the pre-section (version 1) loader refuses a version 2 index with E11", run(oelf, v2, td)[:1] == ["LOAD E11"], run(oelf, v2, td)[:1])
                check("the pre-section loader loads the version 1 index the same builder still writes", run(oelf, v1, td) == run(big, v1, td))
        # the MP3 seek table (spec section 18): read back through lib_seek_find, the corruption matrix, and the loaders that predate it
        def seeded(entries, every, ents=60):
            for i, e in enumerate(entries):
                if e["fmt"] == 1 and i % every == 0:
                    e["seek"] = [(1000 + 417 * k + i, 153 * k) for k in range(ents - i % 7)]
            return entries
        sk1 = L.build_index(seeded(L.synth(400, 40, 20), 3))
        sk2 = L.build_index(seeded(L.synth_cue(300, 10, 8, 12), 2))
        sk1x = L.parse(sk1)
        check("seek table on a plain index: version stays 1 and ext_off points at TSEK", struct.unpack_from("<HH", sk1, 4) == (1, 1) and struct.unpack_from("<I", sk1, 120)[0] and sk1x.seek and L.verify(sk1) == [], L.verify(sk1)[:2])
        check("seek table after the marks of a version 2 index: version 2 and the marks still read", struct.unpack_from("<HH", sk2, 4) == (2, 2) and L.parse(sk2).seek and L.parse(sk2).marks is not None and L.verify(sk2) == [], L.verify(sk2)[:2])
        compare("seek table (plain index): lib_seek_find returns every track's entries as the reference reads them (SEEK hash), every other section too", sk1, big, td)
        compare("seek table (version 2 index with marks): the same, and the marks still read back", sk2, big, td)
        check("the firmware prints a SEEK line only for an index with the table", any(ln.startswith("SEEK ") for ln in run(big, sk1, td)) and not any(ln.startswith("SEEK") for ln in run(big, v1, td)))
        so = struct.unpack_from("<I", sk1, 120)[0]
        nf, ne = struct.unpack_from("<II", sk1, so + 8)
        dr, er = so + 16, so + 16 + 8 * nf
        so2 = ((struct.unpack_from("<I", sk2, 120)[0] + 16 + 8 * (L.parse(sk2).n["tracks"] + len(L.parse(sk2).chapters))) + 15) & ~15
        skcases = [
            ("TSEK magic gone: no table, not an error", seal_all(T._set32(sk1, so, 0x12345678)), 0),
            ("TSEK section version 2", seal_all(T._set16(sk1, so + 4, 2)), 15),
            ("TSEK record size 12", seal_all(T._set16(sk1, so + 6, 12)), 15),
            ("TSEK more files than tracks", seal_all(T._set32(sk1, so + 8, 401)), 15),
            ("TSEK entries above the cap", seal_all(T._set32(sk1, so + 12, 262145)), 14),
            ("TSEK entries longer than the file", seal_all(T._set32(sk1, so + 12, 200000)), 15),
            ("TSEK ext_off misaligned", seal_hdr(T._set32(sk1, 120, so + 4)), 0),
            ("TSEK directory track not ascending", seal_all(T._set16(sk1, dr + 8, struct.unpack_from("<H", sk1, dr)[0])), 17),
            ("TSEK directory track beyond the tracks", seal_all(T._set16(sk1, dr + 8 * (nf - 1), 400)), 17),
            ("TSEK directory count 0", seal_all(T._set16(sk1, dr + 2, 0)), 17),
            ("TSEK run past the entries", seal_all(T._set32(sk1, dr + 4, ne - 2)), 17),
            ("TSEK byte offsets do not increase", seal_all(T._set32(sk1, er + 8, struct.unpack_from("<I", sk1, er)[0])), 17),
            ("TSEK frame indexes do not increase", seal_all(T._set32(sk1, er + 12, 0)), 17),
            ("TSEK after the marks: magic gone", seal_all(T._set32(sk2, so2, 0x12345678)), 0),
            ("TSEK after the marks: record size", seal_all(T._set16(sk2, so2 + 6, 4)), 15),
            ("TSEK after the marks: frames do not increase", seal_all(T._set32(sk2, so2 + 16 + 8 * struct.unpack_from("<I", sk2, so2 + 8)[0] + 12, 0)), 17),
        ]
        for name, blob, want in skcases:
            got = code_of(blob)
            out = run(big, blob, td)
            check(f"seek table corruption '{name}': firmware equals reference and the spec (E{want})", got == want and (out and out[0] == f"LOAD E{want}" if want else out and out[0].startswith("LOAD OK")), (got, out[:1]))
        old3 = subprocess.run(["git", "show", "5d869faf:fw2/cores/library_core.h"], cwd=ROOT, capture_output=True, text=True)
        oldh3 = subprocess.run(["git", "show", "5d869faf:tools/host/library_harness.c"], cwd=ROOT, capture_output=True, text=True)
        if old3.returncode == 0 and oldh3.returncode == 0:
            oroot = Path(td) / "old3"; (oroot / "fw2/cores").mkdir(parents=True); (oroot / "tools/host").mkdir(parents=True)
            (oroot / "fw2/cores/library_core.h").write_text(old3.stdout)
            (oroot / "tools/host/library_harness.c").write_text(oldh3.stdout)
            for f in ("hostio.h", "link.ld", "start.S"):
                (oroot / "tools/host" / f).write_text((ROOT / "tools/host" / f).read_text())
            (oroot / "fw2/cores/bytes_core.h").write_text((ROOT / "fw2/cores/bytes_core.h").read_text())
            oelf = Path(td) / "old3.elf"
            r = subprocess.run([str(GCC), "-march=rv32im", "-mabi=ilp32", "-mno-relax", "-O2", "-ffreestanding", "-nostdlib", "-nostartfiles", "-Wall", "-Wextra", "-Wno-unused-function",
                                f"-DHMEM={3 << 19}", "-Wl,--no-warn-rwx-segments", "-T", str(oroot / "tools/host/link.ld"), str(oroot / "tools/host/start.S"),
                                str(oroot / "tools/host/library_harness.c"), "-o", str(oelf)], capture_output=True, text=True)
            check("the loader that predates the seek table builds", r.returncode == 0, r.stderr[:200])
            if r.returncode == 0:
                for nm, with_t, without_t in (("version 1", sk1, L.build_index(L.synth(400, 40, 20))), ("version 2", sk2, L.build_index(L.synth_cue(300, 10, 8, 12)))):
                    a, b = run(oelf, with_t, td), run(oelf, without_t, td)
                    same = [x for x in a if not x.startswith(("LOAD", "HEADER"))] == [x for x in b if not x.startswith(("LOAD", "HEADER"))]
                    check(f"the pre-table loader loads a {nm} index that carries a seek table and reads everything else the same (it ignores the table)", a[0].startswith("LOAD OK") and same, a[:1])
        # the cap: 16,384 tracks (cue tracks and book tracks), 16,384 chapters, (the image is about 0.9 MiB: the harness memory holds it)
        cap_img = L.build_index(L.synth_cue(16128, 16, 256, 64))
        capx = L.parse(cap_img)
        check("version 2 index at the caps (16,384 tracks, 16,384 chapters) verifies and fits the file limit",
            L.verify(cap_img) == [] and capx.n["tracks"] == 16384 and len(capx.chapters) == 16384 and len(cap_img) < 4 << 20, len(cap_img))
        compare("16,384 tracks with 16,384 chapters: the firmware reads every mark, chapter and title back", cap_img, big, td)
        over = L.synth_cue(16128, 16, 256, 64)
        over[-1]["chapters"].append((10 ** 9, "one too many"))
        try:
            L.build_index(over)
            check("builder refuses chapter 16,385", False)
        except L.LibError as e:
            check("builder refuses chapter 16,385 (E14)", e.code == 14)
        toobig = L.build_index(L.synth(16384, 2048, 1024))
        out = run(small, toobig, td)
        check("index larger than the memory given -> E14 (cannot be held)", out and out[0] == "LOAD E14", out[:1])
        if os.environ.get("TAU_BIG"):
            compare("7,180-track synthetic library: readbacks match", L.build_index(L.synth(7180, 800, 300)), big, td)
    print("FAILED: " + ", ".join(fails) if fails else "all firmware library core tests passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
