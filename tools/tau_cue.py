#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Cue sheets and chapters for the Tau library index builder (spec: docs/specs/features/library/MEDIA_LIBRARY_0.4_SPEC.md section 17,
scope: docs/specs/features/library/CUE_CHAPTERS_SCOPE.md, owner decisions D-C21).

Pure host code, standard library only, no file system access except where a path is passed in. Four sources of track boundaries:

  parse_cue(bytes)                  a cue sheet (UTF-8 with or without BOM, UTF-16, Windows-1252)
  read_flac_meta(path)              a FLAC's STREAMINFO, its CUESHEET= Vorbis comment and its CUESHEET metadata block (type 5)
  sheet_from_flac_block(block)      a Sheet from that block (exact sample offsets)
  read_id3_chapters(path)           ID3v2 CHAP / CTOC frames of an MP3, in table-of-contents order

and two planners that turn them into what the index stores, always in SAMPLES at the file's own rate:

  plan_cue(sheet, ...)              -> Plan: one segment {start, end} per audio track (end 0 = to the file end), or a fallback with the reason
  plan_chapters(chapters, ...)      -> (list of (start_samples, title), warnings)

Rules (owner, D-C21): a track's boundary is its INDEX 01; audio before track 1's INDEX 01 is folded into track 1 (it starts at 0); a pregap of any
other track (INDEX 00) stays at the end of the previous track, so no sample is skipped; PREGAP and POSTGAP commands (silence that is not in the file) add
nothing. Anything inconsistent (a time that does not increase, a start past the end of the file, a missing INDEX 01, a file that cannot be found or played)
makes the WHOLE cue fall back to the plain files with the reason in `Plan.warnings`: never a half-broken album. Parsing never raises on bad input; it
records problems in `Sheet.errors` / `Sheet.warnings`.

  tau_cue.py show FILE [--rate N] [--total N]     # print what a cue / FLAC / MP3 yields
"""
import argparse
import io
import re
import struct
import sys
import unicodedata
from pathlib import Path

FRAME_RATE = 75
MAX_CUE_BYTES = 1 << 20
MAX_LINE = 4096
MAX_TRACKS = 1023                       # the index's track number field (10 bits)
MAX_CHAPTERS = 16384
MAX_TAG_FRAME = 1 << 16                 # a CHAP / CTOC frame bigger than this is not a chapter
AUDIO_EXT = (".flac", ".mp3")
FILE_TYPES = {"WAVE", "MP3", "AIFF", "BINARY", "MOTOROLA", "FLAC", "APE", "WAV", "OGG", "AAC", "WMA", "TTA", "WV"}


class CueError(Exception):
    """a sheet or tag that cannot be used (the planners turn it into a fallback, never into a half-built album)"""


# ------------------------------------------------------------------ text
def decode_id3_text(enc, b):
    """an ID3v2 text frame body (after the encoding byte); encoding 0 that is really UTF-8 is read as UTF-8, else Windows-1252"""
    try:
        if enc == 0:
            if all(x < 0x80 for x in b): return b.decode("latin-1")
            try: return b.decode("utf-8")                        # many taggers write UTF-8 under encoding 0: a strict decode that succeeds is the right reading
            except UnicodeDecodeError: pass
            try: return b.decode("cp1252")                       # else Windows-1252, the usual Latin-1 superset
            except UnicodeDecodeError: return b.decode("latin-1")
        if enc == 1:
            return b.decode("utf-16")
        if enc == 2:
            return b.decode("utf-16-be")
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("latin-1", "replace")


def decode_cue_bytes(data):
    """-> (text, encoding name). BOMs first (UTF-8, UTF-16), then UTF-16 without a BOM (NUL bytes at every other position), then strict UTF-8, else Windows-1252
    (a byte it leaves undefined is taken as Latin-1)."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "replace"), "utf-8-sig"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace"), "utf-16"
    if len(data) >= 8 and data[1::2].count(0) > len(data) // 4 > data[0::2].count(0):
        return data.decode("utf-16-le", "replace"), "utf-16-le"
    if len(data) >= 8 and data[0::2].count(0) > len(data) // 4 > data[1::2].count(0):
        return data.decode("utf-16-be", "replace"), "utf-16-be"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        out = []
        for b in data:
            try: out.append(bytes([b]).decode("cp1252"))
            except UnicodeDecodeError: out.append(chr(b))
        return "".join(out), "cp1252"


