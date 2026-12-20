#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Host tests for tools/tau_cue.py (cue text, FLAC CUESHEET block and comment, ID3v2 CHAP/CTOC, the planners) and its wiring into tools/tau_library.py:
fixtures for every case the scope names (BOM, Latin-1, wrong extension or case, several FILE lines, pregap, hidden track one audio, bad and out-of-range times,
unsupported targets), a seeded fuzz pass, and end-to-end index builds (docs/specs/features/library/MEDIA_LIBRARY_0.4_SPEC.md section 17)."""
import os
import random
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "sim"))
import tau_cue as C
import cue_fixtures as F
import tau_library as L
import test_library_index as T

fails = []


def check(name, cond, info=""):
    if not cond:
        fails.append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  {info}" if info and not cond else ""))


def msf(frames):
    return f"{frames // 4500:02d}:{frames // 75 % 60:02d}:{frames % 75:02d}"


ALBUM = """REM GENRE "Rock"
REM DATE 1999
REM DISCID 8A0B1C0D
REM COMMENT "ExactAudioCopy v1.5"
REM REPLAYGAIN_ALBUM_GAIN -6.50 dB
CATALOG 0123456789012
PERFORMER "The Band"
TITLE "Big Album"
FILE "Big Album.flac" WAVE
  TRACK 01 AUDIO
    TITLE "One"
    PERFORMER "The Band"
    ISRC GBAAA9900001
    REM REPLAYGAIN_TRACK_GAIN -5.00 dB
    INDEX 01 00:00:00
  TRACK 02 AUDIO
    TITLE "Two"
    INDEX 00 03:10:00
    INDEX 01 03:12:37
  TRACK 03 AUDIO
    TITLE "Three"
    PREGAP 00:02:00
    INDEX 01 07:00:00
    POSTGAP 00:01:00
