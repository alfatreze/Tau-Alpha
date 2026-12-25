#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The example of editing favorites and playlists on a computer (docs/research/user_state/edits/, USER_STATE_FILE_SPEC.md section 12), for Tau Omega and the Pocket Sync plugin.
It starts from docs/research/user_state/after.bin on new.tdb and does one edit after another; steps.json gives each edit and the SHA-256 of the whole file after it, edited.bin is the last file.
  python3 tools/make_user_edit_examples.py           write the files
  python3 tools/make_user_edit_examples.py --check   exit 1 when the committed files differ"""
import hashlib, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import user_state as us

BASE = ROOT / "docs/research/user_state"
OUT = BASE / "edits"
REPLACED = [0x7E1E2269F66D, 0x3BBFF8D99EA7]                       # Alpha/01 One.mp3, Béta/02 Four.mp3

# One edit = one new generation. `track` is a track number of new.tdb, `list` a position in the file's playlists, `at` a position in a playlist.
STEPS = [
    {"op": "favorite", "track": 0, "on": True},
    {"op": "favorite", "track": 4, "on": False},
    {"op": "create", "name": "Été 24"},
    {"op": "add", "list": 1, "tracks": [3, 0, 5]},
    {"op": "move", "list": 1, "at": 2, "to": 0},
    {"op": "remove", "list": 1, "at": 1},
    {"op": "rename", "list": 0, "name": "A name of thirty-one characters"},
    {"op": "duplicate", "list": 0, "name": "Mine 2"},
    {"op": "move", "list": 2, "at": 1, "to": 2},
    {"op": "move_list", "list": 2, "to": 0},
    {"op": "import", "name": "From a file", "m3u": ["#EXTM3U", "/Béta/01 Three.mp3", "", "Aaa/01 New.mp3", "Nowhere/x.mp3"], "tracks": [2, 0]},
    {"op": "delete", "list": 1},
    {"op": "restore", "keys": REPLACED, "note": "a backup whose only playlist is `Mine` with these keys and whose favorites are tracks 1 and 2: favorites, plays, records and playlists come from it, the other sections stay"},
]


def backup(data, build):
    """the backup the last step restores: after.bin with other favorites and one other playlist"""
    p = us.parse(data)
    favs = bytearray(2048)
    favs[0] = 0b110
    s = p["sections"]
    secs = [(b"FAVS", bytes(favs)), (b"STAT", s[b"STAT"]), (b"SOVF", s[b"SOVF"]), (b"PLST", us.plst_pack([("Mine", REPLACED)], 2))]
    return us.make_bank(1, build, secs) + bytes(us.BANK)


def step(data, e, keys, build, saved):
    lists, nxt = us.plst_unpack(us.parse(data)["sections"].get(b"PLST", b""))
    op, i = e["op"], e.get("list")
    if op == "favorite":
        return us.commit(data, build, [("F", e["track"], e["on"])])[0]
    if op == "restore":
        b = us.parse(saved)["sections"]
        p = us.parse(data)
        secs = [(s, b[s]) for s in (b"FAVS", b"STAT", b"SOVF", b"PLST")] + [(s, p["sections"][s]) for s in p["order"] if s not in us.KNOWN]
        dst = 1 - p["active"]
        return data[:dst * us.BANK] + us.make_bank(p["seq"] + 1, build, secs) + data[(dst + 1) * us.BANK:]
    if op in ("create", "duplicate", "import"):
        lists.append((e["name"], list(lists[i][1]) if op == "duplicate" else [keys[t] for t in e.get("tracks", [])]))
        nxt += 1
    elif op == "add":
        lists[i][1].extend(keys[t] for t in e["tracks"])
    elif op == "move":
        lists[i][1].insert(e["to"], lists[i][1].pop(e["at"]))
    elif op == "remove":
        lists[i][1].pop(e["at"])
    elif op == "rename":
        lists[i] = (e["name"], lists[i][1])
    elif op == "move_list":
        lists.insert(e["to"], lists.pop(i))
    elif op == "delete":
        lists.pop(i)
    return us.commit(data, build, [], us.plst_pack(lists, nxt))[0]


def make():
    keys, build = us.index_keys((BASE / "new.tdb").read_bytes())
    data = start = (BASE / "after.bin").read_bytes()
    saved, out = backup(start, build), []
    for e in STEPS:
        data = step(data, e, keys, build, saved)
        p = us.parse(data)
        lists, nxt = us.plst_unpack(p["sections"][b"PLST"])
        e = dict(e)
        if "keys" in e:
            e["keys"] = [f"{k:012x}" for k in e["keys"]]
        out.append({**e, "after": {"sha256": hashlib.sha256(data).hexdigest(), "favorites": [t for t in range(us.TRACKS) if p["sections"][b"FAVS"][t // 8] >> (t % 8) & 1],
                                   "next_number": nxt, "playlists": [{"name": n, "keys": [f"{k:012x}" for k in ks]} for n, ks in lists]}})
    blank = us.commit(bytes(us.FILE_SIZE), build, [("F", 1, True)])[0]
    doc = {"start": "../after.bin", "library": "../new.tdb", "steps": out, "first_edit_of_a_file_of_zeros": {"op": "favorite", "track": 1, "on": True, "sha256": hashlib.sha256(blank).hexdigest()}}
    return {"steps.json": (json.dumps(doc, indent=1, ensure_ascii=False) + "\n").encode(), "edited.bin": data, "backup.bin": saved}


def main():
    files = make()
    if "--check" in sys.argv:
        bad = [n for n, b in files.items() if not (OUT / n).is_file() or (OUT / n).read_bytes() != b]
        print("edit examples OK" if not bad else "DIFFERS: " + ", ".join(bad))
        return 1 if bad else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for n, b in files.items():
        (OUT / n).write_bytes(b)
    return 0


if __name__ == "__main__":
    sys.exit(main())
