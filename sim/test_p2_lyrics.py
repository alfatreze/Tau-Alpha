#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The lyrics file: tools/tau_lyrics.py builds it from a small library (LRC, plain text, an MP3 USLT tag, a FLAC comment), the player's reader (fw2/cores/lyrics_core.h) reads it back.
Mutants of the reader must be caught."""
import struct, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import mutate, toolchain
import make_lyrics_examples
import tau_library as L
import tau_lyrics as LY
import track_key as TK
from test_library_index import make_mp3

fails = 0


def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ((" " + str(extra)[:400]) if (extra and not ok) else ""))
    if not ok: fails += 1


def add_uslt(path, text, enc=1):
    """puts a USLT frame in front of the file's ID3 frames"""
    d = path.read_bytes()
    old = b""
    if d[:3] == b"ID3":
        n = (d[6] << 21) | (d[7] << 14) | (d[8] << 7) | d[9]
        old, d = d[10:10 + n].rstrip(b"\x00"), d[10 + n:]
    body = bytes([enc]) + b"eng" + ("d".encode("utf-16") + b"\x00\x00" + text.encode("utf-16") if enc == 1 else b"d\x00" + text.encode("utf-8"))
    frames = old + b"USLT" + struct.pack(">I", len(body)) + b"\x00\x00" + body
    n = len(frames)
    path.write_bytes(b"ID3\x03\x00\x00" + bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127]) + frames + d)


timed, lines = LY.parse_text("[ar:Someone]\n[offset:+500]\n[00:12.50][01:00.00]Chorus\n[00:01.2]First <00:01.50>word\nno stamp\n[00:30.000]\n")
check("LRC: several stamps on a line, the offset, fractions, word stamps and tag lines",
      timed and lines == [(700, "First word"), (12000, "Chorus"), (29500, ""), (59500, "Chorus")], lines)
check("plain text keeps its empty lines inside and drops them at the ends", LY.parse_text("\n\none\r\n\r\ntwo\n\n") == (False, [(0, "one"), (0, ""), (0, "two")]))
check("folding: curly quotes, dashes and an accented letter outside Latin-1", LY.fold("\u2019Til \u2014 Dvo\u0159\u00e1k\u2026")[0] == b"'Til - Dvor\xe1k...")
check("a script the font lacks is refused, not shown as question marks", LY.blob(False, [(0, "\u3053\u3093\u306b\u3061\u306f")])[0] is None)
long = "word " * 60
b, _ = LY.blob(True, [(5, long)])
parts = LY.unpack(LY.pack({1: (1, b)}))[1][1]
check("a long line is cut at spaces", len(parts) > 1 and all(len(t) <= LY.MAX_LINE and ms == 5 for ms, t in parts) and b" ".join(t for _, t in parts).split() == long.encode().split())
check("size limits hold", len(LY.blob(False, [(0, "x" * 100)] * 1000)[0]) <= LY.MAX_BLOB)

# gfx_text draws no glyph starting past column GFX_W - 16: a centred row is whole only if it was wrapped 16 px narrower than the box (lost letter on DEV 274)
check("rows wrap narrow enough that the last letter is drawn", "in->w - 28u, t, sizeof t" in (ROOT / "fw2/ui/meter_lyrics.c").read_text()
      and "if (x + 16u > GFX_W) break;" in (ROOT / "fw2/gfx/gfx.c").read_text())

# the example files Tau Omega and the plugin test with: made again, they are the same, and the writer still gives the stored result from the stored folder
EX = ROOT / "docs/research/lyrics"
with tempfile.TemporaryDirectory() as td:
    make_lyrics_examples.make(Path(td) / "x")
    tree = lambda d: {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file() and p.name not in ("README.md", ".DS_Store")}
    check("the example files are what tools/make_lyrics_examples.py makes", tree(Path(td) / "x") == tree(EX))
    check("the example folder gives the example file byte for byte", LY.build(EX / "music")[0] == (EX / "tau-lyrics.bin").read_bytes())

