#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Lyrics for the player (docs/specs/reference/LYRICS_FILE.md): builds tau-lyrics.bin from the lyrics that belong to the tracks of a library index. This is the reference writer for Tau Omega.

  tau_lyrics.py build CARD_LIBRARY_DIR [-o OUT] [--dry-run]    CARD_LIBRARY_DIR holds tau-library.tdb (Assets/tau/common); default OUT is tau-lyrics.bin in it
  tau_lyrics.py dump FILE                                      what a tau-lyrics.bin holds

Lyrics of a track, first found: <file name without extension>.lrc, then .txt, next to it; else the file's own tag (MP3 USLT, FLAC LYRICS or UNSYNCEDLYRICS). Cue tracks get none."""
import argparse, re, struct, sys, unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tau_library as L
import track_key as TK

MAGIC, VERSION = b"TLYR", 1
F_TIMED = 1
MAX_BLOB, MAX_LINES, MAX_LINE, MAX_ENTRIES = 16384, 400, 120, 16384
PUNCT = {0x2018: "'", 0x2019: "'", 0x201A: "'", 0x2032: "'", 0x201C: '"', 0x201D: '"', 0x201E: '"', 0x2013: "-", 0x2014: "-", 0x2212: "-", 0x2026: "...", 0x2022: "-",
         0x0152: "OE", 0x0153: "oe", 0x2009: " ", 0x202F: " ", 0x3000: " ", 0x200B: "", 0xFEFF: ""}
STAMP = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
WORD_STAMP = re.compile(r"<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>")


def fold(s):
    """-> (Latin-1 bytes, characters that could not be shown). The player's font is Latin-1."""
    out, lost = [], 0
    for ch in unicodedata.normalize("NFC", s):
        o = ord(ch)
        if 0x20 <= o <= 0x7E or 0xA0 <= o <= 0xFF: out.append(ch)
        elif ch == "\t": out.append(" ")
        elif o in PUNCT: out.append(PUNCT[o])
        elif o < 0x20 or 0x7F <= o < 0xA0 or unicodedata.combining(ch): pass
        else:
            base = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
            if base and all(0x20 <= ord(c) <= 0x7E for c in base): out.append(base)
            else: out.append("?"); lost += 1
    return "".join(out).encode("latin-1"), lost


