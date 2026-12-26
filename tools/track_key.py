#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The track key of docs/specs/reference/TRACK_KEY.md (format 1), computed on a computer. Written from the specification, independently of the firmware (fw2/cores/trackkey_core.h).

  track_key.py key PATH [--cue-start SAMPLE]     the key of a file; PATH is relative to the library root (Assets/tau/common/)
  track_key.py index INDEX.tdb                   the key of every track of a library index
  track_key.py golden OUT.json                   the example vectors for other implementations"""
import json, sys, unicodedata
from pathlib import Path


def key(rel_path, cue_start=None):
    """rel_path: '/'-separated, relative to the library root, as the file system gives it (either Unicode form). cue_start: the cue track's first sample, None for a whole file."""
    b = unicodedata.normalize("NFC", rel_path).encode("cp437")                      # raises for a name the Pocket cannot open: such a file is in no index
    b = bytes(x + 32 if 65 <= x <= 90 else x for x in b)
    if cue_start is not None:
        b += b"\x00" + int(cue_start).to_bytes(4, "little")
    h = 0xCBF29CE484222325                                                            # FNV-1a 64
    for x in b:
        h = ((h ^ x) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return (h ^ (h >> 48)) & 0xFFFFFFFFFFFF or 1                                      # folded to 48 bits; 0 means "no key"


GOLDEN = [("song.mp3", None), ("Artist/Album/01 Intro.flac", None), ("ARTIST/album/01 INTRO.FLAC", None), ("Beyoncé/Lemonade/03 Don't Hurt Yourself.mp3", None),
          ("Beyonce\u0301/Lemonade/03 Don't Hurt Yourself.mp3", None), ("Björk/Ärzte/Ö.mp3", None), ("mixes/set.mp3", 0), ("mixes/set.mp3", 882000), ("a/b/c/deep.mp3", None)]


def golden():
    return {"format": 1, "vectors": [{"path": p, "cue_start": s, "bytes_hex": unicodedata.normalize("NFC", p).encode("cp437").hex(), "key": f"{key(p, s):012x}"} for p, s in GOLDEN]}


def main(a):
    if len(a) >= 2 and a[0] == "key":
        print(f"{key(a[1], int(a[3]) if len(a) == 4 and a[2] == '--cue-start' else None):012x}")
    elif len(a) == 2 and a[0] == "index":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import tau_library as L
        ix = L.parse(Path(a[1]).read_bytes())
        for i in range(len(ix.tracks)):
            path = L.track_path(ix, i)[len(ix.root):]
            cue = ix.marks[i][0] if ix.marks and ix.tracks[i][6] & L.TF_CUE else None
            print(f"{i} {key(path, cue):012x} {path}" + (f" @{cue}" if cue is not None else ""))
    elif len(a) == 2 and a[0] == "golden":
        Path(a[1]).write_text(json.dumps(golden(), indent=1, ensure_ascii=False) + "\n")
    else:
        print(__doc__); return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
