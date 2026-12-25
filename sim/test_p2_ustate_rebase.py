#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Moving the user-state file to a rebuilt library index (`rebase` in tools/user_state.py, USER_STATE_FILE_SPEC.md section 11): random libraries against a plain model by path, the firmware's own reader on the
result, the refusals, and the example files in docs/research/user_state/ that other tools are tested with."""
import hashlib, json, random, struct, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "sim"), str(ROOT / "tools")]
import track_key as tk
import user_state as us
from test_p2_ustate_file import H, build
ZERO = bytes(us.FILE_SIZE)
fails = 0


def check(name, ok):
    global fails
    fails += not ok
    if not ok:
        print("FAIL", name)


def values(data, n):
    """{track id: (favorite, plays, day)} of the tracks that have something"""
    s = us.parse(data)["sections"]
    out = {}
    for i in range(n):
        v = (s[b"FAVS"][i // 8] >> i % 8 & 1, s[b"STAT"][4 + 3 * i], struct.unpack_from("<H", s[b"STAT"], 5 + 3 * i)[0])
        if v[0] or v[1]:
            out[i] = v
    return out


def aside(data):
    b = us.parse(data)["sections"][b"SOVF"]
    return {int.from_bytes(b[r:r + 6], "little"): (b[r + 7] & 1, b[r + 6], struct.unpack_from("<H", b, r + 8)[0]) for r in range(0, 4090, 10) if b[r + 7] & 0x80}


def main():
    rng = random.Random(1491)
    with tempfile.TemporaryDirectory() as td:
        h = H(build(td), td)
        for rnd in range(40):
            paths = [f"A{rng.randrange(20)}/{i:03} T.mp3" for i in range(rng.randrange(5, 200))]
            old = sorted(paths, key=lambda p: tk.key(p))
            keys, model = [tk.key(p) for p in old], {}
            edits = []
            for _ in range(rng.randrange(1, 60)):
                i, day = rng.randrange(len(old)), rng.randrange(1, 9999)
                f, n, d = model.get(old[i], (0, 0, 0))
                if rng.random() < .5:
                    f = rng.randrange(2); edits.append(("F", i, f))
                else:
                    n, d = n + 1, day; edits.append(("P", i, day))
                model[old[i]] = (f, n, d)
            plst = us.plst_pack([("Mine", keys[:3])], 2)
            data, _ = us.commit(ZERO, 111, edits + [("L", 77)], plst)
            for _ in range(rng.randrange(0, 20)):                 # the library changed under it: the player writes overflow records
                p, day = rng.choice(old), rng.randrange(1, 9999)
                f, n, d = model.get(p, (0, 0, 0))
                flag, plays = rng.choice([(1, 0), (2, 0), (0, 1)])
                model[p] = (1 if flag == 1 else 0 if flag == 2 else f, n + plays, day)
                data, _ = us.commit(data, 222, [("S", tk.key(p), plays, flag, day)])
            gone = set(rng.sample(old, rng.randrange(0, len(old) // 2)))
            new = [p for p in old if p not in gone] + [f"New/{i}.mp3" for i in range(rng.randrange(0, 9))]
            rng.shuffle(new)
            nk = [tk.key(p) for p in new]
            out, info = us.rebase(data, keys, nk, 222)
            want = {new.index(p): v for p, v in model.items() if p in new and (v[0] or v[1])}
            left = {tk.key(p): v for p, v in model.items() if p not in new and (v[0] or v[1])}
            check(f"values {rnd}", values(out, len(new)) == want)
            check(f"aside {rnd}", aside(out) == left and info["aside"] == len(left) and not info["dropped"])
            q, r = us.parse(data), us.parse(out)
            check(f"rest {rnd}", r["build"] == 222 and r["seq"] == q["seq"] + 1 and r["sections"][b"PLST"] == plst and r["sections"][b"STAT"][:4] == b"\x4d\0\0\0")
            check(f"old generation stays {rnd}", out[q["active"] * us.BANK:(q["active"] + 1) * us.BANK] == data[q["active"] * us.BANK:(q["active"] + 1) * us.BANK])
            g = h.get(out, 222, range(len(new)))
            check(f"player reads it {rnd}", {i: v for i, v in g["tracks"].items() if v[0] or v[1]} == want)
            check(f"twice {rnd}", us.rebase(out, None, nk, 222) == (out, None))
            back, _ = us.rebase(out, nk, keys, 333)               # the files come back: so do their values
            check(f"back {rnd}", values(back, len(old)) == {old.index(p): v for p, v in model.items() if v[0] or v[1]} and not aside(back))
        base, _ = us.commit(ZERO, 111, [("F", 0, 1), ("P", 1, 5)])
        check("unknown index", us.rebase(base, None, [1, 2], 222) == (None, "unknown"))
        check("two old tracks, one key", us.rebase(base, [7, 7], [7], 222) == (None, "unclear"))
        check("past the index", us.rebase(base, [7], [7], 222) == (None, "unclear"))
        check("empty", us.rebase(ZERO, None, [1], 222) == (ZERO, None))
        check("size", us.rebase(b"x", None, [1], 222) == (None, "size"))
        newer = bytearray(base); newer[us.BANK:us.BANK + 6] = b"TUSR\x02\0"
        check("newer", us.rebase(bytes(newer), [1, 2], [1], 222) == (None, "locked"))
        out, _ = us.rebase(base, [7, 8], [7, 7, 8], 222)
        check("two new tracks, one key", values(out, 3) == {2: (0, 1, 5)} and aside(out) == {7: (1, 0, 0)})
        many, _ = us.commit(ZERO, 111, [("P", i, 1) for i in range(320)] + [("F", 319, 1)])
        out, info = us.rebase(many, list(range(1, 321)), [999], 222)
        check("limit", info["aside"] == 300 and info["dropped"] == 20 and 320 in aside(out) and 300 not in aside(out))
    d = ROOT / "docs/research/user_state"
    read = lambda n: (d / n).read_bytes()
    (ok, ob), (nk, nb) = us.index_keys(read("old.tdb")), us.index_keys(read("new.tdb"))
    check("example builds", us.parse(read("before.bin"))["build"] == ob != nb)
    check("example file", us.rebase(read("before.bin"), ok, nk, nb)[0] == read("after.bin"))
    import make_user_edit_examples as ex
    made = ex.make()
    check("edit examples", all((d / "edits" / n).read_bytes() == b for n, b in made.items()))
    check("edit examples: unknown section kept", us.parse(made["edited.bin"])["sections"][b"XTRA"] == us.parse(read("after.bin"))["sections"][b"XTRA"])
    doc = json.loads(made["steps.json"])
    with tempfile.TemporaryDirectory() as td:                    # the player's own writer makes the same file from the same edits, and reads the last one
        h, data = H(build(td), td), read("after.bin")
        for i, e in enumerate(doc["steps"][:-1]):
            a = e["after"]
            fav = e["op"] == "favorite"
            data, _ = h.commit(data, nb, [("F", e["track"], int(e["on"]))] if fav else [], None if fav else us.plst_pack([(l["name"], [int(k, 16) for k in l["keys"]]) for l in a["playlists"]], a["next_number"]))
            check(f"edit example {i} by the player", hashlib.sha256(data).hexdigest() == a["sha256"])
        got = h.get(made["edited.bin"], nb, range(7))
        check("edit example read by the player", got["locked"] == got["stale"] == 0 and [t for t in range(7) if got["tracks"][t][0]] == [1, 2])
        data, _ = h.commit(bytes(us.FILE_SIZE), nb, [("F", 1, 1)])
        check("first edit by the player", hashlib.sha256(data).hexdigest() == doc["first_edit_of_a_file_of_zeros"]["sha256"])
    print("FAIL" if fails else "PASS: the user state follows a rebuilt library")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