def parse_text(text):
    """LRC or plain text -> (timed, [(ms, str)]). A text with any time stamp is timed; its lines without one are dropped."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    offset, timed, plain = 0, [], []
    for line in text.split("\n"):
        m = re.match(r"\s*\[offset:\s*([+-]?\d+)\s*\]", line, re.I)
        if m: offset = int(m.group(1)); continue
        stamps, pos = [], 0
        while True:
            m = STAMP.match(line, pos) or STAMP.match(line, pos + (len(line[pos:]) - len(line[pos:].lstrip())))
            if not m: break
            frac = (m.group(3) or "0").ljust(3, "0")
            stamps.append(int(m.group(1)) * 60000 + int(m.group(2)) * 1000 + int(frac))
            pos = m.end()
        if stamps:
            words = WORD_STAMP.sub("", line[pos:]).strip()
            timed += [(t, words) for t in stamps]
        elif not re.match(r"\s*\[[a-z#]+:.*\]\s*$", line, re.I):
            plain.append(line.strip())
    if timed:                                                              # a positive offset shows the words sooner
        return True, sorted(((max(0, t - offset), w) for t, w in timed), key=lambda x: x[0])
    while plain and not plain[0]: plain.pop(0)
    while plain and not plain[-1]: plain.pop()
    return False, [(0, w) for w in plain]


def blob(timed, lines):
    """-> (bytes, characters lost) or (None, lost) when there is nothing to show (empty, or mostly a script the font does not have)."""
    out, lost, total, n = bytearray(), 0, 0, 0
    for ms, s in lines:
        b, k = fold(s)
        lost += k; total += len(b)
        while True:                                                        # long lines are cut at a space
            part = b
            if len(part) > MAX_LINE:
                cut = part.rfind(b" ", 1, MAX_LINE + 1)
                part = part[:cut if cut > 0 else MAX_LINE]
            rec = struct.pack("<IB", min(ms, 0xFFFFFFFF), len(part)) + part
            if n >= MAX_LINES or len(out) + len(rec) > MAX_BLOB: b = b""; break
            out += rec; n += 1
            b = b[len(part):].lstrip(b" ")
            if not b: break
    if not total or lost * 10 > total * 3: return None, lost
    return bytes(out), lost


def pack(entries):
    """entries: {key: (flags, blob)} -> the file."""
    if len(entries) > MAX_ENTRIES: raise ValueError(f"{len(entries)} tracks with lyrics, the file holds {MAX_ENTRIES}")
    off = 16 + 16 * len(entries)
    index, data = bytearray(), bytearray()
    for k in sorted(entries):
        flags, b = entries[k]
        index += k.to_bytes(6, "little") + struct.pack("<HII", flags, off + len(data), len(b))
        data += b
    size = off + len(data)
    return MAGIC + struct.pack("<BBHII", VERSION, 0, 0, len(entries), size) + bytes(index) + bytes(data)


def unpack(f):
    """-> {key: (flags, [(ms, latin-1 bytes)])}; raises on a file the player would refuse."""
    if len(f) < 16 or f[:4] != MAGIC or f[4] != VERSION: raise ValueError("not a version 1 lyrics file")
    count, size = struct.unpack_from("<II", f, 8)
    if count > MAX_ENTRIES or size != len(f) or 16 + 16 * count > size: raise ValueError("bad header")
    out, last = {}, -1
    for i in range(count):
        e = 16 + 16 * i
        k = int.from_bytes(f[e:e + 6], "little")
        flags, off, ln = struct.unpack_from("<HII", f, e + 6)
        if k <= last or ln > MAX_BLOB or off < 16 + 16 * count or off + ln > size: raise ValueError(f"bad entry {i}")
        last, p, lines = k, off, []
        while p < off + ln:
            ms, n = struct.unpack_from("<IB", f, p)
            if p + 5 + n > off + ln: raise ValueError(f"bad line in entry {i}")
            lines.append((ms, f[p + 5:p + 5 + n])); p += 5 + n
        out[k] = (flags, lines)
    return out


# ---- the file's own tag ----
def _decode(enc, b):
    return b.decode({0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(enc, "latin-1"), "replace")


def mp3_uslt(path):
    with open(path, "rb") as f:
        h = f.read(10)
        if len(h) < 10 or h[:3] != b"ID3" or h[3] not in (3, 4) or h[5] & 0x80: return ""
        size = (h[6] << 21) | (h[7] << 14) | (h[8] << 7) | h[9]
        d = f.read(min(size, 1 << 24))
    p = 0
    if h[5] & 0x40 and len(d) >= 4:                                         # extended header
        p = int.from_bytes(d[:4], "big") + 4 if h[3] == 3 else (d[0] << 21) | (d[1] << 14) | (d[2] << 7) | d[3]
    while p + 10 <= len(d) and d[p]:
        fid, raw = d[p:p + 4], d[p + 4:p + 8]
        n = int.from_bytes(raw, "big") if h[3] == 3 else (raw[0] << 21) | (raw[1] << 14) | (raw[2] << 7) | raw[3]
        body, fl = d[p + 10:p + 10 + n], d[p + 9]
        p += 10 + n
        if fid != b"USLT" or len(body) < 5 or fl: continue
        enc, rest = body[0], body[4:]
        if enc in (1, 2):                                                    # skip the description: a UTF-16 zero on an even offset
            i = 0
            while i + 1 < len(rest) and rest[i:i + 2] != b"\x00\x00": i += 2
            rest = rest[i + 2:]
        else:
            rest = rest.split(b"\x00", 1)[1] if b"\x00" in rest else b""
        return _decode(enc, rest).rstrip("\x00")
    return ""


def flac_lyrics(path):
    with open(path, "rb") as f:
        if f.read(4) != b"fLaC": return ""
        while True:
            h = f.read(4)
            if len(h) < 4: return ""
            n = int.from_bytes(h[1:], "big")
            if h[0] & 0x7F != 4:
                if h[0] & 0x80: return ""
                f.seek(n, 1); continue
            d = f.read(n)
            try:
                p = 4 + struct.unpack_from("<I", d)[0]
                count, p = struct.unpack_from("<I", d, p)[0], p + 4
                for _ in range(count):
                    ln = struct.unpack_from("<I", d, p)[0]
                    k, _, v = d[p + 4:p + 4 + ln].decode("utf-8", "replace").partition("=")
                    if k.upper() in ("LYRICS", "UNSYNCEDLYRICS") and v.strip(): return v
                    p += 4 + ln
            except struct.error:
                pass
            return ""


def find_text(audio):
    for ext in (".lrc", ".LRC", ".txt"):
        s = audio.with_suffix(ext)
        if s.is_file():
            b = s.read_bytes()[:1 << 17]
            if b[:2] in (b"\xff\xfe", b"\xfe\xff"): return b.decode("utf-16", "replace")
            try: return b.decode("utf-8-sig")
            except UnicodeDecodeError: return b.decode("cp1252", "replace")
    if audio.suffix.lower() == ".mp3": return mp3_uslt(audio)
    if audio.suffix.lower() == ".flac": return flac_lyrics(audio)
    return ""


def build(lib_dir):
    """-> (file bytes, report dict) for the library in lib_dir."""
    lib_dir = Path(lib_dir)
    ix = L.parse((lib_dir / "tau-library.tdb").read_bytes())
    entries, rep = {}, {"tracks": len(ix.tracks), "timed": 0, "plain": 0, "cue": 0, "unshowable": [], "missing_file": 0}
    seen = {}
    for i in range(len(ix.tracks)):
        rel = L.track_path(ix, i)[len(ix.root):]
        if ix.marks and ix.tracks[i][6] & L.TF_CUE: rep["cue"] += 1; continue
        k = TK.key(rel)
        seen[k] = seen.get(k, 0) + 1
        audio = lib_dir / rel
        if not audio.is_file(): rep["missing_file"] += 1; continue
        text = find_text(audio)
        if not text.strip(): continue
        timed, lines = parse_text(text)
        b, _lost = blob(timed, lines)
        if b is None: rep["unshowable"].append(rel); continue
        entries[k] = (F_TIMED if timed else 0, b)
        rep["timed" if timed else "plain"] += 1
    for k, n in seen.items():
        if n > 1: entries.pop(k, None)                                       # two tracks on one key: the player would not know which
    return pack(entries), rep


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("dir"); b.add_argument("-o", "--out"); b.add_argument("--dry-run", action="store_true")
    d = sub.add_parser("dump"); d.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "dump":
        for k, (flags, lines) in unpack(Path(a.file).read_bytes()).items():
            print(f"{k:012x} {'timed' if flags & F_TIMED else 'plain'} {len(lines)} lines: {lines[0][1].decode('latin-1') if lines else ''}")
        return 0
    data, rep = build(a.dir)
    print(f"{rep['tracks']} tracks: {rep['timed']} with timed lyrics, {rep['plain']} with plain lyrics, {rep['cue']} cue tracks skipped; {len(data)} bytes")
    for p in rep["unshowable"]: print(f"not shown (the font has no letters for it): {p}")
    if not a.dry_run:
        out = Path(a.out) if a.out else Path(a.dir) / "tau-lyrics.bin"
        out.write_bytes(data); print(f"written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