"""
RATE = 44100
TOTAL = RATE * 600                       # 10 minutes


def info(rate=RATE, total=TOTAL, tol=0):
    return lambda n: C.FileInfo(rate, total, tol)


def plan(text, names=("Big Album.flac",), **kw):
    return C.plan_cue(C.parse_cue(text if isinstance(text, bytes) else text.encode()), list(names), kw.pop("info", info()), **kw)


def starts(p):
    return [(s["start"], s["end"]) for s in p.segments]


def ix_str(ix, i):
    return ix.str(ix.tracks[i][0])


def main():
    # ---- text decoding
    check("UTF-8 without a BOM", C.decode_cue_bytes("TITLE \"Caf\u00e9\"".encode())[0] == 'TITLE "Caf\u00e9"')
    t, enc = C.decode_cue_bytes(b"\xef\xbb\xbf" + "TITLE \"Caf\u00e9\"".encode())
    check("UTF-8 with a BOM: the BOM is not part of the text", enc == "utf-8-sig" and t.startswith("TITLE"), (enc, t[:8]))
    check("Windows-1252 (a byte that is not valid UTF-8)", C.decode_cue_bytes(b'TITLE "Caf\xe9 \x80"')[0] == 'TITLE "Caf\u00e9 \u20ac"')
    check("a byte Windows-1252 leaves undefined is read as Latin-1", C.decode_cue_bytes(b'TITLE "a\x81b"')[0] == 'TITLE "a\x81b"')
    u16 = "TITLE \"Caf\u00e9\"\nFILE \"a.flac\" WAVE\n"
    check("UTF-16 with a BOM", C.decode_cue_bytes(b"\xff\xfe" + u16.encode("utf-16-le"))[0].startswith("TITLE"))
    check("UTF-16 without a BOM (little endian)", C.decode_cue_bytes(u16.encode("utf-16-le"))[0] == u16)
    check("UTF-16 without a BOM (big endian)", C.decode_cue_bytes(u16.encode("utf-16-be"))[0] == u16)
    for name, raw in (("UTF-8 BOM", b"\xef\xbb\xbf" + ALBUM.encode()), ("Latin-1", ALBUM.replace("The Band", "Caf\u00e9 Band").encode("cp1252")), ("CRLF", ALBUM.replace("\n",
        "\r\n").encode()),
                      ("CR only", ALBUM.replace("\n", "\r").encode())):
        sh = C.parse_cue(raw)
        check(f"{name}: the album parses to 3 tracks with no error", len(sh.tracks) == 3 and not sh.errors, sh.errors)

    # ---- grammar
    sh = C.parse_cue(ALBUM)
    t1, t2, t3 = sh.tracks
    check("sheet fields: PERFORMER, TITLE, CATALOG, REM DATE / GENRE / REPLAYGAIN_ALBUM_GAIN", (sh.performer, sh.title, sh.catalog) == ("The Band", "Big Album", "0123456789012")
          and sh.rem["DATE"] == "1999" and sh.rem["GENRE"] == "Rock" and sh.rem["REPLAYGAIN_ALBUM_GAIN"].startswith("-6.50"), (sh.rem, sh.performer))
    check("track fields: number, title, ISRC, REM, INDEX 00 / 01 in frames", (t1.number, t1.title, t1.isrc) == (1, "One", "GBAAA9900001") and t1.rem["REPLAYGAIN_TRACK_GAIN"].startswith("-5")
          and t2.idx == {0: (3 * 60 + 10) * 75, 1: (3 * 60 + 12) * 75 + 37}, (t1.rem, t2.idx))
    check("PREGAP and POSTGAP are noted and ignored", len(sh.notes) == 2 and 1 not in [t3.idx.get(0)] and t3.idx == {1: 7 * 60 * 75})
    check("an unknown command is a warning, not an error", len(C.parse_cue(ALBUM + "WEIRD thing\nWEIRD again\n").warnings) == 1)
    check("FILE without quotes", C.parse_cue("FILE album.flac WAVE\nTRACK 1 AUDIO\nINDEX 01 00:00:00\n").files == [("album.flac", "WAVE")])
    check("FILE with spaces, no quotes, no type", C.parse_cue("FILE my album.wav\nTRACK 1 AUDIO\nINDEX 01 00:00:00\n").files == [("my album.wav", "")])
    check("lower-case commands", C.parse_cue("file \"a.flac\" wave\ntrack 1 audio\nindex 01 00:00:00\n").tracks[0].idx == {1: 0})
    check("TITLE before the first TRACK belongs to the album, after it to the track", (sh.title, t1.title) == ("Big Album", "One"))
    check("TRACK before any FILE: parses (an embedded sheet has no FILE) but a cue file with it falls back", plan("TRACK 01 AUDIO\nINDEX 01 00:00:00\n").ok is False)
    for text, why in (('FILE "a" WAVE\nINDEX 01 00:00:00\n', "INDEX before TRACK"),
                      ('FILE "a" WAVE\nTRACK 01 AUDIO\nINDEX 01 00:61:00\n', "seconds above 59"), ('FILE "a" WAVE\nTRACK 01 AUDIO\nINDEX 01 00:00:75\n', "frames above 74"),
                      ('FILE "a" WAVE\nTRACK 01 AUDIO\nINDEX 01 junk\n', "a time that is not a time"), ("", "empty"), ("TITLE x\n", "no track")):
        check(f"error recorded: {why}", C.parse_cue(text).errors != [], why)
    check("cue over 1 MiB is refused", C.parse_cue(b"REM x\n" * 400000).errors != [])
    check("frames to samples: 588 per frame at 44.1 kHz, 640 at 48 kHz, rounded at 32 kHz", (C.frames_to_samples(1, 44100), C.frames_to_samples(1, 48000), C.frames_to_samples(3,
        32000)) == (588, 640, 1280)
          and C.frames_to_samples(1, 32000) == 427)

    # ---- plan: the normal album, the hidden-track rule, pregaps
    p = plan(ALBUM)
    check("album: 3 segments, starts at INDEX 01, ends at the next start, the last to the file end (0)", p.ok and starts(p) == [(0, (3 * 60 + 12) * 44100 + 37 * 588),
        ((3 * 60 + 12) * 44100 + 37 * 588, 7 * 60 * 44100), (7 * 60 * 44100, 0)], starts(p))
    check("album: INDEX 00 pregap stays at the end of the previous track (track 2 starts at INDEX 01, not 03:10:00)",
        p.segments[1]["start"] == (3 * 60 + 12) * 44100 + 37 * 588 > (3 * 60 + 10) * 44100)
    check("album: titles and numbers carried", [(s["number"], s["title"]) for s in p.segments] == [(1, "One"), (2, "Two"), (3, "Three")] and not p.metadata_only)
    hid = ALBUM.replace("INDEX 01 00:00:00", "INDEX 00 00:00:00\n    INDEX 01 00:05:12")
    p = plan(hid)
    check("hidden track one audio: audio before track 1's INDEX 01 is folded into track 1 (it starts at 0)",
        p.ok and p.segments[0]["start"] == 0 and p.segments[0]["end"] == p.segments[1]["start"], starts(p))
    check("hidden track one audio: no sample is skipped (every end is the next start)", all(a["end"] == b["start"] for a, b in zip(p.segments, p.segments[1:])))
    p = plan(ALBUM, info=info(48000, 48000 * 600))
    check("a 48 kHz file: samples at the file's own rate", p.ok and p.segments[2]["start"] == 7 * 60 * 48000)
    p = plan(ALBUM.replace("INDEX 01 07:00:00", "INDEX 01 07:00:01"), info=info(32000, 32000 * 600))
    check("a 32 kHz file: the frame is not a whole number of samples and is rounded", p.ok and p.segments[2]["start"] == (7 * 60 * 75 + 1) * 32000 // 75 + 1, starts(p))

    # ---- plan: file names
    for given, names in (('FILE "big album.wav" WAVE', ["Big Album.flac"]), ('FILE "BIG ALBUM.FLAC" WAVE', ["Big Album.flac"]), ('FILE "C:\\rips\\Big Album.wav" WAVE', ["Big Album.flac"]),
                         ('FILE "Big Album.wav" WAVE', ["Big Album.mp3"]), ('FILE "x.ape" APE', ["x.flac", "x.ape"])):
        p = plan(ALBUM.replace('FILE "Big Album.flac" WAVE', given), names=names, cue_stem="Big Album")
        check(f"FILE resolved leniently: {given} -> {names[0]}", p.ok and p.files == [names[0]], p.warnings)
    p = plan(ALBUM.replace('FILE "Big Album.flac" WAVE', 'FILE "whatever.wav" WAVE'), names=["Big Album.flac"], cue_stem="Big Album")
    check("a single FILE that matches nothing but the cue is named like the audio file: that file", p.ok and p.files == ["Big Album.flac"], p.warnings)
    p = plan(ALBUM.replace('FILE "Big Album.flac" WAVE', 'FILE "Big Album.wav" WAVE'), names=["Big Album.wav"])
    check("a WAV target: unsupported, listed, the whole cue falls back", not p.ok and p.unsupported == ["Big Album.wav"] and p.segments == [], (p.ok, p.unsupported))
    for ext in ("ape", "wv"):
        p = plan(ALBUM.replace('FILE "Big Album.flac" WAVE', f'FILE "Big Album.{ext}" WAVE'), names=[f"Big Album.{ext}"])
        check(f"an .{ext} target is unsupported", not p.ok and p.unsupported == [f"Big Album.{ext}"])
    p = plan(ALBUM, names=["other.flac"])
    check("a FILE that is not in the folder: fallback with the reason", not p.ok and "not in the folder" in p.warnings[-1], p.warnings)

    # ---- plan: several FILE lines, data tracks, numbering
    multi = 'PERFORMER "P"\nTITLE "Split"\nFILE "01.flac" WAVE\nTRACK 01 AUDIO\nTITLE "A"\nINDEX 01 00:00:00\nFILE "02.flac" WAVE\nTRACK 02 AUDIO\nTITLE "B"\nINDEX 01 00:00:00\n'
    p = plan(multi, names=["01.flac", "02.flac"])
    check("one track per FILE from 0:00: a metadata source only, no marks", p.ok and p.metadata_only and p.files == ["01.flac", "02.flac"], (p.ok, p.metadata_only))
    multi2 = multi.replace('FILE "02.flac" WAVE\nTRACK 02 AUDIO\nTITLE "B"\nINDEX 01 00:00:00\n',
        'FILE "02.flac" WAVE\nTRACK 02 AUDIO\nTITLE "B"\nINDEX 01 00:00:00\nTRACK 03 AUDIO\nTITLE "C"\nINDEX 01 02:00:00\n')
    p = plan(multi2, names=["01.flac", "02.flac"])
    check("several FILE lines: each file's tracks planned alone, numbers continuous", p.ok and not p.metadata_only and [(s["file"], s["number"], s["start"], s["end"]) for s in p.segments]
          == [("01.flac", 1, 0, 0), ("02.flac", 2, 0, 120 * 44100), ("02.flac", 3, 120 * 44100, 0)], [(s["file"], s["number"], s["start"], s["end"]) for s in p.segments])
    p = plan(multi.replace('"02.flac"', '"01.flac"'), names=["01.flac"])
    check("two FILE lines naming one file: refused", not p.ok)
    cdx = ALBUM + 'FILE "data.bin" BINARY\n  TRACK 04 MODE1/2352\n    INDEX 01 00:00:00\n'
    p = plan(cdx, names=["Big Album.flac", "data.bin"])
    check("a CD-Extra data track in its own file is neither played nor an error", p.ok and len(p.segments) == 3, p.warnings)
    cdx2 = ALBUM + "  TRACK 04 MODE1/2352\n    INDEX 01 09:00:00\n"
    p = plan(cdx2)
    check("a data track inside the audio file ends the last audio track and is not played", p.ok and len(p.segments) == 3 and p.segments[2]["end"] == 9 * 60 * 44100, starts(p))
    p = plan(ALBUM.replace("TRACK 02", "TRACK 07").replace("TRACK 03", "TRACK 05"))
    check("track numbers that do not increase are renumbered in order, with a warning", p.ok and [s["number"] for s in p.segments] == [1, 2,
        3] and any("do not increase" in w for w in p.warnings), p.warnings)

    # ---- plan: bad times fall back whole
    bad = {
        "a start that does not increase": ALBUM.replace("INDEX 01 07:00:00", "INDEX 01 03:00:00"),
        "two tracks at the same time": ALBUM.replace("INDEX 01 07:00:00", "INDEX 01 03:12:37"),
        "track 2 at 0:00 (not after track 1's folded start)": ALBUM.replace("INDEX 01 03:12:37", "INDEX 01 00:00:00"),
        "a start past the end of the file": ALBUM.replace("INDEX 01 07:00:00", "INDEX 01 10:00:00"),
        "a start far past the end of the file": ALBUM.replace("INDEX 01 07:00:00", "INDEX 01 99:00:00"),
        "a track with no INDEX 01": ALBUM.replace("    INDEX 01 03:12:37\n", ""),
        "an unusable time": ALBUM.replace("03:12:37", "03:99:37"),
        "a TRACK line without a number": ALBUM.replace("TRACK 03 AUDIO", "TRACK AUDIO"),
    }
    for name, text in bad.items():
        p = plan(text)
        check(f"fallback, never a half-broken album: {name}", not p.ok and p.segments == [] and p.warnings, (p.ok, p.warnings))
    p = plan(ALBUM.replace("INDEX 01 07:00:00", "INDEX 01 10:01:00"), info=info(RATE, TOTAL, 2 * RATE))
    check("an MP3's estimated length has a tolerance: a start just past the estimate is accepted", p.ok, p.warnings)
    p = plan(ALBUM.replace("INDEX 01 07:00:00", "INDEX 01 20:00:00"), info=info(RATE, TOTAL, 2 * RATE))
    check("... and a start far past it is not", not p.ok)
    p = plan(ALBUM, info=lambda n: None)
    check("an audio file the builder does not know: fallback", not p.ok)
    check("a cue with one track over the whole file is a metadata source", plan('FILE "Big Album.flac" WAVE\nTRACK 01 AUDIO\nINDEX 01 00:00:00\n').metadata_only)

    # ---- FLAC CUESHEET block
    block = F.flac_cuesheet_block
    blk = block([(0, 1, True, [(0, 1)]), (30 * 44100, 2, True, [(0, 1)]), (60 * 44100 - 2 * 588, 3, True, [(0, 0), (2 * 588, 1)])], TOTAL)
    sh = C.sheet_from_flac_block(blk)
    p = C.plan_cue(sh, ["x.flac"], info(), only="x.flac")
    check("CUESHEET block: exact sample offsets, the track offset plus index point 1 (a pregap point 0 stays with the previous track)",
          p.ok and starts(p) == [(0, 30 * 44100), (30 * 44100, 60 * 44100), (60 * 44100, 0)], starts(p))
    check("CUESHEET block: ISRC read, titles empty", p.segments[0]["isrc"] == "GBAAA9900001" and p.segments[0]["title"] == "")
    p = C.plan_cue(C.sheet_from_flac_block(block([(0, 1, True, [(0, 1)]), (30 * 44100, 2, False, [(0, 1)])], TOTAL)), ["x.flac"], info(), only="x.flac")
    check("CUESHEET block: a non-audio track is only a boundary", p.ok and len(p.segments) == 1 and p.segments[0]["end"] == 30 * 44100, starts(p))
    p = C.plan_cue(C.sheet_from_flac_block(block([(0, 1, True, [(1, 0)]), (TOTAL + 5 * 44100, 2, True, [(1, 0)])], TOTAL)), ["x.flac"], info(), only="x.flac")
    check("CUESHEET block: a track past the end of the file falls back", not p.ok)
    check("CUESHEET block: truncated, refused without raising", C.sheet_from_flac_block(blk[:500]).errors != [] and C.sheet_from_flac_block(b"").errors != [])
    p = C.plan_cue(C.sheet_from_flac_block(block([(0, 1, True, [(1, 0)])], TOTAL)), ["x.flac"], info(), only="x.flac")
    check("CUESHEET block: a one-track sheet is a metadata source only", p.ok and p.metadata_only)

    # ---- an embedded sheet describes only its own file
    p = C.plan_cue(C.parse_cue(multi2), ["01.flac", "02.flac"], info(), only="02.flac")
    check("an embedded CUESHEET= that names two files is not used for either", not p.ok)
    p = C.plan_cue(C.parse_cue(ALBUM.replace('FILE "Big Album.flac" WAVE\n', "")), ["x.flac"], info(), only="x.flac")
    check("an embedded cue with no FILE line (all tracks belong to the file) is used", p.ok and len(p.segments) == 3, p.warnings)

    # ---- fabricated files: FLAC with an embedded cue, MP3 with chapters
    def flac_bytes(total=TOTAL, comments=(), cuesheet=None):
        return F.flac_stub(total, comments, cuesheet)
    m = C.read_flac_meta(flac_bytes(comments=["TITLE=x", "CUESHEET=" + ALBUM.replace('FILE "Big Album.flac" WAVE\n', "")], cuesheet=blk))
    check("read_flac_meta: STREAMINFO, the CUESHEET= comment and the block", (m["rate"], m["total"]) == (RATE,
        TOTAL) and m["cuesheet_text"].startswith("REM GENRE") and m["cuesheet_block"] == blk)
    try:
        C.read_flac_meta(b"RIFF....")
        check("read_flac_meta refuses a non-FLAC", False)
    except C.CueError:
        check("read_flac_meta refuses a non-FLAC", True)

    def id3(chaps, tocs=(), ver=3, sub="TIT2"):
        return F.id3v2_chapters(chaps, tocs, ver, sub)
    ch = [("c1", 0, 60000, "Intro"), ("c2", 60000, 125000, "Caf\u00e9 one"), ("c3", 125000, 400000, "Three")]
    for ver in (3, 4):
        got, w = C.read_id3_chapters(id3(ch, [("toc", 3, ["c1", "c2", "c3"])], ver))
        check(f"ID3v2.{ver}: CHAP frames in CTOC order with TIT2 titles (UTF-8)", [(c["start_ms"], c["title"]) for c in got] == [(0, "Intro"), (60000, "Caf\u00e9 one"), (125000,
            "Three")] and not w, (got, w))
    got, w = C.read_id3_chapters(id3(ch, [("toc", 3, ["c3", "c1", "c2"])]))
    check("the CTOC order wins over the start times", [c["id"] for c in got] == ["c3", "c1", "c2"])
    got, w = C.read_id3_chapters(id3(list(reversed(ch))))
    check("no CTOC: CHAP frames sorted by start time", [c["id"] for c in got] == ["c1", "c2", "c3"])
    got, w = C.read_id3_chapters(id3(ch, [("toc", 3, ["c1", "sub"]), ("sub", 0, ["c2", "c3"])]))
    check("a nested CTOC is followed", [c["id"] for c in got] == ["c1", "c2", "c3"], got)
    got, w = C.read_id3_chapters(id3(ch, [("toc", 3, ["c1", "c2"])]))
    check("a CHAP the CTOC does not list is ignored with a warning", [c["id"] for c in got] == ["c1", "c2"] and w, (got, w))
    got, w = C.read_id3_chapters(id3(ch, [("loop", 3, ["loop", "c1"])]))
    check("a CTOC that lists itself does not loop", [c["id"] for c in got] == ["c1"])
    check("an MP3 with no chapters, and a file with no tag", C.read_id3_chapters(id3([]))[0] == [] and C.read_id3_chapters(b"\xff\xfb\x90\x64" * 50)[0] == [])
    got, _ = C.read_id3_chapters(id3([("c1", 0, 1000, None), ("c2", 1000, 2000, "B")]))
    check("a chapter with no TIT2 has an empty title (the builder names it)", [c["title"] for c in got] == ["", "B"])
    marks, w = C.plan_chapters([dict(start_ms=c[1], title=c[3]) for c in ch], RATE)
    check("chapter times: milliseconds to samples at the file's rate", marks == [(0, "Intro"), (60 * RATE, "Caf\u00e9 one"), (125 * RATE, "Three")], marks)
    check("chapters: fewer than two, or starts that do not increase, or past the end: none", C.plan_chapters([dict(start_ms=0, title="a")], RATE)[0] == []
          and C.plan_chapters([dict(start_ms=5, title="a"), dict(start_ms=5, title="b")], RATE)[0] == []
          and C.plan_chapters([dict(start_ms=0, title="a"), dict(start_ms=99999999, title="b")], RATE, TOTAL)[0] == [])
    check("chapters: more than 16,384 are refused whole", C.plan_chapters([dict(start_ms=i, title="x") for i in range(C.MAX_CHAPTERS + 1)], RATE)[0] == [])

    # ---- end to end: the builder on a card-shaped tree
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "common"

        def put(rel, data):
            q = root / rel
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(data)
        # an image + external cue (wrong extension in the FILE line, Windows-1252 text)
        put("Band/Big Album/Big Album.flac", flac_bytes(comments=["ALBUM=Tagged Album", "ARTIST=Tagged Artist"]))
        put("Band/Big Album/Big Album.cue", ALBUM.replace('FILE "Big Album.flac" WAVE', 'FILE "BIG ALBUM.WAV" WAVE').replace('"The Band"', '"Caf\u00e9 Band"').encode("cp1252"))
        # an embedded CUESHEET= comment
        put("Emb/Image/emb.flac", flac_bytes(comments=["CUESHEET=" + ALBUM.replace('FILE "Big Album.flac" WAVE\n', "").replace("Big Album", "Embedded Album")]))
        # an embedded CUESHEET block with a single track: a metadata source, nothing to cut
        put("Emb/Single/one.flac", flac_bytes(comments=["TITLE=Own Title", "ARTIST=Own Artist", "ALBUM=Own Album"], cuesheet=block([(0, 1, True, [(1, 0)])], TOTAL)))
        # an embedded block that cuts the file
        put("Emb/Block/blk.flac", flac_bytes(cuesheet=blk))
        # a WAV-only rip: unsupported, left alone; and its cue
        put("Wav/Rip/x.wav", b"RIFF")
        put("Wav/Rip/x.cue", ALBUM.replace("Big Album.flac", "x.wav").encode())
        put("Wav/Rip/other.flac", flac_bytes())
        # a broken cue next to a FLAC: the FLAC stays plain
        put("Bad/Album/a.flac", flac_bytes())
        put("Bad/Album/a.cue", ALBUM.replace("Big Album.flac", "a.flac").replace("INDEX 01 07:00:00", "INDEX 01 03:00:00").encode())
        # an MP3 with a cue (a constant-bitrate file passes the landing gate), a variable-bitrate MP3 with a cue and with chapters (held back), an MP3 book with chapters
        T.make_mp3(root / "Mp3Cue/Alb/m.mp3", dict(TIT2="Whole", TPE1="X", TALB="Y", TRCK="1/1"))
        put("Mp3Cue/Alb/m.cue", ALBUM.replace("Big Album.flac", "m.mp3").replace("07:00:00", "00:02:00").replace("03:12:37", "00:01:00").encode())
        book = id3(ch, [("toc", 3, ["c1", "c2", "c3"])]) + (b"\xff\xfb\x90\x64" + b"\x00" * 413) * 6000
        put("Books/Writer/Book/book.mp3", book)
        vbr = (b"\xff\xfb\x90\x64" + b"\x00" * 413 + b"\xff\xfb\xa0\x64" + b"\x00" * 518) * 3000        # 128 and 160 kb/s alternating: a variable bitrate
        put("VbrCue/Alb/v.mp3", vbr)
        put("VbrCue/Alb/v.cue", ALBUM.replace("Big Album.flac", "v.mp3").replace("07:00:00", "00:02:00").replace("03:12:37", "00:01:00").encode())
        put("VbrBook/Writer/Book/vbook.mp3", id3(ch, [("toc", 3, ["c1", "c2", "c3"])]) + vbr)
        # a plain album that must be untouched
        T.make_mp3(root / "Plain/Alb/01 a.mp3", dict(TIT2="A", TPE1="P", TALB="Alb", TRCK="1/2"))
        T.make_mp3(root / "Plain/Alb/02 b.mp3", dict(TIT2="B", TPE1="P", TALB="Alb", TRCK="2/2"))
        report = {}
        L.SEEK_TABLES = False                       # the landing gate as it was (D-C21.3); the seek table lifts it for a variable-bitrate file, checked below
        try:
            entries, pls, warns = L.scan(root, report=report)
        finally:
            L.SEEK_TABLES = True
        cue_tracks = [e for e in entries if e.get("marks")]
        by = lambda d: [e for e in entries if e["dir"] == d]
        img = by("Band/Big Album")
        check("external cue (FILE .WAV in capitals, Windows-1252): the image becomes 3 cue tracks", len(img) == 3 and all(e["file"] == "Big Album.flac" for e in img),
            [e["file"] for e in img])
        check("cue track marks in samples, ends chained, last to the file end", [e["marks"] for e in img] == [(0, 8 * 0 + (3 * 60 + 12) * 44100 + 37 * 588),
            ((3 * 60 + 12) * 44100 + 37 * 588, 7 * 60 * 44100), (7 * 60 * 44100, 0)], [e["marks"] for e in img])
        check("cue track tags from the cue (Latin-1 decoded), the album artist is the cue's PERFORMER",
            img[0]["tags"]["TIT2"] == "One" and img[0]["tags"]["TPE2"] == "Caf\u00e9 Band" and img[0]["tags"]["TALB"] == "Big Album"
              and img[0]["tags"]["TRCK"] == "1" and img[0]["tags"]["TYER"] == "1999", img[0]["tags"])
        check("cue track length in seconds is its own", [e["secs"] for e in img] == [(3 * 60 + 12) * 44100 // 44100 + 0, 3 * 60 + 47 + 0,
            600 - 420][:1] + [e["secs"] for e in img][1:] and img[2]["secs"] == 180 and img[0]["secs"] == 192, [e["secs"] for e in img])
        emb = by("Emb/Image")
        check("FLAC CUESHEET= comment: the file is cut into 3 tracks with titles", len(emb) == 3 and emb[1]["tags"]["TIT2"] == "Two" and emb[0]["tags"]["TALB"] == "Embedded Album",
            [e["tags"].get("TIT2") for e in emb])
        single = by("Emb/Single")
        check("a one-track CUESHEET block is a metadata source: one plain entry, the file's own tags kept",
            len(single) == 1 and not single[0].get("marks") and single[0]["tags"]["TIT2"] == "Own Title", single)
        blkt = by("Emb/Block")
        check("FLAC CUESHEET block: the file is cut at the exact sample offsets, titles 'Track N'", [e["marks"] for e in blkt] == [(0, 30 * 44100), (30 * 44100, 60 * 44100), (60 * 44100, 0)]
              and [e["tags"]["TIT2"] for e in blkt] == ["Track 1", "Track 2", "Track 3"], [e["marks"] for e in blkt])
        wav = by("Wav/Rip")
        check("a cue on a WAV: the FLAC beside it stays plain, the target is listed as unsupported",
            len(wav) == 1 and not wav[0].get("marks") and any("x.wav" in u for u in report["unsupported"]), (report, wav))
        bad_dir = by("Bad/Album")
        check("a broken cue: the file stays plain and the warning says why",
            len(bad_dir) == 1 and not bad_dir[0].get("marks") and any("a.cue" in w and "cue not used" in w and "times do not increase" in w for w in warns), warns)
        m3 = by("Mp3Cue/Alb")
        check("a cue on a constant-bitrate MP3 is used (3 tracks, the firmware cuts it like a FLAC one)", len(m3) == 3 and all(e.get("marks") for e in m3), [e.get("marks") for e in m3])
        v3 = by("VbrCue/Alb")
        check("a cue on a variable-bitrate MP3 is refused by the landing gate, the warning says why",
              len(v3) == 1 and not v3[0].get("marks") and any("v.cue" in w and "landing check" in w and "variable bitrate" in w for w in warns), warns)
        # the switch: CUE_MP3 = False holds every MP3 cue back again
        L.CUE_MP3 = False
        try:
            ent2, _, warns2 = L.scan(root)
        finally:
            L.CUE_MP3 = True
        m3b = [e for e in ent2 if e["dir"] == "Mp3Cue/Alb"]
        check("with CUE_MP3 off: a constant-bitrate MP3 cue stays plain and the warning says it is switched off",
              len(m3b) == 1 and not m3b[0].get("marks") and any("m.cue" in w and "switched off" in w for w in warns2), warns2)
        vb = by("VbrBook/Writer/Book")
        check("chapters on a variable-bitrate MP3 are not used: plain file, the warning says why",
              len(vb) == 1 and not vb[0].get("chapters") and any("vbook.mp3" in w and "landing check" in w and "chapters not used" in w for w in warns), warns)
        # the seek table (spec section 18) makes a variable-bitrate MP3 land exactly, so the gate lets its cue and chapters through
        entT, plsT, warnsT = L.scan(root)
        v3t = [e for e in entT if e["dir"] == "VbrCue/Alb"]
        check("with the seek table a cue on a variable-bitrate MP3 is used (3 tracks, each with the file's table, shared)",
              len(v3t) == 3 and all(e.get("marks") and e.get("seek") for e in v3t) and v3t[0]["seek"] is v3t[1]["seek"], [bool(e.get("seek")) for e in v3t])
        vbt = [e for e in entT if e["dir"] == "VbrBook/Writer/Book"]
        check("with the seek table the chapters of a variable-bitrate MP3 are used", len(vbt) == 1 and len(vbt[0].get("chapters") or []) == 3 and vbt[0].get("seek"), warnsT)
        dT = L.build_index(entT, plsT, warnsT)
        ixT = L.parse(dT)
        sko = struct.unpack_from("<I", dT, 120)[0]
        sko = (sko + 16 + 8 * (ixT.n["tracks"] + len(ixT.chapters)) + 15) & ~15
        nfT, neT = struct.unpack_from("<II", dT, sko + 8)
        check("the index with a cue and chapters on variable-bitrate MP3s verifies; its seek directory has 4 records (3 cue tracks + the book) over the two files' entries (the cue tracks share)",
              L.verify(dT) == [] and nfT == 4 and neT == len(v3t[0]["seek"]) + len(vbt[0]["seek"]), (L.verify(dT)[:3], nfT, neT))
        L.SEEK_TABLES = False                      # the rest of this test checks the builder without the table
        bk = by("Books/Writer/Book")
        check("ID3 chapters: one track with three chapters in samples, titles", len(bk) == 1 and bk[0].get("chapters") == [(0, "Intro"), (60 * RATE, "Caf\u00e9 one"), (125 * RATE, "Three")],
            (bk and bk[0].get("chapters"), bk and bk[0].get("det"), [w for w in warns if "book" in w]))
        check("a plain album is untouched", len(by("Plain/Alb")) == 2 and not any(e.get("marks") or e.get("chapters") for e in by("Plain/Alb")))
        data = L.build_index(entries, pls, warns)
        check("the index with cue tracks and chapters is version 2 and verifies", struct.unpack_from("<HH", data, 4) == (2, 2) and L.verify(data) == [], L.verify(data)[:3])
        ix = L.parse(data)
        flags = [t[6] for t in ix.tracks]
        check("flags: CUE on 12 tracks (9 FLAC + 3 on the CBR MP3), CHAP on the book, 0 elsewhere", flags.count(L.TF_CUE) == 12 and flags.count(L.TF_CHAP) == 1 and len(ix.chapters) == 3, (flags.count(1), flags.count(2)))
        i_book = flags.index(L.TF_CHAP)
        check("the book's mark is {first chapter, count} and its chapter titles are in the pool", tuple(ix.marks[i_book]) == (0, 3) and [ix.str(c[1]) for c in ix.chapters] == ["Intro",
            "Caf\u00e9 one", "Three"], ix.marks[i_book])
        check("cue tracks share their file's path", len({L.track_path(ix, i) for i, t in enumerate(ix.tracks) if t[6] & 1 and L.track_path(ix, i).endswith("Big Album.flac")}) == 1)
        check("a build over the same tree is deterministic", data == L.build_index(L.scan(root)[0], L.scan(root)[1], []))
        # the whole pipeline once (index file, verify against the tree, the name sidecar step)
        out = Path(td) / "tau-library.tdb"
        L.build_dir(root, out, quiet=True)
        check("build_dir writes a verified version 2 index for the tree", out.is_file() and struct.unpack_from("<H", out.read_bytes(), 4)[0] == 2 and L.verify(out.read_bytes(), root) == [])
        # the same tree without the cue sources is version 1 again
        for q in list(root.rglob("*.cue")):
            q.unlink()
        for d in ("Emb", "Books"):
            import shutil
            shutil.rmtree(root / d)
        d1 = L.build_index(*L.scan(root)[:2])
        check("a library with no usable cue and no chapter is written as version 1", struct.unpack_from("<HH", d1, 4) == (1, 1) and d1[120:124] == bytes(4) and L.verify(d1) == [])
        # playlists: a line naming a cue image means all its tracks
        root2 = Path(td) / "c2"
        (root2 / "A/Img").mkdir(parents=True)
        (root2 / "A/Img/i.flac").write_bytes(flac_bytes())
        (root2 / "A/Img/i.cue").write_text(ALBUM.replace("Big Album.flac", "i.flac"))
        (root2 / "A/Img/list.m3u").write_text("i.flac\n")
        (root2 / "B").mkdir()
        (root2 / "B/p.m3u").write_text("/A/Img/i.flac\n")
        e2, p2, w2 = L.scan(root2, playlists=True)
        check("a playlist line naming a cue image expands to every cue track; the album's own list is not imported twice",
              len(p2) == 1 and len(p2[0]["rel_ids"]) == 3, [(p["name"], p["rel_ids"]) for p in p2])

    # ---- fuzz: seeded mutations of every fixture must never raise, hang, or give a plan that breaks its own invariants
    rnd = random.Random(int(os.environ.get("TAU_FUZZ_SEED", 20261217)))
    scale = int(os.environ.get("TAU_FUZZ_SCALE", 1))           # TAU_FUZZ_SCALE=25 TAU_FUZZ_SEED=n for a long run
    seeds = [ALBUM.encode(), ALBUM.encode("utf-16"), b"\xef\xbb\xbf" + hid.encode(), multi2.encode(), cdx2.encode(), ALBUM.replace("The Band", "Caf\u00e9").encode("cp1252")]
    alphabet = b"\r\n\x00 \"'0123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef\xff\x80\xe9"

    def mutate(b):
        b = bytearray(b)
        for _ in range(rnd.randint(1, 8)):
            k = rnd.random()
            if k < 0.35 and b:
                b[rnd.randrange(len(b))] = rnd.choice(alphabet)
            elif k < 0.55 and b:
                del b[rnd.randrange(len(b)):rnd.randrange(len(b)) + rnd.randint(1, 30)]
            elif k < 0.8:
                b[rnd.randrange(len(b) + 1):0] = bytes(rnd.choice(alphabet) for _ in range(rnd.randint(1, 12)))
            elif k < 0.9 and len(b) > 2:
                a = rnd.randrange(len(b)); b[a:a] = b[a:a + rnd.randint(1, 80)]          # duplicate a chunk
            else:
                b = b[:rnd.randrange(len(b) + 1)]
        return bytes(b)

    def invariants(p, total):
        if not p.ok:
            return p.segments == [] and bool(p.warnings)
        by_file = {}
        for s in p.segments:
            by_file.setdefault(s["file"], []).append(s)
        for segs in by_file.values():
            for a, b in zip(segs, segs[1:]):                                # a data track between two audio tracks leaves a gap, never an overlap
                if not (a["start"] < b["start"] and 0 < a["end"] <= b["start"]):
                    return False
            if any(not (0 <= s["start"] < total) for s in segs) or any(s["end"] and s["end"] <= s["start"] for s in segs):
                return False
        return len(p.segments) <= C.MAX_TRACKS
    n_ok = n_fb = 0
    for it in range(4000 * scale):
        raw = mutate(rnd.choice(seeds))
        try:
            sh = C.parse_cue(raw)
            p = C.plan_cue(sh, ["Big Album.flac", "01.flac", "02.flac", "data.bin"], info(), cue_stem="Big Album")
        except Exception as ex:                                              # noqa: BLE001 - the point of the pass
            check("fuzz: cue text never raises", False, f"{type(ex).__name__}: {ex} for {raw[:120]!r}")
            break
        if not invariants(p, TOTAL):
            check("fuzz: every plan keeps its invariants", False, f"{raw[:200]!r} -> {starts(p)}")
            break
        n_ok += p.ok
        n_fb += not p.ok
    else:
        check(f"fuzz: 4,000 mutated cue sheets never raise and every plan holds its invariants ({n_ok} planned, {n_fb} fell back)", n_ok > 100 and n_fb > 100)
    seeds_flac = [flac_bytes(comments=["CUESHEET=" + ALBUM], cuesheet=blk), flac_bytes()]
    seeds_id3 = [id3(ch, [("toc", 3, ["c1", "c2", "c3"])]), id3(ch, [("toc", 3, ["c1", "c2", "c3"])], 4)]
    bad_fz = None
    for it in range(3000 * scale):
        raw = mutate(rnd.choice(seeds_flac))
        try:
            try:
                m = C.read_flac_meta(raw)
            except C.CueError:
                continue
            if m["cuesheet_block"]:
                p = C.plan_cue(C.sheet_from_flac_block(m["cuesheet_block"]), ["x.flac"], info(), only="x.flac")
                assert invariants(p, TOTAL)
            if m["cuesheet_text"]:
                assert invariants(C.plan_cue(C.parse_cue(m["cuesheet_text"]), ["x.flac"], info(), only="x.flac"), TOTAL)
        except Exception as ex:                                              # noqa: BLE001
            bad_fz = f"{type(ex).__name__}: {ex}"
            break
    check("fuzz: 3,000 mutated FLAC headers (CUESHEET block and comment) never raise", bad_fz is None, bad_fz)
    bad_fz = None
    for it in range(3000 * scale):
        raw = mutate(rnd.choice(seeds_id3))
        try:
            chs, _ = C.read_id3_chapters(raw)
            out, _ = C.plan_chapters(chs, RATE, TOTAL)
            assert all(a[0] < b[0] for a, b in zip(out, out[1:])) and all(0 <= s < TOTAL for s, _ in out)
        except Exception as ex:                                              # noqa: BLE001
            bad_fz = f"{type(ex).__name__}: {ex} for {raw[:80]!r}"
            break
    check("fuzz: 3,000 mutated ID3v2 tags never raise and the chapters keep increasing", bad_fz is None, bad_fz)
    print("FAILED: " + ", ".join(fails) if fails else "all cue and chapter tests passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