def _unquote(s):
    s = s.strip()
    if s.startswith('"'):
        e = s.rfind('"')
        return s[1:e] if e > 0 else s[1:]
    return s


def _file_arg(rest):
    """FILE "name with spaces.wav" WAVE  |  FILE name.wav WAVE  |  FILE name.wav -> (name, type)"""
    rest = rest.strip()
    if rest.startswith('"'):
        e = rest.rfind('"')
        if e > 0:
            return rest[1:e], rest[e + 1:].strip().upper()
        return rest[1:], ""
    parts = rest.rsplit(None, 1)
    if len(parts) == 2 and parts[1].upper() in FILE_TYPES:
        return parts[0], parts[1].upper()
    return rest, ""


_MSF = re.compile(r"^(\d{1,4}):(\d{1,2}):(\d{1,2})$")


def parse_msf(s):
    """MM:SS:FF -> frames of 1/75 s, or None when it is not a valid time (seconds above 59 or frames above 74 are invalid)"""
    m = _MSF.match(s.strip())
    if not m:
        return None
    mm, ss, ff = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if ss > 59 or ff >= FRAME_RATE:
        return None
    return (mm * 60 + ss) * FRAME_RATE + ff


def frames_to_samples(frames, rate):
    """a cue time at the file's rate, rounded to the nearest sample (588 per frame at 44.1 kHz, 640 at 48 kHz, 426.67 at 32 kHz); strictly increasing frames stay strictly increasing"""
    return (frames * rate + FRAME_RATE // 2) // FRAME_RATE


# ------------------------------------------------------------------ cue sheet
class Track:
    def __init__(self, number, kind, file_idx, line):
        self.number, self.kind, self.file_idx, self.line = number, kind, file_idx, line
        self.title = self.performer = self.songwriter = self.isrc = ""
        self.idx = {}                    # index number -> frames (cue text)
        self.idx_samples = {}            # index number -> samples (FLAC CUESHEET block)
        self.rem = {}

    @property
    def audio(self):
        return self.kind == "AUDIO"


class Sheet:
    def __init__(self):
        self.files = []                  # [(name, type)]
        self.tracks = []
        self.title = self.performer = self.songwriter = self.catalog = ""
        self.rem = {}
        self.warnings, self.errors, self.notes = [], [], []
        self.encoding = ""
        self.units = "frames"            # "frames" (cue text) or "samples" (FLAC CUESHEET block)
        self.lead_out = 0                # samples, FLAC block only


def parse_cue(data):
    """cue bytes -> Sheet. Never raises; problems land in .errors (the sheet cannot be used) or .warnings (it can)."""
    sh = Sheet()
    if isinstance(data, str):
        text, sh.encoding = data, "str"
    else:
        if len(data) > MAX_CUE_BYTES:
            sh.errors.append(f"cue sheet over {MAX_CUE_BYTES} bytes")
            return sh
        text, sh.encoding = decode_cue_bytes(bytes(data))
    cur, file_idx, unknown = None, None, set()
    for n, raw in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        line = raw.replace("\x00", "").strip("﻿ \t")[:MAX_LINE]
        if not line:
            continue
        parts = line.split(None, 1)
        cmd, rest = parts[0].upper(), (parts[1] if len(parts) > 1 else "")
        if cmd == "REM":
            kv = rest.split(None, 1)
            if kv:
                (cur.rem if cur is not None else sh.rem)[kv[0].upper()] = _unquote(kv[1]) if len(kv) > 1 else ""
        elif cmd == "FILE":
            name, typ = _file_arg(rest)
            if not name:
                sh.errors.append(f"line {n}: FILE without a name")
            sh.files.append((name, typ))
            file_idx = len(sh.files) - 1
        elif cmd == "TRACK":
            m = re.match(r"(\d+)\s+(\S+)", rest.strip())
            if not m or not 1 <= int(m.group(1)) <= 99999:
                sh.errors.append(f"line {n}: bad TRACK line")
                cur = Track(0, "BAD", file_idx, n)
            else:
                cur = Track(int(m.group(1)), m.group(2).upper(), file_idx, n)
            sh.tracks.append(cur)
            if len(sh.tracks) > MAX_TRACKS:
                sh.errors.append(f"more than {MAX_TRACKS} tracks")
                return sh
        elif cmd == "INDEX":
            m = re.match(r"(\d+)\s+(\S+)", rest.strip())
            if cur is None:
                sh.errors.append(f"line {n}: INDEX before any TRACK")
            elif not m:
                sh.errors.append(f"line {n}: bad INDEX line")
            else:
                fr = parse_msf(m.group(2))
                if fr is None:
                    sh.errors.append(f"line {n}: track {cur.number}: bad time {m.group(2)!r}")
                elif int(m.group(1)) in cur.idx:
                    sh.warnings.append(f"line {n}: track {cur.number}: INDEX {m.group(1)} repeated, first kept")
                else:
                    cur.idx[int(m.group(1))] = fr
        elif cmd in ("TITLE", "PERFORMER", "SONGWRITER"):
            v = _unquote(rest)
            tgt = cur if cur is not None else sh
            setattr(tgt, cmd.lower(), v)
        elif cmd == "ISRC":
            if cur is not None: cur.isrc = _unquote(rest)
        elif cmd == "CATALOG":
            sh.catalog = _unquote(rest)
        elif cmd in ("PREGAP", "POSTGAP"):
            sh.notes.append(f"line {n}: {cmd} ignored (silence that is not in the file)")
        elif cmd in ("FLAGS", "CDTEXTFILE"):
            pass
        elif cmd not in unknown:
            unknown.add(cmd)
            sh.warnings.append(f"line {n}: unknown command {cmd[:16]!r} ignored")
    if not sh.tracks:
        sh.errors.append("no TRACK in the cue sheet")
    return sh


# ------------------------------------------------------------------ file names
def _fold(s):
    return unicodedata.normalize("NFC", s).casefold()


def resolve_file(name, names, cue_stem=None, single_file=False):
    """The directory entry a FILE line means. `names`: every file name in the cue's folder. -> (status, entry):
    'ok' (a .flac or .mp3), 'unsupported' (the file exists but is WAV, APE, WavPack ...), 'missing'. Lenient like every ripper's output needs: the folder part is
    dropped (Windows backslashes too), case is ignored, and a .wav / .ape / .wv name that has a .flac (else .mp3) of the same stem beside it means that file."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    fb = _fold(base)
    stem = fb.rpartition(".")[0] if "." in fb else fb
    folded = {}
    for n in sorted(names):
        folded.setdefault(_fold(n), n)
    if fb in folded and folded[fb].lower().endswith(AUDIO_EXT):
        return "ok", folded[fb]
    for ext in AUDIO_EXT:
        if stem + ext in folded:
            return "ok", folded[stem + ext]
    if fb in folded:
        return "unsupported", folded[fb]
    if single_file and cue_stem:
        cs = _fold(cue_stem)
        for ext in AUDIO_EXT:
            if cs + ext in folded:
                return "ok", folded[cs + ext]
    return "missing", base


# ------------------------------------------------------------------ plan
class FileInfo:
    """what the planner needs to know about an audio file: its sample rate, its length in samples (0 = unknown) and how far past that a start may still be (an
    MP3's length is an estimate)"""
    def __init__(self, rate, total=0, tol=0):
        self.rate, self.total, self.tol = rate, total, tol


class Plan:
    def __init__(self):
        self.ok = False
        self.segments = []               # dicts: file, number, title, performer, songwriter, isrc, rem, start, end
        self.files = []                  # audio file names the plan covers, in order
        self.metadata_only = False       # every file holds exactly one track: tags, no marks
        self.warnings, self.unsupported = [], []
        self.sheet = None

    def fail(self, msg):
        self.ok = False
        self.segments, self.files = [], []
        self.warnings.append(msg)
        return self


def plan_cue(sheet, names, info_for, cue_stem=None, only=None):
    """Sheet -> Plan. `names`: the folder's file names; `info_for(name)` -> FileInfo or None (not an audio file the builder knows). `only`: the name of the one file an
    EMBEDDED sheet describes (its FILE lines are not resolved; more than one FILE is an error)."""
    p = Plan()
    p.sheet = sheet
    p.warnings.extend(sheet.warnings)
    if sheet.errors:
        return p.fail("; ".join(sheet.errors[:3]) + (f" (+{len(sheet.errors) - 3} more)" if len(sheet.errors) > 3 else ""))
    tracks = sheet.tracks
    if only is not None and len(sheet.files) > 1:
        return p.fail(f"the embedded sheet names {len(sheet.files)} files; it is not used")
    groups = []                          # [(file index, [Track])] in order of appearance
    for t in tracks:
        if t.file_idx is None and only is None:
            return p.fail("a track before any FILE")
        key = t.file_idx if only is None else 0
        if groups and groups[-1][0] == key:
            groups[-1][1].append(t)
        else:
            groups.append((key, [t]))
    seen = set()
    for key, _ in groups:
        if key in seen:
            return p.fail("the same FILE appears in two separate places")
        seen.add(key)
    n_audio_files = sum(1 for _, g in groups if any(t.audio for t in g))
    numbers = [t.number for t in tracks if t.audio]
    renumber = numbers != sorted(set(numbers))
    if renumber:
        p.warnings.append("track numbers do not increase: numbered in order")
    order = 0
    for key, g in groups:
        if not any(t.audio for t in g):
            continue                                                  # a data-only file (CD-Extra): not played, not an error
        if only is not None:
            status, fname = "ok", only
        else:
            status, fname = resolve_file(sheet.files[key][0], names, cue_stem, single_file=len(sheet.files) == 1)
        if status == "unsupported":
            p.unsupported.append(fname)
            return p.fail(f"{fname}: not a .flac or .mp3, a cue on it cannot be played (the file is left as it is)")
        if status == "missing":
            return p.fail(f"{fname}: the FILE of the cue sheet is not in the folder")
        if fname in p.files:
            return p.fail(f"{fname}: named by two FILE lines")
        info = info_for(fname)
        if info is None or not info.rate:
            return p.fail(f"{fname}: sample rate unknown")
        starts = []
        for i, t in enumerate(g):
            if t.kind == "BAD":
                return p.fail("a TRACK line is unusable")
            if sheet.units == "samples":
                pos = t.idx_samples.get(1, t.idx_samples.get(0))
            else:
                fr = t.idx.get(1)
                pos = None if fr is None else frames_to_samples(fr, info.rate)
            if pos is None:
                if t.audio:
                    return p.fail(f"track {t.number}: no INDEX 01")
                pos = starts[-1] + 1 if starts else 0                  # a data track without an index: only a boundary
            if sheet.units == "frames" and t.audio and 0 in t.idx and t.idx[0] > t.idx[1]:
                p.warnings.append(f"track {t.number}: INDEX 00 after INDEX 01, ignored")
            starts.append(pos)
        starts[0] = 0                                                  # the hidden-track rule: audio before track 1's INDEX 01 belongs to track 1
        for i in range(1, len(starts)):
            if starts[i] <= starts[i - 1]:
                return p.fail(f"{fname}: track {g[i].number} starts at or before track {g[i - 1].number} (times do not increase)")
        if info.total and starts[-1] >= info.total + info.tol:
            return p.fail(f"{fname}: track {g[-1].number} starts at {starts[-1]} samples, past the end of the file ({info.total})")
        if sheet.units == "samples" and sheet.lead_out and info.total and sheet.lead_out > info.total + info.tol:
            return p.fail(f"{fname}: the CUESHEET lead-out is past the end of the file")
        p.files.append(fname)
        for i, t in enumerate(g):
            if not t.audio:
                continue
            order += 1
            p.segments.append(dict(file=fname, number=order if renumber else t.number, title=t.title, performer=t.performer, songwriter=t.songwriter,
                                   isrc=t.isrc, rem=dict(t.rem), start=starts[i], end=starts[i + 1] if i + 1 < len(g) else 0))
    if not p.segments:
        return p.fail("no audio track")
    p.metadata_only = all(s["start"] == 0 and s["end"] == 0 for s in p.segments) and len(p.segments) == n_audio_files
    p.ok = True
    return p


def _source(x):
    """a path, or the bytes of a file (the tests and the fuzz pass feed bytes)"""
    return io.BytesIO(x) if isinstance(x, (bytes, bytearray)) else open(x, "rb")


# ------------------------------------------------------------------ FLAC
def read_flac_meta(path):
    """-> dict(rate, total, comments [(KEY, value)], cuesheet_text or None, cuesheet_block bytes or None). Raises CueError when it is not a FLAC."""
    out = dict(rate=0, total=0, comments=[], cuesheet_text=None, cuesheet_block=None)
    with _source(path) as f:
        if f.read(4) != b"fLaC":
            raise CueError("not a FLAC file")
        while True:
            h = f.read(4)
            if len(h) < 4:
                break
            last, typ, ln = h[0] >> 7, h[0] & 0x7F, int.from_bytes(h[1:4], "big")
            if typ == 0 and ln >= 18:
                b = f.read(ln)
                if len(b) < 18:
                    break                                                    # truncated file
                out["rate"] = (b[10] << 12) | (b[11] << 4) | (b[12] >> 4)
                out["total"] = ((b[13] & 15) << 32) | struct.unpack(">I", b[14:18])[0]
            elif typ == 4 and ln <= MAX_CUE_BYTES * 2:
                b = f.read(ln)
                try:
                    p = 4 + struct.unpack("<I", b[:4])[0]
                    n = struct.unpack("<I", b[p:p + 4])[0]
                    p += 4
                    for _ in range(min(n, 4096)):
                        cl = struct.unpack("<I", b[p:p + 4])[0]
                        kv = b[p + 4:p + 4 + cl].decode("utf-8", "replace")
                        p += 4 + cl
                        if "=" in kv:
                            k, v = kv.split("=", 1)
                            out["comments"].append((k.upper(), v))
                            if k.upper() == "CUESHEET" and out["cuesheet_text"] is None:
                                out["cuesheet_text"] = v
                except struct.error:
                    pass
            elif typ == 5 and ln <= MAX_CUE_BYTES:
                out["cuesheet_block"] = f.read(ln)
            else:
                f.seek(ln, 1)
            if last:
                break
    return out


def sheet_from_flac_block(block):
    """the FLAC CUESHEET metadata block (type 5) -> Sheet in samples. A track's boundary is its track offset plus the offset of its index point 1 (else its own
    offset); non-audio tracks stay as boundaries; the lead-out track (170 on a CD, 255 otherwise) gives the end."""
    sh = Sheet()
    sh.units, sh.encoding = "samples", "flac-block"
    sh.files.append(("", "FLAC"))
    try:
        if len(block) < 396:
            raise struct.error("short")
        sh.catalog = block[:128].split(b"\x00")[0].decode("latin-1")
        n = block[395]
        pos = 396
        for _ in range(n):
            off, num = struct.unpack_from(">QB", block, pos)
            isrc = block[pos + 9:pos + 21].split(b"\x00")[0].decode("latin-1")
            flags, ni = block[pos + 21], block[pos + 35]
            pos += 36
            t = Track(num, "OTHER" if flags & 0x80 else "AUDIO", 0, 0)
            t.isrc = isrc
            for _ in range(ni):
                ioff, inum = struct.unpack_from(">QB", block, pos)
                pos += 12
                t.idx_samples.setdefault(inum, off + ioff)
            if not t.idx_samples:
                t.idx_samples[1] = off                                      # a track without index points starts at its offset
            if num in (170, 255):
                sh.lead_out = off
            else:
                sh.tracks.append(t)
    except (struct.error, IndexError):
        sh.errors.append("the CUESHEET block is truncated")
    if not sh.tracks and not sh.errors:
        sh.errors.append("no track in the CUESHEET block")
    if len(sh.tracks) > MAX_TRACKS:
        sh.errors.append(f"more than {MAX_TRACKS} tracks")
    return sh


# ------------------------------------------------------------------ ID3v2 chapters
def _synchsafe(b):
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def _frames(read, pos, end, ver):
    """yields (id, flags, body_pos, size) of the ID3v2 frames in [pos, end); `read(pos, n)` returns bytes. Stops at padding or a size that does not fit."""
    while pos + 10 <= end:
        fh = read(pos, 10)
        if len(fh) < 10 or fh[0] == 0:
            return
        try:
            fid = fh[:4].decode("ascii")
        except UnicodeDecodeError:
            return
        size = _synchsafe(fh[4:8]) if ver == 4 else struct.unpack(">I", fh[4:8])[0]
        if size <= 0 or pos + 10 + size > end:
            return
        yield fid, struct.unpack(">H", fh[8:10])[0], pos + 10, size
        pos += 10 + size


def _frame_body(read, flags, bpos, size, ver):
    """the frame's data with the v2.4 per-frame flags applied (None when it is compressed or encrypted)"""
    if ver == 4:
        if flags & 0x000C:                                            # compression, encryption
            return None
        b = read(bpos, size)
        if flags & 0x0001:                                            # a data length indicator in front
            b = b[4:]
        return b.replace(b"\xff\x00", b"\xff") if flags & 0x0002 else b
    if flags & 0x00C0:
        return None
    return read(bpos, size)


def _cstr(b, pos):
    e = b.find(b"\x00", pos)
    if e < 0:
        raise CueError("unterminated string")
    return b[pos:e].decode("latin-1"), e + 1


def _subframe_text(b, pos, ver):
    """TIT2 (else TIT3) of the sub-frames in b[pos:]"""
    texts = {}
    read = lambda p, n: b[p:p + n]
    for fid, fl, bp, sz in _frames(read, pos, len(b), ver):
        if fid in ("TIT2", "TIT3") and sz >= 1:
            body = _frame_body(read, fl, bp, sz, ver)
            if body:
                texts.setdefault(fid, decode_id3_text(body[0], body[1:]).split("\x00")[0].strip())
    return texts.get("TIT2") or texts.get("TIT3") or ""


def read_id3_chapters(path):
    """-> (chapters [dict(id, start_ms, end_ms, title)] in table-of-contents order, warnings). Reads only the CHAP / CTOC frames. An MP3 with no chapters gives []."""
    warns = []
    with _source(path) as f:
        h = f.read(10)
        if len(h) < 10 or h[:3] != b"ID3" or h[3] not in (3, 4):
            return [], warns
        ver, flags, size = h[3], h[5], _synchsafe(h[6:10])
        end = 10 + size
        pos = 10
        if flags & 0x40:                                              # extended header
            eh = f.read(4)
            pos = 10 + (_synchsafe(eh) if ver == 4 else struct.unpack(">I", eh)[0] + 4) if len(eh) == 4 else end
        unsync_all = bool(flags & 0x80) and ver == 3

        def read(p, n):
            f.seek(p)
            return f.read(n)
        chaps, tocs = {}, []
        for fid, fl, bp, sz in _frames(read, pos, end, ver):
            if fid not in ("CHAP", "CTOC") or sz > MAX_TAG_FRAME:
                continue
            body = _frame_body(read, fl, bp, sz, ver)
            if body is None:
                continue
            if unsync_all:
                body = body.replace(b"\xff\x00", b"\xff")
            try:
                eid, p = _cstr(body, 0)
                if fid == "CHAP":
                    s, e = struct.unpack_from(">II", body, p)
                    chaps.setdefault(eid, dict(id=eid, start_ms=s, end_ms=e, title=_subframe_text(body, p + 16, ver)))
                else:
                    cflags, cnt = body[p], body[p + 1]
                    p += 2
                    kids = []
                    for _ in range(cnt):
                        k, p = _cstr(body, p)
                        kids.append(k)
                    tocs.append(dict(id=eid, top=bool(cflags & 2), ordered=bool(cflags & 1), kids=kids))
            except (CueError, struct.error, IndexError):
                warns.append(f"a {fid} frame is malformed and was skipped")
    order = []
    if tocs:
        tocs.sort(key=lambda t: not t["top"])                         # top-level first (stable)
        byid = {t["id"]: t for t in tocs}
        seen = set()

        def walk(toc, depth):
            for k in toc["kids"]:
                if k in chaps and k not in seen:
                    seen.add(k); order.append(chaps[k])
                elif k in byid and depth < 8 and k not in seen:
                    seen.add(k); walk(byid[k], depth + 1)
        seen.add(tocs[0]["id"])
        walk(tocs[0], 0)
        if len(order) < len(chaps):
            warns.append(f"{len(chaps) - len(order)} CHAP frame(s) are not in the table of contents and are ignored")
    if not order and chaps:
        order = sorted(chaps.values(), key=lambda c: c["start_ms"])
    return order, warns


def plan_chapters(chapters, rate, total=0, tol=0):
    """chapter dicts (start_ms, title) -> ([(start_samples, title)], warnings). Fewer than two chapters, a start that does not increase, a start past the end of the
    file, or a rate that is not known: no chapters at all (the file stays a plain track)."""
    warns = []
    if len(chapters) < 2 or not rate:
        return [], warns
    if len(chapters) > MAX_CHAPTERS:
        return [], [f"{len(chapters)} chapters, over the limit of {MAX_CHAPTERS}: none used"]
    out = []
    for c in chapters:
        s = (c["start_ms"] * rate + 500) // 1000
        if out and s <= out[-1][0]:
            return [], [f"chapter {len(out) + 1} does not start after chapter {len(out)}: chapters not used"]
        if total and s >= total + tol:
            return [], [f"chapter {len(out) + 1} starts past the end of the file: chapters not used"]
        out.append((s, c["title"]))
    return out, warns


# ------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["show"])
    ap.add_argument("file")
    ap.add_argument("--rate", type=int, default=44100)
    ap.add_argument("--total", type=int, default=0, help="file length in samples, when known")
    a = ap.parse_args(argv)
    p = Path(a.file)
    suffix = p.suffix.lower()
    if suffix == ".cue":
        sh = parse_cue(p.read_bytes())
        names = [q.name for q in p.parent.iterdir()]
        pl = plan_cue(sh, names, lambda n: FileInfo(a.rate, a.total), cue_stem=p.stem)
        print(f"{p.name}: {sh.encoding}, {len(sh.tracks)} tracks, {len(sh.files)} file(s)  plan {'OK' if pl.ok else 'FALLBACK'}")
        for s in pl.segments:
            print(f"  {s['number']:>3} {s['start']:>12} {s['end']:>12}  {s['performer']} - {s['title']}  [{s['file']}]")
        for w in pl.warnings:
            print("  warning:", w)
    elif suffix == ".flac":
        m = read_flac_meta(p)
        print(f"{p.name}: rate {m['rate']} total {m['total']}  CUESHEET= {'yes' if m['cuesheet_text'] else 'no'}  CUESHEET block {'yes' if m['cuesheet_block'] else 'no'}")
        if m["cuesheet_text"]:
            sh = parse_cue(m["cuesheet_text"])
        elif m["cuesheet_block"]:
            sh = sheet_from_flac_block(m["cuesheet_block"])
        else:
            return 0
        pl = plan_cue(sh, [p.name], lambda n: FileInfo(m["rate"], m["total"]), only=p.name)
        for s in pl.segments:
            print(f"  {s['number']:>3} {s['start']:>12} {s['end']:>12}  {s['title']}")
        for w in pl.warnings:
            print("  warning:", w)
    else:
        ch, warns = read_id3_chapters(p)
        pl_ch, w2 = plan_chapters(ch, a.rate, a.total)
        for s, t in pl_ch:
            print(f"  {s:>12}  {t}")
        for w in warns + w2:
            print("  warning:", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
