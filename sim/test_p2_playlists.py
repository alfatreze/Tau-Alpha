#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""User playlists on the library screens, end to end: the real fw2/stream/library.c and fw2/transport/browser.c over an index built by tools/tau_library.py, driven by key presses
(sim/p2_playlists_harness.c). The saved section is read with tools/user_state.py and the keys compared with tools/track_key.py."""
import subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import toolchain
import tau_library as L
import track_key as TK
import user_state as US
from test_library_index import make_mp3

fails = 0


def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ((" " + str(extra)[:600]) if (extra and not ok) else ""))
    if not ok: fails += 1


with tempfile.TemporaryDirectory() as td:
    td = Path(td); card = td / "common"
    files = ["Band/One/01 a.mp3", "Band/One/02 b.mp3", "Band/One/03 c.mp3", "Band/Two/01 d.mp3", "Band/Two/02 e.mp3"]
    for i, f in enumerate(files): make_mp3(card / f, {"TIT2": f[-5].upper() * 3, "TPE1": "Band", "TALB": f.split("/")[1], "TRCK": str(i + 1)}, frames=20)
    entries, pls, _ = L.scan(card, playlists=True)
    data = L.build_index(entries, pls, []); idx = td / "l.tdb"; idx.write_bytes(data)
    ix = L.parse(data)
    paths = [L.track_path(ix, i)[len(ix.root):] for i in range(len(ix.tracks))]
    key = {p: TK.key(p) for p in paths}
    exe = td / "h"
    r = subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wno-unused-function", "-Wno-unused-variable", "-Wno-unknown-pragmas", "-Wno-misleading-indentation", "-fsanitize=address,undefined",
                        "-fno-sanitize-recover=undefined", "-o", str(exe), str(ROOT / "sim/p2_playlists_harness.c")], env=toolchain.host_env(), capture_output=True, text=True)
    if r.returncode: print(r.stderr[-2500:]); sys.exit(1)

    def run(cmds, plst=None):
        o = subprocess.run([str(exe), str(idx)] + ([plst.hex()] if plst else []), input="\n".join(cmds) + "\n", capture_output=True, text=True)
        steps = []
        for ln in o.stdout.splitlines():
            t, _, rest = ln.partition(" ")
            if t == "S": p, ret = rest.split(); steps.append({"page": int(p), "ret": int(ret), "rows": [], "kb": None, "q": None})
            elif not steps: continue
            elif t == "H": steps[-1]["head"] = rest
            elif t == "R": steps[-1]["rows"].append(rest)
            elif t == "K": lay, n, pend, txt = rest.split(" ", 3); steps[-1]["kb"] = (int(lay), int(n), int(pend), txt)
            elif t == "Q": steps[-1]["q"] = rest
            elif t == "P": h, s = rest.split(" "); steps[-1]["lists"] = US.plst_unpack(bytes.fromhex(h))[0]; steps[-1]["saves"] = int(s)
        if len(steps) != len(cmds): print("harness:", o.returncode, o.stderr[-1500:], o.stdout[-500:]); sys.exit(1)
        return steps

    K = lambda *k: [f"key {x} 0" for x in k]
    SK = lambda k: f"key {k} 1"
    home = run(K("up"))[0]
    rows = home["rows"]
    check("Home shows PLAYLISTS although the library has none of its own", "PLAYLISTS" in rows, rows)
    down_to = ["key down 0"] * rows.index("PLAYLISTS") if "PLAYLISTS" in rows else []
    to_lists = ["key up 0"] * 0 + down_to + K("a")
    o = run(to_lists + K("a", "r"))
    n = len(to_lists)
    check("an empty PLAYLISTS offers a new one; A opens the keyboard with the default name shown", o[n - 1]["rows"] == ["+ NEW PLAYLIST"] and o[n]["page"] == 3 and o[n]["kb"] == (0, 0, 0, "|Playlist 1"), o[n])
    check("R1 with nothing typed creates it under that name", o[-1]["page"] == 0 and o[-1]["lists"] == [("Playlist 1", [])] and o[-1]["rows"] == ["Playlist 1", "+ NEW PLAYLIST"] and o[-1]["saves"] >= 1, o[-1])
    # type "Qw" on the grid: q is row 1 column 0
    o = run(to_lists + K("a", "down", "a", "right", "a", "r"))
    check("a typed name is used", o[-1]["lists"] == [("Qw", [])], o[-1])
    o = run(to_lists + K("a", "select", "right", "a", "a") + ["wait 1500"] + K("right", "a", "r"))
    check("T9: two presses give the second letter, the pause applies it, the next key starts another", o[n + 4]["kb"][:3] == (1, 1, 1) and o[n + 4]["kb"][3].startswith("B|") and o[n + 5]["kb"][2] == 0 and o[-1]["lists"] == [("Bd", [])],
          (o[n + 4]["kb"], o[n + 5]["kb"], o[-1]["lists"]))
    o = run(to_lists + K("a", "b"))
    check("B on an empty name cancels", o[-1]["page"] == 0 and o[-1]["lists"] == [] and o[-1]["rows"] == ["+ NEW PLAYLIST"])
    # add an album from ALBUMS: home -> ALBUMS -> X -> ADD TO PLAYLIST -> NEW -> R1
    albums = ["key down 0"] * rows.index("ALBUMS") + K("a")
    o = run(albums + K("x", "down", "down", "a", "a", "r"))
    menu = o[len(albums)]["rows"]
    want = [key[p] for p in paths if "/One/" in p]
    check("X on an album offers ADD TO PLAYLIST", menu == ["PLAY NEXT", "ADD TO QUEUE", "ADD TO PLAYLIST"], menu)
    check("a new playlist made there holds the album's tracks by key, in order", o[-1]["lists"] == [("Playlist 1", want)], (o[-1]["lists"], want))
    plst = US.plst_pack([("Mine", [key[paths[3]], 0x123456789ABC, key[paths[0]], key[paths[1]]])], 2)
    o = run(to_lists + K("a"), plst)
    check("a saved playlist is listed and opens with its tracks; a key no file has shows as missing",
          o[n - 1]["rows"] == ["Mine", "+ NEW PLAYLIST"] and o[-1]["head"] == "Mine" and o[-1]["rows"] == [t for t in ("DDD", "(FILE MISSING)", "AAA", "BBB")], o[-1])
    o = run(to_lists + K("a", "down", "down", "a"), plst)
    check("playing from it skips the missing one and starts on the chosen track", o[-1]["q"] is not None and o[-1]["q"].split(":")[0].split()[:2] == ["3", "1"] and o[-1]["q"].split(":")[1].split() == ["3", "0", "1"], o[-1]["q"])
    o = run(to_lists + K("a", "down", "a"), plst)
    check("A on the missing one plays nothing", o[-1]["q"] is None and o[-1]["head"] == "FILE NOT FOUND", o[-1])
    o = run(to_lists + K("a") + [SK("down"), SK("down")] + K("x"), plst)
    check("Select+Down moves a track, and it is saved", o[-1]["lists"][0][1] == [0x123456789ABC, key[paths[0]], key[paths[3]], key[paths[1]]] and o[-1]["saves"] == 2, o[-1]["lists"])
    o = run(to_lists + K("a", "down", "x", "down", "down", "a"), plst)
    check("a missing entry's menu removes it", o[n + 2]["rows"] == ["REMOVE FROM PLAYLIST"] and o[-1]["lists"][0][1] == [key[paths[3]], key[paths[0]], key[paths[1]]] if o[n + 2]["rows"] == ["REMOVE FROM PLAYLIST"] else False,
          (o[n + 2]["rows"], o[-1]["lists"]))
    o = run(to_lists + K("x", "down", "down", "down", "down", "a", "b", "b", "b", "b", "b", "a", "r"), plst)
    check("a playlist's menu: play, queue, rename, delete; renaming starts from the old name", o[n]["rows"] == ["PLAY NEXT", "ADD TO QUEUE", "RENAME", "DELETE"], o[n]["rows"])
    o = run(to_lists + K("x", "down", "down", "a", "b", "b", "down", "a", "r"), plst)
    check("rename keeps the tracks", o[-1]["lists"] == [("Miq", US.plst_unpack(plst)[0][0][1])] if o[-1]["lists"] else False, o[-1]["lists"])
    o = run(to_lists + K("x", "down", "down", "down", "a", "b"), plst)
    check("delete asks first: B keeps it", o[n + 4]["page"] == 5 and o[-1]["page"] == 0 and o[-1]["lists"] != [], o[n + 4])
    o = run(to_lists + K("x", "down", "down", "down", "a", "a"), plst)
    check("delete asks first: A deletes it", o[-1]["lists"] == [] and o[-1]["rows"] == ["+ NEW PLAYLIST"], o[-1])
    o = run(to_lists + K("a", "a", "l", "y", "r"), plst)
    check("Save on the Up next page makes a playlist of the play queue when nothing is queued up", o[-1]["page"] == 2 and o[-1]["head"] == "ADDED TO PLAYLIST"
          and o[-1]["lists"][-1] == ("Playlist 2", [key[paths[3]], key[paths[0]], key[paths[1]]]), (o[-1], o[-2]["kb"]))
    o = run(to_lists + K("l", "y"), plst)
    check("with nothing playing and nothing queued there is nothing to save", o[-1]["page"] == 2 and o[-1]["head"] == "NOTHING TO SAVE", o[-1])
    make_mp3(card / "Aaa/New/01 n.mp3", {"TIT2": "NNN", "TPE1": "Aaa", "TALB": "New", "TRCK": "1"}, frames=20)
    e2, p2, _ = L.scan(card, playlists=True); idx.write_bytes(L.build_index(e2, p2, []))
    o = run(["key down 0"] * rows.index("PLAYLISTS") + K("a", "a"), plst)
    check("after a rebuild that renumbers every track the playlist still finds its files", o[-1]["rows"] == ["DDD", "(FILE MISSING)", "AAA", "BBB"], o[-1]["rows"])
print("FAILED" if fails else "PASSED", fails)
sys.exit(1 if fails else 0)
