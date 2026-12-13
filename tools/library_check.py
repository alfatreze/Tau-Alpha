#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Predict what the core does with a track's embedded cover (clean-room rewrite).

Importable API (used by tools/sync_media.py and sim/test_library_check_limits.py):
  ART_MAX_BYTES = 2 MiB   largest embedded picture the player will take
  ART_MAX_SRC_W = 320     widest source decoded at full size; wider JPEGs are decoded reduced (DCT-scaled)
  ART_FULL_MAX  = 1024    longest side up to which the reduced decode is the quick path; larger covers still show but load slowly
  ART_IMG       = 128     side of the on-screen cover in pixels
  These are pinned constants; importing this module reads no firmware files.
  jpeg_dims(data) -> (width, height, progressive) from the first SOF marker of a JPEG byte string, or None if the
                  bytes are not a JPEG or hold no frame header (progressive is True for the progressive SOF types).
  verdict(path)   -> (verdict, why, info) for an MP3 (ID3v2.3/2.4) or FLAC file:
                  verdict "ok" (a baseline JPEG within the byte limit), "none" (no embedded picture), "too big",
                  "progressive" (not decodable by the player), "not jpeg", or "unreadable"; why is a short sentence
                  ("" for ok); info is a dict with whichever of bytes, width, height, decode ("full" or "reduced"),
                  mime that could be determined.
  scan(paths)     -> list of (path, verdict, why) for every .mp3/.flac under the given files/directories.

CLI:  python3 tools/library_check.py [PATH ...] [--card DIR] [-q]
  Checks every .mp3 and .flac under each PATH (files or folders). With no PATH it checks the media folder of the card
  (DIR/Assets/tau/common, DIR from --card, else $TAU_CARD, else /Volumes/CARDWRITE). Prints one line for each track
  whose verdict is not "ok" (-q suppresses those lines) and then a summary line
  "checked N tracks: K ok, ...". Exit 0 when the tracks were checked, 1 when nothing was found or a path is missing.
