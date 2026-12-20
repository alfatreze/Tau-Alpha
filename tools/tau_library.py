#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Tau media library index builder, validator and reference reader (spec: docs/specs/features/library/MEDIA_LIBRARY_0.4_SPEC.md).

  tau_library.py build  COMMON_DIR | --core ID [--card /Volumes/Pock] [--out FILE] [--cache FILE] [--playlists]
  tau_library.py verify INDEX [--root COMMON_DIR]      # parse, every invariant, optionally every path exists
  tau_library.py report INDEX
  tau_library.py synth  --tracks N --albums N --artists N --out FILE [--real-tracks COMMON_DIR] [--seed S]

The index describes what is ON THE CARD: build it from the destination Assets/tau/common folder (after
sync_media.py has made the names ASCII). Music files are only read, never modified. The output is written to a temp
file, re-parsed and verified, then renamed; the same input gives a byte-identical file (no timestamps).
Standard library only. The reader (`parse`) mirrors the firmware loader and returns the spec's E-codes.
"""
import argparse
import json
import os
import random
import re
import struct
import sys
import unicodedata
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mp3_landing
import tau_cue
import tau_details
import tau_seek

ROOT_PREFIX = "/Assets/tau/common/"
MAGIC = 0x42494C54          # 'TLIB'
VERSION = 1                 # what the builder writes when the index has no cue track and no chapter (byte for byte the original format)
VERSION_MAX = 2             # the newest format this reader and the firmware loader accept (spec section 17: marks and chapters)
MARKS_MAGIC = 0x4B524D54    # 'TMRK'
TF_CUE, TF_CHAP = 1, 2      # lib_track_t.flags: the track is a segment of its file / the track has chapters
MAX_CHAPTERS = tau_cue.MAX_CHAPTERS
CUE_MP3 = True              # cue tracks on MP3 files: only on a constant-bitrate file (mp3_landing.landing_ok, D-C21.3; the firmware cuts them like FLAC ones, fw2/transport/mp3play.c cue_mp3_pre); False holds every MP3 cue back
SEEK_TABLES = True          # write the MP3 seek table (spec section 18) for variable-bitrate MP3 files; False builds the index as before
CHAPTERS_MP3 = True         # ID3 chapters on MP3 files: only on a constant-bitrate file (mp3_landing.landing_ok, D-C21.3); False holds every MP3 chapter back
HDR = 128
CAPS = dict(chapters=MAX_CHAPTERS, tracks=16384, albums=2048, artists=1024, playlists=64, file=4 << 20, strings=3 << 20)
MAX_PATH = 200
AUDIO = {".mp3": 1, ".flac": 2}
SEC = ("artists", "albums", "tracks", "strings", "album_by_title", "track_by_title", "letters", "playlists")
REC = {"artists": 8, "albums": 20, "tracks": 16, "playlists": 8}


class LibError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"E{code}: {msg}")
        self.code = code


# ------------------------------------------------------------------ text
def ascii_text(s, limit=63):
    d = unicodedata.normalize("NFKD", s)
    d = "".join(c for c in d if not unicodedata.combining(c))
    d = "".join(c for c in d if 0x20 <= ord(c) < 0x7F)
    return " ".join(d.split())[:limit].strip()


_TYPO = {0x2018: "'", 0x2019: "'", 0x201A: "'", 0x201B: "'", 0x201C: '"', 0x201D: '"', 0x201E: '"', 0x2013: "-", 0x2014: "-", 0x2212: "-", 0x2026: "...", 0x00A0: " ", 0x2022: "*", 0x2122: "TM", 0x20AC: "EUR"}


def latin1_text(s, limit=63):
    """Display text for the index (docs/specs/features/graphics/FONT_SPEC.md 3.6): Latin-1, one byte per character. Code points up to U+00FF stay (the firmware draws the accented letters as their plain letter until the font memory
    carries them), the common typographic ones are folded (curly quotes, dashes, the ellipsis), a letter that decomposes to a Latin-1 letter loses only its mark, anything else (a run of Cyrillic, Greek, CJK, a Turkish dotless i ...) is transliterated like a card name (sync_media._translit; emoji dropped), and only if that is not possible '?'. A text with no real
    character left (only '?' and spaces) is empty, so the caller falls back to the file name. Never splits a character; the limit counts characters."""
    out, run = [], []

    def flush():
        if run:
            t = "".join(run); run.clear()
            try:
                import sync_media                                   # the same transliteration the card names use (anyascii, pykakasi when installed); emoji and symbols give nothing
                out.append(sync_media._translit(t))
            except Exception:
                out.append("?" * len(t))
    for c in unicodedata.normalize("NFC", s):
        o = ord(c)
        if o in _TYPO: flush(); out.append(_TYPO[o])
        elif 0x20 <= o <= 0x7E or 0xA1 <= o <= 0xFF and o != 0xAD: flush(); out.append(c)
        elif unicodedata.combining(c) or o == 0xAD or o < 0x20 or 0x7F <= o <= 0xA0: flush(); out.append(" " if o in (0x09, 0x0A, 0x0D, 0xA0) else "")
        else:
            base = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
            if base and all(0x20 <= ord(x) <= 0x7E or 0xA1 <= ord(x) <= 0xFF for x in base): flush(); out.append(base)
            else: run.append(c)                                     # a run of characters the font has no letter for: transliterated together, not '?' each
    flush()
    r = " ".join("".join(out).split())[:limit].strip()
    return r if r.replace("?", "").strip() else ""


def path_bytes(s):
    """a path (or one name) as the Pocket reads it (BUG-001, docs/project/issues/001-unicode-playlist-paths.md): code page 437, one byte per character, from the PRECOMPOSED (NFC) form (a file written decomposed is stored precomposed on the card: B-1000).
    Raises UnicodeEncodeError for a character outside code page 437: such a name cannot be opened by any path (Cyrillic, CJK, emoji, Latin letters like A-acute capital or O-slash), sync_media folds it."""
    return unicodedata.normalize("NFC", s).encode("cp437")


def reachable(s):
    """True when the Pocket can open a file with this path: every character is in code page 437"""
    try: path_bytes(s); return True
    except UnicodeEncodeError: return False


def ascii_name(s):
    """Same conversion as sync_media.ascii_part (names already converted on the card pass through unchanged)."""
    d = unicodedata.normalize("NFKD", s)
    d = "".join(c for c in d if not unicodedata.combining(c))
    out = "".join(c for c in d if 0x20 <= ord(c) < 0x7F)
    for bad in '<>:"|?*\\':
        out = out.replace(bad, "_")
    return out.strip()


def sort_key(s):
    """(class, natural tokens): class 0 = non-letter first, 1..26 = A..Z; leading 'the '/'a ' ignored."""
    t = s.lower().strip()
    for art in ("the ", "a "):
        if t.startswith(art) and len(t) > len(art):
            t = t[len(art):]
            break
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))     # a letter with a mark sorts as its plain letter
    cls = ord(t[0]) - 96 if t and "a" <= t[0] <= "z" else 0
    toks = tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", t) if x)
    return (cls, toks)


def nat(s):
    # NFC first: a card listing (macOS on ExFAT) returns accented names decomposed, the index stores and the checker reads them precomposed (code page 437), so both sides sort the same text
    s = unicodedata.normalize("NFC", s)
    return tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", s.lower()) if x)


# ------------------------------------------------------------------ tags
_dec = tau_cue.decode_id3_text


def _synchsafe(b):
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def read_id3v2(f):
    """-> (tags dict, total tag bytes incl. 10-byte header). Frames other than T* are skipped by seeking."""
    f.seek(0)
    h = f.read(10)
    if len(h) < 10 or h[:3] != b"ID3" or h[3] not in (3, 4):
        return {}, 0
    ver, flags, size = h[3], h[5], _synchsafe(h[6:10])
    end = 10 + size
    pos = 10
    if flags & 0x40:                                   # extended header
        eh = f.read(4)
        esz = _synchsafe(eh) if ver == 4 else struct.unpack(">I", eh)[0] + 4
        pos = 10 + (esz if ver == 4 else esz)
        f.seek(pos)
    tags = {}
    want = {"TIT2", "TPE1", "TPE2", "TALB", "TRCK", "TPOS", "TYER", "TDRC"}
    while pos + 10 <= end:
        f.seek(pos)
        fh = f.read(10)
        if len(fh) < 10 or fh[0] == 0:
            break
        fid = fh[:4].decode("latin-1")
        fsz = _synchsafe(fh[4:8]) if ver == 4 else struct.unpack(">I", fh[4:8])[0]
        if fsz <= 0 or pos + 10 + fsz > end:
            break
        if fid in want and fsz < 4096:
            body = f.read(fsz)
            if body:
                txt = _dec(body[0], body[1:]).split("\x00")[0]
                tags.setdefault(fid, txt.strip())
        pos += 10 + fsz
    return tags, end


def read_id3v1(f, size):
    if size < 128:
        return {}
    f.seek(size - 128)
    b = f.read(128)
    if b[:3] != b"TAG":
        return {}
    g = lambda a, z: b[a:z].split(b"\x00")[0].decode("latin-1").strip()
    t = {"TIT2": g(3, 33), "TPE1": g(33, 63), "TALB": g(63, 93), "TYER": g(93, 97)}
    if b[125] == 0 and b[126]:
        t["TRCK"] = str(b[126])
    return {k: v for k, v in t.items() if v}


_BR = {1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
       2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
_SR = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def mp3_seconds(f, start, size):
    """Xing/Info frame count, else CBR estimate from the first frame; 0 when unknown."""
    f.seek(start)
    buf = f.read(8192)
    for i in range(len(buf) - 4):
        if buf[i] == 0xFF and (buf[i + 1] & 0xE0) == 0xE0:
            b1, b2, b3 = buf[i + 1], buf[i + 2], buf[i + 3]
            ver, layer = (b1 >> 3) & 3, (b1 >> 1) & 3
            if ver == 1 or layer != 1 or (b2 >> 4) == 15 or (b2 >> 4) == 0 or ((b2 >> 2) & 3) == 3:
                continue
            fam = 1 if ver == 3 else 2
            br = _BR[fam][b2 >> 4] * 1000
            sr = _SR[ver][(b2 >> 2) & 3]
            spf = 1152 if ver == 3 else 576
            mono = (b3 >> 6) == 3
            side = (17 if mono else 32) if ver == 3 else (9 if mono else 17)
            x = i + 4 + side
            if buf[x:x + 4] in (b"Xing", b"Info") and x + 12 <= len(buf):
                if buf[x + 7] & 1:
                    frames = struct.unpack(">I", buf[x + 8:x + 12])[0]
                    return int(frames * spf / sr)
            if br:
                return int((size - start) * 8 / br)
            return 0
    return 0


def read_flac(f, size):
    f.seek(0)
    if f.read(4) != b"fLaC":
        return {}, 0
    tags, secs = {}, 0
    while True:
        h = f.read(4)
        if len(h) < 4:
            break
        last, typ, ln = h[0] >> 7, h[0] & 0x7F, int.from_bytes(h[1:4], "big")
        if typ == 0 and ln >= 18:
            b = f.read(ln)
            sr = (b[10] << 12) | (b[11] << 4) | (b[12] >> 4)
            total = ((b[13] & 15) << 32) | struct.unpack(">I", b[14:18])[0]
            secs = int(total / sr) if sr else 0
        elif typ == 4 and ln < 1 << 20:
            b = f.read(ln)
            p = 4 + struct.unpack("<I", b[:4])[0]
            n = struct.unpack("<I", b[p:p + 4])[0]
            p += 4
            for _ in range(n):
                cl = struct.unpack("<I", b[p:p + 4])[0]
                kv = b[p + 4:p + 4 + cl].decode("utf-8", "replace")
                p += 4 + cl
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    m = {"TITLE": "TIT2", "ARTIST": "TPE1", "ALBUMARTIST": "TPE2", "ALBUM": "TALB",
                         "TRACKNUMBER": "TRCK", "DISCNUMBER": "TPOS", "DATE": "TYER"}.get(k.upper())
                    if m:
                        tags.setdefault(m, v.strip())
        else:
            f.seek(ln, 1)
        if last:
            break
    return tags, secs


def read_tags(path):
    size = path.stat().st_size
    with open(path, "rb") as f:
        if path.suffix.lower() == ".flac":
            tags, secs = read_flac(f, size)
            return tags, secs, 2
        tags, tag_end = read_id3v2(f)
        v1 = read_id3v1(f, size)
        for k, v in v1.items():
            tags.setdefault(k, v)
        secs = mp3_seconds(f, tag_end, size - (128 if v1 else 0))
        return tags, secs, 1


def _num(s, hi):
    m = re.match(r"\s*(\d+)", s or "")
    return min(int(m.group(1)), hi) if m else 0


def _year(t):
    m = re.search(r"(\d{4})", t.get("TDRC") or t.get("TYER") or "")
    return int(m.group(1)) if m else 0


# ------------------------------------------------------------------ scan
def scan(common, cache=None, playlists=False, report=None):
    """-> (entries, playlists, warnings). One entry per audio file, paths relative to `common` (POSIX); a cue sheet or ID3 chapters turn a file into several
    entries (cue tracks, spec section 17) or give it `chapters`. `report`, when a dict, is filled with what the cue pass did (see apply_cues)."""
    common = Path(common)
    warns, entries = [], []
    for p in sorted(common.rglob("*")):
        if not p.is_file() or p.name.startswith("._") or p.suffix.lower() not in AUDIO:
            continue
        rel = p.relative_to(common).as_posix()
        if not reachable(rel):                                   # a character outside code page 437: no path opens this file on the Pocket (docs/project/issues/001-unicode-playlist-paths.md)
            warns.append(f"{rel}: the name has a character outside code page 437, the Pocket cannot open it (sync_media.py folds such names); left out")
            continue
        st = p.stat()
        key = f"{rel}|{st.st_size}|{st.st_mtime_ns}"
        sk = None
        if cache is not None and key in cache and len(cache[key]) > 3:
            tags, secs, fmt, det = cache[key][:4]
            det = dict(det)
            sk = cache[key][4] if len(cache[key]) > 4 else None
        else:
            try:
                tags, secs, fmt = read_tags(p)
            except Exception as e:                               # unreadable tag: keep the file, use names
                warns.append(f"{rel}: tags unreadable ({e})")
                tags, secs, fmt = {}, 0, AUDIO[p.suffix.lower()]
            try:
                det = tau_details.extract(p)
            except Exception as e:                               # unreadable technical data: the track still plays
                warns.append(f"{rel}: details unreadable ({e})")
                det = dict(codec=AUDIO[p.suffix.lower()], ch=2, bits=0, flags=0, rate=0, size=st.st_size, kbps=0, cover_kib=0, enc="")
        if fmt == 1 and sk is None and SEEK_TABLES:               # spec section 18: the seek points of a variable-bitrate MP3 (one read of the file; [] = none needed)
            try:
                tab, exact = tau_seek.analyse(p.read_bytes())
                sk = [list(x) for x in tab]
                if exact:                                          # no tag frame and a variable bitrate: the true length instead of the first-frame estimate
                    secs = exact
            except OSError as e:
                warns.append(f"{rel}: seek table not built ({e})")
                sk = []
        if cache is not None:
            cache[key] = [tags, secs, fmt, det] + ([sk] if sk is not None else [])
        # the sidecar can appear without the audio file changing: always look again
        det["flags"] = (det.get("flags", 0) & ~tau_details.F_SIDECAR) | (tau_details.F_SIDECAR if (p.parent / tau_details.SIDECAR).is_file() else 0)
        entries.append(dict(rel=rel, dir=rel.rpartition("/")[0], file=rel.rpartition("/")[2], tags=tags,
                            secs=secs, fmt=fmt, det=det, seek=[tuple(x) for x in sk] if sk else None))
    entries = apply_cues(common, entries, warns, report if report is not None else {})
    pls = []
    if playlists:
        nfc = lambda x: unicodedata.normalize("NFC", x)         # macOS lists decomposed names; a playlist line holds the precomposed form
        by_rel = {}
        for i, e in enumerate(entries):
            by_rel.setdefault(nfc(e["rel"]), []).append(i)      # a cue image is several entries: a playlist line naming the file means all of them
        used = set()
        for m in sorted(common.rglob("*.m3u")):
            if m.name.startswith("._"):
                continue
            base = m.parent.relative_to(common).as_posix()
            ids, dropped = [], 0
            for ln in m.read_text(encoding="utf-8", errors="replace").splitlines():
                ln = ln.strip()
                if not ln or ln.startswith("#"):
                    continue
                rel = ln.lstrip("/") if ln.startswith("/") else (f"{base}/{ln}" if base != "." else ln)
                if nfc(rel) in by_rel:
                    ids.extend(by_rel[nfc(rel)])
                else:
                    dropped += 1
            if dropped:
                warns.append(f"{m.name}: {dropped} line(s) not in the library, dropped")
            # A list that is just the audio files of its own folder, in order, is an album list (sync_media generates
            # one per album folder): the library already has the album, so it is not imported as a playlist.
            own = list(dict.fromkeys(e["rel"] for e in entries if e["dir"] == (base if base != "." else "")))
            own.sort(key=lambda r: nat(r.rpartition("/")[2]))
            if base != "." and list(dict.fromkeys(entries[i]["rel"] for i in ids)) == own:
                continue
            if not ids:
                continue
            if len(ids) > CAPS["tracks"]:
                warns.append(f"{m.name}: {len(ids)} entries, truncated to {CAPS['tracks']}")
                ids = ids[:CAPS["tracks"]]
            name = ascii_text(m.stem, 31)
            if not name or name.lower() == "playlist":          # the conventional file name: use the folder instead
                name = ascii_text(m.parent.name, 31) if base != "." else "Playlist"
            base_name, n = name or "Playlist", 2
            name = base_name
            while name.lower() in used:
                name = f"{base_name[:28]} {n}"; n += 1
            used.add(name.lower())
            pls.append(dict(name=name, rel_ids=ids))
    return entries, pls, warns


# ------------------------------------------------------------------ cue sheets and chapters (spec section 17, tools/tau_cue.py)
def _cue_file_info(e, folder):
    """what the cue planner needs to know about one scanned file: the rate, the length in samples (FLAC: exact from STREAMINFO; MP3: the estimate with a tolerance)"""
    rate = e["det"].get("rate", 0) if e.get("det") else 0
    if e["fmt"] == 2:
        try:
            m = tau_cue.read_flac_meta(folder / e["file"])
        except (OSError, tau_cue.CueError):
            return None
        return tau_cue.FileInfo(m["rate"], m["total"])
    total = e["secs"] * rate
    return tau_cue.FileInfo(rate, total, 10 * rate + total // 4) if rate else None          # an MP3's length is an estimate (CBR guess without a Xing header): only a start far past it is refused


def _cue_tags(base, sh, seg, own=False):
    """the tags of one cue track: the cue's text first, the file's tags for what the cue leaves out (`own`: the file's tags win, a sheet that only describes one track)"""
    ft = base["tags"]
    t = {"TIT2": seg["title"] or f"Track {seg['number']}", "TPE1": seg["performer"] or sh.performer or ft.get("TPE1", ""),
         "TPE2": sh.performer or ft.get("TPE2", ""), "TALB": sh.title or ft.get("TALB", ""), "TRCK": str(seg["number"]),
         "TPOS": sh.rem.get("DISCNUMBER") or ft.get("TPOS", ""), "TYER": sh.rem.get("DATE") or ft.get("TYER", "")}
    t = {k: v for k, v in t.items() if v}
    if own:
        return {**t, **{k: v for k, v in ft.items() if v}}
    return t


def _cue_det(base, sh, seg):
    d = dict(base["det"]) if base.get("det") else None
    if d is not None:
        tau_details._rg_into(d, seg["rem"].get("REPLAYGAIN_TRACK_GAIN"), sh.rem.get("REPLAYGAIN_ALBUM_GAIN"), seg["rem"].get("REPLAYGAIN_TRACK_PEAK"), sh.rem.get("REPLAYGAIN_ALBUM_PEAK"))
    return d


def _cue_entries(base, plan):
    """the entries that replace one file: a metadata-only sheet keeps the file's single entry (tags filled in); otherwise one entry per segment of that file"""
    segs = [s for s in plan.segments if s["file"] == base["file"]]
    sh = plan.sheet
    if plan.metadata_only:
        e = dict(base)
        e["tags"] = _cue_tags(base, sh, segs[0], own=True)
        return [e]
    rate = (base.get("det") or {}).get("rate", 0)
    out = []
    for s in segs:
        e = dict(base)
        e["tags"], e["det"], e["marks"] = _cue_tags(base, sh, s), _cue_det(base, sh, s), (s["start"], s["end"])
        total = base.get("_total", 0)
        e["secs"] = (s["end"] - s["start"]) // rate if s["end"] and rate else ((total - s["start"]) // rate if total and rate else 0)
        out.append(e)
    return out


def apply_cues(common, entries, warns, report):
    """Looks for cue sheets and chapters next to / inside the scanned files and returns the entry list with cue tracks in place of the files they cut up. Sources per file,
    in order: an external .cue of its folder, a FLAC CUESHEET= comment, a FLAC CUESHEET block, ID3v2 chapters. Anything unusable leaves the file plain and says why in `warns`.
    `report` gets: cue (what was used), fallback (cue sheets that were not), unsupported (target files that cannot be played), chapters (files with chapters)."""
    report.update(cue=[], fallback=[], unsupported=[], chapters=[])
    by_dir = {}
    for i, e in enumerate(entries):
        by_dir.setdefault(e["dir"], {})[e["file"]] = i
    new = {}                                                      # entry index -> replacement entries
    ch_total = 0
    for d in sorted(by_dir):
        folder = Path(common) / d if d else Path(common)
        try:
            names = sorted(q.name for q in folder.iterdir() if q.is_file() and not q.name.startswith("._"))
        except OSError:
            continue
        files = by_dir[d]
        infos = {}

        def info_for(n):
            if n not in files:
                return None
            if n not in infos:
                e = entries[files[n]]
                infos[n] = _cue_file_info(e, folder)
                if infos[n] and e["fmt"] == 2:
                    e["_total"] = infos[n].total
            return infos[n]
        claimed = set()
        seen_landing = {}

        def landing(n):
            """(ok, why) for an MP3: does a seek into it land on the mark? (cached; one read of the file)"""
            if n not in seen_landing:
                if SEEK_TABLES and entries[files[n]].get("seek"):      # a variable-bitrate file with a seek table (spec section 18): the firmware restarts at an exact frame, so the mark lands
                    seen_landing[n] = (True, "seek table")
                else:
                    seen_landing[n] = mp3_landing.landing_ok(folder / n)
            return seen_landing[n]

        def take(label, plan):
            """True when the plan was used"""
            if not plan.ok:
                warns.append(f"{label}: cue not used ({plan.warnings[-1]}); the files stay plain")
                report["fallback"].append(label)
                report["unsupported"].extend(f"{d}/{u}" if d else u for u in plan.unsupported)
                return False
            if any(f in claimed for f in plan.files):
                warns.append(f"{label}: names a file another cue sheet already cuts up; ignored")
                report["fallback"].append(label)
                return False
            if not plan.metadata_only:
                bad = [f for f in plan.files if entries[files[f]]["fmt"] == 1 and not (CUE_MP3 and landing(f)[0])]
                if bad:
                    why = "MP3 cue tracks are switched off (CUE_MP3)" if not CUE_MP3 else "landing check: " + landing(bad[0])[1]
                    warns.append(f"{label}: {bad[0]}: {why}; the cue is not used, the files stay plain")
                    report["unsupported"].extend(f"{d}/{f}" if d else f for f in bad)
                    report["fallback"].append(label)
                    return False
            for w in plan.warnings:
                warns.append(f"{label}: {w}")
            for f in plan.files:
                claimed.add(f)
                new[files[f]] = _cue_entries(entries[files[f]], plan)
            report["cue"].append(f"{label}: {'metadata only' if plan.metadata_only else str(len(plan.segments)) + ' tracks'}")
            return True
        for n in (x for x in names if x.lower().endswith(".cue")):
            label = f"{d}/{n}" if d else n
            try:
                sheet = tau_cue.parse_cue((folder / n).read_bytes())
            except OSError as ex:
                warns.append(f"{label}: unreadable ({ex})")
                continue
            take(label, tau_cue.plan_cue(sheet, names, info_for, cue_stem=n.rpartition(".")[0]))
        for n in sorted(files):
            if n in claimed:
                continue
            e = entries[files[n]]
            label = f"{d}/{n}" if d else n
            if e["fmt"] == 2:
                try:
                    m = tau_cue.read_flac_meta(folder / n)
                except (OSError, tau_cue.CueError):
                    continue
                if m["cuesheet_text"]:
                    sheet, what = tau_cue.parse_cue(m["cuesheet_text"]), "CUESHEET comment"
                elif m["cuesheet_block"]:
                    sheet, what = tau_cue.sheet_from_flac_block(m["cuesheet_block"]), "CUESHEET block"
                else:
                    continue
                take(f"{label} ({what})", tau_cue.plan_cue(sheet, [n], info_for, only=n))
            elif e["fmt"] == 1:
                try:
                    chaps, cw = tau_cue.read_id3_chapters(folder / n)
                except OSError:
                    continue
                inf = info_for(n)
                if chaps and not (CHAPTERS_MP3 and landing(n)[0]):
                    warns.append(f"{label}: {'MP3 chapters are off' if not CHAPTERS_MP3 else 'landing check: ' + landing(n)[1]}; {len(chaps)} chapters not used")
                    continue
                marks, w2 = tau_cue.plan_chapters(chaps, inf.rate if inf else 0, inf.total if inf else 0, inf.tol if inf else 0)
                for w in cw + w2:
                    warns.append(f"{label}: {w}")
                if marks and ch_total + len(marks) > MAX_CHAPTERS:
                    warns.append(f"{label}: {len(marks)} chapters would pass the limit of {MAX_CHAPTERS} for the whole index; not used")
                elif marks:
                    ch_total += len(marks)
                    e2 = dict(e)
                    e2["chapters"] = [(s, latin1_text(t) or f"Chapter {k + 1}") for k, (s, t) in enumerate(marks)]
                    new[files[n]] = [e2]
                    report["chapters"].append(f"{label}: {len(marks)} chapters")
    out = []
    for i, e in enumerate(entries):
        e.pop("_total", None)
        out.extend(new.get(i, [e]))
    for e in out:
        e.pop("_total", None)
    return out


# ------------------------------------------------------------------ writer
class Pool:
    def __init__(self):
        self.buf = bytearray(b"\x00")          # offset 0 = empty string
        self.idx = {}

    def add(self, s, enc="latin-1"):
        """display text is Latin-1 (one byte a character, the font's range); a PATH piece (a folder or file name) is code page 437, the encoding the Pocket decodes paths with (path_bytes)"""
        if not s: return 0
        k = (s, enc)
        if k not in self.idx:
            self.idx[k] = len(self.buf)
            self.buf += (path_bytes(s) if enc == "cp437" else s.encode("latin-1")) + b"\x00"
        return self.idx[k]


def _align(b, n=16):
    b += b"\x00" * (-len(b) % n)


def build_index(entries, pls=(), warns=None, root_prefix=ROOT_PREFIX, side=None):
    """entries -> index bytes. Raises LibError(14/15) for cap or path violations. `side`, when a dict, is filled with the ORIGINAL (unfolded) text of everything the
    index displays, by index id, for the name sidecar (docs/specs/features/library/NAME_SIDECAR_SPEC.md): tracks [{rel, file, title, artist, album, idx_title, idx_artist, idx_album}],
    albums [{title, artist, idx_title, idx_artist}], artists [{name, idx_name}]. The artist of a track is the one the index shows (the album artist)."""
    warns = warns if warns is not None else []
    albums = {}
    for i, e in enumerate(entries):
        t = e["tags"]
        title = latin1_text(t.get("TIT2", "")) or ascii_text(re.sub(r"^[\d\s._-]+", "", Path(e["file"]).stem)) or "Track"
        disc = _num(t.get("TPOS"), 63)
        trk = _num(t.get("TRCK"), 1023)
        e["_title"], e["_tno"] = title, (disc << 10) | trk
        albums.setdefault(e["dir"], []).append(i)
        if not reachable(root_prefix + e["rel"]):
            raise LibError(14, f"name outside code page 437 (the Pocket cannot open it): {e['rel']}")
        if len(path_bytes(root_prefix + e["rel"])) > MAX_PATH:
            raise LibError(14, f"path over {MAX_PATH} bytes: {e['rel']}")
        if not (t.get("TIT2") and (t.get("TPE1") or t.get("TPE2"))):
            warns.append(f"{e['rel']}: missing title/artist tag, using names")
    alb = []
    for d, ids in albums.items():
        ids.sort(key=lambda i: (entries[i]["_tno"] >> 10, entries[i]["_tno"] & 1023, nat(entries[i]["file"])))
        first = entries[ids[0]]["tags"]
        artist, artist_raw = "Unknown Artist", None
        for i in ids:
            tg = entries[i]["tags"]
            a = latin1_text(tg.get("TPE2", "")) or latin1_text(tg.get("TPE1", ""))
            if a:
                artist = a
                artist_raw = tg.get("TPE2") if latin1_text(tg.get("TPE2", "")) else tg.get("TPE1")
                break
        title = latin1_text(first.get("TALB", "")) or ascii_text(d.rpartition("/")[2]) or "Unknown Album"
        year = next((y for y in (_year(entries[i]["tags"]) for i in ids) if y), 0)
        alb.append(dict(dir=d, ids=ids, artist=artist, title=title, year=year, artist_raw=artist_raw, title_raw=first.get("TALB") or None))
    art_names = sorted({a["artist"] for a in alb}, key=lambda s: (sort_key(s), s))
    art_idx = {n: i for i, n in enumerate(art_names)}
    alb.sort(key=lambda a: (art_idx[a["artist"]], a["year"], sort_key(a["title"]), a["dir"]))
    if side is not None:
        side["tracks"] = [dict(rel=entries[i]["rel"], file=entries[i]["file"], title=entries[i]["tags"].get("TIT2") or None, artist=a["artist_raw"], album=a["title_raw"],
                               idx_title=entries[i]["_title"], idx_artist=a["artist"], idx_album=a["title"]) for a in alb for i in a["ids"]]
        side["albums"] = [dict(title=a["title_raw"], artist=a["artist_raw"], idx_title=a["title"], idx_artist=a["artist"]) for a in alb]
        first_raw = {}
        for a in alb:
            first_raw.setdefault(a["artist"], a["artist_raw"])
        side["artists"] = [dict(name=first_raw.get(n), idx_name=n) for n in art_names]
    n_tr, n_al, n_ar = len(entries), len(alb), len(art_names)
    if n_tr > CAPS["tracks"] or n_al > CAPS["albums"] or n_ar > CAPS["artists"] or len(pls) > CAPS["playlists"]:
        raise LibError(14, f"library too large: {n_tr} tracks, {n_al} albums, {n_ar} artists, {len(pls)} playlists")
    pool = Pool()
    root = pool.add(root_prefix)
    tracks, track_new, det_b = bytearray(), {}, bytearray()
    marks_b, chap_b, any_flag = bytearray(), bytearray(), False
    seek_files = []                                          # (new track id, finest-step entries) of every track that has a table, in id order
    albums_b = bytearray()
    first_alb = {}
    for ai, a in enumerate(alb):
        first_alb.setdefault(art_idx[a["artist"]], [ai, 0])[1] += 1
        albums_b += struct.pack("<IIHHHHHH", pool.add(a["title"]), pool.add(a["dir"], "cp437"), art_idx[a["artist"]],
                                a["year"], len(tracks) // 16, len(a["ids"]), 0xFFFF, 0)
        for i in a["ids"]:
            e = entries[i]
            track_new[i] = len(tracks) // 16
            tflags, mark = 0, (0, 0)
            if e.get("marks"):                                   # a cue track: a segment {start, end} of its file (end 0 = the file end)
                tflags, mark = TF_CUE, e["marks"]
            elif e.get("chapters"):                              # a track with chapters: {first chapter, count}
                tflags, mark = TF_CHAP, (len(chap_b) // 8, len(e["chapters"]))
                for cs, ct in e["chapters"]:
                    chap_b += struct.pack("<II", cs, pool.add(ct))
            marks_b += struct.pack("<II", *mark)
            if e.get("seek") and SEEK_TABLES:
                seek_files.append((track_new[i], e["seek"]))
            any_flag = any_flag or bool(tflags)
            tracks += struct.pack("<IIHHHBB", pool.add(e["_title"]), pool.add(e["file"], "cp437"), min(e["secs"], 65535),
                                  e["_tno"], ai, e["fmt"], tflags)
            if e.get("det"):
                d = dict(e["det"]); d["enc"] = ascii_text(d.get("enc", ""), 40)
                det_b += tau_details.pack(d, pool)
    artists_b = b"".join(struct.pack("<IHH", pool.add(n), *first_alb[i]) for i, n in enumerate(art_names))
    album_titles = [a["title"] for a in alb]
    track_titles = [entries[i]["_title"] for a in alb for i in a["ids"]]
    alb_order = sorted(range(n_al), key=lambda i: (sort_key(album_titles[i]), i))
    trk_order = sorted(range(n_tr), key=lambda i: (sort_key(track_titles[i]), i))

    def letters(names):
        cls = [sort_key(n)[0] for n in names]
        out = []
        for c in range(27):
            out.append(next((p for p, k in enumerate(cls) if k >= c), len(cls)))
        return out
    lt = letters(art_names) + letters([album_titles[i] for i in alb_order]) + letters([track_titles[i] for i in trk_order])
    pl_b, items = bytearray(), bytearray()
    for p in pls:
        ids = [track_new[i] for i in p["rel_ids"]]
        pl_b += struct.pack("<IHH", pool.add(p["name"]), len(items) // 2, len(ids))
        items += b"".join(struct.pack("<H", i) for i in ids)
    body = {
        "artists": bytes(artists_b), "albums": bytes(albums_b), "tracks": bytes(tracks), "strings": bytes(pool.buf),
        "album_by_title": b"".join(struct.pack("<H", i) for i in alb_order),
        "track_by_title": b"".join(struct.pack("<H", i) for i in trk_order),
        "letters": b"".join(struct.pack("<H", v) for v in lt),
        "playlists": bytes(pl_b) + bytes(items),
    }
    out = bytearray(HDR)
    table = []
    for name in SEC:
        _align(out)
        table.append((len(out), len(body[name])))
        out += body[name]
    _align(out)
    det_entry = (0, 0)
    if n_tr and len(det_b) == n_tr * tau_details.REC:          # B-727: the optional details section (header bytes 112..119)
        det_entry = (len(out), 16 + len(det_b))
        out += tau_details.section(det_b)
        _align(out)
    ext_off, ver = 0, VERSION
    if len(chap_b) // 8 > MAX_CHAPTERS:
        raise LibError(14, f"{len(chap_b) // 8} chapters, over the limit of {MAX_CHAPTERS}")
    if any_flag:                                           # spec section 17: the marks section, and only then version 2
        ext_off, ver = len(out), VERSION_MAX
        out += struct.pack("<IHHII", MARKS_MAGIC, 1, 8, n_tr, len(chap_b) // 8) + marks_b + chap_b
        _align(out)
    if seek_files:                                         # spec section 18: the seek table, chained after the marks section (or alone, keeping version 1)
        seek_sec = _seek_section(seek_files, warns)
        if seek_sec:
            if not ext_off:
                ext_off = len(out)
            out += seek_sec
            _align(out)
    if len(out) > CAPS["file"] or len(pool.buf) > CAPS["strings"]:
        raise LibError(14, "index over the size caps")
    crc = zlib.crc32(bytes(out[HDR:])) & 0xFFFFFFFF
    flags = 2 if pls else 0
    struct.pack_into("<IHHIIIIII", out, 0, MAGIC, ver, ver, HDR, flags, crc, len(out), crc, 0)
    struct.pack_into("<HHHHII", out, 32, n_ar, n_al, n_tr, len(pls), root, 0)
    for k, (o, ln) in enumerate(table):
        struct.pack_into("<II", out, 48 + 8 * k, o, ln)
    struct.pack_into("<II", out, 112, *det_entry)
    struct.pack_into("<I", out, 120, ext_off)
    struct.pack_into("<I", out, 124, zlib.crc32(bytes(out[:124])) & 0xFFFFFFFF)
    return bytes(out)


def _seek_section(files, warns):
    """files: [(track id, [(byte, frame)])] -> the TSEK section bytes at the coarsest step the budget needs, b"" when even the largest step does not fit"""
    m = tau_seek.budget_mult([len(t) for _, t in files], len(files))
    if not m:
        warns.append(f"seek table: {len(files)} variable-bitrate files do not fit {tau_seek.SEEK_BUDGET} bytes even at {tau_seek.SEEK_MAX_STEP_S} s; none written")
        return b""
    if m > 1:
        warns.append(f"seek table: step widened to {tau_seek.SEEK_STEP_S * m} s to fit {tau_seek.SEEK_BUDGET} bytes ({len(files)} variable-bitrate files)")
    dirs, ents, shared = [], [], {}
    for tid, tab in files:
        key = id(tab)
        if key not in shared:                                 # tracks of one cue image share one table
            shared[key] = (len(ents), len(tau_seek.thin(tab, m)))
            ents += tau_seek.thin(tab, m)
        f, n = shared[key]
        dirs.append((tid, n, f))
    return tau_seek.section(dirs, ents)


# ------------------------------------------------------------------ reader / validator
class Index:
    pass


def parse(data, sample_walk=True):
    """Reference loader: same checks and E-codes as the firmware (spec section 6)."""
    if len(data) < HDR:
        raise LibError(11, "shorter than the header")
    m, ver, minv, hs, flags, bid, fsz, bcrc, _r = struct.unpack_from("<IHHIIIIII", data, 0)
    if m != MAGIC or minv > VERSION_MAX or hs != HDR:
        raise LibError(11, "bad magic / version / header size")
    if zlib.crc32(data[:124]) & 0xFFFFFFFF != struct.unpack_from("<I", data, 124)[0]:
        raise LibError(11, "header CRC")
    if fsz != len(data):
        raise LibError(12, f"size {len(data)} != header {fsz}")
    if zlib.crc32(data[HDR:]) & 0xFFFFFFFF != bcrc:
        raise LibError(13, "body CRC")
    n_ar, n_al, n_tr, n_pl, root, art_id = struct.unpack_from("<HHHHII", data, 32)
    if n_tr > CAPS["tracks"] or n_al > CAPS["albums"] or n_ar > CAPS["artists"] or n_pl > CAPS["playlists"] \
            or fsz > CAPS["file"]:
        raise LibError(14, "count above the caps")
    ix = Index()
    ix.data, ix.flags, ix.build_id, ix.art_id = data, flags, bid, art_id
    ix.n = dict(artists=n_ar, albums=n_al, tracks=n_tr, playlists=n_pl)
    ix.sec = {}
    for k, name in enumerate(SEC):
        o, ln = struct.unpack_from("<II", data, 48 + 8 * k)
        if o % 16 or o < HDR or o + ln > len(data):
            raise LibError(15, f"section {name} out of range")
        ix.sec[name] = (o, ln)
    want = dict(artists=n_ar * 8, albums=n_al * 20, tracks=n_tr * 16, album_by_title=n_al * 2,
                track_by_title=n_tr * 2, letters=27 * 3 * 2)
    for name, ln in want.items():
        if ix.sec[name][1] != ln:
            raise LibError(15, f"section {name} length {ix.sec[name][1]} != {ln}")
    do, dl = struct.unpack_from("<II", data, 112)               # B-727: optional track details (older loaders ignore these bytes)
    ix.details = None
    if dl:
        if do % 16 or do < HDR or do + dl > len(data) or dl != 16 + n_tr * tau_details.REC:
            raise LibError(15, "details section out of range")
        dm, dv, dr, dn, _z = struct.unpack_from("<4sHHII", data, do)
        if dm != b"TDET" or dr != tau_details.REC or dn != n_tr:
            raise LibError(15, "details section header")
        ix.details = [tau_details.unpack(data[do + 16 + i * tau_details.REC:do + 16 + (i + 1) * tau_details.REC]) for i in range(n_tr)]
    ix.marks, ix.chapters = None, []                           # spec section 17: the marks section of a version 2 index
    eo = struct.unpack_from("<I", data, 120)[0] if ver >= 2 else 0
    if eo:
        if eo % 16 or eo < HDR or eo + 16 > len(data):
            raise LibError(15, "marks section out of range")
        mg, sv, rs, nm, nc = struct.unpack_from("<IHHII", data, eo)
        if mg != MARKS_MAGIC or sv != 1 or rs != 8 or nm != n_tr:
            raise LibError(15, "marks section header")
        if nc > MAX_CHAPTERS:
            raise LibError(14, f"{nc} chapters, over the limit of {MAX_CHAPTERS}")
        if eo + 16 + 8 * (nm + nc) > len(data):
            raise LibError(15, "marks section length")
        ix.marks = [struct.unpack_from("<II", data, eo + 16 + 8 * i) for i in range(nm)]
        ix.chapters = [struct.unpack_from("<II", data, eo + 16 + 8 * (nm + i)) for i in range(nc)]
    ix.seek = None                                             # spec section 18: the optional MP3 seek table
    sk = struct.unpack_from("<I", data, 120)[0]
    if sk and ver >= 2 and ix.marks is not None:
        sk = (eo + 16 + 8 * (len(ix.marks) + len(ix.chapters)) + 15) & ~15
    if sk and sk + 4 <= len(data) and struct.unpack_from("<I", data, sk)[0] == tau_seek.MAGIC:
        if sk % 16 or sk + 16 > len(data):
            raise LibError(15, "seek section out of range")
        mg, sv, rs, nf, ne = struct.unpack_from("<IHHII", data, sk)
        if sv != 1 or rs != 8 or nf > n_tr:
            raise LibError(15, "seek section header")
        if ne > tau_seek.MAX_ENTRIES:
            raise LibError(14, f"{ne} seek entries, over the limit of {tau_seek.MAX_ENTRIES}")
        if sk + 16 + 8 * (nf + ne) > len(data):
            raise LibError(15, "seek section length")
        dirs = [struct.unpack_from("<HHI", data, sk + 16 + 8 * i) for i in range(nf)]
        ents = [struct.unpack_from("<II", data, sk + 16 + 8 * (nf + i)) for i in range(ne)]
        prev = -1
        for t, n, f in dirs:
            if t <= prev or t >= n_tr or n == 0 or f + n > ne:
                raise LibError(17, f"seek directory: track {t} count {n} first {f}")
            prev = t
            for a, b in zip(ents[f:f + n], ents[f + 1:f + n]):
                if b[0] <= a[0] or b[1] <= a[1]:
                    raise LibError(17, f"seek entries of track {t} do not increase")
        ix.seek = {t: ents[f:f + n] for t, n, f in dirs}
    so, sl = ix.sec["strings"]
    ix.strings = data[so:so + sl]
    if root >= sl:
        raise LibError(17, "root string out of range")
    if ix.details:
        for i, d in enumerate(ix.details):
            if d["enc_off"] >= sl:
                raise LibError(17, f"details {i}: encoder string out of range")
    ix.root = ix.str(root)

    def rec(name, size, fmt):
        o, ln = ix.sec[name]
        return [struct.unpack_from(fmt, data, o + i * size) for i in range(ln // size)]
    ix.artists = rec("artists", 8, "<IHH")
    ix.albums = rec("albums", 20, "<IIHHHHHH")
    ix.tracks = rec("tracks", 16, "<IIHHHBB")
    lo, ll = ix.sec["playlists"]
    if ll < 8 * n_pl or (ll - 8 * n_pl) & 1:
        raise LibError(15, "playlists section length")
    n_items = (ll - 8 * n_pl) // 2
    ix.lists = [struct.unpack_from("<IHH", data, lo + 8 * i) for i in range(n_pl)]
    ix.items = list(struct.unpack_from(f"<{n_items}H", data, lo + 8 * n_pl)) if n_items else []
    for i, (nm, first, cnt) in enumerate(ix.lists):
        if nm >= sl or first + cnt > n_items or cnt > CAPS["tracks"]:
            raise LibError(17, f"playlist {i} out of range")
    run = 0                                                    # marks: every track and every chapter (both small), the chapter runs consecutive in track order
    for i, t in enumerate(ix.tracks):
        cue, chap = t[6] & TF_CUE, t[6] & TF_CHAP
        if not (cue or chap):
            continue
        if (cue and chap) or ix.marks is None:
            raise LibError(17, f"track {i}: flags {t[6]:#x} without a valid marks record")
        a, b = ix.marks[i]
        if cue and b and b <= a:
            raise LibError(17, f"track {i}: cue end {b} not above start {a}")
        if chap:
            if b == 0 or a != run or a + b > len(ix.chapters):
                raise LibError(17, f"track {i}: chapter run {a}+{b} outside the table or not consecutive")
            if any(ix.chapters[k][0] >= ix.chapters[k + 1][0] for k in range(a, a + b - 1)):
                raise LibError(17, f"track {i}: chapter starts do not increase")
            run += b
    if run != len(ix.chapters):
        raise LibError(17, f"chapter table has {len(ix.chapters)} records, tracks use {run}")
    for k, (_, to) in enumerate(ix.chapters):
        if to >= sl:
            raise LibError(17, f"chapter {k}: title string out of range")
    if sample_walk:
        for i in list(range(min(256, n_tr))) + list(range(256, n_tr, 64)):
            t = ix.tracks[i]
            if t[0] >= sl or t[1] >= sl or t[4] >= n_al:
                raise LibError(17, f"track {i} out of range")
        for i in range(n_al):
            a = ix.albums[i]
            if a[0] >= sl or a[1] >= sl or a[2] >= n_ar or a[4] + a[5] > n_tr:
                raise LibError(17, f"album {i} out of range")
        for i in list(range(min(256, len(ix.items)))) + list(range(256, len(ix.items), 64)):
            if ix.items[i] >= n_tr:
                raise LibError(17, f"playlist item {i} out of range")
    return ix


def _str(ix, off):
    if off >= len(ix.strings):
        raise LibError(17, f"string offset {off}")
    end = ix.strings.index(b"\x00", off)
    return ix.strings[off:end].decode("latin-1")


Index.str = _str


def _pstr(ix, off):
    """a path piece (a folder or file name): code page 437"""
    if off >= len(ix.strings):
        raise LibError(17, f"string offset {off}")
    return ix.strings[off:ix.strings.index(b"\x00", off)].decode("cp437")


Index.pstr = _pstr


def track_path(ix, i):
    t = ix.tracks[i]
    d = ix.pstr(ix.albums[t[4]][1])
    return ix.root + (d + "/" if d else "") + ix.pstr(t[1])


def verify(data, root=None):
    """-> list of problem strings (empty = valid). Checks every invariant of spec section 2."""
    bad = []
    try:
        ix = parse(data)
    except LibError as e:
        return [str(e)]
    n = ix.n
    pos, prev_artist = 0, -1
    for ai, a in enumerate(ix.albums):
        if a[4] != pos:
            bad.append(f"album {ai}: first_track {a[4]} != running {pos}")
        pos += a[5]
        if a[5] == 0:
            bad.append(f"album {ai}: no tracks")
        if a[2] < prev_artist:
            bad.append(f"album {ai}: artist order")
        prev_artist = a[2]
    if pos != n["tracks"]:
        bad.append(f"album track counts sum {pos} != {n['tracks']}")
    cover = 0
    for i, ar in enumerate(ix.artists):
        if ar[1] != cover:
            bad.append(f"artist {i}: first_album {ar[1]} != {cover}")
        cover += ar[2]
        for k in range(ar[1], ar[1] + ar[2]):
            if k >= n["albums"] or ix.albums[k][2] != i:
                bad.append(f"artist {i}: album {k} not its own")
                break
    if cover != n["albums"]:
        bad.append(f"artist album counts sum {cover} != {n['albums']}")
    for i in range(1, len(ix.artists)):
        if sort_key(ix.str(ix.artists[i][0])) < sort_key(ix.str(ix.artists[i - 1][0])):
            bad.append(f"artist {i}: not sorted")
            break
    for ai, a in enumerate(ix.albums):
        prev = None
        for i in range(a[4], a[4] + a[5]):
            t = ix.tracks[i]
            k = (t[3] >> 10, t[3] & 1023, nat(ix.pstr(t[1])))
            if t[4] != ai:
                bad.append(f"track {i}: album {t[4]} != {ai}")
            if prev is not None and k < prev:
                bad.append(f"track {i}: play order")
            prev = k
    for i in range(n["tracks"]):
        p = track_path(ix, i)
        if len(p) > MAX_PATH:
            bad.append(f"track {i}: path {len(p)} bytes")
        if root is not None and not (Path(root) / p[len(ix.root):]).is_file():
            bad.append(f"track {i}: file missing {p}")
    for name, cnt, view in (("album_by_title", n["albums"], lambda j: ix.str(ix.albums[j][0])),
                            ("track_by_title", n["tracks"], lambda j: ix.str(ix.tracks[j][0]))):
        o, ln = ix.sec[name]
        order = list(struct.unpack_from(f"<{cnt}H", data, o)) if cnt else []
        if sorted(order) != list(range(cnt)):
            bad.append(f"{name}: not a permutation")
            continue
        keys = [(sort_key(view(j)), j) for j in order]
        if keys != sorted(keys):
            bad.append(f"{name}: not sorted")
    lo, _ = ix.sec["letters"]
    lt = struct.unpack_from("<81H", data, lo)
    for v, (cnt) in enumerate([n["artists"]] * 27 + [n["albums"]] * 27 + [n["tracks"]] * 27):
        if lt[v] > cnt or (v % 27 and lt[v] < lt[v - 1]):
            bad.append(f"letters[{v}] invalid")
            break
    for i, (nm, first, cnt) in enumerate(ix.lists):
        if cnt == 0:
            bad.append(f"playlist {i}: empty")
        if any(t >= n["tracks"] for t in ix.items[first:first + cnt]):
            bad.append(f"playlist {i}: track id out of range")
    for i, t in enumerate(ix.tracks):                           # spec section 17.3: what the loader does not check
        if t[6] & ~(TF_CUE | TF_CHAP):
            bad.append(f"track {i}: reserved flag bits {t[6]:#x}")
        if ix.marks is not None and not (t[6] & (TF_CUE | TF_CHAP)) and tuple(ix.marks[i]) != (0, 0):
            bad.append(f"track {i}: a mark without a CUE or CHAP flag")
    for name in ("strings",):
        for s in ix.strings.split(b"\x00"):
            if any(c < 0x20 or c == 0x7F for c in s):            # code page 437 path bytes (0x80+) are legal (BUG-001)
                bad.append("control byte in a pool string")
                break
    return bad


def report(data):
    ix = parse(data)
    lens = [len(track_path(ix, i)) for i in range(ix.n["tracks"])]
    secs = {k: v[1] for k, v in ix.sec.items()}
    print(f"tracks {ix.n['tracks']}  albums {ix.n['albums']}  artists {ix.n['artists']}  playlists {ix.n['playlists']}")
    print(f"file {len(data):,} B ({len(data) / 1048576:.2f} MiB)  build_id {ix.build_id:08X}  root {ix.root}")
    print("sections: " + "  ".join(f"{k} {v:,}" for k, v in secs.items()))
    if lens:
        print(f"path length: max {max(lens)}  mean {sum(lens) / len(lens):.0f}  (limit {MAX_PATH})")
    unk = sum(1 for t in ix.tracks if t[2] == 0)
    nt = sum(1 for t in ix.tracks if (t[3] & 1023) == 0)
    print(f"unknown duration {unk}  unknown track number (tile shows 00) {nt}")
    if ix.marks is not None:
        print(f"format version 2: {sum(1 for t in ix.tracks if t[6] & TF_CUE)} cue tracks, {sum(1 for t in ix.tracks if t[6] & TF_CHAP)} tracks with chapters, {len(ix.chapters)} chapters")
    if ix.seek:
        print(f"seek table: {len(ix.seek)} MP3 files, {sum(len(v) for v in ix.seek.values())} entries")
    if ix.details:
        print(f"track details: {len(ix.details)} records of {tau_details.REC} B ({len(ix.details) * tau_details.REC + 16:,} B)")


# ------------------------------------------------------------------ synthetic
_W = ("Amber Blue Cold Dawn Echo Fire Glass Hollow Iron Jade Kite Lunar Moss Neon Opal Pale Quill Rust Silk Tide "
      "Umber Velvet Wild Xenon Yarn Zinc River Stone Night Ghost Paper Copper Ember Harbor Meadow Signal Static").split()


def synth(tracks, albums, artists, seed=1, real=None, details=False):
    rnd = random.Random(seed)
    entries = list(real or [])
    names = [" ".join(rnd.choice(_W) for _ in range(rnd.randint(1, 2))) + f" {i}" for i in range(artists)]
    per = [tracks // albums + (1 if i < tracks % albums else 0) for i in range(albums)]
    left = tracks - len(entries)
    for a in range(albums):
        if left <= 0:
            break
        art = names[a % artists]
        alb = " ".join(rnd.choice(_W) for _ in range(rnd.randint(2, 4)))
        d = f"Synthetic/{ascii_text(art, 24)}/{ascii_text(alb, 28)} {a}"
        for t in range(per[a]):
            if left <= 0:
                break
            title = " ".join(rnd.choice(_W) for _ in range(rnd.randint(2, 5)))
            entries.append(dict(rel=f"{d}/{t + 1:02d} {title}.mp3", dir=d, file=f"{t + 1:02d} {title}.mp3",
                                tags=dict(TIT2=title, TPE1=art, TPE2=art, TALB=alb, TRCK=f"{t + 1}/{per[a]}",
                                          TYER=str(1970 + a % 50)), secs=rnd.randint(90, 480), fmt=1))
            if details:                                          # B-727: plausible, deterministic technical data for the section tests
                fl = rnd.randint(0, 255)
                entries[-1]["det"] = dict(codec=1, ch=rnd.choice((1, 2)), bits=0, flags=fl, rate=rnd.choice((44100, 48000, 32000)), size=rnd.randint(1 << 20, 1 << 26),
                                          kbps=rnd.choice((96, 128, 192, 256, 320)), cover_kib=rnd.choice((0, 36, 156, 1800)), tg=rnd.randint(-900, 600), ag=rnd.randint(-900, 600),
                                          tp=rnd.randint(1000, 40000), ap=rnd.randint(1000, 40000), delay=576, pad=rnd.randint(0, 2000), enc=rnd.choice(("", "LAME3.100", "LAME4.0", "Lavf58.76.100")))
            left -= 1
    return entries


def synth_cue(cue_tracks, per_image=16, books=0, chapters_per_book=0):
    """entries for the index tests: FLAC images cut into `per_image` cue tracks (the last image may hold fewer) and MP3 books with chapters; no tags beyond titles"""
    entries, k, a = [], 0, 0
    while k < cue_tracks:
        n = min(per_image, cue_tracks - k)
        d, f = f"Cue/Artist {a % 97}/Image {a}", f"Image {a}.flac"
        starts = [i * 44100 * 200 + 1000 * i for i in range(n)]
        for t in range(n):
            entries.append(dict(rel=f"{d}/{f}", dir=d, file=f, tags=dict(TIT2=f"Cue {a} track {t + 1}", TPE1=f"Artist {a % 97}", TALB=f"Image {a}", TRCK=str(t + 1)),
                                secs=200, fmt=2, marks=(starts[t], starts[t + 1] if t + 1 < n else 0)))
        k += n
        a += 1
    for b in range(books):
        d, f = f"Books/Author {b % 53}/Book {b}", f"Book {b}.mp3"
        e = dict(rel=f"{d}/{f}", dir=d, file=f, tags=dict(TIT2=f"Book {b}", TPE1=f"Author {b % 53}", TALB=f"Book {b}", TRCK="1"), secs=3600, fmt=1)
        if chapters_per_book:
            e["chapters"] = [(c * 44100 * 60 + c, f"Chapter {c + 1}") for c in range(chapters_per_book)]
        entries.append(e)
    return entries


# ------------------------------------------------------------------ CLI
def write_verified(data, out, root=None):
    bad = verify(data, root)
    if bad:
        for b in bad[:20]:
            print("  PROBLEM " + b, file=sys.stderr)
        raise SystemExit(f"index failed verification ({len(bad)} problem(s)); nothing written")
    out = Path(out)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_bytes(data)
    if tmp.read_bytes() != data:
        raise SystemExit("write verification failed")
    os.replace(tmp, out)


def write_names(data, side, folder, origins=None, quiet=False):
    """Writes tau-names.json and tau-names.bin next to the index (docs/specs/features/library/NAME_SIDECAR_SPEC.md), or removes stale ones when the library has nothing the index
    cannot show. `origins` maps a card path (relative to common) to the original path it was converted from (sync_media.py); records of an earlier run are kept for
    files that are still there and not mapped now. Written via a temp file and verified by re-reading (header, bind to this index, counts)."""
    import name_sidecar as NS
    folder = Path(folder)
    jp, bp = folder / "tau-names.json", folder / "tau-names.bin"
    old = {}
    if jp.is_file():
        try:
            old = {r["card"]: r["orig"] for r in NS.load_manifest(jp.read_bytes())["tracks"]}
        except Exception:
            old = {}
    ix = parse(data)
    man, blob = NS.build_sidecar(ix.build_id, side, {**old, **(origins or {})},
                                 (len(ix.tracks), len(ix.albums), len(ix.artists)))
    if not man["tracks"] and blob is None:
        for p in (jp, bp):
            if p.exists():
                p.unlink()
        return None
    for p, b in ((bp, blob), (jp, NS.manifest_bytes(man))):
        if b is None:
            if p.exists(): p.unlink()
            continue
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(b)
        if tmp.read_bytes() != b:
            raise LibError(18, f"verify failed: {p.name}")
        tmp.replace(p)
    if blob is not None:
        NS.parse_bin(bp.read_bytes(), ix.build_id, (len(ix.tracks), len(ix.albums), len(ix.artists)))
    if not quiet:
        print(f"wrote {jp.name} ({len(man['tracks'])} record(s)) and {bp.name if blob is not None else 'no binary'}" + (f" ({len(blob):,} B)" if blob is not None else ""))
    return man, blob


def build_dir(common, out=None, cache_path=None, playlists=False, quiet=False, origins=None, names=True):
    common = Path(common)
    cache = {}
    if cache_path and Path(cache_path).exists():
        cache = {k: v for k, v in json.loads(Path(cache_path).read_text()).items()}
    cue_report = {}
    entries, pls, warns = scan(common, cache if cache_path else None, playlists, cue_report)
    if not entries:
        raise SystemExit(f"no .mp3/.flac files under {common}")
    # The index holds ABSOLUTE card paths, so the root is the platform folder the music lives in:
    # .../Assets/<platform>/common -> /Assets/<platform>/common/  (anything else keeps the default).
    root_prefix = ROOT_PREFIX
    if common.resolve().name == "common" and common.resolve().parent.parent.name == "Assets":
        root_prefix = f"/Assets/{common.resolve().parent.name}/common/"
    side = {}
    data = build_index(entries, pls, warns, root_prefix, side)
    out = Path(out) if out else common / "tau-library.tdb"
    write_verified(data, out, root=common)
    if names:
        write_names(data, side, out.parent, origins, quiet)
    if cache_path:
        Path(cache_path).write_text(json.dumps(cache))
    if not quiet:
        for w in warns[:15]:
            print("  warning:", w)
        if len(warns) > 15:
            print(f"  ... {len(warns) - 15} more warnings")
        print(f"wrote {out} ({len(data):,} B)")
        for k, title in (("cue", "cue sheets used"), ("chapters", "files with chapters"), ("fallback", "cue sheets NOT used (files stay plain)"), ("unsupported", "unsupported cue targets")):
            if cue_report.get(k):
                print(f"  {title}: {len(cue_report[k])}")
                for x in cue_report[k][:10]:
                    print(f"    {x}")
        report(data)
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("common", nargs="?")
    b.add_argument("--core")
    b.add_argument("--card", default=os.environ.get("TAU_CARD", "/Volumes/CARDWRITE"))
    b.add_argument("--out")
    b.add_argument("--cache")
    b.add_argument("--playlists", action="store_true")
    b.add_argument("--no-names", action="store_true", help="do not write the name sidecar (tau-names.json / tau-names.bin)")
    v = sub.add_parser("verify")
    v.add_argument("index")
    v.add_argument("--root")
    r = sub.add_parser("report")
    r.add_argument("index")
    s = sub.add_parser("synth")
    s.add_argument("--tracks", type=int, default=7180)
    s.add_argument("--albums", type=int, default=800)
    s.add_argument("--artists", type=int, default=300)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--out", required=True)
    s.add_argument("--real-tracks")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        common = a.common
        if a.core:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import sync_media
            common = Path(a.card) / "Assets" / sync_media.core_platform(Path(a.card), a.core) / "common"
        if not common:
            ap.error("give COMMON_DIR or --core")
        build_dir(common, a.out, a.cache, a.playlists, names=not a.no_names)
    elif a.cmd == "verify":
        bad = verify(Path(a.index).read_bytes(), a.root)
        for x in bad[:30]:
            print("PROBLEM", x)
        print("OK" if not bad else f"{len(bad)} problem(s)")
        return 1 if bad else 0
    elif a.cmd == "report":
        report(Path(a.index).read_bytes())
    elif a.cmd == "synth":
        real = scan(a.real_tracks)[0] if a.real_tracks else None
        data = build_index(synth(a.tracks, a.albums, a.artists, a.seed, real))
        write_verified(data, a.out)
        print(f"wrote {a.out}")
        report(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
