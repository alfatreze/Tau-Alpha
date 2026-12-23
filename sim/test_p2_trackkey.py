#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The track key (docs/specs/reference/TRACK_KEY.md): the player's (fw2/cores/trackkey_core.h, from a library index built by tools/tau_library.py) equals the computer's
(tools/track_key.py, from the file names on disk and the cue sheet's times), survives a rebuild with other files added, and the recorded example vectors are current.
Mutants of the player's code must be caught."""
import json, subprocess, sys, tempfile, unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import mutate, toolchain
import tau_library as L
import track_key as K
from test_library_index import make_mp3

fails = 0


def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ((" " + str(extra)[:300]) if (extra and not ok) else ""))
    if not ok: fails += 1


def build(d, bug, *extra):
    exe = d / f"h{bug}{len(extra)}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wno-unused-function", "-Wno-unused-variable", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                                    *extra, "-o", str(exe), str(ROOT / "sim/trackkey_harness.c")], bug), env=toolchain.host_env(), capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1500:]); sys.exit(1)
    return exe


def library(card, out):
    """Index the tree -> ({(path as the computer names it, cue start or None): track id}, index file)"""
    entries, pls, _ = L.scan(card, playlists=True)
    data = L.build_index(entries, pls, [])
    out.write_bytes(data)
    ix = L.parse(data)
    disk = {unicodedata.normalize("NFC", p.relative_to(card).as_posix()): p.relative_to(card).as_posix() for p in card.rglob("*.mp3")}       # the name the file system really gives
    ids = {}
    for i in range(len(ix.tracks)):
        path = L.track_path(ix, i)[len(ix.root):]
        ids[(disk[path], ix.marks[i][0] if ix.marks and ix.tracks[i][6] & L.TF_CUE else None)] = i
    return ids, out


def device(exe, index):
    r = subprocess.run([str(exe), str(index)], capture_output=True, text=True)
    if r.returncode: return []
    return [int(x.split()[1], 16) for x in r.stdout.splitlines()]


def resolve(exe, index, want):
    r = subprocess.run([str(exe), str(index)] + [f"{k:x}" for k in want], capture_output=True, text=True)
    return [int(x.split()[1]) for x in r.stdout.splitlines()]


def resolve_ok(exe, index):
    """every track's key in reverse order, one twice and one unknown -> the single match, TK_MISSING or TK_AMBIGUOUS"""
    keys = device(exe, index)[:-1]
    want = keys[::-1] + [keys[0], 0xABCDEF012345]
    got = resolve(exe, index, want)
    exp = [(m[0] if len(m) == 1 else 0xFFFF if not m else 0xFFFE) for m in ([i for i, k in enumerate(keys) if k == w] for w in want)]
    return got == exp, got


with tempfile.TemporaryDirectory() as td:
    td = Path(td); card = td / "common"
    nfd = unicodedata.normalize("NFD", "Beyoncé")
    files = ["song.mp3", "Artist/Album/01 Intro.mp3", "Artist/Album/02 Ünd.mp3", f"{nfd}/Lemonade/03 Hold Up.mp3", "Björk/Ärzte/Ö.mp3", "a/b/c/deep.mp3"]
    for f in files: make_mp3(card / f, {"TIT2": "t", "TPE1": "a", "TALB": "b"}, frames=20)
    make_mp3(card / "Mixes/set.mp3", {"TIT2": "set", "TPE1": "a", "TALB": "m"}, frames=2400)
    (card / "Mixes/set.cue").write_text('FILE "set.mp3" MP3\n' + "".join(f"  TRACK {n:02d} AUDIO\n    INDEX 01 00:{(n - 1) * 20:02d}:00\n" for n in (1, 2, 3)))
    ids, index = library(card, td / "one.tdb")
    check("the library has the plain files and three cue tracks", len(ids) == len(files) + 3 and sum(1 for _, c in ids if c is not None) == 3, ids)
    check("the cue starts are the sheet's times at 44,100 Hz", sorted(c for _, c in ids if c is not None) == [0, 20 * 44100, 40 * 44100], ids)
    exe = build(td, 0)
    keys = device(exe, index)
    check("one key per track and none past the end", len(keys) == len(ids) + 1 and keys[-1] == 0)
    bad = {p: (f"{keys[i]:08x}", f"{K.key(p, c):08x}") for (p, c), i in ids.items() for p, c in [(p, c)] if keys[i] != K.key(p, c)}
    check("the player's key equals the computer's, from the names on disk (accents composed or not) and the cue times", not bad, bad)
    check("all keys differ, the cue tracks of one file included, and are 48 bits", len(set(keys[:-1])) == len(ids) and max(keys) < 1 << 48 and max(keys) > 1 << 32)
    ok, got = resolve_ok(exe, index)
    check("keys resolve back to their tracks, a repeated one too; an unknown one is missing", ok and 0xFFFF in got and 0xFFFE not in got, got)
    narrow = build(td, 0, "-DTK_MASK=7")                                             # nine tracks on at most eight keys: some must collide
    ok, got = resolve_ok(narrow, index)
    check("two tracks with one key: the player does not pick either", ok and 0xFFFE in got, got)
    first = {t: keys[i] for t, i in ids.items()}
    make_mp3(card / "Aardvark/new.mp3", {"TIT2": "n", "TPE1": "a", "TALB": "b"}, frames=20)
    make_mp3(card / "Artist/Album/00 New.mp3", {"TIT2": "n", "TPE1": "a", "TALB": "b"}, frames=20)
    ids2, index2 = library(card, td / "two.tdb")
    keys2 = device(exe, index2)
    check("a rebuild with more files moves track ids but no key", any(ids2[t] != ids[t] for t in ids) and all(keys2[ids2[t]] == first[t] for t in ids))
    check("letter case of A-Z does not matter", K.key("Artist/Album/01 Intro.mp3") == K.key("ARTIST/ALBUM/01 INTRO.MP3"))
    gold = ROOT / "docs/research/track_key/golden_vectors.json"
    check("the recorded example vectors equal a fresh run", gold.exists() and json.loads(gold.read_text()) == json.loads(json.dumps(K.golden())))
    for bug, name in ((1, "case not folded"), (2, "no folder separator"), (3, "cue start left out")):
        got = device(build(td, bug), index)
        check(f"mutant {bug} ({name}) is caught", any(got[i] != K.key(p, c) for (p, c), i in ids.items()))
    check("mutant 4 (first or last match wins) is caught", not resolve_ok(build(td, 4, "-DTK_MASK=7"), index)[0])
print("FAILED" if fails else "PASSED", fails)
sys.exit(1 if fails else 0)