with tempfile.TemporaryDirectory() as td:
    td = Path(td); card = td / "common"
    files = ["A/x/01 lrc.mp3", "A/x/02 txt.mp3", "A/x/03 tag.mp3", "A/x/04 none.mp3", "B/y/05 utf8.mp3"]
    for i, f in enumerate(files): make_mp3(card / f, {"TIT2": f[-8:-4], "TPE1": f[0], "TALB": f.split("/")[1], "TRCK": str(i + 1)}, frames=20)
    (card / "A/x/01 lrc.lrc").write_text("[00:05.00]five\n[00:10.00]ten\n[00:20.00]twenty\n", encoding="utf-8")
    (card / "A/x/02 txt.txt").write_bytes("caf\u00e9\nnoir\n".encode("cp1252"))
    add_uslt(card / files[2], "from the tag\nsecond")
    add_uslt(card / files[4], "[00:01.00]tagged lrc", enc=3)
    entries, pls, _ = L.scan(card, playlists=True)
    (card / "tau-library.tdb").write_bytes(L.build_index(entries, pls, []))
    data, rep = LY.build(card)
    (td / "t.bin").write_bytes(data)
    check("the builder finds the .lrc, the .txt and the tags", (rep["timed"], rep["plain"]) == (2, 2), rep)
    exe = td / "h"

    def build(bug):
        r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wno-unused-function", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-o", str(exe),
                                        str(ROOT / "sim/p2_lyrics_harness.c")], bug), env=toolchain.host_env(), capture_output=True, text=True)
        if r.returncode: print(r.stderr[-1500:]); sys.exit(1)

    def read(path, key, *ms):
        o = subprocess.run([str(exe), str(path), f"{key:x}", *map(str, ms)], capture_output=True, text=True)
        return o.stdout.splitlines() if not o.returncode else ["crash", o.stderr[-200:]]

    def results():
        r = {}
        want = LY.unpack(data)
        good = True
        for f in files:
            k = TK.key(f)
            o = read(td / "t.bin", k)
            if k not in want: good &= o == ["none"]; continue
            flags, ls = want[k]
            good &= o == [f"flags {flags} {len(ls)}"] + [f"{ms} {t.hex()}" for ms, t in ls]
        r["every track's words come back as written; one without has none"] = good
        r["an unknown key finds nothing"] = read(td / "t.bin", 0x123) == ["none"] and read(td / "t.bin", 0xFFFFFFFFFFFF) == ["none"]
        o = read(td / "t.bin", TK.key(files[0]), 0, 4999, 5000, 9999, 10000, 25000)
        r["the line of a moment: none before the first, then the last started"] = [x.split()[-1] for x in o if x.startswith("at ")] == ["-1", "-1", "0", "0", "1", "2"]
        for name, bad in (("cut short", data[:-3]), ("wrong magic", b"XLYR" + data[4:]), ("newer version", data[:4] + b"\x02" + data[5:]),
                          ("absurd count", data[:8] + struct.pack("<I", 10 ** 6) + data[12:]), ("length past the end", data[:16 + 12] + struct.pack("<I", 9000) + data[16 + 16:])):
            (td / "bad.bin").write_bytes(bad)
            out = [read(td / "bad.bin", k) for k in want]
            r[f"a file {name} never crashes and gives no words past it"] = all(o[0] != "crash" for o in out) and (name == "length past the end" or name == "cut short" or all(o == ["none"] for o in out))
        e = subprocess.run([str(exe), "even", "10", "95", "100"], capture_output=True, text=True).stdout.strip()
        r["plain words move evenly with the track"] = e == "9"
        k = 0x5AF3; lines_ = [(0, "one two three"), (0, ""), (0, "abcdefghij"), (0, "four five")]
        (td / "w.bin").write_bytes(LY.pack({k: (0, LY.blob(False, lines_)[0])}))
        o = subprocess.run([str(exe), "rows", str(td / "w.bin"), f"{k:x}", "7", "2", "-4", "4"], capture_output=True, text=True).stdout.splitlines()
        r["screen rows: wrapped at spaces, long words cut, an empty line takes a row, counted both ways from the line being sung, nothing past either end"] = o == [
            "row -4 -1 ", "row -3 0 one two", "row -2 0 three", "row -1 1 ", "row 0 2 abcdefg", "row 1 2 hij", "row 2 3 four", "row 3 3 five", "row 4 -1 "]
        return r

    build(0)
    for n, ok in results().items(): check(n, ok)
    for bug in (1, 2, 3, 4):
        build(bug)
        bad = [n for n, ok in results().items() if not ok]
        check(f"mutant caught: {bug}", bool(bad), "not caught")
print("FAILED" if fails else "PASSED", fails)
sys.exit(1 if fails else 0)
