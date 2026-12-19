#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The coverage test plan: which tracks the release suite's coverage walk (gate R12) plays, in what order, and what each one must look like on the Pocket.

  coverage_plan.py playlist --index tau-library.tdb --media coverage_media.json --out DIR      writes DIR/"TAU Coverage Walk.m3u" and DIR/coverage_manifest.json
  coverage_plan.py album --index tau-library.tdb --album "CUE I Mp3 Cue Cbr" --out FILE        the manifest of one album already in the library (cue tracks, a book)

The playlist mixes the generated TAU Coverage album (tools/make_coverage_media.py: the format edges the real library lacks) with real tracks of the card's own
library picked by category: MP3 at 128 and 192 kbit/s, a variable-bitrate one, one the index has no rate for, FLAC 16-bit with and without
a cover, the longest track of at most 12 min, (the 30 s `rate-test` tracks are left out: a session outlasts them, the generated album covers those rates). A manifest entry is
{path, codec (1 MP3, 2 FLAC), rate (None when the index has none), ch, bits, length_s, kind (plain | cue | chap), note}; the walk compares what the Pocket reports
(np.rate, np.total) with it, so a walk that fell out of step with the playlist is noticed. No card access: the index is a file (the card's, or a backup).
Docs: docs/specs/features/build-release/COVERAGE_TEST.md.
"""
import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tau_library as L

PLAYLIST_NAME = "TAU Coverage Walk.m3u"        # a playlist of its own: it shows under PLAYLISTS in the library and the card's playlist.m3u is left alone
STD_KBPS = {8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 192, 224, 256, 320}


def rel_path(ix, i):
    """the track's path relative to the media root (the form playlist.m3u uses)"""
    return L.track_path(ix, i)[len(ix.root):]


def entry(ix, i, note):
    d, t = ix.details[i], ix.tracks[i]
    fl = t[6]
    kind = "cue" if fl & L.TF_CUE else "chap" if fl & L.TF_CHAP else "plain"
    return {"path": rel_path(ix, i), "codec": d["codec"], "rate": d["rate"] or None, "ch": d["ch"], "bits": d["bits"], "length_s": t[2], "kind": kind, "note": note}


def is_vbr(d):
    return d["codec"] == 1 and d["kbps"] not in STD_KBPS


def pick_real(ix):
    """[(index, note)] of real library tracks, one per category, deterministic (the first that matches in index order; the longest where noted)"""
    n = len(ix.tracks)
    plain = [i for i in range(n) if not (ix.tracks[i][6] & (L.TF_CUE | L.TF_CHAP)) and not rel_path(ix, i).startswith(("CUE ", "TAU Coverage/"))]
    D = ix.details
    out, used = [], set()

    def first(pred, note, key=None, rev=False):
        c = [i for i in plain if i not in used and pred(i)]
        if key:
            c.sort(key=key, reverse=rev)
        if c:
            used.add(c[0]); out.append((c[0], note))

    mp3 = lambda i: D[i]["codec"] == 1 and D[i]["ch"] == 2 and D[i]["rate"] == 44100
    flac = lambda i: D[i]["codec"] == 2 and D[i]["bits"] == 16 and D[i]["rate"] == 44100
    first(lambda i: mp3(i) and D[i]["kbps"] == 128 and 60 < ix.tracks[i][2] < 400, "real MP3 128 kbit/s CBR")
    first(lambda i: mp3(i) and D[i]["kbps"] == 192 and 60 < ix.tracks[i][2] < 400, "real MP3 192 kbit/s CBR")
    first(lambda i: mp3(i) and is_vbr(D[i]) and 60 < ix.tracks[i][2] < 400, "real MP3 variable bitrate")
    first(lambda i: D[i]["codec"] == 1 and D[i]["rate"] == 0, "real MP3 the index has no rate for")
    first(lambda i: flac(i) and D[i]["cover_kib"] > 0 and 60 < ix.tracks[i][2] < 400, "real FLAC 16-bit with a cover")
    first(lambda i: flac(i) and D[i]["cover_kib"] == 0 and 60 < ix.tracks[i][2] < 400, "real FLAC 16-bit, no cover")
    first(lambda i: ix.tracks[i][2] <= 720, "the longest track of at most 12 min (a long seek and landing)", key=lambda i: ix.tracks[i][2], rev=True)
    # the 30 s `rate-test/` tracks are not walked: a session takes longer than the track (the generated album has 70 s tracks at 24, 16, 11.025 and 8 kHz instead)
    return out


def media_entries(path):
    return json.loads(Path(path).read_text())


def playlist_plan(ix, media):
    ents = list(media) + [entry(ix, i, note) for i, note in pick_real(ix)]
    return ents


def album_plan(ix, album):
    ents = []
    for i in range(len(ix.tracks)):
        if rel_path(ix, i).split("/")[0] == album:
            ents.append(entry(ix, i, f"album {album}"))
    return ents


def write_playlist(ents, path):
    seen, lines = set(), []
    for e in ents:
        if e["path"] not in seen:
            seen.add(e["path"]); lines.append(e["path"])
    Path(path).write_text("\n".join(lines) + "\n")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("playlist"); p.add_argument("--index", required=True); p.add_argument("--media", required=True); p.add_argument("--out", required=True)
    a = sub.add_parser("album"); a.add_argument("--index", required=True); a.add_argument("--album", required=True); a.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    ix = L.parse(Path(args.index).read_bytes())
    if args.cmd == "playlist":
        ents = playlist_plan(ix, media_entries(args.media))
        out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
        write_playlist(ents, out / PLAYLIST_NAME)
        (out / "coverage_manifest.json").write_text(json.dumps(ents, indent=1) + "\n")
        print(f"{len(ents)} tracks, about {sum(e['length_s'] for e in ents) // 60} min of audio -> {out}")
    else:
        ents = album_plan(ix, args.album)
        if not ents:
            raise SystemExit(f"no track of album {args.album!r} in the index")
        Path(args.out).write_text(json.dumps(ents, indent=1) + "\n")
        print(f"{len(ents)} tracks of {args.album} -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