"""
import os
import struct
import sys

ART_MAX_BYTES = 2 * 1024 * 1024
ART_MAX_SRC_W = 320
ART_FULL_MAX = 1024
ART_IMG = 128

_PROGRESSIVE = (0xC2, 0xC6, 0xCA, 0xCE)
_NO_SOF = (0xC4, 0xC8, 0xCC)


def jpeg_dims(data):
    data = bytes(data)
    if data[:2] != b"\xff\xd8":
        return None
    i, n = 2, len(data)
    while i + 4 <= n:
        if data[i] != 0xFF:
            i += 1
            continue
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            return None
        m = data[i]
        i += 1
        if m in (0x00, 0x01) or 0xD0 <= m <= 0xD8:
            continue
        if m == 0xD9 or m == 0xDA:                  # end of image / start of scan: no frame header came first
            return None
        if i + 2 > n:
            return None
        ln = struct.unpack(">H", data[i:i + 2])[0]
        if 0xC0 <= m <= 0xCF and m not in _NO_SOF:
            if i + 7 > n:
                return None
            h, w = struct.unpack(">HH", data[i + 3:i + 7])
            return (w, h, m in _PROGRESSIVE)
        i += max(ln, 2)
    return None


def _syncsafe(b):
    v = 0
    for x in b:
        v = (v << 7) | (x & 0x7F)
    return v


def _mp3_picture(data):
    """-> (mime, picture bytes) of the first APIC, None if there is no ID3v2.3/2.4 tag or no APIC."""
    if data[:3] != b"ID3" or len(data) < 10 or data[3] not in (3, 4):
        return None
    major, flags = data[3], data[5]
    size = _syncsafe(data[6:10])
    end = min(10 + size, len(data))
    p = 10
    if flags & 0x40:                                # extended header
        if major == 4:
            p += _syncsafe(data[p:p + 4])
        else:
            p += 4 + struct.unpack(">I", data[p:p + 4])[0]
    while p + 10 <= end:
        fid = data[p:p + 4]
        if fid[0] == 0:
            break
        fs = _syncsafe(data[p + 4:p + 8]) if major == 4 else struct.unpack(">I", data[p + 4:p + 8])[0]
        body = data[p + 10:p + 10 + fs]
        if fid == b"APIC":
            enc = body[0] if body else 0
            z = body.find(b"\x00", 1)
            if z < 0:
                return ("", b"")
            mime = body[1:z].decode("latin-1", "replace")
            q = z + 2                               # skip the picture type byte
            if enc in (1, 2):
                while q + 1 < len(body) and body[q:q + 2] != b"\x00\x00":
                    q += 2
                q += 2
            else:
                q = body.find(b"\x00", q)
                q = len(body) if q < 0 else q + 1
            return (mime, body[q:])
        p += 10 + fs
    return None


def _flac_picture(data):
    if data[:4] != b"fLaC":
        return None
    p = 4
    while p + 4 <= len(data):
        h = data[p]
        typ, ln = h & 0x7F, int.from_bytes(data[p + 1:p + 4], "big")
        body = data[p + 4:p + 4 + ln]
        if typ == 6 and len(body) >= 32:
            q = 4
            ml = struct.unpack(">I", body[q:q + 4])[0]
            mime = body[q + 4:q + 4 + ml].decode("latin-1", "replace")
            q += 4 + ml
            dl = struct.unpack(">I", body[q:q + 4])[0]
            q += 4 + dl + 16                        # description, then width, height, depth, colours
            pl = struct.unpack(">I", body[q:q + 4])[0]
            return (mime, body[q + 4:q + 4 + pl])
        p += 4 + ln
        if h & 0x80:
            break
    return None


def verdict(path):
    info = {}
    try:
        with open(path, "rb") as f:
            data = f.read(ART_MAX_BYTES + (1 << 20) if path.lower().endswith(".mp3") else 16 << 20)
        pic = _flac_picture(data) if data[:4] == b"fLaC" else _mp3_picture(data)
    except (OSError, ValueError, struct.error, IndexError) as e:
        return "unreadable", str(e), info
    if pic is None or not pic[1]:
        return "none", "no embedded cover", info
    mime, img = pic
    info.update(mime=mime, bytes=len(img))
    if len(img) > ART_MAX_BYTES:
        return "too big", f"cover is {len(img)} bytes, the limit is {ART_MAX_BYTES}", info
    dims = jpeg_dims(img)
    if dims is None:
        return "not jpeg", f"cover is not a JPEG ({mime or 'no mime type'})", info
    w, h, prog = dims
    info.update(width=w, height=h, decode="full" if w <= ART_MAX_SRC_W else "reduced")
    if prog:
        return "progressive", "progressive JPEG; use a baseline JPEG", info
    return "ok", "", info


def _walk(paths):
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs.sort()
                for name in sorted(files):
                    if name.lower().endswith((".mp3", ".flac")) and not name.startswith("."):
                        yield os.path.join(root, name)
        elif os.path.isfile(p):
            yield p


def scan(paths):
    out = []
    for f in _walk(paths):
        v, why, _ = verdict(f)
        out.append((f, v, why))
    return out


def main(argv):
    quiet, card, paths = False, None, []
    it = iter(argv)
    for a in it:
        if a == "-q":
            quiet = True
        elif a == "--card":
            card = next(it, None)
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            paths.append(a)
    if not paths:
        card = card or os.environ.get("TAU_CARD", "/Volumes/CARDWRITE")
        paths = [os.path.join(card, "Assets", "tau", "common")]
    missing = [p for p in paths if not os.path.exists(p)]
    for p in missing:
        print(f"not found: {p}", file=sys.stderr)
    results = scan([p for p in paths if p not in missing])
    counts = {}
    for f, v, why in results:
        counts[v] = counts.get(v, 0) + 1
        if v != "ok" and not quiet:
            print(f"{f}: {v}" + (f" ({why})" if why else ""))
    if results:
        rest = "".join(f", {n} {v}" for v, n in sorted(counts.items()) if v != "ok")
        print(f"checked {len(results)} tracks: {counts.get('ok', 0)} ok{rest}")
    else:
        print("no .mp3 or .flac tracks found")
    return 1 if missing or not results else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
