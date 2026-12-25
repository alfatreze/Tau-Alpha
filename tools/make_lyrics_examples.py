#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Makes docs/research/lyrics: a small music folder with lyrics in every form the writer reads, its library, and the tau-lyrics.bin that must come out of it byte for byte.
Tau Omega and the Pocket Sync plugin test their writers with it. Checked by sim/test_p2_lyrics.py.   python3 tools/make_lyrics_examples.py [OUT]"""
import shutil, struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import tau_library as L
import tau_lyrics as LY
from test_library_index import make_flac, make_mp3, ss


def tag(path, body, v4=False, before=b""):
    """replaces the ID3 tag of a file by one with `before` (whole frames) and a USLT frame"""
    d = path.read_bytes()
    d = d[10 + ((d[6] << 21) | (d[7] << 14) | (d[8] << 7) | d[9]):]
    size = ss if v4 else lambda n: struct.pack(">I", n)
    frames = before + b"USLT" + size(len(body)) + b"\0\0" + body
    path.write_bytes(b"ID3" + bytes([4 if v4 else 3, 0, 0]) + ss(len(frames)) + frames + d)


def make(out):
    out = Path(out)
    if out.exists(): shutil.rmtree(out)
    m = out / "music"
    mp3 = lambda rel: make_mp3(m / rel, {"TIT2": Path(rel).stem, "TPE1": "Example", "TALB": rel.split("/")[0]}, frames=4)
    for n in ("01 lrc", "02 text", "03 utf16", "04 bom", "05 none", "06 japanese", "07 long", "08 blank", "09 many", "10 both", "11 some lost"): mp3(f"Files/{n}.mp3")
    f = m / "Files"
    (f / "01 lrc.lrc").write_text("[ar:Someone]\n[offset: +500]\n[00:12.50][01:00.00] Chorus\n[00:01.2]First <00:01.50>word <3\nno stamp\n[00:00.10]soon\n[00:30.000]\n [00:31:05] [02:03]Spaced\n[00:40.]odd\n", encoding="utf-8")
    (f / "02 text.txt").write_bytes("\r\n\r\ncaf\u00e9 \u201cnoir\u201d \u20ac\r\n\r\nsecond\rthird\r\n\r\n".encode("cp1252"))
    (f / "03 utf16.lrc").write_bytes("[00:05.00]Dvo\u0159\u00e1k\u2026 \u2014 \u0152uvre\n[00:02.00]\ufb01rst\n".encode("utf-16"))
    (f / "04 bom.txt").write_text("\ufeffe\u0301t\u00e9 decomposed\n[Verse 1]\n[ti:gone]\nline\ttab\n", encoding="utf-8")
    (f / "06 japanese.lrc").write_text("[00:01.00]\u3053\u3093\u306b\u3061\u306f\n", encoding="utf-8")
    (f / "07 long.txt").write_text("word " * 60 + "\n" + "x" * 250 + "\n", encoding="utf-8")
    (f / "08 blank.txt").write_text(" \n\n", encoding="utf-8")
    (f / "09 many.txt").write_text("".join(f"line {i} " + "y" * (i % 50) + "\n" for i in range(450)), encoding="utf-8")
    (f / "10 both.lrc").write_text("[00:01.00]the lrc wins\n", encoding="utf-8")
    (f / "10 both.txt").write_text("not this\n", encoding="utf-8")
    (f / "11 some lost.txt").write_text("mostly shown, one \u65e5 lost\n", encoding="utf-8")
    for n in ("1 utf16", "2 utf8 v4", "3 latin", "4 utf16be", "5 after a picture"): mp3(f"Tags/{n}.mp3")
    t = m / "Tags"
    tag(t / "1 utf16.mp3", b"\1eng" + "d".encode("utf-16") + b"\0\0" + "from the tag\nsecond \u00e9".encode("utf-16"))
    tag(t / "2 utf8 v4.mp3", b"\3engd\0" + "[00:01.00]tagged lrc\n[00:02.00]caf\u00e9".encode() + b"\0", v4=True)
    tag(t / "3 latin.mp3", b"\0eng\0" + "ol\u00e9\nol\u00e9".encode("latin-1"))
    tag(t / "4 utf16be.mp3", b"\2eng" + b"\0\0" + "big end".encode("utf-16-be"), v4=True)
    tag(t / "5 after a picture.mp3", b"\3eng\0behind the picture", before=b"APIC" + struct.pack(">I", 3000) + b"\0\0" + b"\x55" * 3000)
    make_flac(m / "Flac/1 lyrics.flac", {"TITLE": "1", "ARTIST": "Example", "ALBUM": "Flac", "LYRICS": "[00:01.00]from flac"}, seconds=5)
    make_flac(m / "Flac/2 unsynced.flac", {"TITLE": "2", "ARTIST": "Example", "ALBUM": "Flac", "lyrics": " ", "UnsyncedLyrics": "plain = flac"}, seconds=5)
    make_flac(m / "Cue/disc.flac", {"TITLE": "disc", "ARTIST": "Example", "ALBUM": "Cue"}, seconds=60)
    (m / "Cue/disc.cue").write_text('TITLE "Cue"\nPERFORMER "Example"\nFILE "disc.flac" WAVE\n  TRACK 01 AUDIO\n    TITLE "One"\n    INDEX 01 00:00:00\n  TRACK 02 AUDIO\n    TITLE "Two"\n    INDEX 01 00:20:00\n')
    (m / "Cue/disc.txt").write_text("a cue track gets no words\n")
    entries, pls, _ = L.scan(m, playlists=True)
    (m / "tau-library.tdb").write_bytes(L.build_index(entries, pls, []))
    data, rep = LY.build(m)
    (out / "tau-lyrics.bin").write_bytes(data)
    return rep


if __name__ == "__main__":
    print(make(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs/research/lyrics"))
